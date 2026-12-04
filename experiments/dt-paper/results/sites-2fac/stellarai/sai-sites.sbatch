#!/bin/bash -l
# dt-sites: N StellarAI sites (one per node, 8 cores each from a shared node), each an ORBIT endpoint in a
# single-node Dragon runtime held to 8 cores, dialling the radical.3 broker
# through the laptop relay (compute -L 18013 -> login 127.0.0.1:18012 -R -> radical.3:8010).
# Stops when $RUN/stop-$J exists or at walltime.  sbatch -N <n> sai-sites.sbatch
#SBATCH -J dts-sai
#SBATCH -A genapi
#SBATCH -p cpu
#SBATCH -q short
#SBATCH --ntasks-per-node=1 -c 8 --mem=32G
#SBATCH -t 00:40:00
#SBATCH -o /scratch/gpfs/GENAPI/amerzky/dt-sites/run/sai-sites-%j.out
D=/scratch/gpfs/GENAPI/amerzky/dt-sites
RUN=$D/run; J=$SLURM_JOB_ID
SP=$D/bin/safe-proc
export SAFE_PROC_STATE=$RUN/safe-proc
VE=/scratch/gpfs/GENAPI/amerzky/matey/ve-stack
L=$RUN/logs-$J; mkdir -p $L $RUN/home-$J
NODES=($(scontrol show hostnames $SLURM_JOB_NODELIST))
echo "nodes ${NODES[*]} $(date -u +%FT%TZ)"
for k in "${!NODES[@]}"; do
  n=${NODES[$k]}; name=sai_s$k
  srun --overlap -N1 -n1 -c 8 -w $n --export=ALL bash -c "
    export HOME=$RUN/home-$J SAFE_PROC_STATE=$RUN/safe-proc
    $SP run dts-$J-tun-$k -- ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -L 18013:127.0.0.1:18012 stellarai-amd &
    sleep 4
    ulimit -Sn \$(ulimit -Hn)
    export RADICAL_ORBIT_BROKER_CERT=$RUN/tls/broker_cert.pem
    export RADICAL_ORBIT_BROKER_TOKEN=\$(cat $RUN/tls/broker.token)
    export RADICAL_ORBIT_LOG_FILE=$L/endpoint-$name.log RADICAL_ORBIT_BROKER_URL=https://127.0.0.1:18013
    export RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 DT_TEST_ENDPOINT_TAG=$name
    export PATH=$VE/bin:\$PATH
    echo affinity \$(taskset -cp \$\$); $SP run dts-$J-ep-$k -- dragon -s $VE/bin/radical-orbit-endpoint.py -n $name -u https://127.0.0.1:18013 -p default --tunnel none &
    while [ ! -e $RUN/stop-$J ]; do sleep 5; done
    $SP stop dts-$J-ep-$k --grace 20
    $SP stop dts-$J-tun-$k --grace 5
    wait" > $L/node-$k.console 2>&1 &
done
wait
echo "end $(date -u +%FT%TZ)"
