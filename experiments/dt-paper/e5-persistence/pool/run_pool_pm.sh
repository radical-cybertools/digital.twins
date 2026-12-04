#!/bin/bash
# E5 pool on Perlmutter: run_pool_local.sh's design spread over the nodes of one
# Slurm job.  Submit it with sbatch (it is its own batch script):
#
#   MODE=adopt  sbatch -A m5290 -q regular -N 3 -t 00:40:00 run_pool_pm.sh [pool_loss.py args]
#   MODE=submit sbatch -A m5290 -q regular -N 1 -t 01:00:00 run_pool_pm.sh [pool_loss.py args]
#   RUNS="adopt|--cycles 3 ...;adopt|--cycles 0 --warmup 600 --persist full" sbatch ... run_pool_pm.sh
#                                         several runs, one after the other, in one job
#   run_pool_pm.sh ep start|kill|stop|kill-job NAME [JOB]
#                                         endpoint control, called by pool_loss.py
#
# Node 0 of the job is the service node: the broker (plugins dt,task_dispatcher)
# with the DT service, and the pool_loss.py client, all listening on its hsn0
# address with a throwaway cert (SAN: that IP and the node name) and token.
#   adopt   two endpoints, pool_ep_a on node 1 and pool_ep_b on node 2, in one
#           class pool (pilot: endpoint).  `ep start` runs the endpoint through
#           `srun --overlap -w NODE` under `safe-proc run <tag>` on that node;
#           the endpoint leads its own process group and writes its own pid
#           file; `ep kill` is `safe-proc kill <tag> <pid> --group` on that node.
#   submit  one psij endpoint (pool_login) on the service node; the dispatcher
#           submits the pilots as Slurm jobs through it (sbatch works from
#           compute nodes; this keeps the login node out of it).  A pilot's
#           wrapper (shim on PATH) writes the pilot's Slurm job id and node next
#           to its pid file; `ep kill-job NAME JOB` maps the endpoint NAME to
#           that Slurm id (JOB, the psij id pool_loss.py passes, is recorded
#           in ep/jobmap.txt next to it) and runs `scancel <id>` on that id
#           only.  Every Slurm id that appears is recorded with `safe-proc
#           job-add`; at the end `safe-proc job-cancel` cancels the ones still
#           queued or running (by recorded id only).  Perlmutter refuses an
#           explicit --partition, so an sbatch shim on the psij endpoint's PATH
#           turns psij's `#SBATCH --partition="<qos>"` line into
#           `--qos=<qos> --constraint=cpu` (the pool's `queue` is the QOS).
# Every run: a fresh run directory under OUT registered with safe-rm, HOME
# inside it, everything under `safe-proc run <tag>`, pid files written by the
# processes themselves, the real ~/.radical/orbit isolation-checked.  The
# dispatcher's SQLite state (WAL) lives on the service node's /tmp (Lustre is
# no place for a WAL): $HOME/.radical/orbit/task_dispatcher is a symlink to a
# registered /tmp run dir, copied back into the run dir at the end.
#
# Environment: STACK (pinned checkouts; sources go on PYTHONPATH), PY (python
# with the dependencies), OUT, PORT (8291), RUNS, MODE, SAFE_PROC, SAFE_RM,
# SAFE_PROC_STATE, SAFE_RM_REGISTRY, PILOT_QOS (debug).
#SBATCH -J pool-pm
#SBATCH -C cpu
#SBATCH -o /pscratch/sd/m/merzky/pool-pm/logs/pool-pm-%j.out
set -uo pipefail
HERE=${HERE:-/pscratch/sd/m/merzky/pool-pm/digital.twins/experiments/dt-paper/e5-persistence/pool}
SELF=$HERE/run_pool_pm.sh
export STACK=${STACK:-/pscratch/sd/m/merzky/pool-pm/stack}
export PY=${PY:-/pscratch/sd/m/merzky/dt-pm8/ve9/bin/python}
export SAFE_PROC=${SAFE_PROC:-/pscratch/sd/m/merzky/dots-340d4f0/bin/safe-proc}
export SAFE_RM=${SAFE_RM:-/pscratch/sd/m/merzky/dots-340d4f0/bin/safe-rm}
export SAFE_PROC_STATE=${SAFE_PROC_STATE:-/pscratch/sd/m/merzky/pool-pm/safe-proc}
export SAFE_RM_REGISTRY=${SAFE_RM_REGISTRY:-/pscratch/sd/m/merzky/pool-pm/safe-rm-registry.json}
BACKEND=${BACKEND:-concurrent}
orbit_bin() { echo "$STACK/radical.orbit/bin"; }

