#!/bin/bash
# Round 9, R9-1a: local cold-worker test (r9/hop_local_arg.py), one CPU node, ve8c.
#SBATCH -J r9-1a
#SBATCH -C cpu
#SBATCH -N 1
#SBATCH -t 00:20:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-1a-%j.out
#   sbatch -A m5290 -q debug r9/run_1a.sh
# W=128: ARG none, float, typed x 2 repeats; W=4: typed once.  Each run its own
# `dragon -s` under a safe-proc root; dragon-cleanup between runs (the debug
# job holds the whole node exclusively: Andre's 2026-12-02 rule).
set -uo pipefail
export VE=${VE:-/pscratch/sd/m/merzky/dt-pm8/ve8c}
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
R=$X/results/r9/offset-local; mkdir -p $R
J=$SLURM_JOB_ID
H=$PWD/$X/r9/hop_local_arg.py
STAMP=$W/orbit-stamp-r9-1a-$J; touch $STAMP
echo "node $(hostname -s) $(date -u +%FT%TZ) venv $VE $(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
ulimit -Sn $(ulimit -Hn)
i=0
for spec in "128 none 1" "128 float 1" "128 typed 1" "128 none 2" "128 float 2" "128 typed 2" "4 typed 1"; do
  set -- $spec; w=$1 a=$2 k=$3; i=$((i+1))
  f=$R/hop-$a-w$w-r$k-$J-$D
  W=$w ARG=$a N=300 WARM=0 OUT=$PWD/$f.json $SP run r9-$J-1a-$i --grace 10 -- timeout 300 dragon -s $H > $f.log 2>&1
  echo "[$(date -u +%T)] w=$w $a r$k rc=$? $(grep '^{' $f.log | tail -1)"
  dragon-cleanup > /dev/null 2>&1 || true
done
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $R/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
