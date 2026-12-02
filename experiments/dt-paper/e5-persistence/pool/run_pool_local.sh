#!/bin/bash
# E5 pool: endpoint loss under a pool-backed DT session, all on one host.
#
#   run_pool_local.sh [pool_loss.py args ...]       a full run
#   run_pool_local.sh selftest                      cleanup dry run: fake broker,
#                                                   endpoints and an orphaned
#                                                   pilot; nothing real starts
#   run_pool_local.sh ep start|kill|stop NAME       endpoint control (needs $RUN
#                                                   and $E5POOL_TAG; pool_loss.py
#                                                   calls it)
#
# A full run makes a fresh run directory, registers it with safe-rm, and runs
# everything else under `safe-proc run <tag>`: the session root is a child
# subreaper, so every process the run starts (broker, endpoints, the pilots
# the dispatcher submits, their orphans) stays its descendant.  Processes are
# never found by name, command line, environment or a /proc scan: each one
# writes its own pid to a pid file when it starts, and every signal goes
# through `safe-proc kill <tag> PID --group`, which refuses anything that is
# not a descendant of the recorded root.  When the run ends, safe-proc TERMs
# (then KILLs) whatever descendants are left.  The only file the harness
# deletes (a stopped endpoint's pid file) goes through safe-rm.
#
# Inside the run, HOME points into the run directory (the real
# ~/.radical/orbit is never read or written), a throwaway TLS pair and token
# are made, and the broker listens on 127.0.0.1 only.
#
# Environment (all optional):
#   OUT     parent of the run directory   (default: ./pool-runs)
#   PY      python with the stack's dependencies (default: python3)
#   STACK   directory holding the pinned checkouts radical.orbit, rhapsody,
#           digital.twins, radical.asyncflow, ROSE; when set their sources go
#           on PYTHONPATH (no install) and ORBIT's bin/ is taken from there
#   PORT    broker port (default 8251); ZMQ stream ports PORT+1000, +1001
#   EPS     endpoint names (default: pool_ep_a,pool_ep_b)
#   BACKEND rhapsody backend on the endpoints (default: concurrent)
#   MODE    adopt (default): EPS are the pool's members, adopted as pilots;
#           submit: EPS names one login endpoint, the dispatcher submits the
#           pilots through its psij plugin (local executor here), and a
#           shim radical-orbit-endpoint-wrapper.sh in $RUN/bin starts each
#           pilot endpoint in a process group of its own and records its pid
#   SAFE_PROC, SAFE_RM   the tools (default: ~/dots/bin/safe-proc, safe-rm)

set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SELF="$HERE/$(basename "${BASH_SOURCE[0]}")"
PY=${PY:-python3}
BACKEND=${BACKEND:-concurrent}

orbit_bin() {
    if [ -n "${STACK:-}" ]; then echo "$STACK/radical.orbit/bin"
    else dirname "$(command -v radical-orbit-endpoint.py)"; fi
}

# a live (non-zombie) descendant of this run's root in process group $1, or
# nothing: a group outlives its leader when a wrapper (EP_WRAP) leads it
grp_member() {
    "$SAFE_PROC" list "$E5POOL_TAG" 2>/dev/null |
        awk -v g="$1" '$2 == "pgid" && $3 == g {print $1; exit}'
}
alive() { [ -n "$(grp_member "$1")" ]; }

# start "$pidfile" "$log" CMD...: CMD leads its own process group (setsid) and
# its pid (== pgid) lands in $pidfile, written by the process itself
start_grp() {
    local pidf=$1 log=$2; shift 2
    setsid sh -c 'echo $$ > "$0"; exec "$@"' "$pidf" "$@" > "$log" 2>&1 < /dev/null &
    for _ in $(seq 100); do [ -s "$pidf" ] && break; sleep 0.05; done
    [ -s "$pidf" ] || { echo "no pid file $pidf"; return 1; }
}

# stop_grp PGID SIG: signal process group PGID (only its members that are
# descendants of the root); TERM waits up to 10 s, then KILLs the rest
stop_grp() {
    local pg=$1 sig=$2 m
    m=$(grp_member "$pg"); [ -n "$m" ] || return 0
    "$SAFE_PROC" kill "$E5POOL_TAG" "$m" --group --signal "$sig" || return 1
    [ "$sig" = KILL ] && return 0
    for _ in $(seq 50); do
        m=$(grp_member "$pg"); [ -n "$m" ] || return 0; sleep 0.2
    done
    "$SAFE_PROC" kill "$E5POOL_TAG" "$m" --group --signal KILL
    return 0
}

