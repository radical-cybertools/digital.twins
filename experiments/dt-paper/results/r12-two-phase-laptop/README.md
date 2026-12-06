# R12: one-step against two-phase model activation (laptop, 2026-12-07)

Script: `experiments/dt-paper/r12/bench_two_phase.py` (branch
feature/two-phase-activation, runtime commit 86dae3f). Synthetic: one
investigator answers queries through a local process pool of 4 workers
(concurrent.futures; no ORBIT, no HPC). Loading a model costs 2 s (sleep),
an inference 20 ms; queries at 40/s for 75 s; a new model every 15 s.
3 repeats per mode.

| mode | answers | p50 | p99 | max | answers that loaded | by previous version | activation delay |
|---|---|---|---|---|---|---|---|
| one-step | 2900-2925 | 21-23 ms | 1904-1905 ms | 2022-2024 ms | 16 | 0 | ~0 s |
| two-phase | 2896-2921 | 21-22 ms | 22-24 ms | 23-66 ms | 0 | 1239-1248 (43 %) | 8.01-8.03 s |

* one-step: the model is active at once; each worker's first query after a
  publish loads it (4 per publish), and 208 answers per run queue behind
  those loads (> 1 s).
* two-phase: `set_model_loader(load, workers=4, parallel=1)`: the new
  version is loaded on one worker at a time while the others answer with
  the active version; it activates once all 4 workers reported (4 x 2 s).
  No answer loads a model. The cost is freshness: answers sent within
  ~8 s after a publish use the previous version (43 % here, with a publish
  every 15 s); `parallel` trades that against answer capacity.
