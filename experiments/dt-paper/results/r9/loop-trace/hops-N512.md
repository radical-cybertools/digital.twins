# hops at N = 512 (23655 requests, 23655 joined by uid)

clock offsets vs node 0: endpoint -0.060 ms, client -0.045 ms

| seg | from -> to | n | p50 ms | p90 ms | share of total p50 |
|---|---|---|---|---|---|
| s1 | client send -> broker twin_call in | 23655 | 33.253 | 54.379 | 5% |
| s2 | broker in -> DT service in | 23655 | 9.435 | 84.519 | 1% |
| s3-4 | DT in -> batch send start | 23655 | 134.059 | 255.746 | 21% |
| s5 | batch send start -> endpoint submit in | 23655 | 42.377 | 55.598 | 7% |
| s6 | endpoint submit in -> handed to a worker | 23655 | 74.107 | 120.111 | 12% |
| s7 | handed -> task start | 23655 | 0.376 | 0.482 | 0% |
| s8 | task | 23655 | 0.003 | 0.003 | 0% |
| s9 | task end -> result in endpoint | 23655 | 0.710 | 1.104 | 0% |
| s10a | result in endpoint -> notification queued | 23655 | 109.456 | 164.431 | 17% |
| s10b | queued -> notification flushed | 23655 | 7.913 | 15.266 | 1% |
| s11 | flushed -> broker event in | 23655 | 33.852 | 106.452 | 5% |
| s12 | event in -> DT-side task complete | 23655 | 42.580 | 67.554 | 7% |
| s13 | complete -> DT service out | 23655 | 25.570 | 99.514 | 4% |
| s14 | DT out -> response sent | 23655 | 26.547 | 36.802 | 4% |
| s15 | response sent -> client receive | 23655 | 23.740 | 43.354 | 4% |
| ack | batch send start -> submit answered (overlaps s5-s7) | 23655 | 324.394 | 434.419 | 51% |
| total | client send -> receive | 23655 | 631.863 | 800.984 | 100% |
