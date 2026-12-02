"""Drift study: the WindField physics stand-in, the reading stream and the
surrogates, plus the asyncflow task bodies the twin runs.

Laptop stand-in for xGFabric's WindField (the real twin needs CFD on 32
cores per simulation and TensorFlow surrogates, see ../README.md):

  field      the wind speed on xGFabric's 85 x 38 grid at z = 1, 3, 5 m
             (10 m spacing): a log-law profile scaled by the Davis
             reading's speed, a fixed terrain modulation and the wake of
             one obstacle, which lies downwind of the reading's direction.
             `simulate` (the CFD stand-in) computes it from one reading.
  stations   three validation stations at z = 3 m measure the true field
             (plus 0.15 m/s noise); their values for reading k reach the
             twin with reading k + LAG (the ground truth that later arrives).
  surrogates three cheap learners of field / U as a function of direction,
             each with a CPU-spin standing in for its measured warm field
             cost (PINN 17 ms, FNO 115 ms; PCR 30 ms, never measured):
               pcr   principal component regression (the real method):
                     4 PCs, ridge on harmonics of the direction
               pinn  stand-in: periodic-RBF kernel ridge in the direction
               fno   stand-in: 3-nearest-neighbour analog in the direction
  stream     an AR(1) wind speed and direction at 1 Hz; at reading
             `change` the mean direction shifts from 270 (westerly) to 90
             degrees (easterly), which moves the wake from one validation
             station to another.

All task bodies are module-level so the spawn pool imports them by name.
"""

import math
import time

import numpy as np

NX, NY = 85, 38
DX = 10.0
ZS = np.array([1.0, 3.0, 5.0])
Z0, ZREF = 0.1, 5.0
OBST = (420.0, 185.0)
STATIONS = [(620.0, 185.0), (220.0, 185.0), (420.0, 300.0)]   # x, y at z = 3 m
STATION_NOISE = 0.15
LAG = 2

_X, _Y = np.meshgrid(np.arange(NX) * DX, np.arange(NY) * DX)
_PROF = np.log((ZS + Z0) / Z0) / np.log((ZREF + Z0) / Z0)
_TERRAIN = 1.0 + 0.08 * np.sin(_X / 130.0) * np.cos(_Y / 70.0)
_SIDX = [(1, int(round(y / DX)), int(round(x / DX))) for x, y in STATIONS]

INFER_MS = {"pinn": 17.0, "fno": 115.0, "pcr": 30.0}


def shape(theta_deg):
    """field / U for wind from `theta_deg` (meteorological, y north)."""
    th = math.radians(theta_deg)
    wx, wy = -math.sin(th), -math.cos(th)            # downwind unit vector
    rx, ry = _X - OBST[0], _Y - OBST[1]
    dpar = rx * wx + ry * wy
    dperp = np.abs(rx * wy - ry * wx)
    down = np.clip(dpar, 0.0, None)
    sig = 30.0 + 0.15 * down
    gate = 1.0 / (1.0 + np.exp(-dpar / 15.0))
    deficit = 0.6 * np.exp(-0.5 * (dperp / sig) ** 2) * np.exp(-down / 400.0) * gate
    return _PROF[:, None, None] * (_TERRAIN * (1.0 - deficit))[None, :, :]


def at_stations(field):
    return [float(field[i]) for i in _SIDX]


def make_stream(seed, n, change, theta_a=270.0, theta_b=90.0):
    """Readings 0..n-1 as dicts; reading k carries the stations' truth for k-LAG.

    Also returns the truth per reading (for the harness's own scoring)."""
    rng = np.random.default_rng(seed)
    th, u = theta_a, 6.0
    out, truth = [], []
    for k in range(n):
        mu = theta_a if k < change else theta_b
        # direction: AR(1) around the regime mean (circular difference)
        dth = ((th - mu + 180.0) % 360.0) - 180.0
        if k == change:
            dth = rng.normal(0.0, 8.0)                 # abrupt shift
        th = (mu + 0.8 * dth + rng.normal(0.0, 8.0)) % 360.0
        u = max(1.0, 6.0 + 0.8 * (u - 6.0) + rng.normal(0.0, 0.9))
        f = u * shape(th)
        tr = [v + rng.normal(0.0, STATION_NOISE) for v in at_stations(f)]
        truth.append(tr)
        r = {"seq": k, "wind_speed": round(u, 2), "wind_avg": round(u * 0.85, 2),
             "wind_dir": round(th, 1)}
        if k >= LAG:
            r["truth"] = {"seq": k - LAG, "stations": [round(v, 3) for v in truth[k - LAG]]}
        out.append(r)
    return out, truth


# ---------------------------------------------------------------- surrogates

