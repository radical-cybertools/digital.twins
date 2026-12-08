#!/usr/bin/env python3
"""Paper figures from the committed results.

Reads the result JSON under ``experiments/dt-paper/results/`` and writes one
PDF per figure to ``--out``, plus ``manifest.json`` (source files and the
digital_twins commit of every figure).  Only the paper stack is plotted
(rounds 2, 2b and 2c, see ``STACK.md``); round-1 results (asyncflow 0.5.1)
are not.  P8a's surrogate costs are the exception: they do not depend on
the stack.

Every point is the median over repeats; error bars span min to max.

    python3 experiments/dt-paper/plots/make_figures.py --out <paper>/figures
"""

import argparse
import glob
import gzip
import json
import os
import statistics
import subprocess

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.normpath(os.path.join(HERE, "..", "results"))

ROWS = ["bare", "investigator", "agent"]
# one color code for every figure: grey = a baseline without the DT (dark:
# the plain task, light: the hand-wired workflow), blue / orange = the DT
# (investigator / agent), light blue = a second DT variant or a remote path
BASE = "#4a4a4a"
BASE_LIGHT = "#a8a8a8"
DT_A = "#2a78d6"
DT_B = "#eb6834"
DT_C = "#86b7ee"
COLORS = {
    "bare": BASE,
    "investigator": DT_A,
    "agent": DT_B,
    "dt": DT_A,
    "extra": DT_C,
}
LABELS = {"bare": "bare AsyncFlow", "xgf": "hand-wired (xGFabric)"}
# where a figure compares machines: one colour per resource, one marker per
# use case (line plots), in every figure
HW = {"B200": "#7b4fb3", "A100": DT_A, "CPU": DT_C}
MARK = {"WindField": "o", "MATEY": "s", "campaign": "D"}
# the MATEY twin's results (StellarAI B200, Perlmutter A100), three runs each
FUSION_B200 = "fusion/stellarai-reps-summary.json"
FUSION_A100 = "fusion/perlmutter-metrics-all.json"
FUSION_RUNS = ("rep1", "rep2", "rep3")
DASHED = set()  # series drawn dashed by lines()
# IEEE conference (CCGrid) layout: a column figure is 3.5 in wide, a
# full-width one (figure*) 7.16 in; FIG_WIDTH / FIG_WIDE_WIDTH or --width
# / --wide-width override them (e.g. 4.8 for the old article class)
WIDTH = float(os.environ.get("FIG_WIDTH", "3.5"))
WIDE_WIDTH = float(os.environ.get("FIG_WIDE_WIDTH", "7.16"))

plt.rcParams.update(
    {
        "font.size": 8,
        "axes.titlesize": 8,
        "axes.labelsize": 8,
        "legend.fontsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": "#dddddd",
        "grid.linewidth": 0.5,
        "pdf.fonttype": 42,
        "savefig.bbox": "tight",
    }
)


class Sources:
    """Records which result files each figure reads."""

    def __init__(self):
        self.used = {}
        self.current: str | None = None

    def load(self, pattern):
        files = sorted(glob.glob(os.path.join(RES, pattern)))
        assert files, f"no results match {pattern}"
        self.used.setdefault(self.current, []).extend(
            os.path.relpath(f, RES) for f in files
        )
        return [json.load((gzip.open if f.endswith(".gz") else open)(f, "rt"))
                for f in files]

    def lines(self, pattern):
        """All records of the JSON-lines files matching *pattern*."""
        files = sorted(glob.glob(os.path.join(RES, pattern)))
        assert files, f"no results match {pattern}"
        self.used.setdefault(self.current, []).extend(
            os.path.relpath(f, RES) for f in files
        )
        return [json.loads(ln) for f in files for ln in open(f) if ln.strip()]


SRC = Sources()


def spread(values):
    """Median and the distances to min and max, for errorbar()."""
    m = statistics.median(values)
    return m, m - min(values), max(values) - m


def p10_p90(values):
    """Median and the distances to the 10th and 90th percentile."""
    q = statistics.quantiles(values, n=10)
    m = statistics.median(values)
    return m, m - q[0], q[-1] - m


def logscale(ax):
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5)))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))


def bars(ax, cats, series, log=False, err=spread, labels=False, pack=False):
    """Grouped bars; *series* maps a name to a list of value lists.

    With *pack*, a category's bars are centred on it without gaps for the
    series it lacks."""
    n = len(series)
    w = 0.8 / n
    present = [[nm for nm, v in series.items() if v[j]] for j in range(len(cats))]
    if pack:
        w = 0.8 / max(len(p) for p in present)
    for i, (name, vals) in enumerate(series.items()):
        if pack:
            xs = [
                j + (p.index(name) - (len(p) - 1) / 2) * w if name in p else j
                for j, p in enumerate(present)
            ]
        else:
            xs = [j + (i - (n - 1) / 2) * w for j in range(len(cats))]
        keep = [j for j, v in enumerate(vals) if v]  # empty: no bar
        st = [err(vals[j]) for j in keep]
        ax.bar(
            [xs[j] for j in keep],
            [s[0] for s in st],
            w * 0.92,
            label=LABELS.get(name, name),
            color=COLORS.get(name, COLORS["extra"]),
            yerr=[[s[1] for s in st], [s[2] for s in st]],
            error_kw={"elinewidth": 0.6, "capsize": 1.5},
        )
        if labels:
            for j, st_j in zip(keep, st):
                v = st_j[0]
                ax.annotate(
                    f"{v:.0f}" if v >= 10 else f"{v:.2g}",
                    (xs[j], v + st_j[2]),
                    ha="center",
                    va="bottom",
                    fontsize=6,
                    xytext=(0, 1),
                    textcoords="offset points",
                )
    ax.set_xticks(range(len(cats)), cats)
    if log:
        logscale(ax)


def lines(ax, xs, series, log=False):
    """Lines with min-max error bars; *series* maps a name to value lists."""
    for name, vals in series.items():
        st = [spread(v) for v in vals]
        ax.errorbar(
            range(len(xs)),
            [s[0] for s in st],
            yerr=[[s[1] for s in st], [s[2] for s in st]],
            label=LABELS.get(name, name),
            color=COLORS.get(name, COLORS["extra"]),
            linestyle="--" if name in DASHED else "-",
            marker="o",
            markersize=3,
            linewidth=1.2,
            elinewidth=0.6,
            capsize=1.5,
        )
    ax.set_xticks(range(len(xs)), xs)
    if log:
        logscale(ax)


def row_values(runs, key):
    return {r: [run["rows"][r][key] for run in runs] for r in ROWS}


XGF = "xgf"  # round 3's hand-wired xGFabric-style row
COLORS[XGF] = BASE_LIGHT


def solo(pattern):
    """Round 3 runs each row in its own process: {row: [run, ...]}."""
    return {r: SRC.load(pattern.format(row=r)) for r in [*ROWS, XGF]}


def later_bursts(run, row):
    """req/s of a run's bursts 2-5, median: the first burst warms up."""
    r = run["rows"][row]
    return statistics.median(r["concurrent"] / b for b in r["bursts_s"][1:])


# ---------------------------------------------------------------- figures


