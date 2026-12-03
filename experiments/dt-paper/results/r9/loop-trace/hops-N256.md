# hops at N = 256 (22134 requests, 22134 joined by uid)

clock offsets vs node 0: endpoint -0.060 ms, client -0.045 ms

| seg | from -> to | n | p50 ms | p90 ms | share of total p50 |
|---|---|---|---|---|---|
| s1 | client send -> broker twin_call in | 22134 | 17.525 | 25.694 | 5% |
| s2 | broker in -> DT service in | 22134 | 5.258 | 11.193 | 2% |
| s3-4 | DT in -> batch send start | 22134 | 76.136 | 128.716 | 24% |
| s5 | batch send start -> endpoint submit in | 22134 | 21.814 | 30.951 | 7% |
| s6 | endpoint submit in -> handed to a worker | 22134 | 40.882 | 63.451 | 13% |
| s7 | handed -> task start | 22134 | 0.420 | 0.508 | 0% |
| s8 | task | 22134 | 0.003 | 0.003 | 0% |
| s9 | task end -> result in endpoint | 22134 | 0.721 | 1.002 | 0% |
| s10a | result in endpoint -> notification queued | 22134 | 51.950 | 75.076 | 16% |
| s10b | queued -> notification flushed | 22134 | 3.937 | 7.386 | 1% |
| s11 | flushed -> broker event in | 22134 | 17.720 | 60.125 | 5% |
| s12 | event in -> DT-side task complete | 22134 | 20.131 | 38.830 | 6% |
| s13 | complete -> DT service out | 22134 | 23.644 | 54.246 | 7% |
| s14 | DT out -> response sent | 22134 | 13.624 | 18.663 | 4% |
| s15 | response sent -> client receive | 22134 | 13.173 | 22.709 | 4% |
| ack | batch send start -> submit answered (overlaps s5-s7) | 22134 | 161.955 | 207.072 | 50% |
| total | client send -> receive | 22134 | 323.869 | 418.902 | 100% |
