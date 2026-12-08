#!/bin/bash
# R11: the real WindField twin (R10 pre-warm) on a task-dispatcher pool of
# GPU pilots, with the broker and the DT service OUTSIDE NERSC (radical.3).
# This is the service job (one CPU node): it runs the psij endpoint that the
# dispatcher submits the pilots through, the sensor and the client
# (r11/r11_client.py); the pilots are GPU jobs the dispatcher submits itself.
# Derived from e5-persistence/pool/run_pool_pm.sh (submit layout), minus the
# broker, plus the R10 WindField setup of r10/run_r10_one.sh on the pilots.
#
#   sbatch -A m5290 -q regular -C cpu -N 1 -t 02:00:00 r11/run_r11.sh [r11_client.py args]
#   run_r11.sh ep kill-job NAME JOB        called by r11_client.py (scancel a pilot)
#
# PILOT_ENV: extra 'K=V K=V' exported on the pilots (L1: R12_TWO_PHASE=1).
#
# Needs in $RUN/tls (copied from radical.3:dt-r11/run/tls/ by scp before the
# job; never through the channel): broker_cert.pem, broker.token.
#
# Environment: W (dt-pm8), STACK (pool-pm stack sources), XGF_DIR, BROKER
# (https://95.217.193.116:8010), TLS (dir with the cert and token), OUT,
# SAFE_PROC, SAFE_RM, SAFE_PROC_STATE, PILOT_QOS (regular), PILOT_ACCOUNT
# (m5290_g), PREWARM_N (128).
#SBATCH -J r11-pool
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r11-pool-%j.out
set -uo pipefail
export W=${W:-/pscratch/sd/m/merzky/dt-pm8}
HERE=${HERE:-$W/digital.twins/experiments/dt-paper/r11}
SELF=$HERE/run_r11.sh
export STACK=${STACK:-/pscratch/sd/m/merzky/pool-pm/stack}
# ORBIT checkout (default: the stack's); R11 uses b1c9151 + the executor fix 87dfce1
export ORBIT=${ORBIT:-$STACK/radical.orbit}
export ENV=${ENV:-/pscratch/sd/m/merzky/dt-pm2/xgf/env}
export VE=${VE:-$W/ve8-xgf}
export PY=$VE/bin/python
export XGF_DIR=${XGF_DIR:-$W/xGFabric}
export BROKER=${BROKER:-https://95.217.193.116:8010}
export TLS=${TLS:-$W/r11-tls}
export SAFE_PROC=${SAFE_PROC:-$HOME/dots/bin/safe-proc}
export SAFE_RM=${SAFE_RM:-$HOME/dots/bin/safe-rm}
export SAFE_PROC_STATE=${SAFE_PROC_STATE:-$W/r11-safe-proc}
# pinned before HOME moves into the run dir (safe-rm reads its registry from HOME)
export SAFE_RM_REGISTRY=${SAFE_RM_REGISTRY:-$HOME/.cache/safe-rm/registry.json}
export PILOT_QOS=${PILOT_QOS:-regular} PILOT_ACCOUNT=${PILOT_ACCOUNT:-m5290_g}
export PREWARM_N=${PREWARM_N:-128}

grp_member() {
    "$SAFE_PROC" list "$1" 2>/dev/null | awk -v g="$2" '$2 == "pgid" && $3 == g {print $1; exit}'
}

# -- pilot control (called by r11_client.py on the service node) ----------------
if [ "${1:-}" = ep ]; then
    : "${RUN:?}" "${R11_TAG:?}"
    act=$2; name=$3; job=${4:-}; pidf=$RUN/ep/$name.pid
    case $act in
    start)
        # the psij endpoint on this node (the only endpoint the job starts)
        unset_slurm=$(env | awk -F= '/^SLURM_/ && $1 != "SLURM_JOB_ID" {printf "-u %s ", $1}')
        setsid sh -c 'echo $$ > "$0"; exec "$@"' "$pidf" env $unset_slurm \
            RADICAL_ORBIT_LOG_FILE=$RUN/logs/endpoint-$name.log \
            PATH="$RUN/bin:$PATH" SBATCH_ACCOUNT=$PILOT_ACCOUNT \
            "$PY" "$ORBIT/bin/radical-orbit-endpoint.py" -n "$name" \
            -u "$RADICAL_ORBIT_BROKER_URL" -p default,psij --tunnel none \
            > "$RUN/logs/endpoint-$name.console.log" 2>&1 < /dev/null &
        for _ in $(seq 300); do [ -s "$pidf" ] && break; sleep 0.1; done
        [ -s "$pidf" ] || { echo "no pid file $pidf"; exit 1; }
        echo "started $name pid $(cat "$pidf")" ;;
    stop)
        [ -s "$pidf" ] || exit 0
        m=$(grp_member "$R11_TAG" "$(cat "$pidf")")
        [ -n "$m" ] && "$SAFE_PROC" kill "$R11_TAG" "$m" --group --signal TERM
        sleep 5; "$SAFE_RM" --yes "$pidf" > /dev/null; echo "stopped $name" ;;
    kill-job)
        sid=$(cat "$RUN/ep/$name.slurmid" 2>/dev/null)
        [ -n "$sid" ] || { echo "no Slurm id recorded for $name (psij job $job)"; exit 1; }
        echo "$(date -u +%FT%TZ) $name psij=$job slurm=$sid" >> "$RUN/ep/jobmap.txt"
        "$SAFE_PROC" job-add "$R11_TAG" "$sid" 2>/dev/null
        scancel "$sid" && echo "scancel $sid ($name, psij $job)" ;;
    *) echo "unknown ep action: $act" >&2; exit 2 ;;
    esac
    exit 0
