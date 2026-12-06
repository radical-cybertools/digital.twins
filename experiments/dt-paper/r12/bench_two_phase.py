#!/usr/bin/env python3
"""R12: one-step against two-phase model activation (laptop).

One investigator answers queries through a local process pool of W
workers.  Each worker keeps loaded models in a per-process cache; loading
a model costs LOAD seconds (a sleep standing in for an import and model
build), an inference C seconds.  A learner publishes a new model every P
seconds while a client sends queries at R per second.

* one-step: a published model is active at once; a worker loads it on its
  first query after the publish, and that query waits for the load.
* two-phase: `set_model_loader` loads the published model on the workers,
  one at a time, while the active model keeps answering, then activates.

Per answer it records latency, the model version used, and the newest
version published when the query was sent.  Synthetic: sleeps stand in for
model loads and inferences; no ORBIT, no HPC.

    PYTHONPATH=src python experiments/dt-paper/r12/bench_two_phase.py --out DIR
"""

import argparse
import asyncio
import json
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor

from digitaltwin import (DataType, DTRuntime, ModelInvestigator, TypedData,
                         ZMQ_BrokerProcess, connect_stream_client)

X = DataType("r12-in")
Y = DataType("r12-out")
CACHE: dict = {}          # per worker process: model key -> model
LOAD = C = 0.0


def _init(load, c):
    global LOAD, C
    LOAD, C = load, c


def w_load(key):
    if key not in CACHE:
        time.sleep(LOAD)
        CACHE[key] = True
    return os.getpid()


def w_infer(x, key):
    loaded = key not in CACHE
    if loaded:
        time.sleep(LOAD)
        CACHE[key] = True
    time.sleep(C)
    return x, os.getpid(), loaded


class Inv(ModelInvestigator):
    def __init__(self, pool, two_phase, workers):
        super().__init__(None)
        self.pool, self.two_phase, self.workers = pool, two_phase, workers
        self.api = None

    async def main_loop(self, runtime):
        loop = asyncio.get_running_loop()
        self.api = runtime

        async def infer(in_data, key="m0"):
            x, pid, loaded = await loop.run_in_executor(
                self.pool, w_infer, in_data.data, key)
            return TypedData(Y, dict(x=x, pid=pid, loaded=loaded, key=key))

        async def load(key="m0"):
            return await loop.run_in_executor(self.pool, w_load, key)

        runtime.set_inference_task(infer)
        if self.two_phase:
            runtime.set_model_loader(load, workers=self.workers, parallel=1,
                                     timeout=60)
        await asyncio.Event().wait()


async def run(mode, a, broker):
    pool = ProcessPoolExecutor(a.workers, initializer=_init,
                               initargs=(a.load, a.infer))
    # start every worker process before measuring
    list(pool.map(w_load, ["warm"] * a.workers))
    client = await connect_stream_client(f"r12-{mode}",
                                         *broker.get_connection_str())
    inv = Inv(pool, mode == "two-phase", a.workers)
    rt = DTRuntime(None, client)
    rt.add_investigator(inv, X, Y)
    rt.start()
    while inv.api is None:
        await asyncio.sleep(0.01)
    ant = next(x for xs in rt.components.values() for x in xs
               if x.component is inv)

    # first model, loaded on every worker before the clock starts
    list(pool.map(w_load, ["m1"] * (4 * a.workers)))
    inv.api.publish_new_model({"key": "m1"}, {})
    while ant.model_version < 1:
        await asyncio.sleep(0.01)
    published = {1: time.time()}

    rows = []
    t0 = time.time()

    async def query(i):
        sent = time.time()
        newest = ant.published_version
        ans = await rt.get_inference(TypedData(X, i), Y)
        rows.append(dict(t=sent - t0, latency=time.time() - sent,
                         version=ans.model_version, newest=newest,
                         loaded=ans.data["loaded"], pid=ans.data["pid"]))

    async def learner():
        v = 1
        while time.time() - t0 < a.duration - a.period / 2:
            await asyncio.sleep(a.period)
            v += 1
            published[v] = time.time()
            inv.api.publish_new_model({"key": f"m{v}"}, {})

    lt = asyncio.create_task(learner())
    pending = []
    i = 0
    while time.time() - t0 < a.duration:
        pending.append(asyncio.create_task(query(i)))
        i += 1
        await asyncio.sleep(1.0 / a.rate)
    await asyncio.gather(*pending)
    lt.cancel()
    log = list(ant.activation_log)
    await rt.stop()
    await client.close()
    pool.shutdown()
    return rows, log, published, t0


def summary(rows, log, published, t0):
    lat = sorted(r["latency"] for r in rows)
    pct = lambda p: lat[min(len(lat) - 1, int(round(p / 100 * len(lat))) - 1)]
    act = [e["activated"] - e["published"] for e in log
           if not e["skipped"] and e["version"] > 1 and e["activated"]]
    return dict(answers=len(rows), p50_ms=1e3 * pct(50), p99_ms=1e3 * pct(99),
                max_ms=1e3 * lat[-1],
                over_half_load=sum(r["latency"] > LOADARG / 2 for r in rows),
                answers_that_loaded=sum(r["loaded"] for r in rows),
                answered_by_previous_version=sum(
                    r["version"] < r["newest"] for r in rows),
                activation_delay_s=dict(
                    n=len(act),
                    median=statistics.median(act) if act else None,
                    max=max(act) if act else None),
                publishes=len(published))


async def main(a):
    global LOADARG
    LOADARG = a.load
    os.makedirs(a.out, exist_ok=True)
    broker = ZMQ_BrokerProcess()
    await broker.start()
    out = {}
    try:
        for rep in range(1, a.repeats + 1):
            for mode in ("one-step", "two-phase"):
                rows, log, published, t0 = await run(mode, a, broker)
                s = summary(rows, log, published, t0)
                out[f"{mode}-r{rep}"] = s
                with open(os.path.join(a.out, f"{mode}-r{rep}.json"), "w") as f:
                    json.dump(dict(args=vars(a), summary=s, answers=rows,
                                   activations=log,
                                   published={k: v - t0 for k, v
                                              in published.items()}), f)
                print(mode, rep, json.dumps(s))
    finally:
        await broker.stop()
    with open(os.path.join(a.out, "summary.json"), "w") as f:
        json.dump(dict(args=vars(a), runs=out), f, indent=1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--load", type=float, default=2.0, help="model load, s")
    ap.add_argument("--infer", type=float, default=0.02, help="inference, s")
    ap.add_argument("--rate", type=float, default=40.0, help="queries/s")
    ap.add_argument("--period", type=float, default=15.0, help="publish every, s")
    ap.add_argument("--duration", type=float, default=90.0)
    ap.add_argument("--repeats", type=int, default=3)
    asyncio.run(main(ap.parse_args()))
