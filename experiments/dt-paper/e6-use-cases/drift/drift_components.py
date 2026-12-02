"""Drift study: the WindField twin's components, in two variants.

The graph of xGFabric's WindField twin (e6-use-cases/p8b_client.py,
r8/r8c_components.py): one Davis input, a `WindAgent` (SciAgent) whose
selector task picks one of three surrogate investigators (PCR, PINN, FNO),
a `TrendLearner` on the same input, and a `Sink` on the agent's output.

  mode "paper"  the paper's behaviour.  Every `every` readings each
                investigator runs `every` simulations (of the readings not
                simulated yet) and one training, then publishes the model
                with its profiled runtime as accuracy metric.  The agent
                learns of every publish (`model_publish_cb`) and updates the
                selector's arguments (`update_model_selector`); the selector
                picks the shortest profiled runtime.
  mode "drift"  the same components, three changes, all in component code:
                - error signal: on every reading (ON_INPUT) each investigator
                  predicts the validation stations with its current model (a
                  shadow `points_task`); when a later reading carries the
                  stations' truth for that reading it scores the prediction
                  and keeps a rolling error over its current model's last
                  `R` scores.  It re-publishes its current model with that
                  error as accuracy metric, so the agent's `model_publish_cb`
                  sees it.
                - selector: the agent passes the errors to the selector,
                  which picks the lowest recent error.
                - learner: an investigator retrains when its rolling error
                  crosses `tau` (after a bootstrap training at `every`
                  readings), instead of every `every` readings.
                A burst still runs up to `every` simulations of readings
                not simulated yet, then one training on the last `window`
                simulated readings, as in paper mode.

Every event (trigger, burst start / end, publish) is appended to the
agent's `events` list; the harness runs the twin in-process and reads it.
"""

import asyncio
import time

import numpy as np

import wf_drift as wf

from digitaltwin.components import DataType, ModelInvestigator, SciAgent, TypedData

DAVIS = DataType("drift_davis")
FIELD = DataType("drift_field")
TREND = DataType("drift_trend")
STATS = DataType("drift_stats")

ARCHS = ("pcr", "pinn", "fno")


class Surrogate(ModelInvestigator):

    def __init__(self, flow, arch, mode, events, model_dir, learn="learning", every=16,
                 window=32, R=4, tau=0.4, sim_s=0.25, train_s=2.0, min_new=2):
        super().__init__(flow)
        self.model_dir = model_dir
        self.arch, self.mode, self.events = arch, mode, events
        self.every, self.window, self.R, self.tau = every, window, R, tau
        self.sim_s, self.train_s, self.min_new = sim_s, train_s, min_new
        self.cost_s = wf.INFER_MS[arch] / 1000.0
        self.n = 0
        self.busy = False
        self.v = 0
        self.model = None
        self.model_kwargs = None
        self.runtime_ms = None
        self.readings = {}          # seq -> reading (recent)
        self.sims = {}              # seq -> (theta, shape)
        self.preds = {}             # seq -> (version, station predictions)
        self.errs = []              # (version, error) of scored predictions
        self.infer = flow.function_task(wf.infer_task)
        self.points = flow.function_task(wf.points_task)
        self.simulate = flow.function_task(wf.simulate_task, backend=learn)
        self.train = flow.function_task(wf.train_task, backend=learn)

    def _log(self, kind, **kw):
        self.events.append({"t": time.time(), "kind": kind, "arch": self.arch, **kw})

    def rolling(self):
        mine = [e for v, e in self.errs if v == self.v][-self.R:]
        return (float(np.mean(mine)) if len(mine) >= 2 else None), len(mine)

    async def burst(self, runtime, trigger, seq):
        self.busy = True
        try:
            t0 = time.time()
            todo = sorted(s for s in self.readings if s not in self.sims)[-self.every:]
            self._log("burst_start", trigger=trigger, seq=seq, sims=len(todo))
            res = await asyncio.gather(*[self.simulate(self.readings[s], self.sim_s)
                                         for s in todo])
            for r in res:
                self.sims[r["seq"]] = (r["theta"], r["shape"])
            last = sorted(self.sims)[-self.window:]
            for s in [s for s in self.sims if s < last[0]]:
                del self.sims[s]
            t1 = time.time()
            model = await self.train(self.arch, [self.sims[s][0] for s in last],
                                     [self.sims[s][1] for s in last], self.train_s,
                                     f"{self.model_dir}/{self.arch}-v{self.v + 1}.npz")
            t2 = time.time()
            # profile: the fastest of 3 inferences of the new model on the
            # latest reading (the selector's profiled runtime)
            latest = self.readings[max(self.readings)]
            prof = []
            for _ in range(3):
                p0 = time.time()
                await self.infer(latest, model, self.cost_s)
                prof.append((time.time() - p0) * 1e3)
            self.runtime_ms = min(prof)
            self.v += 1
            self.model = model
            self.model_kwargs = {"v": self.v, "model": model, "t_pub": time.time(),
                                 "trained_upto": last[-1], "t_b0": t0}
            runtime.publish_new_model(self.model_kwargs, {"runtime_ms": self.runtime_ms,
                                                          "error": None})
            self._log("publish", v=self.v, trigger=trigger, seq=seq, trained_upto=last[-1],
                      n_train=len(last), sim_s=t1 - t0, train_s=t2 - t1,
                      burst_s=time.time() - t0, t_b0=t0, runtime_ms=self.runtime_ms)
        finally:
            self.busy = False

    async def main_loop(self, runtime):
        arch = self.arch

        async def inference(in_data, v=0, model=None, t_pub=None, trained_upto=None,
                            t_b0=None):
            d = in_data.data
            r = await self.infer(d, model, self.cost_s)
            return TypedData(FIELD, {"arch": arch if model is not None else "na", "v": v,
                                     "seq": d.get("seq"), "t_in": d.get("t_pub"),
                                     "stations": r["stations"], "t_pub": t_pub,
                                     "trained_upto": trained_upto, "t_b0": t_b0,
                                     "task_ms": (r["t1"] - r["t0"]) * 1e3})

        async def on_input(in_data):
            d = in_data.data
            seq = d["seq"]
            self.n += 1
            n = self.n
            self.readings[seq] = d
            for s in [s for s in self.readings if s < seq - 4 * self.every]:
                del self.readings[s]

            if self.mode == "paper":
                if n % self.every == 0 and not self.busy:
                    await self.burst(runtime, "cadence", seq)
                return

            # drift mode: shadow prediction for this reading, then score the
            # reading whose truth this one carries
            if self.model is not None:
                v, model = self.v, self.model
                self.preds[seq] = (v, await self.points(d, model))
            truth = d.get("truth")
            if truth and truth["seq"] in self.preds:
                v, pred = self.preds.pop(truth["seq"])
                err = float(np.mean(np.abs(np.array(pred) - np.array(truth["stations"]))))
                self.errs.append((v, err))
                self.errs = self.errs[-64:]
                roll, n_roll = self.rolling()
                if v == self.v and roll is not None:
                    runtime.publish_new_model(self.model_kwargs, {"runtime_ms": self.runtime_ms,
                                                                  "error": roll})
                    new = sum(1 for s in self.readings if s not in self.sims)
                    if roll > self.tau and not self.busy and new >= self.min_new:
                        self._log("trigger", seq=seq, scored=truth["seq"], error=roll, v=v)
                        await self.burst(runtime, "error", seq)
            if self.model is None and n == self.every and not self.busy:
                await self.burst(runtime, "bootstrap", seq)

        runtime.set_inference_task(inference)
        runtime.subscribe_to_topic(runtime.ON_INPUT, on_input)
        runtime.publish_new_model({"v": 0, "model": None})


