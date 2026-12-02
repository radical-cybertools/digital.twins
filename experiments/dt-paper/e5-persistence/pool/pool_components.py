"""E5 pool: the twin the endpoint-loss-on-a-pool harness builds.

Cloudpickled by value into the broker's `dt` service (see
`register_user_modules` in `pool_loss.py`), so this module must stay
importable on its own.

One investigator, `PoolTwin`, bound to an external input channel:

  in situ   every streamed reading `{"seq", "t", "x"}` runs one `predict`
            task on the session's inference engine (the pool) and the
            service publishes the answer `{"seq", "t", "v", "y",
            "served_by", ...}` on the answer channel, so the client sees
            one answer per input (or none, or two)
  learning  every `window` readings, one `train` task on the learning
            engine (the pool too): a least-squares slope over the window,
            then `publish_new_model` with an increasing version `v`.  It
            never converges into a stop, so new versions keep coming.
  queries   `get_inference` runs the same `predict` task.

Tasks are pure functions of their arguments: a task lost with its pilot and
requeued by the dispatcher re-executes without side effects (the pool
contract).  Every result names the endpoint it ran on
(`DT_TEST_ENDPOINT_TAG`).
"""

import asyncio
import time

from digitaltwin.components import DataType, ModelInvestigator, TypedData

READING = DataType("e5pool_reading")
ANSWER = DataType("e5pool_answer")

SLOPE = 10.0


class PoolTwin(ModelInvestigator):

    def __init__(self, flow, answers: str, window: int = 8,
                 infer_s: float = 0.05, train_s: float = 3.0):
        super().__init__(flow)
        self.answers = answers
        self.window = window
        self.buf: list = []
        self.version = 0
        self.model = {"v": 0, "slope": 0.0, "trained_on": None, "t_pub": time.time()}
        self.training = False
        self.pub = None
        self.pub_lock = asyncio.Lock()
        self.bg: set = set()

        async def predict(x, slope=0.0, cost=infer_s):
            import os
            import time as _t
            end = _t.thread_time() + cost
            while _t.thread_time() < end:
                pass
            return {"y": slope * x, "served_by": os.environ.get("DT_TEST_ENDPOINT_TAG", "?"),
                    "t_task": _t.time()}

        async def train(xs, ys, cost=train_s):
            import os
            import time as _t
            end = _t.thread_time() + cost
            while _t.thread_time() < end:
                pass
            den = sum(x * x for x in xs) or 1.0
            return {"slope": sum(x * y for x, y in zip(xs, ys)) / den,
                    "trained_on": os.environ.get("DT_TEST_ENDPOINT_TAG", "?"),
                    "t_task": _t.time()}

        self.predict_task = flow.function_task(predict)
        self.train_task = flow.function_task(train, backend="learning")

    async def _publisher(self, runtime):
        async with self.pub_lock:
            if self.pub is None:
                from digitaltwin.streaming import ChannelPublisher
                self.pub = await ChannelPublisher.open(
                    self.answers, config=runtime.stream_config, ready_timeout=0)
            return self.pub

    async def _train(self, runtime, xs):
        try:
            t0 = time.time()
            res = await self.train_task(xs, [SLOPE * x for x in xs])
            self.version += 1
            self.model = {"v": self.version, "slope": res["slope"],
                          "trained_on": res["trained_on"], "t_pub": time.time(),
                          "train_wall_s": time.time() - t0}
            runtime.publish_new_model(dict(self.model))
            pub = await self._publisher(runtime)
            await pub.publish({"kind": "model", **self.model})
        except Exception as exc:
            # a training that ultimately fails is reported, not fatal: the
            # next window tries again
            pub = await self._publisher(runtime)
            await pub.publish({"kind": "train_error", "t_svc": time.time(),
                               "error": f"{type(exc).__name__}: {exc}"[:300]})
        finally:
            self.training = False

    async def main_loop(self, runtime):
        async def inference(in_data, **model):
            reading = in_data.data
            x = reading["x"] if isinstance(reading, dict) else float(reading)
            res = await self.predict_task(x, slope=model.get("slope", 0.0))
            return TypedData(ANSWER, {"y": res["y"], "v": model.get("v"),
                                      "served_by": res["served_by"]})

        async def on_input(in_data):
            reading = in_data.data
            model = self.model
            res = await self.predict_task(reading["x"], slope=model["slope"])
            pub = await self._publisher(runtime)
            await pub.publish({"kind": "answer", "seq": reading["seq"], "t": reading["t"],
                               "v": model["v"], "y": res["y"],
                               "served_by": res["served_by"], "t_task": res["t_task"],
                               "t_svc": time.time()})

            self.buf.append(reading["x"])
            if len(self.buf) >= self.window and not self.training:
                self.training = True
                xs, self.buf = self.buf, []
                task = asyncio.ensure_future(self._train(runtime, xs))
                self.bg.add(task)
                task.add_done_callback(self.bg.discard)

        runtime.set_inference_task(inference)
        runtime.subscribe_to_topic(runtime.ON_INPUT, on_input)
        runtime.publish_new_model(dict(self.model))