def _harm(theta_deg):
    t = np.radians(np.atleast_1d(theta_deg))
    return np.stack([np.ones_like(t), np.cos(t), np.sin(t), np.cos(2 * t), np.sin(2 * t)], 1)


def _circ(a, b):
    return np.abs(((np.subtract.outer(a, b) + 180.0) % 360.0) - 180.0)


def fit(arch, thetas, shapes):
    thetas = np.asarray(thetas, float)
    G = np.asarray(shapes, float).reshape(len(thetas), -1)
    mean = G.mean(0)
    if arch == "pcr":
        A = G - mean
        _, _, vt = np.linalg.svd(A, full_matrices=False)
        k = min(4, max(1, len(thetas) - 1))
        P = vt[:k]
        S = A @ P.T
        H = _harm(thetas)
        W = np.linalg.solve(H.T @ H + 1e-2 * np.eye(H.shape[1]), H.T @ S)
        return {"arch": arch, "mean": mean, "P": P, "W": W}
    if arch == "pinn":
        K = np.exp(-0.5 * (_circ(thetas, thetas) / 20.0) ** 2)
        alpha = np.linalg.solve(K + 0.05 * np.eye(len(thetas)), G - mean)
        return {"arch": arch, "mean": mean, "th": thetas, "alpha": alpha}
    if arch == "fno":
        return {"arch": arch, "th": thetas, "G": G}
    raise ValueError(arch)


def predict(model, theta):
    arch = model["arch"]
    if arch == "pcr":
        g = model["mean"] + (_harm(theta) @ model["W"]) @ model["P"]
    elif arch == "pinn":
        k = np.exp(-0.5 * (_circ(np.array([theta]), model["th"]) / 20.0) ** 2)
        g = model["mean"] + k @ model["alpha"]
    else:
        d = _circ(np.array([theta]), model["th"])[0]
        idx = np.argsort(d)[:3]
        g = model["G"][idx].mean(0)
    return np.asarray(g).reshape(len(ZS), NY, NX)


def _spin(seconds):
    end = time.thread_time() + seconds
    while time.thread_time() < end:
        pass


# ---------------------------------------------------------------- task bodies

_CACHE = {}


def load(path):
    """A published model by path, loaded once per worker process (warm)."""
    if path not in _CACHE:
        with np.load(path, allow_pickle=False) as z:
            m = {k: z[k] for k in z.files}
        m["arch"] = str(m["arch"])
        _CACHE.clear() if len(_CACHE) > 16 else None
        _CACHE[path] = m
    return _CACHE[path]


async def infer_task(reading, model, cost_s):
    """One WindField answer: the full field, returned at the stations."""
    t0 = time.time()
    if model is None:
        return {"stations": None, "t0": t0, "t1": time.time()}
    field = float(reading["wind_speed"]) * predict(load(model), float(reading["wind_dir"]))
    _spin(max(0.0, cost_s - (time.time() - t0)))
    return {"stations": at_stations(field), "field_mean": float(field.mean()),
            "t0": t0, "t1": time.time()}


async def points_task(reading, model):
    """The drift signal's shadow prediction: the model at the stations only."""
    field = float(reading["wind_speed"]) * predict(load(model), float(reading["wind_dir"]))
    return at_stations(field)


async def simulate_task(reading, cost_s):
    """CFD stand-in: the shape (field / U) for one reading's direction."""
    t0 = time.thread_time()
    g = shape(float(reading["wind_dir"]))
    _spin(max(0.0, cost_s - (time.thread_time() - t0)))
    return {"seq": reading["seq"], "theta": float(reading["wind_dir"]), "shape": g}


async def train_task(arch, thetas, shapes, cost_s, path):
    """Train, write the model to `path` (published by path, as WindField does)."""
    t0 = time.thread_time()
    model = fit(arch, thetas, shapes)
    np.savez(path, **model)
    _spin(max(0.0, cost_s - (time.thread_time() - t0)))
    return path


async def trend_task(n, cost_s):
    _spin(cost_s)
    return n


async def select_task(in_data, mode="runtime", runtime=None, error=None, ready=None,
                      tau=None):
    """The agent's selector (a function task on the inference engine).

    runtime: the shortest profiled runtime among investigators with a model
             (the paper's WindField selector).
    error:   the lowest recent error; a model whose error is not known yet
             (just published) counts as being at the threshold `tau`.
    Before any model is published it returns investigator 0 (answers "na").
    """
    ready = [int(i) for i in (ready or [])]
    if not ready:
        return 0
    runtime = {int(k): v for k, v in (runtime or {}).items()}
    if mode == "error":
        error = {int(k): v for k, v in (error or {}).items()}

        def key(i):
            e = error.get(i)
            return (tau if e is None else e, runtime.get(i, 1e9))
        return min(ready, key=key)
    return min(ready, key=lambda i: runtime.get(i, 1e9))
