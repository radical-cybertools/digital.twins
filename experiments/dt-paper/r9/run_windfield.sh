#!/bin/bash
# Round 9, R9-5 / R9-6: WindField twins per experiment (C1's r8b/run_windfield_b.sh
# with r8b/bench_windfield_stream.py, ported to safe-proc).
#SBATCH -J r9-6
#SBATCH -C cpu
#SBATCH -N 6
#SBATCH -t 01:00:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-wf-%j.out
#   R9-6: RES=r9/windfield REPEATS="1 2 3" ROWS="on;s;64,72,80,88,96,112,128;--rate 1 --probe-hz 1 --warmup 20 --seconds 60 --run-all-to 128 --shared-stream on" \
#         sbatch -A m5290 -q regular r9/run_windfield.sh
#   R9-5: TRACE=1 RES=r9/windfield-trace REPEATS=1 ROWS="trace;s;64,96,128;--rate 1 --probe-hz 1 --warmup 20 --seconds 60 --run-all-to 128 --shared-stream on" \
#         sbatch -A m5290 -q debug -J r9-5 -t 00:30:00 r9/run_windfield.sh
# Node 0: broker (--plugins dt, throwaway TLS, ORBIT data plane) and the client;
# node 1: the inference endpoint; nodes 2-5: four learning endpoints; every
# endpoint a single-node Dragon runtime on its whole node (dragon_native).  A
# fresh broker and endpoints per repeat; broker and inference endpoint sampled
# from /proc.  TRACE=1: ve9t, RADICAL_ORBIT_PROFILE=1, broker and inference
# endpoint under r9/hoptrace.py (learning endpoints plain), py-spy / top on both
# 5 s after each point's measured window starts (--load-marker), clock offsets
# before and after.  Every process under safe-proc; dragon-cleanup on the
# endpoint nodes between repeats (whole nodes, Andre's 2026-12-02 rule).
# Knobs: REPEATS ("1 2 3"), ROWS (required), RES, TRACE, MODEL_MB (10), PORT (8271), NLEARN (4).
set -uo pipefail
[ -n "${TRACE:-}" ] && export VE=/pscratch/sd/m/merzky/dt-pm8/ve9t
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
R=$X/results/${RES:-r9/windfield}; mkdir -p $R $W/models
RA=$PWD/$R
L=$W/orbit-logs
J=$SLURM_JOB_ID
N0=$(hostname -s)
NL=${NLEARN:-4}
SN=($(scontrol show hostnames $SLURM_JOB_NODELIST | grep -v "^$N0$" | head -$((1 + NL))))
IP0=$(ip -4 -o addr show hsn0 | awk '{print $4}' | cut -d/ -f1 | head -1)
PORT=${PORT:-8271}
URL=https://$IP0:$PORT
H=$PWD/$X/r9
MB=${MODEL_MB:-10}
MP=$W/models/r8-model-${MB}MB.bin
[ -s $MP ] || head -c $(python3 -c "print(int($MB * 2**20))") /dev/urandom > $MP
export DT_STREAM_BACKEND=orbit R8_BACKEND=dragon_native
echo "node0 $N0 ($IP0) inference ${SN[0]} learning ${SN[*]:1}  broker $URL  model $MP  venv $VE trace ${TRACE:-off}  $(date -u +%FT%TZ)"
echo "$(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
ulimit -Sn $(ulimit -Hn)
T=$W/tls/r9-wf-$J; mkdir -p $T; chmod 700 $W/tls $T
openssl req -x509 -newkey rsa:4096 -nodes -days 7 -subj "/CN=dt-pm8" \
    -addext "subjectAltName=IP:127.0.0.1,IP:$IP0,DNS:localhost,DNS:$N0" \
    -keyout $T/broker_key.pem -out $T/broker_cert.pem 2>/dev/null
