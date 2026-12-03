#!/bin/bash
# Round 9, R9-1b: OffsetModel's extra 170 ms, cell by cell (r9/offset_cells.py), ve8c.
# D2b's r8d/run_d2b.sh ported to safe-proc.  Client node 0, endpoint node 1.
#SBATCH -J r9-1b
#SBATCH -C cpu
#SBATCH -N 2
#SBATCH -t 00:45:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-1b-%j.out
#   sbatch -A m5290 -q regular r9/run_1b.sh
# Steps (each cell 3 repeats x 50 requests after 10 warm-up unless noted):
#   1  radical.3:8010, dragon_native (128 workers): offset offset-float
#      offset-float-annot r8 r8-typed, then offset-long (1 repeat x 300)
#   2  radical.3:8010, concurrent: offset r8
#   3  radical.3:8010, dragon_native held to 4 workers (taskset): offset
#   4  in-cluster broker on node 0 (--plugins dt, throwaway TLS), dragon_native
#      on node 1: offset offset-float r8 r8-typed offset-long
# Every endpoint runs under a safe-proc root on node 1 and is stopped with
# `safe-proc stop`; dragon-cleanup runs on node 1 between endpoints (the job
# holds both nodes exclusively: Andre's 2026-12-02 rule).  Knob: STEPS ("1 2 3 4").
set -uo pipefail
export VE=${VE:-/pscratch/sd/m/merzky/dt-pm8/ve8c}
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
RW=$X/results/r9/offset-wan; RI=$X/results/r9/offset-incluster; mkdir -p $RW $RI
L=$W/orbit-logs
J=$SLURM_JOB_ID
N0=$(hostname -s)
N1=$(scontrol show hostnames $SLURM_JOB_NODELIST | grep -v "^$N0$" | sed -n 1p)
IP0=$(ip -4 -o addr show hsn0 | awk '{print $4}' | cut -d/ -f1 | head -1)
R3=https://95.217.193.116:8010
STAMP=$W/orbit-stamp-r9-1b-$J; touch $STAMP
echo "node0 $N0 endpoint $N1 $(date -u +%FT%TZ) venv $VE; radical.3 http $(curl -sk -o /dev/null -m 10 -w '%{http_code}' $R3/)"
echo "$(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
ulimit -Sn $(ulimit -Hn)
export RADICAL_ORBIT_LOG_FILE=$L/client-r9-1b-$J.log
EPNAME=
start_ep() {  # name backend url pin  (pin: "" or "taskset -c 0-3,128-131")
  local n=$1 b=$2 url=$3 pin=${4:-} cmd log
  if [ $b = dragon_native ]; then cmd="exec $pin dragon -s $(command -v radical-orbit-endpoint.py)"; else cmd="exec $pin $(command -v radical-orbit-endpoint.py)"; fi
  log=$5/endpoint.console-$n-$J.log
  srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w $N1 --export=ALL \
    $SP run r9-$J-ep-$n --grace 20 -- \
    env RADICAL_ORBIT_LOG_FILE=$L/endpoint-r9-1b-$n-$J.log RADICAL_ORBIT_BROKER_URL=$url \
        RADICAL_ORBIT_RHAPSODY_BACKEND=$b RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 DT_TEST_ENDPOINT_TAG=$n \
    bash -c "ulimit -Sn \$(ulimit -Hn); $cmd -n $n -u $url -p default --tunnel none" \
    > $log 2>&1 &
  echo "endpoint $n ($b${pin:+, $pin}) up after $(timeout 330 python $X/r8/wait_endpoint.py $url $n 300) s"
}
stop_ep() {  # name
  srun --overlap -N1 -n1 -w $N1 $SP stop r9-$J-ep-$1 --grace 20
  sleep 5
  srun --overlap -N1 -n1 -w $N1 dragon-cleanup > /dev/null 2>&1 || true
}
cell() {  # step cell url ep resdir [extra args]
  local s=$1 c=$2 url=$3 ep=$4 rd=$5; shift 5
  local name=$c args="--n 50 --repeats 3"
  [ $c = offset-long ] && { name=offset-long; c=offset; args="--n 300 --repeats 1"; }
  local f=$rd/s$s-$name-$J-$D
  $SP run r9-$J-c-s$s-$name -- timeout 900 python $X/r9/offset_cells.py --broker $url --inference $ep \
    --cell $c $args --out $f.json > $f.log 2>&1
  echo "[$(date -u +%T)] s$s $name rc=$? $(grep -E 'repeat' $f.log | tr '\n' '|' | cut -c1-400)"
}
for s in ${STEPS:-1 2 3 4}; do
  case $s in
    1) unset RADICAL_ORBIT_BROKER_CERT RADICAL_ORBIT_BROKER_KEY RADICAL_ORBIT_BROKER_TOKEN
       n=pm_r9_1b_s1_$J; start_ep $n dragon_native $R3 "" $RW
       for c in offset offset-float offset-float-annot r8 r8-typed offset-long; do
         E5_BACKEND=dragon_native R8_BACKEND=dragon_native cell 1 $c $R3 $n $RW; done
       stop_ep $n ;;
    2) unset RADICAL_ORBIT_BROKER_CERT RADICAL_ORBIT_BROKER_KEY RADICAL_ORBIT_BROKER_TOKEN
       n=pm_r9_1b_s2_$J; start_ep $n concurrent $R3 "" $RW
       for c in offset r8; do E5_BACKEND=concurrent R8_BACKEND=concurrent cell 2 $c $R3 $n $RW; done
       stop_ep $n ;;
    3) unset RADICAL_ORBIT_BROKER_CERT RADICAL_ORBIT_BROKER_KEY RADICAL_ORBIT_BROKER_TOKEN
       n=pm_r9_1b_s3_$J; start_ep $n dragon_native $R3 "taskset -c 0-3,128-131" $RW
       E5_BACKEND=dragon_native R8_BACKEND=dragon_native R8_WORKERS_PER_NODE=4 cell 3 offset $R3 $n $RW
       stop_ep $n ;;
    4) PORT=${PORT:-8241}; URL=https://$IP0:$PORT
       T=$W/tls/r9-1b-$J; mkdir -p $T; chmod 700 $W/tls $T
       openssl req -x509 -newkey rsa:4096 -nodes -days 7 -subj "/CN=dt-pm8" \
           -addext "subjectAltName=IP:127.0.0.1,IP:$IP0,DNS:localhost,DNS:$N0" \
           -keyout $T/broker_key.pem -out $T/broker_cert.pem 2>/dev/null
       python3 -c "import secrets; print(secrets.token_urlsafe(32))" > $T/broker.token
       chmod 600 $T/*
       export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
       export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token)
       RADICAL_ORBIT_LOG_FILE=$L/broker-r9-1b-$J.log RADICAL_ORBIT_BROKER_URL=$URL \
         $SP run r9-$J-broker --grace 20 -- radical-orbit-broker.py --host $IP0 --port $PORT --plugins dt \
         > $RI/broker.console-$J.log 2>&1 &
       sleep 8
       echo "in-cluster broker $URL: $($SP list r9-$J-broker | head -3 | tr '\n' '|')"
       n=pm_r9_1b_s4_$J; start_ep $n dragon_native $URL "" $RI
       for c in offset offset-float r8 r8-typed offset-long; do
         E5_BACKEND=dragon_native R8_BACKEND=dragon_native cell 4 $c $URL $n $RI; done
       stop_ep $n
       $SP stop r9-$J-broker --grace 20 ;;
  esac
done
echo "WAN connect s (median of 20): $(for k in $(seq 20); do curl -sk -o /dev/null -m 10 -w '%{time_connect}\n' $R3/; done | sort -n | sed -n 10p)"
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $RW/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
