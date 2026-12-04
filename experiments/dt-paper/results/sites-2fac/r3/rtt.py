import http.client, ssl, sys, time, statistics
host, port, n = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
ctx = ssl._create_unverified_context()
c = http.client.HTTPSConnection(host, port, context=ctx, timeout=20)
ts = []
for i in range(n):
    t = time.perf_counter(); c.request("GET", "/"); r = c.getresponse(); r.read()
    ts.append((time.perf_counter() - t) * 1e3)
ts = ts[2:]
print(f"{host}:{port} keep-alive GET rtt: p50 {statistics.median(ts):.1f} ms min {min(ts):.1f} max {max(ts):.1f} n={len(ts)} status {r.status}")
