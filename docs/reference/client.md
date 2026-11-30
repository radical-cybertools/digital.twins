# Client API

`DTClient` is what `rt.get_plugin('broker', 'dt', ...)` returns.  The
[Service guide](../use/service.md) shows how its calls fit together and
[Sessions](../use/sessions.md) covers reattaching and cleanup.  `sid`,
`unregister_session` and `close` come from ORBIT's
[`PluginClient`][radical.orbit.client.PluginClient].

::: radical.doppelganger.service.client.DTClient
    options:
      show_if_no_docstring: true