def fig_e1_paths(fig):
    """E1: p50 per request and burst throughput, local pool to radical.3.

    Round 8d (D1): dragon_native, no-op tasks, each row (xgf included) in
    its own process, 5 repeats; p50 from each c=500 run's sequential part,
    throughput the median of its bursts 2-5.  radical.3 client: 3 repeats,
    c=1.  Service: round 8d D2, a twin in radical.3's DT plugin
    (R8Investigator) on a dragon_native endpoint, both dragon_native orders.
    """
    local = solo("r8d/d1/insitu-local-dragon-c500-solo-{row}-r*-stack-*.json")
    cross = solo("r8d/d1/insitu-orbit-dragon-c500-solo-{row}-r*-stack-*.json")
    remote = SRC.load("r8d/d1/insitu-remote-dragon-c1-r*-stack-*.json")
    service = SRC.load("r8d/d2/service-split-dragon_native-o*-stack-*.json")

    ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [4, 2.4]})
    cats = [
        "local\npool",
        "ORBIT\ncross-node",
        "remote broker\nclient",
        "remote broker\nservice",
    ]
    svc = [rep["p50_ms"] for run in service for rep in run["repeats"]]
    p50 = {
        r: [
            [run["rows"][r]["p50_ms"] for run in local[r]],
            [run["rows"][r]["p50_ms"] for run in cross[r]],
            row_values(remote, "p50_ms")[r] if r in ROWS else [],
            # the service twin runs an investigator (R8Investigator): DT colour
            svc if r == "investigator" else [],
        ]
        for r in [*ROWS, XGF]
    }
    bars(ax1, cats, p50, log=True)
    ax1.set_ylabel("p50 latency per request [ms]")
    ax1.set_title("(a) latency, sequential")
    fig.legend(
        *ax1.get_legend_handles_labels(),
        loc="outside upper center",
        ncol=4,
        frameon=False,
    )

    burst = {
        r: [
            [later_bursts(run, r) for run in local[r]],
            [later_bursts(run, r) for run in cross[r]],
        ]
        for r in [*ROWS, XGF]
    }
    bars(ax2, ["local\npool", "ORBIT\ncross-node"], burst)
    ax2.set_ylabel("throughput, c=500 [req/s]")
    ax2.set_title("(b) under load")


def fig_e1_pool(fig):
    """E1: burst throughput by process pool size, local pool, c=500.

    Round 3c V1: all rows in one process, five bursts each, the median of
    bursts 2-5 (a single burst depends on where the client's garbage
    collector runs, round 3b U4)."""
    pools = [1, 2, 4, 8, 16, 32, 64, 128, 256]
    vals = {r: [] for r in ROWS}
    for w in pools:
        runs = SRC.load(f"r3c/v1/insitu-pm-pool{w}-c500-r*-stack-r3c-*.json")
        for r in ROWS:
            vals[r].append([later_bursts(run, r) for run in runs])
    ax = fig.subplots()
    lines(ax, [str(w) for w in pools], vals)
    ax.set_xlabel("process pool size")
    ax.set_ylabel("throughput, c=500 [req/s]")
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False)


def fig_e1_exsitu(fig):
    """E1 ex-situ: learner throughput by window size, bare vs through DT."""
    runs = SRC.load("r3b/u5/exsitu-pm-pool8-r*-stack-r3b-*.json")
    sizes = runs[0]["batch_sizes"]
    names = {
        "bare": "bare ROSE learner",
        "zmq": "bare, behind the ZMQ hop",
        "dt": "through DT",
        "dt-batched": "through DT, window as one message",
    }
    COLORS.update(
        {
            names["bare"]: BASE,
            names["zmq"]: BASE_LIGHT,
            names["dt"]: DT_A,
            names["dt-batched"]: DT_C,
        }
    )
    vals = {
        names[row]: [
            [run["rows"][row]["msg_per_s"][i] for run in runs]
            for i in range(len(sizes))
        ]
        for row in names
    }
    ax = fig.subplots()
    lines(ax, [str(s) for s in sizes], vals, log=True)
    ax.set_xlabel("samples per window")
    ax.set_ylabel("learner throughput [samples/s]")
    ax.legend(frameon=False)


def fig_e2(fig):
    """Inputs per twin: joined streams, and agents per twin (round 9 R9-4,
    stack 47b5cde, three runs; pure stream path, no engine)."""
    ax2, ax3 = fig.subplots(1, 2)
    join = SRC.load("r9/inputs/join-pm-r*-stack-r9-*.json")
    ks = sorted(join[0]["max_sustainable"], key=int)
    ins = [[run["max_sustainable"][k]["inputs_per_s"] for run in join] for k in ks]
    lines(ax2, ks, {"dt": ins})
    ax2.set_xlabel("joined input streams")
    ax2.set_ylabel("max sustainable [inputs/s]")
    ax2.set_ylim(bottom=0)
    ax2.set_title("(a) joined streams")

    ms = [1, 2, 4, 8, 16]
    COLORS.update({"side by side": DT_A, "chained": DT_B})
    agents = {}
    for label, mode in (("side by side", "side"), ("chained", "chain")):
        runs = SRC.load(f"r9/inputs/agents-{mode}-pm-r*-stack-r9-*.json")
        agents[label] = [
            [run["max_sustainable"][f"{mode}-{m}"]["inputs_per_s"] for run in runs]
            for m in ms
        ]
    lines(ax3, [str(m) for m in ms], agents)
    ax3.set_xlabel("agents in one twin")
    ax3.set_ylim(bottom=0)
    ax3.set_title("(b) agents")
    fig.legend(*ax3.get_legend_handles_labels(), loc="outside lower center", ncol=2,
               frameon=False, fontsize=6.5, title="agents in one twin:",
               title_fontsize=6.5)


def fig_e4_swap(fig):
    """E4: hot-swap turnaround, and inference while models are published
    (round 8c C4, dragon_native, stack a64effc)."""
    configs = [
        ("local\nc=1", "r8c/c4/swap-local-dragon-c1-r*-stack-r8c-*.json"),
        ("local\nc=50", "r8c/c4/swap-local-dragon-c50-r*-stack-r8c-*.json"),
        ("ORBIT\nc=1", "r8c/c4/swap-orbit-dragon-c1-r*-stack-r8c-*.json"),
        ("ORBIT\nc=50", "r8c/c4/swap-orbit-dragon-c50-r*-stack-r8c-*.json"),
    ]
    ax1, axp, ax2 = fig.subplots(1, 3, gridspec_kw={"width_ratios": [4, 3, 3]})
    COLORS["turnaround"] = DT_A
    bars(
        ax1,
        [c for c, _ in configs],
        {
            "turnaround": [
                [r["turnaround"]["p50_ms"] for r in SRC.load(p)] for _, p in configs
            ]
        },
        log=True,
        labels=True,
    )
    ax1.set_ylabel("to first answer, p50 [ms]")
    ax1.set_title("(a) component swap")

    # publish to first answer with the new model; the publish interval
    # (1 s, 100 ms, 10 ms) makes no difference, so its points are pooled
    paths = [
        ("local", "r8c/c4/update-local-dragon-r*-stack-r8c-*.json"),
        ("ORBIT", "r8c/c4/update-orbit-dragon-r*-stack-r8c-*.json"),
        ("remote\nbroker", "r8c/c4/update-remote-dragon-r*-stack-r8c-*.json"),
    ]
    COLORS["model update"] = DT_A
    bars(
        axp,
        [c for c, _ in paths],
        {
            "model update": [
                [p["answered"]["p50_ms"] for r in SRC.load(pt) for p in r["points"]]
                for _, pt in paths
            ]
        },
        log=True,
        labels=True,
    )
    axp.set_title("(b) model update")
    for ax in (ax1, axp):
        ax.tick_params(axis="x", labelsize=6)

    dip = SRC.load("r8c/c4/dip-local-dragon-c50-r*-stack-r8c-*.json")
    pub = SRC.load("r8c/c4/publish-local-dragon-c1-r*-stack-r8c-*.json")
    rates = [1.0, 10.0, 100.0]
    COLORS.update({"c=1": DT_A, "c=50": DT_C})

    def ratio(runs):
        return [
            [
                p["req_per_s_x_rate0"]
                for r in runs
                for p in r["points"]
                if p["rate_target"] == rate
            ]
            for rate in rates
        ]

    bars(ax2, ["1", "10", "100"], {"c=1": ratio(pub), "c=50": ratio(dip)})
    ax2.set_ylim(0, 1.15)
    ax2.set_xlabel("model updates / s")
    ax2.set_ylabel("throughput vs no updates")
    ax2.set_title("(c) while updating")
    ax2.set_ylim(0, 1.45)
    ax2.legend(frameon=False, ncol=2, loc="upper center", fontsize=6.5)


