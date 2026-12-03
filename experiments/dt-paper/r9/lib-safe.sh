# Round 9 safety helper, sourced by every r9 runner (after env-r9.sh, so $W is set).
# All process starts/stops go through safe-proc, all deletes through safe-rm,
# Slurm cancels only by recorded job id.  Liveness: [ -d /proc/$PID ], never kill -0.
SPBIN=${SPBIN:-/pscratch/sd/m/merzky/dots-340d4f0/bin}
export PATH=$SPBIN:$PATH
SP=$SPBIN/safe-proc
SRM=$SPBIN/safe-rm
export SP SRM
export SAFE_PROC_STATE=$W/r9-safe-proc
export SAFE_RM_REGISTRY=$W/r9-safe-rm-registry.json
mkdir -p $SAFE_PROC_STATE $W/r9-scratch
alive() { [ -n "${1:-}" ] && [ -d /proc/$1 ]; }
# start CMD on NODE under a safe-proc root tagged TAG (background); output to LOG
remote_run() {  # NODE TAG LOG CMD...
  local node=$1 tag=$2 log=$3; shift 3
  srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w $node --export=ALL $SP run $tag -- "$@" > $log 2>&1 &
}
remote_stop() {  # NODE TAG [GRACE]
  srun --overlap -N1 -n1 -w $1 $SP stop $2 --grace ${3:-20}
}
remote_list() {  # NODE TAG
  srun --overlap -N1 -n1 -w $1 $SP list $2
}
# pid of the process in session TAG (this node) whose command line matches
# PATTERN, skipping Dragon launchers, bash wrappers and timeout (pitfall 10).
# Only for samplers and py-spy: never feed it to a signal.
sp_pid() {  # TAG PATTERN
  $SP list $1 2>/dev/null | awk '$1 ~ /^[0-9]+$/ && $2 == "pgid"' | grep -F -- "$2" \
    | grep -v -e '/dragon -s' -e ' dragon -s' -e 'bash -c' -e 'timeout ' | head -1 | awk '{print $1}'
}
# isolation check: ~/.radical/orbit entries newer than STAMP (must be empty)
isolation_check() {  # STAMP OUTFILE
  find ~/.radical/orbit -newer $1 | tee $2
}
