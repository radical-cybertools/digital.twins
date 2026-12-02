#!/bin/bash
# Drift study launcher (laptop).  The pinned stack is exported with
# `git archive` into $DRIFT_SRC (one directory per repo plus a PINS file:
# "<repo> <commit>" per line) and run from there via PYTHONPATH with the
# ve-stack interpreter; nothing is installed.  HOME points into the run
# directory, so nothing touches the real ~/.radical.
#
#   DRIFT_SRC=<src> run_drift.sh <run-dir> <out.json> [run_drift.py args]
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
RUN=$1; OUT=$2; shift 2
: "${DRIFT_SRC:?export DRIFT_SRC (the git-archive export of the pinned stack)}"
PY=${DRIFT_PY:-$HOME/radical/paper-dtaas/ve-stack/bin/python}
mkdir -p "$RUN/home"
export HOME="$RUN/home"
export PYTHONPATH="$HERE:$DRIFT_SRC/digital.twins/src:$DRIFT_SRC/radical.orbit/src:$DRIFT_SRC/radical.asyncflow/src:$DRIFT_SRC/rhapsody/src:$DRIFT_SRC/ROSE"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export DRIFT_SRC
cd "$RUN"
exec "$PY" "$HERE/run_drift.py" --run-dir "$RUN" --out "$OUT" "$@"
