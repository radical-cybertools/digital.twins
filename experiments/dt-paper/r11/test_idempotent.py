#!/usr/bin/env python3
"""R11 logic test (no TF, no GPU): every xGFabric twin task that creates its
task directory can run twice into the same playground, as it does when the
task dispatcher requeues the tasks of a lost endpoint.

For each task entry's directory registration (simulation, PINN, FNO and the
three PCR stages, as their `register_task` calls are written in tasks/), it
calls `register_task` once, leaves partial output behind, calls it again with
the same arguments, and checks: no exception, a fresh, empty task directory
for the second attempt, and the first attempt's output kept under
<task_dir>.attempt-1.  Inference directories (exist_ok=True, shared by every
call) must stay as they are.

    python3 r11/test_idempotent.py <xGFabric checkout>
"""
import os
import sys
import tempfile


def main(xgf):
    sys.path.insert(0, xgf)
    import utils_architecture as ua

    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as pg:
        calls = [  # (agent, investigator, task, number), as in tasks/*/main.py
            ("WindField", "", "sim", 3),         # do_simulation
            ("WindField", "pinn", "", 0),        # do_pinn train
            ("WindField", "fno", "", 0),         # do_fno train
            ("WindField", "pcr", "", 1),         # do_pcr stages (same shape)
            ("", "", "DavisWind", 0),            # davis
        ]
        for agent, inv, task, num in calls:
            env = {"PLAYGROUND_DIR": pg}
            first = ua.register_task(dict(env), agent, inv, task, num)
            os.chdir(cwd)
            with open(os.path.join(first["OUTPUT_DIR"], "partial.bin"), "w") as f:
                f.write("half")
            second = ua.register_task(dict(env), agent, inv, task, num)
            os.chdir(cwd)
            tdir = os.path.dirname(second["OUTPUT_DIR"])
            assert second["OUTPUT_DIR"] == first["OUTPUT_DIR"], (first, second)
            assert os.listdir(second["OUTPUT_DIR"]) == [], os.listdir(second["OUTPUT_DIR"])
            kept = os.path.join(tdir + ".attempt-1", "results", "partial.bin")
            assert os.path.isfile(kept), kept
            third = ua.register_task(dict(env), agent, inv, task, num)
            os.chdir(cwd)
            assert os.path.isdir(tdir + ".attempt-2"), "third attempt keeps the second"
            print(f"ok  {tdir[len(pg):]}: rerun x2, attempts kept")

        # inference dirs: shared, exist_ok=True, never moved aside
        env = {"PLAYGROUND_DIR": pg}
        a = ua.register_task(dict(env), "WindField", "fno", "INFERENCE", "", exist_ok=True)
        os.chdir(cwd)
        open(os.path.join(a["OUTPUT_DIR"], "keep"), "w").close()
        b = ua.register_task(dict(env), "WindField", "fno", "INFERENCE", "", exist_ok=True)
        os.chdir(cwd)
        assert os.path.isfile(os.path.join(b["OUTPUT_DIR"], "keep"))
        assert not os.path.exists(os.path.dirname(a["OUTPUT_DIR"]) + ".attempt-1")
        print("ok  inference dirs untouched")
    print("ok")


if __name__ == "__main__":
    main(sys.argv[1])
