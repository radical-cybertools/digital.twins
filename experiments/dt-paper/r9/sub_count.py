#!/usr/bin/env python3
"""Round 9 (R9-3, --sink none): a raw ZMQ SUB counter in its own process.

    python r9/sub_count.py --sub ADDR --expect N --timeout S

Subscribes to the given channels (or everything) on the embedded broker's XPUB side, counts
multipart messages, and takes the latency of each from its JSON payload's
`t` (time.time() at publish) where the payload decodes.  Prints "ready" once
subscribed, then one JSON line when N messages arrived or S seconds passed.
"""
import argparse
import json
import statistics
import sys
import time

import zmq


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sub", required=True)
    p.add_argument("--expect", type=int, required=True)
    p.add_argument("--timeout", type=float, required=True)
    p.add_argument("--topics", default="",
                   help="channels to subscribe to, exactly (ChannelPublisher.open waits for "
                        "that subscription); empty = everything")
    a = p.parse_args()
    ctx = zmq.Context()
    s = ctx.socket(zmq.SUB)
    for t in [x for x in a.topics.split(",") if x] or [""]:
        s.setsockopt(zmq.SUBSCRIBE, t.encode("utf-8"))
    s.setsockopt(zmq.RCVHWM, 0)
    s.connect(a.sub)
    time.sleep(0.5)
    print("ready", flush=True)
    n, lat, first, last = 0, [], None, None
    deadline = time.time() + a.timeout
    poller = zmq.Poller()
    poller.register(s, zmq.POLLIN)
    while n < a.expect and time.time() < deadline:
        if not poller.poll(100):
            continue
        frames = s.recv_multipart()
        now = time.time()
        first = first or now
        last = now
        n += 1
        try:
            d = json.loads(frames[-1])
            if isinstance(d, dict) and "t" in d:
                lat.append(now - d["t"])
        except Exception:
            pass
    s.close(linger=0)
    ctx.term()
    print(json.dumps({"received": n, "expected": a.expect,
                      "recv_rate": n / (last - first) if first and last and last > first else None,
                      "p50_ms": statistics.median(lat) * 1e3 if lat else None,
                      "decoded": len(lat)}), flush=True)


if __name__ == "__main__":
    sys.exit(main())
