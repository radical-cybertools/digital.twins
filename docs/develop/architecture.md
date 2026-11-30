# Architecture

How the code is organised, and how it sits on the layers below.  For
what each layer does for a twin, see [The stack](../overview/stack-map.md);
for the user-facing model (data types, component kinds, persistence),
see [Concepts](../tutorial/concepts.md).  This page is about the code
behind them.

## Layering

Doppelganger is the top layer (L5) of the stack.  It owns the component
model, the twin runtime, the streams and the `dt` service.  It owns no
execution: every task a component submits goes to an AsyncFlow
`WorkflowEngine` (L3), whose Rhapsody backend (L2) runs it.  ROSE (L4)
is a library used inside one component class; there is no ROSE service.

Two facts about the layers below are easy to miss, and both shape the
code:

- **On the service, Rhapsody appears twice.**  The session's engine runs
  on Rhapsody's `OrbitExecutionBackend`, which forwards each task over
  ORBIT.  The endpoint that receives it hosts ORBIT's rhapsody plugin,
  which runs a second Rhapsody with a real backend: a thread pool,
  Dragon on HPC, or another.  A role configured with a `pool` instead
  of an endpoint goes through ORBIT's `task_dispatcher` plugin on the
  broker, whose pilots pick the executing endpoints.  Locally there is
  only one Rhapsody, the thread pool in your process.
- **ORBIT plays several roles.**  It carries tasks from the service to
  endpoints, hosts the `dt` plugin on its broker, and, with
  `DT_STREAM_BACKEND=orbit`, carries the twins' streams as well.

