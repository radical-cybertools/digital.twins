# Operating a service

This page is for the person who keeps a deployed service running: the
order to start it in, how to see that it is healthy, and how to clean up
after clients and lost endpoints.  Deployment itself is in
[Deploying a service](deploy.md).

## Start order

1. **The broker**, with the `dt` plugin (`deploy/run-broker.sh`).
2. **The endpoints** (`deploy/run-endpoint.sh`, or the
   [HPC](hpc-perlmutter.md) launch).  Each one logs
   `registered as '<name>'` once the broker has accepted it.
3. **The clients.**  A session builds its engines on the endpoints its
   config names when its first twin is created, so those endpoints must
   be registered by then.

Stop in the reverse order.  Stopping the broker ends every session and
twin it hosts (see
[Status and limits › Lifecycle](../overview/status-and-limits.md#lifecycle)).

## Health checks

**Sessions and twins.**  `admin_sessions()` lists every session on the
service with its engines, the endpoint behind each role, and every twin
with its state and `last_error`.  It also reports the data plane in
`stream_broker`.  Any client can call it:

```python
from radical.orbit import EndpointRuntime

rt = EndpointRuntime()
rt.start(wait=True)

dt = rt.get_plugin('broker', 'dt')      # a session of its own, with no twins
report = dt.admin_sessions()

for s in report['sessions']:
    print(s['sid'], s['owner'], s['idle'], s.get('endpoints'),
          [(t['twin_id'], t['state'], t['last_error']) for t in s.get('twins', [])])
print(report['stream_broker'])          # {'backend': 'orbit'} on a shared deployment

dt.unregister_session()                 # end the inspection session
```

A session with many twins reports counts per state instead of the full
list (`twin_states`, `twins_total`), to stay within one ORBIT frame
(*devel only*; the `install.sh` build always lists every twin).
The [Service guide](../use/service.md) documents the fields.

What to look for:

- every twin you expect is `ready` or `running`, or `stopped` on
  purpose, and none is `failed`.  A failed
  twin's `last_error` names the cause.
- `endpoints` shows the endpoint you meant for each role.  `learning:
  None` means the role is not configured and aliases `inference`.
- `stream_broker` shows `backend: orbit`.
- learner `metrics` keep moving, window by window.

**The dashboard.**  Open `https://<broker-host>:8000/broker/dt/ui?live=1`.
Visit `https://<broker-host>:8000/` first, accept the self-signed
certificate and enter the token: that sets the cookie the dashboard
needs.  Without `live=1` the page plays a bundled recording.  See
[Watching it run](../use/dashboard.md).

**The logs.**  Broker and endpoints log to stderr.
`RADICAL_ORBIT_LOG_LVL=DEBUG` raises the level.  The `dt` plugin's
messages start with `[dt]`.

## Orphan sessions

Sessions survive their clients and nothing ends them on a timer (see
[Status and limits › Lifecycle](../overview/status-and-limits.md#lifecycle)).
A client that exits without `unregister_session()` leaves its session,
its twins and its engines on the service.  To find them, list the
sessions and look at `owner`, `idle` (seconds since the last call) and
the twins' states.  To close one, reattach with its session id and end
it:

```python
dt = rt.get_plugin('broker', 'dt', sid='<sid>')
dt.unregister_session()                 # stops its twins, shuts down its engines
```

Check with the owner before you close a session whose twins are
`running`: reattaching is how its client continues later.  To remove
only some of its twins, use `twin_close(<twin_id>)` on the reattached
client instead.

## After an endpoint loss

When an endpoint goes away (a crash, a network cut, an allocation that
reached its walltime), the plugin marks every twin with an engine on
it `failed`, with `engine endpoint lost: <endpoint>` in `last_error`.
Twins on other endpoints keep running.  v1 does not heal a failed
twin; [When an endpoint disappears](../develop/design/endpoint-loss.md)
explains why.  The failed twins' state, including learned models, is
gone unless the twin saved it itself.

What else is lost depends on which engine the endpoint carried.  The
broker log says which case it is.  A service built with `install.sh`
logs `-- it must be recreated` for every loss: recreate the session in
every case there.  On `devel`:

- **`inference`, or the session's default engine.**  Every twin is bound
  to it, so all of them fail, and no new twin can start in the session.
  The log reads `[dt] session <sid> lost endpoint(s) <endpoints> -- it
  must be recreated`.  Restart the endpoint, reattach to the session
  and `unregister_session()`, then the client creates a new session and
  its twins again.
- **Any other engine** (`learning`, when it is not the default, or a
  named engine).  Only the twins placed on it fail.  The log reads
  `... -- twins placed there fail, the session stays usable`.  Close
  the failed twins with `twin_close`; new twins that do not use the lost
  engine still start.  The session refuses the lost engine from then
  on, even after the endpoint returns, so to use that role again,
  recreate the session as above.

A session config that names a dispatcher pool instead of an endpoint
survives the loss of single endpoints (see
[Service guide › Session configuration](../use/service.md#session-configuration)).

## Upgrading

Every host must run the same versions, so an upgrade is a restart of
the whole deployment: stop clients, endpoints and broker, reinstall
every host from the same pins, compare the version stamps, and start
again.  Sessions do not survive it.
