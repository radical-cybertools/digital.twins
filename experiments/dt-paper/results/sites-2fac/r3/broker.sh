#!/bin/bash
# dt-sites broker on radical.3:8010 (throwaway TLS, HOME inside the run dir)
R=$HOME/dt-sites/run
T=$R/tls
export HOME=$R/home
export SAFE_PROC_STATE=$R/safe-proc
export RADICAL_ORBIT_BROKER_CERT=$T/broker_cert.pem RADICAL_ORBIT_BROKER_KEY=$T/broker_key.pem
export RADICAL_ORBIT_BROKER_TOKEN=$(cat $T/broker.token)
export RADICAL_ORBIT_LOG_FILE=$R/logs/broker.log RADICAL_ORBIT_BROKER_URL=https://95.217.193.116:8010
ulimit -Sn $(ulimit -Hn)
exec $R/ve/bin/python $R/ve/bin/radical-orbit-broker.py --host 0.0.0.0 --port 8010 --plugins dt
