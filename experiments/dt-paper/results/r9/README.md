# Round 9 results (Perlmutter, 2026-12-02/03)

Task: `experiments/dt-paper/JOURNAL-pm-20261202-r9-task.md` (paper/dtaas 560791c).
Journal with ledger, answers and suggested paper text:
`experiments/dt-paper/JOURNAL-pm-20261202-r9.md` (branch exp/pm-round9-20261202).
Stack: 47b5cde in ve9 (plain) / ve9t (traced, radical.prof); R9-1 on ve8c (a64effc,
as radical.3:8010). File suffix `-stack-r9-20261202`; every JSON carries provenance.
Total 11.35 node-h on m5290 CPU.

| dir | phase | jobs | what |
|---|---|---|---|
| offset-local/ | R9-1a | 62440447 | cold worker x task argument, `hop-<arg>-w<W>-r<k>-*.json` (per-task series) |
| offset-wan/ | R9-1b steps 1-3 | 62440563 | `s<step>-<cell>-*.json` (every request), radical.3:8010 |
| offset-incluster/ | R9-1b step 4 | 62440563 | in-cluster broker |
| loop-trace/ | R9-2 | 62440826 | `engine-{a,b,c}-*`, `trace-N*.csv`, `hops-N*.md/json`, `pyspy-*`, `top-*`, `clock-*`, `run-b-*/` (prof, hop CSVs) |
| loop-trace-smoke/ | R9-2 smokes | 62440654, 62440743 | tracer smoke runs |
| plateau/ | R9-3 | 62441241 | `plateau-<cfg>-<mode>-*.json/log`, `twin-proc-*`, `pyspy-*`, markers |
| plateau-smoke/ | R9-3 smokes | 62440940, 62441111 | |
| inputs/ | R9-4 | 62441115 | `{join,agents-side,agents-chain}-pm-r{1,2,3}-*.json` (C5 schema) |
| windfield-trace/ | R9-5 | 62441537 (62441430 failed) | traced WindField 64/96/128, `hops-N*.md/json` |
| windfield/ | R9-6 | 62441756 | `windfield-on-r{1,2,3}-*.json` (C1 schema) |
| sites/ | R9-7(a) | 62447901 | `sites-n{8,16}-r{1,2}-*.json`, broker /proc samples |
| sites-smoke/ | R9-7 smoke | 62447663 | |
| sites-trace/ | R9-7(b) | 62457418 | traced 8/16 sites; not analysed (stopped by Andre) |
| sites-trace-smoke/ | R9-7(b) smoke | 62457186 | |

Answers in one line each (details in the journal):
- R9-1: H1. A cold dragon_native worker's first task naming a digitaltwin type pays ~165 ms
  (import on unpickle); the pool rotates through 128 workers (519 -> 358 ms after request 128).
- R9-2: ~870 req/s ceiling; no hop >= 80% of latency growth, no thread > 60% busy: waits on
  the broker and endpoint event loops (small batches at ~200/s); one client process bounds 256.
- R9-3: producer alone >= 30k inputs/s; out-of-process producers lift the twin to 14-16k (one
  core): the in-process harness caps at 9-12k.
- R9-4: join 6/8/9/10/11/11k (K=1..32), side ~12k, chain 12/10/8/4/2.5k: C5's dip was the grid.
- R9-5: probe time waits in the broker's DT service; trace inflates p99 below the break.
- R9-6: 64 twins p99 0.53-0.65 s; 1 s crossed at ~70-81 twins (median ~79).
- R9-7(a): 8 sites 483 req/s (7.4x), 16 sites 601-615 (9.3x); broker p90 121% at both: CPU-bound.

Not in the tarball (runtime logs, kept on /pscratch/sd/m/merzky/dt-pm8/digital.twins/
experiments/dt-paper/results/r9/): the endpoints' rhapsody `session.*`, `asyncflow.session.*`
and `telemetry-output/` directories inside the `run-*/` dirs.
