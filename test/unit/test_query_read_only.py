"""A query is a read: `get_inference` answers, but fires no callback --
neither ON_INPUT nor ON_FILTERED_INPUT, ON_FILTERED_OUTPUT or ON_OUTPUT --
so it trains nothing and is counted nowhere.  Streamed inputs fire all
of them."""

import asyncio

from radical.doppelganger import (
    CODEC_JSON,
    NULL_DTYPE,
    ChannelPublisher,
    DTRuntime,
    DataType,
    ModelInvestigator,
    PubSubConfig,
    RuntimeAPI,
    SciAgent,
    TypedData,
    UtilityTask,
)

def _value(data: TypedData):
    """An input's value, or an answer's (twice the input)."""

    return data.data["value"] if isinstance(data.data, dict) else data.data


X = DataType("ro-in")
Y = DataType("ro-out")
CHANNEL = "sensors/read-only"


class Inv(ModelInvestigator):
    def __init__(self, flow, seen):
        super().__init__(flow)
        self.seen = seen

    async def main_loop(self, runtime):
        async def infer(in_data, k=1.0):
            return TypedData(Y, k * in_data.data["value"])

        def record(event):
            async def cb(data):
                self.seen.append((event, _value(data)))
            return cb

        runtime.set_inference_task(infer)
        for event in (RuntimeAPI.ON_INPUT, RuntimeAPI.ON_FILTERED_INPUT,
                      RuntimeAPI.ON_FILTERED_OUTPUT, RuntimeAPI.ON_OUTPUT):
            runtime.subscribe_to_topic(event, record(f"investigator {event}"))
        runtime.publish_new_model({"k": 2.0}, {})


class Agent(SciAgent):
    def __init__(self, flow, seen):
        super().__init__(flow)
        self.seen = seen
        self.inv = Inv(flow, seen)

    async def main_loop(self, runtime):
        async def observe(in_data):
            self.seen.append(("agent ON_INPUT", _value(in_data)))

        async def output(answer):
            self.seen.append(("agent ON_OUTPUT", _value(answer)))

        runtime.subscribe_to_topic(RuntimeAPI.ON_INPUT, observe, inline=True)
        runtime.subscribe_to_topic(RuntimeAPI.ON_OUTPUT, output)
        runtime.start_investigator(self.inv)

        async def select(in_data, i_id=0):
            return i_id, {"k": 2.0}

        runtime.set_model_selection_task(select)
        runtime.update_model_selector(i_id=self.inv.get_id())


class Sink(UtilityTask):
    def __init__(self, flow, received):
        super().__init__(flow)
        self.received = received

    async def main_loop(self, runtime, in_data):
        self.received.append(in_data.data)


async def _wait_for(items, count, timeout=10.0):
    async def wait():
        while len(items) < count:
            await asyncio.sleep(0.05)

    await asyncio.wait_for(wait(), timeout)


async def test_queries_feed_no_investigator(broker, stream_clients, no_task_leaks):
    seen: list = []
    received: list = []

    runtime = DTRuntime(None, await stream_clients("read-only"))
    runtime.add_input(X, CHANNEL, CODEC_JSON)
    runtime.add_agent(Agent(None, seen), X, Y)
    runtime.add_task(Sink(None, received), Y, NULL_DTYPE)
    runtime.start()

    config = PubSubConfig(None, *broker.get_connection_str())
    publisher = await ChannelPublisher.open(CHANNEL, CODEC_JSON, config=config, timeout=10.0)
    await asyncio.sleep(0.3)  # let the subscription reach the broker

    try:
        for value in (1, 2, 3):
            await publisher.publish({"value": value})
        await _wait_for(received, 3)

        for value in (10, 20):
            answer = await runtime.get_inference(TypedData(X, {"value": value}), Y)
            assert answer.data == 2.0 * value
        await asyncio.sleep(0.3)  # an ON_INPUT task would have run by now

        # every event saw the three observations, and nothing of the queries
        events = sorted({who for who, _ in seen})
        assert events == sorted([
            "agent ON_INPUT", "agent ON_OUTPUT",
            f"investigator {RuntimeAPI.ON_INPUT}",
            f"investigator {RuntimeAPI.ON_FILTERED_INPUT}",
            f"investigator {RuntimeAPI.ON_FILTERED_OUTPUT}",
            f"investigator {RuntimeAPI.ON_OUTPUT}",
        ])
        inputs = {1, 2, 3}
        answers = {2.0, 4.0, 6.0}
        for who in events:
            values = sorted(v for w, v in seen if w == who)
            expected = answers if who.endswith(("ON_OUTPUT", "ON_FILTER_OUTPUT")) else inputs
            # the child investigator's ON_OUTPUT is fired with the input
            if who == f"investigator {RuntimeAPI.ON_OUTPUT}":
                expected = inputs
            assert values == sorted(expected), (who, values)
    finally:
        await publisher.close()
        await runtime.stop()