# -- endpoint control: start / kill / stop one endpoint by name ---------------
if [ "${1:-}" = ep ]; then
    : "${RUN:?RUN must name the run directory}" "${E5POOL_TAG:?E5POOL_TAG must be set}"
    act=$2; name=$3; pidf=$RUN/ep/$name.pid
    mkdir -p "$RUN/ep" "$RUN/logs"
    case $act in
    start)
        n=$(( $(cat "$RUN/ep/$name.count" 2>/dev/null || echo 0) + 1 ))
        echo $n > "$RUN/ep/$name.count"
        if [ -n "${E5POOL_FAKE_EP:-}" ]; then
            cmd=($E5POOL_FAKE_EP "$name")              # selftest only
        else
            # EP_WRAP (optional): a prefix for the endpoint command ({ep} and
            # {n} are replaced), e.g. a profiler
            wrap=${EP_WRAP:-}; wrap=${wrap//\{ep\}/$name}; wrap=${wrap//\{n\}/$n}
            cmd=($wrap "$PY" "$(orbit_bin)/radical-orbit-endpoint.py" -n "$name"
                 -u "$RADICAL_ORBIT_BROKER_URL" -p default --tunnel none)
        fi
        RADICAL_ORBIT_LOG_FILE=$RUN/logs/endpoint-$name-$n.log \
        RADICAL_ORBIT_RHAPSODY_BACKEND=$BACKEND \
        RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 \
        DT_TEST_ENDPOINT_TAG=$name \
            start_grp "$pidf" "$RUN/logs/endpoint-$name-$n.console.log" "${cmd[@]}" || exit 1
        echo "started $name pgid $(cat "$pidf")" ;;
    kill|stop)
        # an endpoint this script started, or a pilot whose shim recorded
        # itself under its endpoint name: the pid file is the only lookup
        [ -s "$pidf" ] || { [ "$act" = stop ] && exit 0; echo "no pid file for $name"; exit 1; }
        pg=$(cat "$pidf")
        sig=KILL; [ "$act" = stop ] && sig=TERM
        stop_grp "$pg" "$sig" || exit 1
        HOME=$REAL_HOME "$SAFE_RM" --yes "$pidf" > /dev/null
        echo "$([ "$act" = stop ] && echo stopped || echo killed) $name pgid $pg" ;;
    *) echo "unknown ep action: $act" >&2; exit 2 ;;
    esac
    exit 0
fi

# -- outer: make the run directory, then run the rest under safe-proc ---------
if [ "${1:-}" != _inner ]; then
    export REAL_HOME=$HOME
    export SAFE_PROC=${SAFE_PROC:-$HOME/dots/bin/safe-proc}
    export SAFE_RM=${SAFE_RM:-$HOME/dots/bin/safe-rm}
    # the tools' state stays in the real HOME, whatever HOME the run sets
    export SAFE_PROC_STATE=${SAFE_PROC_STATE:-$HOME/.cache/safe-proc}
    export SAFE_RM_REGISTRY=${SAFE_RM_REGISTRY:-$HOME/.cache/safe-rm/registry.json}
    OUT=${OUT:-$PWD/pool-runs}
    RUN=$OUT/run-$(date +%Y%m%d-%H%M%S)
    [ "${1:-}" = selftest ] && RUN=$OUT/selftest-$(date +%Y%m%d-%H%M%S)
    mkdir -p "$RUN"/{home,tls,logs,ep}
    RUN=$(cd "$RUN" && pwd)
    export RUN
    "$SAFE_RM" register "$RUN" || { echo "cannot register $RUN with safe-rm"; exit 3; }
    export E5POOL_TAG=e5pool-$(basename "$RUN")
    "$SAFE_PROC" run "$E5POOL_TAG" --grace 10 -- "$SELF" _inner "$@"
    rc=$?
    echo "safe-proc session $E5POOL_TAG ended, rc=$rc"
    exit $rc
fi
shift   # _inner

# -- selftest: the cleanup path with fake processes ---------------------------
if [ "${1:-}" = selftest ]; then
    T=$RUN/fake; mkdir -p "$T"
    # a fake endpoint forks a worker and an orphan (double fork): the orphan
    # is re-parented to the session root, as a dead pilot's children would be
    cat > "$T/fake-ep.sh" <<'FAKE'
