#!/usr/bin/env python3
"""E5 pool: does a twin survive losing an endpoint when its engines run on a
task-dispatcher pool?

Needs an ORBIT broker hosting `dt` and `task_dispatcher`, and a way to
start and kill the pool's endpoints (`--start-cmd` / `--kill-cmd`, `{ep}` is
replaced by the endpoint name; `run_pool_local.sh` provides both for one
host, a batch job provides its own).  The same script runs on a laptop and
on Perlmutter: everything site-specific is an argument.

Setup
  one DT session whose `inference` and `learning` engines both name the pool
  `--pool`; the pool is declared in the session config with one member per
  endpoint, each `pilot: endpoint` (the running endpoint *is* the pilot,
  adopted by the dispatcher, nothing is submitted)
  one twin (`pool_components.PoolTwin`): readings stream in on an input
  channel at `--rate` Hz, every reading gets an in-situ answer on the answer
  channel, every `--window` readings a training task publishes a new model
  version; `get_inference` probes every `--probe` s

Cycle k (of `--cycles`), after `--warmup` s:
  kill endpoint k % n (its whole process group), keep streaming and probing
  for `--observe` s, restart it (unless `--no-restart`), wait until the
  dispatcher has re-adopted it, then `--settle` s before the next kill

Recorded: every published reading, every answer and model message, every
probe, endpoint liveness from the broker topology, the dispatcher's pilots
and tasks (requeues), and the twin's state; `--out` gets the raw records and
a per-cycle summary (before / during / after the kill: answers/s, latency
p50/p99, gap, unanswered, duplicates; requeued tasks; models after the kill;
time from kill to `suspect`, to `lost` and to the pilot leaving the pool).

    run_pool_local.sh --cycles 3          # one host, see there
    python pool_loss.py --broker URL --endpoints A,B \\
        --start-cmd 'start-ep {ep}' --kill-cmd 'kill-ep {ep}' --out r.json
"""

import argparse
import asyncio
import json
import os
import platform
import re
import shlex
import socket
import statistics
import subprocess
import sys
import threading
import time
import uuid

from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pool_components as pc  # noqa: E402

from radical.orbit import EndpointRuntime  # type: ignore  # noqa: E402

from digitaltwin.components import TypedData  # noqa: E402
from digitaltwin.service import register_user_modules  # noqa: E402
from digitaltwin.streaming import (  # noqa: E402
    ChannelPublisher,
    PubSubConfig,
    decode_payload,
)

register_user_modules([pc])


def now():
    return time.time()


def utc(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t % 1 * 1e3):03d}Z"


def log(msg):
    print(f"{utc(now())} {msg}", flush=True)


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(q * len(xs)))]


# -- the pool declaration ------------------------------------------------------

def member_id(ep):
    mid = re.sub(r"[^a-z0-9_.-]", "-", ep.lower())
    return mid if re.match(r"^[a-z0-9]", mid) else "m" + mid


def pool_config(args):
    # `persist` (full | pilots | none) only when asked for: a dispatcher
    # that predates it would reject the key
    extra = {"persist": args.persist} if args.persist else {}
    size = {"d": {"nodes": args.nodes, "cpus_per_node": args.cpus,
                  "rhapsody_backend": args.backend, "walltime_sec": args.walltime}}
    if args.mode == "submit":
        # a single-site pool: the dispatcher submits `--pilots` pilot jobs
        # through psij on the login endpoint and keeps that many alive
        return {**extra,
            "name": args.pool,
            "endpoint_name": args.login,
            "queue": args.queue,
            "account": args.account,
            "pilot_sizes": size,
            "default_size": "d",
            "min_pilots": args.pilots,
            "max_pilots": args.pilots,
            "strategy": "conservative",
            "strategy_config": {"min_dwell_sec": 0.0},
        }
    return {
        **extra,
        "name": args.pool,
        "pool_class": "cpu",
        "strategy": "conservative",
        "strategy_config": {"min_dwell_sec": 0.0},
        "members": [{
            "member_id": member_id(ep),
            "endpoint_name": ep,
            "queue": args.queue,
            "account": None,
            "pilot": "endpoint",
            "default_size": "d",
            "pilot_sizes": size,
        } for ep in args.endpoints],
    }


