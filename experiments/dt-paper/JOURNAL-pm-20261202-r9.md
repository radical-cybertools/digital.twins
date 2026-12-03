# Perlmutter round 9 (2026-12-02, worker session on login34)

Task: `JOURNAL-pm-20261202-r9-task.md` (paper/dtaas 560791c).  Branch
`exp/pm-round9-20261202` from origin/paper/dtaas 560791c; `src/` equals
47b5cde.  Account m5290, CPU.  Safety: every process under `safe-proc`
(`/pscratch/sd/m/merzky/dots-340d4f0/bin`, dots 340d4f0; state
`$W/r9-safe-proc`), deletes via `safe-rm` (registry `$W/r9-safe-rm-registry.json`),
Slurm jobs recorded with `safe-proc job-add r9-1` (one holder session on
login34) and cancelled only by id.  `dragon-cleanup` only inside jobs that hold
the node exclusively (all jobs below show `OverSubscribe=NO`).

## R9-0 setup

- dots: `~/dots` could not fast-forward (untracked `.ssh/known_hosts`, local
  `.claude/settings.json` edit); left untouched.  A clone at 340d4f0 in
  `/pscratch/sd/m/merzky/dots-340d4f0`; `test-safe-cleanup.sh`: passed 34,
  failed 1 (the test's leftover check is a machine-wide `pgrep`; it counted
  three other users' `sleep 300` on login34; no process of ours was left).
- Venvs: `ve9` and `ve9t` (47b5cde, `deploy/install.sh endpoint`,
  RHAPSODY_EXTRAS=telemetry,dragon, py-spy; ve9t plus radical.prof 2bf1eb1);
  `pip check` clean on ve9, ve9t, ve8c.
- radical.3:8010: the master confirmed the a64effc broker (started
  2026-11-15, `--plugins dt`); default credentials, read only; 8011 untouched.
- Harness files: `r9/env-r9.sh`, `r9/lib-safe.sh`, `r9/sp_pid.sh`,
  `r9/proc_sampler.sh` (no `-f`, liveness by `/proc`), `r9/clock_offset.py`,
  `r9/folded_top.py` (roots ve9t, stdlib, r9/), `r8/prov.py` (r9 in the dirty
  check, `radical_orbit_profile`, `tracer`).

## Ledger

| job | phase | nodes | elapsed | node-h | total |
|---|---|---|---|---|---|
| 62440447 | r9-1a | 1 | 00:04:04 | 0.068 | 0.068 |
| 62440654 | r9-2 smoke 1 | 2 | 00:01:11 | 0.039 | 0.107 |
| 62440743 | r9-2 smoke 2 | 2 | 00:01:13 | 0.041 | 0.148 |
| 62440826 | r9-2 | 4 | 00:09:59 | 0.666 | 0.814 |
| 62440940 | r9-3 smoke 1 | 2 | 00:02:40 | 0.089 | 0.903 |
| 62441111 | r9-3 smoke 2 | 2 | 00:00:55 | 0.031 | 0.934 |
| 62441430 | r9-5 (failed: client path, fixed) | 6 | 00:00:58 | 0.097 | 1.031 |
| 62441537 | r9-5 | 6 | 00:14:31 | 1.452 | 2.483 |
| 62440563 | r9-1b | 2 | 00:18:13 | 0.607 | 3.090 |
| 62441115 | r9-4 | 3 | 00:13:07 | 0.656 | 3.746 |
| 62441241 | r9-3 | 2 | 00:23:05 | 0.769 | 4.515 |
| 62447663 | r9-7 smoke | 2 | 00:00:57 | 0.034 | 4.549 |
| 62441756 | r9-6 | 6 | 00:52:54 | 5.290 | 9.839 |
| 62447901 | r9-7a | 17 | 00:02:35 | 0.732 | 10.571 |
| 62457186 | r9-7b smoke | 2 | 00:01:13 | 0.041 | 10.612 |
| 62457418 | r9-7b (traced) | 17 | 00:02:37 | 0.741 | 11.353 |

Total 11.35 node-h on m5290 CPU (expected 15.5, cap 27.9); smokes 0.27 node-h of it.


## R9-1 OffsetModel's extra 170 ms (jobs 62440447, 62440563)

| cell | radical.3:8010 dn 128 | concurrent | dn 4 workers | in-cluster dn |
|---|---|---|---|---|
| offset | 519 ms | 358.6 | first 4 slow (1050, 510-570), then 346 | 170.3 |
| offset-float | 354 | | | 5.2-5.6 |
| offset-float-annot | 527 | | | |
| r8 | 354.5 | 351.7 | | 5.4 |
| r8-typed | 515 | | | 170.2 |
| offset-long (1 session, 300) | 522 for requests 1-128, then 358 | | | 170 for 1-128, then 5.0 |

R9-1a (local, dragon -s): typed argument, first task per worker 164 ms
(W=128, both repeats), 153 ms (W=4), later 0.4-0.9 ms; none / float 1.1 ms.
**Answer:** H1. A cold dragon_native pool worker's first task whose argument
or annotation names a digitaltwin type pays ~165 ms (the unpickle imports
digitaltwin); the stock pool rotates through all 128 workers, so a sequential
client meets cold workers until each has run once. H2 (extra WAN round
trip) is ruled out by the in-cluster row. **Paper (tab:overhead):** "A cold
pool worker's first task that unpickles a framework type pays ~165 ms; the
pool rotates, so a sequential client meets cold workers until all 128 have
run once (354 vs 519 ms over the WAN, 5 vs 170 ms in-cluster)."

## R9-2 closed-loop bound by per-hop trace (job 62440826)

(a) plain req/s N16..1024: 614, 767, 797, 866, 867.  (b) traced: 542, 686,
732, 777, 651 (8% below (a) at 256: perturbing).  (c) 2 clients x 128:
878.5 vs 797: the single client process is a bound at 256; ceiling ~870-880.
Hops (`results/r9/loop-trace/hops-N*.md`): no segment takes >= 80% of R's
growth (64 -> 1024); ~48% on broker-side hops, ~32% on endpoint-side hops,
the worker path flat. No thread above ~60% busy (top -H, py-spy). DT side
sends 3-4-task batches at ~200/s for every N; the endpoint's submit_tasks
grows 6 -> 412 ms; notification flushes collapse from 144/s to 2/s.
**Answer:** the bound is waiting on the broker's and the endpoint's event loops
behind a per-batch cost, not one saturated thread. **Paper (sec:broker):**
throughput flattens at ~870 req/s; latency grows by queueing spread over the
broker and endpoint loops (no hop >= 80%, no thread > 60% busy).

## R9-3 inputs per twin, the plateau (job 62441241)

| cfg | inproc | sink none | proc P1 | proc P2 | remote P1 | remote P2 |
|---|---|---|---|---|---|---|
| join K=4 | 9000 | >=30000 | 14000 | 12000 | 14000 | 14000 |
| join K=16 | 12000 | >=30000 | 14000 | 14000 | 16000 | 14000 |
| side M=1 | 12000 | >=30000 | 16000 | 16000 | 16000 | 16000 |
| side M=4 | 12000 | >=30000 | 16000 | 16000 | 16000 | 14000 |

Twin process CPU: inproc peak 123-135%, out of process 106-113% (one core).
**Answer:** the producer is not the plateau; the in-process harness caps at
9-12k (shared loop), the stack's per-twin limit is the twin's event loop at
~14-16k inputs/s. Caveats: no ZMQ broker CPU (sampler attached to the wrong
child); py-spy windows lagged and are inconclusive. **Paper (fig:e2-scaling):**
quote 14-16k inputs/s per twin (out-of-process producers).

## R9-4 inputs per twin, 3 repeats (job 62441115)

join K=1..32: 6k, 8k, 9k, 10k, 11k, 11k; side M=1..16: 12k x4, 11k; chain
M=1..16: 12k, 10k, 8k, 4k, 2.5k (median of 3, spread <= 1k except chain M=4).
**Answer:** C5's non-monotonic "5k, 4k, 8k" was the rounds/s grid.
In-process producer: see R9-3 for the absolute level.

## R9-5 WindField trace (jobs 62441430 failed: client path; 62441537)

Traced points: N=64/96/128 stream p99 1000/1899/2007 ms. Probe time in broker
98 -> 277 ms, task path 12 -> 76 ms (64 -> 128): ~115 of +179 ms waits in the
broker's DT service outside the task. Broker threads <= 48%, endpoint top
thread 84 -> 61%. Same character as R9-2. The trace inflates p99 below the
break (64: 1000 vs 591 plain).

## R9-6 WindField twins per experiment, 3 repeats (job 62441756)

Stream p99 median (r1/r2/r3): 64 591 (591/654/532), 72 770, 80 1045, 88 1177,
96 1334, 112 1632, 128 2013 ms. 1 s crossed at ~79/70/81 twins.
**Paper (limitstudy, fig:twins c):** up to ~70-80 twins per experiment at a
1 s p99; 64 holds at 0.53-0.65 s.

## R9-7 sites 8 and 16 (jobs 62447901 plain, 62457418 traced)

(a) plain, ve9: 8 sites 483.0 / 483.7 req/s (7.4x one site's 65.6, 92%);
16 sites 614.8 / 600.9 (9.3x, 58%); seq p50 128-130 ms; 0 errors, placement
ok. Broker CPU (/proc, 1 s, per run window): p90 121% at 8 and at 16 (max
124-135%). Paper (R8-D, 49bd91f): 10.4x, 663.7-688.4 req/s at 16, broker
111-118%. **Answer:** the broker is still at or above one core at 8 and 16
sites: CPU-bound, as in R8-D; the current stack is ~10% below the paper's
16-site rate. **Paper (sec:sites):** keep "broker CPU-bound beyond 8 sites";
update the 16-site numbers (601-615 req/s, 9.3x) if the paper moves to 47b5cde.

(b) traced (ve9t, broker and site 0 under hoptrace, py-spy and top): the job
ran 01:01-01:04 UTC, before Andre's stop decision reached the worker: 8 sites
478.7, 16 sites 602.8 req/s (-1% against (a) at both). The raw trace, prof,
py-spy and top files are in results/r9/sites-trace/; per the stop they are
not analysed.

## Close-out

- Isolation checks (`~/.radical/orbit` newer than each job's stamp): all empty.
- `squeue --me` empty. Cancels only by recorded id via `safe-proc job-cancel
  r9-1` (none needed: 62457418 had already completed). Holder session r9-1
  stopped.
- safe-proc state `$W/r9-safe-proc`: 8 stale sampler entries of ended jobs
  (roots gone with their allocations); no live session. dragon-cleanup only
  inside whole-node jobs; no name-based kills.
- Harness changes (defaults unchanged): r8/bench_engine.py `--trace`;
  r8/prov.py (r9 in the dirty check, profile and tracer fields);
  r8b/bench_windfield_stream.py `--load-marker`; e2-scaling
  bench_streams_join.py and bench_agents.py `--input-rates`, `--producer`,
  `--producers`, `--sink`, `--bind-ip`, `--load-marker`;
  e3-portability/bench_sites.py `--trace`, `--load-marker`; new `r9/`.
- No src/, rhapsody or orbit change; no push.
