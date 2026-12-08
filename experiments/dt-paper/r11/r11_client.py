#!/usr/bin/env python3
"""R11: the real xGFabric WindField twin on a task-dispatcher pool, losing
pilots.

The WindField twin of P8b / R10 (xGFabric's `twin_service_real.py` graph,
real surrogates, R10 pre-warm), with both session engines on one dispatcher
pool in submit layout: the dispatcher submits `--pilots` pilot jobs through
the psij endpoint `--login` and keeps that many alive.  The broker and the DT
service may run anywhere (R11: outside the facility); this client, the sensor
and the psij endpoint run next to the batch system.

Flow
  session (engines -> pool) -> wait for the pilots -> build and start the
  twin -> probe it every `--probe` s (one `get_inference`, as P8b) -> after
  `--warmup` s and the first model answer plus `--after-model` s:
  `--cycles` times kill the oldest live pilot (`--kill-cmd`, scancel), keep
  probing for `--observe` s, wait until the dispatcher's replacement pilot is
  ACTIVE, then `--settle` s.

Recorded: every probe (latency, arch, error, the inference task's own
timings), endpoint liveness and the dispatcher's pilots and tasks (the
monitor of e5-persistence/pool/pool_loss.py), the twin's state; per cycle:
kill -> suspect / lost, replacement submit / active, probe latency and gaps
before / during / after.

    python r11/r11_client.py --xgf $XGF_DIR --login pool_login \\
        --kill-cmd 'run_r11.sh ep kill-job {ep} {job}' --out r11.json
"""

import argparse
import datetime
import json
import os
import platform
import random
import socket
import subprocess
import sys
import threading
import time

from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent / "e5-persistence" / "pool"))