#!/bin/bash
sleep 3600 & ( sleep 3601 & ) ; exec sleep 3602
FAKE
    chmod +x "$T/fake-ep.sh"
    export E5POOL_FAKE_EP=$T/fake-ep.sh
    start_grp "$RUN/broker.pid" "$RUN/logs/broker.console.log" "$T/fake-ep.sh" broker
    "$SELF" ep start fake_a; "$SELF" ep start fake_b
    # a "pilot" started the way the submit shim starts one, then orphaned
    ( start_grp "$RUN/ep/fake_pilot.pid" "$RUN/logs/fake_pilot.log" "$T/fake-ep.sh" pilot )
    sleep 0.5
    echo "=== session $E5POOL_TAG before any kill:"
    "$SAFE_PROC" list "$E5POOL_TAG"
    n_mine=$(ps -u "$(id -u)" -o pid= | wc -l)
    n_run=$("$SAFE_PROC" list "$E5POOL_TAG" | tail -n +2 | wc -l)
    echo "=== processes of uid $(id -u): $n_mine; signal-able in this session: $n_run"
    echo "=== kill one endpoint (fake_a) as a kill cycle does:"
    "$SELF" ep kill fake_a
    echo "=== a pid outside the session must be refused (pid 1, this shell's parent $PPID):"
    "$SAFE_PROC" kill "$E5POOL_TAG" 1 --signal TERM; echo "rc=$?"
    "$SAFE_PROC" kill "$E5POOL_TAG" "$PPID" --signal TERM; echo "rc=$?"
    [ -n "${E5POOL_DECOY:-}" ] && { "$SAFE_PROC" kill "$E5POOL_TAG" "$E5POOL_DECOY" --signal TERM; echo "decoy $E5POOL_DECOY rc=$?"; }
    sleep 0.5
    echo "=== after the kill:"
    "$SAFE_PROC" list "$E5POOL_TAG"
    echo "=== cleanup: stop fake_b and the broker; the root takes the rest"
    "$SELF" ep stop fake_b
    stop_grp "$(cat "$RUN/broker.pid")" TERM
    "$SAFE_PROC" list "$E5POOL_TAG"
    exit 0
fi

# -- a full run ----------------------------------------------------------------
PORT=${PORT:-8251}
MODE=${MODE:-adopt}
if [ "$MODE" = submit ]; then EPS=${EPS:-pool_login}; else EPS=${EPS:-pool_ep_a,pool_ep_b}; fi
export RADICAL_ORBIT_BROKER_URL=https://127.0.0.1:$PORT
export DT_STREAM_PUB_ADDR=tcp://127.0.0.1:$((PORT + 1000))
export DT_STREAM_SUB_ADDR=tcp://127.0.0.1:$((PORT + 1001))

if [ -n "${STACK:-}" ]; then
    export PYTHONPATH=$STACK/radical.orbit/src:$STACK/rhapsody/src:$STACK/digital.twins/src:$STACK/radical.asyncflow/src:$STACK/ROSE${PYTHONPATH:+:$PYTHONPATH}
fi

# isolation: nothing below may touch the real ~/.radical/orbit
touch "$RUN/stamp"
export HOME=$RUN/home

T=$RUN/tls; chmod 700 "$T"
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=e5-pool" \
    -addext "subjectAltName=IP:127.0.0.1,DNS:localhost" \
    -keyout "$T/broker_key.pem" -out "$T/broker_cert.pem" 2>/dev/null
