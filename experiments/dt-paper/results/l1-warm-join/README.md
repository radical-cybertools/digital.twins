# L1: the real WindField twin across batch allocations, with warm join (2026-12-08)

The xGFabric WindField twin (real PCR/PINN/FNO surrogates) with both engines on
one task-dispatcher pool of two A100 pilots. The dispatcher submits the pilots
itself through sbatch (QOS gpu_debug, 29 min walltime) and replaces each lost
pilot through the batch queue. Broker and DT service run on radical.3, outside
NERSC (port 8010). The client, the sensor and the psij endpoint run in an
interactive CPU allocation on Perlmutter. The client sends one probe per second.

Settings:
- two-phase model activation (loader): 120 workers, 8 parallel, 30 s timeout;
- warm join on (xGFabric exp/warm-join);
- notification window 0 on the broker, the pilots and the client.

Harness: `experiments/dt-paper/l1/` with `r11/`. Analysis: `l1/analyze_l1.py`
(per pool phase, bootstrap 95 % intervals) and `l1/model_latency.py`.

Data:
- `l1-run-<service job>.tgz`: run directories, without home/ or playground/;
  checked for the broker token (0 matches).
- `broker-runN.tgz`: the broker log and the agent's publish and activate
  events.
- `answers-all.csv.gz`: every answer of runs 1-4, with the number of active
  pilots and the time since the last join.

## Runs

| run | service job | service | forced losses | walltime expiries | end |
|---|---|---|---|---|---|
| smoke | 62876845 | 25 min | 1 | 0 | as planned |
| 1 | 62878526 | 50 min | 1 | 2 | harness: a pilot expired during the settle (fixed, ce89722) |
| 2 | 62880304 | 1.6 h | 5 | 2 | twin failed: CUDA OOM, all 64 workers on GPU 0 (fixed: XGF_GPU_SPREAD) |
| 3 | 62885315 | 50 min | 3 | 1 | twin failed: training task lost twice, max_requeues 1 (fixed: --max-requeues 6) |
| 4 | 62889102 | 2.8 h | 5 | 4 | pool empty from 20:25 (debug queue gave no node for 47-64 min); twin still running |

Runs 1-4 together: 14 forced losses and 9 walltime expiries, all replaced
until the pool emptied in run 4. Rejoin after a forced loss took 65-417 s,
mostly 1-5 min of debug queue wait. 14069 answers after the first model;
23 errors, all 180 s timeouts (in flight on a lost pilot, or with the pool
empty).

## Answer times (runs 1-4 pooled; p50 / p99 with bootstrap 95 % interval)

| phase | answers | p50 | p99 | > 1 s | per-segment p99 range |
|---|---|---|---|---|---|
| two pilots | 10504 | 0.632 s [0.632, 0.634] | 1.17 s [1.15, 1.22] | 203 | 0.67-46 s (22 segments) |
| one pilot | 3565 | 0.617 s [0.617, 0.618] | 0.87 s [0.81, 1.00] | 27 | 0.63-1.98 s (22 segments) |
| 0-2 min after a join | 1230 | 0.630 s | 5.8 s [1.9, 42] | 58 | |
| 2-5 min after a join | 2596 | 0.629 s | 1.16 s [1.14, 1.24] | 49 | |
| 5-10 min after a join | 4285 | 0.635 s | 1.12 s [0.97, 1.14] | 52 | |

For comparison, R11 had no warm join: after the replacement joined, p50 was
1.30 s and p99 25 s, and 58 of 65 answers took more than 1 s. Here 2.0 % of
the answers in the first 10 minutes after a join take more than 1 s.

What remains: 11 answers of 6-51 s were sent 0.2-5.4 s after a join. In runs 3
and 4 most of them took 42-51 s. These are the first inputs the dispatcher
routes to the new, least-loaded pilot before the warm-join check (every 5 s)
has started the burst. Closing this gap needs the dispatcher to hold back a
joining pilot until it is warm; the application cannot do it.

The other slow answers are mostly 1.0-1.3 s PINN answers, 2-10 min after a
join. A plausible cause, not verified: a model's first prediction on a worker
(warm join and the loader load models but do not predict with them).

## Warm join

The agent detects a joining pilot 3-5 s after it is ACTIVE. The burst warms
60-64 workers and loads the active FNO and PINN models:
- ~200-240 s with all workers on GPU 0 (runs 1-2);
- ~48 s with the workers spread over the 4 GPUs (runs 3-4).

Later small bursts warm workers that the first burst missed. They run when a
check finds a cold worker, at most every 120 s.

## Models

From publication to activation (the loader):
- FNO: 23 models, 24-30 s (median 30 s);
- PINN: 17 models, 10-30 s (median 28 s).

The 30 s timeout bounds this: the loader seldom reached 120 distinct workers.

From new data to a model in use: training (FNO median 225 s, range 192-490 s;
PINN median 320 s, range 276-525 s) plus activation (≤ 30 s), i.e. about
4-6 min.

## Node-hours (sacct)

| | CPU (service) | GPU (pilots) | total |
|---|---|---|---|
| smoke + failed attempts | 0.48 | 0.75 | 1.24 |
| run 1 | 0.88 | 1.44 | 2.32 |
| run 2 | 1.61 | 2.95 | 4.55 |
| run 3 | 0.86 | 1.58 | 2.43 |
| run 4 | 2.83 | 3.47 | 6.30 |
| total | 6.66 | 10.19 | 16.84 |

## Software (local experiment branches, not released)

- digital.twins `exp/warm-join`: runtime with the two-phase loader (86dae3f)
  and the L1 harness.
- xGFabric `exp/warm-join`: warm join; with 517b2fa, workers spread over the
  GPUs (XGF_GPU_SPREAD) and R10_KEEP.
- radical.orbit `exp/warm-join`, on the broker: pool detail without commands
  and with long fields cut (frame cap).
- Pilots: ORBIT 87dfce1 (12ff4c2 on Perlmutter).
- Broker: rhapsody 0d61746.