python3 -c "import secrets; print(secrets.token_urlsafe(32))" > $T/broker.token
chmod 600 $T/*
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token) RADICAL_ORBIT_BROKER_URL=$URL
STAMP=$W/orbit-stamp-r9-wf-$J; touch $STAMP
if [ -n "${TRACE:-}" ]; then export RADICAL_ORBIT_PROFILE=1; else unset RADICAL_ORBIT_PROFILE; fi

clock() {  # label
  local pids=()
  for h in ${SN[@]}; do
    srun --overlap -N1 -n1 -w $h --export=ALL $SP run r9-$J-clk-$h-$1 -- \
      timeout 120 python $H/clock_offset.py serve --port 8299 > /dev/null 2>&1 &
    pids+=($!)
  done
  sleep 3
  timeout 120 python $H/clock_offset.py measure --hosts $(IFS=,; echo "${SN[*]}") --port 8299 \
    --out $RA/clock-$J-$1.json | tr '\n' ' '; echo
  wait "${pids[@]}" 2>/dev/null
}

for r in ${REPEATS:-1 2 3}; do
  tag=r$r-$J
  RUN=$RA/run-$tag; mkdir -p $RUN/broker $RUN/client
  bcmd=("$(command -v radical-orbit-broker.py)"); icmd="$(command -v radical-orbit-endpoint.py)"
  if [ -n "${TRACE:-}" ]; then
    export R9_HOPTRACE_DIR=$RUN
    bcmd=(python $H/hoptrace.py "$(command -v radical-orbit-broker.py)")
    icmd="python $H/hoptrace.py $(command -v radical-orbit-endpoint.py)"
  fi
  ( cd $RUN/broker && RADICAL_ORBIT_LOG_FILE=$L/broker-r9-wf-$tag.log \
      exec $SP run r9-$J-broker-r$r --grace 20 -- "${bcmd[@]}" --host $IP0 --port $PORT --plugins dt ) \
      > $R/broker.console-$tag.log 2>&1 &
  sleep 8
  BP=$(sp_pid r9-$J-broker-r$r $([ -n "${TRACE:-}" ] && echo hoptrace.py || echo radical-orbit-broker.py))
  alive "$BP" || { echo "r$r: broker not up"; $SP stop r9-$J-broker-r$r; continue; }
  names=(r9wf_inf_$r); for k in $(seq 0 $((NL - 1))); do names+=(r9wf_l${k}_$r); done
  KS=$(seq 0 $NL)
  for k in $KS; do
    cmd="$(command -v radical-orbit-endpoint.py)"; hd=""
    if [ $k = 0 ]; then cmd=$icmd; hd=${R9_HOPTRACE_DIR:-}; fi
    srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w ${SN[$k]} --export=ALL \
      $SP run r9-$J-ep-${names[$k]} --grace 20 -- \
      env RADICAL_ORBIT_LOG_FILE=$L/endpoint-r9-wf-${names[$k]}-$J.log \
          RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 \
          DT_TEST_ENDPOINT_TAG=${names[$k]} R9_HOPTRACE_DIR=$hd \
      bash -c "ulimit -Sn \$(ulimit -Hn); mkdir -p $RUN/endpoint-${names[$k]} && cd $RUN/endpoint-${names[$k]} && exec dragon -s $cmd -n ${names[$k]} -u $URL -p default --tunnel none" \
      > $R/endpoint.console-${names[$k]}-$J.log 2>&1 &
  done
  for n in ${names[@]}; do echo "r$r $n up after $(timeout 330 python $X/r8/wait_endpoint.py $URL $n 300) s"; done
  $SP run r9-$J-bsamp-r$r -- bash $H/proc_sampler.sh $BP > $R/broker-proc-$tag-$D.txt 2>/dev/null &
  EPAT=$([ -n "${TRACE:-}" ] && echo hoptrace.py || echo radical-orbit-endpoint.py)
  EPPID=$(srun --overlap -N1 -n1 -w ${SN[0]} --export=ALL bash $H/sp_pid.sh r9-$J-ep-${names[0]} $EPAT)
  echo "r$r broker pid $BP inference endpoint pid ${EPPID:-none}"
  [ -n "$EPPID" ] && srun --overlap -N1 -n1 -w ${SN[0]} --export=ALL $SP run r9-$J-esamp-r$r -- \
      bash $H/proc_sampler.sh $EPPID > $R/endpoint-proc-$tag-$D.txt 2>/dev/null &
  export RADICAL_ORBIT_LOG_FILE=$L/client-r9-wf-$tag.log
  M=$RA/load-$tag
  IFS='|' read -ra ROWLIST <<< "${ROWS:?}"
  for row in "${ROWLIST[@]}"; do
    IFS=';' read -r lab b tw extra <<< "$row"
    if [ -n "${TRACE:-}" ]; then
      clock $lab-r$r-before
      for n in ${tw//,/ }; do
        ( until [ -f $M.n$n ]; do sleep 0.5; done; sleep 5
          P=$RA/pyspy-N$n-$tag
          timeout 60 py-spy dump --pid $BP > $P-broker-dump.txt 2>&1
          timeout 60 top -b -H -d 5 -n 4 -p $BP > $RA/top-N$n-$tag-broker.txt 2>&1 &
          timeout 120 py-spy record --pid $BP --rate 20 --idle --nonblocking --duration 20 \
            --format raw -o $P-broker.folded > $P-broker-record.log 2>&1
          wait ) > /dev/null 2>&1 &
        [ -n "$EPPID" ] && ( until [ -f $M.n$n ]; do sleep 0.5; done; sleep 5
          P=$RA/pyspy-N$n-$tag
          srun --overlap -N1 -n1 -w ${SN[0]} --export=ALL bash -c "timeout 60 py-spy dump --pid $EPPID > $P-endpoint-dump.txt 2>&1; \
            (timeout 60 top -b -H -d 5 -n 4 -p $EPPID > $RA/top-N$n-$tag-endpoint.txt 2>&1 &); \
            timeout 120 py-spy record --pid $EPPID --rate 20 --idle --nonblocking --threads --duration 20 \
              --format raw -o $P-endpoint.folded > $P-endpoint-record.log 2>&1; sleep 1" ) > /dev/null 2>&1 &
      done
    fi
    f=$R/windfield-$lab-$tag-$D
    BW=$PWD/$X/r8b/bench_windfield_stream.py; FA=$PWD/$f   # absolute: the client runs in $RUN/client
    ( cd $RUN/client && exec $SP run r9-$J-client-$lab-r$r -- timeout ${ROW_TIMEOUT:-3000} \
        python $BW --broker $URL --inference ${names[0]} \
        --learning $(IFS=,; echo "${names[*]:1}") --twins $tw \
        --model-path $MP $extra --load-marker $M --out $FA.json ) > $f.log 2>&1
    echo "[$(date -u +%T)] r$r $lab rc=$?"; grep "^N=" $f.log | cut -c1-300
    [ -n "${TRACE:-}" ] && clock $lab-r$r-after
  done
  echo "r$r keepalive ping timeouts in the broker log: $(grep -c 'keepalive ping timeout' $L/broker-r9-wf-$tag.log 2>/dev/null)"
  ps=(); for k in $KS; do srun --overlap -N1 -n1 -w ${SN[$k]} --export=ALL $SP stop r9-$J-ep-${names[$k]} --grace 20 & ps+=($!); done; wait ${ps[@]}
  srun --overlap -N1 -n1 -w ${SN[0]} --export=ALL $SP stop r9-$J-esamp-r$r --grace 2 2>/dev/null
  sleep 5
  ps=(); for k in $KS; do srun --overlap -N1 -n1 -w ${SN[$k]} dragon-cleanup > /dev/null 2>&1 & ps+=($!); done; wait ${ps[@]}
  $SP stop r9-$J-broker-r$r --grace 20
  sleep 3
done
unset RADICAL_ORBIT_PROFILE R9_HOPTRACE_DIR
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $R/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