"$PY" -c "import secrets; print(secrets.token_urlsafe(32))" > "$T/broker.token"
chmod 600 "$T"/*
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem
export RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat "$T/broker.token")
# the run's own HOME gets the default files too, for anything that drops env
mkdir -p "$HOME/.radical/orbit"; chmod 700 "$HOME/.radical" "$HOME/.radical/orbit"
cp "$T/broker_cert.pem" "$T/broker.token" "$HOME/.radical/orbit/"

if [ "$MODE" = submit ]; then
    # what the dispatcher's psij job runs; the real wrapper resolves python
    # from its own venv, this one runs the pinned sources under $PY.  The
    # pilot endpoint leads its own process group and writes its pid to
    # $RUN/ep/<name>.pid, where `ep kill <name>` finds it.
    mkdir -p "$RUN/bin"
    cat > "$RUN/bin/radical-orbit-endpoint-wrapper.sh" <<SHIM
#!/bin/bash
name=pilot; prev=
for a in "\$@"; do [ "\$prev" = -n ] && name=\$a; prev=\$a; done
export PYTHONPATH=${PYTHONPATH:-} HOME=$HOME
export RADICAL_ORBIT_BROKER_TOKEN=$RADICAL_ORBIT_BROKER_TOKEN
export RADICAL_ORBIT_BROKER_CERT=$RADICAL_ORBIT_BROKER_CERT
export RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 DT_TEST_ENDPOINT_TAG=\$name
export RADICAL_ORBIT_LOG_FILE=$RUN/logs/pilot-\$name.log
exec setsid -w sh -c 'echo \$\$ > "\$0"; exec "\$@"' "$RUN/ep/\$name.pid" \\
    "$PY" "$(orbit_bin)/radical-orbit-endpoint.py" "\$@" --tunnel none \\
    > "$RUN/logs/pilot-\$name.console.log" 2>&1
SHIM
    chmod +x "$RUN/bin/radical-orbit-endpoint-wrapper.sh"
    export PATH=$RUN/bin:$PATH
fi

cleanup() {
    trap - EXIT INT TERM
    for ep in ${EPS//,/ }; do "$SELF" ep stop "$ep"; done
    for f in "$RUN"/ep/*.pid; do        # pilots the dispatcher started
        [ -s "$f" ] && "$SELF" ep stop "$(basename "$f" .pid)"
    done
    [ -s "$RUN/broker.pid" ] && stop_grp "$(cat "$RUN/broker.pid")" TERM
    echo "--- left in session $E5POOL_TAG (safe-proc TERMs/KILLs these on exit):"
    "$SAFE_PROC" list "$E5POOL_TAG" | tee "$RUN/leftovers.txt"
    echo "--- real ~/.radical/orbit newer than the run's start (must be empty):"
    find "$REAL_HOME/.radical/orbit" -newer "$RUN/stamp" 2>/dev/null | tee "$RUN/isolation-check.txt"
    echo "run directory: $RUN"
}
trap cleanup EXIT INT TERM

{
    echo "start: $(date -u +%FT%TZ)  host: $(hostname)  safe-proc tag: $E5POOL_TAG"
    echo "python: $("$PY" -c 'import sys; print(sys.executable, sys.version.split()[0])')"
    echo "STACK=${STACK:-<installed>} PORT=$PORT MODE=$MODE EPS=$EPS BACKEND=$BACKEND"
    if [ -n "${STACK:-}" ]; then
        for r in radical.orbit rhapsody digital.twins radical.asyncflow ROSE; do
            echo "  $r: $(cat "$STACK/$r/.commit" 2>/dev/null || echo '?')"
        done
    fi
    echo "client args: $*"
} | tee "$RUN/launch.txt"

# BROKER_WRAP (optional): a prefix for the broker command, e.g. a profiler
RADICAL_ORBIT_LOG_FILE=$RUN/logs/broker.log \
    start_grp "$RUN/broker.pid" "$RUN/logs/broker.console.log" ${BROKER_WRAP:-} \
        "$PY" "$(orbit_bin)/radical-orbit-broker.py" --host 127.0.0.1 --port "$PORT" \
        --plugins dt,task_dispatcher || exit 3
BPID=$(cat "$RUN/broker.pid")
for _ in $(seq 60); do
    curl -sk -o /dev/null "https://127.0.0.1:$PORT/" && break
    alive "$BPID" || { echo "broker died"; tail -30 "$RUN/logs/broker.console.log"; exit 3; }
    sleep 0.5
done

RADICAL_ORBIT_LOG_FILE=$RUN/logs/client.log \
    "$PY" "$HERE/pool_loss.py" --broker "$RADICAL_ORBIT_BROKER_URL" --mode "$MODE" \
        --endpoints "$EPS" --start-cmd "$SELF ep start {ep}" \
        --kill-cmd "$SELF ep kill {ep}" \
        --stop-cmd "$SELF ep stop {ep}" \
        --dispatcher-state "$HOME/.radical/orbit/task_dispatcher" \
        --out "$RUN/results.json" "$@" 2>&1 | tee "$RUN/client.console.log"
echo "client rc=${PIPESTATUS[0]}"
