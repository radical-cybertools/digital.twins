# HPC: an endpoint on Perlmutter

A twin's tasks can run on an HPC machine: start an ORBIT endpoint inside
an allocation, and name it in the session config.  This page covers
NERSC Perlmutter with Dragon, the configuration the project has run.

Launching a Dragon endpoint on Perlmutter is ORBIT's business, and its
traps are not specific to Doppelganger: the Python 3.12.0 bug, the
`dragon` launcher, `PATH` and `SLURM_EXPORT_ENV`, Dragon's logging
deadlock and the scratch filesystem.  They are in ORBIT's
[machine guide](https://radicalorbit.readthedocs.io/en/latest/machine_guide/).
Read it first.  This page holds only what Doppelganger adds.

## The endpoint venv

The endpoint runs the same stack as the broker and the clients (see
[Deploying a service](deploy.md) and [Compatibility](compatibility.md)),
plus:

- **rhapsody's `dragon` extra**, which installs `dragonhpc`.
  `deploy/install.sh` does not add it.
- **Python 3.12.1 or newer, on the minor every other host uses.**
  `install.sh` uses `python3.12` by default; check that it is not
  3.12.0 before you build.
- **Whatever the task bodies import.**  A task body is cloudpickled on
  the broker and unpickled on the endpoint, so its imports (for example
  scikit-learn) must be installed there.  Persistent components and
  constructors run on the broker host, so their imports belong there.

## Both engine roles

A session has two engine roles: `inference` runs the twins' components,
and `learning` runs the training tasks of a
`StreamingLearnerInvestigator` (see
[Service guide › Session configuration](../use/service.md#session-configuration)).
Each role names an endpoint and the rhapsody backends to use on it.
Both roles can point at the same endpoint, at different endpoints, or
one at a laptop and one at Perlmutter.

The session config chooses the backend, not the endpoint: a role
without `backends` gets `concurrent`, even on an endpoint started with
`RADICAL_ORBIT_RHAPSODY_BACKEND` set to a Dragon backend.  To run a
role on Dragon, name the Dragon backend in the role's `backends`.  The
names depend on the rhapsody version; list the ones the endpoint's
rhapsody registers with:

```sh
<venv>/bin/python -c "import rhapsody; print(sorted(n for n, ok in rhapsody.discover_backends().items() if ok))"
```

With `<dragon-backend>` for that name:

```python
SESSION_CONFIG = {
    'engines': {
        'inference': {'endpoint_name': 'hpc', 'backends': ['<dragon-backend>']},
        'learning':  {'endpoint_name': 'hpc', 'backends': ['concurrent']},
    },
}
```

This is the configuration the `dt-complete` use case in
[radical-collaboration/amsc](https://github.com/radical-collaboration/amsc)
ran with: inference on Dragon and the learner on `concurrent`, both on
one Perlmutter endpoint.

## The learning endpoint on HPC

The common split keeps inference near the data and moves training to
the allocation:

```python
SESSION_CONFIG = {
    'engines': {
        'inference': {'endpoint_name': '<local-endpoint>', 'backends': ['concurrent']},
        'learning':  {'endpoint_name': 'hpc', 'backends': ['<dragon-backend>']},
    },
}
```

Things to know about it:

- The learner's model crosses the wire every training window (see
  [Status and limits › Sizes](../overview/status-and-limits.md#sizes)).
  Keep it small, and write large artifacts to `$SCRATCH` from the task
  rather than returning them.
- Engines are built when the session's first twin is created.  A Dragon
  backend takes much longer to come up than `concurrent`;
  `create_twin` waits up to 300 s for `ready`.
- Under Dragon, task code that starts its own process pools fails (see
  the machine guide).  With scikit-learn or joblib, keep `n_jobs=1`.
- The allocation ends at its walltime and the endpoint with it.  Twins
  bound to it then fail, and the session must be recreated (see
  [Operating a service › After an endpoint loss](runbook.md#after-an-endpoint-loss)).
  Size the allocation for the twin's lifetime.

## Starting it

On a login node, build the venv and copy the broker's certificate and
token.  Then, inside an allocation:

```sh
salloc -N 1 -C cpu -q interactive -t 02:00:00 -A <account>
export RADICAL_ORBIT_BROKER_URL=wss://<broker-host>:8000
export RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0
export PATH=<venv>/bin:$PATH
export SLURM_EXPORT_ENV=ALL
<venv>/bin/dragon <venv>/bin/radical-orbit-endpoint.py -n hpc
```

This launches `dragon` by hand, which is what the pinned radical.orbit
0.7.0 needs: its `radical-orbit-endpoint-wrapper.sh` carries paths
fixed when the package was built, so it can point at a venv that does
not exist on the machine.  From ORBIT 0.8.0 (at the time of writing
from source only, on `devel`) the wrapper resolves its venv at run time,
and `<venv>/bin/radical-orbit-endpoint-wrapper.sh -n hpc` replaces the
last three lines.  The machine guide explains both, and how to stop the
endpoint cleanly on each.  When the endpoint logs
`registered as 'hpc'`, sessions can use it.  The tested deployment
connected from the compute node to the broker directly; if compute
nodes cannot reach your broker, the machine guide describes ORBIT's
tunnel modes.

`use-cases/dt-complete/deploy/` in the amsc repository has the scripts
for the whole three-tier setup (broker host, Perlmutter endpoint,
client) and the constraints they encode.  They build every host with
`deploy/install.sh`, so they deploy the pre-rename package (see
[Deploying a service](deploy.md)).
