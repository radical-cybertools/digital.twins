#!/usr/bin/env python3
"""Drift study: median and range over the repeats, per variant, from run_drift.py's JSON.

    python summarize_drift.py results/drift/drift-<date>.json [summary.json]
"""

import json
import statistics
import sys

KEYS = ["pre_level_mps", "post_peak_mps", "mean_err_pre_60", "mean_err_post_0_30",
        "mean_err_post_30_end", "mean_err_post_all", "detection_s", "detection_reading",
        "first_post_change_publish_s", "retrained_model_used_s", "recovery_s",
        "recovery_reading", "first_return_s", "readings_above_recover_level", "retrains_pre", "retrains_post", "false_triggers_pre",
        "simulations", "lost", "late_gt_1s", "answers_na"]


def agg(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    return {"median": round(statistics.median(xs), 3), "min": round(min(xs), 3),
            "max": round(max(xs), 3), "n": len(xs)}


def first_return(res):
    """Per run: seconds from the change until the rolling answer error, after
    its peak, first falls back to the recovery level (not necessarily for
    good: `recovery_s` needs it to stay there for `sustain` readings), and the
    number of post-change readings whose rolling error is above that level."""
    C = res["provenance"]["args"]["change"]
    for run, raw in zip(res["runs"], res["raw"]):
        roll = dict(run["rolling_error"])
        thr = run["recover_threshold_mps"]
        peak = max((s for s in roll if C <= s < C + 40), key=lambda s: roll[s])
        first = next((s for s in sorted(roll) if s > peak and roll[s] <= thr), None)
        ans = {a["seq"]: a for a in raw["answers"]}
        t_c = raw["sent"][str(C)]
        run["first_return_s"] = (round(ans[first]["t_arrive"] - t_c, 2)
                                 if first is not None else None)
        run["readings_above_recover_level"] = sum(1 for s in roll if s >= C and roll[s] > thr)


def main():
    res = json.load(open(sys.argv[1]))
    first_return(res)
    out = {}
    for mode in ("paper", "drift"):
        runs = [r for r in res["runs"] if r["mode"] == mode]
        if not runs:
            continue
        m = {k: agg([r.get(k) for r in runs]) for k in KEYS}
        m["per_run"] = {k: [r.get(k) for r in runs] for k in KEYS}
        m["selected_share"] = [r["selected_share"] for r in runs]
        m["retrains"] = [r["retrains"] for r in runs]
        m["first_post_change_publish"] = [r["first_post_change_publish"] for r in runs]
        m["retrained_model_used_arch"] = [r["retrained_model_used_arch"] for r in runs]
        m["detected_by"] = [r["detected_by"] for r in runs]
        m["late_gt_1s_seqs"] = [r["late_gt_1s_seqs"] for r in runs]
        m["latency_ms_in_burst_p50"] = agg([r["latency_ms_in_burst"]["p50"] for r in runs])
        m["latency_ms_in_burst_max"] = agg([r["latency_ms_in_burst"]["max"] for r in runs])
        m["latency_ms_outside_p50"] = agg([r["latency_ms_outside"]["p50"] for r in runs])
        m["states"] = [r["state"] for r in runs]
        out[mode] = m
    if len(sys.argv) > 2:
        json.dump(out, open(sys.argv[2], "w"), indent=1)
    for mode, m in out.items():
        print(f"== {mode}")
        for k in KEYS:
            a = m[k]
            print(f"  {k:30s} " + ("n/a" if a is None else
                  f"{a['median']} ({a['min']}-{a['max']}) n={a['n']}  runs={m['per_run'][k]}"))
        for k in ("selected_share", "retrains", "first_post_change_publish",
                  "retrained_model_used_arch", "detected_by", "late_gt_1s_seqs",
                  "latency_ms_in_burst_p50", "latency_ms_in_burst_max",
                  "latency_ms_outside_p50", "states"):
            print(f"  {k}: {json.dumps(m[k])}")


if __name__ == "__main__":
    main()