def _outcomes(run):
    dead = paused = hit = ok = 0
    for k in run["kills"]:
        if k.get("sibling_after_ok") is False:
            dead += 1
        elif k["sibling_answered"] < k["sibling_probes"]:
            paused += 1
        elif "submit" in (k.get("last_error") or ""):
            hit += 1
        else:
            ok += 1
    return dead, paused, hit, ok


def fig_e5(fig):
    """E5: in-situ inference while a learning endpoint dies, and recovery
    (round 8 R8-5: dragon_native on both endpoints, CPU cluster, 10 kills of
    the learning endpoint's whole Dragon runtime).  Recovery adds the MATEY
    twin's T6 (learning endpoint on RHAPSODY's concurrent backend, 3 kills
    in each of 3 runs per machine, pooled)."""
    ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [3, 2]})
    run = SRC.load("r8/r8-5/endpoint-loss-*-stack-r8-*.json")[0]
    # every probe from a kill until the endpoint is back, by twin: the twin
    # whose learning endpoint died, and its sibling in the same session
    twins = [("learner", "twin that lost\nits learner"), ("sibling", "sibling twin")]
    rtts, counts = [], []
    for key, _ in twins:
        probes = [p for k in run["kills"] for p in k.get("probes", []) if p["twin"] == key]
        rtts.append([p["rtt"] * 1e3 for p in probes if p["ok"]])
        counts.append((sum(p["ok"] for p in probes), len(probes)))
    COLORS["in-situ inference"] = HW["CPU"]
    bars(ax1, [lab for _, lab in twins], {"in-situ inference": rtts}, err=p10_p90)
    ax1.set_ylim(0, 1.2 * max(statistics.median(r) for r in rtts))
    for j, (ok, n) in enumerate(counts):
        ax1.annotate(f"{ok}/{n} answered", (j, 1.0), xycoords=("data", "axes fraction"),
                     ha="center", va="top", fontsize=6)
    ax1.set_ylabel("latency while the endpoint\nis lost, p50 [ms]")
    ax1.set_title("(a) in-situ inference")

    keys = [
        ("detect_s", "loss\nreported"),
        ("endpoint_up_s", "endpoint\nback"),
        ("resume_s", "learning\nresumed"),
        ("attach_s", "client\nreattach"),
    ]

    def per_kill(key):
        items = run["reattaches"] if key == "attach_s" else run["kills"]
        return [k[key] for k in items if k.get(key) is not None]

    b200 = SRC.load(FUSION_B200)[0]["T6"]
    a100 = SRC.load(FUSION_A100)[0]
    matey = {
        "MATEY, B200": [b200[r] for r in FUSION_RUNS],
        # rep3's T6 is the passing rerun; T6_failed_original is not plotted
        "MATEY, A100": [a100[r]["T6"] for r in FUSION_RUNS],
    }
    series = {"WindField, CPU": [per_kill(k) for k, _ in keys]}
    for name, runs in matey.items():
        series[name] = [
            [v for t6 in runs for v in t6[k]] if k in ("detect_s", "resume_s") else []
            for k, _ in keys
        ]
    COLORS.update({"WindField, CPU": HW["CPU"], "MATEY, B200": HW["B200"],
                   "MATEY, A100": HW["A100"]})
    bars(ax2, [lab for _, lab in keys], series, log=True, labels=True, pack=True)
    ax2.yaxis.set_major_locator(LogLocator(subs=(1,)))  # decades only
    ax2.set_ylim(0.01, 20000)
    ax2.set_ylabel("time [s]")
    ax2.set_title("(b) recovery")
    ax2.legend(frameon=False, fontsize=6.5, loc="upper left", borderaxespad=0.1)


def fig_e6(fig):
    """E6: WindField surrogate cost (in-process), with the MATEY twin's T1
    beside it (one call as a function task through the twin, client time,
    B200 and A100, 3 runs each), and WindField latency through the twin."""
    ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [5, 4]})
    cats, series = [], {"B200 GPU": [], "A100 GPU": [], "CPU node": []}
    for model in ("pinn", "fno"):
        for what, key in (("warm", "warm_field_s"), ("reload", "reload_field_s")):
            cats.append(f"{model.upper()}\n{what}")
            series["B200 GPU"].append([])
            series["A100 GPU"].append(
                [
                    r[key]["median"] * 1e3
                    for r in SRC.load(f"p8/surrogate-{model}-gpu-r*-dbg.json")
                ]
            )
            series["CPU node"].append(
                [
                    r[key]["median"] * 1e3
                    for r in SRC.load(f"p8/surrogate-{model}-cpu-r*-cpu3.json")
                ]
            )
    b200 = SRC.load(FUSION_B200)[0]["T1"]
    a100 = SRC.load(FUSION_A100)[0]
    for what in ("warm", "reload"):
        cats.append(f"MATEY\n{what}")
        series["B200 GPU"].append([b200[r][f"{what}_ms"] for r in FUSION_RUNS])
        series["A100 GPU"].append([a100[r]["T1"][f"{what}_ms"] for r in FUSION_RUNS])
        series["CPU node"].append([])
    COLORS.update({"B200 GPU": HW["B200"], "A100 GPU": HW["A100"],
                   "CPU node": HW["CPU"]})
    bars(ax1, cats, series, log=True, pack=True)
    ax1.axvline(3.5, color=BASE_LIGHT, linestyle=":", linewidth=1.0)
    ax1.text(3.6, 1.0, "through\nthe twin", transform=ax1.get_xaxis_transform(),
             fontsize=6, color=BASE, va="top")
    ax1.set_ylabel("per call [ms]")
    ax1.set_title("(a) surrogate call")
    ax1.legend(frameon=False, loc="upper left")

    # (b) round 8 R8-E: one answer through the twin on dragon_native, split
    # into its parts (medians per part over all probes of 3 runs per variant)
    parts = [
        ("framework in", None, DT_A),
        ("tar extract", "extract_s", BASE_LIGHT),
        ("model reload", "reload_s", BASE),
        ("field", "field_s", DT_C),
        ("other in task", None, "#cfcfcf"),
        ("framework out", None, DT_B),
    ]
    rows = []
    for var, vlabel in (("warm0", "reload"), ("warm1", "warm")):
        probes = [
            p
            for run in SRC.load(f"r8/r8-e/{var}/twin-r*-stack-r8-*.json")
            for p in run["probes"]
            if not p.get("error") and p.get("task")
        ]
        for arch in ("pinn", "fno"):
            ps = [p for p in probes if p.get("arch") == arch]

            def med(xs):
                xs = [x for x in xs if x is not None]
                return statistics.median(xs) * 1e3 if xs else 0.0

            t = [p["task"] for p in ps]
            inside = med([x["task_end"] - x["task_start"] for x in t])
            vals = {
                "framework in": med([x["task_start"] - p["t_send"] for p, x in zip(ps, t)]),
                "framework out": med([p["t_recv"] - x["task_end"] for p, x in zip(ps, t)]),
            }
            for label, key, _ in parts:
                if key:
                    vals[label] = med([x.get(key) for x in t])
            vals["other in task"] = max(
                0.0, inside - sum(vals[k] for k in ("tar extract", "model reload", "field"))
            )
            rows.append((f"{arch.upper()} {vlabel}", vals))
    ys = list(range(len(rows)))[::-1]
    left = [0.0] * len(rows)
    for label, _, color in parts:
        widths = [vals[label] for _, vals in rows]
        ax2.barh(ys, widths, left=left, color=color, height=0.6, label=label)
        left = [lft + w for lft, w in zip(left, widths)]
    for y, total in zip(ys, left):
        ax2.text(total + 10, y, f"{total:.0f}", va="center", fontsize=6)
    ax2.set_yticks(ys, [name for name, _ in rows])
    ax2.set_xlabel("one answer [ms]")
    ax2.set_xlim(0, max(left) * 1.15)
    ax2.grid(axis="x", color="#dddddd", linewidth=0.5)
    ax2.grid(axis="y", visible=False)
    ax2.set_title("(b) through the twin, A100")
    ax2.legend(frameon=False, fontsize=6.5, loc="lower right")


