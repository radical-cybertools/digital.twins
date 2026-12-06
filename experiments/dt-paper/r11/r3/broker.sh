#!/bin/bash
# R11 broker on radical.3:8010: plugins dt + task_dispatcher, throwaway TLS,
# HOME inside the run dir (the dispatcher's SQLite state lands under
# $HOME/.radical/orbit/task_dispatcher there), xGFabric on PYTHONPATH (the
# twin's persistent loops run here and import utils_architecture).
#   safe-proc run r11-broker -- bash ~/dt-r11/run/broker.sh
R=$HOME/dt-r11/run
T=$R/tls
export HOME=$R/home
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token)
export RADICAL_ORBIT_LOG_FILE=$R/logs/broker.log RADICAL_ORBIT_BROKER_URL=https://95.217.193.116:8010
export PYTHONPATH=$R/src/xgf
export DT_STREAM_BACKEND=orbit
ulimit -Sn $(ulimit -Hn)
cd $R/src/xgf
exec $R/ve/bin/python $R/ve/bin/radical-orbit-broker.py --host 0.0.0.0 --port 8010 \
    --plugins dt,task_dispatcher