All of it is control traffic: messages, tasks and their results.  Bulk
data does not go through the broker; components stage it and stream a
reference (see the size limits in
[Status and limits](../overview/status-and-limits.md#sizes)).

## Package map

Everything lives under `src/radical/doppelganger/`:

| Module | Holds | Imports from below |
|---|---|---|
| `components.py` | `DataType`, `TypedData`, the component base classes, `Barrier`, join and window types | asyncflow (for type annotations) |
| `config.py` | the stream backend choice and addresses, from the environment | nothing |
| `streaming.py` | `PubSubClient`, `PubSubBackend`, the ZMQ backend and broker, `ChannelPublisher`, `PubSubConfig` | pyzmq, cloudpickle |
| `streaming_orbit.py` | `OrbitPubSubBackend`, the ORBIT data plane | radical.orbit |
| `runtime.py` | `DTRuntime`, `RuntimeAPI`, task ownership | asyncflow |
| `lru.py` | the async LRU cache behind shared subtasks | nothing |
| `learn.py` | `StreamingLearnerInvestigator` | ROSE |
| `service/` | the `dt` ORBIT plugin, its sessions, client and wire format; `service/ui/` the dashboard | radical.orbit, rhapsody |

Dependencies point one way:

```
service/  ──▶ runtime ──▶ streaming ──▶ components
   │            ▲            │
   └─▶ learn ───┘            └─▶ streaming_orbit   (only when DT_STREAM_BACKEND=orbit)
```

The core (`components`, `config`, `streaming`, `runtime`) needs neither
ORBIT nor ROSE.  `streaming_orbit` is imported only when the ORBIT
backend is selected, `learn` only with the `learn` extra, and `service`
only with the `service` extra.  The service imports `learn` optionally
and logs when it is missing.

## The runtime

`DTRuntime(flow, streamer)` executes one twin's graph.  It holds the
twin's engine (`flow`) and its namespaced stream client (`streamer`).

**The graph.**  Nodes are data types; edges are components.
`components[dtype]` lists the components registered for that input
type, each wrapped in an `_AnnotatedComponent` with its output type, its
persistence flag, its callbacks and, for an investigator, its published
model.  The other `add_*` calls fill their own tables: `inputs` for
bound channels, `barriers` per data type, and `join_components` (whose
joins are also listed in `components`, once per member type).  There is
no separate graph object or resolver.  `describe()` serialises the
components, inputs and barriers.

**Component kinds.**  `UtilityTask` (with its subclass `SplitTask`),
`ModelInvestigator` and `SciAgent` are the public kinds.  Joins are an
internal kind, `_JoinComponent`.  Each component sees its runtime
through a `RuntimeAPI`, a per-component facade for publishing models,
setting the inference or selection task, subscribing to callbacks and
reaching the stream.

**Data flow.**  Each data type that something consumes has one asyncio
queue and one consumer task (`_ensure_dtype_queue`, `_launch_consumer`).
The consumer hands each item to the first barrier on that type, if
there is one, and otherwise runs every component registered for the type
(`_dtype_consumer` → `_run_component`).  A component's answer goes onto
the queue of its output type (`_put_to_dtype_queue`), and is dropped
when nothing consumes that type.  `_run_component` then does what the
kind requires:

- a utility task runs its `main_loop` once per input;
- a persistent utility task starts its `main_loop` detached; it
  publishes rather than returns, through `runtime.stream`;
- an investigator waits for its first published model, then calls its
  inference task with the model as keyword arguments;
- an agent calls its model selection task, which names one of its
  investigators (optionally with model overrides), and runs that
  investigator's inference.

**Barriers, joins and splits.**  Barriers on a data type form a chain:
the consumer feeds the first, and `_launch_b_consumer` takes output from
the last.  A hard dtype blocks a barrier until it arrives; a soft dtype
leaves the barrier as a `WindowDataType` window.  A join registers one
`_JoinComponent` under each member type and emits `JoinedTypedData` on
the `JoinDataType` once every member has one.  A join holds one item per
member and blocks while it waits for the others, which stalls the
consumer of that member's type for every component on it.  A split task returns one
`TypedData` or `None` per declared output type, and each non-`None` part
is enqueued on its type.

**Observations and queries.**  `_run_component` takes an `observe`
flag.  Data arriving through the queues is an observation
(`observe=True`): it fires `ON_INPUT`, `ON_FILTERED_INPUT`,
`ON_FILTERED_OUTPUT` and `ON_OUTPUT` on the component and its
investigators, which is how investigators see data and learners train.
`get_inference` is a query: it calls `_run_component` with
`observe=False` and `skip_queue_out=True`, so the answer goes only to
the caller and no callback fires.

**Shared subtasks.**  An agent can register a subtask that several of
its investigators call (`register_shared_subtask`).  Calls with equal
arguments share one result, held in a per-label `LRUCache`.

**Lifecycle.**  `RuntimeState` is `ready → running → stopped | failed`.
`start()` releases the consumers; both end states are terminal.  A
failure inside the twin (an inline callback that raises, a stalled
stream reported through `streamer.on_error`) goes to `_record_error`,
which sets `failed` and runs the same teardown as `stop()`.  `fail()` is
the entry for failures the host sees from outside, such as the service
marking a twin whose endpoint was lost.

**Task ownership.**  The dashboard needs to know which twin submitted
which task.  The runtime stamps context variables (`_OWNER`,
`_COMPONENT`) when a component runs; asyncio copies them into every task
created below, and `hook_engine` wraps the engine's task registration to
record each uid against the stamped twin, in a ring of `TASK_UID_RING`
entries.  [Dashboard internals](design/dashboard.md) explains how the
dashboard uses it.

## Streaming

Two layers, split on purpose: the DT layer never imports a transport.

- **`PubSubClient`** is the DT-facing view.  It turns data types into
  topics, `dt/<namespace>/dtypes/<label>`, and feeds the runtime's
  queues.  The namespace is the twin's id, so twins on a shared broker
  with the same dtype labels stay apart; that is also why each twin has
  its own client.
- **`PubSubBackend`** is the transport seam: `connect`, `publish`,
  `subscribe`, `unsubscribe`, `close`, and one receive loop per
  backend.  Two implementations exist: `ZMQ_PS_Client`, talking to the
  framework's own XSUB/XPUB broker (`ZMQ_Broker`, run as a subprocess
  by `ZMQ_BrokerProcess`), and `OrbitPubSubBackend`, which sends ORBIT
  event frames under the fixed plugin name `dt_stream`.

`config.stream_backend()` picks the backend from `DT_STREAM_BACKEND`
(`zmq` by default, or `orbit`) and fails on an unknown name rather than
falling back.  [Choosing a data plane](../use/data-plane.md) says when to
use which, and [Data-plane trust](design/data-plane-trust.md) why both
exist.

**Publishing, dtype topics and channels.**  `RuntimeAPI.stream` is a
`ComponentStream`: a component's publish goes to the twin's dtype topic,
for outside watchers, and on a dtype the graph consumes it is also
delivered to the consumers in-process, conflated per dtype.  The twin
does not subscribe to its own dtype topics, so a topic carries a twin's
traffic out, encoded with cloudpickle, never back in.  A
*channel* is external: a name used verbatim on the wire, outside the
`dt/` prefix, which any number of twins can bind with `add_input`.  The
producers on a channel are not twin components; they publish with
`ChannelPublisher`, and the channel's codec (`json`, `raw` or
`cloudpickle`) decodes their payloads.

**Shipping a stream.**  A live `PubSubClient` owns sockets and cannot
travel.  Code that runs in another process gets a `PubSubConfig`, plain
data naming the backend and its addresses, and opens its own client with
`connect()`.

## The service

`service/` is an ORBIT plugin named `dt`, found through the
`radical.orbit.plugins` entry point in `pyproject.toml` and normally
hosted on the broker (`--plugins default,dt`).

