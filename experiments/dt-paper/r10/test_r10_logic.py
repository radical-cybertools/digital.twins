"""Logic test for tasks/common/r10.py with fake loaders (no TF)."""
import importlib.util, os, sys, threading, time, types
root = sys.argv[1]
pkg = types.ModuleType("tasks"); pkg.__path__ = [os.path.join(root, "tasks")]
sys.modules["tasks"] = pkg
com = types.ModuleType("tasks.common"); com.__path__ = [os.path.join(root, "tasks", "common")]
sys.modules["tasks.common"] = com
def load(name):
    spec = importlib.util.spec_from_file_location(f"tasks.common.{name}",
            os.path.join(root, "tasks", "common", f"{name}.py"))
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m
    spec.loader.exec_module(m); return m
r8 = load("r8_timing"); r10 = load("r10")
os.environ["R10_PREWARM"] = "1"; os.environ["R8_WARM_MODEL"] = "1"
calls = []
def fake(kind, delay):
    def f(path):
        calls.append((kind, path)); time.sleep(delay); return (f"{kind}:{path}", 1)
    return f
r10.LOADERS["fno"] = fake("fno", 0.3); r10.LOADERS["pinn"] = fake("pinn", 0.1)
r10.WARMERS["fno"] = lambda: None; r10.WARMERS["pinn"] = lambda: None
# first model: sync
v, served, mode = r10.get("fno", "a1"); assert mode == "sync" and served == "a1", (mode, served)
v, served, mode = r10.get("fno", "a1"); assert mode == "cached"
# new model: stale, then cached after background load
v, served, mode = r10.get("fno", "a2"); assert mode == "stale" and served == "a1", (mode, served)
time.sleep(0.5)
v, served, mode = r10.get("fno", "a2"); assert mode == "cached" and served == "a2"
# selector prefetch
r10.prefetch_models([{"model_args": {"config": {"INVESTIGATOR_NAME": "fno"}, "model": "a3"}},
                     {"model_args": {"config": None, "model": "na"}}])
time.sleep(0.5)
assert "a3" in r8.CACHE
# eviction keeps KEEP per kind
for i in range(4, 9):
    r10.prefetch("fno", f"a{i}"); time.sleep(0.4)
n = sum(1 for k in r8.CACHE if str(k).startswith("a"))
assert n <= r10.KEEP, n
assert r10.LATEST["fno"][1] == "a8"
# no duplicate loads for concurrent gets
calls.clear()
ts = [threading.Thread(target=r10.get, args=("pinn", "p1")) for _ in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
assert calls.count(("pinn", "p1")) == 1, calls
# prewarm once
print(r10.prewarm()); print(r10.prewarm()["already"])
print("ok")