def session_config(args):
    return {"engines": {"inference": {"pool": args.pool},
                        "learning": {"pool": args.pool}},
            "pools": [pool_config(args)]}


# -- endpoints -------------------------------------------------------------------

def run_cmd(template, ep, job=None):
    cmd = template.replace("{ep}", ep).replace("{job}", str(job or ""))
    t0 = now()
    res = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=300)
    out = (res.stdout + res.stderr).strip()
    log(f"$ {cmd} -> rc {res.returncode} {out[:200]}")
    if res.returncode:
        raise RuntimeError(f"{cmd!r} failed: rc {res.returncode}: {out[:500]}")
    return now() - t0


def wait_topology(runtime, ep, cond, timeout):
    deadline = now() + timeout
    while now() < deadline:
        info = runtime.topology().get(ep)
        if cond(info):
            return now()
        time.sleep(0.1)
    raise RuntimeError(f"endpoint {ep}: condition not met within {timeout}s: "
                       f"{runtime.topology().get(ep)}")


def serves_rhapsody(info):
    return bool(info) and info.get("liveness", "present") == "present" \
        and "rhapsody" in (info.get("plugins") or {})


# -- the recorder ---------------------------------------------------------------

class Recorder:
    """Everything observed, with timestamps; thread-safe appends."""

    def __init__(self):
        self.lock = threading.Lock()
        self.inputs = {}        # seq -> publish time
        self.answers = []       # answer messages (+ t_recv)
        self.models = []        # model messages (+ t_recv)
        self.train_errors = []
        self.probes = []
        self.events = []        # kills, restarts, liveness, pilot changes, twin states
        self.tasks = {}         # dispatcher task_id -> last record seen

    def event(self, kind, **data):
        rec = {"t": now(), "kind": kind, **data}
        with self.lock:
            self.events.append(rec)
        log(f"{kind} {json.dumps(data, default=str)[:300]}")
        return rec


# -- streaming: readings out, answers in -----------------------------------------

class Streamer(threading.Thread):

    def __init__(self, args, rec, channel_in, channel_out):
        super().__init__(daemon=True, name="streamer")
        self.args, self.rec = args, rec
        self.channel_in, self.channel_out = channel_in, channel_out
        self.stop_evt = threading.Event()
        self.subscribed = threading.Event()
        self.error = None
        self.seq = 0

    def run(self):
        try:
            asyncio.run(self.main())
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            log(f"streamer failed: {self.error}")

    async def main(self):
        cfg = PubSubConfig.resolve()
        sub = await cfg.connect_backend(timeout=30)

        async def on_answer(payload):
            t = now()
            try:
                msg = decode_payload(payload, "json")
            except Exception:
                return
            msg["t_recv"] = t
            kind = msg.get("kind")
            with self.rec.lock:
                if kind == "answer":
                    self.rec.answers.append(msg)
                elif kind == "model":
                    self.rec.models.append(msg)
                else:
                    self.rec.train_errors.append(msg)
            if kind == "model":
                log(f"model v{msg['v']} trained on {msg.get('trained_on')} "
                    f"({msg.get('train_wall_s', 0):.1f}s)")
            elif kind == "train_error":
                log(f"TRAIN ERROR {msg.get('error')}")

        await sub.subscribe(topic=self.channel_out, callback=on_answer, raw=True)
        self.subscribed.set()
        pub = await ChannelPublisher.open(self.channel_in, config=cfg, ready_timeout=30)
        await asyncio.sleep(1.0)   # ZMQ: let the subscription settle before seq 1
        period = 1.0 / self.args.rate
        t_next = now()
        try:
            while not self.stop_evt.is_set():
                self.seq += 1
                t = now()
                with self.rec.lock:
                    self.rec.inputs[self.seq] = t
                await pub.publish({"seq": self.seq, "t": t, "x": float(self.seq % 100) / 10.0})
                t_next += period
                await asyncio.sleep(max(0.0, t_next - now()))
        finally:
            await pub.close()
            await asyncio.sleep(self.args.drain)
            await sub.close()


