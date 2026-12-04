
## adopt-62560682-20261203-164705

mode adopt, sid session.04d2b860, twin e5pool-34a9b919; totals: {"inputs": 1581, "answers": 1580, "answered_inputs": 1580, "unanswered": 1, "duplicate_inputs": 0, "models": 181, "train_errors": 0, "probes": 790, "probes_ok": 790, "tasks_seen": 4132, "tasks_requeued": 0, "tasks_failed": 0, "twin_state_final": "running"}

| cycle | endpoint | twin states | suspect s | lost s | rejoin / replacement s | ans/s b/d/a | p50 s b/d/a | p99 s b/d/a | max gap s | unanswered b/d/a | dup | requeued | models after kill |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | pool_ep_a | running | 0.77 | 10.78 | 2.69 | 1.95/1.96/2.00 | 0.257/0.258/0.514 | 0.550/10.535/0.859 | 1.00 | 1/0/0 | 0 | 0 | 39 |
| 1 | pool_ep_b | running | 0.82 | 10.83 | 2.68 | 2.00/2.02/1.99 | 0.256/0.541/0.560 | 0.726/0.957/0.757 | 0.87 | 0/0/0 | 0 | 0 | 42 |
| 2 | pool_ep_a | running | 0.88 | 10.88 | 2.83 | 2.02/1.95/2.00 | 0.257/0.257/0.540 | 0.847/0.593/0.760 | 0.95 | 0/0/0 | 0 | 0 | 39 |

## adopt-62561183-20261203-170647

mode adopt, sid session.04e4fad0, twin e5pool-0ba5181b; totals: {"inputs": 1198, "answers": 1197, "answered_inputs": 1197, "unanswered": 1, "duplicate_inputs": 0, "models": 149, "train_errors": 0, "probes": 599, "probes_ok": 599, "tasks_seen": 3145, "tasks_requeued": 0, "tasks_failed": 0, "twin_state_final": "running"}

| minute | inputs | answers/s | p50 s | p99 s | models |
|---|---|---|---|---|---|
| 0 | 120 | 1.98 | 0.259 | 0.521 | 14 |
| 1 | 120 | 2.00 | 0.270 | 0.519 | 15 |
| 2 | 120 | 2.00 | 0.270 | 0.516 | 15 |
| 3 | 120 | 2.00 | 0.271 | 0.522 | 15 |
| 4 | 120 | 2.00 | 0.265 | 0.313 | 15 |
| 5 | 120 | 2.00 | 0.266 | 0.522 | 15 |
| 6 | 120 | 2.00 | 0.270 | 0.552 | 15 |
| 7 | 120 | 2.00 | 0.270 | 0.500 | 15 |
| 8 | 120 | 2.00 | 0.271 | 0.519 | 15 |
| 9 | 118 | 1.97 | 0.264 | 0.473 | 15 |

## submit-62552010-20261203-192849

mode submit, sid session.513216a8, twin e5pool-50ac55d8; totals: {"inputs": 1568, "answers": 1567, "answered_inputs": 1567, "unanswered": 1, "duplicate_inputs": 0, "models": 190, "train_errors": 0, "probes": 785, "probes_ok": 785, "tasks_seen": 4109, "tasks_requeued": 0, "tasks_failed": 0, "twin_state_final": "running"}

| cycle | endpoint | twin states | suspect s | lost s | rejoin / replacement s | ans/s b/d/a | p50 s b/d/a | p99 s b/d/a | max gap s | unanswered b/d/a | dup | requeued | models after kill |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | dtpool_p.b91201e6db | running | 0.69 | 10.70 | sub 12.8 act 64.4 | 1.95/1.98/2.00 | 0.271/0.472/0.311 | 0.486/0.755/0.800 | 1.33 | 1/0/0 | 0 | 0 | 44 |
| 1 | dtpool_p.4de2234abe | running | 5.46 | 15.46 | sub 17.6 act 69.0 | 2.00/1.95/2.00 | 0.310/0.501/0.257 | 0.515/0.756/0.840 | 1.61 | 0/0/0 | 0 | 0 | 45 |
| 2 | dtpool_p.6263f2ad72 | running | 4.44 | 14.44 | sub 15.0 act 126.3 | 2.00/1.95/2.00 | 0.256/0.529/0.394 | 0.558/0.832/0.961 | 1.24 | 0/0/0 | 0 | 0 | 42 |

Pilot jobs (sacct; times are local Perlmutter time):

| pilot endpoint | Slurm id | submit | start | end | state | node | wrapper started (UTC) |
|---|---|---|---|---|---|---|---|
| dtpool_p.4de2234abe | 62573529 | 2026-12-03T19:29:08 | 2026-12-03T19:29:47 | 2026-12-03T19:35:08 | CANCELLED by 67942 | nid005145 | 2026-12-04T03:29:53.246714723Z |
| dtpool_p.6263f2ad72 | 62573675 | 2026-12-03T19:31:20 | 2026-12-03T19:31:49 | 2026-12-03T19:39:10 | CANCELLED by 67942 | nid004188 | 2026-12-04T03:31:57.641321579Z |
| dtpool_p.898e826561 | 62574332 | 2026-12-03T19:39:25 | 2026-12-03T19:40:55 | 2026-12-03T19:43:57 | COMPLETED | nid006418 | 2026-12-04T03:40:58.238205061Z |
| dtpool_p.b91201e6db | 62573516 | 2026-12-03T19:29:03 | 2026-12-03T19:29:47 | 2026-12-03T19:31:05 | CANCELLED by 67942 | nid004435 | 2026-12-04T03:29:53.563494039Z |
| dtpool_p.ecf4d21ca0 | 62573874 | 2026-12-03T19:35:26 | 2026-12-03T19:35:59 | 2026-12-03T19:43:31 | COMPLETED | nid006062 | 2026-12-04T03:36:06.682604448Z |
