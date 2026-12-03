#!/bin/bash
# Round 9, R9-7(a): what stops the scaling between 8 and 16 sites, plain, on 47b5cde (ve9).
# r8/run_sites.sh (R8-D) ported to safe-proc, dt step only.
#SBATCH -J r9-7
#SBATCH -C cpu
#SBATCH -N 17
#SBATCH -t 00:40:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-7-%j.out
#   sbatch -A m5290 -q regular r9/run_sites.sh
# Node 0: broker (--plugins dt, throwaway TLS) and the client; nodes 1-16: one
# site each, an ORBIT endpoint in a single-node Dragon runtime held to 8
# physical cores (taskset -c 0-7,128-135 -> 8 dragon_native workers).
# e3-portability/bench_sites.py, spread layout, work cpu 120 ms, concurrency
# 16 x N, 120 x N tasks per burst, 5 bursts.  The broker is sampled from /proc
# (r9/proc_sampler.sh) for the whole job; each run's window is in its JSON.
# Every process under safe-proc; dragon-cleanup on the site nodes at the end
# (whole nodes, Andre's 2026-12-02 rule).  Knobs: NS ("8 16"), REPEATS ("1 2"), PORT (8281).
# TRACE=1 (R9-7(b)): ve9t, RADICAL_ORBIT_PROFILE=1, broker and site 0 under
# r9/hoptrace.py (other sites plain), bench_sites.py --trace/--load-marker,
# py-spy / top on the broker and site 0 5 s after each N's bursts start,
# clock offsets (node 0 vs site 0) before and after.
#   TRACE=1 NS="8 16" REPEATS=1 RES=r9/sites-trace sbatch -A m5290 -q regular r9/run_sites.sh
set -uo pipefail
[ -n "${TRACE:-}" ] && export VE=/pscratch/sd/m/merzky/dt-pm8/ve9t
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
R=$X/results/${RES:-r9/sites}; mkdir -p $R
RA=$PWD/$R
L=$W/orbit-logs
J=$SLURM_JOB_ID
N0=$(hostname -s)
SN=($(scontrol show hostnames $SLURM_JOB_NODELIST | grep -v "^$N0$"))
IP0=$(ip -4 -o addr show hsn0 | awk '{print $4}' | cut -d/ -f1 | head -1)
PORT=${PORT:-8281}
URL=https://$IP0:$PORT
E3=$X/e3-portability
H=$PWD/$X/r9
export E3_BACKENDS=dragon_native R8_BACKEND=dragon_native R8_WORKERS_PER_NODE=8
echo "node0 $N0 ($IP0) sites ${#SN[@]}: ${SN[*]}  broker $URL  venv $VE  $(date -u +%FT%TZ)"
echo "$(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
ulimit -Sn $(ulimit -Hn)
T=$W/tls/r9-7-$J; mkdir -p $T; chmod 700 $W/tls $T
openssl req -x509 -newkey rsa:4096 -nodes -days 7 -subj "/CN=dt-pm8" \
    -addext "subjectAltName=IP:127.0.0.1,IP:$IP0,DNS:localhost,DNS:$N0" \
    -keyout $T/broker_key.pem -out $T/broker_cert.pem 2>/dev/null
