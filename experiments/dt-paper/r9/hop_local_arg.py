"""R9-1a: does a framework-typed task argument make a cold pool worker's first
task slow?  r8d/hop_local.py plus ARG=none|float|typed (the task gets None, a
float, or TypedData(DataType("x"), 1.0)), WARM warm-up tasks (default 0),
N tasks, sequential; every task's times to JSON (OUT).  Run under `dragon -s`
with W workers.  The task function names no digitaltwin symbol: only the
argument's unpickling can import digitaltwin in the worker."""
import asyncio, json, os, statistics, sys, time
from pathlib import Path
from rhapsody.api import Session, ComputeTask

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "r8"))
from prov import provenance  # noqa: E402


def stamp(x=None):
    import os, sys, time
    return [time.time(), os.getpid(), "digitaltwin" in sys.modules]


def make_arg(kind):
    if kind == "none":
        return None
    if kind == "float":
        return 1.0
    from digitaltwin.components import DataType, TypedData
    return TypedData(DataType("x"), 1.0)


async def main():
    from rhapsody.backends import DragonNativeExecutionBackend
    kind = os.environ.get("ARG", "none")
    n = int(os.environ.get("N", "300"))
    warm = int(os.environ.get("WARM", "0"))
    w = int(os.environ.get("W", "128"))
    b = await DragonNativeExecutionBackend(workers_per_node=w)
    arg = make_arg(kind)
    rows = []
    async with Session(backends=[b]) as s:
        for i in range(n + warm):
            t = ComputeTask(function=stamp, args=(arg,))
            t0 = time.time()
            await s.submit_tasks([t])
            await t
            t1 = time.time()
            rv = t.get("return_value")
            if i >= warm:
                rows.append({"i": i - warm, "send": t0, "task": rv[0], "pid": rv[1],
                             "dt_loaded": rv[2], "done": t1})
    tot = [(r["done"] - r["send"]) * 1e3 for r in rows]
    seen, first, later = set(), [], []
    for r, x in zip(rows, tot):
        (later if r["pid"] in seen else first).append(x)
        seen.add(r["pid"])
    summ = {"arg": kind, "W": w, "n": len(rows), "warm": warm,
            "p50_ms": statistics.median(tot),
            "first_per_worker_p50_ms": statistics.median(first) if first else None,
            "later_p50_ms": statistics.median(later) if later else None,
            "workers_seen": len(seen), "first_tasks": len(first),
            "dt_loaded_in_worker": sum(bool(r["dt_loaded"]) for r in rows)}
    print(json.dumps(summ), flush=True)
    out = os.environ.get("OUT")
    if out:
        Path(out).write_text(json.dumps({"provenance": provenance(
            "R9-1a cold worker x task argument", Path(__file__).name,
            backend="dragon_native", arg=kind, W=w),
            "summary": summ, "series": rows}, indent=1))

asyncio.run(main())
