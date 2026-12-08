#!/usr/bin/env python3
"""L1: time from a model's publication to its activation (the loader) and to
its first use in an answer.

    python3 model_latency.py <broker timing dir> [results.json]

r12publish-*.jsonl / r12activate-*.jsonl come from the broker (the agent's
r8_timing events); first use, if results.json is given, is the first probe
answered after the activation by an investigator of that kind.
"""
import glob
import json
import os
import sys


def read(d, name):
    out = []
    for f in glob.glob(os.path.join(d, f"{name}-*.jsonl")):
        out += [json.loads(x) for x in open(f) if x.strip()]
    return out


def main():
    d = sys.argv[1]
    pub = read(d, "r12publish")
    act = {a["model"]: a["t"] for a in read(d, "r12activate") if a.get("model") != "na"}
    probes = []
    if len(sys.argv) > 2:
        probes = json.load(open(sys.argv[2]))["probes"]
    rows = []
    for p in sorted(pub, key=lambda x: x["t"]):
        ta = act.get(p["model"])
        use = None
        if ta and probes:
            use = next((q["t_recv"] for q in probes if q["t_send"] >= ta
                        and q["arch"] == p["kind"] and not q["error"]), None)
        rows.append({"kind": p["kind"], "t_publish": p["t"],
                     "to_active_s": (ta - p["t"]) if ta else None,
                     "to_first_answer_s": (use - p["t"]) if use else None})
    for k in ("fno", "pinn"):
        xs = sorted(r["to_active_s"] for r in rows if r["kind"] == k and r["to_active_s"] is not None)
        if xs:
            print(f"{k}: {len(xs)} models, publish->active min {xs[0]:.1f} "
                  f"median {xs[len(xs) // 2]:.1f} max {xs[-1]:.1f} s")
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