def fig_e3_sites(fig):
    """E3: one twin on N sites, DT service vs hand-wired, req/s (round 5,
    CPU-bound work model; across facilities with 64 client threads)."""
    loaded = {}
    for label, pattern in (
        ("DT, one site each", "r5/cpu5/sites-spread-*-r5-*.json"),
        ("DT, all on one site", "r5/cpu5/sites-one-*-r5-*.json"),
        ("hand-wired, one site each", "r5/cpu5/xgf-spread-*-r5-*.json"),
        ("hand-wired, all on one site", "r5/cpu5/xgf-one-*-r5-*.json"),
    ):
        loaded[label] = SRC.load(pattern)
    # the N values every series measured
    ns = sorted(
        set.intersection(
            *(
                {p["n"] for r in runs for p in r["points"] if "error" not in p}
                for runs in loaded.values()
            )
        )
    )
    series = {
        label: [
            [
                p["req_per_s_bursts_2_5"]
                for r in runs
                for p in r["points"]
                if p.get("n") == n and "error" not in p
            ]
            for n in ns
        ]
        for label, runs in loaded.items()
    }
    COLORS.update(
        {
            "DT, one site each": DT_A,
            "DT, all on one site": DT_C,
            "hand-wired, one site each": BASE,
            "hand-wired, all on one site": BASE_LIGHT,
        }
    )
    DASHED.update({"hand-wired, one site each", "hand-wired, all on one site"})
    ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [3, 2]})
    lines(ax1, [str(n) for n in ns], series)
    ax1.set_xlabel("investigators (sites)")
    ax1.set_ylabel("throughput [req/s]")
    ax1.set_ylim(bottom=0)
    ax1.set_title("(a) Perlmutter nodes")
    fig.legend(
        *ax1.get_legend_handles_labels(),
        loc="outside lower center",
        ncol=2,
        frameon=False,
        fontsize=6,
    )

    # broker and DT service on radical.3, three Perlmutter sites, the fourth
    # on radical.3
    remote = SRC.load("r5/remote64/sites-spread-r*-r5-*.json")
    COLORS["DT, through radical.3"] = DT_A
    lines(
        ax2,
        [str(n) for n in ns],
        {
            "DT, through radical.3": [
                [
                    p["req_per_s_bursts_2_5"]
                    for r in remote
                    for p in r["points"]
                    if p.get("n") == n and "error" not in p
                ]
                for n in ns
            ]
        },
    )
    ax2.set_xlabel("investigators (sites)")
    ax2.set_ylim(bottom=0)
    ax2.set_title("(b) across facilities")


def _sites_points(pattern):
    """{n: [req/s per repeat]} from bench_sites results."""
    out = {}
    for run in SRC.load(pattern):
        for p in run["points"]:
            if "error" not in p and not p.get("n_errors"):
                out.setdefault(p["n"], []).append(p["req_per_s_bursts_2_5"])
    return out


def fig_sites(fig):
    """One twin on N sites, 120 ms CPU per request, 8 workers per site
    (round 8 R8-D, dragon_native), DT service vs hand-wired."""
    dt = _sites_points("r8/r8-d/sites-n*-r*-stack-r8-*.json")
    xgf = _sites_points("r8/r8-d/xgf-n*-r*-stack-r8-*.json")
    ns = sorted(dt)
    one = statistics.median(dt[1])
    ax1, ax2 = fig.subplots(1, 2)
    for ax, scale, ylabel in (
        (ax1, 1.0, "throughput [req/s]"),
        (ax2, 1.0 / one, "speedup against one site"),
    ):
        ax.plot(ns, [n * one * scale for n in ns], color=BASE_LIGHT,
                linestyle=":", linewidth=1.0, label="ideal")
        for label, pts, color, style in (
            ("DT service", dt, DT_A, "-"),
            ("hand-wired", xgf, BASE, "--"),
        ):
            xs = sorted(pts)
            st = [spread([v * scale for v in pts[n]]) for n in xs]
            ax.errorbar(xs, [v[0] for v in st],
                        yerr=[[v[1] for v in st], [v[2] for v in st]],
                        label=label, color=color, linestyle=style, marker="o",
                        markersize=3, linewidth=1.2, elinewidth=0.6, capsize=1.5)
        ax.set_xscale("log", base=2)
        ax.set_xticks(ns, [str(n) for n in ns])
        ax.set_xlabel("sites")
        ax.set_ylabel(ylabel)
        ax.set_ylim(bottom=0)
    ax1.set_title("(a) throughput")
    ax2.set_title("(b) speedup")
    ax1.legend(frameon=False)


