#!/bin/bash
# L1 broker on radical.3:8010 (R11's broker setup): plugins dt +
# task_dispatcher, R11's throwaway TLS (~/dt-r11/run/tls, valid to
# 2026-12-09 23:54 UTC), R11's venv, and this run's sources first on
# PYTHONPATH: ORBIT exp/warm-join, digitaltwin exp/warm-join (two-phase
# loader), xGFabric exp/warm-join.  HOME inside the run dir; the
# notification window is 0 here as on the endpoints.
#   safe-proc run l1-broker -- bash ~/dt-l1/run/broker.sh
R=$HOME/dt-l1/run
V=$HOME/dt-r11/run/ve
T=$HOME/dt-r11/run/tls
export HOME=$R/home
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token)
export RADICAL_ORBIT_LOG_FILE=$R/logs/broker.log RADICAL_ORBIT_BROKER_URL=https://95.217.193.116:8010
export RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0
export PYTHONPATH=$R/src/orbit/src:$R/src/dt/src:$R/src/xgf
export DT_STREAM_BACKEND=orbit
# the agent's r8_timing events (publish, activate) land here
export R8_TIMING_DIR=$R/timing; mkdir -p $R8_TIMING_DIR
ulimit -Sn $(ulimit -Hn)
cd $R/src/xgf
exec $V/bin/python $V/bin/radical-orbit-broker.py --host 0.0.0.0 --port 8010 \
    --plugins dt,task_dispatcher
