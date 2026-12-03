#!/bin/bash
# Round 9, R9-4: inputs per twin, 3 repeats and finer steps (C5's harnesses with
# --input-rates).  One repeat per node, in parallel, plain Python, embedded ZMQ broker.
#SBATCH -J r9-4
#SBATCH -C cpu
#SBATCH -N 3
#SBATCH -t 00:45:00
#SBATCH -o /pscratch/sd/m/merzky/dt-pm8/logs/r9-4-%j.out
#   sbatch -A m5290 -q regular r9/run_inputs.sh
# Knobs: RES (r9/inputs), SECONDS_J (5), SECONDS_A (3).
set -uo pipefail
source /pscratch/sd/m/merzky/dt-pm8/digital.twins/experiments/dt-paper/r9/env-r9.sh
R=$X/results/${RES:-r9/inputs}; mkdir -p $R
J=$SLURM_JOB_ID
NODES=($(scontrol show hostnames $SLURM_JOB_NODELIST))
E2=$PWD/$X/e2-scaling
STAMP=$W/orbit-stamp-r9-4-$J; touch $STAMP
echo "nodes ${NODES[*]} $(date -u +%FT%TZ) venv $VE $(scontrol show job $J | grep -o 'OverSubscribe=[A-Z]*')"
JL=2000,3000,4000,5000,6000,7000,8000,9000,10000,11000,12000,14000,16000,20000
SL=2000,3000,4000,5000,6000,7000,8000,9000,10000,11000,12000,14000,16000,20000,25000
CL=500,1000,1500,2000,2500,3000,4000,5000,6000,8000,10000,12000,14000,16000
k=0
for node in "${NODES[@]}"; do
  k=$((k+1))
  srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w $node --export=ALL $SP run r9-$J-rep$k -- bash -c "
    cd $PWD
    python $E2/bench_streams_join.py --streams 1,2,4,8,16,32 --seconds ${SECONDS_J:-5} \
      --input-rates $JL --out $R/join-pm-r$k-$J-$D.json > $R/join-pm-r$k-$J-$D.log 2>&1
    echo \"r$k join rc=\$?\"
    python $E2/bench_agents.py --agents 1,2,4,8,16 --modes side --seconds ${SECONDS_A:-3} \
      --input-rates $SL --out $R/agents-side-pm-r$k-$J-$D.json > $R/agents-side-pm-r$k-$J-$D.log 2>&1
    echo \"r$k side rc=\$?\"
    python $E2/bench_agents.py --agents 1,2,4,8,16 --modes chain --seconds ${SECONDS_A:-3} \
      --input-rates $CL --out $R/agents-chain-pm-r$k-$J-$D.json > $R/agents-chain-pm-r$k-$J-$D.log 2>&1
    echo \"r$k chain rc=\$?\"" > $R/node-r$k-$J.log 2>&1 &
done
wait
cat $R/node-r*-$J.log
for k in 1 2 3; do
  echo "r$k: $(python -c "
import json,sys
for f in ['join','agents-side','agents-chain']:
    try: d=json.load(open('$R/'+f+'-pm-r$k-$J-$D.json'))
    except Exception as e: print(f, 'missing', end='; '); continue
    print(f, {k: (v or {}).get('inputs_per_s') and round(v['inputs_per_s']) for k,v in d['max_sustainable'].items()}, end='; ')
")"
done
echo "--- ~/.radical/orbit newer than stamp (must be empty):"
isolation_check $STAMP $R/orbit-isolation-check-$J-$D.txt
echo "--- end $(date -u +%FT%TZ)"
