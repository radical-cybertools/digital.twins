# Environment variables

Every environment variable Doppelganger reads, and the ORBIT variables
these docs tell you to set.  An empty string counts as unset.  A value of only whitespace does not:
`DT_STREAM_BACKEND` then raises as an unknown backend.
`test/unit/test_docs_env_vars.py` fails when `src/` names a `DT_*`
variable as a string literal that this page does not list.

## Doppelganger

| Variable | Read by | Default | Effect |
|---|---|---|---|
| `DT_STREAM_BACKEND` | the `dt` plugin, once at broker start; `PubSubConfig.resolve()`, `ChannelPublisher.open()` and `connect_stream_client()` in producers and observers | `zmq` | The data plane: `zmq` or `orbit`.  Any other value is an error.  An explicit `backend=` argument wins.  See [Choosing a data plane](../use/data-plane.md). |
| `DT_STREAM_PUB_ADDR` | the `dt` plugin's embedded ZMQ broker; `PubSubConfig.resolve()` | broker: `tcp://127.0.0.1:*` (a random port); clients: `tcp://127.0.0.1:5000` | The ZMQ broker's publish address.  An explicit argument wins.  Ignored on the `orbit` data plane. |
| `DT_STREAM_SUB_ADDR` | as `DT_STREAM_PUB_ADDR` | broker: `tcp://127.0.0.1:*`; clients: `tcp://127.0.0.1:5001` | The ZMQ broker's subscribe address. |
| `DT_ORBIT_BROKER_URL` | the `dt` plugin, once at broker start | unset: ORBIT resolves it (`RADICAL_ORBIT_BROKER_URL`) | The broker URL the plugin's sessions connect back to: their execution engines and, on the `orbit` data plane, the twins' streams. |
| `DT_DEFAULT_ENGINE` | the `dt` plugin, when a session is created | `inference` | The engine that tasks without a routing label run on, for every session that does not set `default_engine` itself.  `inference` or `learning` only.  Any other value fails every `register_session` whose config sets no `default_engine`, reattaches included, with a 400: `'default_engine' must be one of ('inference', 'learning'), got '<value>'`.  See [Session configuration](../use/service.md#session-configuration). |

Binding the ZMQ broker to anything but loopback is a trust decision: read
[Status and limits](../overview/status-and-limits.md#trust) first.

## ORBIT

ORBIT reads these; Doppelganger does not.  ORBIT's own documentation is
authoritative: [radicalorbit.readthedocs.io](https://radicalorbit.readthedocs.io/en/latest/).

| Variable | Set on | Effect |
|---|---|---|
| `RADICAL_ORBIT_BROKER_URL` | every process: broker, endpoints, clients, producers | The broker's URL.  ORBIT reads it from here or a command-line flag only.  The broker needs it too when `DT_STREAM_BACKEND=orbit`: a twin then fails to initialize with `Broker URL required` without it. |
| `RADICAL_ORBIT_RHAPSODY_BACKEND` | endpoints | The rhapsody execution backend for a session that names none, for example `concurrent`.  A Doppelganger engine always names one (`backends` in its engine config, default `['concurrent']`), so this applies to the endpoint's other clients. |
| `RADICAL_ORBIT_RHAPSODY_NOTIFY_WINDOW` | endpoints | How long the endpoint batches task notifications, in seconds.  Set `0` for in-situ inference: the default adds 250 ms to every prediction. |

[Run the twin on the service](../tutorial/service.md) sets all three.