def fig_twins(fig):
    """N twins in one experiment on one dragon_native engine, closed loop
    (round 8 R8-2, round 8c C2 points): throughput and the worst twin's
    p99; and WindField twins at 1 Hz (round 9 R9-6, stack 47b5cde, three
    runs): answer time against twins."""
    ax1, ax2, ax3 = fig.subplots(1, 3)
    series = (
        ("no-op", "r8/r8-2/engine-noop-one-r*-stack-r8-*.json", DT_A, "-"),
        ("20 ms", "r8/r8-2/engine-w20-one-r*-stack-r8-*.json", DT_B, "--"),
    )
    for label, pattern, color, style in series:
        rps, p99 = {}, {}
        for run in SRC.load(pattern):
            for p in run["points"]:
                if p.get("failed") or p.get("n_create_errors"):
                    continue
                rps.setdefault(p["twins"], []).append(p["req_per_s"])
                p99.setdefault(p["twins"], []).append(p["p99_ms_max"])
        xs = sorted(rps)
        for ax, pts in ((ax1, rps), (ax2, p99)):
            st = [spread(pts[n]) for n in xs]
            ax.errorbar(xs, [v[0] for v in st],
                        yerr=[[v[1] for v in st], [v[2] for v in st]],
                        label=label, color=color, linestyle=style, marker="o",
                        markersize=3, linewidth=1.2, elinewidth=0.6, capsize=1.5)
    # the closed-loop curve ran on stack 49bd91f; round 8c C2 (a64effc)
    # confirmed the same ceiling at 256 and 1,024 twins on the current stack
    for ax in (ax1, ax2):
        ax.set_xscale("log", base=4)
        ax.set_xticks(xs, [str(n) for n in xs])
        ax.minorticks_off()
        ax.set_xlabel("twins in one experiment")
    ax1.set_ylabel("throughput [req/s]")
    ax1.set_ylim(bottom=0)
    ax1.set_title("(a) throughput")
    ax1.legend(frameon=False, loc="lower right", fontsize=6.5, handlelength=1.5,
               bbox_to_anchor=(1.06, 0.0))
    ax2.axhline(1000, color=BASE_LIGHT, linestyle=":", linewidth=1.0)
    ax2.text(1, 1050, "break: 1 s", fontsize=6, color=BASE)
    logscale(ax2)
    ax2.set_ylabel("worst twin p99 [ms]")
    ax2.set_title("(b) tail latency")

    # (c) WindField twins at 1 Hz, all in one experiment (round 9 R9-6, stack
    # 47b5cde, 64-128 twins, three runs): the 1 Hz probe's p50 and p99
    # with the MATEY twin's T5 (one session on one node, per-twin rate as
    # given in the legend; 3 runs per machine)
    wf = ({}, {})
    for run in SRC.load("r9/windfield/windfield-on-r*-stack-r9-*.json.gz"):
        for p in run["points"]:
            if p.get("n_create_errors") or not p.get("probe"):
                continue
            wf[0].setdefault(p["twins"], []).append(p["probe"]["p50_ms"])
            wf[1].setdefault(p["twins"], []).append(p["probe"]["p99_ms"])
    b200, a100 = ({}, {}), ({}, {})
    t5 = SRC.load(FUSION_B200)[0]["T5"]
    pm = SRC.load(FUSION_A100)[0]
    for r in FUSION_RUNS:
        for p in t5[r]["points"]:
            b200[0].setdefault(p["twins"], []).append(p["p50_ms"])
            b200[1].setdefault(p["twins"], []).append(p["p99_ms"])
        for n, p in pm[r]["T5"]["levels"].items():
            a100[0].setdefault(int(n), []).append(p["p50"])
            a100[1].setdefault(int(n), []).append(p["p99"])
    curves = (
        ("WindField, CPU, 1 Hz", wf, HW["CPU"], MARK["WindField"]),
        ("MATEY, B200, 4 Hz", b200, HW["B200"], MARK["MATEY"]),
        ("MATEY, A100, 2 Hz", a100, HW["A100"], MARK["MATEY"]),
    )
    handles = []
    for label, (p50, p99), color, mark in curves:
        for pts, style in ((p50, "-"), (p99, "--")):
            ns = sorted(pts)
            st = [spread(pts[n]) for n in ns]
            ax3.errorbar(ns, [v[0] for v in st],
                         yerr=[[v[1] for v in st], [v[2] for v in st]],
                         color=color, linestyle=style, marker=mark,
                         markersize=3, linewidth=1.2, elinewidth=0.6, capsize=1.5)
        handles.append(Line2D([], [], color=color, marker=mark, markersize=3,
                              linewidth=1.2, label=label))
    handles += [
        Line2D([], [], color=BASE, linewidth=1.0, label="p50"),
        Line2D([], [], color=BASE, linewidth=1.0, linestyle="--", label="p99"),
    ]
    ax3.axhline(1000, color=BASE_LIGHT, linestyle=":", linewidth=1.0)
    ax3.set_xscale("log", base=2)
    ticks = [1, 2, 4, 8, 16, 32, 64, 128]
    ax3.set_xticks(ticks, [str(n) for n in ticks])
    ax3.minorticks_off()
    logscale(ax3)
    ax3.set_ylim(top=30000)
    ax3.set_xlabel("twins in one experiment")
    ax3.set_ylabel("answer time [ms]")
    ax3.set_title("(c) WindField and edge-plasma twins")
    ax3.legend(handles=handles, frameon=False, fontsize=5.5, loc="upper left",
               ncol=1, handlelength=1.8, borderaxespad=0.1)


def _pct(values, q):
    """The q-th percentile (0-100), linear interpolation."""
    xs = sorted(values)
    k = (len(xs) - 1) * q / 100
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _windfield_r9():
    """Round 9 R9-6 (WindField twins at 1 Hz, CPU nodes, three runs):
    {twins: [probe p50 ms per run]}, {twins: [probe p99 ms per run]}."""
    p50, p99 = {}, {}
    for run in SRC.load("r9/windfield/windfield-on-r*-stack-r9-*.json.gz"):
        for p in run["points"]:
            if p.get("n_create_errors") or not p.get("probe"):
                continue
            p50.setdefault(p["twins"], []).append(p["probe"]["p50_ms"])
            p99.setdefault(p["twins"], []).append(p["probe"]["p99_ms"])
    return p50, p99