fi

# -- one run (inside its safe-proc session) --------------------------------------
if [ "${1:-}" = _inner ]; then
    shift
    N0=$(hostname -s)
    export RADICAL_ORBIT_BROKER_URL=$BROKER
    export PYTHONPATH=$ORBIT/src:$STACK/rhapsody/src:${DT_SRC:-$STACK/digital.twins/src}:$STACK/radical.asyncflow/src:$STACK/ROSE:$XGF_DIR
    export PYTHONPATH=$PYTHONPATH:$STACK/digital.twins/experiments/dt-paper/e5-persistence/pool
    export DT_STREAM_BACKEND=orbit
    touch "$RUN/stamp"
    export HOME=$RUN/home
    mkdir -p "$HOME/.radical/orbit"; chmod 700 "$HOME/.radical" "$HOME/.radical/orbit"
    cp "$TLS/broker_cert.pem" "$TLS/broker.token" "$HOME/.radical/orbit/"
    chmod 600 "$HOME/.radical/orbit/"*
    export RADICAL_ORBIT_BROKER_CERT=$HOME/.radical/orbit/broker_cert.pem
    export RADICAL_ORBIT_BROKER_TOKEN=$(cat "$HOME/.radical/orbit/broker.token")

    # R10 WindField setup (as r10/run_r10_one.sh), shared by the pilots
    export PG=$RUN/playground
    export TD=$RUN/timing; mkdir -p "$TD" "$PG/profiler/pi_profiler" "$PG/profiler/nersc_profiler"
    cp "$XGF_DIR/tasks/profiler/pi_profiler/data.csv.sample" "$PG/profiler/pi_profiler/data.csv"
    export PLAYGROUND_DIR=$PG R8_TIMING_DIR=$TD R8_WARM_MODEL=1 R8_FS=/pscratch
    export R10_PREWARM=1 R10_PREWARM_N=$PREWARM_N R10_PREWARM_HOLD=${R10_PREWARM_HOLD:-60}
    export R10_REF_DIR=${R10_REF_DIR:-/pscratch/sd/m/merzky/xgf_playground/WindField}
    export TF_CPP_MIN_LOG_LEVEL=1
    NV=$(ls -d $ENV/lib/python3.12/site-packages/nvidia/*/lib | paste -sd:)

    echo "pool_login $N0" > "$RUN/ep/nodes.txt"
    mkdir -p "$RUN/bin"
    # the pilot wrapper psij's job runs on the pilot's GPU node: records the
    # Slurm id and node, then the endpoint under Dragon (foreground: scancel
    # ends it), with the R10 WindField environment
    cat > "$RUN/bin/radical-orbit-endpoint-wrapper.sh" <<SHIM
#!/bin/bash
name=pilot; prev=
for a in "\$@"; do [ "\$prev" = -n ] && name=\$a; prev=\$a; done
echo "\${SLURM_JOB_ID:-none}" > "$RUN/ep/\$name.slurmid"
echo "\$(hostname -s) \$(date -u +%FT%T.%NZ) \$(nvidia-smi -L 2>/dev/null | head -1)" > "$RUN/ep/\$name.started"
export PYTHONPATH=$PYTHONPATH HOME=$HOME PATH=$VE/bin:$ENV/bin:\$PATH
export LD_LIBRARY_PATH=$NV\${LD_LIBRARY_PATH:+:\$LD_LIBRARY_PATH}
export RADICAL_ORBIT_BROKER_TOKEN=$RADICAL_ORBIT_BROKER_TOKEN
export RADICAL_ORBIT_BROKER_CERT=$RADICAL_ORBIT_BROKER_CERT
export RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0
export DT_STREAM_BACKEND=orbit TF_FORCE_GPU_ALLOW_GROWTH=true TF_CPP_MIN_LOG_LEVEL=1
export XGF_DIR=$XGF_DIR XGF_WORKSPACE=$PG PLAYGROUND_DIR=$PG R8_TIMING_DIR=$TD R8_WARM_MODEL=1 R8_FS=/pscratch
export R10_PREWARM=1 R10_REF_DIR=$R10_REF_DIR
export ${PILOT_ENV:-R11_NO_EXTRA_ENV=1}
export RADICAL_ORBIT_LOG_FILE=$RUN/logs/pilot-\$name.log
cd $XGF_DIR
ulimit -Sn \$(ulimit -Hn)
exec dragon -s $VE/bin/radical-orbit-endpoint.py "\$@" --tunnel none \
    > "$RUN/logs/pilot-\$name.console.log" 2>&1
SHIM
    # Perlmutter: no explicit partition; psij's partition line carries the
    # QOS, plus the GPU constraint
    cat > "$RUN/bin/sbatch" <<'SB'
#!/bin/bash
script=${@: -1}
if [ -f "$script" ]; then
    q=$(sed -n 's/^#SBATCH --partition="\(.*\)"$/\1/p' "$script")
    [ -n "$q" ] && sed -i "s/^#SBATCH --partition=.*$/#SBATCH --qos=$q\n#SBATCH --constraint=gpu/" "$script"
    cp "$script" "${SBATCH_SHIM_LOG:-/dev/null}.$(date +%s%N)" 2>/dev/null
fi
exec /usr/bin/sbatch "$@"
SB
    chmod +x "$RUN/bin/radical-orbit-endpoint-wrapper.sh" "$RUN/bin/sbatch"
    export SBATCH_SHIM_LOG=$RUN/logs/sbatch-script

    cleanup() {
        trap - EXIT INT TERM
        # first close the run's DT session on the broker: the dispatcher
        # tears its pool down (no stray replacement pilots after an abort)
        [ -s "$RUN/results.json" ] && timeout 60 "$PY" "$HERE/close_session.py" "$RUN/results.json"
        "$SELF" ep stop pool_login
        for f in "$RUN"/ep/*.slurmid; do
            [ -s "$f" ] && "$SAFE_PROC" job-add "$R11_TAG" "$(cat "$f")" 2>/dev/null
        done
        echo "--- pilot jobs still queued/running (cancelled by recorded id):"
        "$SAFE_PROC" job-cancel "$R11_TAG"
        echo "--- left in session $R11_TAG:"
        "$SAFE_PROC" list "$R11_TAG" | tee "$RUN/leftovers.txt"
        echo "--- real ~/.radical/orbit newer than the run's start (must be empty):"
        find "$REAL_HOME/.radical/orbit" -newer "$RUN/stamp" 2>/dev/null | tee "$RUN/isolation-check.txt"
        echo "run directory: $RUN"
    }
    trap cleanup EXIT INT TERM

    {
        echo "start: $(date -u +%FT%TZ)  host: $N0  job: $SLURM_JOB_ID  tag: $R11_TAG"
        echo "broker: $BROKER  python: $("$PY" -c 'import sys; print(sys.executable, sys.version.split()[0])')"
        echo "  radical.orbit: $(git -C "$ORBIT" rev-parse --short HEAD 2>/dev/null || cat "$ORBIT/.commit")"
        for r in rhapsody digital.twins radical.asyncflow ROSE; do
            echo "  $r: $(cat "$STACK/$r/.commit" 2>/dev/null || echo '?')"
        done
        echo "  xGFabric: $(git -C "$XGF_DIR" rev-parse --short HEAD) ($(git -C "$XGF_DIR" rev-parse --abbrev-ref HEAD))"
        echo "  digital.twins harness: $(git -C "$W/digital.twins" rev-parse --short HEAD)"
        echo "client args: $*"
    } | tee "$RUN/launch.txt"

    "$SELF" ep start pool_login || exit 3
    w=$(timeout 200 "$PY" "$W/digital.twins/experiments/dt-paper/r8/wait_endpoint.py" "$BROKER" pool_login 180)
    echo "pool_login up after $w s"
    # record every pilot's Slurm id as it appears (job-add to this session)
    ( while true; do
        for id in $(cat "$RUN"/ep/*.slurmid 2>/dev/null) \
                  $(squeue --me -h -o '%i %j' | awk '$2 ~ /\.job$/ {print $1}'); do
            grep -qx "$id" "$RUN/ep/recorded.txt" 2>/dev/null && continue
            "$SAFE_PROC" job-add "$R11_TAG" "$id" && echo "$id" >> "$RUN/ep/recorded.txt"
        done
        sleep 5
      done ) &
    RADICAL_ORBIT_LOG_FILE=$RUN/logs/sensor.log CUDA_VISIBLE_DEVICES= \
        "$PY" "$W/digital.twins/experiments/dt-paper/e6-use-cases/p8b_sensor.py" --interval "${INTERVAL:-1}" \
        > "$RUN/logs/sensor.console.log" 2>&1 < /dev/null &
    RADICAL_ORBIT_LOG_FILE=$RUN/logs/client.log CUDA_VISIBLE_DEVICES= \
        "$PY" "$HERE/r11_client.py" --xgf "$XGF_DIR" --login pool_login \
            --account "$PILOT_ACCOUNT" --queue "$PILOT_QOS" \
            --kill-cmd "$SELF ep kill-job {ep} {job}" \
            --out "$RUN/results.json" "$@" 2>&1 | tee "$RUN/client.console.log"
    echo "client rc=${PIPESTATUS[0]}"
    exit 0
fi

# -- the batch script ------------------------------------------------------------
export REAL_HOME=$HOME
OUT=${OUT:-$W/digital.twins/experiments/dt-paper/results/r11-windfield-pool}
mkdir -p "$OUT" "$SAFE_PROC_STATE"
export RUN=$OUT/run-$SLURM_JOB_ID-$(date +%Y%m%d-%H%M%S)
mkdir -p "$RUN"/{home,logs,ep}
"$SAFE_RM" register "$RUN" || { echo "cannot register $RUN"; exit 3; }
export R11_TAG=r11-$(basename "$RUN")
echo "=== $(date -u +%FT%TZ) run $RUN args: $*"
"$SAFE_PROC" run "$R11_TAG" --grace 20 -- "$SELF" _inner "$@"
echo "=== $(date -u +%FT%TZ) run $RUN ended rc=$?"
echo "--- squeue --me at the end:"; squeue --me -h -o "%i %j %T"