def git(path, *cmd):
    try:
        return subprocess.check_output(["git", "-C", str(path), *cmd], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def probe_stats(probes, t0, t1):
    ps = [p for p in probes if t0 <= p["t_send"] < t1]
    ok = [p for p in ps if not p["error"]]
    lat = [p["latency_s"] for p in ok]
    done = sorted(p["t_recv"] for p in ok)
    gaps = [b - a for a, b in zip([t0] + done, done + [t1])] if done else [t1 - t0]
    arch = {}
    for p in ps:
        arch[p["arch"]] = arch.get(p["arch"], 0) + 1
    return {"t0": t0, "t1": t1, "seconds": t1 - t0, "probes": len(ps),
            "ok": len(ok), "errors": len(ps) - len(ok),
            "lat_p50": pct(lat, 0.5), "lat_p99": pct(lat, 0.99),
            "lat_max": max(lat) if lat else None,
            "over_1s": len([x for x in lat if x > 1.0]),
            "max_gap_s": max(gaps), "arch": arch}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--xgf", default=os.environ.get("XGF_DIR"))
    p.add_argument("--login", required=True, help="the psij endpoint")
    p.add_argument("--pool", default="dtpool")
    p.add_argument("--pilots", type=int, default=2)
    p.add_argument("--nodes", type=int, default=1)
    p.add_argument("--cpus", type=int, default=64, help="pilot capacity (tasks at once)")
    p.add_argument("--backend", default="dragon_native")
    p.add_argument("--queue", default="regular", help="the pilots' QOS")
    p.add_argument("--account", default=None)
    p.add_argument("--walltime", type=int, default=5400, help="pilot walltime, s")
    p.add_argument("--persist", choices=("full", "pilots", "none"), default="pilots")
    p.add_argument("--kill-cmd", required=True, help="{ep}: pilot endpoint, {job}: psij id")
    p.add_argument("--cycles", type=int, default=3)
    p.add_argument("--probe", type=float, default=1.0)
    p.add_argument("--timeout", type=float, default=180.0, help="per probe")
    p.add_argument("--monitor", type=float, default=0.5)
    p.add_argument("--warmup", type=float, default=300.0,
                   help="minimum seconds between twin start and the first kill")
    p.add_argument("--after-model", type=float, default=60.0,
                   help="seconds after the first model answer before the first kill")
    p.add_argument("--max-wait-model", type=float, default=1500.0)
    p.add_argument("--observe", type=float, default=180.0)
    p.add_argument("--settle", type=float, default=120.0)
    p.add_argument("--tail", type=float, default=0.0, help="probing after the last cycle")
    p.add_argument("--up-timeout", type=float, default=1200.0, help="pilots up / replaced")
    p.add_argument("--start-deadline", type=float, default=None,
                   help="epoch by which the initial pilots must be ACTIVE (overrides "
                        "--up-timeout for the start only; replacements keep --up-timeout)")
    p.add_argument("--wait-full", action="store_true",
                   help="before each cycle, wait until the pool is full "
                        "(pilots lost otherwise, e.g. walltime)")
    p.add_argument("--max-requeues", type=int, default=None,
                   help="the pool strategy's max_requeues (dispatcher default 1)")
    p.add_argument("--full-stable", type=float, default=60.0,
                   help="with --wait-full: seconds the pool must have been full first")
    p.add_argument("--out", required=True)
    args = p.parse_args()

    sys.path.insert(0, args.xgf)
    os.chdir(args.xgf)
    import twin_service_real as tsr  # noqa: E402  (module setup runs here)
    import pool_loss as pl  # noqa: E402

    from digitaltwin.components import NULL_DTYPE, TypedData

    # the twin's config travels with every task record: no secrets in it
    # (the broker token was stored thousands of times in L1's smoke), and
    # none of the shell's bulk
    config = {k: v for k, v in os.environ.items()
              if not any(x in k.upper() for x in ("TOKEN", "SECRET", "PASSW", "_KEY"))
              and not k.startswith(("BASH_FUNC_", "LS_COLORS"))}
    playground = config["PLAYGROUND_DIR"]

    # pool_loss's pool declaration and monitor, with this run's arguments
    pa = argparse.Namespace(mode="submit", login=args.login, endpoints=[args.login],
                            pool=args.pool, pilots=args.pilots, nodes=args.nodes,
                            cpus=args.cpus, backend=args.backend, queue=args.queue,
                            account=args.account, walltime=args.walltime,
                            persist=args.persist, monitor=args.monitor)
    session_config = {"engines": {"inference": {"pool": args.pool},
                                  "learning": {"pool": args.pool}},
                      "pools": [pl.pool_config(pa)]}
    if args.max_requeues is not None:
        # the conservative strategy fails a task lost more than once (default
        # 1); with a loss every few minutes a long task can be lost twice
        session_config["pools"][0].setdefault("strategy_config", {})[
            "max_requeues"] = args.max_requeues

    res = {
        "provenance": {
            "experiment": "R11 WindField twin on a dispatcher pool, pilot loss",
            "harness": Path(__file__).name, "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "host": socket.gethostname(), "python": platform.python_version(),
            "digital_twins_commit": git(ROOT, "rev-parse", "HEAD"),
            "xgfabric_commit": git(args.xgf, "rev-parse", "HEAD"),
            "xgfabric_dirty": bool(git(args.xgf, "status", "--porcelain", "--", "tasks")),
            "slurm_job": os.environ.get("SLURM_JOB_ID"),
            "broker": os.environ.get("RADICAL_ORBIT_BROKER_URL"),
            "session_config": session_config, "args": vars(args),
            "env": {k: os.environ.get(k) for k in ("R10_PREWARM", "R10_PREWARM_N",
                                                   "R10_PREWARM_HOLD", "R8_WARM_MODEL",
                                                   "DT_STREAM_BACKEND", "R12_TWO_PHASE",
                                                   "R12_WORKERS", "R12_PARALLEL",
                                                   "R12_TIMEOUT", "WARM_JOIN",
                                                   "WARM_JOIN_N", "WARM_JOIN_WORKERS",
                                                   "WARM_JOIN_EVERY", "PILOT_ENV",
                                                   "RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW")},
        },
        "probes": [], "states": [], "cycles": [],
    }
    lock = threading.Lock()
    rec = pl.Recorder()

    def save():
        with lock:
            Path(args.out).write_text(json.dumps(res, indent=1, default=str))

    def log(msg):
        print(f"{pl.utc(time.time())} {msg}", flush=True)

    stop = threading.Event()

    def prober(dt, twin):
        while not stop.is_set():
            r = random.random()
            reading = {"dt": datetime.datetime.now().isoformat(),
                       "wind_speed": round(r * 20, 1), "wind_avg": round(r * 15, 1),
                       "wind_dir": round(r * 360)}
            t0 = time.time()
            data, err = {}, None
            try:
                a = dt.get_inference(twin, TypedData(tsr.DAVIS_WIND_SENSOR, reading),
                                     tsr.WIND_FIELD, timeout=args.timeout)
                data = a.data if isinstance(a.data, dict) else {}
                arch = data.get("arch", "?")
            except Exception as exc:
                arch, err = "error", f"{type(exc).__name__}: {exc}"[:300]
            t1 = time.time()
            with lock:
                res["probes"].append({"t_send": t0, "t_recv": t1, "latency_s": t1 - t0,
                                      "arch": arch, "error": err, "task": data.get("t")})
            if err or t1 - t0 > 1.0:
                log(f"probe arch={arch} {(t1 - t0) * 1e3:.0f} ms {err or ''}")
            stop.wait(max(0.0, args.probe - (t1 - t0)))

    runtime = tsr.EndpointRuntime()
    runtime.start(wait=True)
    dt = mon = None
    threads = []
    try:
        t0 = time.time()
        dt = runtime.get_plugin(tsr.DT_HOST, "dt", config=session_config)
        sid = dt.sid
        res["sid"] = sid
        save()   # the sid on disk at once: run_r11.sh closes the session on abort
        rec.event("session", sid=sid, s=time.time() - t0)
        twin = dt.create_twin()
        res["twin"] = twin
        mon = pl.Monitor(pa, runtime, sid, twin, rec)
        mon.start()
        threads.append(mon)
        deadline = args.start_deadline or (time.time() + args.up_timeout)
        while time.time() < deadline and len(mon.active_pilots()) < args.pilots:
            time.sleep(1.0)
        live = mon.active_pilots()
        rec.event("pilots_up", s=time.time() - t0,
                  pilots=[x["child_endpoint_name"] for x in live])
        if len(live) < args.pilots:
            raise RuntimeError(f"only {len(live)} of {args.pilots} pilots came up")

        field = dt.package(tsr.WindFieldAgent, config)
        sink = dt.package(tsr.CUPS_Sink, config)
        learner = dt.package(tsr.WindTrendLearner, learn_backend="learning")
        base_profiler = dt.package(tsr.ProfilerInvestigator,
                                   playground + "/profiler/nersc_profiler")
        pi_profiler = dt.package(tsr.EndpointInvestigator, "pi",
                                 playground + "/profiler/pi_profiler")
        dt.add_input(twin, tsr.DAVIS_WIND_SENSOR, tsr.DAVIS_CHANNEL)
        dt.add_agent(twin, field, tsr.DAVIS_WIND_SENSOR, tsr.WIND_FIELD)
        dt.add_task(twin, sink, tsr.WIND_FIELD, NULL_DTYPE)
        dt.add_investigator(twin, base_profiler, tsr.TASK_DESCRIPTION_DTYPE,
                            tsr.PROFILE_RESULTS)
        dt.add_investigator(twin, pi_profiler, tsr.PROFILE_RESULTS,
                            tsr.PI_PREDICT_RUNTIME)
        dt.add_investigator(twin, learner, tsr.DAVIS_WIND_SENSOR, tsr.WIND_TREND)
        t_start = time.time()
        dt.start(twin)
        res["t_twin_start"] = t_start
        rec.event("twin_started", twin=twin)

        th = threading.Thread(target=prober, args=(dt, twin), daemon=True)
        th.start()

        def states():
            while not stop.is_set():
                try:
                    info = dt.twin(twin)
                    with lock:
                        res["states"].append({"t": time.time(), "state": info.get("state"),
                                              "calls": info.get("calls"),
                                              "last_error": info.get("last_error")})
                except Exception as exc:
                    log(f"twin state: {exc}")
                save()
                stop.wait(10)
        ts = threading.Thread(target=states, daemon=True)
        ts.start()

        # wait for the pre-warm and the first model answer
        deadline = t_start + args.max_wait_model
        t_model = None
        while time.time() < deadline:
            with lock:
                hit = [x for x in res["probes"] if x["arch"] in ("fno", "pinn", "pcr")]
            if hit:
                t_model = hit[0]["t_recv"]
                break
            time.sleep(2.0)
        rec.event("first_model_answer", s=(t_model - t_start) if t_model else None)
        if t_model is None:
            raise RuntimeError("no model answer within --max-wait-model")
        t_first_kill = max(t_start + args.warmup, t_model + args.after_model)
        time.sleep(max(0.0, t_first_kill - time.time()))
        res["t_window_start"] = t_window = time.time() - min(args.after_model, 120.0)

        for k in range(args.cycles):
            live = mon.active_pilots()
            if args.wait_full:
                # pilots also end otherwise (walltime, preemption): before a
                # kill, wait until the pool has been full for --full-stable s,
                # however often a pilot drops meanwhile (bounded by
                # 2 x --up-timeout)
                t_w = time.time()
                deadline = t_w + 2 * args.up_timeout
                full_since, drops, was_full = None, 0, len(live) >= args.pilots
                while time.time() < deadline:
                    full = len(mon.active_pilots()) >= args.pilots
                    if full and full_since is None:
                        full_since = time.time()
                    elif not full:
                        drops += was_full
                        full_since = None
                    was_full = full
                    if full_since is not None and \
                            time.time() - full_since >= args.full_stable:
                        break
                    time.sleep(1.0)
                live = mon.active_pilots()
                if time.time() - t_w > args.full_stable + 5:
                    rec.event("cycle_wait_full", cycle=k, live=len(live),
                              waited_s=time.time() - t_w, drops=drops)
            if len(live) < 2:
                raise RuntimeError(f"cycle {k}: only {len(live)} live pilot(s)")
            ep, job = live[0]["child_endpoint_name"], live[0].get("psij_job_id")
            before = set(mon.pilot_recs)
            cyc = {"cycle": k, "endpoint": ep, "job": job, "t_window_start": t_window,
                   "t_kill": time.time()}
            rec.event("kill", cycle=k, endpoint=ep, job=job)
            cyc["kill_cmd_s"] = pl.run_cmd(args.kill_cmd, ep, job)
            time.sleep(args.observe)
            cyc["t_observe_end"] = time.time()
            deadline = time.time() + args.up_timeout
            while time.time() < deadline and len(mon.active_pilots()) < args.pilots:
                time.sleep(1.0)
            new = [x for pid, x in mon.pilot_recs.items()
                   if pid not in before and x.get("active_at")]
            cyc["replacement"] = [{"pid": x["pid"], "endpoint": x.get("child_endpoint_name"),
                                   "submitted_s": x["submitted_at"] - cyc["t_kill"],
                                   "active_s": x["active_at"] - cyc["t_kill"]} for x in new]
            cyc["rejoined"] = len(mon.active_pilots()) >= args.pilots
            cyc["rejoin_s"] = min((r["active_s"] for r in cyc["replacement"]), default=None)
            rec.event("rejoin", cycle=k, rejoined=cyc["rejoined"], s=cyc["rejoin_s"])
            cyc["t_restart"] = time.time()
            time.sleep(args.settle)
            cyc["t_settle_end"] = time.time()
            t_window = time.time() - args.settle
            res["cycles"].append(cyc)
            save()
        time.sleep(args.tail)
        rec.event("done")
    except Exception as exc:
        rec.event("harness_error", error=f"{type(exc).__name__}: {exc}"[:1000])
        res["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        end_t = time.time()
        stop.set()
        for t in threads:
            t.stop_evt.set()
        time.sleep(2)
        tasks = dict(rec.tasks)
        if mon is not None:
            try:
                res["pool_final"] = mon.pool_detail()
                for t in res["pool_final"].get("recent_tasks") or []:
                    tasks[t["task_id"]] = t
            except Exception as exc:
                res["pool_final_error"] = str(exc)
        if dt is not None and "twin" in res:
            try:
                res["twin_final"] = dt.twin(res["twin"])
            except Exception as exc:
                res["twin_final_error"] = str(exc)
        with lock:
            probes = list(res["probes"])
        cycles = []
        for c in res["cycles"]:
            ep, tk = c["endpoint"], c["t_kill"]
            sus = pl.first_event(rec, "liveness", tk, endpoint=ep, liveness="suspect")
            lost = pl.first_event(rec, "liveness", tk, endpoint=ep, liveness="lost") \
                or pl.first_event(rec, "liveness", tk, endpoint=ep, liveness="absent")
            t_lost = lost["t"] if lost else tk
            t_mid = min(c["t_restart"], t_lost + 5.0)
            cycles.append({
                **c,
                "kill_utc": pl.utc(tk),
                "suspect_s": sus["t"] - tk if sus else None,
                "lost_s": lost["t"] - tk if lost else None,
                "before": probe_stats(probes, max(c["t_window_start"], tk - 120.0), tk),
                "during": probe_stats(probes, tk, t_mid),
                "after_lost": probe_stats(probes, t_mid, c["t_restart"]),
                "after_rejoin": probe_stats(probes, c["t_restart"], c["t_settle_end"]),
                "around_kill_max_gap_s": probe_stats(probes, tk - 5.0,
                                                     c["t_restart"])["max_gap_s"],
                "twin_states": [e for e in rec.events if e["kind"] == "twin_state"
                                and tk <= e["t"] <= c["t_settle_end"]],
            })
        res["cycles"] = cycles
        ws = res.get("t_window_start")
        res["totals"] = {
            "probes": len(probes),
            "probes_ok": len([x for x in probes if not x["error"]]),
            "window": probe_stats(probes, ws, end_t) if ws else None,
            "all": probe_stats(probes, res.get("t_twin_start", 0), end_t),
            "tasks_seen": len(tasks),
            "tasks_requeued": len([t for t in tasks.values() if (t.get("requeues") or 0) > 0]),
            "tasks_failed": len([t for t in tasks.values() if t.get("state") == "FAILED"]),
            "twin_state_final": (res.get("twin_final") or {}).get("state"),
        }
        res["events"] = rec.events
        res["tasks"] = list(tasks.values())
        save()
        log("totals " + json.dumps(res["totals"], default=str)[:1500])
        if dt is not None:
            try:
                for t in dt.twin_list():
                    dt.twin_close(t["twin_id"])
                dt.unregister_session()
            except Exception as exc:
                log(f"teardown: {exc}")
        runtime.stop()
    return 0 if "error" not in res else 1


if __name__ == "__main__":
    sys.exit(main())