def fig_timescales(fig):
    """One runtime from milliseconds to an hour: the three twins' time
    scales, range over runs (bar) and median (marker), by resource.

    WindField: answers through the twin on an A100 node (R10, pre-warmed
    workers, 3 runs of 20 min, PINN and FNO answers)
    and on CPU nodes (round 9 R9-6 at 64 twins, 1 Hz, synthetic tasks at
    WindField's measured costs, 3 runs); surrogate call in-process (P8,
    PINN and FNO pooled, 3 repeats); model update to first use (round 8c
    C4, local and ORBIT, CPU nodes); one training of a surrogate (R8-E,
    PINN and FNO, 16 simulations each, both variants).  MATEY: T1, T2 at
    2 Hz, T3, T7 (3 runs per machine).  Fusion simulation twin: the T8
    campaign (one run, one StellarAI node)."""
    hw_label = {"CPU": "CPU", "A100": "A100", "B200": "B200"}
    rows = []  # (label, {hw: [seconds]}, marker) or (heading, None, None)

    # ---- WindField
    a100 = {"p50": [], "p99": []}
    for run in SRC.load("r10-windfield-prewarm/twin-r*-62750379-stack-r10-*.json"):
        lat = [p["latency_s"] for p in run["probes"]
               if not p.get("error") and p.get("arch") in ("pinn", "fno")]
        a100["p50"].append(_pct(lat, 50))
        a100["p99"].append(_pct(lat, 99))
    cpu50, cpu99 = _windfield_r9()
    surr = {}  # PINN and FNO apart: one median marker per model
    for dev, suf, hw in (("cpu", "cpu3", "CPU"), ("gpu", "dbg", "A100")):
        for what in ("warm", "reload"):
            surr[(hw, what)] = tuple(
                [r[f"{what}_field_s"]["median"]
                 for r in SRC.load(f"p8/surrogate-{m}-{dev}-r*-{suf}.json")]
                for m in ("pinn", "fno")
            )
    update = [
        p["answered"]["p50_ms"] / 1e3
        for path in ("local", "orbit")
        for r in SRC.load(f"r8c/c4/update-{path}-dragon-r*-stack-r8c-*.json")
        for p in r["points"]
    ]
    train = [
        t["t1"] - t["t0"]
        for t in SRC.lines("r8/r8-e/warm*/timing-r*/train-*.jsonl")
        if t.get("model") in ("pinn", "fno")
    ]
    wf = MARK["WindField"]
    rows += [
        ("WindField", None, None),
        ("answer, p50", {"CPU": [v / 1e3 for v in cpu50[64]],
                         "A100": a100["p50"]}, wf),
        ("answer, p99", {"CPU": [v / 1e3 for v in cpu99[64]],
                         "A100": a100["p99"]}, wf),
        ("surrogate call, warm", {"CPU": surr[("CPU", "warm")],
                                  "A100": surr[("A100", "warm")]}, wf),
        ("surrogate call, reload", {"CPU": surr[("CPU", "reload")],
                                    "A100": surr[("A100", "reload")]}, wf),
        ("model update to first use", {"CPU": update}, wf),
        ("training a surrogate", {"A100": train}, wf),
    ]

    # ---- MATEY (B200: StellarAI, A100: Perlmutter, 3 runs each)
    b2 = SRC.load(FUSION_B200)[0]
    pm = SRC.load(FUSION_A100)[0]

    def t2(hz=2.0):
        out = {"B200": ([], []), "A100": ([], [])}
        for r in FUSION_RUNS:
            for p in b2["T2"][r]["points"]:
                if p["hz"] == hz:
                    out["B200"][0].append(p["p50_ms"] / 1e3)
                    out["B200"][1].append(p["p99_ms"] / 1e3)
            p = pm[r]["T2"]["rates"][str(hz)]
            out["A100"][0].append(p["p50"] / 1e3)
            out["A100"][1].append(p["p99"] / 1e3)
        return out

    st2 = t2()
    mt = MARK["MATEY"]
    rows += [
        ("edge-plasma twin", None, None),
        ("warm answer (one call)",
         {"B200": [b2["T1"][r]["warm_ms"] / 1e3 for r in FUSION_RUNS],
          "A100": [pm[r]["T1"]["warm_ms"] / 1e3 for r in FUSION_RUNS]}, mt),
        ("stream answer, p50", {k: v[0] for k, v in st2.items()}, mt),
        ("stream answer, p99", {k: v[1] for k, v in st2.items()}, mt),
        ("publish to first use",
         {"B200": [v for r in FUSION_RUNS for v in b2["T3"][r]["pub_to_use_s"]],
          "A100": [v for r in FUSION_RUNS for v in pm[r]["T3"]["pub_first_s"]]}, mt),
        ("what-if query",
         {"B200": [b2["T7"][r]["warm_query_s"] for r in FUSION_RUNS],
          "A100": [pm[r]["T7"]["warm_query_s"] for r in FUSION_RUNS]}, mt),
        ("fine-tune in the loop",
         {"B200": [v for r in FUSION_RUNS for v in b2["T3"][r]["train_s"]],
          "A100": [v for r in FUSION_RUNS for v in pm[r]["T3"]["train_s"]]}, mt),
    ]

    # ---- fusion simulation twin: the T8 campaign on one StellarAI node
    camp = SRC.load("fusion/stellarai-t8-campaign-72368.json")[0]

    def run_s(rec):
        return rec["status"]["end"] - rec["status"]["start"]

    recs = {r["uid"]: r for r in camp["records"]}
    gk = [run_s(r) for r in camp["records"] if r["status"]["kind"] == "gkscan"]
    cm = MARK["campaign"]
    rows += [
        ("simulation campaign", None, None),
        ("M3D-C1 run", {"CPU": [run_s(recs["m3cpu"])],
                        "B200": [run_s(recs["m3gpu"])]}, cm),
        (f"Gkeyll run ({len(gk)})", {"B200": gk}, cm),
        (f"campaign, {len(camp['records'])} runs", {"B200": [camp["wall_s"]]}, cm),
    ]

    ax = fig.subplots()
    order = ("CPU", "A100", "B200")
    ys, labels, heads = [], [], []
    y = 0.0
    for label, vals, mark in rows:
        if vals is None:
            y -= 0.35 if ys else 0.0
            heads.append((y, label))
            y -= 1.0
            continue
        present = [h for h in order if h in vals]
        for i, h in enumerate(present):
            yy = y + (i - (len(present) - 1) / 2) * -0.36
            # a tuple holds groups (models): one bar, a median per group
            groups = vals[h] if isinstance(vals[h], tuple) else (vals[h],)
            v = [x for g in groups for x in g]
            ax.plot([min(v), max(v)], [yy, yy], color=HW[h], linewidth=2.6,
                    solid_capstyle="butt", alpha=0.7)
            ax.plot([statistics.median(g) for g in groups], [yy] * len(groups),
                    marker=mark, color=HW[h],
                    markersize=3.2, markeredgewidth=0.4, markeredgecolor="white",
                    linestyle="none")
        ys.append(y)
        labels.append(label)
        y -= 1.0
    for yy, label in heads:
        ax.text(-0.02, yy, label, transform=ax.get_yaxis_transform(),
                ha="right", va="center", fontsize=7, fontweight="bold")
    ax.set_yticks(ys, labels, fontsize=6.5)
    ax.tick_params(axis="y", length=0)
    ax.set_ylim(y + 0.4, 0.6)
    ax.set_xscale("log")
    ax.set_xticks([1e-3, 1e-2, 0.1, 1, 60, 3600],
                  ["1 ms", "10 ms", "0.1 s", "1 s", "1 min", "1 h"])
    ax.set_xticks([10, 600], ["", ""], minor=True)  # 10 s, 10 min: grid only
    ax.tick_params(axis="x", which="minor", length=2)
    ax.tick_params(axis="x", which="major", labelsize=6.5)
    ax.set_xlim(7e-4, 6000)
    ax.grid(axis="x", which="both", color="#dddddd", linewidth=0.5)
    ax.grid(axis="y", visible=False)
    ax.spines["left"].set_visible(False)
    handles = [Line2D([], [], color=HW[h], linewidth=2.6, alpha=0.7,
                      label=hw_label[h]) for h in order]
    fig.legend(handles=handles, loc="outside upper center", ncol=3,
               frameon=False, fontsize=6.5, handlelength=1.5)


def fig_longrun(fig):
    """The long run (from 2026-11-10, DT service on a host outside NERSC;
    every committed daily summary): daily p50 / p99 of the two probed twins,
    the daily learning-endpoint loss (reported after, learning resumed
    after), and the hourly reattaches."""
    import datetime
    day0 = datetime.date(2026, 11, 10)
    days = []
    for i in range(60):
        d = day0 + datetime.timedelta(days=i)
        rel = f"e5-long/run-20261110/summary-{d:%Y%m%d}.json"
        if not os.path.exists(os.path.join(RES, rel)):
            break
        days.append(rel)
    sums = [SRC.load(d)[0] for d in days]
    xs = list(range(1, len(sums) + 1))
    ax1, ax2 = fig.subplots(2, 1, sharex=True,
                            gridspec_kw={"height_ratios": [3, 1.6]})
    for key, label, color in (("inf", "inference twin", DT_A),
                              ("lrn", "learning twin", DT_B)):
        for q, style in (("p99", "-"), ("p50", "--")):
            ax1.plot(xs, [s["probes"][key]["rtt_ms"][q] for s in sums],
                     color=color, linestyle=style, marker="o", markersize=2,
                     linewidth=1.0)
    n = sum(s["probes"][k]["n"] for s in sums for k in ("inf", "lrn"))
    ok = sum(s["probes"][k]["ok"] for s in sums for k in ("inf", "lrn"))
    ax1.set_ylabel("answer time [ms]")
    ax1.set_ylim(0, 80)
    re_n = sum(s["reattach"]["n"] for s in sums)
    re_ok = sum(s["reattach"]["ok"] for s in sums)
    ax1.text(0.98, 0.97, f"probes answered: {ok:,} of {n:,}\n"
             f"hourly reattaches: {re_ok} of {re_n}",
             transform=ax1.transAxes, ha="right", va="top", fontsize=6)
    ax1.legend(handles=[
        Line2D([], [], color=DT_A, linewidth=1.0, label="inference twin"),
        Line2D([], [], color=DT_B, linewidth=1.0, label="learning twin"),
        Line2D([], [], color=BASE, linewidth=1.0, label="p99"),
        Line2D([], [], color=BASE, linewidth=1.0, linestyle="--", label="p50"),
    ], frameon=False, fontsize=5.5, ncol=2, loc="upper right",
        bbox_to_anchor=(1.0, 0.80), handlelength=1.8)

    # the learning endpoint is killed once a day from day 2: one marker per loss
    lost = [(x, s["loss"]) for x, s in zip(xs, sums) if s["loss"]["kills"]]
    for key, label, color, mark in (
        ("detect_s", "loss reported (from kill)", BASE, "v"),
        ("resume_s", "learning resumed (from restart)", DT_B, "o"),
    ):
        ax2.plot([x for x, _ in lost], [L[key]["max"] for _, L in lost],
                 linestyle="none", marker=mark, markersize=2.5, color=color,
                 label=label)
    ax2.set_ylim(0, 13)
    ax2.set_ylabel("time [s]")
    ax2.legend(frameon=False, fontsize=5.5, ncol=2, loc="center right",
               bbox_to_anchor=(1.0, 0.55), handlelength=1.0, columnspacing=1.0)
    ticks = list(range(1, len(xs) + 1, 7))
    ax2.set_xticks(ticks, [f"{day0 + datetime.timedelta(days=t - 1):%b %-d}"
                           for t in ticks])
    ax2.set_xlim(0.3, len(xs) + 0.7)


