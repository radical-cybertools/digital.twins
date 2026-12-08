#!/bin/bash
# L1: the real WindField twin on a pool of two A100 pilots, broker outside
# NERSC (radical.3:8010), several pilot losses, warm join.  R11's service
# job (r11/run_r11.sh, r11/r11_client.py) with:
#   - R12 two-phase model activation (loader) on the pool,
#   - xGFabric's warm join (exp/warm-join): a joining pilot's workers are
#     pre-warmed and load the active models before they take inputs,
#   - the notification window 0 on the client side too.
#
#   l1/submit_l1.sh <sbatch args> -- <r11_client args>
# e.g. smoke:  l1/submit_l1.sh -t 01:00:00 -- --cycles 1 --observe 60 --settle 300
set -euo pipefail
L1=$(cd "$(dirname "$0")" && pwd)
# run_r11.sh reads HERE (its own dir) from the environment: point it at this
# checkout's r11/ (an exported HERE must not be the l1/ dir)
export HERE=${HERE:-$(cd "$L1/../r11" && pwd)}
sb=(); while [ $# -gt 0 ] && [ "$1" != -- ]; do sb+=("$1"); shift; done
[ "${1:-}" = -- ] && shift
<<<<<<< Updated upstream
export BROKER=${BROKER:-https://95.217.193.116:8013}
export OUT=${OUT:-$(cd "$L1/.." && pwd)/results/l1-warm-join}
=======
export BROKER=${BROKER:-https://95.217.193.116:8010}
export OUT=${OUT:-$HERE/../results/l1-warm-join}
>>>>>>> Stashed changes
export R12_TWO_PHASE=1 R12_WORKERS=${R12_WORKERS:-128} R12_PARALLEL=${R12_PARALLEL:-8}
export R12_TIMEOUT=${R12_TIMEOUT:-45}
export WARM_JOIN=${WARM_JOIN:-1} WARM_JOIN_N=${WARM_JOIN_N:-128}
export WARM_JOIN_WORKERS=${WARM_JOIN_WORKERS:-60} WARM_JOIN_EVERY=${WARM_JOIN_EVERY:-5}
export RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0
# digitaltwin from this checkout (the two-phase loader runtime)
export DT_SRC=${DT_SRC:-$(cd "$L1/../../.." && pwd)/src}
export PILOT_ENV="R12_TWO_PHASE=1 RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0"
exec sbatch "${sb[@]}" "$HERE/run_r11.sh" "$@"
