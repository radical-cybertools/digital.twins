"""Round 9 (R9-3): out-of-process producers and the producer-only sink for
the E2 harnesses (`--producer proc|remote`, `--producers P`, `--sink none`).

  proc    P producer processes (r9/produce.py) on this node
  remote  P producer processes on R9_REMOTE_NODE, each `srun --overlap ... safe-proc
          run r9-<job>-prod-<tag>-<i> -- python r9/produce.py ...` (the broker
          must be bound to an address that node reaches: --bind-ip)
Channels are split round-robin over the P producers; all start at one epoch.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRODUCE = str(HERE / "produce.py")
SUBCOUNT = str(HERE / "sub_count.py")
START_DELAY = 4.5  # s: interpreter + digitaltwin import (~2-3 s), connect, ChannelPublisher ready wait, margin


def _cmd(mode, i, tag, argv):
    if mode == "proc":
        return [sys.executable, *argv]
    node = os.environ["R9_REMOTE_NODE"]
    sp = os.environ.get("SP", "/pscratch/sd/m/merzky/dots-340d4f0/bin/safe-proc")
    job = os.environ.get("SLURM_JOB_ID", "nojob")
    return ["srun", "--overlap", "-N1", "-n1", "-w", node, "--export=ALL",
            sp, "run", f"r9-{job}-prod-{tag}-{i}", "--", sys.executable, *argv]


async def run_producers(conn, channels, rate, seconds, mode, nprod, tag):
    """Start the producers, wait for them, return (n_rounds, rate_achieved, reports)."""
    start = time.time() + START_DELAY
    groups = [channels[i::nprod] for i in range(nprod)]
    procs = []
    for i, g in enumerate(groups):
        if not g:
            continue
        argv = [PRODUCE, "--pub", conn[0], "--sub", conn[1], "--channels", ",".join(g),
                "--rate", str(rate), "--seconds", str(seconds), "--start", str(start)]
        procs.append(await asyncio.create_subprocess_exec(
            *_cmd(mode, i, tag, argv), stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE))
    reports = []
    for p in procs:
        out, err = await p.communicate()
        line = [x for x in out.decode().splitlines() if x.startswith("{")]
        reports.append(json.loads(line[-1]) if line else
                       {"error": err.decode()[-300:], "rc": p.returncode})
    ok = [r for r in reports if "rate_achieved" in r]
    n_rounds = ok[0]["rounds"] if ok else max(1, int(rate * seconds))
    achieved = min((r["rate_achieved"] for r in ok), default=0.0) if len(ok) == len(reports) else 0.0
    return n_rounds, achieved, reports


async def sink_none_point(conn, channels, rate, seconds, mode, nprod, tag):
    """Producers only: a raw SUB counter process instead of the twin."""
    n_rounds = max(1, int(rate * seconds))
    expect = n_rounds * len(channels)
    sub = await asyncio.create_subprocess_exec(
        sys.executable, SUBCOUNT, "--sub", conn[1], "--expect", str(expect),
        "--topics", ",".join(channels), "--timeout", str(60 + 2 * seconds),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    await asyncio.wait_for(sub.stdout.readline(), 30)  # "ready"
    n_rounds, achieved, reports = await run_producers(conn, channels, rate, seconds,
                                                      mode, nprod, tag)
    out, _ = await sub.communicate()
    line = [x for x in out.decode().splitlines() if x.startswith("{")]
    cnt = json.loads(line[-1]) if line else {"received": 0}
    return {"rounds": n_rounds, "rate_achieved": achieved, "expected": expect,
            "received": cnt.get("received", 0), "p50_ms": cnt.get("p50_ms"),
            "recv_rate": cnt.get("recv_rate"), "producers": reports}
