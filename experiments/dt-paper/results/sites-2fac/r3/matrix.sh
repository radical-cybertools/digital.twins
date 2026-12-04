#!/bin/bash
# sites-2fac matrix, client on radical.3 next to the broker (https://127.0.0.1:8010)
source $HOME/dt-sites/run/cenv.sh
O=$R/res/$(date -u +%Y%m%dT%H%M%SZ); mkdir -p $O; echo "out $O"
BP=$($SP list dts-broker | awk '/radical-orbit-broker.py/ {print $1; exit}')
cpu() { awk '{print $14+$15}' /proc/$BP/stat; }
run() {  # tag endpoints n conc
  local tag=$1 eps=$2 n=$3 c=$4 r=$5
  local f=$O/$tag-c$c-r$r
  local t0=$(cpu); local w0=$(date +%s.%N)
  timeout 600 $PY bench_sites.py --broker $U --endpoints $eps --n $n --layout spread --work cpu --work-ms 120 \
     --seq 20 --concurrent $c --tasks $((120 * n)) --bursts 5 --out $f.json > $f.log 2>&1
  local rc=$?; local t1=$(cpu); local w1=$(date +%s.%N)
  echo "[$(date -u +%T)] $tag c=$c r$r rc=$rc broker_cpu=$(echo "($t1-$t0)/100/($w1-$w0)*100" | bc -l | cut -c1-5)% $(grep -h 'n=' $f.log | cut -c1-260)"
}
for step in ${STEPS:-mix4 pm4 pm1 mix8}; do
  for r in ${REPEATS:-1 2 3}; do
    case $step in
      pm1)  run pm1  pm_s0 1 64 $r ;;
      sai1) run sai1 sai_s0 1 64 $r ;;
      pm4)  for c in 64 256; do run pm4 pm_s0,pm_s1,pm_s2,pm_s3 4 $c $r; done ;;
      mix4) for c in 64 256; do run mix4 pm_s0,sai_s0,pm_s1,sai_s1 4 $c $r; done ;;
      mix8) for c in 128 384; do run mix8 pm_s0,sai_s0,pm_s1,sai_s1,pm_s2,sai_s2,pm_s3,sai_s3 8 $c $r; done ;;
    esac
  done
done
echo "done $(date -u +%FT%TZ)"
