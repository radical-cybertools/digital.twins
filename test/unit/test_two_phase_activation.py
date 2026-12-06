"""Model versions and two-phase activation.

Without a loader, a published model is active at once.  With a loader
(`set_model_loader`), a published version is loaded on the workers first,
while inference keeps answering with the active version, and activates
once every worker reported it.  Versions activate in publish order, and
every answer records the version it used.
"""

import asyncio

from digitaltwin import DataType, DTRuntime, ModelInvestigator, TypedData

NO_FLOW = None

X = DataType("tp-in")
Y = DataType("tp-out")


class Inv(ModelInvestigator):
    """Publishes on demand; the loader is controlled by the test."""

    def __init__(self, flow, loader=None, workers=1, parallel=1, timeout=None):
        super().__init__(flow)
        self.loader = loader
        self.workers, self.parallel, self.timeout = workers, parallel, timeout
        self.api = None

    async def main_loop(self, runtime):
        self.api = runtime

        async def infer(in_data, k=1.0):
            return TypedData(Y, k * in_data.data)

        runtime.set_inference_task(infer)
        if self.loader is not None:
            runtime.set_model_loader(self.loader, workers=self.workers,
                                     parallel=self.parallel,
                                     timeout=self.timeout)
        await asyncio.Event().wait()   # stay alive, publish from the test


async def _start(stream_clients, inv, name):
    runtime = DTRuntime(NO_FLOW, await stream_clients(name))
    runtime.add_investigator(inv, X, Y)
    runtime.start()
    for _ in range(100):
        if inv.api is not None:
            break
        await asyncio.sleep(0.01)
    return runtime


def _ant(runtime, inv):
    return next(a for ants in runtime.components.values() for a in ants
                if a.component is inv)


async def test_one_step_publish_is_active_at_once_and_versioned(stream_clients):
    inv = Inv(NO_FLOW)
    runtime = await _start(stream_clients, inv, "tp-one")

    inv.api.publish_new_model({"k": 2.0}, {})
    a1 = await runtime.get_inference(TypedData(X, 1.0), Y)
    inv.api.publish_new_model({"k": 3.0}, {})
    a2 = await runtime.get_inference(TypedData(X, 1.0), Y)

    assert (a1.data, a1.model_version) == (2.0, 1)
    assert (a2.data, a2.model_version) == (3.0, 2)
    await runtime.stop()


async def test_two_phase_answers_with_old_model_until_loaded(stream_clients):
    gate = asyncio.Event()
    calls = []

    async def loader(k=1.0):
        calls.append(k)
        if k == 3.0:
            await gate.wait()          # the second version loads slowly
        return f"w{len(calls) % 2}"    # two workers report

    inv = Inv(NO_FLOW, loader=loader, workers=2, parallel=1)
    runtime = await _start(stream_clients, inv, "tp-two")
    ant = _ant(runtime, inv)

    inv.api.publish_new_model({"k": 2.0}, {})
    first = await runtime.get_inference(TypedData(X, 1.0), Y)
    assert (first.data, first.model_version) == (2.0, 1)

    inv.api.publish_new_model({"k": 3.0}, {})
    await asyncio.sleep(0.05)
    # version 2 is published but still loading: answers use version 1
    during = await runtime.get_inference(TypedData(X, 1.0), Y)
    assert (during.data, during.model_version) == (2.0, 1)
    assert (ant.published_version, ant.model_version) == (2, 1)

    gate.set()
    for _ in range(100):
        if ant.model_version == 2:
            break
        await asyncio.sleep(0.01)
    after = await runtime.get_inference(TypedData(X, 1.0), Y)
    assert (after.data, after.model_version) == (3.0, 2)
    log = ant.activation_log[-1]
    assert log["version"] == 2 and log["workers"] == 2
    assert log["activated"] >= log["loaded"] >= log["published"]
    await runtime.stop()


async def test_versions_activate_in_publish_order(stream_clients):
    gates = {2.0: asyncio.Event(), 3.0: asyncio.Event()}

    async def loader(k=1.0):
        if k in gates:
            await gates[k].wait()
        return "w0"

    inv = Inv(NO_FLOW, loader=loader, workers=1)
    runtime = await _start(stream_clients, inv, "tp-order")
    ant = _ant(runtime, inv)

    inv.api.publish_new_model({"k": 2.0}, {})   # version 1, slow
    inv.api.publish_new_model({"k": 3.0}, {})   # version 2, slow
    gates[3.0].set()                            # version 2 loads first
    for _ in range(100):
        if ant.model_version == 2:
            break
        await asyncio.sleep(0.01)
    gates[2.0].set()                            # version 1 loads late
    await asyncio.sleep(0.05)

    answer = await runtime.get_inference(TypedData(X, 1.0), Y)
    assert (answer.data, answer.model_version) == (3.0, 2)
    assert ant.model_version == 2
    assert [e["skipped"] for e in ant.activation_log
            if e["version"] == 1] in ([True], [])
    await runtime.stop()


async def test_timeout_and_failing_loader_still_activate(stream_clients):
    async def loader(k=1.0):
        raise RuntimeError("no GPU here")

    inv = Inv(NO_FLOW, loader=loader, workers=4, timeout=0.2)
    runtime = await _start(stream_clients, inv, "tp-timeout")
    ant = _ant(runtime, inv)

    inv.api.publish_new_model({"k": 5.0}, {})
    answer = await asyncio.wait_for(
        runtime.get_inference(TypedData(X, 1.0), Y), 5)

    assert (answer.data, answer.model_version) == (5.0, 1)
    assert ant.activation_log[-1]["workers"] == 0
    assert runtime.state == "running"
    await runtime.stop()
