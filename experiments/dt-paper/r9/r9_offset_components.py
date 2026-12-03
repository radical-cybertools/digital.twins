"""Round 9 (R9-1) twin components: OffsetModel's +170 ms, cell by cell.

Shipped by value (`register_user_modules`), like r8_components.  Each class
changes one thing against `twin_components.OffsetModel` (task argument is a
pickled TypedData, task annotated `in_data: TypedData`) or against
`r8_components.R8Investigator` (no framework type in the task):

  OffsetFloat       task compute(value, offset=0) on a float; no digitaltwin
                    name in the task's closure, globals or annotations
  OffsetFloatAnnot  the same task, annotated `value: TypedData` (a float is
                    still what it gets)
  R8Typed           R8Investigator's no-op `fn` with one extra TypedData
                    argument; the answer is unchanged

Return values stay JSON-safe (the ORBIT rhapsody plugin carries JSON back).
"""

from digitaltwin.components import DataType, ModelInvestigator, TypedData

SENSOR_DTYPE = DataType("sensor")
INFERENCE_DTYPE = DataType("inference")
R8_IN = DataType("r8_request")
R8_OUT = DataType("r8_answer")


def _plain_compute():
    # defined at module level of a by-value module, but built here so the
    # task function object has no annotations and no free variables
    async def compute(value, offset=0):
        return value + offset
    return compute


class OffsetFloat(ModelInvestigator):

    def __init__(self, flow, offset: int = 100):
        super().__init__(flow)
        self.offset = offset
        self.compute = flow.function_task(_plain_compute())

    async def main_loop(self, runtime):
        async def infer(in_data: TypedData, offset: int = 0):
            value = await self.compute(float(in_data.data), offset=offset)
            return TypedData(INFERENCE_DTYPE, value)

        runtime.set_inference_task(infer)
        runtime.publish_new_model({"offset": self.offset})


class OffsetFloatAnnot(ModelInvestigator):

    def __init__(self, flow, offset: int = 100):
        super().__init__(flow)
        self.offset = offset

        @flow.function_task
        async def compute(value: TypedData, offset: int = 0):
            return value + offset

        self.compute = compute

    async def main_loop(self, runtime):
        async def infer(in_data: TypedData, offset: int = 0):
            value = await self.compute(float(in_data.data), offset=offset)
            return TypedData(INFERENCE_DTYPE, value)

        runtime.set_inference_task(infer)
        runtime.publish_new_model({"offset": self.offset})


class R8Typed(ModelInvestigator):

    def __init__(self, flow):
        super().__init__(flow)

        async def fn(tag, ms: float = 0.0):
            import os
            import socket
            import time

            t0 = time.time()
            return {"pid": os.getpid(), "host": socket.gethostname(),
                    "t0": t0, "t1": time.time()}

        self.fn = flow.function_task(fn)

    async def main_loop(self, runtime):
        import time

        async def infer(in_data: TypedData, **kwargs):
            t0 = time.time()
            out = await self.fn(TypedData(R8_IN, None), in_data.data.get("ms", 0.0))
            out["svc_t0"] = t0
            out["svc_t1"] = time.time()
            return TypedData(R8_OUT, out)

        runtime.set_inference_task(infer)
        runtime.publish_new_model({})