| Module | Holds |
|---|---|
| `plugin.py` | `PluginDT`: the HTTP routes, the session policy, the embedded ZMQ stream broker, endpoint-loss detection, the dashboard routes |
| `session.py` | `DTSession`: one client's session, its engines and its twins; `TwinInstance`: one twin |
| `client.py` | `DTClient`: the synchronous client, shaped like the local `DTRuntime` API with a twin id in front |
| `wire.py` | the wire format: `Package`, cloudpickle-in-base64 encoding, the size check and the version stamp |
| `ui/` | the dashboard page and its scripts, served by the plugin |

**Routes.**  `register_session`, `twin_create`, `twin_list`,
`twin/{sid}/{twin_id}` (one twin's state), `twin_close`, `twin_call` and
`admin/sessions`, plus `unregister_session` from ORBIT's plugin base and
the dashboard under `ui`.  `twin_call` carries exactly one graph verb (the `VERBS`
tuple in `session.py`), so the client's `add_task`, `start` or
`get_inference` is one call each.  Every call is short except
`get_inference`.  The plugin sends no notifications of its
own: clients poll `twin_list` or `twin`.

**Sessions.**  The plugin forces every session `persistent` and treats
the session id as a bearer capability, so a client that reconnects
reattaches by id.  A session hosts many twins.  It owns one AsyncFlow
engine, built on first need, with one `OrbitExecutionBackend` per
configured role: `inference`, `learning`, or a named site.  Tasks are
routed by their backend label; unlabelled tasks go to the default role.
[Use the service › Session configuration](../use/service.md#session-configuration)
documents the configuration.

**Twins.**  A `TwinInstance` is one `DTRuntime` plus its stream client
and a state machine that starts in `initializing` and hands over to the
runtime's own states once the twin is `ready`.  `twin_create` returns at
once; the engine build and stream connection run in the background.

**Shipping components.**  The client sends classes, not instances:
`DTClient.package(cls, *args, **kwargs)` wraps a class and its
constructor arguments in a `Package`.  Classes pickle by reference, so a
component defined outside an installed package (in a script's own
directory, say) must be registered with `register_user_modules([module])`
to travel by value.  The service instantiates it with the
session's engine as `flow`, and adds `learn_backend` when the class is a
`StreamingLearnerInvestigator`.  Everything on the wire is cloudpickled,
so client and service must agree on versions: `wire.version_stamp()`
rides on every call and the service refuses a mismatch.  A `Barrier`
holds live asyncio state and cannot be pickled usefully, so `add_barrier`
ships its spec and the service builds its own.

**Streams on the service.**  With `zmq`, the plugin runs one embedded
stream broker for all sessions, supervised and respawned on the same
ports.  With `orbit`, it runs none: the twins of a session share one
ORBIT participant (`streaming_orbit.open_shared_participant`), unless
the session config sets `shared_stream: false`, which gives each twin
its own.

**Endpoint loss.**  The plugin watches the ORBIT topology.  When an
endpoint behind an engine disappears, every twin bound to that engine
goes `failed`, and the session refuses that engine afterwards.  A
pool-backed role opts out: it is recorded as `pool:<name>`, not as an
endpoint, and losing one of the pool's endpoints requeues its tasks in
the dispatcher instead of failing the twin.  See
[When an endpoint disappears](design/endpoint-loss.md).

**The dashboard.**  `service/ui/` holds a static page and its scripts,
shipped as package data.  The plugin serves them under `{namespace}/ui`,
and the ORBIT Explorer loads `dt_explorer.js` as the plugin's UI module.
The page polls `admin/sessions` once a second and follows the ORBIT
gateway's SSE feed (`/events`, authorised once through `/auth`) for task status and,
under the ORBIT data plane, stream traffic; it does not call
`twin_list`.  For using it see
[Watching it run](../use/dashboard.md); for how it derives what it draws,
[Dashboard internals](design/dashboard.md).

## Learning: `learn.py`

`StreamingLearnerInvestigator` is a `ModelInvestigator` that runs a ROSE
`StreamingActiveLearner` for its lifetime.  It feeds the learner from
`ON_INPUT`, publishes a bootstrap model up front, and publishes every
model the learner produces with `publish_new_model`.  The subclass
provides ROSE's three task slots (`training`, `active_learn`,
`criterion`) and the inference task.

The class is also the marker for role placement.  Its learner tasks
carry the `learn_backend` label, which on the service is the session's
`learning` role, typically on HPC; inference stays on the default role.
Locally the caller passes the label or nothing, and everything runs on
one backend.  The learner's per-window metrics are collected by
`DTRuntime.metrics()` and carried in `twin_list` as a bounded history the
dashboard draws.

[Train it online](../tutorial/learning.md) shows how to write one.
