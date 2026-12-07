#!/usr/bin/env python3
"""Close the DT session of an R11 run on the broker (its twins, then the
session; the task dispatcher tears its pool down and cancels its pilots).
run_r11.sh calls it on every exit, so an aborted run (client killed,
service job cancelled) leaves no live pool that keeps submitting pilots.

    python3 r11/close_session.py RESULTS_JSON
"""
import json
import sys

from radical.orbit import EndpointRuntime
import digitaltwin.service  # noqa: F401  (registers the dt client plugin)

try:
    sid = json.load(open(sys.argv[1])).get("sid")
except Exception as exc:
    print(f"close_session: no sid ({exc})")
    sys.exit(0)
if not sid:
    print("close_session: no sid recorded")
    sys.exit(0)
rt = EndpointRuntime()
rt.start(wait=True)
try:
    dt = rt.get_plugin("broker", "dt", sid=sid)
    for t in dt.twin_list():
        dt.twin_close(t["twin_id"])
    dt.unregister_session()
    print(f"close_session: {sid} closed")
except Exception as exc:
    print(f"close_session: {sid}: {type(exc).__name__}: {exc}")
finally:
    rt.stop()
