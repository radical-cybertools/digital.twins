# hops at N = 16 (16270 requests, 16270 joined by uid)

clock offsets vs node 0: endpoint -0.060 ms, client -0.045 ms

| seg | from -> to | n | p50 ms | p90 ms | share of total p50 |
|---|---|---|---|---|---|
| s1 | client send -> broker twin_call in | 16270 | 1.582 | 2.236 | 6% |
| s2 | broker in -> DT service in | 16270 | 0.603 | 1.113 | 2% |
| s3-4 | DT in -> batch send start | 16270 | 5.906 | 8.638 | 21% |
| s5 | batch send start -> endpoint submit in | 16270 | 2.984 | 3.769 | 11% |
| s6 | endpoint submit in -> handed to a worker | 16270 | 2.726 | 3.943 | 10% |
| s7 | handed -> task start | 16270 | 0.410 | 0.495 | 1% |
| s8 | task | 16270 | 0.003 | 0.003 | 0% |
| s9 | task end -> result in endpoint | 16270 | 0.841 | 3.115 | 3% |
| s10a | result in endpoint -> notification queued | 16270 | 2.848 | 4.278 | 10% |
| s10b | queued -> notification flushed | 16270 | 0.159 | 0.411 | 1% |
| s11 | flushed -> broker event in | 16270 | 0.930 | 2.174 | 3% |
| s12 | event in -> DT-side task complete | 16270 | 1.361 | 3.178 | 5% |
| s13 | complete -> DT service out | 16270 | 3.809 | 6.236 | 14% |
| s14 | DT out -> response sent | 16270 | 1.126 | 1.455 | 4% |
| s15 | response sent -> client receive | 16270 | 1.673 | 2.531 | 6% |
| ack | batch send start -> submit answered (overlaps s5-s7) | 16270 | 13.793 | 16.177 | 50% |
| total | client send -> receive | 16270 | 27.827 | 31.859 | 100% |
