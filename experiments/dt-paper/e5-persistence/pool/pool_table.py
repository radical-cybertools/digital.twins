#!/usr/bin/env python3
"""E5 pool (Perlmutter): per-cycle table and per-minute numbers from pool_loss.py results.

    python pool_table.py RUN_DIR [RUN_DIR ...]      markdown to stdout

Per cycle (as the laptop study): twin states, kill -> suspect / -> lost, rejoin
(adopt) or replacement (submit: submitted / active after the kill, plus the
pilot's Slurm submit -> start when the run's ep/ files have it), answers/s and
latency p50/p99 before / during / after, largest gap around the kill,
unanswered and duplicates, requeued tasks, new models after the kill.  For a
run without kills: per-minute answers/s, latency p50/p99, models/min.
"""
import json
import statistics
import subprocess
import sys
from pathlib import Path


def f(x, d=2):
    return "-" if x is None else (f"{x:.{d}f}" if isinstance(x, float) else str(x))


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def sacct_times(jobid):
    try:
        out = subprocess.run(["sacct", "-j", str(jobid), "-X", "-n", "-P", "-o", "Submit,Start,End,State"],
                             capture_output=True, text=True, timeout=30).stdout.strip().split("|")
        return out if len(out) == 4 else None
    except Exception:
        return None


def cycles_table(run, d):
    rows = ["| cycle | endpoint | twin states | suspect s | lost s | rejoin / replacement s | ans/s b/d/a | p50 s b/d/a | p99 s b/d/a | max gap s | unanswered b/d/a | dup | requeued | models after kill |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in d["cycles"]:
        b, du, a = c.get("before", {}), c.get("during", {}), c.get("after", {})
        rej = c.get("rejoin_s")
        if c.get("replacement"):
            rej = "; ".join(f"sub {r['submitted_s']:.1f} act {r['active_s']:.1f}" for r in c["replacement"])
        rows.append("| {} | {} | {} | {} | {} | {} | {}/{}/{} | {}/{}/{} | {}/{}/{} | {} | {}/{}/{} | {} | {} | {} |".format(
            c["cycle"], c["endpoint"], ",".join(sorted({s.get("state", "?") if isinstance(s, dict) else str(s)
                                                       for s in c.get("twin_states") or []})) or "running",
            f(c.get("suspect_s")), f(c.get("lost_s")), rej if isinstance(rej, str) else f(rej),
            f(b.get("answers_per_s")), f(du.get("answers_per_s")), f(a.get("answers_per_s")),
            f(b.get("lat_p50"), 3), f(du.get("lat_p50"), 3), f(a.get("lat_p50"), 3),
            f(b.get("lat_p99"), 3), f(du.get("lat_p99"), 3), f(a.get("lat_p99"), 3),
            f(c.get("around_kill_max_gap_s")),
            b.get("unanswered"), du.get("unanswered"), a.get("unanswered"),
            (b.get("duplicates") or 0) + (du.get("duplicates") or 0) + (a.get("duplicates") or 0),
            c.get("requeued_tasks"), c.get("models_after_kill")))
    return rows


def slurm_pilots(run):
    rows = []
    ep = Path(run) / "ep"
    for sid in sorted(ep.glob("*.slurmid")):
        name = sid.name[:-len(".slurmid")]
        jid = sid.read_text().strip()
        t = sacct_times(jid)
        started = (ep / f"{name}.started").read_text().split() if (ep / f"{name}.started").exists() else ["?", "?"]
        rows.append(f"| {name} | {jid} | {t[0] if t else '?'} | {t[1] if t else '?'} | {t[2] if t else '?'} | {t[3] if t else '?'} | {started[0]} | {started[1]} |")
    if rows:
        rows = ["| pilot endpoint | Slurm id | submit | start | end | state | node | wrapper started (UTC) |",
                "|---|---|---|---|---|---|---|---|"] + rows
    return rows


def per_minute(d):
    raw = d["raw"]
    inputs = {int(k): v for k, v in raw["inputs"].items()}
    ans = raw["answers"]
    if not inputs:
        return []
    t0 = min(inputs.values())
    t_end = max(a["t_recv"] for a in ans) if ans else t0
    rows = ["| minute | inputs | answers/s | p50 s | p99 s | models |", "|---|---|---|---|---|---|"]
    m = 0
    while t0 + 60 * m < t_end:
        lo, hi = t0 + 60 * m, t0 + 60 * (m + 1)
        a = [x for x in ans if lo <= x["t_recv"] < hi]
        lat = [x["t_recv"] - x["t"] for x in a]
        n_in = sum(1 for t in inputs.values() if lo <= t < hi)
        mods = sum(1 for x in raw["models"] if lo <= x["t_recv"] < hi)
        rows.append(f"| {m} | {n_in} | {f(len(a) / 60.0)} | {f(pct(lat, 0.5), 3)} | {f(pct(lat, 0.99), 3)} | {mods} |")
        m += 1
    return rows


def main():
    for run in sys.argv[1:]:
        d = json.load(open(Path(run) / "results.json"))
        print(f"\n## {Path(run).name}\n")
        print(f"mode {d['provenance'].get('args', {}).get('mode')}, sid {d.get('sid')}, twin {d.get('twin')}; "
              f"totals: {json.dumps(d.get('totals'))}\n")
        if d["cycles"]:
            print("\n".join(cycles_table(run, d)))
        sp = slurm_pilots(run)
        if sp:
            print("\nPilot jobs (sacct; times are local Perlmutter time):\n")
            print("\n".join(sp))
        if not d["cycles"]:
            print("\n".join(per_minute(d)))


if __name__ == "__main__":
    main()
