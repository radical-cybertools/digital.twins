"""A stream publish on a dtype the graph consumes reaches its consumers,
whoever publishes it and whenever the consumer was registered.

Before, the twin subscribed to a dtype only where a persistent component
produced it, and only if that dtype already had a consumer: a publish from
any other component, or one whose consumer came later, was dropped without
a word.
"""

import asyncio

from radical.doppelganger import (
    NULL_DTYPE,
    TRUTHY,
    DTRuntime,
    DataType,
    RuntimeState,
    TypedData,
    UtilityTask,
)

TICK = DataType("tick")
RELAYED = DataType("relayed")


class Ticker(UtilityTask):
    """Persistent source: 0, 1, 2, ... on TICK."""

    async def main_loop(self, runtime, in_data):
        value = 0
        while True:
            await runtime.stream.publish(TICK, value)
            value += 1
            await asyncio.sleep(0.02)


class Relay(UtilityTask):
    """Not persistent: republishes each TICK on RELAYED through the stream."""

    async def main_loop(self, runtime, in_data):
        await runtime.stream.publish(RELAYED, in_data.data)


class Echo(UtilityTask):
    """Not persistent: republishes its own input dtype -- a loop."""

    async def main_loop(self, runtime, in_data):
        await runtime.stream.publish(TICK, in_data.data)


class Sink(UtilityTask):
    def __init__(self, flow, received):
        super().__init__(flow)
        self.received = received

    async def main_loop(self, runtime, in_data):
        self.received.append(in_data.data)


async def _wait_for(items, count, timeout=10.0):
    async def wait():
        while len(items) < count:
            await asyncio.sleep(0.02)

    await asyncio.wait_for(wait(), timeout)


async def test_a_component_publish_reaches_its_consumer(stream_clients, no_task_leaks):
    received: list = []

    runtime = DTRuntime(None, await stream_clients("delivery-relay"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(Relay(None), TICK, NULL_DTYPE)
    runtime.add_task(Sink(None, received), RELAYED, NULL_DTYPE)
    runtime.start()

    try:
        await _wait_for(received, 5)
        assert received[:5] == sorted(received[:5])
    finally:
        await runtime.stop()


async def test_a_consumer_added_while_running_receives(stream_clients, no_task_leaks):
    received: list = []

    runtime = DTRuntime(None, await stream_clients("delivery-late"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.start()

    try:
        await asyncio.sleep(0.2)  # the producer runs with no consumer yet
        runtime.add_task(Sink(None, received), TICK, NULL_DTYPE)
        await _wait_for(received, 5)
    finally:
        await runtime.stop()


async def test_publishing_on_the_own_input_dtype_fails_the_twin(stream_clients,
                                                                no_task_leaks):
    runtime = DTRuntime(None, await stream_clients("delivery-echo"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(Echo(None), TICK, NULL_DTYPE)
    runtime.start()

    try:
        async def failed():
            while runtime.state is not RuntimeState.FAILED:
                await asyncio.sleep(0.02)

        await asyncio.wait_for(failed(), 10.0)
        assert "would receive its own message" in runtime.last_error
    finally:
        await runtime.stop()


class DoubleTalk(UtilityTask):
    """Not persistent: returns RELAYED and also publishes RELAYED."""

    async def main_loop(self, runtime, in_data):
        await runtime.stream.publish(RELAYED, in_data.data)
        return TypedData(RELAYED, in_data.data)


async def test_publishing_on_the_own_output_dtype_fails_the_twin(stream_clients,
                                                                 no_task_leaks):
    runtime = DTRuntime(None, await stream_clients("delivery-double"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(DoubleTalk(None), TICK, RELAYED)
    runtime.add_task(Sink(None, []), RELAYED, NULL_DTYPE)
    runtime.start()

    try:
        async def failed():
            while runtime.state is not RuntimeState.FAILED:
                await asyncio.sleep(0.02)

        await asyncio.wait_for(failed(), 10.0)
        assert "would arrive twice" in runtime.last_error
    finally:
        await runtime.stop()


class Notifier(UtilityTask):
    """Not persistent: declares RELAYED, returns nothing, publishes RELAYED
    for outside watchers.  Nothing in the graph consumes RELAYED."""

    def __init__(self, flow, done):
        super().__init__(flow)
        self.done = done

    async def main_loop(self, runtime, in_data):
        await runtime.stream.publish(RELAYED, in_data.data)
        self.done.append(in_data.data)


async def test_publishing_an_unconsumed_output_dtype_is_fine(stream_clients,
                                                             no_task_leaks):
    done: list = []

    runtime = DTRuntime(None, await stream_clients("delivery-notify"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(Notifier(None, done), TICK, RELAYED)
    runtime.start()

    try:
        await _wait_for(done, 5)
        assert runtime.state is RuntimeState.RUNNING
    finally:
        await runtime.stop()


class Configure(UtilityTask):
    """Sets an attribute through runtime.stream, as a component might."""

    def __init__(self, flow, seen):
        super().__init__(flow)
        self.seen = seen

    async def main_loop(self, runtime, in_data):
        def handler(error):
            pass

        runtime.stream.on_error = handler
        self.seen.append((runtime.stream.client.on_error is handler,
                          runtime.stream is runtime.stream))


async def test_the_component_stream_passes_attributes_through(stream_clients):
    seen: list = []

    client = await stream_clients("delivery-attrs")
    saved = client.on_error
    runtime = DTRuntime(None, client)
    runtime.add_task(Configure(None, seen), TRUTHY, NULL_DTYPE)
    runtime.start()

    try:
        await _wait_for(seen, 1)
        assert seen == [(True, True)]
    finally:
        client.on_error = saved
        await runtime.stop()
