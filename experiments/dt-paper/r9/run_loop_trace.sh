#!/bin/bash
# Round 9, R9-2: what bounds the closed loop, by per-hop trace.
#SBATCH -J r9-2
#SBATCH -C cpu
#SBATCH -N 4
#SBATCH -t 00:30:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-2-%j.out
#   sbatch -A m5290 -q debug r9/run_loop_trace.sh
# R8-2 / B1 layout (r8/run_engine.sh, row noop-one): broker node 0, one
# dragon_native endpoint node 1, client node 2, second client node 3; all twins
# in one session, no-op tasks.  A fresh broker and endpoint per cell:
#   a  plain, ve9: --twins TWINS_A --seconds SECONDS_
#   b  traced, ve9t: RADICAL_ORBIT_PROFILE=1, broker and endpoint under
#      r9/hoptrace.py, bench_engine.py --trace; py-spy and top on the broker
#      (node 0) and the endpoint (node 1) 5 s after the load marker at PYSPY_N
#   c  plain, ve9: 256 twins as 2 client processes x 128 (nodes 2 and 3)
# Every process runs under safe-proc (tags r9-$J-<role>-<cell>); dragon-cleanup
# on node 1 between endpoints (debug: whole nodes, Andre's 2026-12-02 rule).
# With fewer than 4 nodes (smoke), the clients run on node 0.
# Knobs: CELLS ("a b c"), TWINS_A / TWINS_B (16,64,256,512,1024), SECONDS_ (30),
# PYSPY_N ("256 1024"), PORT (8251), RES (r9/loop-trace).
set -uo pipefail
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
BASEPATH=$PATH
R=$X/results/${RES:-r9/loop-trace}; mkdir -p $R
RA=$PWD/$R
L=$W/orbit-logs
J=$SLURM_JOB_ID
NODES=($(scontrol show hostnames $SLURM_JOB_NODELIST))
N0=$(hostname -s)
OTHERS=($(printf '%s\n' "${NODES[@]}" | grep -v "^$N0$"))
N1=${OTHERS[0]}; N2=${OTHERS[1]:-$N0}; N3=${OTHERS[2]:-$N0}
IP0=$(ip -4 -o addr show hsn0 | awk '{print $4}' | cut -d/ -f1 | head -1)
PORT=${PORT:-8251}
URL=https://$IP0:$PORT
H=$PWD/$X/r9
echo "node0 $N0 ($IP0) endpoint $N1 clients $N2 $N3  broker $URL  $(date -u +%FT%TZ)"
echo "$(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
ulimit -Sn $(ulimit -Hn)
T=$W/tls/r9-2-$J; mkdir -p $T; chmod 700 $W/tls $T
openssl req -x509 -newkey rsa:4096 -nodes -days 7 -subj "/CN=dt-pm8" \
    -addext "subjectAltName=IP:127.0.0.1,IP:$IP0,DNS:localhost,DNS:$N0" \
    -keyout $T/broker_key.pem -out $T/broker_cert.pem 2>/dev/null