# a live descendant of session $1 in process group $2 (run on the node that has it)
grp_member() {
    "$SAFE_PROC" list "$1" 2>/dev/null | awk -v g="$2" '$2 == "pgid" && $3 == g {print $1; exit}'
}

# -- endpoint control (called by pool_loss.py on the service node) -------------
if [ "${1:-}" = ep ]; then
    : "${RUN:?}" "${E5POOL_TAG:?}"
    act=$2; name=$3; job=${4:-}; pidf=$RUN/ep/$name.pid
    mkdir -p "$RUN/ep" "$RUN/logs"
    node=$(awk -v n="$name" '$1 == n {print $2}' "$RUN/ep/nodes.txt" 2>/dev/null)
    here=$(hostname -s)
    case $act in
    start)
        n=$(( $(cat "$RUN/ep/$name.count" 2>/dev/null || echo 0) + 1 ))
        echo $n > "$RUN/ep/$name.count"
        tag=$E5POOL_TAG-$name-$n
        echo "$tag" > "$RUN/ep/$name.tag"
        envs=(RADICAL_ORBIT_LOG_FILE=$RUN/logs/endpoint-$name-$n.log
              RADICAL_ORBIT_RHAPSODY_BACKEND=$BACKEND RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0
              DT_TEST_ENDPOINT_TAG=$name)
        cmd=("$PY" "$(orbit_bin)/radical-orbit-endpoint.py" -n "$name"
             -u "$RADICAL_ORBIT_BROKER_URL" -p default --tunnel none)
        if [ -z "$node" ] || [ "$node" = "$here" ]; then
            # the psij endpoint keeps SLURM_JOB_ID, so it takes the compute
            # role (rhapsody loads only there; pool_loss.py waits for rhapsody
            # on every --endpoints entry, as the laptop's standalone role has
            # both), and psij is named explicitly (not in the compute default)
            cmd=("$PY" "$(orbit_bin)/radical-orbit-endpoint.py" -n "$name"
                 -u "$RADICAL_ORBIT_BROKER_URL" -p default,psij --tunnel none)
            # on the service node itself (submit mode's psij endpoint): already
            # inside the run's safe-proc session; strip the job's SLURM_* but
            # SLURM_JOB_ID so the sbatch calls it makes are plain submissions
            unset_slurm=$(env | awk -F= '/^SLURM_/ && $1 != "SLURM_JOB_ID" {printf "-u %s ", $1}')
            setsid sh -c 'echo $$ > "$0"; exec "$@"' "$pidf" env $unset_slurm "${envs[@]}" \
                PATH="$RUN/bin:$PATH" SBATCH_ACCOUNT=m5290 "${cmd[@]}" \
                > "$RUN/logs/endpoint-$name-$n.console.log" 2>&1 < /dev/null &
        else
            # on its own node: a safe-proc root there, the endpoint a group leader under it
            srun --overlap -N1 -n1 -c 32 --cpu-bind=none -w "$node" --export=ALL \
                "$SAFE_PROC" run "$tag" --grace 10 -- \
                setsid sh -c 'echo $$ > "$0"; exec "$@"' "$pidf" env "${envs[@]}" "${cmd[@]}" \
                > "$RUN/logs/endpoint-$name-$n.console.log" 2>&1 < /dev/null &
        fi
        for _ in $(seq 300); do [ -s "$pidf" ] && break; sleep 0.1; done
        [ -s "$pidf" ] || { echo "no pid file $pidf"; exit 1; }
        echo "started $name on ${node:-$here} pid $(cat "$pidf") tag $tag" ;;
    kill|stop)
        [ -s "$pidf" ] || { [ "$act" = stop ] && exit 0; echo "no pid file for $name"; exit 1; }
        pg=$(cat "$pidf"); tag=$(cat "$RUN/ep/$name.tag" 2>/dev/null || echo "$E5POOL_TAG")
        sig=KILL; [ "$act" = stop ] && sig=TERM
        if [ -z "$node" ] || [ "$node" = "$here" ]; then
            m=$(grp_member "$E5POOL_TAG" "$pg")
            [ -n "$m" ] && "$SAFE_PROC" kill "$E5POOL_TAG" "$m" --group --signal $sig
        else
            srun --overlap -N1 -n1 -w "$node" --export=ALL "$SAFE_PROC" kill "$tag" "$pg" --group --signal $sig
        fi
        rc=$?
        [ "$act" = stop ] && sleep 5
        "$SAFE_RM" --yes "$pidf" > /dev/null
        echo "$([ "$act" = stop ] && echo stopped || echo killed) $name pgid $pg on ${node:-$here} rc=$rc" ;;
    kill-job)
        # a submitted pilot: its Slurm id, written by its own wrapper inside the job
        sid=$(cat "$RUN/ep/$name.slurmid" 2>/dev/null)
        [ -n "$sid" ] || { echo "no Slurm id recorded for $name (psij job $job)"; exit 1; }
        echo "$(date -u +%FT%TZ) $name psij=$job slurm=$sid" >> "$RUN/ep/jobmap.txt"
        "$SAFE_PROC" job-add "$E5POOL_TAG" "$sid" 2>/dev/null
        scancel "$sid" && echo "scancel $sid ($name, psij $job)" ;;
    *) echo "unknown ep action: $act" >&2; exit 2 ;;
    esac
    exit 0
