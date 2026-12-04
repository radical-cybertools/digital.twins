#!/bin/bash
#SBATCH -J dts-net
#SBATCH -A genapi
#SBATCH -p cpu
#SBATCH -q test
#SBATCH -N 1 -n 1 -c 1 --mem=1G
#SBATCH -t 00:05:00
#SBATCH -o /scratch/gpfs/GENAPI/amerzky/dt-sites/run/netcheck-%j.out
hostname; date -u
for p in 8010 8012 443; do
  curl -sk -m 10 -o /dev/null -w "radical.3:$p http %{http_code} connect %{time_connect}s tls %{time_appconnect}s total %{time_total}s\n" https://95.217.193.116:$p/
done
/scratch/gpfs/GENAPI/amerzky/matey/ve-stack/bin/python - <<'PY'
import socket, time, statistics
for port in (8010,):
    ts=[]
    for _ in range(20):
        t=time.perf_counter()
        try:
            s=socket.create_connection(("95.217.193.116",port),timeout=5); ts.append((time.perf_counter()-t)*1e3); s.close()
        except Exception as e:
            print("connect", port, e); break
        time.sleep(0.1)
    if ts: print(f"tcp connect rtt to {port}: p50 {statistics.median(ts):.1f} ms min {min(ts):.1f} max {max(ts):.1f} (n={len(ts)})")
PY
curl -s -m 10 -o /dev/null -w "github http %{http_code}\n" https://github.com/
