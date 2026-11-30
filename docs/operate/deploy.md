# Deploying a service

A Doppelganger service has three kinds of host: one broker host, one or
more endpoints and any number of clients.  This page covers deploying
them on separate machines.  For a single machine, follow
[Run the twin on the service](../tutorial/service.md) first; it uses
the same parts.

!!! warning "Until the release, `deploy/install.sh` deploys the old package"
    `deploy/install.sh` on `devel` installs the package under its
    pre-rename name, `digitaltwin`, at the commit its `REF` line pins.
    That commit predates the rename and the current `devel`.  A
    service built with the script refuses a client installed as
    `radical.doppelganger`, and the other way round (see
    [Troubleshooting](troubleshooting.md#version-skew)).  Build every
    host the same way: all from `install.sh`, or all from the commands
    on [Install](../tutorial/install.md).  The script moves to the new
    name with the first release.

    The `install.sh` build also lacks features of the current `devel`
    that these pages describe: `DT_DEFAULT_ENGINE`, named engines
    (and with them the `engine '<name>' is not configured` error), the
    non-fatal loss of a secondary engine (every endpoint loss there
    requires a new session), and the compact `admin_sessions()` listing
    for many twins.  The pages mark these *devel only*.

## The hosts

| Host | Runs | Credentials in `~/.radical/orbit/` | Listens on |
|---|---|---|---|
| broker | `radical-orbit-broker.py --plugins default,dt`; twins and their persistent components live here | `broker_cert.pem`, `broker_key.pem` (mode 0600), `broker.token` | port 8000 (TLS), all interfaces by default |
| endpoint | `radical-orbit-endpoint.py -n <name>`; runs the twins' tasks | `broker_cert.pem`, `broker.token` | nothing; it connects out to the broker |
| client | your code, with a `DTClient` | `broker_cert.pem`, `broker.token` | nothing |

The broker is the only host that must be reachable from the others.
Every host runs the same versions: the same `radical.doppelganger` (or
`digitaltwin`) commit, Python minor and cloudpickle minor.  The service
checks the versions on every call and refuses a mismatch, but it does
not see commits, so install every host from the same commit (see
[Status and limits › Versions](../overview/status-and-limits.md#versions)).

## Install: `deploy/install.sh`

```sh
./deploy/install.sh <broker|endpoint|client> [venv-dir]    # venv default: ./ve.demo
```

The role is informational: every role gets the same install.  The
script

1. creates the venv with `python3.12`, or with `$DT_PYTHON` if set.  Use
   the same value on every host.
2. installs the pinned dependencies first (asyncflow, rhapsody, ORBIT,
   ROSE; see [Compatibility](compatibility.md)), so that resolving the
   package's requirements cannot reach for the wrong PyPI variants.
3. installs `digitaltwin[service,learn]` from the pinned `REF` commit,
   and `pygments` for the demo driver.
4. checks that the right packages were installed: rhapsody's ORBIT
   backend, ORBIT's SSE fix, and the real ROSE.
5. prints the version stamp.  Compare it across hosts: it must be
   identical.

It does not create credentials.  An endpoint that runs Dragon needs
more; see [HPC: Perlmutter](hpc-perlmutter.md).

To build hosts with the renamed package instead, run the commands on
[Install](../tutorial/install.md) on every host.  Replace `@devel` with
one commit id so that hosts installed on different days match.  Then
check the stamp on each host:

```sh
python -c "from radical.doppelganger.service.wire import version_stamp; print(version_stamp())"
```

## Credentials and the broker URL

ORBIT's [getting-started guide](https://radicalorbit.readthedocs.io/en/latest/getting_started/)
covers the certificate and the token in full;
[Run the twin on the service](../tutorial/service.md#1-certificate-and-token-once)
has the minimal commands.  For a deployment:

- Generate the pair and the token once, on the broker host.  Copy
  `broker_cert.pem` and `broker.token` to every endpoint and client.
  The key never leaves the broker host.
- Clients and endpoints pin the broker's certificate: it is their only
  trust root, and its host name is not checked.  A self-signed
  certificate therefore works for a broker on any host.  Pin the
  broker's certificate, not one a host generated for itself.  Point
  `RADICAL_ORBIT_BROKER_CERT` at it if it is not at the default path.
- Every process takes the broker URL from `RADICAL_ORBIT_BROKER_URL` or
  from a command-line flag.  There is no file for it.
- The broker needs the variable too, pointing at itself
  (`wss://localhost:8000`).  The `dt` plugin builds its engines and its
  `orbit` data plane from it, and without it twins fail with
  `Broker URL required`.

## Start the broker: `deploy/run-broker.sh`

```sh
./deploy/run-broker.sh [venv-dir]
./deploy/run-broker.sh <venv-dir> [broker args...]
```

The script sets two variables, unless they are already set, and then
runs `radical-orbit-broker.py --plugins default,dt` from the venv
(`./ve.demo` by default).  Arguments after the venv directory go to the
broker, so passing them requires naming the venv:

| Variable | Set to | Why |
|---|---|---|
| `RADICAL_ORBIT_BROKER_URL` | `wss://localhost:8000` | the plugin connects back to its own broker |
| `DT_STREAM_BACKEND` | `orbit` | the twins' streams travel inside the token-authenticated ORBIT connection |

Use `DT_STREAM_BACKEND=orbit` for anything shared.  The default, `zmq`,
opens unauthenticated ports (see [Security](security.md) and
[Choosing a data plane](../use/data-plane.md)).  The dashboard also
draws stream traffic only with `orbit`.

Other variables the broker reads:

| Variable | Effect |
|---|---|
| `DT_DEFAULT_ENGINE` | *devel only.*  The engine role for tasks without a role label, for the whole deployment (see [Service guide › Session configuration](../use/service.md#session-configuration)) |
| `DT_ORBIT_BROKER_URL` | the broker URL the session engines and the `orbit` data plane use, if it must differ from `RADICAL_ORBIT_BROKER_URL` |
| `DT_STREAM_PUB_ADDR`, `DT_STREAM_SUB_ADDR` | bind addresses of the `zmq` data plane; loopback unless set |

## Start an endpoint: `deploy/run-endpoint.sh`

```sh
./deploy/run-endpoint.sh <name> <broker-host> [venv-dir]
```

The script runs `radical-orbit-endpoint.py -n <name>` with:

| Variable | Set to | Why |
|---|---|---|
| `RADICAL_ORBIT_BROKER_URL` | `wss://<broker-host>:8000` | where to connect |
| `RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW` | `0` unless set | the default batches task notifications and adds 250 ms per task round trip |
| `RADICAL_ORBIT_RHAPSODY_BACKEND` | `concurrent` unless set | the endpoint's backend for clients that name none |
| `DT_ENDPOINT_TAG` | `<name>` | lets a task body report where it ran; only the demo components read it |

A Doppelganger session always names its backends, `concurrent` unless
the session config says otherwise.  The endpoint's
`RADICAL_ORBIT_RHAPSODY_BACKEND` therefore does not choose the backend
for twins.

The endpoint name is what a session config's `endpoint_name` refers to.
Use one name per endpoint process.

## Clients

A client needs the stack installed the same way as the service, the
certificate and token, and `RADICAL_ORBIT_BROKER_URL=wss://<broker-host>:8000`.
External producers and subscribers that join a twin's streams also need
`DT_STREAM_BACKEND=orbit`, or `backend='orbit'` in
`connect_stream_client`.

Next: [Operating a service](runbook.md).
