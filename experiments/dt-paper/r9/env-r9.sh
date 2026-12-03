W=/pscratch/sd/m/merzky/dt-pm8
# Round 9: paper stack 47b5cde (STACK.md pins) in ve9 (plain) / ve9t (radical.prof,
# traced runs); R9-1 alone uses ve8c (a64effc, as radical.3:8010 and D2b).
# Harnesses from this checkout (branch exp/pm-round9-20261202).  Knobs:
#   VE                            venv (default ve9)
#   RADICAL_ORBIT_WS_COMPRESSION  unset = orbit's default (auto)
module load cray-python/3.12.12
VE=${VE:-$W/ve9}
source $VE/bin/activate
export PATH=$VE/bin:$PATH
cd $W/digital.twins
X=experiments/dt-paper
D=stack-r9-20261202
[ -n "${RADICAL_ORBIT_WS_COMPRESSION:-}" ] && export RADICAL_ORBIT_WS_COMPRESSION
export R8_VENV=$VE
export PIP_CACHE_DIR=$W/cache/pip
mkdir -p $W/orbit-logs $W/tls $W/logs
source $W/digital.twins/$X/r9/lib-safe.sh
