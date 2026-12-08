"""Logic test for xGFabric's warm join (tasks/common/warm_join.py and the
agent loop in tasks/wind_agent.py), no TF, no framework.

    python3 test_warm_join_logic.py <xgfabric checkout>
"""
import ast, asyncio, importlib.util, logging, os, socket, sys, types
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
r8 = load("r8_timing"); r10 = load("r10"); r12 = load("r12"); wj = load("warm_join")
os.environ.update(R8_WARM_MODEL="1", R10_PREWARM="1", R12_TWO_PHASE="1")
loads = []
r10.LOADERS["fno"] = lambda p: loads.append(("fno", p)) or ("m", p)
r10.LOADERS["pinn"] = lambda p: loads.append(("pinn", p)) or ("m", p)
r10.WARMERS["fno"] = lambda: None; r10.WARMERS["pinn"] = lambda: None
r10._loaders = lambda: None
me = socket.gethostname()

# worker side
assert wj.on({"WARM_JOIN": "1"}) and not wj.on({})
c = wj.check(); assert c["host"] == me and c["state"] in ("cold", "queued"), c
r = wj.warm("elsewhere", [("fno", "f1")]); assert r["skipped"] and not loads
r10._WARM["state"] = "cold"
r = wj.warm(me, [("fno", "f1"), ("pinn", "p1")])
assert not r["skipped"] and r["state"] == "warm" and r["loaded"] == ["fno", "pinn"], r
assert "f1" in r8.CACHE and "p1" in r8.CACHE
assert wj.check()["state"] == "warm"

# agent side: compile the two methods out of wind_agent.py
src = open(os.path.join(root, "tasks", "wind_agent.py")).read()
cls = [n for n in ast.parse(src).body if isinstance(n, ast.ClassDef)][0]
fns = [f for f in cls.body if isinstance(f, ast.AsyncFunctionDef)
       and f.name in ("_warm_join_burst", "_warm_join_loop")]
assert len(fns) == 2
ns = {"asyncio": asyncio, "logger": logging.getLogger("t")}
exec(compile(ast.Module(body=fns, type_ignores=[]), "wind_agent", "exec"), ns)

class Pool:
    """Two pilots; least-loaded routing: tasks go to the newest host 'b'
    once it joined, alternating with 'a' for a burst."""
    def __init__(self):
        self.hosts = ["a"]; self.warm = {"a": set(range(64)), "b": set()}
        self.i = 0
    def pick(self):
        self.i += 1
        return self.hosts[self.i % len(self.hosts)] if len(self.hosts) > 1 else "a"

pool = Pool()
class Agent:
    config = {"WARM_JOIN_EVERY": "0.01", "WARM_JOIN_N": "192",
              "WARM_JOIN_WORKERS": "60", "WARM_JOIN_COOLDOWN": "100"}
    wj_active = {"fno": "f9"}; wj_events = []
    _warm_join_burst = ns["_warm_join_burst"]
    _warm_join_loop = ns["_warm_join_loop"]
    async def wj_check(self):
        h = "b" if "b" in pool.hosts else "a"
        return {"host": h, "worker": f"{h}:0",
                "state": "warm" if pool.warm[h] else "cold"}
    async def wj_warm(self, target, models):
        h = pool.pick()
        if h != target:
            return {"host": h, "worker": f"{h}:x", "skipped": True}
        w = len(pool.warm[h]) % 64; pool.warm[h].add(w)
        assert models == [("fno", "f9")]
        return {"host": h, "worker": f"{h}:{w}", "skipped": False, "state": "warm"}

async def main():
    a = Agent()
    t = asyncio.create_task(a._warm_join_loop({"a"}))
    await asyncio.sleep(0.1)
    assert not a.wj_events, a.wj_events          # nothing joined, all warm
    pool.hosts.append("b")                        # a replacement joins
    await asyncio.sleep(0.2)
    t.cancel()
    det = [e for e in a.wj_events if e["event"] == "detect"]
    bur = [e for e in a.wj_events if e["event"] == "burst"]
    assert len(det) == 1 and det[0]["host"] == "b" and det[0]["new"], a.wj_events
    assert len(bur) == 1 and bur[0]["warmed"] == 64 and bur[0]["rounds"] == 1, bur
asyncio.run(main())
print("ok")
