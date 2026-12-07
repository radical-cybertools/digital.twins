# R12: WindField on two-phase model activation (Perlmutter A100, 2026-12-07)

Valid runs: tag **62777515g2** (r1, r2): interactive allocation 62777515,
one A100 node (nid001433, `--gpus-per-node=4`), 2 x 1200 s of probes every
3 s after WARMUP 300 s, sensor 1 Hz. 1.565 node-h in all (incl. smokes).

Code (local, not pushed):
- digital.twins worktree dt-pm8/dt-r12, branch exp/r12-two-phase: stack
  (R10 state, e36f28d) + 9232fef runtime two-phase activation (= laptop
  86dae3f on feature/two-phase-activation) + 40e934f R12 harness (= laptop
  5f68953 on r12/pm-run) + ba6b259 R12_JTAG and srun GPU fix (worker).
  The run used `PYTHONPATH=$W/dt-r12/src` (no install).
- xGFabric worktree dt-pm8/xgf-r12, branch r12/two-phase: R8 timing and
  warm cache, R10 pre-warm, + 1cba06a (= r12/xgfabric-0004-r12-two-phase.patch,
  local eb802bb); pyspot submodule at 1e838d4.

Which mechanism does what:
- R10 start-up pre-warm (R10_PREWARM=1): one task per pool worker at start
  (TensorFlow import, CUDA setup, first model build); 64 of 64 workers warm
  in both runs. The cold-start fix.
- Framework two-phase activation (R12_TWO_PHASE=1): FNO and PINN
  investigators register a loader (`set_model_loader`, workers=64,
  parallel=6, timeout=180 s); a published model is loaded into the
  per-worker cache while the active one answers, then activated. R10's
  answer-while-loading (stale) path and the selector prefetch are off.
  PCR stays one-step.

| run | probes | errors | p50 | p99 | max | > 1 s | cached | sync | stale | no model yet |
|---|---|---|---|---|---|---|---|---|---|---|
| r1 | 400 | 0 | 40.7 ms | 170.1 ms | 290.6 ms | 0 | 332 | 3 | 0 | 65 |
| r2 | 400 | 0 | 40.2 ms | 182.7 ms | 691.8 ms | 0 | 349 | 2 | 0 | 49 |

p99: nearest rank over all probes, as R10 (over model answers only:
175.0 / 182.7 ms; the worker's report says 175.0 / 277.5, a different
estimator).

Per published model: publish -> activate 9.0-13.2 s (FNO), 3.6-4.0 s
(PINN); a single load 0.13-0.75 s. Each of the 15 models was loaded on 62
of the 64 pool workers: the loader ran into its retry cap (8 x 64 + 8 =
520 calls per model, about 460 of them cache hits) without reaching the
last 2 workers, most likely busy with other tasks (training and simulation
run on the same endpoint; not verified); the version then activated, and those workers
loaded it on their first answer: 5 synchronous answers in all (0.16-0.69 s).
Answers by a previous model version after a newer one was published: 2 of
335 (r1) and 2 of 351 (r2) model answers.

Discard (no GPU or failed; kept for provenance):
- 62775580 (batch smoke): client failed, pyspot submodule not initialised.
- tags r1-62777515, r2-62777515: srun steps without GPU request
  (CUDA_ERROR_NO_DEVICE); r1 of the full run reused the smoke tag.
- 62777515g1: GPU smoke, valid but no model published within 300 s.

Files: twin-*.json (probes), timing-*.tar.gz (per-process event logs:
r12publish, r12load, r12activate, r10prewarm, select, ...), *.log.gz,
check-eval-*, orbit-isolation-check-* (empty), archives-*, job-out/.