# -- probes and monitoring -------------------------------------------------------

class Prober(threading.Thread):

    def __init__(self, args, runtime, sid, twin, rec):
        super().__init__(daemon=True, name="prober")
        self.args, self.runtime, self.sid, self.twin, self.rec = args, runtime, sid, twin, rec
        self.stop_evt = threading.Event()

    def run(self):
        dt = self.runtime.get_plugin("broker", "dt", sid=self.sid)
        k = 0
        while not self.stop_evt.is_set():
            k += 1
            x = float(k % 50)
            t0 = now()
            try:
                ans = dt.get_inference(self.twin, TypedData(pc.READING, {"seq": -k, "t": t0, "x": x}),
                                       pc.ANSWER, timeout=self.args.probe_timeout).data
                v = ans.get("v") or 0
                ok = v == 0 or abs(ans["y"] - pc.SLOPE * x) < 1e-6
                p = {"t": t0, "rtt": now() - t0, "ok": ok, "v": v,
                     "served_by": ans.get("served_by"), "error": None if ok else f"wrong: {ans}"}
            except Exception as exc:
                p = {"t": t0, "rtt": now() - t0, "ok": False,
                     "error": f"{type(exc).__name__}: {exc}"[:300]}
            with self.rec.lock:
                self.rec.probes.append(p)
            self.stop_evt.wait(max(0.0, self.args.probe - (now() - t0)))


class Monitor(threading.Thread):
    """Endpoint liveness, the dispatcher's pilots and tasks, the twin's state."""

    def __init__(self, args, runtime, sid, twin, rec):
        super().__init__(daemon=True, name="monitor")
        self.args, self.runtime, self.sid, self.twin, self.rec = args, runtime, sid, twin, rec
        self.stop_evt = threading.Event()
        self.liveness = {}
        self.pilots = {}
        self.pilot_recs = {}
        self.twin_state = None
        self.pool = None
        self.errors = 0

    def pool_detail(self):
        r = self.runtime.call("broker", "GET",
                              f"/task_dispatcher/pool/{self.sid}/{self.args.pool}",
                              timeout=10.0)
        if r.status_code != 200:
            raise RuntimeError(f"pool detail: {r.status_code} {r.content[:200]!r}")
        return r.json()

    def poll(self, dt):
        try:
            pool = self.pool_detail()
            self.pool = pool
            seen = {}
            for p in pool.get("pilot_history") or []:
                seen[p["pid"]] = p
            for p in pool.get("pilots") or []:
                seen[p["pid"]] = p
            for pid, p in seen.items():
                key = (p["state"], p.get("error"), p.get("child_endpoint_name"))
                if self.pilots.get(pid) != key:
                    self.rec.event("pilot", pid=pid, endpoint=p.get("child_endpoint_name"),
                                   state=p["state"], error=p.get("error"),
                                   job=p.get("psij_job_id"),
                                   submitted_at=p.get("submitted_at"),
                                   active_at=p.get("active_at"), finished_at=p.get("finished_at"))
                    self.pilots[pid] = key
                self.pilot_recs[pid] = p
            with self.rec.lock:
                for t in pool.get("recent_tasks") or []:
                    self.rec.tasks[t["task_id"]] = t
        except Exception as exc:
            self.errors += 1
            if self.errors <= 5 or self.errors % 60 == 0:
                log(f"monitor: {type(exc).__name__}: {exc}")
        topo = self.runtime.topology()
        names = set(self.args.endpoints) | {p.get("child_endpoint_name")
                                            for p in self.pilot_recs.values()} - {None}
        for ep in sorted(names):
            info = topo.get(ep)
            lv = (info or {}).get("liveness", "present") if info else "absent"
            if lv != self.liveness.get(ep, "absent" if ep not in self.args.endpoints else None):
                self.rec.event("liveness", endpoint=ep, liveness=lv, before=self.liveness.get(ep))
            self.liveness[ep] = lv
        try:
            entry = dt.twin(self.twin)
            st = (entry.get("state"), entry.get("last_error"))
            if st != self.twin_state:
                self.rec.event("twin_state", state=st[0], last_error=st[1])
                self.twin_state = st
        except Exception as exc:
            self.rec.event("twin_state_error", error=f"{type(exc).__name__}: {exc}"[:300])

    def run(self):
        dt = self.runtime.get_plugin("broker", "dt", sid=self.sid)
        while not self.stop_evt.is_set():
            t0 = now()
            self.poll(dt)
            self.stop_evt.wait(max(0.0, self.args.monitor - (now() - t0)))

    def active_pilot(self, ep):
        pool = self.pool or {}
        return any(p.get("child_endpoint_name") == ep and p.get("state") == "ACTIVE"
                   for p in pool.get("pilots") or [])

    def active_pilots(self):
        """ACTIVE pilots whose endpoint is present, oldest first."""
        pool = self.pool or {}
        return sorted((p for p in pool.get("pilots") or []
                       if p.get("state") == "ACTIVE"
                       and self.liveness.get(p.get("child_endpoint_name")) == "present"),
                      key=lambda p: p.get("active_at") or 0)


