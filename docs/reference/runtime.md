# Runtime

`DTRuntime` builds and runs a twin in your own process; the service
runs the same class for each twin.  A component's `main_loop` receives a
`RuntimeAPI`, its view of the runtime.  [Concepts](../tutorial/concepts.md)
explains the graph these calls build.

::: radical.doppelganger.runtime.DTRuntime

::: radical.doppelganger.runtime.RuntimeAPI

::: radical.doppelganger.runtime.RuntimeState