fi

# -- one run (inside its safe-proc session on the service node) ---------------
if [ "${1:-}" = _inner ]; then
    shift
    MODE=$1; shift
    N0=$(hostname -s)
    IP0=$(ip -4 -o addr show hsn0 | awk '{print $4}' | cut -d/ -f1 | head -1)
    PORT=${PORT:-8291}
    export RADICAL_ORBIT_BROKER_URL=https://$IP0:$PORT
    export DT_STREAM_PUB_ADDR=tcp://$IP0:$((PORT + 1000))
    export DT_STREAM_SUB_ADDR=tcp://$IP0:$((PORT + 1001))
    export PYTHONPATH=$STACK/radical.orbit/src:$STACK/rhapsody/src:$STACK/digital.twins/src:$STACK/radical.asyncflow/src:$STACK/ROSE
    touch "$RUN/stamp"
    export HOME=$RUN/home
    T=$RUN/tls; chmod 700 "$T"
    openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=e5-pool" \
        -addext "subjectAltName=IP:$IP0,IP:127.0.0.1,DNS:$N0,DNS:localhost" \
        -keyout "$T/broker_key.pem" -out "$T/broker_cert.pem" 2>/dev/null
    "$PY" -c "import secrets; print(secrets.token_urlsafe(32))" > "$T/broker.token"
    chmod 600 "$T"/*
    export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
    export RADICAL_ORBIT_BROKER_TOKEN=$(cat "$T/broker.token")
    mkdir -p "$HOME/.radical/orbit"; chmod 700 "$HOME/.radical" "$HOME/.radical/orbit"
    cp "$T/broker_cert.pem" "$T/broker.token" "$HOME/.radical/orbit/"
    # dispatcher state (SQLite, WAL) on node-local /tmp, in a registered run dir
    TMPD=/tmp/pool-pm-$SLURM_JOB_ID/$(basename "$RUN")
    mkdir -p "$TMPD/task_dispatcher"
    "$SAFE_RM" register "$TMPD" || { echo "cannot register $TMPD"; exit 3; }
    ln -s "$TMPD/task_dispatcher" "$HOME/.radical/orbit/task_dispatcher"
    echo "dispatcher state: $TMPD/task_dispatcher on $N0 (node-local), copied back at the end" > "$RUN/dispatcher-state.txt"

    EPS=pool_ep_a,pool_ep_b
    if [ "$MODE" = submit ]; then
        EPS=pool_login
        echo "pool_login $N0" > "$RUN/ep/nodes.txt"
        mkdir -p "$RUN/bin"
        # the pilot wrapper psij's job runs on the pilot's node: records the Slurm
        # id and node, then the endpoint (foreground: scancel ends it)
        cat > "$RUN/bin/radical-orbit-endpoint-wrapper.sh" <<SHIM
#!/bin/bash
name=pilot; prev=
for a in "\$@"; do [ "\$prev" = -n ] && name=\$a; prev=\$a; done
echo "\${SLURM_JOB_ID:-none}" > "$RUN/ep/\$name.slurmid"
echo "\$(hostname -s) \$(date -u +%FT%T.%NZ)" > "$RUN/ep/\$name.started"
export PYTHONPATH=$PYTHONPATH HOME=$HOME
export RADICAL_ORBIT_BROKER_TOKEN=$RADICAL_ORBIT_BROKER_TOKEN
export RADICAL_ORBIT_BROKER_CERT=$RADICAL_ORBIT_BROKER_CERT
export RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 DT_TEST_ENDPOINT_TAG=\$name
export RADICAL_ORBIT_LOG_FILE=$RUN/logs/pilot-\$name.log
exec "$PY" "$(orbit_bin)/radical-orbit-endpoint.py" "\$@" --tunnel none \
    > "$RUN/logs/pilot-\$name.console.log" 2>&1
SHIM
        # Perlmutter: no explicit partition; psij's partition line carries the QOS
        cat > "$RUN/bin/sbatch" <<'SB'
#!/bin/bash
script=${@: -1}
if [ -f "$script" ]; then
    q=$(sed -n 's/^#SBATCH --partition="\(.*\)"$/\1/p' "$script")
    [ -n "$q" ] && sed -i "s/^#SBATCH --partition=.*$/#SBATCH --qos=$q\n#SBATCH --constraint=cpu/" "$script"
    cp "$script" "${SBATCH_SHIM_LOG:-/dev/null}.$(date +%s%N)" 2>/dev/null
fi
exec /usr/bin/sbatch "$@"
SB
        chmod +x "$RUN/bin/radical-orbit-endpoint-wrapper.sh" "$RUN/bin/sbatch"
        export SBATCH_SHIM_LOG=$RUN/logs/sbatch-script
    else
        NODES=($(scontrol show hostnames "$SLURM_JOB_NODELIST" | grep -v "^$N0$"))
        printf 'pool_ep_a %s\npool_ep_b %s\n' "${NODES[0]}" "${NODES[1]}" > "$RUN/ep/nodes.txt"
    fi

    cleanup() {
        trap - EXIT INT TERM
        for ep in ${EPS//,/ }; do "$SELF" ep stop "$ep"; done
        if [ "$MODE" = submit ]; then
            for f in "$RUN"/ep/*.slurmid; do
                [ -s "$f" ] && "$SAFE_PROC" job-add "$E5POOL_TAG" "$(cat "$f")" 2>/dev/null
            done
            echo "--- pilot jobs still queued/running (cancelled by recorded id):"
            "$SAFE_PROC" job-cancel "$E5POOL_TAG"
        fi
        [ -s "$RUN/broker.pid" ] && {
            m=$(grp_member "$E5POOL_TAG" "$(cat "$RUN/broker.pid")")
            [ -n "$m" ] && "$SAFE_PROC" kill "$E5POOL_TAG" "$m" --group --signal TERM; sleep 5; }
        cp -a "$TMPD/task_dispatcher" "$RUN/dispatcher-state" 2>/dev/null
        "$SAFE_RM" --yes --root "$TMPD" > /dev/null && "$SAFE_RM" unregister "$TMPD" > /dev/null
        echo "--- left in session $E5POOL_TAG:"
        "$SAFE_PROC" list "$E5POOL_TAG" | tee "$RUN/leftovers.txt"
        echo "--- real ~/.radical/orbit newer than the run's start (must be empty):"
        find "$REAL_HOME/.radical/orbit" -newer "$RUN/stamp" 2>/dev/null | tee "$RUN/isolation-check.txt"
        echo "run directory: $RUN"
    }
    trap cleanup EXIT INT TERM

    {
        echo "start: $(date -u +%FT%TZ)  host: $N0 ($IP0)  job: $SLURM_JOB_ID  safe-proc tag: $E5POOL_TAG"
        echo "python: $("$PY" -c 'import sys; print(sys.executable, sys.version.split()[0])')"
        echo "STACK=$STACK PORT=$PORT MODE=$MODE EPS=$EPS BACKEND=$BACKEND nodes: $(cat "$RUN/ep/nodes.txt" | tr '\n' ' ')"
        for r in radical.orbit rhapsody digital.twins radical.asyncflow ROSE; do
            echo "  $r: $(cat "$STACK/$r/.commit" 2>/dev/null || echo '?')"
        done
        echo "client args: $*"
    } | tee "$RUN/launch.txt"

    RADICAL_ORBIT_LOG_FILE=$RUN/logs/broker.log \
        setsid sh -c 'echo $$ > "$0"; exec "$@"' "$RUN/broker.pid" \
        "$PY" "$(orbit_bin)/radical-orbit-broker.py" --host "$IP0" --port "$PORT" \
        --plugins dt,task_dispatcher > "$RUN/logs/broker.console.log" 2>&1 < /dev/null &
    for _ in $(seq 100); do [ -s "$RUN/broker.pid" ] && break; sleep 0.1; done
    for _ in $(seq 60); do
        curl -sk -o /dev/null "$RADICAL_ORBIT_BROKER_URL/" && break
        [ -n "$(grp_member "$E5POOL_TAG" "$(cat "$RUN/broker.pid")")" ] || { echo "broker died"; tail -30 "$RUN/logs/broker.console.log"; exit 3; }
        sleep 0.5
    done
    if [ "$MODE" = submit ]; then
        # record every pilot's Slurm id as it appears (job-add to this session)
        # (running pilots: the id their wrapper wrote; still-queued pilots: the
        # Slurm job whose name is "<psij id>.job" for a psij id the dispatcher
        # reported in the client log, so a pilot never started is recorded too)
        ( while true; do
            ids=$(cat "$RUN"/ep/*.slurmid 2>/dev/null)
            psij=$(grep -o '"job": "[0-9a-f-]\{36\}"' "$RUN/client.console.log" 2>/dev/null | cut -d'"' -f4 | sort -u)
            [ -n "$psij" ] && ids="$ids $(squeue --me -h -o '%i %j' | awk -v l="$(echo $psij)" \
                'BEGIN{n=split(l,a," "); for(i=1;i<=n;i++) w[a[i]".job"]=1} ($2 in w){print $1}')"
            for id in $ids; do
                grep -qx "$id" "$RUN/ep/recorded.txt" 2>/dev/null && continue
                "$SAFE_PROC" job-add "$E5POOL_TAG" "$id" && echo "$id" >> "$RUN/ep/recorded.txt"
            done
            sleep 5
          done ) &
    fi
    RADICAL_ORBIT_LOG_FILE=$RUN/logs/client.log \
        "$PY" "$HERE/pool_loss.py" --broker "$RADICAL_ORBIT_BROKER_URL" --mode "$MODE" \
            --endpoints "$EPS" --start-cmd "$SELF ep start {ep}" \
            --kill-cmd "$SELF ep $([ "$MODE" = submit ] && echo kill-job || echo kill) {ep} {job}" \
            --stop-cmd "$SELF ep stop {ep}" \
            --dispatcher-state "$HOME/.radical/orbit/task_dispatcher" \
            --out "$RUN/results.json" "$@" 2>&1 | tee "$RUN/client.console.log"
    echo "client rc=${PIPESTATUS[0]}"
    exit 0
fi

# -- the batch script: one or more runs in this job ---------------------------
export REAL_HOME=$HOME
OUT=${OUT:-/pscratch/sd/m/merzky/pool-pm/runs}
mkdir -p "$OUT" "$SAFE_PROC_STATE"
echo "job $SLURM_JOB_ID nodes $(scontrol show hostnames "$SLURM_JOB_NODELIST" | tr '\n' ' ') $(scontrol show job "$SLURM_JOB_ID" | grep -o 'OverSubscribe=[A-Z]*')"
RUNS=${RUNS:-"${MODE:-adopt}|$*"}
IFS=';' read -ra SPECS <<< "$RUNS"
for spec in "${SPECS[@]}"; do
    mode=${spec%%|*}; args=${spec#*|}
    export RUN=$OUT/$mode-$SLURM_JOB_ID-$(date +%Y%m%d-%H%M%S)
    mkdir -p "$RUN"/{home,tls,logs,ep}
    "$SAFE_RM" register "$RUN" || { echo "cannot register $RUN"; continue; }
    export E5POOL_TAG=e5pm-$(basename "$RUN")
    echo "=== $(date -u +%FT%TZ) run $RUN mode $mode args: $args"
    # shellcheck disable=SC2086
    "$SAFE_PROC" run "$E5POOL_TAG" --grace 10 -- "$SELF" _inner "$mode" $args
    echo "=== $(date -u +%FT%TZ) run $RUN ended rc=$?"
    sleep 5
done
echo "--- squeue --me at the end:"; squeue --me -h -o "%i %j %T"