class TrendLearner(ModelInvestigator):
    """xGFabric's WindTrendLearner shape: windows of 4 readings, one training each."""

    def __init__(self, flow, learn="learning", window=4, train_s=1.0):
        super().__init__(flow)
        self.window, self.n, self.busy, self.train_s = window, 0, False, train_s
        self.train = flow.function_task(wf.trend_task, backend=learn)

    async def main_loop(self, runtime):
        async def inference(in_data, **kw):
            return TypedData(TREND, {"arch": "trend"})

        async def on_input(in_data):
            self.n += 1
            if self.n % self.window or self.busy:
                return
            self.busy = True
            try:
                await self.train(self.n, self.train_s)
            finally:
                self.busy = False

        runtime.set_inference_task(inference)
        runtime.subscribe_to_topic(runtime.ON_INPUT, on_input)
        runtime.publish_new_model({})


class WindAgent(SciAgent):
    """The selector agent in front of the three surrogates."""

    def __init__(self, flow, mode, tau=0.4, **inv_kw):
        super().__init__(flow)
        self.mode, self.tau = mode, tau
        self.events = []
        self.invs = [Surrogate(flow, a, mode, self.events, tau=tau, **inv_kw) for a in ARCHS]
        self.select = flow.function_task(wf.select_task)
        self.rt = None
        self.ready, self.runtime_ms, self.error = set(), {}, {}

    def _publish_selector(self):
        self.rt.update_model_selector(mode="error" if self.mode == "drift" else "runtime",
                                      runtime=dict(self.runtime_ms), error=dict(self.error),
                                      ready=sorted(self.ready), tau=self.tau)

    async def model_publish_cb(self, investigator, model_args, acc_metrics):
        i = investigator.get_id()
        if model_args.get("model") is None or self.rt is None:
            return
        self.ready.add(i)
        if acc_metrics.get("runtime_ms") is not None:
            self.runtime_ms[i] = acc_metrics["runtime_ms"]
        self.error[i] = acc_metrics.get("error")
        self._publish_selector()

    async def main_loop(self, runtime):
        self.rt = runtime
        for inv in self.invs:
            runtime.start_investigator(inv)
        runtime.set_model_selection_task(self.select)
        self._publish_selector()


class Sink(ModelInvestigator):
    """The agent's consumer: stamps every streamed answer's arrival."""

    infer_without_consumer = False

    def __init__(self, flow):
        super().__init__(flow)
        self.records = []

    async def main_loop(self, runtime):
        async def inference(in_data, **kw):
            return TypedData(STATS, {"n": len(self.records)})

        async def on_input(in_data):
            t = time.time()
            d = in_data.data if isinstance(in_data.data, dict) else {}
            self.records.append({"t_arrive": t, **d})

        runtime.set_inference_task(inference)
        runtime.subscribe_to_topic(runtime.ON_INPUT, on_input, inline=True)
        runtime.publish_new_model({})
