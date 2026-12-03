# WindField hops at N = 128 (26230 inference tasks, 5200 twin calls in the measured window)

| segment | n | p50 ms | p90 ms | p99 ms |
|---|---|---|---|---|
| probe in broker (twin_call in -> response sent) | 5200 | 277.40 | 1103.43 | 1963.11 |
| t1 DT batch send start -> endpoint submit in | 26230 | 13.72 | 96.74 | 214.73 |
| t2 endpoint submit in -> handed to a worker | 26230 | 15.85 | 43.76 | 76.48 |
| t3 handed -> result back in endpoint (task incl.) | 26230 | 20.84 | 120.64 | 123.77 |
| t4 result -> notification queued | 26230 | 7.14 | 44.54 | 73.25 |
| t5 queued -> flushed | 26230 | 0.61 | 4.10 | 7.65 |
| t6 flushed -> broker event in | 26230 | 4.85 | 52.75 | 162.00 |
| t7 event in -> DT-side task complete | 26230 | 10.40 | 50.21 | 103.07 |
| task total DT batch send -> DT complete | 26230 | 76.07 | 287.38 | 477.96 |