python3 -c "import secrets; print(secrets.token_urlsafe(32))" > $T/broker.token
chmod 600 $T/*
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token)
STAMP=$W/orbit-stamp-r9-2-$J; touch $STAMP

clock() {  # label
  local hosts=$(printf '%s\n' $N1 $N2 $N3 | grep -v "^$N0$" | sort -u) pids=()
  for h in $hosts; do
    srun --overlap -N1 -n1 -w $h --export=ALL $SP run r9-$J-clk-$h-$1 -- \
      timeout 120 python $H/clock_offset.py serve --port 8299 > /dev/null 2>&1 &
    pids+=($!)
  done
  sleep 3
  timeout 120 python $H/clock_offset.py measure --hosts $(echo $hosts | tr ' ' ,) --port 8299 \
    --out $RA/clock-$J-$1.json | tr '\n' ' '; echo
  wait "${pids[@]}" 2>/dev/null
}

use_ve() {  # venv
  export VIRTUAL_ENV=$1 R8_VENV=$1 PATH=$1/bin:$BASEPATH
}

for cell in ${CELLS:-a b c}; do
  tag=$cell-$J
  if [ $cell = b ]; then use_ve $W/ve9t; export RADICAL_ORBIT_PROFILE=1; else use_ve $W/ve9; unset RADICAL_ORBIT_PROFILE; fi
  RUN=$RA/run-$tag; mkdir -p $RUN/broker $RUN/endpoint $RUN/client
  bcmd=("$(command -v radical-orbit-broker.py)")
  ecmd="$(command -v radical-orbit-endpoint.py)"
  if [ $cell = b ]; then
    export R9_HOPTRACE_DIR=$RUN
    bcmd=(python $H/hoptrace.py "$(command -v radical-orbit-broker.py)")
    ecmd="python $H/hoptrace.py $(command -v radical-orbit-endpoint.py)"
  else
    unset R9_HOPTRACE_DIR
  fi
  # broker on node 0, cwd = run dir (radical.prof writes <name>.prof there)
  ( cd $RUN/broker && RADICAL_ORBIT_LOG_FILE=$L/broker-r9-2-$tag.log RADICAL_ORBIT_BROKER_URL=$URL \
      exec $SP run r9-$J-broker-$cell --grace 20 -- "${bcmd[@]}" --host $IP0 --port $PORT --plugins dt ) \
      > $R/broker.console-$tag.log 2>&1 &
  sleep 8
  BP=$(sp_pid r9-$J-broker-$cell $([ $cell = b ] && echo hoptrace.py || echo radical-orbit-broker.py))
  alive "$BP" || { echo "$cell: broker not up"; $SP stop r9-$J-broker-$cell; continue; }
  $SP run r9-$J-bsamp-$cell -- bash $H/proc_sampler.sh $BP > $R/broker-proc-$tag-$D.txt 2>/dev/null &
  EPN=r9_2_ep_$cell
  srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w $N1 --export=ALL \
    $SP run r9-$J-ep-$cell --grace 20 -- \
    env RADICAL_ORBIT_LOG_FILE=$L/endpoint-r9-2-$tag.log RADICAL_ORBIT_BROKER_URL=$URL \
        RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 \
        DT_TEST_ENDPOINT_TAG=$EPN \
    bash -c "ulimit -Sn \$(ulimit -Hn); cd $RUN/endpoint && exec dragon -s $ecmd -n $EPN -u $URL -p default --tunnel none" \
    > $R/endpoint.console-$tag.log 2>&1 &
  echo "$cell endpoint up after $(timeout 330 python $X/r8/wait_endpoint.py $URL $EPN 300) s"
  echo "$cell endpoint session: $(srun --overlap -N1 -n1 -w $N1 --export=ALL $SP list r9-$J-ep-$cell | grep -c pgid) processes"
  # safe-proc list cuts command lines at 150 chars: match the script name only
  EPAT=$([ $cell = b ] && echo hoptrace.py || echo radical-orbit-endpoint.py)
  EPPID=$(srun --overlap -N1 -n1 -w $N1 --export=ALL bash $H/sp_pid.sh r9-$J-ep-$cell $EPAT)
  srun --overlap -N1 -n1 -w $N1 --export=ALL $SP list r9-$J-ep-$cell > $R/endpoint-session-$tag.txt 2>&1
  echo "$cell broker pid $BP endpoint pid ${EPPID:-none}"
  [ -n "$EPPID" ] && srun --overlap -N1 -n1 -w $N1 --export=ALL $SP run r9-$J-esamp-$cell -- \
      bash $H/proc_sampler.sh $EPPID > $R/endpoint-proc-$tag-$D.txt 2> $R/endpoint-proc-$tag-$D.err &
  M=$RA/load-$tag
  if [ $cell = b ]; then
    clock b-before
    for n in ${PYSPY_N:-256 1024}; do
      ( until [ -f $M.n$n ]; do sleep 0.5; done; sleep 5
        P=$RA/pyspy-N$n-$tag
        timeout 60 py-spy dump --pid $BP > $P-broker-dump.txt 2>&1
        timeout 60 top -b -H -d 5 -n 4 -p $BP > $RA/top-N$n-$tag-broker.txt 2>&1 &
        timeout 120 py-spy record --pid $BP --rate 20 --idle --nonblocking --duration 20 \
          --format raw -o $P-broker.folded > $P-broker-record.log 2>&1
        wait ) > /dev/null 2>&1 &
      [ -n "$EPPID" ] && ( until [ -f $M.n$n ]; do sleep 0.5; done; sleep 5
        P=$RA/pyspy-N$n-$tag
        srun --overlap -N1 -n1 -w $N1 --export=ALL bash -c "timeout 60 py-spy dump --pid $EPPID > $P-endpoint-dump.txt 2>&1; \
          (timeout 60 top -b -H -d 5 -n 4 -p $EPPID > $RA/top-N$n-$tag-endpoint.txt 2>&1 &); \
          timeout 120 py-spy record --pid $EPPID --rate 20 --idle --nonblocking --threads --duration 20 \
            --format raw -o $P-endpoint.folded > $P-endpoint-record.log 2>&1; sleep 1" ) > /dev/null 2>&1 &
    done
  fi
  if [ $cell = c ]; then
    for k in 1 2; do
      node=$([ $k = 1 ] && echo $N2 || echo $N3)
      f=$R/engine-c-client$k-r1-$J-$D
      srun --overlap -N1 -n1 -w $node --export=ALL $SP run r9-$J-client$k-c -- \
        timeout 900 python $X/r8/bench_engine.py --broker $URL --endpoint $EPN --work-ms 0 --per-session 0 \
        --twins 128 --seconds ${SECONDS_:-30} --load-marker $M-k$k --out $f.json > $f.log 2>&1 &
    done
    wait $(jobs -p | tail -2) 2>/dev/null
    for k in 1 2; do echo "[$(date -u +%T)] c client$k $(grep '^N=' $R/engine-c-client$k-r1-$J-$D.log | cut -c1-200)"; done
  else
    f=$R/engine-$cell-r1-$J-$D
    tw=$([ $cell = a ] && echo ${TWINS_A:-16,64,256,512,1024} || echo ${TWINS_B:-16,64,256,512,1024})
    targs=(); [ $cell = b ] && targs=(--trace $RA/trace-N{n}-$tag-$D.csv)
    srun --overlap -N1 -n1 -w $N2 --export=ALL --chdir=$RUN/client $SP run r9-$J-client-$cell -- \
      timeout 1200 python $PWD/$X/r8/bench_engine.py --broker $URL --endpoint $EPN --work-ms 0 --per-session 0 \
      --twins $tw --seconds ${SECONDS_:-30} --load-marker $M "${targs[@]}" --out $PWD/$f.json > $f.log 2>&1
    echo "[$(date -u +%T)] $cell rc=$?"; grep "^N=" $f.log | cut -c1-200
  fi
  [ $cell = b ] && clock b-after
  srun --overlap -N1 -n1 -w $N1 --export=ALL $SP stop r9-$J-ep-$cell --grace 20
  srun --overlap -N1 -n1 -w $N1 --export=ALL $SP stop r9-$J-esamp-$cell --grace 2 2>/dev/null
  sleep 5
  srun --overlap -N1 -n1 -w $N1 dragon-cleanup > /dev/null 2>&1 || true
  $SP stop r9-$J-broker-$cell --grace 20
  sleep 3
  echo "$cell keepalive ping timeouts in the broker log: $(grep -c 'keepalive ping timeout' $L/broker-r9-2-$tag.log 2>/dev/null)"
  echo "$cell files in run dir: $(ls -R $RUN | tr '\n' ' ' | cut -c1-300)"
done
unset RADICAL_ORBIT_PROFILE R9_HOPTRACE_DIR
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $R/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
