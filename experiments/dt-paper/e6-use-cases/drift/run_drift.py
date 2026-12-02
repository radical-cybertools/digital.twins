#!/usr/bin/env python3
"""Drift study: does the WindField twin react to model drift?

One run = one in-process `DTRuntime` (as e1 / e4 run it: embedded ZMQ
stream broker, two local spawn pools as the inference and learning
engines) with the WindField graph from drift_components.py, fed by a
replayed 1 Hz reading stream on a channel (`ChannelPublisher`, as
xGFabric's sensor publisher).  At reading `--change` the wind direction
shifts from 270 to 90 degrees (wf_drift.make_stream), so every surrogate
trained before it is wrong.

Both variants see the same stream per repeat (same seed):
  paper   cadence retraining every 16 readings, runtime selector
  drift   error signal, lowest-error selector, retrain on threshold

Measured per run from the answers that reach the Sink (scored by the
harness against the stations' truth, the same way for both variants) and
from the agent's event log; see `analyse`.

    python run_drift.py --repeats 3 --out results/drift/drift-<date>.json
"""

import argparse
import asyncio
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import drift_components as dc  # noqa: E402
import wf_drift as wf  # noqa: E402

from radical.asyncflow import WorkflowEngine  # type: ignore  # noqa: E402
from rhapsody.backends.execution.concurrent import ConcurrentExecutionBackend  # noqa: E402

from digitaltwin import DTRuntime, ZMQ_BrokerProcess, connect_stream_client  # noqa: E402
from digitaltwin.streaming import ChannelPublisher, PubSubConfig  # noqa: E402

CHANNEL = "xgf/davis-drift"


