#!/bin/bash
#SBATCH -J r12-wf
#SBATCH -C gpu
#SBATCH -N 1
#SBATCH -t 01:30:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r12-wf-%j.out
# Round 12: WindField on the DT framework's two-phase model activation.
# Code: worktrees $W/dt-r12 (digital.twins: stack + R10 harness + runtime
# two-phase activation + this directory) and $W/xgf-r12 (xGFabric: R8 timing
# and warm cache, R10 pre-warm, plus r12/xgfabric-0004-r12-two-phase.patch).
# Mechanisms: R10_PREWARM=1 keeps R10's start-up pre-warm (one task per pool
# worker: TF import, CUDA setup, first model build) -- the cold-start fix.
# R12_TWO_PHASE=1 replaces R10's answer-while-loading path: each FNO/PINN
# investigator registers a loader (set_model_loader, workers=64,
# parallel=R12_PARALLEL, timeout=R12_TIMEOUT); a published model is loaded
# on the pool workers while the active one answers, then activated.
#   sbatch -A m5290_g -q regular $W/dt-r12/experiments/dt-paper/r12/run_r12.sbatch
set -uo pipefail
W=/pscratch/sd/m/merzky/dt-pm8
ENV=/pscratch/sd/m/merzky/dt-pm2/xgf/env
VE=$W/ve8-xgf
PY=$VE/bin/python
SP=${SAFE_PROC:-$HOME/dots/bin/safe-proc}
export XGF_DIR=$W/xgf-r12
cd $W/dt-r12
X=experiments/dt-paper
E=$X/e6-use-cases
R=$X/results/r12-windfield-two-phase; mkdir -p $R
L=$W/orbit-logs
D=stack-r12-$(date -u +%Y%m%d)
J=${R12_JTAG:-$SLURM_JOB_ID}   # R12_JTAG: distinct tag per srun step in one allocation
export PATH=$VE/bin:$ENV/bin:$PATH
export TF_CPP_MIN_LOG_LEVEL=1 R8_FS=/pscratch R8_BACKEND=dragon_native
NV=$(ls -d $ENV/lib/python3.12/site-packages/nvidia/*/lib | paste -sd:)
export GPU_LD="$NV${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
echo "xGFabric $(git -C $XGF_DIR rev-parse --short HEAD) ($(git -C $XGF_DIR rev-parse --abbrev-ref HEAD))  $(nvidia-smi -L | head -1)"
git -C $XGF_DIR log --oneline -3
git log --oneline -3
PYTHONPATH=$PWD/src $PY -c "import digitaltwin.runtime as r; assert hasattr(r.RuntimeAPI, 'set_model_loader'); print('digitaltwin from', r.__file__)" || exit 6
ulimit -Sn $(ulimit -Hn)

# precheck once per job: xGFabric's own evals on the September archives
LD_LIBRARY_PATH=$GPU_LD TF_FORCE_GPU_ALLOW_GROWTH=true PLAYGROUND_DIR=$W/xgf/check-$J \
  $PY $E/p8b_check_eval.py --xgf $XGF_DIR --concurrent 1 > $R/check-eval-$J.log 2>&1
rc=$?; echo "precheck rc=$rc"; grep '^{' $R/check-eval-$J.log
[ $rc = 0 ] || { tail -20 $R/check-eval-$J.log; exit 5; }

export W ENV VE PY X E R L D J
for r in $(seq 1 ${REPEATS:-3}); do
  export r tag=r$r-$J
  "$SP" run r12-$J-r$r --grace 20 -- bash $X/r12/run_r12_one.sh
  echo "r$r: safe-proc session ended rc=$?"
  dragon-cleanup > /dev/null 2>&1
done
echo "--- end $(date -u +%FT%TZ)"
