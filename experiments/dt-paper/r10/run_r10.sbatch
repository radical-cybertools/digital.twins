#!/bin/bash
#SBATCH -J r10-wf
#SBATCH -C gpu
#SBATCH -N 1
#SBATCH -t 01:30:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r10-wf-%j.out
# Round 10: WindField with pre-warmed pool workers.  R8-E's warm-model
# variant (r8/run_r8e.sbatch, WARM=1) plus the xGFabric patch
# r10/xgfabric-0003-r10-prewarm.patch (branch r10/prewarm on top of the
# local r8/timings branch): R10_PREWARM=1 makes the agent send one pre-warm
# task per pool worker at start (TF import, CUDA setup, one FNO and one PINN
# build and prediction with the September reference archives), and a worker
# that meets a newly published model answers with the model it holds while
# it loads the new one in the background.  The client waits WARMUP s after
# the twin starts before its first probe; then RUNTIME s of probes as R8-E.
#   sbatch -A m5290_g -q regular r10/run_r10.sbatch
# Each run: broker, endpoint, sensor and client under one `safe-proc run`
# session (tag r10-$J-r$r); when the client exits, safe-proc TERMs the rest
# (KILL after 20 s); dragon-cleanup after each run (this job holds the node).
set -uo pipefail
W=/pscratch/sd/m/merzky/dt-pm8
ENV=/pscratch/sd/m/merzky/dt-pm2/xgf/env
VE=$W/ve8-xgf
PY=$VE/bin/python
SP=${SAFE_PROC:-$HOME/dots/bin/safe-proc}
export XGF_DIR=$W/xGFabric
cd $W/digital.twins
X=experiments/dt-paper
E=$X/e6-use-cases
R=$X/results/r10-windfield-prewarm; mkdir -p $R
L=$W/orbit-logs
D=stack-r10-$(date -u +%Y%m%d)
J=$SLURM_JOB_ID
export PATH=$VE/bin:$ENV/bin:$PATH
export TF_CPP_MIN_LOG_LEVEL=1 R8_FS=/pscratch R8_BACKEND=dragon_native
NV=$(ls -d $ENV/lib/python3.12/site-packages/nvidia/*/lib | paste -sd:)
export GPU_LD="$NV${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
echo "xGFabric $(git -C $XGF_DIR rev-parse --short HEAD) ($(git -C $XGF_DIR rev-parse --abbrev-ref HEAD))  $(nvidia-smi -L | head -1)"
git -C $XGF_DIR log --oneline -3
ulimit -Sn $(ulimit -Hn)

# precheck once per job: xGFabric's own evals on the September archives
LD_LIBRARY_PATH=$GPU_LD TF_FORCE_GPU_ALLOW_GROWTH=true PLAYGROUND_DIR=$W/xgf/check-$J \
  $PY $E/p8b_check_eval.py --xgf $XGF_DIR --concurrent 1 > $R/check-eval-$J.log 2>&1
rc=$?; echo "precheck rc=$rc"; grep '^{' $R/check-eval-$J.log
[ $rc = 0 ] || { tail -20 $R/check-eval-$J.log; exit 5; }

export W ENV VE PY X E R L D J
for r in $(seq 1 ${REPEATS:-3}); do
  export r tag=r$r-$J
  "$SP" run r10-$J-r$r --grace 20 -- bash $X/r10/run_r10_one.sh
  echo "r$r: safe-proc session ended rc=$?"
  dragon-cleanup > /dev/null 2>&1
done
echo "--- end $(date -u +%FT%TZ)"
