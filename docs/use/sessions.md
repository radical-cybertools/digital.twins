# Sessions

A session holds a client's twins and the execution engines they share.
It lives on the broker, not in your process: it keeps running when the
client exits, crashes or loses the network, and nothing ends it on a
timer.  This page covers reattaching, finding sessions nobody holds any
more, and ending them.  The calls themselves are listed in the
[Service guide](service.md#client-api).

## Reattach by session id

`dt.sid` is the handle.  Keep it, then reattach from any process:

```python
dt  = rt.get_plugin('broker', 'dt', config=SESSION_CONFIG)
sid = dt.sid                       # store it somewhere durable

# later, from another process or host
dt = rt.get_plugin('broker', 'dt', sid=sid)
for twin in dt.twin_list():
    print(twin['twin_id'], twin['state'])
```

- The sid is a bearer capability.  Any client of the same broker that
  holds it can reattach; the client that created the session is not
  special.  Treat a sid like the broker token.
- The engine configuration applies when a session is created.  On a
  reattach, `config` is checked but not applied: a malformed `telemetry`
  or an invalid `default_engine` still refuses the call with a 400, and
  so does an invalid `DT_DEFAULT_ENGINE` on the broker when `config`
  sets no `default_engine` of its own.
- Twins keep running while no client is attached.  A twin that failed
  meanwhile shows `failed` and its `last_error` in `twin_list`.
- Stopping the client's `EndpointRuntime` does not end the session.
  `dt.close()` does: it unregisters the session.  Do not call it on a
  client you mean to reattach to.

!!! warning "A sid that names no live session opens a new one"
    Reattaching with a sid that was never used, or whose session was
    unregistered, does not fail: it opens a new, empty session under
    that sid, with the `config` you pass.  `DTClient` does not tell the
    two cases apart.  After a reattach, check that `twin_list()` holds
    the twins you expect.

Sessions live in the broker's memory.  Restarting the broker ends every
session and twin on it.

## Find orphaned sessions

A session whose sid nobody kept still holds its twins and its engines.
`admin_sessions()` lists every session on the service, from any client:

```python
listing = dt.admin_sessions()
for s in listing['sessions']:
    print(s['sid'], s['owner'], s['idle'], [t['state'] for t in s['twins']])
```

Each entry carries:

| Field | Meaning |
|---|---|
| `sid` | The session id. |
| `owner` | The ORBIT participant that created it.  Informational: any sid holder may reattach. |
| `lifetime` | Always `persistent`. |
| `age`, `idle` | Seconds since creation, and since the last call on the session. |
| `active` | `false` while the session is being closed. |
| `engines`, `endpoints`, `default_engine` | The engines built so far and the endpoint or pool behind each. |
| `twins` | Each twin's `twin_list` entry (see [Observing](service.md#observing)). |

With many twins, the listing would outgrow one ORBIT frame.  Past that
point each session reports `twin_states` (a count per state) and
`twins_total` instead, and `twins` is empty; page through a session's
twins with `twin_list()` after reattaching to it.

`listing['stream_broker']` describes the data plane: its backend and, on
ZMQ, its addresses.

## Close twins and sessions

| Call | Ends | Keeps |
|---|---|---|
| `dt.twin_close(twin)` | One twin: stops it, cancels its in-flight calls and removes it.  `twin_list` omits it afterwards. | The session, its engines and its other twins. |
| `dt.unregister_session()` | The session: closes every twin, then shuts down the engines and the session's stream connection. | Nothing.  The client has no session afterwards. |
| `dt.close()` | The same as `unregister_session()`, with a failure logged instead of raised. | Nothing. |

Both are idempotent: closing a closed twin answers `closed`, and
unregistering a client without a session does nothing.  The engines are
shared by a session's twins, so closing the last twin does not shut
them down: only `unregister_session` frees them.

To end an orphan, reattach with its sid and unregister:

```python
orphan = rt.get_plugin('broker', 'dt', sid=sid)
orphan.unregister_session()
```

After that the sid names no session.  Calls with it answer 404, and a
reattach with it opens a new, empty session (see the warning above).
The ids of its twins are free again.

## When an endpoint is lost

ORBIT tells the service when an endpoint is gone.  The service then fails
every twin that uses an engine on that endpoint: the twin goes `failed`
with `last_error` naming the endpoint.  The session itself stays, and
it is not healed when the endpoint comes back.

- Every twin is bound to the session's default engine (`inference`
  unless `default_engine` says otherwise), so losing its endpoint fails
  every twin.
- Losing the endpoint of `inference`, when it is not the default, fails
  the twins bound to it, those with components placed there.
- After losing the default engine or `inference`, no new twin can start.
  Unregister the session and create a new one.
- Losing the endpoint of another engine fails only the twins placed on
  it.  The session refuses that engine afterwards; twins that do not use
  it still start.
- An engine backed by a pool survives the loss of single endpoints: the
  dispatcher reruns the affected tasks.

The details are in
[Components on several sites](service.md#components-on-several-sites),
and the design and its reasons in
[When an endpoint disappears](../develop/design/endpoint-loss.md).
