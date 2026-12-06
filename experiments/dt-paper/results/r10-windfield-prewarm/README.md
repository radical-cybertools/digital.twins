# R10: WindField with pre-warmed pool workers (Perlmutter, one A100 node)

R8-E's warm-model variant (results/r8/r8-e/warm1) had answer p99 of
14-21 s: every pool worker's first FNO answer took about 10 s (TensorFlow
import, CUDA setup, first model build), and with 64 workers these first
answers spread over several minutes.  Later loads of newly published models
in a worker took up to about 1.9 s.

The fix is application level (xGFabric patch
`../../r10/xgfabric-0003-r10-prewarm.patch`, env `R10_PREWARM=1`; no change
to the DT framework, ORBIT or RHAPSODY):

- **Pre-warm:** at start the WindField agent sends one pre-warm task per
  pool worker (64); each imports TF, sets up CUDA and builds and runs one
  FNO and one PINN from the September reference archives.  With 64 workers
  on one GPU this takes 232-244 s per worker.  The client waits 300 s after
  the twin starts before its first probe (`--warmup 300`); the probe window
  is then 1,200 s, as in R8-E.
- **Answer while loading:** a worker that meets a newly published model it
  has not loaded answers with the newest model of that kind it holds
  (`stale`) and loads the new one in a background thread; a worker that
  holds no model of that kind loads synchronously (`sync`).  The selector
  also starts loads of the newest models ahead of use.

Job 62750379 (3 runs; smokes 62748442, failed on an import recursion, fixed,
and 62749934; 1.57 node-h in total).  Probes every 3 s, sensor 1 Hz.  p99
nearest-rank over all answered probes of a run (R8-E's method).

| run | probes | errors | p50 ms | p99 ms | max ms | > 1 s | cached | stale | sync | na |
|---|---|---|---|---|---|---|---|---|---|---|
| r1 | 400 | 0 | 41.5 | 633.9 | 733.7 | 0 | 322 | 11 | 20 | 47 |
| r2 | 400 | 0 | 35.5 | 773.7 | 838.8 | 0 | 205 | 7 | 18 | 170 |
| r3 | 400 | 0 | 45.1 | 646.0 | 735.9 | 0 | 308 | 23 | 21 | 48 |

- Every answer within 1 s; max 0.84 s, a synchronous first load of a model
  on a worker (reload about 0.5 s plus the field).
- 41 of 806 model answers (5 %) used the previous model of the same kind
  for one answer while the new one loaded on that worker.
- FNO answers p50 150-159 ms, PINN 37-45 ms; before the first model ("na")
  about 11 ms.
- r2's first trainings took 576-658 s (r1: 200-282 s), so its models came
  late (170 na probes): train time varies with three concurrent trainings
  on the one GPU.
- Pre-warm: 64 tasks, 64 distinct workers, 64 warm in every run.
- Isolation checks empty; twin running at the end of every run.

Files: `twin-r*-<job>-*.json` (probes), `timing-*/` (task-side jsonl incl.
`r10prewarm`, `r10warm`, `r10load`), console logs (large ones gzipped),
`check-eval-*.log` (precheck), `job-out/`, `summary-r10-62750379.json`.
