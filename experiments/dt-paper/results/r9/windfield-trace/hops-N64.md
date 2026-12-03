# WindField hops at N = 64 (15262 inference tasks, 3833 twin calls in the measured window)

| segment | n | p50 ms | p90 ms | p99 ms |
|---|---|---|---|---|
| probe in broker (twin_call in -> response sent) | 3833 | 98.13 | 366.92 | 1011.24 |
| t1 DT batch send start -> endpoint submit in | 15262 | 3.50 | 19.91 | 110.86 |
| t2 endpoint submit in -> handed to a worker | 15262 | 2.69 | 10.80 | 30.09 |
| t3 handed -> result back in endpoint (task incl.) | 15262 | 20.62 | 120.63 | 122.23 |
| t4 result -> notification queued | 15262 | 0.81 | 6.58 | 31.40 |
| t5 queued -> flushed | 15262 | 0.05 | 0.58 | 3.24 |
| t6 flushed -> broker event in | 15262 | -1.71 | 5.19 | 87.30 |
| t7 event in -> DT-side task complete | 15262 | 1.47 | 9.09 | 53.90 |
| task total DT batch send -> DT complete | 15262 | 12.19 | 71.47 | 226.31 |
