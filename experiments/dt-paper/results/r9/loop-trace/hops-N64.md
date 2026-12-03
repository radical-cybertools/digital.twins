# hops at N = 64 (20620 requests, 20620 joined by uid)

clock offsets vs node 0: endpoint -0.060 ms, client -0.045 ms

| seg | from -> to | n | p50 ms | p90 ms | share of total p50 |
|---|---|---|---|---|---|
| s1 | client send -> broker twin_call in | 20620 | 5.642 | 7.776 | 7% |
| s2 | broker in -> DT service in | 20620 | 1.811 | 3.239 | 2% |
| s3-4 | DT in -> batch send start | 20620 | 17.266 | 29.233 | 20% |
| s5 | batch send start -> endpoint submit in | 20620 | 7.030 | 8.868 | 8% |
| s6 | endpoint submit in -> handed to a worker | 20620 | 10.022 | 15.459 | 12% |
| s7 | handed -> task start | 20620 | 0.419 | 0.494 | 0% |
| s8 | task | 20620 | 0.003 | 0.003 | 0% |
| s9 | task end -> result in endpoint | 20620 | 0.685 | 1.175 | 1% |
| s10a | result in endpoint -> notification queued | 20620 | 13.191 | 19.767 | 15% |
| s10b | queued -> notification flushed | 20620 | 0.973 | 2.037 | 1% |
| s11 | flushed -> broker event in | 20620 | 4.736 | 8.698 | 6% |
| s12 | event in -> DT-side task complete | 20620 | 6.304 | 10.360 | 7% |
| s13 | complete -> DT service out | 20620 | 5.837 | 15.583 | 7% |
| s14 | DT out -> response sent | 20620 | 3.614 | 4.856 | 4% |
| s15 | response sent -> client receive | 20620 | 4.572 | 7.555 | 5% |
| ack | batch send start -> submit answered (overlaps s5-s7) | 20620 | 43.227 | 52.769 | 51% |
| total | client send -> receive | 20620 | 85.301 | 101.428 | 100% |
