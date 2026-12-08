# L1: the real WindField twin across batch allocations, with warm join

R11's setup (both engines of the real WindField twin on a task-dispatcher
pool of two A100 pilots, broker and DT service on radical.3, service job on
Perlmutter), run for hours with several pilot losses, plus:

- **two-phase model activation** (the framework's loader, runtime 920be62 =
  86dae3f cherry-picked here): R12_TWO_PHASE=1, R12_WORKERS=128 (two pilots
  of 64 workers), R12_PARALLEL=8, R12_TIMEOUT=45 s;
- **warm join** (xGFabric `exp/warm-join` 3816e4c): the agent checks the pool
  every 5 s with two cheap tasks; a check that reaches a new host or a cold
  worker starts a burst of warm tasks that pre-warm that host's workers and
  load the active models; elsewhere they return at once (see
  `tasks/common/warm_join.py`; logic test `test_warm_join_logic.py`);
- ORBIT `exp/warm-join` c1a28a8 on the broker: pool detail without task
  commands (R11's monitor hit the 4 MiB frame cap after ~5 min);
- RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0 on broker, pilots and client.

Run: broker `safe-proc run l1-broker -- bash ~/dt-l1/run/broker.sh` on
radical.3 (`r3/broker.sh`, port 8013), then on Perlmutter
`l1/submit_l1.sh <sbatch args> -- <r11_client args>`.