# -- analysis --------------------------------------------------------------------

def window_stats(rec, t0, t1, end_t):
    """Inputs published in [t0, t1): answered?, latency; answers received in it."""
    by_seq = {}
    for a in rec.answers:
        by_seq.setdefault(a["seq"], []).append(a)
    seqs = [s for s, t in rec.inputs.items() if t0 <= t < t1]
    lat, missing, dups, served = [], [], 0, {}
    for s in seqs:
        got = by_seq.get(s)
        if not got:
            # an input whose answer could still be on its way at the end does
            # not count as unanswered
            if rec.inputs[s] < end_t:
                missing.append(s)
            continue
        if len(got) > 1:
            dups += 1
        first = min(got, key=lambda a: a["t_recv"])
        lat.append(first["t_recv"] - rec.inputs[s])
        served[first.get("served_by")] = served.get(first.get("served_by"), 0) + 1
    arrivals = sorted(a["t_recv"] for a in rec.answers if t0 <= a["t_recv"] < t1)
    gaps = [b - a for a, b in zip([t0] + arrivals, arrivals + [t1])] if arrivals else [t1 - t0]
    probes = [p for p in rec.probes if t0 <= p["t"] < t1]
    dur = max(1e-9, t1 - t0)
    return {
        "t0": t0, "t1": t1, "seconds": t1 - t0,
        "inputs": len(seqs), "answered": len(seqs) - len(missing),
        "unanswered": len(missing), "unanswered_seqs": missing[:50],
        "duplicates": dups,
        "answers_per_s": len(arrivals) / dur,
        "lat_p50": pct(lat, 0.5), "lat_p99": pct(lat, 0.99), "lat_max": max(lat) if lat else None,
        "max_gap_s": max(gaps),
        "served_by": served,
        "probes": len(probes), "probes_ok": sum(p["ok"] for p in probes),
        "probe_rtt_p50": pct([p["rtt"] for p in probes if p["ok"]], 0.5),
        "probe_rtt_p99": pct([p["rtt"] for p in probes if p["ok"]], 0.99),
        "models": len([m for m in rec.models if t0 <= m["t_recv"] < t1]),
        "models_trained_on": sorted({m.get("trained_on") for m in rec.models
                                     if t0 <= m["t_recv"] < t1} - {None}),
    }


def first_event(rec, kind, after, **match):
    for e in rec.events:
        if e["kind"] == kind and e["t"] >= after and all(e.get(k) == v for k, v in match.items()):
            return e
    return None


