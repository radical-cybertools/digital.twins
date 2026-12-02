# Perlmutter round 9: task (written 2026-12-02, for a worker session on login34)

Goal: close the open TODOs of the DT/DTaaS paper's evaluation
(`2026-DTaaS/sections/evaluation.tex`) with seven Perlmutter phases on
account **m5290** (CPU). Phases are ordered by value per node-hour; run
them in this order unless a gate below says otherwise. Expected total
**about 15.5 node-h** (walltime cap 28 node-h; see the budget table at the end).

Read first (in this checkout, branch `paper/dtaas`):
`STACK.md`; `JOURNAL-pm-20261114.md` (R8-0 setup and launch recipe, R8-2
closed loop, R8-D sites, broker profile); `JOURNAL-pm-20261114b.md` (B1, B3
profiles, B2, B4: +165 ms on a fresh pool worker's first task);
`JOURNAL-pm-20261115.md` (C1 WindField twins, C5 inputs per twin);
`JOURNAL-pm-20261116.md` (D2, D2b: OffsetModel's extra 170 ms; D3b: the pool
rotates through all 128 workers); `~/memory-work/notes/dragon-perlmutter-pitfalls.md`.

## Safety rules (verbatim; they override the old runners)

- Start processes under `safe-proc run <tag> -- ...` (from `~/dots/bin`, available after the dots repo is pulled there; if not available, stop and ask) and stop them with `safe-proc stop|kill`; cancel Slurm jobs only by recorded job id (`safe-proc job-add` / `job-cancel`), never by name. Delete only with `safe-rm` inside registered run dirs. Never pkill/killall, kill loops, /proc scans, kill by name, or `rm -rf` of variables.
- Runs only on compute nodes via Slurm; login node for light commands.
- No pushes; results are copied back by the master.

What this means for the round 8 runners (`r8/run_*.sh`, `r8b/run_*.sh`,
`r8c/run_*.sh`, `r8d/run_*.sh`): **do not run them as they are.** They stop
endpoints with `srun ... pkill -f`, clean nodes with `dragon-cleanup` (kills
by name), stop children with `kill $PID`, and find pids with `pgrep -f`
(`r8b/pid_of.sh`, `r8/proc_sampler.sh -f`). Port each runner you use into
`r9/` (copy, then edit) with these replacements, via one sourced helper
`r9/lib-safe.sh`:

- `SP=$HOME/dots/bin/safe-proc`; tags `r9-$J-<role>` (unique per job and
  process); `export SAFE_PROC_STATE=$W/safe-proc` (shared FS, per round).
- Broker, samplers, client on node 0: `$SP run r9-$J-broker -- radical-orbit-broker.py ... &`;
  stop with `$SP stop r9-$J-broker`.
- Remote processes (endpoints, remote producers): wrap on the remote node,
  `srun --overlap -N1 -n1 -c 256 --cpu-bind=none -w $NODE --export=ALL $SP run r9-$J-ep-$NAME -- env ... bash -c "...; exec dragon -s ..." &`;
  stop with `srun --overlap -N1 -n1 -w $NODE $SP stop r9-$J-ep-$NAME --grace 20`
  (the state's pid/start time are local to that node, so list/stop run there).
- Pids for samplers and py-spy: only from `$SP list <tag>` on the node that
  runs it (pick the line with `radical-orbit-endpoint.py` that is not the
  `/dragon -s` launcher, pitfall 10); `r9/proc_sampler.sh PID` (copy of
  `r8/proc_sampler.sh` without `-f`, loop on `[ -d /proc/$p ]` instead of
  `kill -0`). Never feed a looked-up pid to a signal.
- `dragon-cleanup` is **not used** (it kills by name) unless the master
  approves it (open question 1). Without it, a node gets at most the
  Dragon runtimes the phase lists; if an endpoint does not come up on a
  node that already ran one in this job, record it, end the job, and
  resubmit instead of cleaning.
- Liveness checks: `[ -d /proc/$BP ]` instead of `kill -0`.
- Jobs: `J=$(sbatch --parsable ...) && $SP job-add r9-<phase> $J`; cancel
  only with `$SP job-cancel r9-<phase>`.
- Work dir `W=/pscratch/sd/m/merzky/dt-pm8` (round 8's; ve8c lives there).
  `safe-rm register $W/r9-scratch` once; temp files only there.
- Keep every isolation check of the old runners (`~/.radical/orbit` newer
  than the job's stamp must be empty) and radical.3's rules: port 8010 with
  its default credentials (read only, never the throwaway TLS pair), **never
  port 8011** (the E5 long run).

## R9-0: setup (login node, light commands only)

1. `git -C ~/dots pull` and check `~/dots/bin/safe-proc --help`,
   `~/dots/bin/safe-rm list`. Missing: stop and ask.
2. In `$W/digital.twins`: `git status` clean (else ask), `git fetch origin`,
   `git switch -c exp/pm-round9-20261202 origin/paper/dtaas` (7ae54c5; its
   `src/` equals 47b5cde). Local commits are fine; **no push**.
3. **Stack.** Paper-number runs (R9-2 .. R9-7) use the paper stack
   **47b5cde** (`STACK.md` pins: asyncflow 24667a5, rhapsody 5abecd6,
   orbit 2250147, ROSE 9cc47a5, dragonhpc 0.15.0). The paper says one
   stack, "a64effc or later"; 47b5cde differs from a64effc (where C1, C2, C5
   ran) only in the twin lookup route / paged twin_list (8f29224, build path)
   and orbit #171 (oversized returns fail): nothing on the per-request path.
   So all three repeats of every repeated study are rerun on 47b5cde (no
   mixing with the a64effc runs). **R9-1 alone uses ve8c (a64effc)**: it
   must match radical.3:8010's service (a64effc) and D2b's setup.
   - `ve9`: `DT_PYTHON=python3.12 DT_REF=47b5cdeccb269b2a6c5f79de5525abdaee9c9591 RHAPSODY_EXTRAS=telemetry,dragon deploy/install.sh endpoint $W/ve9 > $W/logs/install-ve9.log 2>&1`
     (after `module load cray-python/3.12.12`), then `$W/ve9/bin/pip install py-spy` (tool), `pip check`.
   - `ve9t` (traced runs only): same into `$W/ve9t`, plus
     `$W/ve9t/bin/pip install "radical.prof @ git+https://github.com/radical-cybertools/radical.profile@2bf1eb1"`
     (public repo; enables ORBIT's and rhapsody's existing `radical.prof`
     events when `RADICAL_ORBIT_PROFILE=1`; they write `<name>.prof` into the
     process's cwd, so start traced processes with `cd $RUN && exec ...` and
     absolute script paths), and py-spy.
   - `ve8c` (R9-1): check it exists and `pip check` is clean. If it is gone,
     rebuild it with **a64effc's own** `deploy/install.sh` (`git show a64effc:deploy/install.sh`, orbit adf2548), not 47b5cde's.
4. `r9/env-r9.sh`: copy of `r8c/env-r8c.sh` with `VE=${VE:-$W/ve9}`,
   `D=stack-r9-20261202`, compression left at orbit's default (auto).
   Provenance via `r8/prov.py` (add `r9/` to its dirty check; record
   `venv`, `RADICAL_ORBIT_PROFILE`, tracer on/off).
5. `r9/lib-safe.sh` (above) and `r9/clock_offset.py`: TCP ping-pong from
   node 0 to every other node of the job (200 rounds, offset from the
   minimum-RTT sample); every traced run calls it before and after and stores
   `clock-<J>-<run>.json` (also `chronyc tracking` per node if available).
6. Ledger: a table in your journal `JOURNAL-pm-2026120X-r9.md` (job, phase,
   nodes, elapsed, node-h, running total) from `sacct -j <id> -X -o JobID,JobName,NNodes,Elapsed`,
   updated after every job. Job names `r9-<phase>`.

Launch recipe for every endpoint (as rounds 8-8d, pitfalls note): run from
`/pscratch`; `srun --overlap -N1 -n1 -c 256 --cpu-bind=none --export=ALL`;
`ulimit -Sn $(ulimit -Hn)`; `dragon -s $(command -v radical-orbit-endpoint.py) -n NAME -u URL -p default --tunnel none`;
`RADICAL_ORBIT_RHAPSODY_BACKEND=dragon_native RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0`;
`"backends": ["dragon_native"]` in each engine config (the harnesses do it);
one Dragon runtime per node at a time; no `-l dragon_file=DEBUG`; py-spy
`--native` never with `--nonblocking`; debug QOS is at most 30 min and
refuses 16-node jobs; a NODE_FAIL leaves empty client files: keep them as
`*-nodefail`.

## R9-1: OffsetModel's extra 170 ms (TODO at `tab:overhead`) -- 1.0 node-h

**Question.** D2b: `s3/s3_service.py` (a twin in radical.3's DT plugin with
`OffsetModel`, whose task takes a pickled `TypedData`) costs 517-523 ms per
request on dragon_native, 344-354 ms on concurrent; with `R8Investigator`
(float argument, D2) both backends take about 348 ms; on the laptop neither
shows it. Andre's two-cell test: R8Investigator with a TypedData argument,
OffsetModel with a float.

**Hypothesis to test (not a WAN round trip):** the +170 ms is a cold worker's
first task. B4 measured +165 ms on each fresh pool worker's first task with
WindField's components (TypedData arguments), D2 saw none with
R8Investigator (no framework type). Unpickling a `TypedData` argument, or a
task function whose closure or annotations name it, imports `digitaltwin`
in the worker. D3b showed the stock pool takes the longest-idle worker, so a
sequential client walks through all 128 workers; s3_service.py opens a new
session (new pool) per repeat and sends 60 requests, so every request meets a
cold worker. A laptop pool is small and warm after the 10 warm-ups. The
alternative (H2) is a real extra round trip on the WAN path.

**Harness (new, harness only, no `src/` change):**
- `r9/r9_offset_components.py` (registered with `register_user_modules`,
  shipped by value like `r8_components`): `OffsetFloat` (task
  `compute(value, offset=0)` on a float, no `digitaltwin` name in the task's
  closure, globals or annotations), `OffsetFloatAnnot` (same, but annotated
  `value: TypedData`), `R8Typed` (R8Investigator's `fn` with one extra
  `TypedData` argument, return unchanged).
- `r9/offset_cells.py`: `s3/s3_service.py` plus `--cell offset|offset-float|offset-float-annot|r8|r8-typed`
  (offset = `twin_components.OffsetModel`, r8 = `r8_components.R8Investigator`
  op fn), `--n`, `--repeats`, `--warmup` (default 10), a fresh session per
  repeat as before, **every request's latency stored** (series), answers
  checked, `--reattaches 0`.
- `r9/hop_local_arg.py`: `r8d/hop_local.py` plus `ARG=none|float|typed`
  (the task gets `None`, a float, or `TypedData(DataType("x"), 1.0)`),
  `WARM=0` (no warm-up), `N=300`, per-task series to JSON.

**R9-1a (job `r9-1a`, 1 node, debug, `-t 00:20:00`, ve8c, node-h 0.15):**
under `dragon -s` with `W=128`: `ARG=none`, `float`, `typed`, 2 repeats
each; `W=4`: `typed` once. 7 runs, each its own `dragon -s`, sequential.
Output `results/r9/offset-local/hop-<arg>-w<W>-r<k>-<J>-$D.json`.

**R9-1b (job `r9-1b`, 2 nodes, regular, `-t 00:45:00`, ve8c, expected 0.85 node-h):**
client node 0, endpoint node 1 (D2b's `r8d/run_d2b.sh` ported to safe-proc).
Each cell 3 repeats x 50 requests after 10 warm-up, unless noted.
1. radical.3:8010, endpoint dragon_native (128 workers): cells `offset`,
   `offset-float`, `offset-float-annot`, `r8`, `r8-typed`; then `offset-long`
   (`--cell offset --repeats 1 --n 300`, one session).
2. radical.3:8010, endpoint concurrent: `offset`, `r8`.
3. radical.3:8010, endpoint dragon_native held to 4 workers
   (`taskset -c 0-3,128-131`, R8-D's way): `offset`.
4. In-cluster, no WAN: broker on node 0 (`--plugins dt`, throwaway TLS, as
   `r8/run_sites.sh`), endpoint dragon_native on node 1: `offset`, `offset-float`,
   `r8`, `r8-typed`, `offset-long`.
Steps 1-3 restart the endpoint on node 1 (three Dragon runtimes in a row:
see the `dragon-cleanup` rule). Command per cell:
`$SP run r9-$J-c-$cell -- timeout 900 python $X/r9/offset_cells.py --broker $URL --inference $EPN --cell $cell --n 50 --repeats 3 --out $R/<step>-<cell>-$J-$D.json`.
Output `results/r9/offset-wan/` (steps 1-3) and `results/r9/offset-incluster/` (step 4); WAN connect median as in D2b.

**What answers it:**

| observation | cold worker (H1) | extra WAN round trip (H2) |
|---|---|---|
| R9-1a typed, W=128 | first ~128 tasks +~165 ms, then ~0.6 ms | no step |
| R9-1a none / float | no step | no step |
| step 1: offset vs r8 | +~170 ms | +~170 ms |
| offset-float / offset-float-annot / r8-typed | ~r8 / ~offset / ~offset | depends on the trigger |
| offset-long | drops to ~r8 after ~128 requests | stays at ~520 ms |
| step 3, 4 workers | ~r8 after 4 requests | stays |
| step 4, in-cluster | offset still ~+165 ms over r8 | offset within ~1 ms of r8 |
| step 2, concurrent | offset ~r8 (as D2b) | offset ~r8 |

If H1 holds, the paper's TODO becomes one sentence (a cold pool worker's
first task that unpickles a framework type pays ~165 ms; the stock pool
rotates, so a sequential client meets cold workers until all are warm).
Report the per-request series of `offset-long` and the in-cluster step as
the evidence. Do not change rhapsody.

## R9-2: what bounds the closed loop, by per-hop trace (TODO `sec:broker`) -- 1.0 node-h

This defines the per-hop trace that R9-6 and R9-7 reuse.

**Setup:** R8-2 / B1 layout (`r8/run_engine.sh`, `r8/bench_engine.py`, row
`noop-one`): broker node 0, one dragon_native endpoint node 1, client node 2,
plus node 3 for a second client. All twins in one session, no-op tasks.
Port to `r9/run_loop_trace.sh`. Job `r9-2`, **4 nodes, debug, `-t 00:30:00`**,
expected 1.0 node-h. Fresh broker and endpoint per cell:
- (a) plain, ve9: `--twins 16,64,256,512,1024 --seconds 30` (also confirms
  C2's 800-860 req/s on 47b5cde).
- (b) traced, ve9t: same N list, `RADICAL_ORBIT_PROFILE=1`, broker and
  endpoint under `r9/hoptrace.py`, `bench_engine.py --trace`, py-spy and
  `top` windows at N = 256 and 1024 (below).
- (c) plain, ve9: 256 twins as 2 client processes x 128 twins (node 2 and
  node 3; each its own session). If (c) beats (a) at 256 by more than the
  repeat spread (B1: about 30 req/s), the single client process (1 Python
  process, GIL, 256 threads) is the bound.

**The trace (minimal instrumentation):**
1. Already present, no change: R8Investigator's answer carries `svc_t0`,
   `svc_t1` (DT service in/out, broker process) and `t0`, `t1`, `pid` (task
   start/end on the worker). With `RADICAL_ORBIT_PROFILE=1` and radical.prof
   installed (ve9t), the stack writes: `broker.prof` (`broker_route_request`,
   `broker_route_response` by corr_id; `broker_event_in`/`_out` by event seq),
   `client.task.prof` in the broker (rhapsody's ORBIT backend inside the DT
   service: `task_submit`, `task_batch_flush`, `task_complete` by task uid),
   `endpoint.prof` (`endpoint_recv` by corr_id), `rhapsody.prof` (`rh_submit`,
   `rh_submit_done` per batch).
2. Harness: `r8/bench_engine.py --trace FILE` (new flag): per request twin
   index, sequence number, `time.time()` at send and receive, and the answer's
   `svc_t0`, `svc_t1`, `t0`, `t1`, `pid`; kept in memory, written at the end.
   `--load-marker` exists already.
3. `r9/hoptrace.py` (new, harness only; the `r8/frame_counter.py` pattern:
   monkeypatch, then `runpy` the unchanged script; enabled by
   `R9_HOPTRACE_DIR`; events go to an in-memory deque, a daemon thread dumps
   CSV once a second, no file I/O on any event loop; no subprocesses, since
   `multiprocessing.Pipe` is None under Dragon). Only the points the existing
   prof lacks (names checked against orbit 2250147 / rhapsody 5abecd6;
   re-check before use):
   - broker: `radical.orbit.broker.Broker._route_request` (corr_id, method,
     path: the twin id is in `twin_call/{sid}/{twin_id}`),
     `Broker._dispatch_to_host` (time at return = twin_call response sent,
     corr_id), `radical.orbit.broker_events.EventRouter.ingest` (event seq ->
     task uids, plus `return_value` `t0`/`pid` from `task_status` /
     `task_status_batch`), rhapsody `OrbitExecutionBackend._send_batch`
     (start/end, uids).
   - endpoint (wrap the endpoint script: `dragon -s python $X/r9/hoptrace.py $(command -v radical-orbit-endpoint.py) ...`):
     `radical.orbit.plugin_rhapsody.RhapsodySession.submit_tasks` (in/out,
     uids), rhapsody `DragonNativeExecutionBackend._send` (uid handed to a
     worker), `DragonNativeExecutionBackend._on_done` (uid back from the
     worker, `msg[2]`), `RhapsodySession._queue_notification` (uid, state,
     `return_value` `t0`/`pid`), `RhapsodySession._flush_notifications` (time,
     count).
4. `r9/hop_table.py` joins: client row <-> answer (`t0`,`pid`) <-> endpoint
   notification (uid) <-> endpoint submit / worker hand-off / result (uid)
   <-> broker event (uid) and DT-side submit/complete (uid); client row <->
   broker twin_call in/out by (twin id, n-th request of that twin: one
   request in flight per twin). Cross-node segments are corrected with
   `clock_offset.py`. Segments, per N, p50 / p90 and share of the total:

| segment | from -> to | source |
|---|---|---|
| s1 | client send -> broker twin_call in | trace / hoptrace |
| s2 | broker in -> DT service in | hoptrace / `svc_t0` |
| s3 | DT in -> task submitted | `svc_t0` / client.task.prof `task_submit` |
| s4 | submitted -> batch sent | `task_submit` / hoptrace `_send_batch` |
| s5 | batch sent -> endpoint submit in | hoptrace / endpoint.prof, hoptrace `submit_tasks` |
| s6 | endpoint in -> handed to a worker | hoptrace `_send` |
| s7 | handed -> task start | `_send` / `t0` |
| s8 | task | `t0` -> `t1` |
| s9 | task end -> result in endpoint | `t1` / hoptrace `_on_done` |
| s10 | result -> notification flushed | `_queue_notification` / `_flush_notifications` |
| s11 | flushed -> broker event in | hoptrace / broker.prof `broker_event_in` |
| s12 | event in -> DT side task complete | `broker_event_out` / client.task.prof `task_complete` |
| s13 | complete -> DT service out | `task_complete` / `svc_t1` |
| s14 | DT out -> response sent | `svc_t1` / hoptrace `_dispatch_to_host` |
| s15 | response sent -> client receive | hoptrace / trace |

**py-spy / top at each sampled point** (the `r8/run_broker_profile.sh`
window, `PROFILE_EP` included): 5 s after the load marker, on node 0 for the
broker and on node 1 for the endpoint (pids from `safe-proc list`):
`py-spy dump`, `py-spy record --rate 20 --idle --nonblocking --duration 20 --format raw` (endpoint with `--threads`),
`top -b -H -d 5 -n 4 -p PID`; summarize with `r8/folded_top.py`
(busy share = samples outside select/poll, as B3).

**What answers it:** throughput X is flat from 256 twins while N grows, so
by Little's law the per-request time R grows with N. The segment that takes
at least 80% of R's growth from N = 64 to 1024 is where requests wait; the
thread that serves it is the bound. If that thread is under ~70% busy in
py-spy, it is a wait (a batching window, one connection serializing
frames, a lock): name it from its idle stacks. The traced run must stay within
5% of (a)'s req/s at the same N, else report the trace as perturbing. Output
`results/r9/loop-trace/` (`engine-<cell>-r1-<J>-$D.json`, `trace-N<n>-*.csv`,
`*.prof`, `hops-N<n>.md`, `pyspy-*`, `top-*`, `clock-*.json`).

## R9-3: inputs per twin, the 8k-10k plateau: producer or stack? (TODO at `fig:e2-scaling`) -- 1.0 node-h

**From the sources:** both harnesses (`e2-scaling/bench_streams_join.py`,
`bench_agents.py`) run the producers (`ChannelPublisher`), the twin
(`DTRuntime(None, stream)`) and the sink **in one process and one event
loop**, with an embedded ZMQ broker subprocess. So the plateau may be the
shared loop or the producer, not the twin.

**Harness change (both harnesses):** `--producer inproc|proc|remote`
(default inproc = today), `--producers P` (channels split over P producer
processes), `--sink none` (producer-only: no twin, a raw ZMQ SUB counter in
its own process), `--input-rates` (as R9-4), and for proc/remote a new
`r9/produce.py` (same schedule as `one_point`, `time.time()` stamps, waits
for a start epoch, reports sent count and achieved rate as JSON). For
remote, bind the ZMQ broker on node 0's hsn0 address
(`ZMQ_BrokerProcess(f"tcp://{IP0}:*", f"tcp://{IP0}:*")`). Latency uses
`time.time()` when producers are out of process.

**Runs (job `r9-3`, 2 nodes, regular, `-t 00:45:00`, ve9, expected 1.0 node-h):**
configurations join K = 4 and 16, agents side M = 1 and 4; modes
`inproc`, `--sink none` (P = 1), `proc` P = 1, `proc` P = 2, `remote` P = 1,
`remote` P = 2 (producers on node 1 under `safe-proc` via srun).
Input levels 2k-12k in steps of 1k, then 14k, 16k, 20k, 25k, 30k inputs/s
(base 10 rounds/s first). Same criteria as C5 (p50 doubles against the base,
a lost output, or the producer below 90% of the rate). Sample the twin
process and the ZMQ broker process (`r9/proc_sampler.sh`), and py-spy the
twin process for 10 s at the last sustained and the first failing level in
`inproc` and `proc` P = 2. Output `results/r9/plateau/`.

**What answers it:**
- `--sink none` reaches about the plateau and proc/remote lift the twin's
  sustained rate well above 10k: the plateau is the harness's producer
  (shared loop); the paper states the stack's rate from the proc/remote rows.
- proc/remote stay at 8k-10k and the twin process is at ~100% of a core at
  the break: the twin's one event loop is the limit (the stack's); name the
  top frames.
- Neither saturates: look at the ZMQ broker's CPU and the latency curve.
  Same-node `proc` gives the clean latency (one clock); `remote` decides on
  loss and achieved rates only (clock offset).

## R9-4: inputs per twin, 3 repeats and finer steps (TODOs `limitstudy`, `fig:e2-scaling`) -- 1.3 node-h

**From the sources:** C5's rate grid is in rounds/s (10 ... 5000, 10000),
so the sustained inputs/s is quantized to K x grid: K = 1 holds 5k and
fails at 10k, K = 2 holds 4k (2000 x 2) and fails at 10k (5000 x 2), K = 4
holds 8k and fails at 20k (`results/r8c/c5/join-pm-r1-*.json`). Fig. e2a's
"5k, 4k, then 8k" is very likely the grid, not the stack. Side by side, M =
1-2 sit at the grid's top (10k).

**Harness change:** `--input-rates L1,L2,...` in both harnesses: levels in
inputs/s; per point rounds/s = L/K (join), L/M (side), L (chain); base point
stays 10 rounds/s; JSON schema unchanged (one file per repeat with
`max_sustainable` keyed as now, so `plots/make_figures.py` `fig_e2` can read
`r9/inputs/` by changing its glob).

**Runs (job `r9-4`, 3 nodes, regular, `-t 00:45:00`, ve9, expected 1.3 node-h):**
one repeat per node in parallel (`srun -N1 -w $NODE_k`, under safe-proc),
plain Python, embedded ZMQ broker, C5's other arguments:
```
python $X/e2-scaling/bench_streams_join.py --streams 1,2,4,8,16,32 --seconds 5 \
  --input-rates 2000,3000,4000,5000,6000,7000,8000,9000,10000,11000,12000,14000,16000,20000 \
  --out $R/join-pm-r$k-$J-$D.json
python $X/e2-scaling/bench_agents.py --agents 1,2,4,8,16 --modes side --seconds 3 \
  --input-rates 2000,3000,4000,5000,6000,7000,8000,9000,10000,11000,12000,14000,16000,20000,25000 \
  --out $R/agents-side-pm-r$k-$J-$D.json
python $X/e2-scaling/bench_agents.py --agents 1,2,4,8,16 --modes chain --seconds 3 \
  --input-rates 500,1000,1500,2000,2500,3000,4000,5000,6000,8000,10000,12000,14000,16000 \
  --out $R/agents-chain-pm-r$k-$J-$D.json
```
(Merge side and chain into one `agents-pm-r$k` file afterwards if the
plots need it, or run both modes in one call with per-mode levels if the
flag allows it.) Output `results/r9/inputs/`.

**What answers it:** per K and M, the median and range of 3 repeats of the
max sustained inputs/s. If K = 1, 2 land near K = 4-16 (8k-10k), the
non-monotonic curve was the grid; the 1k steps put each plateau to +-1k.
Note for the master: these runs keep the in-process producer; R9-3 says
whether the number is the producer's.

## R9-5: what breaks at 96 WindField twins, trace (TODO at `sec:twins`) -- 1.5 node-h

**Setup:** C1's (`r8b/run_windfield_b.sh` with `r8b/bench_windfield_stream.py`:
broker and client node 0, inference endpoint node 1, four learning endpoints
nodes 2-5, all dragon_native; 1 Hz stream and 1 Hz read-only probe per twin;
shared stream on; 10 MB model file `$W/models/r8-model-10MB.bin`), ported to
`r9/run_windfield.sh`. Harness change: `--load-marker PATH` in
`bench_windfield_stream.py` (writes `PATH.n<N>` when each point's measured
window starts, as bench_engine.py).

**Run (job `r9-5`, 6 nodes, debug if accepted else regular, `-t 00:30:00`, ve9t, expected 1.5 node-h):**
one repeat, `ROWS="trace;s;64,96,128;--rate 1 --probe-hz 1 --warmup 20 --seconds 60 --run-all-to 128 --shared-stream on --load-marker $M"`,
`RADICAL_ORBIT_PROFILE=1`, broker and the inference endpoint under
`r9/hoptrace.py` (learning endpoints plain), py-spy / top on the broker and the
inference endpoint at each point (R9-2's window, keyed on the marker).
Probes are one request in flight per twin, so client <-> broker twin_call
pairs join by (twin, n-th probe); tasks join by uid at the endpoint and the
broker (no per-request inner join needed). Stream path: the Sink records'
existing `t_b0`, `t_task`, `t_arrive`. Output `results/r9/windfield-trace/`.

**What answers it:** the segment that grows from 64 to 96 to 128 twins
(probe path and per-task path), the broker's and endpoint's busy shares
there (C1: broker 72-78% of a core at 96), and whether it is the same
segment as R9-2's bound. Compare p99 at each N against R9-6's plain
repeats (perturbation).

## R9-6: WindField twins per experiment, 3 repeats and finer steps (TODO `limitstudy`, `fig:twins` c) -- 4.0 node-h

**Run (job `r9-6`, 6 nodes, regular, `-t 01:00:00`, ve9, expected 4.0 node-h):**
`r9/run_windfield.sh`, `REPEATS="1 2 3"` (fresh broker and endpoints per
repeat), `RES=r9/windfield`,
`ROWS="on;s;64,72,80,88,96,112,128;--rate 1 --probe-hz 1 --warmup 20 --seconds 60 --run-all-to 128 --shared-stream on"`
(C1's arguments; `--run-all-to 128` runs every N up to 128). Output
`results/r9/windfield/windfield-on-r{1,2,3}-<J>-$D.json` (same schema as C1,
so `fig_twins` (c) can read it by glob), samplers as C1.

**What answers it:** p50 / p99 (probe and stream, interpolated) per N, 3
repeats: whether 64 holds (paper: 604-648 ms) and where between 64 and 96 the
1 s p99 is crossed (8-twin steps); 112 and 128 as the overload side.

## R9-7: what stops the scaling between 8 and 16 sites (TODO at `sec:sites`) -- 5.7 node-h, gated

**Gate:** submit only after R9-2 has a result and the master says go (queue
waits for 17 nodes are hours; R9-2 may already answer it).

**From the sources:** the paper's sites table is R8-D (stack 49bd91f, with
the per-request INFO log line, about 13% of the broker's busy time); there
the broker ran at 111-116% at 8 sites and 118% at 16. So the current stack
must first be measured plainly at 8 and 16.

**Setup:** `r8/run_sites.sh` ported to `r9/run_sites.sh` (node 0 broker and
client; nodes 1-16 one site each, `taskset -c 0-7,128-135`, 8 workers;
`e3-portability/bench_sites.py --layout spread --work cpu --work-ms 120 --concurrent $((16*n)) --tasks $((120*n)) --bursts 5`,
`E3_BACKENDS=dragon_native`). Harness change: `bench_sites.py --trace FILE`
(client send/receive per request) and `--load-marker`.

**Run (job `r9-7`, 17 nodes, regular, `-t 00:40:00`, expected 5.7 node-h):**
(a) ve9, `STEPS=dt NS="8 16" REPEATS="1 2"`, broker CPU sampled;
(b) all endpoints and the broker restarted on ve9t (one Dragon runtime per
node at a time: stop every site with safe-proc first), traced: `NS="8 16"`
once each with `RADICAL_ORBIT_PROFILE=1`, broker and site 0 under
`r9/hoptrace.py`, py-spy / top on the broker and site 0 at each N. Many
requests are in flight per twin here, so pair broker in/out by corr_id and
compare with the client's latency distribution; tasks join by uid. Output
`results/r9/sites/` and `results/r9/sites-trace/`.

**What answers it:** (a) the current-stack speedup at 16 (paper: 10.4x,
663.7-688.4 req/s) and the broker's CPU there: a broker at or above 100%
again means CPU-bound; well below means latency. (b) the segment that grows
from 8 to 16 sites, and whether it is R9-2's.

## Budget, order, stop rules

| order | phase | job | nodes x walltime | QOS | expected node-h | cap node-h |
|---|---|---|---|---|---|---|
| 1 | R9-1 OffsetModel | r9-1a + r9-1b | 1 x 0:20, 2 x 0:45 | debug, regular | 1.0 | 1.8 |
| 2 | R9-2 closed-loop trace | r9-2 | 4 x 0:30 | debug | 1.0 | 2.0 |
| 3 | R9-3 plateau | r9-3 | 2 x 0:45 | regular | 1.0 | 1.5 |
| 4 | R9-4 inputs repeats | r9-4 | 3 x 0:45 | regular | 1.3 | 2.3 |
| 5 | R9-5 WindField trace | r9-5 | 6 x 0:30 | debug/regular | 1.5 | 3.0 |
| 6 | R9-6 WindField repeats | r9-6 | 6 x 1:00 | regular | 4.0 | 6.0 |
| 7 | R9-7 sites (gated) | r9-7 | 17 x 0:40 | regular | 5.7 | 11.3 |
| | total | | | | **15.5** | **27.9** |

- Smoke before each new harness: one 1-node or 2-node debug job, at most 5
  min (R9-1a doubles as R9-1's smoke; R9-2's cell (a) at N = 16 with the
  tracer for R9-5/R9-7's tracer). Count smokes in the ledger.
- A failed phase gets one fix and one resubmit; then report and move on.
- Stop and ask if the running total would pass the expected total by more
  than 25%, or before R9-7.
- Every result JSON carries provenance (commits of the five packages,
  venv, backend, tracer and profile flags, job id). No `src/` change, no
  rhapsody/orbit change, no PRs; harness changes only under
  `experiments/dt-paper/` (defaults unchanged).

## Close-out (in your journal)

Per phase: the table, the answer in two or three sentences, and what the
paper's TODO should now say. Ledger, isolation checks (all empty), no job
left in `squeue --me` (cancel only recorded ids), no safe-proc session left
(`safe-proc list` for each tag). Commit locally on
`exp/pm-round9-20261202`; do not push; tell the master the commit and the
result paths.

## Open questions for the master (answer before the first submit)

1. May the worker run `dragon-cleanup` on its own allocation's nodes between
   endpoint restarts (it kills by name)? Default here: no.
2. Is radical.3:8010 still up on a64effc with the `dt` plugin and default
   credentials (R9-1 steps 1-3)?
3. Budget: about 15.5 node-h expected, 27.9 at full walltime, all on m5290 CPU.
4. Stack: 47b5cde, unless the paper moves to the release stack
   (`radical.doppelganger`, pool fixes; decision of 2026-12-02), in which
   case these numbers would be on a superseded stack.

## Decisions (Andre, 2026-12-02)

- Scope: run R9-1 to R9-6. Run R9-7 (sites at 8 and 16) only if the R9-2
  trace has not already explained the closed-loop bound; report R9-2 first
  and wait for the master's go on R9-7.
- `dragon-cleanup` is allowed only inside a Slurm job that holds the whole
  node exclusively, never on a login node. All other process and file
  cleanup goes through `safe-proc` / `safe-rm`.
- radical.3: brokers listen on 8010 and 8011 (checked 2026-12-02). 8011 is
  the long persistence run and must not be touched. Verify which stack
  8010 runs before R9-1b (ask the master if unsure).
