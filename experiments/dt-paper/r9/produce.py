#!/usr/bin/env python3
"""Round 9 (R9-3): an out-of-process producer for the E2 harnesses.

    python r9/produce.py --pub ADDR --sub ADDR --channels c1,c2 --rate R \
        --seconds S --start EPOCH

Same schedule as the harnesses' in-process loop (`one_point`): one message
on each of its channels per round, `rate` rounds per second, `{"t":
time.time(), "r": round}`.  Opens its ChannelPublishers, waits for the start
epoch, publishes, prints one JSON line: sent messages, rounds, achieved
rounds/s, late start (s).
"""
import argparse
import asyncio
import json
import time

from digitaltwin import CODEC_JSON, ChannelPublisher, PubSubConfig


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--pub", required=True)
    p.add_argument("--sub", required=True)
    p.add_argument("--channels", required=True)
    p.add_argument("--rate", type=float, required=True)
    p.add_argument("--seconds", type=float, required=True)
    p.add_argument("--start", type=float, required=True)
    a = p.parse_args()
    config = PubSubConfig(None, a.pub, a.sub)
    chans = [c for c in a.channels.split(",") if c]
    pubs = [await ChannelPublisher.open(c, CODEC_JSON, config=config, timeout=10.0) for c in chans]
    n_rounds = max(1, int(a.rate * a.seconds))
    period = 1.0 / a.rate
    sent = 0
    try:
        d = a.start - time.time()
        if d > 0:
            await asyncio.sleep(d)
        late = time.time() - a.start
        t0 = time.perf_counter()
        for r in range(n_rounds):
            delay = t0 + r * period - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
            for pb in pubs:
                await pb.publish({"t": time.time(), "r": r})
                sent += 1
        elapsed = time.perf_counter() - t0
    finally:
        for pb in pubs:
            await pb.close()
    print(json.dumps({"channels": len(chans), "rounds": n_rounds, "sent": sent,
                      "rate_achieved": n_rounds / elapsed, "late_start_s": late}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
