# E6 drift: the WindField twin reacting to model drift (laptop, 2026-12-02)

Does the twin react when its surrogates go stale?  Same stream, two variants,
3 repeats each.  Harness: `experiments/dt-paper/e6-use-cases/drift/`
(`wf_drift.py` physics, stream, surrogates and task bodies; `drift_components.py`
the twin; `run_drift.py` runs and analyses it; `summarize_drift.py` gives
the medians; `run_drift.sh` the launcher).  Uncommitted.

Files: `drift-laptop-20261202.json` (per run: analysis, every answer at the
Sink, the agent's event log, the reading publish times; provenance),
`drift-laptop-20261202-summary.json` (median / min / max over the repeats).

## Provenance

- Host: laptop (i7-12800H, 20 threads, 62 GB, shared), Python 3.12.16,
  numpy 2.5.4 (`~/radical/paper-dtaas/ve-stack/bin/python`).
- The pinned stack is exported with `git archive` into a scratch `src/` and
  run via `PYTHONPATH` (ve-stack's own installs do not match the pins):
  digital.twins `47b5cdeccb269b2a6c5f79de5525abdaee9c9591` (paper/dtaas, package
  `digitaltwin`), radical.orbit `22501475fc5f27b3c2b5de2d027ce446c36d7f91`,
  rhapsody `5abecd6f89dcf3b18e72bb2504fd775883aabeed`, radical.asyncflow
  `24667a5eae6872f9863e31ca631d8af2bc945f04`, ROSE
  `9cc47a597063351c6192e3520f1bb0d39dd35230`.  `provenance.imported_from` in the
  JSON confirms that the modules were imported from the export.  The harness itself
  sits in the paper/dtaas checkout at `896ca54` (results-only commits after
  47b5cde). No library code was changed.
- Command: `DRIFT_SRC=<src> run_drift.sh <run-dir> <out.json> --repeats 3`
  (defaults below), seeds 1, 2, 3; each seed's stream is the same for both
  variants.

## Setup

**Twin.** This is the graph of xGFabric's WindField twin (`e6-use-cases/p8b_client.py`):
one Davis input bound to a channel (`add_input`, readings published with
`ChannelPublisher`), a `WindAgent` (SciAgent) with three surrogate
investigators (PCR, PINN, FNO) behind a selector function task, a
`TrendLearner` (windows of 4 readings, one 1 s training each), and a `Sink`
investigator on the agent's output that stamps every streamed answer.
It runs as an in-process `DTRuntime` with an embedded ZMQ stream broker (as E1 and E4
do), with two local spawn pools as engines: inference (4 workers) and
learning (8 workers).  It has no ORBIT broker and no DT service.

**What is simplified relative to the paper's WindField twin.**
- The physics is a stand-in for CFD.  The field is wind speed on xGFabric's 85 x 38 grid at
  z = 1, 3, 5 m: a log-law profile scaled by the reading's speed, a fixed
  terrain modulation, and the wake of one obstacle downwind of the reading's
  direction.  A "simulation" computes it for one reading and spins to 0.25 s of CPU.
  The real simulation is about 400 s on 32 cores.
- The surrogates are cheap stand-ins without TensorFlow.  PCR is a real principal component
  regression (4 PCs, ridge on direction harmonics).  "PINN" is periodic-RBF
  kernel ridge regression, and "FNO" is a 3-nearest-neighbour analog in direction.  Inference
  spins to the measured warm field cost (PINN 17 ms, FNO 115 ms).  PCR gets 30 ms,
  because its cost was never measured.  Training is the real fit plus a spin to 2 s (the real
  trainings take 250-330 s).  Models are published by path and loaded once per worker
  (warm), as in R8-E.
- Profiling: the paper's selector reads runtimes from a profiler / Pi-predictor
  agent.  Here each investigator profiles its new model itself (the fastest
  of 3 inferences) and reports it as the `runtime_ms` accuracy metric.
- The input rate is 1 Hz (the demo rate; the real site is 0.2 Hz), with
  330 readings per run.
- Ground truth comes from three validation stations at z = 3 m.  They measure the
  true field plus 0.15 m/s noise, and their values for reading k ride on
  reading k+2 of the same stream (`truth: {seq, stations}`): ground truth that
  arrives 2 s later.  The real site has 4 stations.  Using 3 of them as truth
  is our assumption, not xGFabric's design.

**The regime change.** The wind direction is AR(1) around 270 degrees
(westerly).  At reading 168 the mean shifts abruptly to 90 degrees (easterly).
This moves the obstacle's wake from one validation station to another, so every
model trained before the change is wrong.  Reading 168 falls 9 readings into
the paper variant's 16-reading cadence, so its next burst starts 7 readings after the change.

**Variants.**
- `paper`: the paper's behaviour.  Every 16 readings each investigator
  runs 16 simulations (of the readings not simulated yet) and one training
  on the last 32 simulated readings, then publishes the model with its
  profiled runtime (`publish_new_model(model, {"runtime_ms": ...})`).  The
  agent's `model_publish_cb` updates the selector's arguments
  (`update_model_selector`).  The selector picks the shortest profiled runtime.
- `drift`: the same components and the same burst and training-set rule.  Three things change, all in
  component code:
  1. Error signal.  On every streamed reading (`ON_INPUT`) each investigator
     predicts the stations with its current model, using a shadow `points_task` on
     the inference engine.  When the truth for that reading arrives, it scores the
     prediction (mean absolute error over the 3 stations) and keeps a rolling error over
     its current model's last 4 scores (at least 2).  Then it re-publishes its current model with
     `{"error": rolling}` as accuracy metric.
  2. Selector.  The agent passes the errors to the selector through
     `update_model_selector`, and the selector picks the lowest recent error.  A model just
     published (error not known yet) counts as being at the threshold.
  3. Learner.  Each investigator does one bootstrap burst at 16 readings, then
     bursts only when its rolling error exceeds tau = 0.25 m/s (2x the
     pre-change level), if it is not busy and has at least 2 unsimulated readings.
- The harness scores every answer that reaches the Sink against the
  stations' truth, the same way for both variants.  Its rolling window is 8 answers.

## Results (median over 3 repeats, range in brackets; t = seconds after the change reading was published)

| | paper (cadence, runtime selector) | drift (error signal, error selector, threshold) |
|---|---|---|
| rolling answer error before the change | 0.135 m/s (0.129-0.138) | 0.133 (0.121-0.137) |
| peak rolling error after the change | 1.15 (0.55-1.47) | 0.72 (0.42-0.86) |
| mean answer error, first 30 readings after | 0.48 (0.27-0.62) | 0.30 (0.22-0.39) |
| mean answer error, reading 30 after to end | 0.131 (0.124-0.133) | 0.132 (0.127-0.145) |
| drift detected (threshold crossed in the twin) | none (no signal) | 2.0 s (2.0-2.0): the first scored post-change reading |
| first post-change model published | 10.6 s (cadence, PINN) | 5.7 s (4.7-5.7; triggered, PCR) |
| first answer from a post-change model | 11.0 s | 6.0 s (5.0-6.0) |
| error first back within 1.5x the pre-change level | 18.0 s | 13.1 s (11.0-13.1) |
| ... and staying there for 8 readings | 18.0 s | 13.1 s (11.0-35.0) |
| post-change readings above 1.5x the pre-change level | 18 (17-25) | 19 (16-29) |
| selected surrogate | PINN 100 %, before and after | mixed; first 40 readings after the change: FNO 25-40 %, PCR 20-35 %, PINN 33-53 % |
| retrains (all 3 investigators) before / after the change | 30 / 30 | 7 (4-7) / 9 (7-9) |
| simulations per run | 960 | 256 (176-256) |
| retrains on threshold before the change | n/a | 4 (1-4) |
| answers lost | 0 | 0 |
| answers later than 1 s | 2 (1-2), readings 0-1 only | 3 (2-3), readings 0-2 only |
| answer latency p50 (during bursts / outside) | 27 / 28 ms | 38 / 39 ms |

- **The twin reacts to drift.**  In every repeat the drift variant crossed its
  threshold on the first post-change reading whose truth arrived (2 s, which is
  the truth lag).  All three investigators retrained at once, and the first
  retrained model served answers at 5-6 s.  The paper variant waits for its
  cadence (here 7 readings).  Its first new model serves at 11 s, and its runtime
  selector stays on PINN throughout.
- The reaction halves the error in the first 30 s after the change (0.30
  vs 0.48 m/s), lowers the peak (0.72 vs 1.15), and brings the error back
  5-7 s sooner (11-13 s vs 18 s).  Once both have retrained, their errors are
  the same (0.13 m/s).  The paper variant, which retrains 60 times instead of 16, is not
  better after the change, and the drift variant needs 3.75x fewer simulations.
- **Where it is not better.**  After the first recovery the drift variant
  hovers just above the 1.5x level more often in one repeat (seed 2: 0.20-0.29 m/s
  for about 15 readings, sustained recovery at 35 s).  The reason: it retrains only above
  tau = 0.25, and its lowest-error selector switches between surrogates
  whose errors are within noise of each other.  The count of post-change readings above the
  level is therefore the same for both variants (18 vs 19).  Before the change, 1-4 bursts were
  triggered by the threshold: under-trained bootstrap models (16 samples) and noise.
- **Cost of the error signal.**  The shadow predictions add 3 tasks per reading on
  the inference pool, and answer p50 goes from 27 to 39 ms.  No answer was lost or
  late during retraining in either variant.  The only answers over 1 s are the
  first 1-3 of a run (pool workers starting).
- **The gain depends on the cadence phase.**  With the change 9 readings into a
  16-reading cycle, the paper variant's next burst starts 7 readings after the change.
  Its wait can be anything from 0 to 16 readings.  In the real twin a burst
  takes about 650 s, and readings arrive every 5 s.

## Framework features the reaction uses (no library change)

- `RuntimeAPI.subscribe_to_topic(ON_INPUT, ...)` on the agent's
  investigators: every streamed reading reaches every investigator, not only the selected
  one.  Queries do not fire it.
- Investigator function tasks (`flow.function_task`, on the inference
  engine) for the shadow predictions; bursts on the learning engine.
- `publish_new_model(model_kwargs, acc_kwargs)`: the accuracy metrics (error,
  profiled runtime) travel with a publish.
- `SciAgent.model_publish_cb(investigator, model_args, acc_metrics)`: the agent
  learns of every publish.
- `update_model_selector(**kwargs)` and the selector task
  (`set_model_selection_task`): the selector's arguments carry the errors.

**Observations, none blocking:**
- There is no call that reports accuracy without publishing a model.  The investigator
  re-publishes its unchanged model with new metrics, once per scored
  reading.  This works: the runtime marks a probe pending and runs the agent's callback as a task each time.
- `model_publish_cb` has no runtime handle, so the agent keeps the `RuntimeAPI` from
  its `main_loop` to call `update_model_selector`.
- The investigators of an agent see only the agent's input dtype, so the
  ground truth rides on the reading stream.  A separate truth stream would need a join
  into the agent's input.
