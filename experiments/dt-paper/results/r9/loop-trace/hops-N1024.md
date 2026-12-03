# hops at N = 1024 (20192 requests, 20192 joined by uid)

clock offsets vs node 0: endpoint -0.060 ms, client -0.045 ms

| seg | from -> to | n | p50 ms | p90 ms | share of total p50 |
|---|---|---|---|---|---|
| s1 | client send -> broker twin_call in | 20192 | 139.224 | 285.460 | 8% |
| s2 | broker in -> DT service in | 20192 | 39.844 | 223.897 | 2% |
| s3-4 | DT in -> batch send start | 20192 | 256.604 | 685.346 | 15% |
| s5 | batch send start -> endpoint submit in | 20192 | 87.423 | 111.603 | 5% |
| s6 | endpoint submit in -> handed to a worker | 20192 | 147.001 | 333.594 | 9% |
| s7 | handed -> task start | 20192 | 0.369 | 0.507 | 0% |
| s8 | task | 20192 | 0.003 | 0.003 | 0% |
| s9 | task end -> result in endpoint | 20192 | 0.704 | 1.091 | 0% |
| s10a | result in endpoint -> notification queued | 20192 | 251.060 | 507.415 | 15% |
| s10b | queued -> notification flushed | 20192 | 46.535 | 74.626 | 3% |
| s11 | flushed -> broker event in | 20192 | 113.306 | 222.282 | 7% |
| s12 | event in -> DT-side task complete | 20192 | 61.457 | 111.774 | 4% |
| s13 | complete -> DT service out | 20192 | 120.934 | 293.140 | 7% |
| s14 | DT out -> response sent | 20192 | 77.826 | 114.427 | 5% |
| s15 | response sent -> client receive | 20192 | 46.034 | 121.326 | 3% |
| ack | batch send start -> submit answered (overlaps s5-s7) | 20192 | 876.825 | 1123.218 | 53% |
| total | client send -> receive | 20192 | 1662.195 | 1973.065 | 100% |
