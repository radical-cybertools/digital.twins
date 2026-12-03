#!/bin/bash
# Round 9, R9-3: inputs per twin, the 8k-10k plateau: producer or stack?
#SBATCH -J r9-3
#SBATCH -C cpu
#SBATCH -N 2
#SBATCH -t 00:45:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-3-%j.out
#   sbatch -A m5290 -q regular r9/run_plateau.sh
# Configurations: join K = 4, 16 (bench_streams_join.py); agents side M = 1, 4
# (bench_agents.py).  Modes: inproc, sinknone (proc P=1, no twin), proc P=1,
# proc P=2, remote P=1, remote P=2 (producers on node 1).  Levels in inputs/s
# 2k..12k by 1k, then 14k 16k 20k 25k 30k, after the 10 rounds/s base point.
# The join stream runs on cores 0-63 and the agents stream on 64-127 of node 0,
# in parallel; the embedded ZMQ broker binds node 0's hsn0 address.  Per run the
# twin (harness) process and the ZMQ broker process are sampled from /proc;
# in inproc and proc P=2, py-spy records the harness 10 s at every point
# (keyed on --load-marker files; the last sustained and first failing points are
# picked afterwards).  Knobs: SECONDS_ (3), MODES, RES (r9/plateau).
set -uo pipefail
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
R=$X/results/${RES:-r9/plateau}; mkdir -p $R
RA=$PWD/$R
J=$SLURM_JOB_ID
N0=$(hostname -s)
N1=$(scontrol show hostnames $SLURM_JOB_NODELIST | grep -v "^$N0$" | sed -n 1p)
IP0=$(ip -4 -o addr show hsn0 | awk '{print $4}' | cut -d/ -f1 | head -1)
export R9_REMOTE_NODE=$N1
E2=$PWD/$X/e2-scaling
H=$PWD/$X/r9
STAMP=$W/orbit-stamp-r9-3-$J; touch $STAMP
echo "node0 $N0 ($IP0) producers-remote $N1 $(date -u +%FT%TZ) $(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
LV=${LV:-2000,3000,4000,5000,6000,7000,8000,9000,10000,11000,12000,14000,16000,20000,25000,30000}
MODES=${MODES:-"inproc sinknone procP1 procP2 remoteP1 remoteP2"}

one_run() {  # cores config(join4|join16|side1|side4) mode
  local cores=$1 cfg=$2 mode=$3 tag=$2-$3-$J
  local f=$R/plateau-$cfg-$mode-$J-$D marg=() harness
  case $mode in
    inproc) marg=() ;;
    sinknone) marg=(--producer proc --producers 1 --sink none) ;;
    procP1) marg=(--producer proc --producers 1) ;;
    procP2) marg=(--producer proc --producers 2) ;;
    remoteP1) marg=(--producer remote --producers 1) ;;
    remoteP2) marg=(--producer remote --producers 2) ;;
  esac
  case $cfg in
    join*) harness=(bench_streams_join.py --streams ${cfg#join}) ;;
    side*) harness=(bench_agents.py --agents ${cfg#side} --modes side) ;;
  esac
  local M=$RA/marker-$tag
  $SP run r9-$J-h-$tag -- taskset -c $cores python $E2/${harness[@]} --seconds ${SECONDS_:-3} \
    --input-rates $LV --bind-ip $IP0 --load-marker $M "${marg[@]}" --out $f.json > $f.log 2>&1 &
  local hp=$! pid= bpid=
  for k in $(seq 40); do
    pid=$(sp_pid r9-$J-h-$tag "${harness[0]}"); [ -n "$pid" ] && break; sleep 0.5; done
  sleep 3
  bpid=$(sp_pid r9-$J-h-$tag "multiprocessing")
  [ -n "$pid" ] && $SP run r9-$J-s-$tag -- bash $H/proc_sampler.sh $pid > $R/twin-proc-$tag-$D.txt 2>/dev/null &
  [ -n "$bpid" ] && $SP run r9-$J-b-$tag -- bash $H/proc_sampler.sh $bpid > $R/zmq-proc-$tag-$D.txt 2>/dev/null &
  if [ -n "$pid" ] && { [ $mode = inproc ] || [ $mode = procP2 ]; }; then
    ( declare -A seen
      while [ -d /proc/$pid ]; do
        for m in $M.*; do
          [ -f "$m" ] || continue; [ -n "${seen[$m]:-}" ] && continue; seen[$m]=1
          timeout 30 py-spy record --pid $pid --rate 20 --idle --nonblocking --duration 10 \
            --format raw -o $RA/pyspy-$tag-${m##*.}.folded > /dev/null 2>&1
        done
        sleep 0.2
      done ) &
  fi
  wait $hp
  echo "[$(date -u +%T)] $cfg $mode rc=$? twin pid ${pid:-?} zmq pid ${bpid:-?}"
  grep -E "^(K=|side)" $f.log | tail -3 | cut -c1-160
}

stream() {  # cores configs...
  local cores=$1; shift
  for cfg in "$@"; do for mode in $MODES; do one_run $cores $cfg $mode; done; done
}
stream 0-63,128-191 join4 join16 > $R/stream-join-$J.log 2>&1 &
stream 64-127,192-255 side1 side4 > $R/stream-side-$J.log 2>&1 &
wait
cat $R/stream-join-$J.log $R/stream-side-$J.log
python - <<EOF
import json, glob
for f in sorted(glob.glob("$R/plateau-*-$J-$D.json")):
    d = json.load(open(f))
    print(f.split("/")[-1], {k: (v or {}).get("inputs_per_s") and round(v["inputs_per_s"]) for k, v in d["max_sustainable"].items()})
EOF
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $R/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