def git(path, *cmd):
    try:
        return subprocess.check_output(["git", "-C", str(path), *cmd], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:
        return None


async def one_run(args, mode, seed, run_dir):
    readings, truth = wf.make_stream(seed, args.readings, args.change)
    model_dir = run_dir / f"models-{mode}-{seed}"
    model_dir.mkdir(parents=True, exist_ok=True)

    broker = ZMQ_BrokerProcess()
    pub_addr, sub_addr = await broker.start()
    ctx = get_context("spawn")
    inf = ConcurrentExecutionBackend(ProcessPoolExecutor(args.inf_workers, mp_context=ctx),
                                     name="inference")
    lrn = ConcurrentExecutionBackend(ProcessPoolExecutor(args.learn_workers, mp_context=ctx),
                                     name="learning")
    inf, lrn = await inf, await lrn
    flow = await WorkflowEngine.create(backend=[inf, lrn], work_dir=str(run_dir))
    stream = await connect_stream_client(f"drift-{mode}-{seed}", pub_addr, sub_addr)
    rt = DTRuntime(flow, stream)
    agent = dc.WindAgent(flow, mode, tau=args.tau, model_dir=str(model_dir), every=args.every,
                         window=args.window, R=args.rolling, sim_s=args.sim_s,
                         train_s=args.train_s, min_new=args.min_new)
    sink = dc.Sink(flow)
    bind = rt.add_input(dc.DAVIS, CHANNEL)
    rt.add_agent(agent, dc.DAVIS, dc.FIELD)
    rt.add_investigator(dc.TrendLearner(flow), dc.DAVIS, dc.TREND)
    rt.add_investigator(sink, dc.FIELD, dc.STATS)
    if bind is not None:
        await bind
    rt.start()

    pub = await ChannelPublisher.open(CHANNEL, config=PubSubConfig(None, pub_addr, sub_addr,
                                                                   kind="zmq"))
    sent = {}
    t_start = time.time()
    try:
        for k, r in enumerate(readings):
            delay = t_start + k * args.interval - time.time()
            if delay > 0:
                await asyncio.sleep(delay)
            r = dict(r, t_pub=time.time())
            sent[k] = r["t_pub"]
            await pub.publish(r)
            if k % 40 == 0:
                print(f"[{mode} s{seed}] reading {k} answers {len(sink.records)} "
                      f"state {rt.state}", flush=True)
            if str(rt.state) == "failed":
                raise RuntimeError(f"twin failed: {rt.last_error}")
        await asyncio.sleep(args.drain)
    finally:
        state, last_error = str(rt.state), rt.last_error
        await pub.close()
        await rt.stop()
        await flow.shutdown()
        await broker.stop()

    return {"mode": mode, "seed": seed, "state": state, "last_error": last_error,
            "sent": sent, "answers": list(sink.records), "events": list(agent.events),
            "truth": truth, "readings": readings}


def rolling(xs, w):
    return [float(np.mean(xs[max(0, i - w + 1):i + 1])) for i in range(len(xs))]


def analyse(run, args):
    """Per-run numbers.  Times are seconds after the change reading was published."""
    C, sent, truth = args.change, run["sent"], run["truth"]
    t_c = sent[C]
    ans = {}
    for a in run["answers"]:
        if a.get("seq") is not None and a["seq"] not in ans:
            ans[a["seq"]] = a
    seqs = sorted(s for s in ans if ans[s]["stations"] is not None)
    err = {s: float(np.mean(np.abs(np.array(ans[s]["stations"]) - np.array(truth[s]))))
           for s in seqs}
    es = [err[s] for s in seqs]
    roll = dict(zip(seqs, rolling(es, args.score_window)))

    pre = [roll[s] for s in seqs if C - 60 <= s < C]
    pre_level = statistics.median(pre)
    thr_rec = args.recover * pre_level

    def t_of(s):
        return ans[s]["t_arrive"] - t_c

    cross = next((s for s in seqs if s >= C and roll[s] > args.tau), None)
    post = [s for s in seqs if s >= C]
    peak = max((roll[s] for s in post), default=None)
    recovered = None
    for i, s in enumerate(post):
        nxt = post[i:i + args.sustain]
        if s > (cross or C) and len(nxt) == args.sustain and all(roll[x] <= thr_rec for x in nxt):
            recovered = s
            break

    ev = run["events"]
    triggers = [e for e in ev if e["kind"] == "trigger" and e["t"] >= t_c]
    pubs = [e for e in ev if e["kind"] == "publish"]
    post_pubs = [e for e in pubs if e["t_b0"] >= t_c]
    first_pub = min(post_pubs, key=lambda e: e["t"]) if post_pubs else None
    # first answer served by a model whose burst started after the change
    used = next((s for s in sorted(ans) if s >= C and ans[s].get("t_b0")
                 and ans[s]["t_b0"] >= t_c), None)

    def share(lo, hi):
        xs = [ans[s]["arch"] for s in ans if lo <= s < hi]
        return {a: round(xs.count(a) / len(xs), 3) for a in sorted(set(xs))} if xs else {}

    n = args.readings
    bins = [{"seqs": [lo, min(lo + 20, n)], **share(lo, lo + 20)} for lo in range(0, n, 20)]

    # answers during bursts vs outside (latency = reading published -> answer at Sink)
    bursts = []
    for e in pubs:
        bursts.append((e["t_b0"], e["t_b0"] + e["burst_s"]))
    lat_in, lat_out = [], []
    for s, a in ans.items():
        lat = a["t_arrive"] - sent[s]
        t = sent[s]
        (lat_in if any(b0 <= t <= b1 for b0, b1 in bursts) else lat_out).append(lat)

    def pct(xs, q):
        xs = sorted(xs)
        return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None

    retrains = {}
    for e in pubs:
        k = f"{e['arch']}:{e['trigger']}"
        retrains[k] = retrains.get(k, 0) + 1
    sims = sum(e["sims"] for e in ev if e["kind"] == "burst_start")

    def after(e):
        return round(e - t_c, 2) if e is not None else None

    return {
        "mode": run["mode"], "seed": run["seed"], "state": run["state"],
        "last_error": run["last_error"],
        "pre_level_mps": round(pre_level, 4),
        "post_peak_mps": round(peak, 4) if peak is not None else None,
        "mean_err_pre_60": round(float(np.mean([err[s] for s in seqs if C - 60 <= s < C])), 4),
        "mean_err_post_0_30": round(float(np.mean([err[s] for s in seqs if C <= s < C + 30])), 4),
        "mean_err_post_30_end": round(float(np.mean([err[s] for s in seqs if s >= C + 30])), 4),
        "mean_err_post_all": round(float(np.mean([err[s] for s in seqs if s >= C])), 4),
        "answer_error_crosses_tau_s": t_of(cross) if cross is not None else None,
        "detection_s": after(triggers[0]["t"]) if triggers else None,
        "detection_reading": (triggers[0]["scored"] - C) if triggers else None,
        "detected_by": triggers[0]["arch"] if triggers else None,
        "first_post_change_publish_s": after(first_pub["t"]) if first_pub else None,
        "first_post_change_publish": ({k: first_pub[k] for k in ("arch", "v", "trigger",
                                       "n_train", "trained_upto", "burst_s")}
                                      if first_pub else None),
        "retrained_model_used_s": t_of(used) if used is not None else None,
        "retrained_model_used_arch": ans[used]["arch"] if used is not None else None,
        "recovery_s": t_of(recovered) if recovered is not None else None,
        "recovery_reading": (recovered - C) if recovered is not None else None,
        "recover_threshold_mps": round(thr_rec, 4),
        "selected_share": {"pre_40": share(C - 40, C), "post_0_40": share(C, C + 40),
                           "post_40_end": share(C + 40, n)},
        "selected_bins": bins,
        "retrains": retrains,
        "retrains_pre": sum(1 for e in pubs if e["t"] < t_c),
        "retrains_post": sum(1 for e in pubs if e["t"] >= t_c),
        "simulations": sims,
        "readings_sent": len(run["sent"]),
        "answers": len(ans),
        "answers_na": sum(1 for a in ans.values() if a["stations"] is None),
        "lost": len(run["sent"]) - len(ans),
        "late_gt_1s": sum(1 for s, a in ans.items() if a["t_arrive"] - sent[s] > 1.0),
        "late_gt_1s_seqs": sorted(s for s, a in ans.items() if a["t_arrive"] - sent[s] > 1.0),
        "false_triggers_pre": sum(1 for e in ev if e["kind"] == "trigger" and e["t"] < t_c),
        "latency_ms_in_burst": {"n": len(lat_in), "p50": pct(lat_in, .5) and pct(lat_in, .5) * 1e3,
                                "p99": pct(lat_in, .99) and pct(lat_in, .99) * 1e3,
                                "max": max(lat_in) * 1e3 if lat_in else None},
        "latency_ms_outside": {"n": len(lat_out), "p50": pct(lat_out, .5) and pct(lat_out, .5) * 1e3,
                               "p99": pct(lat_out, .99) and pct(lat_out, .99) * 1e3,
                               "max": max(lat_out) * 1e3 if lat_out else None},
        "rolling_error": [[s, round(roll[s], 4)] for s in seqs],
    }


def provenance(args):
    pins = {}
    if args.src:
        pf = Path(args.src) / "PINS"
        if pf.exists():
            pins = dict(line.split() for line in pf.read_text().splitlines() if line.strip())
    import digitaltwin
    import radical.asyncflow
    import radical.orbit
    import rhapsody
    return {
        "experiment": "E6 drift: WindField twin reacting to model drift (laptop)",
        "harness": str(HERE.relative_to(HERE.parents[3])),
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "host": socket.gethostname(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pinned_sources": pins,
        "imported_from": {m.__name__: m.__file__ for m in (digitaltwin, radical.asyncflow,
                                                           radical.orbit, rhapsody)},
        "harness_repo_head": git(HERE, "rev-parse", "HEAD"),
        "harness_dirty": bool(git(HERE, "status", "--porcelain", "--", ".")),
        "args": vars(args),
    }


async def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--seed0", type=int, default=1)
    p.add_argument("--modes", default="paper,drift")
    p.add_argument("--readings", type=int, default=330)
    p.add_argument("--change", type=int, default=168)
    p.add_argument("--interval", type=float, default=1.0, help="reading interval (s)")
    p.add_argument("--every", type=int, default=16)
    p.add_argument("--window", type=int, default=32, help="training set: last N simulations")
    p.add_argument("--rolling", type=int, default=4, help="twin's rolling error window")
    p.add_argument("--tau", type=float, default=0.25, help="error threshold (m/s)")
    p.add_argument("--min-new", type=int, default=2,
                   help="drift: unsimulated readings needed before a triggered burst")
    p.add_argument("--sim-s", type=float, default=0.25)
    p.add_argument("--train-s", type=float, default=2.0)
    p.add_argument("--inf-workers", type=int, default=4)
    p.add_argument("--learn-workers", type=int, default=8)
    p.add_argument("--score-window", type=int, default=8, help="harness's rolling window")
    p.add_argument("--recover", type=float, default=1.5,
                   help="recovered: rolling error <= this x pre-change level")
    p.add_argument("--sustain", type=int, default=8)
    p.add_argument("--drain", type=float, default=5.0)
    p.add_argument("--src", default=os.environ.get("DRIFT_SRC"))
    p.add_argument("--run-dir", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    run_dir = Path(args.run_dir)
    res = {"provenance": provenance(args), "runs": [], "raw": []}
    for rep in range(args.repeats):
        seed = args.seed0 + rep
        for mode in args.modes.split(","):
            t0 = time.time()
            run = await one_run(args, mode, seed, run_dir)
            a = analyse(run, args)
            a["wall_s"] = round(time.time() - t0, 1)
            res["runs"].append(a)
            res["raw"].append({k: run[k] for k in ("mode", "seed", "answers", "events", "sent")})
            print(f"[{mode} s{seed}] " + json.dumps({k: v for k, v in a.items() if k not in
                  ("rolling_error", "selected_bins")}), flush=True)
            Path(args.out).write_text(json.dumps(res, indent=1, default=float))
    Path(args.out).write_text(json.dumps(res, indent=1, default=float))
    print(f"results: {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
