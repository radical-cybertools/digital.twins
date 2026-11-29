"""A stream publish on a dtype the graph consumes reaches its consumers,
whoever publishes it and whenever the consumer was registered.  One path:
delivered in-process, and published to the stream for outside watchers;
the twin subscribes to none of its own dtype topics.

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
from radical.doppelganger.components import JoinDataType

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
    """Not persistent: republishes its own input dtype, for watchers."""

    def __init__(self, flow, seen):
        super().__init__(flow)
        self.seen = seen

    async def main_loop(self, runtime, in_data):
        self.seen.append(in_data.data)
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
        # delivered in-process: every tick arrives, from the first, in order
        assert received[:5] == [0, 1, 2, 3, 4]
        # the twin subscribes to none of its own dtype topics
        assert not runtime.streamer.subscriptions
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


async def test_republishing_the_own_input_dtype_does_not_loop(stream_clients,
                                                              no_task_leaks):
    seen: list = []

    runtime = DTRuntime(None, await stream_clients("delivery-echo"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(Echo(None, seen), TICK, NULL_DTYPE)
    runtime.start()

    try:
        await asyncio.sleep(0.5)
        # each tick once: the echo went to the stream, not back to Echo
        assert seen == list(range(len(seen))) and 5 <= len(seen) <= 40
        assert runtime.state is RuntimeState.RUNNING
    finally:
        await runtime.stop()


async def test_a_join_dtype_cannot_be_published(stream_clients, no_task_leaks):
    runtime = DTRuntime(None, await stream_clients("delivery-join"))
    join = JoinDataType([TICK, RELAYED])
    runtime.add_data_join(join)
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(JoinPublisher(None, join), TICK, NULL_DTYPE)
    runtime.start()

    try:
        async def failed():
            while runtime.state is not RuntimeState.FAILED:
                await asyncio.sleep(0.02)

        await asyncio.wait_for(failed(), 10.0)
        assert "cannot be published" in runtime.last_error
    finally:
        await runtime.stop()


class JoinPublisher(UtilityTask):
    def __init__(self, flow, join):
        super().__init__(flow)
        self.join = join

    async def main_loop(self, runtime, in_data):
        await runtime.stream.publish(self.join, in_data.data)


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

        try:
            runtime.stream.on_error = handler
            refused = False
        except AttributeError:
            refused = True
        self.seen.append((refused, runtime.stream.client.on_error is not handler,
                          runtime.stream is runtime.stream))


async def test_the_component_stream_refuses_attribute_writes(stream_clients):
    seen: list = []

    client = await stream_clients("delivery-attrs")
    saved = client.on_error
    runtime = DTRuntime(None, client)
    runtime.add_task(Configure(None, seen), TRUTHY, NULL_DTYPE)
    runtime.start()

    try:
        await _wait_for(seen, 1)
        assert seen == [(True, True, True)]
    finally:
        client.on_error = saved
        await runtime.stop()


class Burst(UtilityTask):
    """Persistent: publishes 3000 values at once on TICK."""

    async def main_loop(self, runtime, in_data):
        for value in range(3000):
            await runtime.stream.publish(TICK, value)


class Slow(UtilityTask):
    def __init__(self, flow, received):
        super().__init__(flow)
        self.received = received

    async def main_loop(self, runtime, in_data):
        self.received.append(in_data.data)
        await asyncio.sleep(0.01)


async def test_a_fast_producer_is_conflated(stream_clients, no_task_leaks,
                                            monkeypatch):
    import radical.doppelganger.runtime as rt
    monkeypatch.setattr(rt, "PUBLISH_QUEUE_SIZE", 100)
    received: list = []

    runtime = DTRuntime(None, await stream_clients("delivery-burst"))
    runtime.add_task(Burst(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(Slow(None, received), TICK, NULL_DTYPE)
    runtime.start()

    try:
        await _wait_for(received, 50)
        # bounded, oldest dropped: the queue never holds more than the bound
        assert runtime.dtype_queues[TICK].qsize() <= 100
        assert runtime.publish_dropped[TICK] > 0
    finally:
        await runtime.stop()


class Closer(UtilityTask):
    def __init__(self, flow, seen):
        super().__init__(flow)
        self.seen = seen

    async def main_loop(self, runtime, in_data):
        try:
            await runtime.stream.close()
            self.seen.append("closed")
        except AttributeError:
            self.seen.append("refused")


async def test_a_component_cannot_close_the_twins_client(stream_clients):
    seen: list = []

    runtime = DTRuntime(None, await stream_clients("delivery-close"))
    runtime.add_task(Closer(None, seen), TRUTHY, NULL_DTYPE)
    runtime.start()

    try:
        await _wait_for(seen, 1)
        assert seen == ["refused"]
    finally:
        await runtime.stop()


class Restarter(UtilityTask):
    """Not persistent: publishes TRUTHY, which would restart every source."""

    async def main_loop(self, runtime, in_data):
        await runtime.stream.publish(TRUTHY, True)


async def test_truthy_cannot_be_published(stream_clients, no_task_leaks):
    runtime = DTRuntime(None, await stream_clients("delivery-truthy"))
    runtime.add_task(Ticker(None), TRUTHY, TICK, is_persistent=True)
    runtime.add_task(Restarter(None), TICK, NULL_DTYPE)
    runtime.start()

    try:
        async def failed():
            while runtime.state is not RuntimeState.FAILED:
                await asyncio.sleep(0.02)

        await asyncio.wait_for(failed(), 10.0)
        assert "cannot be published" in runtime.last_error
    finally:
        await runtime.stop()
