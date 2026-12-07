# R11: the real WindField twin on a dispatcher pool of GPU pilots, broker outside NERSC (2026-12-07)

The xGFabric WindField twin (real PCR/PINN/FNO surrogates, R10 pre-warm),
both session engines on one task-dispatcher pool in submit layout: the
dispatcher submits two GPU pilots (one A100 node each) through a psij
endpoint on Perlmutter and keeps two alive.  Broker, DT service and
dispatcher run on radical.3 (outside NERSC); the psij endpoint, the 1 Hz
sensor and the client (probe every 1 s) run in a shared CPU job on
Perlmutter.  One pilot is killed by `scancel`; the dispatcher replaces it
through the batch queue.

Harness: `experiments/dt-paper/r11/` (r11_client.py, run_r11.sh, r3/ for the
radical.3 broker).  Data: `r11-pool-pm-62786428.tgz` (all 8 run dirs, the
service jobs' .out; tokens redacted, home/ and playground/ excluded) and
`results-62786428.json.gz` (the measured run's probes, twin states, pool
monitor events).

## Result (run 62786428, one kill cycle)

The twin survived the loss of a GPU pilot and the replacement through the
batch queue: twin state `running` throughout, no error, 0 probe errors
from the first model answer to the end (1404 probes in total; the one error
is a 180 s timeout during the pilots' pre-warm, before the first model).

| | time (UTC) / offset |
|---|---|
| pilots up (both A100-SXM4-40GB, QOS gpu_preempt) | 04:01:59 |
| twin running | 04:02:01 |
| first model answer | 04:10:39 (518 s after twin start) |
| kill: scancel of pilot 62786621 | 04:11:09.5 |
| endpoint suspect / absent (lost) | +1.6 s / +11.6 s |
| replacement submitted by the dispatcher (Slurm 62788088) | +16 s |
| replacement started (queue wait 16:47) / endpoint present | +16:56 / +17:26 |
| first task on the replacement | +17:29; served until 04:34:09 (5.5 min) |

Probe answers (latency of `get_inference`, client on Perlmutter, broker on
radical.3; p50 / p99 / max; max gap between answers):

| window | probes | errors | p50 | p99 | max | max gap |
|---|---|---|---|---|---|---|
| 60 s before the kill | 53 | 0 | 0.86 s | 1.80 s | 1.80 s | 1.9 s |
| kill .. +120 s | 114 | 0 | 1.05 s | 1.27 s | 1.30 s | 1.5 s |
| one endpoint (+120 s .. replacement present, 926 s) | 907 | 0 | 0.83 s | 1.23 s | 23.3 s | 23.4 s |
| after the replacement joined (322 s) | 65 | 0 | 1.30 s | 25.0 s | 25.0 s | 25.0 s |

Requeued tasks of the lost pilot reran (two `.attempt-*` task dirs in the
playground, see the xGFabric fix below).

Caveat (monitor gap): from 04:16:08 the client's pool monitor got "frame size
8.3-10.2 MB exceeds cap 4194304" on every pool-detail call: the dispatcher's
pool-detail reply grows with the task history past ORBIT's 4 MiB frame cap.
Pilot and liveness records after that come from the run's ep/ files and
sacct (the endpoint's `present` at 04:28:35 was still recorded).  The single
23-25 s answers and the lower answer rate after the join coincide with these
oversized replies (most likely broker load from building them, not the
twin).  ORBIT follow-up: page or trim the pool-detail task history.

## Charged node-h (sacct; factor 1.0 for preempt; shared = cpus/128)

| run | what | node-h |
|---|---|---|
| 62775115 | batch smoke: pool_loss not on PYTHONPATH | 0.007 |
| 62777620 | interactive smoke: pilots ran locally (executor picked on the broker host) | 0.075 |
| 62778359 | interactive smoke: executor fix verified to sbatch; GPU regular queue > 20 min | 0.348 |
| 62780199 | premium QOS not in the association | 0.016 |
| 62780303 | preempt pilots did not start in 25 min | 0.433 |
| 62781227 (+2 pilots) | twin failed: cloudpickle result not decoded on the pool path | 0.307 |
| 62784105 (+2 pilots) | twin failed at the first kill: requeued task not idempotent | 0.729 |
| 62786428 (+3 pilots) | the measured run above | 0.887 |
| total | | 2.80 |

## Fixes the run depends on (local branches, not yet released)

- radical.orbit 87dfce1 (branch fix/dispatcher-executor-from-pool, off
  b1c9151): the dispatcher passes executor 'auto' and the psij endpoint
  resolves it to its own batch system; before, a dispatcher on a broker
  outside the facility submitted pilots with the 'local' executor.
- rhapsody 0d61746 (branch fix/orbit-backend-cloudpickle-return, off
  5abecd6): OrbitExecutionBackend decodes cloudpickle return values in
  notifications forwarded by the dispatcher; before, a pool task returning a
  non-JSON object (the investigators' TypedData) arrived as an encoded string.
- xGFabric 85fefae (branch r11/idempotent on the r10/prewarm lineage, local
  patch): a rerun of a task finds its earlier attempt's directory, moves it to
  `<dir>.attempt-<n>` and starts fresh (FileExistsError before).

Stack otherwise: digitaltwin 47b5cde, rhapsody 5abecd6 + fix, radical.asyncflow
24667a5, ROSE 9cc47a5, radical.orbit b1c9151 + fix (Perlmutter ORBIT checkout
12ff4c2 = 87dfce1 re-committed), Python 3.12 on both sides.