def fig_poolkill(fig):
    """Pool failover on Perlmutter, adopt layout (pool-pm, synthetic twin at
    2 Hz): latency of every answer through three losses of one of the two
    pool endpoints, with loss and declared-lost markers."""
    d = SRC.load("pool-pm/adopt-2hz-pilots-pm-62560682.json.gz")[0]
    inp = d["raw"]["inputs"]
    pts = sorted((inp[str(a["seq"])], a["t_recv"] - inp[str(a["seq"])])
                 for a in d["raw"]["answers"] if str(a["seq"]) in inp)
    t0 = d["cycles"][0]["t_kill"] - 60
    pts = [(t - t0, v) for t, v in pts if t >= t0]
    ax = fig.subplots()
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.6)
    ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=2.5, color=DT_A,
               zorder=3, linewidths=0)
    for c in d["cycles"]:
        ax.axvline(c["t_kill"] - t0, color=DT_B, ls=":", lw=1.0)
        ax.axvline(c["t_kill"] + c["lost_s"] - t0, color=BASE, ls="--", lw=0.8)
    ax.set_yscale("log")
    ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1,)))
    ax.yaxis.set_major_formatter(FuncFormatter(
        lambda v, _: f"{v:g} s" if v >= 1 else f"{v * 1000:g} ms"))
    ax.set_ylim(0.05, 40)
    ax.set_xlim(0, max(p[0] for p in pts) + 5)
    ax.set_xlabel("time [s]")
    ax.set_ylabel("answer time")
    ax.legend(handles=[
        Line2D([], [], color=DT_A, marker="o", linestyle="none", markersize=2,
               label="answer"),
        Line2D([], [], color=DT_B, linestyle=":", linewidth=1.0,
               label="endpoint lost"),
        Line2D([], [], color=BASE, linestyle="--", linewidth=0.8,
               label="loss declared"),
    ], frameon=False, fontsize=5.5, ncol=3, loc="upper right")


# WindField's operating point, from the paper's tab:windfield-op (xGFabric
# fix/pinn-eval: tasks/common/config.sh, service/sensor_publisher.py;
# results/r8/r8-e/r8e-table-stack-r8-20261114.md): (conservative, generous)
WF_NEED = {
    "inputs": (1.0, 0.2),  # input rate, Hz: 1 Hz demo, 0.2 Hz real
    "requests": (1.0, 0.2),  # one inference per reading, so as the rate
    "twins": (1, 1),
    "fanout": (16, 16),  # simulations per training
    "sites": (5, 4),
    "record": (132, 90),  # record size, bytes
}
# stream messages through ORBIT: 1 MB passes, 16 MB fails at the 4 MiB frame
# cap (JOURNAL-pm-20261114.md, R8-A; e1-overhead/bench_streams.py --payload
# wrote no result file)
STREAM_OK_B = 1_000_000
FRAME_CAP_B = 4 * 1024 * 1024


def _crossing(pts, limit=1000.0):
    """First N where the interpolated value crosses *limit*, or None."""
    ns = sorted(pts)
    for a, b in zip(ns, ns[1:]):
        if pts[a] <= limit < pts[b]:
            return a + (b - a) * (limit - pts[a]) / (pts[b] - pts[a])
    return None