python3 -c "import secrets; print(secrets.token_urlsafe(32))" > $T/broker.token
chmod 600 $T/*
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token)
STAMP=$W/orbit-stamp-r9-7-$J; touch $STAMP
RUN=$RA/run-$J; mkdir -p $RUN/broker $RUN/client
bcmd=("$(command -v radical-orbit-broker.py)"); BPAT=radical-orbit-broker.py
if [ -n "${TRACE:-}" ]; then
  export RADICAL_ORBIT_PROFILE=1 R9_HOPTRACE_DIR=$RUN
  bcmd=(python $H/hoptrace.py "$(command -v radical-orbit-broker.py)"); BPAT=hoptrace.py
fi
( cd $RUN/broker && RADICAL_ORBIT_LOG_FILE=$L/broker-r9-7-$J.log RADICAL_ORBIT_BROKER_URL=$URL \
  exec $SP run r9-$J-broker --grace 20 -- "${bcmd[@]}" --host $IP0 --port $PORT --plugins dt ) \
  > $R/broker.console-$J.log 2>&1 &
sleep 8
BP=$(sp_pid r9-$J-broker $BPAT)
alive "$BP" || { echo "broker not up"; $SP stop r9-$J-broker; exit 3; }
$SP run r9-$J-bsamp -- bash $H/proc_sampler.sh $BP > $R/broker-proc-$J-$D.txt 2>/dev/null &
export RADICAL_ORBIT_LOG_FILE=$L/client-r9-7-$J.log
NSITES=${#SN[@]}
for k in $(seq 0 $((NSITES - 1))); do
  ecmd="$(command -v radical-orbit-endpoint.py)"; hd=""
  if [ -n "${TRACE:-}" ] && [ $k = 0 ]; then ecmd="python $H/hoptrace.py $ecmd"; hd=$RUN; fi
  srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w ${SN[$k]} --export=ALL \
    $SP run r9-$J-ep-s$k --grace 20 -- \
    env RADICAL_ORBIT_LOG_FILE=$L/endpoint-r9-7-s$k-$J.log RADICAL_ORBIT_BROKER_URL=$URL \
        RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 \
        DT_TEST_ENDPOINT_TAG=r9s_s$k R9_HOPTRACE_DIR=$hd \
    bash -c "ulimit -Sn \$(ulimit -Hn); mkdir -p $RUN/endpoint-s$k && cd $RUN/endpoint-s$k && exec taskset -c 0-7,128-135 dragon -s $ecmd -n r9s_s$k -u $URL -p default --tunnel none" \
    > $R/endpoint.console-r9s_s$k-$J.log 2>&1 &
done
for k in $(seq 0 $((NSITES - 1))); do echo "  r9s_s$k up after $(timeout 330 python $X/r8/wait_endpoint.py $URL r9s_s$k 300) s"; done
EPL=$(seq -s, -f "r9s_s%g" 0 $((NSITES - 1)))
S0=${SN[0]}; EPPID=
if [ -n "${TRACE:-}" ]; then
  EPPID=$(srun --overlap -N1 -n1 -w $S0 --export=ALL bash $H/sp_pid.sh r9-$J-ep-s0 hoptrace.py)
  echo "broker pid $BP site-0 endpoint pid ${EPPID:-none}"
fi
clock() {  # label (node 0 vs site 0)
  srun --overlap -N1 -n1 -w $S0 --export=ALL $SP run r9-$J-clk-$1 -- \
    timeout 120 python $H/clock_offset.py serve --port 8299 > /dev/null 2>&1 &
  local cp=$!
  sleep 3
  timeout 120 python $H/clock_offset.py measure --hosts $S0 --port 8299 --out $RA/clock-$J-$1.json | tr '\n' ' '; echo
  wait $cp 2>/dev/null
}
for r in ${REPEATS:-1 2}; do
  for n in ${NS:-8 16}; do
    f=$R/sites-n$n-r$r-$J-$D
    targs=(); M=$RA/load-r$r-$J
    if [ -n "${TRACE:-}" ]; then
      targs=(--trace $RA/trace-N{n}-r$r-$J-$D.csv --load-marker $M)
      clock n$n-r$r-before
      ( until [ -f $M.n$n ]; do sleep 0.5; done; sleep 5
        P=$RA/pyspy-N$n-r$r-$J
        timeout 60 py-spy dump --pid $BP > $P-broker-dump.txt 2>&1
        timeout 60 top -b -H -d 5 -n 4 -p $BP > $RA/top-N$n-r$r-$J-broker.txt 2>&1 &
        timeout 120 py-spy record --pid $BP --rate 20 --idle --nonblocking --duration 20 \
          --format raw -o $P-broker.folded > $P-broker-record.log 2>&1
        wait ) > /dev/null 2>&1 &
      [ -n "$EPPID" ] && ( until [ -f $M.n$n ]; do sleep 0.5; done; sleep 5
        P=$RA/pyspy-N$n-r$r-$J
        srun --overlap -N1 -n1 -w $S0 --export=ALL bash -c "timeout 60 py-spy dump --pid $EPPID > $P-site0-dump.txt 2>&1; \
          (timeout 60 top -b -H -d 5 -n 4 -p $EPPID > $RA/top-N$n-r$r-$J-site0.txt 2>&1 &); \
          timeout 120 py-spy record --pid $EPPID --rate 20 --idle --nonblocking --threads --duration 20 \
            --format raw -o $P-site0.folded > $P-site0-record.log 2>&1; sleep 1" ) > /dev/null 2>&1 &
    fi
    BS=$PWD/$E3/bench_sites.py; FA=$PWD/$f
    ( cd $RUN/client && exec $SP run r9-$J-c-n$n-r$r -- timeout ${RUN_TIMEOUT:-600} python $BS --broker $URL --endpoints $EPL --n $n \
      --layout spread --work cpu --work-ms 120 --concurrent $((16 * n)) --tasks $((120 * n)) \
      --bursts 5 "${targs[@]}" --out $FA.json ) > $f.log 2>&1
    echo "[$(date -u +%T)] dt n=$n r$r rc=$? $(grep -h 'n=' $f.log | cut -c1-220)"
    [ -n "${TRACE:-}" ] && clock n$n-r$r-after
  done
done
echo "keepalive ping timeouts in the broker log: $(grep -c 'keepalive ping timeout' $L/broker-r9-7-$J.log 2>/dev/null)"
ps=(); for k in $(seq 0 $((NSITES - 1))); do srun --overlap -N1 -n1 -w ${SN[$k]} --export=ALL $SP stop r9-$J-ep-s$k --grace 20 & ps+=($!); done; wait ${ps[@]}
sleep 5
ps=(); for k in $(seq 0 $((NSITES - 1))); do srun --overlap -N1 -n1 -w ${SN[$k]} dragon-cleanup > /dev/null 2>&1 & ps+=($!); done; wait ${ps[@]}
$SP stop r9-$J-broker --grace 20
unset RADICAL_ORBIT_PROFILE R9_HOPTRACE_DIR
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $R/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
