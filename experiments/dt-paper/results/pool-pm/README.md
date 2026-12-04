# E5 pool failover on Perlmutter (task pool-pm, 2026-12-03/04)

Pool-backed DT session (`pool_loss.py`, SQLite dispatcher store) on Perlmutter
CPU nodes, account m5290.  Same arguments as the laptop reference: rate 2.0,
window 8, infer_s 0.05, train_s 3.0, probe 1.0, warmup 60, observe 180, settle 60,
cycles 3, cpus 4, backend concurrent, pool dtpool; kill runs `--persist pilots`,
no-kill run cycles 0, warmup 600, `--persist full`.

Stack (sources on PYTHONPATH, dependencies from an existing python 3.12.12 venv; nothing installed):
digital.twins bec5c33 (DT src as 47b5cde), radical.orbit b1c9151 (PR 180 head, on
origin/paper/dtaas; the branch fix/dispatcher-pool-failover no longer exists),
rhapsody 5abecd6, radical.asyncflow 24667a5, ROSE 9cc47a5.  Each run's launch.txt
prints the commits.

## Layout (run_pool_pm.sh, an sbatch script; harness only, no stack change)

- Node 0 of the job = service node: broker (plugins dt,task_dispatcher) + DT
  service + pool_loss.py client, on the node's hsn0 IP, throwaway cert (SAN = that
  IP and node name) and token, HOME in the run dir.
- Dispatcher SQLite state (WAL): node-local /tmp of the service node (Lustre is
  no place for a WAL), in a run dir registered with safe-rm, symlinked as
  $HOME/.radical/orbit/task_dispatcher, copied back into the run dir at the end
  (dispatcher-state.tgz here).
- adopt: pool_ep_a on node 1, pool_ep_b on node 2 (one class pool, pilot:
  endpoint); start = `srun --overlap -w NODE safe-proc run <tag> -- setsid ...`
  (the endpoint writes its own pid file); kill = `safe-proc kill <tag> <pid>
  --group --signal KILL` via srun on that node.
- submit: psij endpoint pool_login on the service node; the dispatcher submits
  the pilots as Slurm jobs (debug QOS, 1 node, 30-min walltime); a cycle kills the
  oldest live pilot with `scancel <its Slurm id>`.

