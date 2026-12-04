#!/bin/bash -l
#SBATCH -J dts-net2
#SBATCH -A genapi
#SBATCH -p cpu
#SBATCH -q test
#SBATCH -N 1 -n 1 -c 1 --mem=1G
#SBATCH -t 00:05:00
#SBATCH -o /scratch/gpfs/GENAPI/amerzky/dt-sites/run/netcheck2-%j.out
hostname; date -u
module load proxy/default 2>&1
env | grep -i _proxy
for u in https://95.217.193.116:8010/ https://95.217.193.116:443/ https://github.com/ https://pypi.org/simple/; do
  curl -sk -m 15 -o /dev/null -w "$u http %{http_code} connect %{time_connect}s total %{time_total}s\n" $u || echo "$u curl rc=$?"
done
exit 0