def summarize_cycle(rec, cyc, end_t, tasks):
    ep, t_kill = cyc["endpoint"], cyc["t_kill"]
    t_end = cyc.get("t_restart") or cyc.get("t_observe_end") or end_t
    suspect = first_event(rec, "liveness", t_kill, endpoint=ep, liveness="suspect")
    # the broker announces `lost` and then drops the participant: the
    # topology poll may only ever see it gone
    lost = first_event(rec, "liveness", t_kill, endpoint=ep, liveness="lost") \
        or first_event(rec, "liveness", t_kill, endpoint=ep, liveness="absent")
    gone = None
    for e in rec.events:
        if e["kind"] == "pilot" and e["t"] >= t_kill and e.get("endpoint") == ep \
                and e["state"] in ("DONE", "FAILED"):
            gone = e
            break
    t_lost = lost["t"] if lost else (gone["t"] if gone else None)
    t_mid = min(t_end, (t_lost or t_kill) + 5.0)
    before_from = max(cyc.get("t_window_start", t_kill - 60.0), t_kill - 60.0)
    requeued = [t for t in tasks.values() if (t.get("requeues") or 0) > 0
                and t_kill - 30 <= (t.get("submitted_at") or t.get("arrival_ts") or 0) <= t_end]
    out = {
        **{k: v for k, v in cyc.items()},
        "kill_utc": utc(t_kill),
        "suspect_s": suspect["t"] - t_kill if suspect else None,
        "lost_s": lost["t"] - t_kill if lost else None,
        "pilot_gone_s": gone["t"] - t_kill if gone else None,
        "pilot_gone_state": gone and gone["state"], "pilot_gone_error": gone and gone.get("error"),
        "before": window_stats(rec, before_from, t_kill, end_t),
        "during": window_stats(rec, t_kill, t_mid, end_t),
        "after": window_stats(rec, t_mid, t_end, end_t),
        "around_kill_max_gap_s": window_stats(rec, t_kill - 5.0, t_end, end_t)["max_gap_s"],
        "requeued_tasks": len(requeued),
        "requeued": [{k: t.get(k) for k in ("task_id", "state", "requeues", "member_id",
                                            "submitted_at", "finished_at", "error")}
                     for t in requeued][:20],
        "models_after_kill": len([m for m in rec.models if t_kill < m["t_recv"] <= t_end]),
        "twin_states": [e for e in rec.events if e["kind"] == "twin_state"
                        and t_kill <= e["t"] <= t_end],
    }
    return out


def read_dispatcher_state(root, sid):
    """Every task the dispatcher persisted for *sid*: its per-pool
    `state.db` (SQLite, read-only), or an older broker's `state.json`."""
    tasks = {}
    if not root:
        return tasks
    for f in Path(root).rglob("state.db"):
        if sid not in str(f):
            continue
        try:
            import sqlite3
            con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
            try:
                for (record,) in con.execute("SELECT record FROM tasks"):
                    t = json.loads(record)
                    tasks[t["task_id"]] = t
            finally:
                con.close()
        except Exception as exc:
            log(f"read {f}: {exc}")
    for f in Path(root).rglob("state.json"):
        if sid not in str(f):
            continue
        try:
            data = json.loads(f.read_text())
        except Exception:
            continue
        for t in (data.get("tasks") or {}).values() if isinstance(data.get("tasks"), dict) \
                else data.get("tasks") or []:
            tasks[t["task_id"]] = t
    return tasks


def provenance(args):
    def git(*cmd):
        try:
            return subprocess.check_output(["git", "-C", str(HERE), *cmd], text=True,
                                           stderr=subprocess.DEVNULL).strip()
        except Exception:
            return None
    mods = {}
    for name in ("radical.orbit", "rhapsody", "digitaltwin", "radical.asyncflow"):
        try:
            mods[name] = __import__(name, fromlist=["_"]).__file__
        except Exception as exc:
            mods[name] = str(exc)
    return {"experiment": "E5 endpoint loss under a dispatcher pool",
            "harness": Path(__file__).name, "time": utc(now()),
            "host": socket.gethostname(), "python": platform.python_version(),
            "harness_commit": git("rev-parse", "HEAD"), "modules": mods,
            "slurm_job": os.environ.get("SLURM_JOB_ID"), "args": vars(args)}


