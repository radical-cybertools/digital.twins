#!/usr/bin/env python3
"""Round 9: clock offset of every other node of the job against node 0.

    clock_offset.py serve --port P [--rounds 200]       (on each other node)
    clock_offset.py measure --hosts h1,h2 --port P --out F [--rounds 200]

TCP ping-pong from node 0: per round node 0 sends its time, the peer answers
with its own `time.time()`; offset = peer - (send + receive) / 2 from the
sample with the minimum round trip.  A positive offset means the peer's clock
is ahead of node 0's.  The server answers one connection and exits.  Adds
`chronyc tracking` of node 0 when available.
"""
import argparse
import json
import socket
import struct
import subprocess
import sys
import time

FMT = "!d"


def serve(port, rounds):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", port))
    s.listen(1)
    s.settimeout(120)
    c, _ = s.accept()
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    for _ in range(rounds):
        buf = b""
        while len(buf) < 8:
            chunk = c.recv(8 - len(buf))
            if not chunk:
                return
            buf += chunk
        c.sendall(struct.pack(FMT, time.time()))
    c.close()
    s.close()


def measure_one(host, port, rounds):
    deadline = time.time() + 60
    while True:
        try:
            c = socket.create_connection((host, port), timeout=10)
            break
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.5)
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    samples = []
    for _ in range(rounds):
        t0 = time.time()
        c.sendall(struct.pack(FMT, t0))
        buf = b""
        while len(buf) < 8:
            buf += c.recv(8 - len(buf))
        t1 = time.time()
        (tp,) = struct.unpack(FMT, buf)
        samples.append((t1 - t0, tp - (t0 + t1) / 2))
    c.close()
    rtt, off = min(samples)
    offs = sorted(o for _, o in samples)
    return {"host": host, "offset_s": off, "min_rtt_s": rtt,
            "offset_median_s": offs[len(offs) // 2], "rounds": rounds}


def chrony():
    try:
        return subprocess.run(["chronyc", "tracking"], capture_output=True, text=True,
                              timeout=5).stdout
    except Exception as exc:
        return f"unavailable: {type(exc).__name__}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["serve", "measure"])
    p.add_argument("--port", type=int, default=8299)
    p.add_argument("--rounds", type=int, default=200)
    p.add_argument("--hosts", default="")
    p.add_argument("--out")
    a = p.parse_args()
    if a.mode == "serve":
        serve(a.port, a.rounds)
        return 0
    res = {"node0": socket.gethostname(), "time": time.time(), "chronyc_node0": chrony(),
           "peers": [measure_one(h, a.port, a.rounds) for h in a.hosts.split(",") if h]}
    txt = json.dumps(res, indent=1)
    if a.out:
        open(a.out, "w").write(txt)
    for x in res["peers"]:
        print(f"{x['host']}: offset {x['offset_s'] * 1e3:+.3f} ms (min rtt {x['min_rtt_s'] * 1e6:.0f} us)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
