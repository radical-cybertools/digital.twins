# Wire contract

What `DTClient` and the `dt` plugin exchange, and what a twin's streams
carry.  `DTClient` implements all of it; read this page to debug a call,
or to write a client of your own.  The code is
`src/radical/doppelganger/service/wire.py`, `service/plugin.py` and
`streaming_orbit.py`.  Size limits are in
[Status and limits](../overview/status-and-limits.md#sizes); this page
says where they are checked.

## Routes

The plugin's routes sit under the broker's `dt` namespace.  Bodies and
answers are JSON.

| Route | Carries |
|---|---|
| `POST register_session` | `{"sid"?, "config"?}`.  Answers `{"sid", "reattached"}`.  See [Sessions](../use/sessions.md). |
| `POST unregister_session/{sid}` | Ends the session (ORBIT's base route). |
| `POST twin_create/{sid}` | `{"twin_id", "config"?}`.  Answers the twin's state at once. |
| `GET twin_list/{sid}?offset=&limit=` | One page of twins, `{"sid", "twins", "total", "next"}`; `next` is `null` on the last page. |
| `GET twin/{sid}/{twin_id}` | One twin's entry. |
| `POST twin_close/{sid}/{twin_id}` | Stops and removes the twin. |
| `POST twin_call/{sid}/{twin_id}` | Exactly one graph verb (below). |
| `GET admin/sessions` | Every session and twin, plus the stream broker. |

## Graph verbs

Every graph verb is one `twin_call`:

```json
{"verb":    "add_task",
 "payload": "<base64 cloudpickle of {'args': [...], 'kwargs': {...}}>",
 "client":  {"python": "3.12", "cloudpickle": "3.1.1",
             "radical.doppelganger": "0.1.0"}}
```

- `verb` is one of `add_task`, `add_investigator`, `add_agent`,
  `add_input`, `add_data_join`, `add_barrier`, `add_data_split_task`,
  `start`, `stop`, `describe`, `get_inference`.  Any other is a 400.
- `payload` is `base64(cloudpickle.dumps({"args": ..., "kwargs": ...}))`
  as ASCII text: the positional and keyword arguments of the
  matching `DTClient` method after the twin id.  Dtypes, packaged
  component classes and inference inputs are arbitrary Python, so the
  whole call is pickled.
- The answer is the twin's state.  `describe` adds `graph`;
  `get_inference` adds `inference`, the result `TypedData`, encoded the
  same way.

The service unpickles a payload only after it has found the session live
and checked the version stamp: an unknown or ended session is a 404, a
session that is closing a 410, and neither payload is decoded.  The twin
is looked up after decoding: on a live session, a payload for an unknown
twin id is unpickled first and then answered with a 404.
Unpickling runs code, which is why one deployment is one trust domain (see
[Status and limits](../overview/status-and-limits.md#trust)).

Errors map to HTTP status codes, which `DTClient` raises as
`RuntimeError` with the service's message:

| Status | Meaning |
|---|---|
| 400 | Unknown verb, version skew, undecodable or malformed payload. |
| 404 | Unknown session or twin.  An unregistered session is unknown. |
| 409 | The runtime refused the verb (wrong state, bad dtypes, wrong arity), or the twin was closed during the call. |
| 410 | The session is being closed. |
| 504 | The verb timed out on the service (`get_inference`). |

## Version stamp

Shipped classes pickle the framework's base classes, dtypes and
`Package` by reference, so both sides must run the same code.  Every
`twin_call` carries the client's `version_stamp()` and the service checks
it with `check_versions()` before it decodes anything:

| Key | Value | Must match the service |
|---|---|---|
| `python` | `major.minor` of the interpreter | major and minor |
| `cloudpickle` | `cloudpickle.__version__` | major and minor |
| `radical.doppelganger` | the installed package version, `unknown` from a source tree | exactly |

- A missing key is refused: `client did not report its <key> version`.
- A mismatch is refused, naming both sides:
  `<key> version skew: client <x>, service <y>`.
- A client from before the rename sends `digitaltwin` instead of
  `radical.doppelganger`.  It is refused with a message that names the
  pre-rename package and asks for the same `radical.doppelganger` on both
  sides.
- Two source trees both report `unknown` and pass; an installed package
  against a source tree does not.

Only graph verbs are stamped.  `register_session`, `twin_create`,
`twin_list` and `twin_close` carry no pickles and are not checked.

## Payload size

- The client checks every `twin_call` payload before it sends it
  (`encode_checked`).  The check is on the base64 text, which is 4/3 of
  the pickle's size, against `MAX_PAYLOAD`: ORBIT's frame cap less a
  64 KiB margin for the JSON envelope.  An oversized call raises
  `ValueError` at the client, naming the verb and the size.
- Answers are not checked by Doppelganger.  `twin_list` and
  `admin/sessions` bound themselves to fit a frame (paging, and per-state
  counts in the admin listing).  A task's return value is bounded by the
  endpoint.
- On the ORBIT data plane, a stream publish larger than the participant's
  frame cap less 64 KiB raises `ValueError` at the publisher: ORBIT
  would otherwise drop the frame silently.

## Streams

A twin's own traffic and external channels share one transport but are
encoded differently:

| | Topic | Payload |
|---|---|---|
| twin-internal | `dt/<twin id>/dtypes/<dtype name>` followed by a NUL character | `cloudpickle.dumps` of the message, raw bytes (no base64) |
| external channel | the channel name, verbatim; it may not start with `dt/` | the message encoded with the binding's codec: `json`, `raw` or `cloudpickle` |

On the ORBIT data plane a message is one ORBIT `event` frame from the
`dt_stream` plugin namespace, with the payload bytes under the key `p`
of its data.  ORBIT matches topics exactly.  On ZMQ it is a two-part
message, topic then payload.  Delivery is at most once on both (see
[Status and limits](../overview/status-and-limits.md#streams)).
