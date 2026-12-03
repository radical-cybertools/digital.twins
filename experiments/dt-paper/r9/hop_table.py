#!/usr/bin/env python3
"""Round 9: join a traced closed-loop run into per-hop segments (R9-2 s1..s15).

    python r9/hop_table.py --run RUNDIR --trace 'TRACE-N{n}.csv' --clock CLOCK.json \
        [--clock-after CLOCK2.json] --broker-host N0 --endpoint-host N1 --client-host N2 \
        --n 16,64,256 --out hops   (writes hops-N<n>.md and hops-N<n>.json)

Sources (all `time.time()` epochs):
  client  TRACE (bench_engine.py --trace): twin_id, send, recv, the answer's
          svc_t0/svc_t1 (DT service, broker process), t0/t1/pid (worker)
  broker  RUNDIR/hop-<N0>-*.csv (r9/hoptrace.py): broker_route_request in
          (corr_id, path with the twin id), broker_dispatch_to_host out,
          rh_orbit_send_batch in/out (uids), broker_event_ingest (uids)
          RUNDIR/broker/client.task.prof: task_complete (uid)
          RUNDIR/broker/broker.prof: broker_event_in/out (seq)
  endpoint RUNDIR/hop-<N1>-*.csv: ep_submit_tasks in/out, dn_send, dn_on_done,
          ep_queue_notification (uid, t0/pid of the return value),
          ep_flush_notifications
Joins: client row -> broker twin_call (twin id, first route_request of that
twin after the send) -> corr_id -> dispatch out; client row -> worker (t0,
pid) -> endpoint notification uid -> every uid-keyed point.  Endpoint and
client times are moved onto node 0's clock with the measured offsets (mean
of before/after when both are given).
"""
import argparse
import bisect
import collections
import csv
import glob
import json
import os
import re
import statistics

# Contiguous chain (sums to the total).  No DT-side `task_submit` event exists
# in rhapsody 5abecd6, so the task's spec s3+s4 is one segment (s3-4) here,
# ending when OrbitExecutionBackend._send_batch starts; spec s5 is s5 (batch
# send start -> endpoint submit in).  ACK (send start -> the submit's HTTP
# answer back in the broker) overlaps s5-s7 and is reported apart.
SEG = [
    ("s1", "client send -> broker twin_call in", "send", "b_in"),
    ("s2", "broker in -> DT service in", "b_in", "svc_t0"),
    ("s3-4", "DT in -> batch send start", "svc_t0", "sb_in"),
    ("s5", "batch send start -> endpoint submit in", "sb_in", "ep_in"),
    ("s6", "endpoint submit in -> handed to a worker", "ep_in", "dn_send"),
    ("s7", "handed -> task start", "dn_send", "t0"),
    ("s8", "task", "t0", "t1"),
    ("s9", "task end -> result in endpoint", "t1", "dn_done"),
    ("s10a", "result in endpoint -> notification queued", "dn_done", "q_in"),
    ("s10b", "queued -> notification flushed", "q_in", "flush"),
    ("s11", "flushed -> broker event in", "flush", "ev_in"),
    ("s12", "event in -> DT-side task complete", "ev_in", "complete"),
    ("s13", "complete -> DT service out", "complete", "svc_t1"),
    ("s14", "DT out -> response sent", "svc_t1", "b_out"),
    ("s15", "response sent -> client receive", "b_out", "recv"),
]
EXTRA = [("ack", "batch send start -> submit answered (overlaps s5-s7)", "sb_in", "sb_out")]


def offsets(paths):
    off = collections.defaultdict(list)
    for p in paths:
        if p and os.path.exists(p):
            for x in json.load(open(p))["peers"]:
                off[x["host"]].append(x["offset_s"])
    return {h: statistics.mean(v) for h, v in off.items()}


def hop_rows(run, host):
    rows = []
    for p in glob.glob(os.path.join(run, f"hop-{host}*-*.csv")) + \
            glob.glob(os.path.join(run, "*", f"hop-{host}*-*.csv")):
        with open(p) as f:
            for line in f:
                if line.startswith("#") or line.startswith("t,"):
                    continue
                parts = line.rstrip("\n").split(",", 4)
                if len(parts) == 5:
                    rows.append((float(parts[0]), parts[1], parts[2], parts[3], parts[4]))
    return rows


