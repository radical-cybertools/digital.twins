"""Logic test for tasks/common/r12.py and r10.get under R12 (no TF).

    python3 test_r12_logic.py <xgfabric checkout>
"""
import importlib.util, os, sys, types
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
r8 = load("r8_timing"); r10 = load("r10"); r12 = load("r12")
os.environ.update(R8_WARM_MODEL="1", R10_PREWARM="1", R12_TWO_PHASE="1")
calls = []
def fake(kind):
    def f(path):
        calls.append((kind, path)); return (f"{kind}:{path}", 1)
    return f
r10.LOADERS["fno"] = fake("fno"); r10.LOADERS["pinn"] = fake("pinn")
r10._loaders = lambda: None          # no TF import
assert r12.on()
# the loader fills the cache and reports the worker
wid = r12.load("fno", "a1"); assert wid.endswith(f":{os.getpid()}"), wid
assert "a1" in r8.CACHE and calls == [("fno", "a1")]
r12.load("fno", "a1"); assert calls == [("fno", "a1")]          # cached
# eval after the loader: cached, fresh
v, served, mode = r10.get("fno", "a1"); assert (served, mode) == ("a1", "cached")
# a worker the loader missed: synchronous load, never a stale answer
v, served, mode = r10.get("fno", "a2"); assert (served, mode) == ("a2", "sync"), mode
# eviction keeps at most KEEP per kind, never the newest
for i in range(3, 9):
    r12.load("fno", f"a{i}")
n = sum(1 for k in r8.CACHE if str(k).startswith("a"))
assert n <= r10.KEEP + 1, n
assert "a8" in r8.CACHE and r10.LATEST["fno"][1] == "a8"
print("ok")