def fig_headroom(fig):
    """(a) The stack's tested limits as multiples of WindField's need, one
    row per stress dimension; (b) WindField twins per experiment at 1 Hz
    against p50 / p99 with the 1 s break (round 9 R9-6, three runs)."""
    ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [3.2, 2]})

    plateau = [
        v["inputs_per_s"]
        for r in SRC.load("r9/plateau/plateau-*-procP1-*-stack-r9-*.json")
        for v in r["max_sustainable"].values()
    ]
    loop = [
        max(p["req_per_s"] for p in r["points"]
            if not (p.get("failed") or p.get("n_create_errors")))
        for r in SRC.load("r8/r8-2/engine-noop-one-r*-stack-r8-*.json")
    ]
    sites = max(
        p["n"] for r in SRC.load("r8/r8-d/sites-n*-r*-stack-r8-*.json")
        for p in r["points"] if "error" not in p and not p.get("n_errors")
    )
    fanout = max(
        p["k"] for r in SRC.load("r8/r8-b/fanout-dragon_native-*-stack-r8-*.json")
        for p in r["points"] if not p.get("error") and not p.get("failed")
    )
    # twins: the largest N whose probe p99 stays under 1 s in every run, and
    # the interpolated crossing per run
    runs = SRC.load("r9/windfield/windfield-on-r*-stack-r9-*.json.gz")
    per_run = [{p["twins"]: p["probe"]["p99_ms"] for p in r["points"]
                if p.get("probe") and not p.get("n_create_errors")} for r in runs]
    holds = max(n for n in per_run[0]
                if all(n in pr and pr[n] < 1000 for pr in per_run))
    cross = [_crossing(pr) for pr in per_run]

    def k(v):
        return f"{v / 1e3:.0f}k" if v >= 1e3 else f"{v:g}"

    N = WF_NEED
    # label, need text, limit text, (factor vs conservative need, vs
    # generous need), break factor or None
    rows = [
        ("inputs per twin", "0.2–1/s", f"{k(min(plateau))}–{k(max(plateau))}/s",
         (min(plateau) / N["inputs"][0], min(plateau) / N["inputs"][1]), None),
        ("record size", "90–132 B", "1 MB",
         (STREAM_OK_B / N["record"][0], STREAM_OK_B / N["record"][1]),
         FRAME_CAP_B / N["record"][0]),
        ("requests/s, closed loop", "0.2–1/s", f"{min(loop):.0f}–{max(loop):.0f}/s",
         (min(loop) / N["requests"][0], min(loop) / N["requests"][1]), None),
        ("twins per experiment", "1", f"{holds}",
         (holds / N["twins"][0], holds / N["twins"][1]),
         min(cross) / N["twins"][0]),
        ("tasks per training burst", "16", f"{fanout}",
         (fanout / N["fanout"][0], fanout / N["fanout"][1]), None),
        ("sites", "4–5", f"{sites}",
         (sites / N["sites"][0], sites / N["sites"][1]), None),
    ]
    ys = list(range(len(rows)))[::-1]
    for y, (_, _, _, (lo, hi), brk) in zip(ys, rows):
        ax1.barh(y, lo - 1, left=1, height=0.55, color=DT_A)
        if hi > lo:
            ax1.barh(y, hi - lo, left=lo, height=0.55, color=DT_C)
        if brk:
            ax1.plot([brk], [y], marker="x", color=BASE, markersize=4,
                     markeredgewidth=1.0, linestyle="none")
    ax1.set_yticks(ys, [f"{lab}\n{need} → {lim}" for lab, need, lim, _, _ in rows],
                   fontsize=6)
    ax1.tick_params(axis="y", length=0)
    ax1.set_axisbelow(True)
    ax1.set_xscale("log")
    ax1.set_xlim(1, 3e5)
    ax1.set_xticks([1, 10, 100, 1e3, 1e4, 1e5],
                   ["1×", "10×", "100×", "1k×", "10k×", "100k×"])
    ax1.minorticks_off()
    ax1.grid(axis="x", color="#dddddd", linewidth=0.5)
    ax1.grid(axis="y", visible=False)
    ax1.set_xlabel("tested limit / WindField's need")
    ax1.set_title("(a) headroom")
    ax1.legend(handles=[
        plt.Rectangle((0, 0), 1, 1, color=DT_A, label="holds, vs demo need"),
        plt.Rectangle((0, 0), 1, 1, color=DT_C, label="vs real need"),
        Line2D([], [], marker="x", color=BASE, linestyle="none", markersize=4,
               label="breaks"),
    ], frameon=False, fontsize=5.5, loc="lower right", handlelength=1.2,
        borderaxespad=0.1)

    p50, p99 = _windfield_r9()
    for pts, style, label in ((p50, "--", "p50"), (p99, "-", "p99")):
        ns = sorted(pts)
        st = [spread(pts[n]) for n in ns]
        ax2.errorbar(ns, [v[0] for v in st],
                     yerr=[[v[1] for v in st], [v[2] for v in st]],
                     color=HW["CPU"], linestyle=style, marker=MARK["WindField"],
                     markersize=3, linewidth=1.2, elinewidth=0.6, capsize=1.5)
    ax2.axhline(1000, color=BASE_LIGHT, linestyle=":", linewidth=1.0)
    ax2.text(ns[-1], 940, "break: 1 s", fontsize=6, color=BASE, ha="right",
             va="top")
    ax2.set_xticks(ns, [str(n) for n in ns], fontsize=6)
    ax2.set_ylim(0, 2400)
    ax2.set_xlabel("WindField twins at 1 Hz, one experiment")
    ax2.set_ylabel("answer time [ms]")
    ax2.set_title("(b) twins per experiment")
    ax2.legend(handles=[
        Line2D([], [], color=HW["CPU"], marker=MARK["WindField"], markersize=3,
               linewidth=1.2, label="p99"),
        Line2D([], [], color=HW["CPU"], marker=MARK["WindField"], markersize=3,
               linewidth=1.2, linestyle="--", label="p50"),
    ], frameon=False, fontsize=6, loc="upper left", handlelength=2.0)


DRIFT_SHIFT = 168  # reading at which the wind direction flips (README.md)


def fig_drift(fig):
    """Drift reaction (laptop, simplified WindField graph, 3 seeds): the
    rolling answer error around an abrupt 180 degree wind shift, for a twin
    that retrains on a fixed 16-reading cadence and one that retrains when
    its answer error crosses a threshold. Median over seeds, band min-max."""
    raw = SRC.load("drift/drift-laptop-20261202.json")[0]
    ax = fig.subplots()
    for mode, label, color in (("paper", "fixed cadence", BASE),
                               ("drift", "retrain on drift", DT_A)):
        runs = [r for r in raw["runs"] if r["mode"] == mode]
        per = [dict(r["rolling_error"]) for r in runs]
        xs = sorted(set.intersection(*[set(int(k) for k in p) for p in per]))
        xs = [x for x in xs if DRIFT_SHIFT - 20 <= x <= DRIFT_SHIFT + 60]
        vals = [[p[x] for p in per] for x in xs]
        rel = [x - DRIFT_SHIFT for x in xs]
        ax.fill_between(rel, [min(v) for v in vals], [max(v) for v in vals],
                        color=color, alpha=0.18, linewidth=0)
        ax.plot(rel, [statistics.median(v) for v in vals], color=color,
                linewidth=1.1, label=label)
    ax.axvline(0, color="#c0392b", linestyle=":", linewidth=1.0)
    ax.text(0.8, ax.get_ylim()[1] * 0.92, "wind shift", color="#c0392b",
            fontsize=6, va="top")
    ax.set_xlabel("time after the shift [s] (1 reading/s)")
    ax.set_ylabel("answer error [m/s]")
    ax.legend(frameon=False, loc="upper right")


# figures whose results are not in yet: rendered only with --only
PENDING = {}

# name -> (function, height in inches, layout): "col" for a column figure,
# "wide" for a full-width figure* (three panels, or two whose category
# labels do not fit a column)
FIGURES = {
    "e1-paths": (fig_e1_paths, 2.3, "wide"),
    "e1-pool": (fig_e1_pool, 2.0, "col"),
    "e1-exsitu": (fig_e1_exsitu, 2.0, "col"),
    "e2-scaling": (fig_e2, 1.9, "col"),
    "e3-sites": (fig_e3_sites, 2.5, "col"),
    "e4-swap": (fig_e4_swap, 2.2, "wide"),
    "e5-endpoint-loss": (fig_e5, 2.2, "wide"),
    "e6-windfield": (fig_e6, 2.2, "wide"),
    "sites": (fig_sites, 1.9, "col"),
    "twins": (fig_twins, 2.2, "wide"),
    "timescales": (fig_timescales, 3.0, "col"),
    "longrun": (fig_longrun, 1.95, "col"),
    "poolkill": (fig_poolkill, 1.2, "col"),
    "headroom": (fig_headroom, 2.3, "wide"),
    "drift": (fig_drift, 1.6, "col"),
}


def main():
    ap = argparse.ArgumentParser(
        description="Paper figures from the committed results."
    )
    ap.add_argument("--out", required=True, help="directory for the PDFs")
    ap.add_argument("--only", help="comma separated figure names")
    ap.add_argument("--width", type=float, help="column figure width, inches")
    ap.add_argument("--wide-width", type=float, help="full-width figure width, inches")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    widths = {"col": args.width or WIDTH, "wide": args.wide_width or WIDE_WIDTH}

    commit = subprocess.run(
        ["git", "-C", HERE, "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    names = args.only.split(",") if args.only else list(FIGURES)
    for name in names:
        func, height, layout = {**FIGURES, **PENDING}[name]
        SRC.current = name
        fig = plt.figure(figsize=(widths[layout], height), layout="constrained")
        func(fig)
        path = os.path.join(args.out, f"{name}.pdf")
        fig.savefig(path, metadata={"CreationDate": None})  # reproducible
        plt.close(fig)
        print(path)

    manifest = os.path.join(args.out, "manifest.json")
    old = {}
    if os.path.exists(manifest):
        with open(manifest) as f:
            old = json.load(f)
    old.update(
        {n: {"digital_twins_commit": commit, "sources": SRC.used[n]} for n in names}
    )
    with open(manifest, "w") as f:
        json.dump(old, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