Harness-only adaptations for Perlmutter (agreed with the master):
1. The psij "login" endpoint runs on the service node (sbatch works from compute
   nodes; keeps the login node light).  It keeps SLURM_JOB_ID (so ORBIT sees a
   compute host and loads rhapsody, which pool_loss.py waits for on every
   --endpoints entry; the laptop's standalone role loads both) and names psij
   explicitly in -p; the other SLURM_* variables are stripped.
2. Perlmutter rejects any explicit --partition ("does not match any supported
   policy"); the pool schema requires a non-empty queue, which plugin_psij writes
   as --partition.  An sbatch shim on the psij endpoint's PATH rewrites that line
   to `--qos=<queue> --constraint=cpu` (queue "debug" -> -q debug).  Account via
   SBATCH_ACCOUNT=m5290.
   Finding: the dispatcher puts the account into the job spec as `project`, but
   plugin_psij reads `account`, so a pool's account never reaches sbatch.
3. {job} in --kill-cmd is psij's own job id (a UUID; Slurm names the job
   `<uuid>.job`), not the Slurm id.  The pilot wrapper (shim) writes the pilot's
   SLURM_JOB_ID next to its pid file inside the pilot job; kill-job maps endpoint
   -> Slurm id from that file, logs the psij id next to it (ep/jobmap.txt) and
   scancels that id only.  Every pilot id (queued ones via the `<psij id>.job`
   job name) is job-added to the run's safe-proc session and job-cancelled at the
   end (none was left: the dispatcher's session teardown had ended them).

## Results (tables.md has the full per-cycle tables; results.json.gz the raw records)

adopt (job 62560682, 3 nodes debug): twin running throughout; 1580/1581 inputs
answered (the unanswered one is seq 1, the first reading at startup), 0
duplicates, 181 models, 790/790 probes, 0 tasks requeued/failed.

| cycle | killed | ->suspect s | ->lost s | rejoin s (after restart) | ans/s b/d/a | p99 s b/d/a | max gap s | answers > 2 s | models after kill |
|---|---|---|---|---|---|---|---|---|---|
| 0 | pool_ep_a | 0.77 | 10.78 | 2.69 | 1.95/1.96/2.00 | 0.55/10.54/0.86 | 1.00 | 1 (during) | 39 |
| 1 | pool_ep_b | 0.82 | 10.83 | 2.68 | 2.00/2.02/1.99 | 0.73/0.96/0.76 | 0.87 | 0 | 42 |
| 2 | pool_ep_a | 0.88 | 10.88 | 2.83 | 2.02/1.95/2.00 | 0.85/0.59/0.76 | 0.95 | 0 | 39 |

Cycle 0's during-window p99 of 10.5 s is one answer: the reading published 0.5 s
after the kill went to the dead endpoint and was answered 10.54 s later by
pool_ep_b, 0.26 s after the endpoint was declared lost (as on the laptop).  The
run's requeue counter shows 0 for it.

submit (job 62552010, service node regular; pilots debug): twin running
throughout; 1567/1568 answered (unanswered: seq 2, at startup), 0 duplicates,
190 models, 785/785 probes, 0 tasks requeued/failed; no answer above 2 s in any
window (max 1.37 s).

| cycle | killed pilot (Slurm id) | ->suspect s | ->lost s | ans/s b/d/a | p99 s b/d/a | max gap s | models after kill |
|---|---|---|---|---|---|---|---|
| 0 | dtpool_p.b91201e6db (62573516) | 0.69 | 10.70 | 1.95/1.98/2.00 | 0.49/0.76/0.80 | 1.33 | 44 |
| 1 | dtpool_p.4de2234abe (62573529) | 5.46 | 15.46 | 2.00/1.95/2.00 | 0.52/0.76/0.84 | 1.61 | 45 |
| 2 | dtpool_p.6263f2ad72 (62573675) | 4.44 | 14.44 | 2.00/1.95/2.00 | 0.56/0.83/0.96 | 1.24 | 42 |

Replacement, seconds after the kill (scancel): dispatcher submit -> Slurm submit ->
Slurm start (queue wait) -> wrapper started -> endpoint registered -> adopted:

| cycle | replacement (Slurm id) | disp. submit | Slurm submit | Slurm start | wrapper | registered | adopted | queue wait | start->registered |
|---|---|---|---|---|---|---|---|---|---|
| 0 | dtpool_p.6263f2ad72 (62573675) | 12.8 | 14.4 | 43.4 | 52.0 | 64.7 | 64.4 | 29.0 | 21 |
| 1 | dtpool_p.ecf4d21ca0 (62573874) | 17.6 | 20.1 | 53.1 | 60.8 | 69.0 | 69.0 | 33.0 | 16 |
| 2 | dtpool_p.898e826561 (62574332) | 15.0 | 16.5 | 106.5 | 109.8 | 126.5 | 126.3 | 90.0 | 20 |

("registered" is the first topology sample showing the endpoint present; the
monitor samples every 0.5 s, so it can trail "adopted" by a fraction of a second.
Slurm times are sacct's, 1 s resolution.)  The replacement time is dominated by
the debug queue wait (29-90 s); Slurm start -> registered is 16-21 s.  suspect
after an scancel is 0.7-5.5 s (Slurm's own signal/teardown timing), lost 10 s later.

no-kill (job 62561183, 3 nodes debug, 10 min, --persist full): 1197/1198 answered
(unanswered: the first reading), 0 duplicates, 149 models, 599/599 probes, 0
requeued/failed.  Per minute: 1.97-2.00 answers/s, p50 0.259-0.271 s, p99
0.31-0.55 s, 14-15 models/min (tables.md).

Startup note: in the adopt and no-kill jobs the endpoints took 27 s to 2:37 to
register at job start (imports from Lustre; the up-timeout was raised to 600 s for
the no-kill run after the adopt run's 2:37); restarts within a job took ~2.7 s.

All isolation checks (real ~/.radical/orbit newer than each run's start) are
empty; leftovers lists only the listing's own tee.  No job of this task is
queued or running.

## Node-hours (sacct, pilots included): 2.52

| job | what | nodes | elapsed | node-h |
|---|---|---|---|---|
| 62551036 | adopt smoke | 3 | 0:02:46 | 0.138 |
| 62551323, 62551515, 62551766 | submit smokes (cancelled: rhapsody role, debug QOS limit) | 1 | 0:05:58 | 0.083 |
| 62551807 | smoke pilot | 1 | 0:00:29 | 0.008 |
| 62560682 | adopt, 3 cycles | 3 | 0:19:27 | 0.973 |
| 62561183 | no-kill, 10 min | 3 | 0:12:56 | 0.647 |
| 62552010 | submit service job | 1 | 0:15:38 | 0.261 |
| 62573516, 62573529, 62573675, 62573874, 62574332 | submit pilots | 1 each | 0:24:34 | 0.410 |
| total | | | | 2.52 |

## Files

- adopt-kill/, adopt-nokill/, submit-kill/: results.json.gz, launch.txt,
  client.console.log, logs/ (broker, endpoints, pilots, client, sbatch scripts
  the shim saw), ep/ (pid/tag/count files, pilot Slurm ids and start stamps,
  jobmap.txt), dispatcher-state.tgz, leftovers.txt, isolation-check.txt;
  submit-kill/bin-shims/ (the pilot wrapper and sbatch shim; token redacted).
- pool-pm-<job>.out: batch outputs.  run_pool_pm.sh, pool_table.py: the runner
  and the table script.  tables.md: pool_table.py's output.