# -- main ------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--broker", required=True)
    p.add_argument("--mode", choices=("adopt", "submit"), default="adopt",
                   help="adopt: --endpoints are the pool's members (pilot: endpoint); "
                        "submit: the dispatcher submits --pilots pilots through psij "
                        "on --login, and replaces a lost one itself")
    p.add_argument("--endpoints", required=True, type=lambda s: [x for x in s.split(",") if x],
                   help="adopt: the member endpoints; submit: the login endpoint")
    p.add_argument("--login", help="submit: the psij endpoint (default: --endpoints[0])")
    p.add_argument("--pilots", type=int, default=2, help="submit: pilots kept alive")
    p.add_argument("--nodes", type=int, default=1, help="nodes per pilot")
    p.add_argument("--walltime", type=int, default=7200, help="pilot walltime, s")
    p.add_argument("--account", default=None, help="submit: batch account")
    p.add_argument("--start-cmd", help="starts endpoint {ep} (detached)")
    p.add_argument("--kill-cmd", required=True,
                   help="kills endpoint {ep}'s process group ({job}: the pilot's psij job id)")
    p.add_argument("--stop-cmd", help="stops endpoint {ep} at the end (default: kill)")
    p.add_argument("--no-initial-start", action="store_true",
                   help="the endpoints are already running")
    p.add_argument("--no-restart", action="store_true")
    p.add_argument("--keep-endpoints", action="store_true", help="do not stop them at the end")
    p.add_argument("--pool", default="dtpool")
    p.add_argument("--persist", choices=("full", "pilots", "none"),
                   help="the pool's persist mode (default: the dispatcher's, full)")
    p.add_argument("--queue", default="local",
                   help="batch queue of the pilots (adopt: a label only)")
    p.add_argument("--cpus", type=int, default=4, help="pilot capacity per endpoint")
    p.add_argument("--backend", default="concurrent", help="rhapsody backend on the endpoints")
    p.add_argument("--rate", type=float, default=2.0, help="readings per second")
    p.add_argument("--window", type=int, default=8, help="readings per training")
    p.add_argument("--infer-s", type=float, default=0.05)
    p.add_argument("--train-s", type=float, default=3.0)
    p.add_argument("--probe", type=float, default=1.0)
    p.add_argument("--probe-timeout", type=float, default=60.0)
    p.add_argument("--monitor", type=float, default=0.5)
    p.add_argument("--warmup", type=float, default=60.0)
    p.add_argument("--observe", type=float, default=180.0, help="seconds after each kill")
    p.add_argument("--settle", type=float, default=60.0, help="seconds after a rejoin")
    p.add_argument("--cycles", type=int, default=3)
    p.add_argument("--up-timeout", type=float, default=120.0)
    p.add_argument("--drain", type=float, default=15.0,
                   help="seconds to wait for answers after the last reading")
    p.add_argument("--dispatcher-state", help="the dispatcher's state root, when local")
    p.add_argument("--out", required=True)
    args = p.parse_args()
    if args.mode == "submit":
        args.login = args.login or args.endpoints[0]
        if args.cycles and args.pilots < 2:
            p.error("a pool needs at least two pilots to survive a kill")
    elif args.cycles and len(args.endpoints) < 2:
        p.error("a pool needs at least two endpoints to survive a kill")

    rec = Recorder()
    results = {"provenance": provenance(args), "pool_config": pool_config(args),
               "cycles": []}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)

    runtime = EndpointRuntime(broker_url=args.broker)
    runtime.start(wait=True)
    threads = []
    dt = None
    try:
        if not args.no_initial_start:
            for ep in args.endpoints:
                run_cmd(args.start_cmd, ep)
        for ep in args.endpoints:
            wait_topology(runtime, ep, serves_rhapsody, args.up_timeout)
            rec.event("endpoint_up", endpoint=ep)

        t0 = now()
        dt = runtime.get_plugin("broker", "dt", config=session_config(args))
        sid = dt.sid
        rec.event("session", sid=sid, s=now() - t0)
        tag = uuid.uuid4().hex[:8]
        channel_in, channel_out = f"e5pool/{tag}/in", f"e5pool/{tag}/out"
        twin = f"e5pool-{tag}"
        dt.create_twin(twin)
        dt.add_input(twin, pc.READING, channel_in)
        dt.add_investigator(twin, dt.package(pc.PoolTwin, answers=channel_out,
                                             window=args.window, infer_s=args.infer_s,
                                             train_s=args.train_s),
                            pc.READING, pc.ANSWER)
        dt.start(twin)
        rec.event("twin_started", twin=twin, s=now() - t0, state=dt.twin(twin)["state"])
        results.update(sid=sid, twin=twin, channels=[channel_in, channel_out])

        mon = Monitor(args, runtime, sid, twin, rec)
        mon.start()
        threads.append(mon)
        if args.mode == "submit":
            deadline = now() + args.up_timeout
            while now() < deadline and len(mon.active_pilots()) < args.pilots:
                time.sleep(0.2)
            live = mon.active_pilots()
            rec.event("pilots_up", s=now() - t0, pilots=[p["child_endpoint_name"] for p in live])
            if len(live) < args.pilots:
                raise RuntimeError(f"only {len(live)} of {args.pilots} pilots came up: "
                                   f"{list(mon.pilot_recs.values())}")
        # the first query goes through the pool: proof the engines are up
        t1 = now()
        a = dt.get_inference(twin, TypedData(pc.READING, {"seq": 0, "t": t1, "x": 1.0}),
                             pc.ANSWER, timeout=args.up_timeout).data
        rec.event("first_inference", s=now() - t1, answer=a)

        streamer = Streamer(args, rec, channel_in, channel_out)
        streamer.start()
        threads.append(streamer)
        if not streamer.subscribed.wait(30):
            raise RuntimeError(f"answer subscription failed: {streamer.error}")
        prober = Prober(args, runtime, sid, twin, rec)
        prober.start()
        threads.append(prober)

        rec.event("warmup", seconds=args.warmup)
        time.sleep(args.warmup)
        t_window = now() - args.warmup
        for k in range(args.cycles):
            if streamer.error:
                raise RuntimeError(f"streamer failed: {streamer.error}")
            job = None
            if args.mode == "submit":
                # the oldest live pilot; the dispatcher replaces it itself
                live = mon.active_pilots()
                if len(live) < 2:
                    raise RuntimeError(f"cycle {k}: only {len(live)} live pilot(s)")
                ep, job = live[0]["child_endpoint_name"], live[0].get("psij_job_id")
                pids_before = set(mon.pilot_recs)
            else:
                ep = args.endpoints[k % len(args.endpoints)]
            cyc = {"cycle": k, "endpoint": ep, "job": job, "t_window_start": t_window}
            cyc["t_kill"] = now()
            rec.event("kill", cycle=k, endpoint=ep, job=job)
            cyc["kill_cmd_s"] = run_cmd(args.kill_cmd, ep, job)
            time.sleep(args.observe)
            cyc["t_observe_end"] = now()
            if args.mode == "submit":
                # rejoin = a replacement pilot ACTIVE, the pool back at strength
                deadline = now() + args.up_timeout
                while now() < deadline and len(mon.active_pilots()) < args.pilots:
                    time.sleep(0.2)
                new = [p for pid, p in mon.pilot_recs.items()
                       if pid not in pids_before and p.get("active_at")]
                cyc["replacement"] = [{"pid": p["pid"], "endpoint": p.get("child_endpoint_name"),
                                       "submitted_s": p["submitted_at"] - cyc["t_kill"],
                                       "active_s": p["active_at"] - cyc["t_kill"]}
                                      for p in new]
                cyc["rejoined"] = len(mon.active_pilots()) >= args.pilots
                cyc["rejoin_s"] = min((r["active_s"] for r in cyc["replacement"]), default=None)
                rec.event("rejoin", cycle=k, rejoined=cyc["rejoined"], s=cyc["rejoin_s"],
                          replacement=cyc["replacement"])
                cyc["t_restart"] = now()
                time.sleep(args.settle)
                t_window = now() - args.settle
            elif not args.no_restart:
                cyc["t_restart"] = now()
                rec.event("restart", cycle=k, endpoint=ep)
                run_cmd(args.start_cmd, ep)
                t_up = wait_topology(runtime, ep, serves_rhapsody, args.up_timeout)
                cyc["endpoint_up_s"] = t_up - cyc["t_restart"]
                deadline = now() + args.up_timeout
                while now() < deadline and not mon.active_pilot(ep):
                    time.sleep(0.2)
                cyc["rejoined"] = mon.active_pilot(ep)
                cyc["rejoin_s"] = now() - cyc["t_restart"] if cyc["rejoined"] else None
                rec.event("rejoin", cycle=k, endpoint=ep, rejoined=cyc["rejoined"],
                          s=cyc["rejoin_s"])
                time.sleep(args.settle)
                t_window = now() - args.settle
            results["cycles"].append(cyc)
        rec.event("done")
    except Exception as exc:
        rec.event("harness_error", error=f"{type(exc).__name__}: {exc}"[:1000])
        results["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        end_t = now()
        for th in threads:
            th.stop_evt.set()
        for th in threads:
            th.join(timeout=args.drain + 30)
        twin_final = None
        if dt is not None and "twin" in results:
            try:
                twin_final = dt.twin(results["twin"])
                results["twin_list"] = dt.twin_list()
                results["describe"] = dt.describe(results["twin"])
            except Exception as exc:
                results["twin_final_error"] = f"{type(exc).__name__}: {exc}"
        results["twin_final"] = twin_final
        tasks = dict(rec.tasks)
        if "sid" in results:
            tasks.update(read_dispatcher_state(args.dispatcher_state, results["sid"]))
            try:
                results["pool_final"] = mon.pool_detail()
            except Exception as exc:
                results["pool_final_error"] = str(exc)
        if dt is not None:
            try:
                for t in dt.twin_list():
                    dt.twin_close(t["twin_id"])
                dt.unregister_session()
            except Exception as exc:
                log(f"session teardown: {exc}")
        if not args.keep_endpoints:
            for ep in args.endpoints:
                try:
                    run_cmd(args.stop_cmd or args.kill_cmd, ep)
                except Exception as exc:
                    log(f"stop {ep}: {exc}")
        runtime.stop()

        answered_end = end_t - 10.0   # later inputs may still be in flight
        results["cycles"] = [summarize_cycle(rec, c, answered_end, tasks)
                             for c in results["cycles"]]
        seqs = {}
        for a in rec.answers:
            seqs[a["seq"]] = seqs.get(a["seq"], 0) + 1
        results["totals"] = {
            "inputs": len(rec.inputs), "answers": len(rec.answers),
            "answered_inputs": len(seqs),
            "unanswered": len([s for s, t in rec.inputs.items()
                               if s not in seqs and t < answered_end]),
            "duplicate_inputs": len([s for s, n in seqs.items() if n > 1]),
            "models": len(rec.models), "train_errors": len(rec.train_errors),
            "probes": len(rec.probes), "probes_ok": sum(p["ok"] for p in rec.probes),
            "tasks_seen": len(tasks),
            "tasks_requeued": len([t for t in tasks.values() if (t.get("requeues") or 0) > 0]),
            "tasks_failed": len([t for t in tasks.values() if t.get("state") == "FAILED"]),
            "twin_state_final": (twin_final or {}).get("state"),
        }
        results["raw"] = {"inputs": rec.inputs, "answers": rec.answers, "models": rec.models,
                          "train_errors": rec.train_errors, "probes": rec.probes,
                          "events": rec.events, "tasks": list(tasks.values())}
        Path(args.out).write_text(json.dumps(results, indent=1, default=str))
        brief = {"totals": results["totals"], "cycles": [
            {k: c.get(k) for k in ("cycle", "endpoint", "suspect_s", "lost_s", "pilot_gone_s",
                                   "pilot_gone_state", "around_kill_max_gap_s",
                                   "requeued_tasks", "models_after_kill", "rejoined",
                                   "rejoin_s")}
            | {w: {k: c[w][k] for k in ("answers_per_s", "lat_p50", "lat_p99", "max_gap_s",
                                        "unanswered", "duplicates", "probes", "probes_ok",
                                        "served_by", "models")}
               for w in ("before", "during", "after")}
            for c in results["cycles"]]}
        print(json.dumps(brief, indent=1, default=str))
    return 0 if "error" not in results else 1


if __name__ == "__main__":
    sys.exit(main())
