# Troubleshooting

Symptoms are grouped by where they show up.  Error text is quoted as
the code produces it; `<...>` marks the parts that vary.

## Connecting

| Symptom | Cause | Fix |
|---|---|---|
| `Broker URL required (no CLI arg, $RADICAL_ORBIT_BROKER_URL unset)` when a client or endpoint starts | no broker URL; ORBIT has no file for it | `export RADICAL_ORBIT_BROKER_URL=wss://<broker-host>:8000`, or pass the URL flag |
| `twin <id> failed to initialize: Broker URL required (...)` | the **broker** was started without `RADICAL_ORBIT_BROKER_URL`; the `dt` plugin needs its own URL for the engines and the `orbit` data plane | restart the broker with the variable set; `deploy/run-broker.sh` sets it |
| `TLS verification failed for <url> (pinned cert: <path>): ...` | the pinned certificate is not the broker's, typically one the host generated for itself | copy `broker_cert.pem` from the broker host, or point `RADICAL_ORBIT_BROKER_CERT` at it |
| `registration rejected by broker at <url>: invalid credential ...` | the token differs from the broker's | copy `broker.token` from the broker host |
| the dashboard gets 401, or shows no live data | the token cookie is missing: the page was opened before the broker's own page | open `https://<broker-host>:8000/`, accept the certificate, enter the token, then reload the dashboard |
| the dashboard shows twin cards but no stream pulses | the broker runs without `DT_STREAM_BACKEND=orbit` (`zmq` is the default), and the dashboard cannot see `zmq` streams; or an ORBIT without the SSE bytes fix (radical.orbit#113) | run the broker with `DT_STREAM_BACKEND=orbit`; install the pinned ORBIT |

## Version skew

The service compares the client's version stamp on every call (see
[Status and limits › Versions](../overview/status-and-limits.md#versions)).

| Symptom | Cause | Fix |
|---|---|---|
| `` client runs the pre-rename package `digitaltwin` <version>, service runs radical.doppelganger <version> -- install the same radical.doppelganger on both sides `` | the client was built with `deploy/install.sh` or an old checkout, the service with the renamed package | build both from the same install (see [Deploying a service](deploy.md)) |
| `client did not report its digitaltwin version` | a renamed client is talking to a service that still runs `digitaltwin`, for example one built with `deploy/install.sh` | the same |
| `<python, cloudpickle or radical.doppelganger> version skew: client <x>, service <y> -- cloudpickled payloads are not portable across those` | a different Python or cloudpickle minor on client and service, for example a 3.13 development venv against a 3.12 service, or a different `radical.doppelganger` version | rebuild the client venv with the service's Python minor and pins |
| a confusing unpickle error, an `AttributeError` or a missing name inside the service, with no skew error | hosts on different commits of the package, which the check does not see (see [Status and limits › Versions](../overview/status-and-limits.md#versions)) | install every host from the same commit |

## Twins and tasks

| Symptom | Cause | Fix |
|---|---|---|
| twin fails with `No module named 'opentelemetry'` | the endpoint's rhapsody was installed without its `[telemetry]` extra | install the pinned rhapsody (see [Compatibility](compatibility.md)) into the endpoint venv |
| the learner fails on `import rose.al` | PyPI's `rose`, an unrelated package, is installed | install ROSE from the pinned commit |
| the `dt` plugin fails to load with `No module named 'rhapsody.backends.execution.orbit'` | PyPI's `rhapsody-py` 0.4.0 on the broker host | install the pinned rhapsody |
| every in-situ prediction takes about 250 ms longer than it should | the endpoint batches task notifications | start the endpoint with `RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW=0`; `deploy/run-endpoint.sh` does |
| `last_error` is `engine endpoint lost: <endpoint>` | the endpoint behind one of the twin's engines went away | see [Operating a service › After an endpoint loss](runbook.md#after-an-endpoint-loss) |
| a new twin fails with `engine '<name>' endpoint was lost (<endpoint>); recreate the session` | the session lost that engine earlier and refuses it | `unregister_session()` and create a new session |
| a graph verb fails with `engine '<name>' is not configured for session <sid> (configured: ...)` (devel only) | a component was placed on an engine the session config does not name | add the engine to the session config, or place the component elsewhere |
| `create_twin` times out with the twin still `initializing` | the engine's endpoint is not registered, or its backend does not come up (Dragon on HPC: see [HPC: Perlmutter](hpc-perlmutter.md)) | check the endpoint's log for `registered as '<name>'` and the session's `endpoints` in `admin_sessions()` |
| a task fails with `return_value too large` | a task returned more than the endpoint accepts | see [Status and limits › Sizes](../overview/status-and-limits.md#sizes) |
| `<what> is <n> MiB encoded, over the <m> MiB the ORBIT frame cap leaves for it ...` | a shipped component, argument or payload exceeds the frame cap | the same |
| a Dragon endpoint hangs, or the job runs to its walltime without registering | a Dragon launch problem | ORBIT's [machine guide](https://radicalorbit.readthedocs.io/en/latest/machine_guide/) |

## The broker

| Symptom | Cause | Fix |
|---|---|---|
| the `dt` plugin fails to load with `unknown stream backend '<name>'; expected one of zmq, orbit` | a typo in `DT_STREAM_BACKEND` | fix the value; the service does not fall back on purpose |
| sessions and engines pile up on the service | clients exit without `unregister_session()` | see [Operating a service › Orphan sessions](runbook.md#orphan-sessions) |
