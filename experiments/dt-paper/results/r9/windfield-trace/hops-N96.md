# WindField hops at N = 96 (22785 inference tasks, 5528 twin calls in the measured window)

| segment | n | p50 ms | p90 ms | p99 ms |
|---|---|---|---|---|
| probe in broker (twin_call in -> response sent) | 5528 | 220.34 | 1002.05 | 1747.58 |
| t1 DT batch send start -> endpoint submit in | 22785 | 9.62 | 37.45 | 189.26 |
| t2 endpoint submit in -> handed to a worker | 22785 | 10.23 | 29.67 | 180.98 |
| t3 handed -> result back in endpoint (task incl.) | 22785 | 20.71 | 120.62 | 124.39 |
| t4 result -> notification queued | 22785 | 3.26 | 26.79 | 60.09 |
| t5 queued -> flushed | 22785 | 0.31 | 2.40 | 6.52 |
| t6 flushed -> broker event in | 22785 | 0.21 | 25.09 | 172.09 |
| t7 event in -> DT-side task complete | 22785 | 5.54 | 33.96 | 114.44 |
| task total DT batch send -> DT complete | 22785 | 46.80 | 195.40 | 529.72 |
