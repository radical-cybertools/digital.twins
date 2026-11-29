# Security

Doppelganger v1 has one trust domain per deployment.  The limits are
listed once, in [Status and limits › Trust](../overview/status-and-limits.md#trust);
this page says what they mean for an operator.

## Who can do what

The broker token is the only credential.  Whoever holds it can call
every `dt` verb, including `admin_sessions()` and closing any session,
and can run code: the service instantiates component classes that
clients ship as cloudpickle, and the endpoints run cloudpickled task
bodies.  Treat the token like shell access to the broker host and to
every endpoint, and hand it out on that basis.  There is no per-user
separation between sessions.

## What is exposed

| Port | Opened by | Protected by |
|---|---|---|
| 8000 (TLS; change with the broker's port option) | the ORBIT broker: endpoint and client connections, the HTTP gateway, the dashboard | the token, and the certificate that clients pin |
| two ports, loopback only by default | the `dt` plugin's ZMQ stream broker, unless `DT_STREAM_BACKEND=orbit` (`zmq` is the default) | nothing |

Endpoints and clients connect out to the broker and open no port for
Doppelganger.  The broker key stays on the broker host, readable only
by its owner (mode 0600).

## The data plane

Run shared deployments with `DT_STREAM_BACKEND=orbit`: the twins'
streams then travel inside the token-authenticated broker connection,
and the plugin opens no stream port at all.  `admin_sessions()` reports
`{'backend': 'orbit'}` under `stream_broker` when that is the case.

With `zmq`, anyone who can reach the stream ports can inject payloads
that run code in every subscriber, and loopback does not keep out
local users of the broker host (see
[Status and limits › Trust](../overview/status-and-limits.md#trust)).
Use `DT_STREAM_BACKEND=orbit` on a host with other users.  Binding the ports
elsewhere (`DT_STREAM_PUB_ADDR`, `DT_STREAM_SUB_ADDR`) needs a private
or firewalled network.  [Data-plane trust](../develop/design/data-plane-trust.md)
records the reasoning.

External channels bound with `add_input` decode with their codec: use
`cloudpickle` only for producers you trust as much as a token holder.
