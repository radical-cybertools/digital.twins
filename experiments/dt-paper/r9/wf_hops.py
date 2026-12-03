#!/usr/bin/env python3
"""Round 9, R9-5: per-hop segments of a traced WindField run, per N.

    python r9/wf_hops.py --run RUNDIR --markers 'LOAD-PREFIX' --seconds 60 \
        --clock C1.json [--clock-after C2.json] --broker-host N0 --endpoint-host N1 \
        --n 64,96,128 --out PREFIX     (writes PREFIX-N<n>.md / .json)

Window per N: the measured window [t_meas, t_meas + seconds] from the
--load-marker files.  Two paths:
  probe  broker twin_call in -> response sent (by corr_id): the time the
         request spends in the broker and the DT service (probes are one in
         flight per twin; the client side is in the bench JSON)
  task   per uid on the inference endpoint: DT-side batch send start (broker)
         -> endpoint submit in -> handed to a worker -> result back in the
         endpoint -> notification queued -> flushed -> broker event in ->
         DT-side task complete; endpoint times moved onto node 0's clock.
"""
import argparse
import bisect
import collections
import glob
import json
import os
import statistics

from hop_table import offsets, hop_rows, prof_rows, pct  # noqa: E402

TASK = [("t1", "DT batch send start -> endpoint submit in", "sb_in", "ep_in"),
        ("t2", "endpoint submit in -> handed to a worker", "ep_in", "dn_send"),
        ("t3", "handed -> result back in endpoint (task incl.)", "dn_send", "dn_done"),
        ("t4", "result -> notification queued", "dn_done", "q_in"),
        ("t5", "queued -> flushed", "q_in", "flush"),
        ("t6", "flushed -> broker event in", "flush", "ev_in"),
        ("t7", "event in -> DT-side task complete", "ev_in", "complete")]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--run", required=True)
    a.add_argument("--markers", required=True)
    a.add_argument("--seconds", type=float, default=60)
    a.add_argument("--clock")
    a.add_argument("--clock-after")
    a.add_argument("--broker-host", required=True)
    a.add_argument("--endpoint-host", required=True)
    a.add_argument("--n", default="64,96,128")
    a.add_argument("--out", required=True)
    args = a.parse_args()
    off = offsets([args.clock, args.clock_after]).get(args.endpoint_host, 0.0)
    b = hop_rows(args.run, args.broker_host)
    e = [(t - off, p, ph, k, x) for t, p, ph, k, x in hop_rows(args.run, args.endpoint_host)]
    req_in, resp_out = {}, {}
    for t, p, ph, k, x in b:
        if p == "broker_route_request" and "twin_call" in x and k not in req_in:
            req_in[k] = t
        elif p == "broker_dispatch_to_host" and ph == "out":
            resp_out[k] = t
    first = {}
    for t, p, ph, k, x in b + e:
        if p in ("rh_orbit_send_batch", "ep_submit_tasks", "dn_send", "dn_on_done",
                 "ep_queue_notification", "broker_event_ingest") and k:
            first.setdefault((p, ph), {}).setdefault(k, t)
    flushes = sorted(t for t, p, ph, k, x in e if p == "ep_flush_notifications")
    cprof = os.path.join(args.run, "broker", "client.task.prof")
    complete = {}
    for t, ev, uid in prof_rows(cprof):
        if ev == "task_complete":
            complete.setdefault(uid, t)
    rep = {}
    for n in [int(x) for x in args.n.split(",") if x]:
        mf = f"{args.markers}.n{n}"
        if not os.path.exists(mf):
            continue
        t0 = float(open(mf).read().split()[0])
        t1 = t0 + args.seconds
        probe = [(resp_out[c] - t) * 1e3 for c, t in req_in.items() if t0 <= t <= t1 and c in resp_out]
        segs = collections.defaultdict(list)
        uids = [u for u, t in first.get(("ep_queue_notification", "in"), {}).items() if t0 <= t <= t1]
        for u in uids:
            pts = {"sb_in": first.get(("rh_orbit_send_batch", "in"), {}).get(u),
                   "ep_in": first.get(("ep_submit_tasks", "in"), {}).get(u),
                   "dn_send": first.get(("dn_send", "in"), {}).get(u),
                   "dn_done": first.get(("dn_on_done", "in"), {}).get(u),
                   "q_in": first.get(("ep_queue_notification", "in"), {}).get(u),
                   "ev_in": first.get(("broker_event_ingest", "in"), {}).get(u),
                   "complete": complete.get(u)}
            if pts["q_in"] is not None:
                j = bisect.bisect_left(flushes, pts["q_in"])
                pts["flush"] = flushes[j] if j < len(flushes) else None
            for name, _, a0, a1 in TASK:
                if pts.get(a0) is not None and pts.get(a1) is not None:
                    segs[name].append((pts[a1] - pts[a0]) * 1e3)
            if pts.get("sb_in") is not None and pts.get("complete") is not None:
                segs["task total"].append((pts["complete"] - pts["sb_in"]) * 1e3)
        tab = {"probe in broker (twin_call in -> response sent)": {
            "n": len(probe), "p50_ms": statistics.median(probe) if probe else None,
            "p90_ms": pct(probe, 0.9), "p99_ms": pct(probe, 0.99)}}
        for name, desc, _, _ in TASK + [("task total", "DT batch send -> DT complete", "", "")]:
            xs = segs.get(name, [])
            if xs:
                tab[f"{name} {desc}"] = {"n": len(xs), "p50_ms": statistics.median(xs),
                                         "p90_ms": pct(xs, 0.9), "p99_ms": pct(xs, 0.99)}
        rep[n] = {"window": [t0, t1], "tasks": len(uids), "twin_calls": len(probe),
                  "segments": tab, "endpoint_offset_s": off}
        with open(f"{args.out}-N{n}.md", "w") as f:
            f.write(f"# WindField hops at N = {n} ({len(uids)} inference tasks, {len(probe)} twin calls "
                    f"in the measured window)\n\n| segment | n | p50 ms | p90 ms | p99 ms |\n|---|---|---|---|---|\n")
            for k, v in tab.items():
                if v["p50_ms"] is not None:
                    f.write(f"| {k} | {v['n']} | {v['p50_ms']:.2f} | {v['p90_ms']:.2f} | {v['p99_ms']:.2f} |\n")
        json.dump(rep[n], open(f"{args.out}-N{n}.json", "w"), indent=1)
    for n, r in rep.items():
        print(f"N={n}: tasks {r['tasks']} calls {r['twin_calls']}")
        for k, v in r["segments"].items():
            if v["p50_ms"] is not None:
                print(f"   {k[:60]:60s} p50 {v['p50_ms']:8.2f} p90 {v['p90_ms']:8.2f} p99 {v['p99_ms']:8.2f}")


if __name__ == "__main__":
    raise SystemExit(main())
