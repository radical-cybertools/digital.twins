#!/usr/bin/env python3
"""L1 analysis: answer times per pool phase, after each join, with intervals.

    python3 analyze_l1.py results.json [more results.json ...] [--csv answers.csv]

Phases come from the dispatcher's pilot history (pool_final.pilot_history:
active_at .. finished_at of every pilot): a probe belongs to the phase given
by the number of ACTIVE pilots when it was sent ("2 pilots", "1 pilot",
"0 pilots").  Probes sent within 0-2, 2-5 and 5-10 min after a pilot became
ACTIVE while another one was active (a join) are also binned as "after
join".  Each contiguous phase segment is one repeat: the report gives the
pooled p50/p99 with a bootstrap 95 % interval over probes, and the range of
the per-segment p50/p99 over segments (segments with >= 30 answers).
"""
import argparse
import csv
import json
import random
import time


def pct(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def boot(xs, q, n=2000, seed=1):
    if len(xs) < 10:
        return None, None
    rnd = random.Random(seed)
    vals = sorted(pct([rnd.choice(xs) for _ in xs], q) for _ in range(n))
    return vals[int(0.025 * n)], vals[int(0.975 * n) - 1]


def broker_intervals(fn, offset):
    """ACTIVE intervals from the broker log: 'pilot X registered' to
    'pilot X -> FAILED|DONE' (log times are local, UTC + offset s)."""
    import calendar
    import re
    pat = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) .*pilot (p\.[0-9a-f]+) "
                     r"(registered|→ (FAILED|DONE))")
    start, iv, last = {}, [], 0
    for line in open(fn, errors="replace"):
        m = pat.match(line)
        if not m:
            continue
        t = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) - offset
        last = max(last, t)
        if m.group(3) == "registered":
            start[m.group(2)] = t
        elif m.group(2) in start:
            iv.append((start.pop(m.group(2)), t, {"pid": m.group(2), "end": m.group(4)}))
    iv += [(a, float("inf"), {"pid": p, "end": None}) for p, a in start.items()]
    return sorted(iv, key=lambda x: x[0])


def intervals(res):
    """ACTIVE intervals per pilot: the final pilot history, else the
    monitor's pilot events; an endpoint's first 'lost'/'absent' after it
    was active ends a pilot whose end the monitor missed."""
    end = max(p["t_recv"] for p in res["probes"]) if res["probes"] else 0
    pil = {p["pid"]: dict(p) for p in
           (res.get("pool_final") or {}).get("pilot_history") or []}
    ev = res.get("events") or []
    for e in ev:
        if e.get("kind") == "pilot":
            d = pil.setdefault(e["pid"], {"pid": e["pid"]})
            for k in ("active_at", "finished_at", "submitted_at", "state", "endpoint", "job"):
                if e.get(k) is not None:
                    d[k] = e[k]
            if e.get("endpoint"):
                d.setdefault("child_endpoint_name", e["endpoint"])
    iv = []
    for p in pil.values():
        a = p.get("active_at")
        if not a:
            continue
        b = p.get("finished_at")
        if not b:
            ep = p.get("child_endpoint_name")
            lost = [e["t"] for e in ev if e.get("kind") == "liveness"
                    and e.get("endpoint") == ep and e["t"] > a
                    and e.get("liveness") in ("lost", "absent")]
            b = min(lost) if lost else end
        iv.append((a, b, p))
    return sorted(iv, key=lambda x: x[0])


def n_active(iv, t):
    return sum(1 for a, b, _ in iv if a <= t < b)


def summarize(lat):
    lo50, hi50 = boot(lat, 0.5)
    lo99, hi99 = boot(lat, 0.99)
    return {"n": len(lat), "p50": pct(lat, 0.5), "p50_ci": (lo50, hi50),
            "p99": pct(lat, 0.99), "p99_ci": (lo99, hi99),
            "max": max(lat) if lat else None,
            "over_1s": sum(1 for x in lat if x > 1.0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--csv")
    ap.add_argument("--broker-log", action="append", default=[],
                    help="pilot intervals from this broker log (one per results file, same order)")
    ap.add_argument("--log-offset", type=float, default=3600.0,
                    help="broker log local time minus UTC, s (radical.3: 3600)")
    ap.add_argument("--skip", type=float, default=None,
                    help="ignore probes before this many s after twin start "
                         "(default: until the first model answer)")
    a = ap.parse_args()
    phase_lat, seg_stats, join_lat = {}, {}, {}
    rows, errors = [], 0
    for i, fn in enumerate(a.results):
        res = json.load(open(fn))
        iv = broker_intervals(a.broker_log[i], a.log_offset) \
            if i < len(a.broker_log) else intervals(res)
        probes = sorted(res["probes"], key=lambda p: p["t_send"])
        first = next((p["t_recv"] for p in probes
                      if p["arch"] in ("fno", "pinn", "pcr")), None)
        t_min = (res["t_twin_start"] + a.skip) if a.skip is not None else first
        joins = [s for s, _, _ in iv if n_active(iv, s - 1e-3) >= 1]
        seg, seg_key = [], None

        def close():
            if seg_key and len(seg) >= 30:
                seg_stats.setdefault(seg_key, []).append(
                    (pct(seg, 0.5), pct(seg, 0.99), len(seg)))
        for p in probes:
            if t_min is None or p["t_send"] < t_min:
                continue
            k = n_active(iv, p["t_send"])
            key = f"{k} pilot" + ("s" if k != 1 else "")
            if key != seg_key:
                close()
                seg, seg_key = [], key
            since = [p["t_send"] - j for j in joins if p["t_send"] >= j]
            dt = min(since) if since else None
            rows.append({"file": fn, "t_send": p["t_send"], "latency_s": p["latency_s"],
                         "arch": p["arch"], "error": p["error"] or "", "pilots": k,
                         "since_join_s": dt})
            if p["error"]:
                errors += 1
                continue
            phase_lat.setdefault(key, []).append(p["latency_s"])
            seg.append(p["latency_s"])
            if dt is not None and dt < 600:
                b = "0-2 min" if dt < 120 else "2-5 min" if dt < 300 else "5-10 min"
                join_lat.setdefault(b, []).append(p["latency_s"])
        close()
    out = {"phases": {k: summarize(v) for k, v in sorted(phase_lat.items())},
           "segments": {k: {"n": len(v), "p50_range": (min(x[0] for x in v), max(x[0] for x in v)),
                            "p99_range": (min(x[1] for x in v), max(x[1] for x in v))}
                        for k, v in seg_stats.items()},
           "after_join": {k: summarize(v) for k, v in sorted(join_lat.items())},
           "errors": errors, "answers": len(rows) - errors}
    print(json.dumps(out, indent=1, default=lambda x: round(x, 3) if isinstance(x, float) else str(x)))
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


if __name__ == "__main__":
    main()