def prof_rows(path):
    rows = []
    for p in glob.glob(path):
        with open(p) as f:
            for line in f:
                if line.startswith("#"):
                    continue
                x = line.rstrip("\n").split(",")
                if len(x) >= 7:
                    try:
                        rows.append((float(x[0]), x[1], x[4]))
                    except ValueError:
                        pass
    return rows


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--run", required=True)
    a.add_argument("--trace", required=True)
    a.add_argument("--clock")
    a.add_argument("--clock-after")
    a.add_argument("--broker-host", required=True)
    a.add_argument("--endpoint-host", required=True)
    a.add_argument("--client-host", required=True)
    a.add_argument("--n", default="16,64,256,512,1024")
    a.add_argument("--out", required=True)
    args = a.parse_args()
    off = offsets([args.clock, args.clock_after])
    o_ep = off.get(args.endpoint_host, 0.0)
    o_cl = off.get(args.client_host, 0.0) if args.client_host != args.broker_host else 0.0

    b = hop_rows(args.run, args.broker_host)
    e = [(t - o_ep, p, ph, k, x) for t, p, ph, k, x in hop_rows(args.run, args.endpoint_host)]
    # broker: twin_call requests per twin id (time-sorted), dispatch out by corr_id
    req_by_twin = collections.defaultdict(list)
    out_by_corr = {}
    for t, p, ph, k, x in b:
        if p == "broker_route_request":
            m = re.search(r"twin_call/[^/ ]+/([0-9a-zA-Z_.\-]+)", x)
            if m:
                req_by_twin[m.group(1)].append((t, k))
        elif p == "broker_dispatch_to_host" and ph == "out":
            out_by_corr[k] = t
    for v in req_by_twin.values():
        v.sort()
    first = {}  # (point, phase) -> uid -> first time

    def put(point, phase, uid, t):
        d = first.setdefault((point, phase), {})
        if uid and uid not in d:
            d[uid] = t

    for t, p, ph, k, x in b + e:
        if p in ("rh_orbit_send_batch", "ep_submit_tasks", "dn_send", "dn_on_done",
                 "ep_queue_notification", "broker_event_ingest"):
            put(p, ph, k, t)
    # worker (t0, pid) -> uid, from the endpoint's notifications
    uid_by_task = {}
    for t, p, ph, k, x in e:
        if p == "ep_queue_notification":
            m = re.search(r"t0=([0-9.]+);pid=(\d+)", x)
            if m:
                uid_by_task[(round(float(m.group(1)), 6), int(m.group(2)))] = k
    flushes = sorted(t for t, p, ph, k, x in e if p == "ep_flush_notifications")
    complete = {}
    cprof = os.path.join(args.run, "broker", "client.task.prof")
    if not os.path.exists(cprof):
        cprof = os.path.join(args.run, "client.task.prof")
    for t, ev, uid in prof_rows(cprof):
        if ev == "task_complete" and uid not in complete:
            complete[uid] = t

    report = {}
    for n in [int(x) for x in args.n.split(",") if x]:
        tp = args.trace.replace("{n}", str(n))
        if not os.path.exists(tp):
            continue
        segs = collections.defaultdict(list)
        joined = 0
        rows = list(csv.DictReader(open(tp)))
        for r in rows:
            if not r.get("t0"):
                continue
            pts = {"send": float(r["send"]) - o_cl, "recv": float(r["recv"]) - o_cl,
                   "svc_t0": float(r["svc_t0"]), "svc_t1": float(r["svc_t1"]),
                   "t0": float(r["t0"]) - o_ep, "t1": float(r["t1"]) - o_ep}
            reqs = req_by_twin.get(r.get("twin_id", ""), [])
            # one request in flight per twin: its call is the first one at
            # or after the send (tolerance: clock offset error, 3 ms)
            i = bisect.bisect_left(reqs, (pts["send"] - 0.003, ""))
            if i < len(reqs) and reqs[i][0] <= pts["recv"]:
                pts["b_in"] = reqs[i][0]
                if reqs[i][1] in out_by_corr:
                    pts["b_out"] = out_by_corr[reqs[i][1]]
            uid = uid_by_task.get((round(float(r["t0"]), 6), int(r["pid"])))
            if uid:
                joined += 1
                for key, (pp, ph) in {"sb_in": ("rh_orbit_send_batch", "in"),
                                      "sb_out": ("rh_orbit_send_batch", "out"),
                                      "ep_in": ("ep_submit_tasks", "in"),
                                      "dn_send": ("dn_send", "in"),
                                      "dn_done": ("dn_on_done", "in"),
                                      "q_in": ("ep_queue_notification", "in"),
                                      "ev_in": ("broker_event_ingest", "in")}.items():
                    v = first.get((pp, ph), {}).get(uid)
                    if v is not None:
                        pts[key] = v
                if "q_in" in pts:
                    j = bisect.bisect_left(flushes, pts["q_in"])
                    if j < len(flushes):
                        pts["flush"] = flushes[j]
                if uid in complete:
                    pts["complete"] = complete[uid]
            for name, _, a0, a1 in SEG + EXTRA:
                if a0 in pts and a1 in pts:
                    segs[name].append((pts[a1] - pts[a0]) * 1e3)
            segs["total"].append((pts["recv"] - pts["send"]) * 1e3)
        tot50 = statistics.median(segs["total"]) if segs["total"] else None
        tab = {}
        for name, desc, _, _ in SEG + EXTRA + [("total", "client send -> receive", "", "")]:
            xs = segs.get(name, [])
            if xs:
                tab[name] = {"desc": desc, "n": len(xs), "p50_ms": statistics.median(xs),
                             "p90_ms": pct(xs, 0.9),
                             "share_of_p50": statistics.median(xs) / tot50 if tot50 else None}
        report[n] = {"rows": len(rows), "uid_joined": joined, "segments": tab,
                     "offsets_s": {"endpoint": o_ep, "client": o_cl}}
        with open(f"{args.out}-N{n}.md", "w") as f:
            f.write(f"# hops at N = {n} ({len(rows)} requests, {joined} joined by uid)\n\n"
                    f"clock offsets vs node 0: endpoint {o_ep * 1e3:+.3f} ms, client {o_cl * 1e3:+.3f} ms\n\n"
                    "| seg | from -> to | n | p50 ms | p90 ms | share of total p50 |\n|---|---|---|---|---|---|\n")
            for name, v in tab.items():
                sh = f"{v['share_of_p50'] * 100:.0f}%" if v["share_of_p50"] is not None else ""
                f.write(f"| {name} | {v['desc']} | {v['n']} | {v['p50_ms']:.3f} | {v['p90_ms']:.3f} | {sh} |\n")
        json.dump(report[n], open(f"{args.out}-N{n}.json", "w"), indent=1)
        print(f"N={n}: {len(rows)} rows, {joined} joined; total p50 {tot50}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
