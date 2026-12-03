# Paper figures

`make_figures.py` reads the committed result JSON under `../results/` and
writes one PDF per figure, plus `manifest.json` with the source files and
the digital_twins commit of every figure.  It needs only matplotlib; it
reads `*.json.gz` as well as plain JSON.

```sh
python3 experiments/dt-paper/plots/make_figures.py --out <paper repo>/figures
python3 experiments/dt-paper/plots/make_figures.py --out ... --only e1-paths,e5-endpoint-loss
```

- Only paper-stack results are plotted (rounds 2 to 4, `STACK.md`).
  P8a's surrogate costs are from round 1; they do not depend on the stack.
- Points are medians over repeats; error bars span min to max, except
  `e6-windfield` (b), which shows p10 to p90 of the probes.
- `e1-paths`: local pool and ORBIT cross-node from round 3b U2, each row
  (xgf included) in its own process; radical.3 client from U3; the service
  bar is round 2's S3.  Throughput is the median of bursts 2-5: a single
  burst varies with where the client's garbage collector runs (U4b/U4c).
- `e1-inprocess`: U2's solo against in-one-process ratios through ORBIT,
  with round 2c's in-process ratios (before finished tasks were released)
  as markers.
- Sizes fit the paper's current `article` class (4.8 in wide); redo them for
  the final template.

| Figure | Section | Sources |
|---|---|---|
| `e1-paths` | E1 | `r3b/u2` (solo, xgf), `r3b/u3`, `s3` |
| `e1-pool` | E1 | `r3c/v1` (c=500, bursts 2-5) |
| `e1-exsitu` | E1 | `r3b/u5` (bare, zmq, dt, dt-batched) |
| `e2-scaling` | E2 | `r9/inputs` (R9-4: join, agents side by side and chained; three runs) |
| `e3-sites` | E3 | `r5/cpu5` (CPU work model), `r5/remote64` |
| `e4-swap` | E4 | `r3/t5` swap, update, dip; `r3/t4` publish; `s2/update-*` |
| `e5-endpoint-loss` | E5 | `r8/r8-5`; (b) also `fusion/` T6 (MATEY) |
| `e6-windfield` | E6 | `p8/surrogate-*`, `r8/r8-e`; (a) also `fusion/` T1 (MATEY) |
| `twins` | E2 | (a, b) `r8/r8-2` (closed loop); (c) `r9/windfield` (R9-6, `*.json.gz`, three runs), `fusion/` T5 (MATEY) |
| `timescales` | V-B | WindField: `r8/r8-e/warm1` (answers, A100), `r9/windfield` (64 twins, CPU), `p8/surrogate-*`, `r8c/c4/update-{local,orbit}-*`, `r8/r8-e/warm*/timing-*/train-*.jsonl`; MATEY: `fusion/` T1, T2 (2 Hz), T3, T7; `fusion/stellarai-t8-campaign-72368.json` |
| `longrun` | V-C | `e5-long/run-20261110/summary-202611{10..30}.json` (21 daily summaries) |
| `headroom` | V-E | (a) `r9/plateau` (procP1), `r9/windfield`, `r8/r8-2` (noop-one), `r8/r8-b` (dragon_native), `r8/r8-d` (sites); (b) `r9/windfield` |

`timescales`: a bar spans min to max over runs (or over all fine-tunes,
trainings, model updates and Gkeyll runs), the marker is the median; the
surrogate rows pool PINN and FNO in one bar with one marker per model.
`headroom` (a): WindField's needs are constants (`WF_NEED`) from the
paper's `tab:windfield-op`; the dark bar is the tested limit over the
demo need (1 Hz, 5 sites, 132 B), the light extension the same over the
real need (0.2 Hz, 4 sites, 90 B). The stream-message limits (1 MB passes,
4 MiB frame cap) are constants from `JOURNAL-pm-20261114.md` (R8-A): that
benchmark wrote no result file. Sessions per endpoint have no WindField
need in that table and are not plotted.

Colors are one code across figures: grey for a baseline without the DT
(dark: the plain AsyncFlow task or bare learner; light: the hand-wired
workflow), blue and orange for the DT (investigator, agent), light blue for a
second DT variant or a remote path.  Dashed lines are baselines.

Where a figure compares machines (`e5-endpoint-loss` (b), `e6-windfield`
(a), `twins` (c)), colour is the resource: purple B200, blue A100, light
blue CPU node; in line plots the marker is the use case (circle WindField,
square MATEY).  The MATEY series read `results/fusion/` (StellarAI B200 and
Perlmutter A100, three runs each).

`e3-sites` (E3, round 4) reads `results/r4/local/` and `results/r4/remote/`.
