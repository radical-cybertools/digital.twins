#!/usr/bin/env python3
"""Round 9 per-hop tracer: monkeypatch, then run an unchanged script.

    R9_HOPTRACE_DIR=DIR python r9/hoptrace.py $(command -v radical-orbit-broker.py) ARGS...
    R9_HOPTRACE_DIR=DIR dragon -s python r9/hoptrace.py $(command -v radical-orbit-endpoint.py) ARGS...

Harness only (the r8/frame_counter.py pattern).  Wraps the points the
existing radical.prof events lack (names checked against orbit 2250147 and
rhapsody 5abecd6), records `time.time()` plus ids into an in-memory deque;
a daemon thread appends the deque to DIR/hop-<host>-<pid>.csv once a second.
No file I/O on any event loop, no subprocesses (multiprocessing.Pipe is None
under Dragon).  A point that does not exist in this process (broker-only
classes in an endpoint, or the reverse) is skipped and listed in the CSV
header comment.

CSV columns: t, point, phase (in|out|at), key, extra
  key   corr_id, event seq, or task uid (one row per uid for batch points)
  extra a short free field (method+path, state, t0/pid of a return value)
"""

import collections
import functools
import importlib
import inspect
import os
import runpy
import socket
import sys
import threading
import time

_DIR = os.environ.get("R9_HOPTRACE_DIR")
_Q = collections.deque()
_skipped = []
_patched = []


def rec(point, phase, key="", extra=""):
    _Q.append((time.time(), point, phase, key, extra))


def _rv_info(p):
    """t0/pid of a task's return value, when it is a plain dict."""
    rv = p.get("return_value") if isinstance(p, dict) else None
    if isinstance(rv, dict) and "t0" in rv:
        return f"t0={rv.get('t0')};pid={rv.get('pid')}"
    return ""


def _uids(obj, depth=0, out=None):
    """(uid, state, rv-info) of every dict with a 'uid' below obj."""
    out = [] if out is None else out
    if depth > 4:
        return out
    if isinstance(obj, dict):
        if "uid" in obj:
            out.append((str(obj["uid"]), str(obj.get("state", "")), _rv_info(obj)))
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _uids(v, depth + 1, out)
    elif isinstance(obj, list):
        for v in obj:
            _uids(v, depth + 1, out)
    return out


# --- what each point records -------------------------------------------------

def k_route_request(args):
    raw = args[2]
    return [(raw.get("corr_id") or "", f"{raw.get('method')} {raw.get('path', '')[:120]}")]


def k_dispatch(args):
    raw = args[2]
    return [(raw.get("corr_id") or "", raw.get("path", "")[:120])]


def k_ingest(args):
    raw = args[2]
    us = _uids(raw.get("data"))
    if not us:
        return [(str(raw.get("seq", "")), f"topic={raw.get('topic')}")]
    return [(u, f"topic={raw.get('topic')};state={s};{x}") for u, s, x in us]


def k_send_batch(args):
    return [(str(t.get("uid", "")), "") for t in (args[1] or []) if isinstance(t, dict)]


def k_submit_tasks(args):
    return [(str(t.get("uid", "")), "") for t in (args[1] or []) if isinstance(t, dict)]


def k_dn_send(args):
    return [(str(getattr(args[2], "uid", "")), "")]


def k_dn_on_done(args):
    m = args[1]
    return [(str(m[2]) if len(m) > 2 else "", f"ok={m[3] if len(m) > 3 else ''}")]


def k_queue_notification(args):
    p = args[1]
    return [(str(p.get("uid", "")), f"state={p.get('state')};{_rv_info(p)}")]


def k_flush(args):
    return [("", f"n={len(getattr(args[0], '_notify_buf', []) or [])}")]


POINTS = [
    # (module, class, method, point name, key fn, phases)
    ("radical.orbit.broker", "Broker", "_route_request", "broker_route_request", k_route_request, "in"),
    ("radical.orbit.broker", "Broker", "_dispatch_to_host", "broker_dispatch_to_host", k_dispatch, "out"),
    ("radical.orbit.broker_events", "EventRouter", "ingest", "broker_event_ingest", k_ingest, "in"),
    ("rhapsody.backends.execution.orbit", "OrbitExecutionBackend", "_send_batch",
     "rh_orbit_send_batch", k_send_batch, "both"),
    ("radical.orbit.plugin_rhapsody", "RhapsodySession", "submit_tasks",
     "ep_submit_tasks", k_submit_tasks, "both"),
    ("rhapsody.backends.execution.dragon_native", "DragonNativeExecutionBackend", "_send",
     "dn_send", k_dn_send, "in"),
    ("rhapsody.backends.execution.dragon_native", "DragonNativeExecutionBackend", "_on_done",
     "dn_on_done", k_dn_on_done, "in"),
    ("radical.orbit.plugin_rhapsody", "RhapsodySession", "_queue_notification",
     "ep_queue_notification", k_queue_notification, "in"),
    ("radical.orbit.plugin_rhapsody", "RhapsodySession", "_flush_notifications",
     "ep_flush_notifications", k_flush, "in"),
]


def _wrap(fn, point, keyfn, phases):
    def emit(phase, args):
        try:
            for key, extra in keyfn(args):
                rec(point, phase, key, extra)
        except Exception as exc:  # never break the traced process
            rec(point, phase, "", f"keyerr={type(exc).__name__}")

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def aw(*args, **kw):
            al = args + tuple(kw.values())  # keyword-passed arguments in order
            emit("in" if phases != "out" else "at", al)
            try:
                return await fn(*args, **kw)
            finally:
                if phases in ("both", "out"):
                    emit("out", al)
        return aw

    @functools.wraps(fn)
    def sw(*args, **kw):
        al = args + tuple(kw.values())
        if phases != "out":
            emit("in", al)
        try:
            return fn(*args, **kw)
        finally:
            if phases in ("both", "out"):
                emit("out", al)
    return sw


def install():
    for mod, cls, meth, point, keyfn, phases in POINTS:
        try:
            c = getattr(importlib.import_module(mod), cls)
            setattr(c, meth, _wrap(getattr(c, meth), point, keyfn, phases))
            _patched.append(point)
        except Exception as exc:
            _skipped.append(f"{point} ({type(exc).__name__})")


def _dump():
    os.makedirs(_DIR, exist_ok=True)
    path = os.path.join(_DIR, f"hop-{socket.gethostname()}-{os.getpid()}.csv")
    with open(path, "a") as f:
        f.write(f"# argv={' '.join(sys.argv)[:300]}\n# patched={','.join(_patched)}\n"
                f"# skipped={','.join(_skipped)}\nt,point,phase,key,extra\n")
        f.flush()
        while True:
            time.sleep(1)
            rows = []
            while _Q:
                rows.append(_Q.popleft())
            if rows:
                f.write("".join(f"{t:.6f},{p},{ph},{k},{x.replace(',', ';')}\n"
                                for t, p, ph, k, x in rows))
                f.flush()


if __name__ == "__main__":
    # only in the traced process itself: a spawned child that re-imports
    # __main__ as __mp_main__ gets neither patches nor a dump thread
    if _DIR:
        install()
        threading.Thread(target=_dump, daemon=True, name="r9-hoptrace").start()
    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    runpy.run_path(script, run_name="__main__")
