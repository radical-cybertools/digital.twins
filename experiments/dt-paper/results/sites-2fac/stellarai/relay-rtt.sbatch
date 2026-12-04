#!/bin/bash -l
#SBATCH -J dts-rtt
#SBATCH -A genapi
#SBATCH -p cpu
#SBATCH -q test
#SBATCH -N 1 -n 1 -c 2 --mem=2G
#SBATCH -t 00:05:00
#SBATCH -o /scratch/gpfs/GENAPI/amerzky/dt-sites/run/relay-rtt-%j.out
D=/scratch/gpfs/GENAPI/amerzky/dt-sites
export SAFE_PROC_STATE=$D/run/safe-proc
PY=/scratch/gpfs/GENAPI/amerzky/matey/ve-stack/bin/python
J=$SLURM_JOB_ID
hostname; date -u
$D/bin/safe-proc run dts-$J-tun -- ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -L 18013:127.0.0.1:18012 stellarai-amd &
sleep 4
$D/bin/safe-proc list dts-$J-tun
$PY $D/run/rtt.py 127.0.0.1 18013 30
$D/bin/safe-proc stop dts-$J-tun --grace 5
wait
exit 0
