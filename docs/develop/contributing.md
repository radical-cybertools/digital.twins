# Contributing

How to set up a development environment, run the tests, build these
docs, and get a change merged.

## Set up

Work from a clone of the `devel` branch in its own virtual environment.
Install the pinned dependency stack first, exactly as
[Install › Until the stack is released](../tutorial/install.md#until-the-stack-is-released)
shows, then install the checkout itself with all extras:

```sh
git clone -b devel https://github.com/radical-cybertools/digital.twins
cd digital.twins
# python3.12 -m venv ve && . ve/bin/activate, then the dependency pins
# from the Install page (skip its last line, which installs devel from git)
pip install ".[test,service,learn]" pytest-timeout
```

Install with `pip install .`, not `pip install -e .`.  The package uses a
`src/` layout, so the tests import the **installed** package, not the
working tree.  The one exception: the integration suite starts its
broker and endpoints with `src/` first on `PYTHONPATH`, so those run the
working tree while the test process runs the installed copy.  Reinstall
after every change, or the tests run old code, or a mix of old and new:

```sh
pip install ".[test,service,learn]"
```

`tox.ini` exists but installs only the `test` extra with plain PyPI
resolution, which does not give the pinned stack.  Use the virtual
environment above.

## Tests

| Suite | Command | Needs |
|---|---|---|
| unit | `pytest test/unit` | nothing: fixtures start an embedded ZMQ stream broker on a random loopback port |
| integration | `pytest test/integration` | an ORBIT certificate, key and token in `~/.radical/orbit/` |
| API | `pytest test/api_test` | nothing; a stream broker is started per test |

`pytest` alone runs the unit and integration suites (`testpaths` in
`pyproject.toml`); the API suite is always named explicitly.

**Unit** tests are self-contained.  They include
`test/unit/test_examples.py`, which runs the documented examples in
`examples/` locally.

**Integration** tests start a live stack on loopback
(`test/integration/conftest.py`): an ORBIT broker hosting the `dt`
plugin on port 8031, endpoints for the inference and learning roles, and
a second broker on port 8032 whose `dt` plugin uses the ORBIT data plane.
They include `test/integration/test_service_examples.py`, which runs the
service example against that stack.  The broker needs
`broker_cert.pem`, `broker_key.pem` and `broker.token` in
`~/.radical/orbit/`; the
[service tutorial](../tutorial/service.md#1-certificate-and-token-once)
shows how to make them.  Without them, or with a port taken, the suite
skips itself.  `DT_TEST_BROKER_PORT` moves the ports, and broker and
endpoint logs go to `$DT_TEST_LOG_DIR/dt-integration-logs` (default
`/tmp`).

**API** tests (`test/api_test/`) check the framework's promises
feature by feature: inputs, tasks, investigators, agents, barriers,
joins and splits.  `test/api_test/README.md` maps them to the demos.

## Demos

The rest of `test/` is runnable scripts, not tests; CI does not run
them:

| Path | Holds |
|---|---|
| `test/00-start-stop/` … `test/08-data-join/`, `test/10-data-split/`, `test/11-shared-sim/` | one demo per graph pattern, see [Concepts › More graph patterns](../tutorial/concepts.md#more-graph-patterns) |
| `test/09-service/`, `test/10-learner/` | twins on the service, the second with ex-situ learning |
| `test/12-dtaas-live/` | a kit for a live deployment: twin, learner, client script and an operator `RUNBOOK.md` |
| `test/demo/` | presentation demos: inference only, ex-situ learning, MNIST active learning (one and several streams), agents with several investigators or several agents |
| `test/rose_example/`, `test/rose_agent/`, `test/rose_streaming/` | ROSE learners wired into a twin by hand: in one investigator, in two under an agent, and as a streaming learner |
| `test/local_broker.py` | the standalone ZMQ stream broker the demos connect to |

Where the demos go next is noted in
[Documentation layout](docs.md).

## Documentation

[Documentation layout](docs.md#build) has the build commands and the
rules for writing pages.  One trap: `.gitignore` excludes `build/`, `lib/`, `*.png`, `*.pkl` and
`CLAUDE.md`, so a docs directory or file matching them is silently left
out of a commit.  A new image under `docs/` needs `git add -f`, or an
exception in `.gitignore`.  Check a new page builds from a clean
export, not just from your working tree.

## CI

`.github/workflows/ci.yml` runs on every pull request and on pushes to
`devel` and `main`.  It has four jobs: `unit`, `integration` (after
generating a fresh cert, key and token), `api`, each running the suite
of that name, and `docs`, the strict site build.  The workflow file is
the reference for Python versions, timeouts and flags.

The test jobs install the dependency pins inline, and those duplicate
`deploy/install.sh` (they may floor what the installer pins exactly).
When `install.sh` changes a pin, change `ci.yml` too.

## Branches and pull requests

- Branch off `devel`: `feature/<topic>` or `fix/<topic>`.
- Open the pull request against `devel`.
- Never push to `main` or `devel` directly.
- A pull request is merged after review and with CI green.
- Commit messages say why the change is made, not only what changed.
