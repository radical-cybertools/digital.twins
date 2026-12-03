#!/usr/bin/env python3
"""Round 9, R9-1b: s3/s3_service.py per cell, every request's latency stored.

A twin in the broker's `dt` plugin, its engine the endpoint `--inference`.
Per repeat a fresh session and twin (a new pool on the endpoint), `--warmup`
requests, then `--n` sequential `get_inference` calls; answers checked.

  --cell offset              twin_components.OffsetModel (TypedData task arg)
         offset-float        r9_offset_components.OffsetFloat
         offset-float-annot  r9_offset_components.OffsetFloatAnnot
         r8                  r8_components.R8Investigator, op fn
         r8-typed            r9_offset_components.R8Typed

    python r9/offset_cells.py --broker URL --inference EP --cell offset \\
        --n 50 --repeats 3 --out f.json
"""

import argparse
import json
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "e5-persistence"))
sys.path.insert(0, str(HERE.parent / "r8"))
sys.path.insert(0, str(HERE))

import bench_endpoint_loss as bel  # noqa: E402  (registers twin_components)
import r8_components  # noqa: E402
import r9_offset_components as r9c  # noqa: E402
import twin_components  # noqa: E402
from prov import provenance  # noqa: E402

from radical.orbit import EndpointRuntime  # type: ignore  # noqa: E402

from digitaltwin.components import TypedData  # noqa: E402
from digitaltwin.service import register_user_modules  # noqa: E402

register_user_modules([r8_components, r9c])

OFFSET = {"offset": twin_components.OffsetModel,
          "offset-float": r9c.OffsetFloat,
          "offset-float-annot": r9c.OffsetFloatAnnot}
R8 = {"r8": r8_components.R8Investigator, "r8-typed": r9c.R8Typed}


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--broker", required=True)
    p.add_argument("--inference", required=True)
    p.add_argument("--cell", required=True, choices=[*OFFSET, *R8])
    p.add_argument("--n", type=int, default=50)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--warmup", type=int, default=10)
    p.add_argument("--reattaches", type=int, default=0)
    p.add_argument("--timeout", type=float, default=60.0)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    if args.reattaches:
        sys.exit("--reattaches is not supported here (R9-1b uses 0)")
    backend = bel.E5_BACKEND
    res = {"provenance": provenance("R9-1b OffsetModel cells", Path(__file__).name, args,
                                    backend_requested=backend), "repeats": []}
    rt = EndpointRuntime(broker_url=args.broker)
    rt.start(wait=True)
    try:
        for r in range(args.repeats):
            t0 = time.time()
            dt = rt.get_plugin("broker", "dt", config=bel.engines(inference=args.inference))
            twin = str(uuid.uuid4())
            dt.create_twin(twin)
            if args.cell in OFFSET:
                dt.add_investigator(twin, dt.package(OFFSET[args.cell], offset=r),
                                    twin_components.SENSOR_DTYPE, twin_components.INFERENCE_DTYPE)
            else:
                dt.add_investigator(twin, dt.package(R8[args.cell]),
                                    r8_components.IN, r8_components.OUT)
            dt.start(twin)
            ready = time.time() - t0
            recs = []
            try:
                for i in range(args.warmup + args.n):
                    t1 = time.time()
                    if args.cell in OFFSET:
                        a = dt.get_inference(twin, TypedData(twin_components.SENSOR_DTYPE, float(i)),
                                             twin_components.INFERENCE_DTYPE,
                                             timeout=args.timeout).data
                        t2 = time.time()
                        assert a == i + r, (i, r, a)
                        rec = {"i": i, "t_send": t1, "t_recv": t2}
                    else:
                        a = dt.get_inference(twin, TypedData(r8_components.IN, {"op": "fn"}),
                                             r8_components.OUT, timeout=args.timeout).data
                        t2 = time.time()
                        assert "pid" in a, a
                        rec = {"i": i, "t_send": t1, "t_recv": t2, "w0": a["t0"], "w1": a["t1"],
                               "pid": a["pid"], "svc_t0": a.get("svc_t0"),
                               "svc_t1": a.get("svc_t1")}
                    rec["warmup"] = i < args.warmup
                    recs.append(rec)
            finally:
                bel.drop(dt)
            lat = [(x["t_recv"] - x["t_send"]) * 1e3 for x in recs if not x["warmup"]]
            rep = {"repeat": r, "session_and_twin_s": ready, "n": len(lat),
                   "p50_ms": statistics.median(lat), "p90_ms": pct(lat, 0.9),
                   "p99_ms": pct(lat, 0.99), "min_ms": min(lat), "max_ms": max(lat),
                   "series": recs}
            if args.cell in R8:
                pids = [x["pid"] for x in recs]
                rep["distinct_pids"] = len(set(pids))
            res["repeats"].append(rep)
            Path(args.out).write_text(json.dumps(res, indent=1))
            print(f"{args.cell} {backend} repeat {r}: ready {ready:.2f}s p50 {rep['p50_ms']:.1f} ms "
                  f"p90 {rep['p90_ms']:.1f} min {rep['min_ms']:.1f} max {rep['max_ms']:.1f}"
                  + (f" pids {rep['distinct_pids']}" if "distinct_pids" in rep else ""), flush=True)
    finally:
        rt.stop()
    reps = res["repeats"]
    res["summary"] = {"cell": args.cell, "backend": backend,
                      "p50_ms": statistics.median(x["p50_ms"] for x in reps),
                      "session_and_twin_s": statistics.median(x["session_and_twin_s"] for x in reps)}
    Path(args.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res["summary"]), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
