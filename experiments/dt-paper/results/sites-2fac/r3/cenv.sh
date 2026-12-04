# client env on radical.3 (source it)
R=$HOME/dt-sites/run
export HOME=$R/home SAFE_PROC_STATE=$R/safe-proc
export RADICAL_ORBIT_BROKER_CERT=$R/tls/broker_cert.pem RADICAL_ORBIT_BROKER_TOKEN=$(cat $R/tls/broker.token)
export RADICAL_ORBIT_LOG_FILE=$R/logs/client.log
export E3_BACKENDS=dragon_native
PY=$R/ve/bin/python; SP=$R/../bin/safe-proc; U=https://127.0.0.1:8010
cd $R/e3
