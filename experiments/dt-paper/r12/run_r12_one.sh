#!/bin/bash
# One R10 run, started by run_r10.sbatch under `safe-proc run`: broker,
# endpoint and sensor in the background, the client in the foreground.  When
# the client exits this script ends, and safe-proc stops what is left.
set -uo pipefail
cd $W/dt-r12
PG=$W/xgf/playground-r12-$tag
TD=$R/timing-$tag; mkdir -p $TD $PG/profiler/pi_profiler $PG/profiler/nersc_profiler
cp $XGF_DIR/tasks/profiler/pi_profiler/data.csv.sample $PG/profiler/pi_profiler/data.csv
PORT=$((8470 + r))
URL=https://127.0.0.1:$PORT
T=$W/tls/r12-$tag; mkdir -p $T; chmod 700 $W/tls $T
openssl req -x509 -newkey rsa:4096 -nodes -days 7 -subj "/CN=dt-pm8-r12" \
    -addext "subjectAltName=IP:127.0.0.1,DNS:localhost" \
    -keyout $T/broker_key.pem -out $T/broker_cert.pem 2>/dev/null
$PY -c "import secrets; print(secrets.token_urlsafe(32))" > $T/broker.token
chmod 600 $T/*

export PLAYGROUND_DIR=$PG R8_TIMING_DIR=$PWD/$TD R8_WARM_MODEL=1
export R12_TWO_PHASE=1 R12_WORKERS=${R12_WORKERS:-64} R12_PARALLEL=${R12_PARALLEL:-6} R12_TIMEOUT=${R12_TIMEOUT:-180}
export R10_PREWARM=1 R10_PREWARM_N=${R10_PREWARM_N:-64} R10_PREWARM_HOLD=${R10_PREWARM_HOLD:-60}
export R10_REF_DIR=${R10_REF_DIR:-/pscratch/sd/m/merzky/xgf_playground/WindField}
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token) RADICAL_ORBIT_BROKER_URL=$URL
export DT_STREAM_BACKEND=orbit
export DT_INFERENCE_ENDPOINT=dt_r12_ep DT_LEARNING_ENDPOINT=dt_r12_ep
export DT_INFERENCE_BACKEND=dragon_native DT_LEARNING_BACKEND=dragon_native
export PYTHONPATH=$XGF_DIR:$W/dt-r12/src
STAMP=$W/orbit-stamp-r12-$tag; touch $STAMP
WD=$W/dt-r12
cd $XGF_DIR
CUDA_VISIBLE_DEVICES= RADICAL_ORBIT_LOG_FILE=$L/broker-r12-$tag.log \
  $PY $VE/bin/radical-orbit-broker.py --host 127.0.0.1 --port $PORT --plugins dt \
  > $WD/$R/broker.console-$tag.log 2>&1 &
sleep 10
LD_LIBRARY_PATH=$GPU_LD RADICAL_ORBIT_LOG_FILE=$L/endpoint-r12-$tag.log \
RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 TF_FORCE_GPU_ALLOW_GROWTH=true \
XGF_WORKSPACE=$PG \
  dragon -s $VE/bin/radical-orbit-endpoint.py -n dt_r12_ep -u $URL -p default --tunnel none \
  > $WD/$R/endpoint.console-$tag.log 2>&1 &
w=$(timeout 200 $PY $WD/$X/r8/wait_endpoint.py $URL dt_r12_ep 180); echo "r$r: endpoint up after $w s"
CUDA_VISIBLE_DEVICES= RADICAL_ORBIT_LOG_FILE=$L/sensor-r12-$tag.log \
  $PY $WD/$E/p8b_sensor.py --interval ${INTERVAL:-1} \
  > $WD/$R/sensor-$tag.log 2>&1 &
WARMUP=${WARMUP:-150}
CUDA_VISIBLE_DEVICES= RADICAL_ORBIT_LOG_FILE=$L/client-r12-$tag.log \
  timeout $(( ${RUNTIME:-1200} + WARMUP + 300 )) $PY $WD/$E/p8b_client.py --xgf $XGF_DIR \
  --runtime ${RUNTIME:-1200} --probe ${PROBE:-3} --warmup $WARMUP \
  --out $WD/$R/twin-$tag-$D.json \
  > $WD/$R/client-$tag.log 2>&1
echo "r$r: client rc=$? $(grep -h 'summary' $WD/$R/client-$tag.log | cut -c1-400)"
grep -h 'r10 prewarm\|loaded on\|loader failed' $WD/$R/broker.console-$tag.log $L/broker-r12-$tag.log 2>/dev/null | tail -2
( cd $PG && find . -name "*.tar.gz" -o -name "*partition*" | xargs -r ls -l ) > $WD/$R/archives-$tag.txt 2>&1
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
find ~/.radical/orbit -newer $STAMP | tee $WD/$R/orbit-isolation-check-$tag.txt
