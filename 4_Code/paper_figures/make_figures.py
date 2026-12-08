"""
make_figures.py - redraw every result figure of the paper as a vector PDF, from the saved CSV files
====================================================================================================
Reads 4_Code/agv_code/results_*/runs.csv (no experiment is re-run, except the Gantt chart, which re-plans
one job set in about a second). Names, colours and wording match paper.tex. Figures are drawn at their printed
size (IEEE: text width 7.16 in), so 8 pt text in the figure is 8 pt on paper.

Run:  python make_figures.py        -> 6_Paper/figs/*.pdf
"""
import csv
import math
import os
import statistics as stats
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, LogLocator, NullLocator

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(HERE, "..", "agv_code")
sys.path.insert(0, CODE)
from agv_experiments import ci95                                    # noqa: E402

OUT = os.path.join(HERE, "..", "..", "6_Paper", "figs")
W = 7.16                                                            # IEEE text width (in)
INK, INK2, GRID = "#1a1a1a", "#555555", "#e2e2e2"
COL = {"A": "#2a78d6", "B": "#eb6834", "D": "#8a5bd6", "D4": "#c3a9ee", "E": "#1baf7a",
       "PSIPP": "#c9a227", "PBS": "#8c6a00"}
plt.rcParams.update({"font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "xtick.labelsize": 7,
                     "ytick.labelsize": 7, "legend.fontsize": 7, "font.family": "DejaVu Sans",
                     "pdf.fonttype": 42, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.titlecolor": INK})


def rows(path):
    out = []
    for r in csv.DictReader(open(os.path.join(CODE, path))):
        for k, v in r.items():
            if v in ("True", "False"):
                r[k] = v == "True"
            else:
                try:
                    r[k] = float(v)
                except ValueError:
                    pass
        out.append(r)
    return out


def style(ax, grid="y"):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(length=2)


def thousands(ax, axis="y"):
    f = FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 10 else f"{v:g}")
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(f)


def save(fig, name):
    fig.savefig(os.path.join(OUT, name + ".pdf"))
    plt.close(fig)
    print("wrote figs/" + name + ".pdf")


def bars(ax, groups, series, values, colors, width=0.8, log=False, labels=True):
    """values[(group, series)] -> list of numbers; bars with 95% CI."""
    n = len(series)
    wd = width / n
    for t, s in enumerate(series):
        xs, ms, es = [], [], []
        for g_i, g in enumerate(groups):
            v = values.get((g, s))
            if not v:
                continue
            m, e = ci95(v)
            xs.append(g_i + (t - (n - 1) / 2) * wd)
            ms.append(m)
            es.append(e)
        ax.bar(xs, ms, width=wd * 0.9, color=colors[t], label=s if labels else None, lw=0)
        ax.errorbar(xs, ms, yerr=es, fmt="none", ecolor=INK, capsize=1.5, lw=0.6)
    ax.set_xticks(range(len(groups)), groups)
    if log:
        ax.set_yscale("log")


# ------------------------------------------------------------------------------------- Fig: main (L1)
def fig_main():
    R = [r for r in rows("results_paper/runs.csv") if r["rule"] == "reverse" and r["horizon"] == 600]
    cfg = [("A", "A (method of [1])", COL["A"]), ("B", "B (lobbies)", COL["B"]), ("D", "D = C (lobbies, time order)", COL["D"])]
    keys = [("makespan", "Makespan (s)"), ("tardiness", "Total tardiness (s)"), ("wait_max", "Longest wait of one AGV (s)")]
    fig, axes = plt.subplots(1, 3, figsize=(W, 1.9))
    for ax, (k, lab) in zip(axes, keys):
        for i, (c, name, col) in enumerate(cfg):
            m, e = ci95([r[k] for r in R if r["config"] == c])
            ax.bar(i, m, color=col, width=0.7, label=name, lw=0)
            ax.errorbar(i, m, yerr=e, fmt="none", ecolor=INK, capsize=2, lw=0.6)
            ax.text(i, m + e, f"{m:,.0f}", ha="center", va="bottom", fontsize=6.5, color=INK)
        ax.set_xticks(range(3), [c if c != "D" else "D = C" for c, _, _ in cfg])
        ax.set_title(lab, loc="left")
        ax.set_ylim(0, max(p.get_height() for p in ax.patches) * 1.18)
        thousands(ax)
        style(ax)
    fig.tight_layout(w_pad=1.5)
    save(fig, "main_ci")


# ------------------------------------------------------------------------------------- Fig: Gantt
def fig_gantt(seed=7, height=7.4, name="gantt"):
    import agv_viz as viz
    from agv_compare import run_one
    from agv_core import Params
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0)
    names = [("A", "A (method of [1]): waiting at the parking station"), ("B", "B: waiting at the parking station or in lobbies"),
             ("C", "C = D: lobbies and time order")]
    det = {c: run_one(c, seed, 100, 20, prm)[1] for c, _ in names}
    fig, axes = plt.subplots(3, 1, figsize=(W, height), sharex=True)
    for ax, (c, title) in zip(axes, names):
        d = det[c]
        viz._draw_gantt(ax, d["L"], d["agvs"], d["res"]["plans"], lw=0.75)
        step = 1 if height >= 6 else 4
        ax.set_yticklabels([f"V{a.priority}" if (a.priority - 1) % step == 0 else ""
                            for a in sorted(d["agvs"], key=lambda a: a.priority)], fontsize=5.5)
        ax.set_title(f"{title};  makespan {d['m']['makespan_last_delivery']:,.0f} s", loc="left")
        ax.set_xlabel("")
        style(ax, grid="x")
    axes[-1].set_xlabel("time (s)")
    viz._gantt_legend(axes[-1], viz.floors_of(det["A"]["L"]), wait_label="waiting", y=-0.2)
    leg = axes[-1].get_legend()
    hs, ls = leg.legend_handles, [t.get_text() for t in leg.get_texts()]
    leg.remove()
    fig.legend(hs, ls, loc="lower center", ncol=4, frameon=False)
    fig.tight_layout(rect=(0, 0.05 * 7.4 / height, 1, 1), h_pad=0.6)
    save(fig, name)


# ------------------------------------------------------------------------------------- Fig: load sweep
def fig_load_sweep():
    R = [r for r in rows("results_paper/runs.csv") if r["rule"] == "reverse"]
    Hs = sorted({r["horizon"] for r in R})
    cfg = [("A", "A (method of [1])", COL["A"], "o"), ("B", "B (lobbies)", COL["B"], "s"),
           ("D", "D = C (lobbies, time order)", COL["D"], "^")]
    keys = [("fleet_back", "Fleet back at the parking station (s)"), ("tardiness", "Total tardiness (s)"),
            ("wait_max", "Longest wait of one AGV (s)")]
    fig, axes = plt.subplots(1, 3, figsize=(W, 2.2))
    for ax, (k, lab) in zip(axes, keys):
        for c, name, col, mk in cfg:
            ms, es = zip(*[ci95([r[k] for r in R if r["config"] == c and r["horizon"] == h]) for h in Hs])
            ax.plot(Hs, ms, color=col, marker=mk, ms=3.5, lw=1.4, label=name)
            ax.fill_between(Hs, [m - e for m, e in zip(ms, es)], [m + e for m, e in zip(ms, es)], color=col,
                            alpha=0.15, lw=0)
        if k == "fleet_back":
            lb = [stats.mean(r["lift_lb"] for r in R if r["config"] == "A" and r["horizon"] == h) for h in Hs]
            ax.plot(Hs, lb, color=INK2, ls=":", lw=1, label="lower bound (lift work)")
        ax.set_xscale("log", base=2)
        ax.set_xticks(Hs, [f"{h:,.0f}" for h in Hs])
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xlabel("H (s); pickup times are in [0, H]")
        ax.set_title(lab, loc="left")
        thousands(ax)
        style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=4, frameon=False)
    fig.tight_layout(rect=(0, 0.1, 1, 1), w_pad=1.5)
    save(fig, "load_sweep")


# ------------------------------------------------------------------------------------- Fig: lobby capacity
def fig_lobby():
    R = [r for r in rows("results_lifts/runs.csv") if r["lift"] == "car"]
    ks = ["1", "2", "4", "inf"]
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.2))
    for ax, (h, load) in zip(axes, [(600, "heavy load"), (2400, "medium load")]):
        sel = [r for r in R if r["horizon"] == h]
        a, _ = ci95([r["makespan"] for r in sel if r["config"] == "A" and str(r["k"]) in ("1", "1.0")])
        ax.axhline(a, color=COL["A"], ls="--", lw=1.1, label="A (method of [1]), no lobbies")
        for c, name, col, mk in [("B", "B(k): priority order", COL["B"], "s"), ("D", "D(k): time order", COL["D"], "^"),
                                 ("E", "E(k): time order + WIP limit", COL["E"], "D")]:
            ms, es = zip(*[ci95([r["makespan"] for r in sel if r["config"] == c and
                                 (str(r["k"]).replace(".0", "") == k)]) for k in ks])
            x = range(len(ks))
            ax.plot(x, ms, color=col, marker=mk, ms=3.5, lw=1.4, label=name)
            ax.errorbar(x, ms, yerr=es, fmt="none", ecolor=col, capsize=2, lw=0.7)
        ax.set_xticks(range(len(ks)), ["1", "2", "4", "∞"])
        ax.set_xlabel("places per lobby k")
        ax.set_title(f"Makespan (s), {load}", loc="left")
        ax.set_ylim(0, None)
        thousands(ax)
        style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=4, frameon=False)
    fig.tight_layout(rect=(0, 0.1, 1, 1), w_pad=2)
    save(fig, "lobby_capacity")


# ------------------------------------------------------------------------------------- Fig: layouts
LAY_M = [("A", "A (method of [1])", COL["A"]), ("B(inf)", "B(∞)", COL["B"]), ("D(4)", "D(4)", COL["D4"]),
         ("E(4)", "E(4)", COL["E"]), ("P-SIPP+L", "P-SIPP+L", COL["PSIPP"]), ("PBS+L", "PBS+L", COL["PBS"])]


def fig_layouts():
    R = rows("results_layouts/runs.csv")
    lays = ["L1", "L2", "L3", "L4"]
    nodes = {l: int(next(r["nodes"] for r in R if r["layout"] == l)) for l in lays}
    fig, axes = plt.subplots(2, 2, figsize=(W, 4.3))
    for i, load in enumerate(["heavy", "medium"]):
        for j, (k, lab) in enumerate([("makespan", "Makespan"), ("tardiness", "Total tardiness")]):
            ax = axes[i, j]
            vals = {}
            for l in lays:
                ref = {r["seed"]: r[k] for r in R if r["layout"] == l and r["load"] == load and r["method"] == "D(inf)"}
                for m, name, _ in LAY_M:
                    vals[(l, name)] = [r[k] / ref[r["seed"]] for r in R if r["layout"] == l and r["load"] == load
                                       and r["method"] == m and r["solved"]]
            bars(ax, lays, [n for _, n, _ in LAY_M], vals, [c for _, _, c in LAY_M], log=True)
            ax.axhline(1, color=COL["D"], lw=1.2, label="D(∞) = C")
            ax.set_xticks(range(4), [f"{l}\n{nodes[l]} nodes" for l in lays])
            ticks = [0.8, 1, 1.5, 2, 3, 5, 10]
            ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator(ticks))
            ax.yaxis.set_minor_locator(NullLocator())
            ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
            ax.set_ylim(0.8, 16)
            ax.set_title(f"{lab} divided by that of D(∞), {load} load", loc="left")
            style(ax)
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=7, frameon=False)
    fig.tight_layout(rect=(0, 0.05, 1, 1), h_pad=1.2)
    save(fig, "layouts")


# ------------------------------------------------------------------------------------- Fig: scaling
def fig_scaling():
    R = rows("results_layouts/scaling.csv")
    meth = [("A", "A (method of [1])", COL["A"], "o"), ("D(inf)", "D(∞) = C", COL["D"], "^"),
            ("P-SIPP+L", "P-SIPP+L", COL["PSIPP"], "v"), ("PBS+L", "PBS+L", COL["PBS"], "P")]
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.3))
    for ax, study, xk, xl in [(axes[0], "size", "nodes", "nodes (3 floors, n × n grid, 100 jobs, 20 AGVs)"),
                              (axes[1], "fleet", "agvs", "AGVs (layout L2, 5 jobs per AGV)")]:
        sel = [r for r in R if r["study"] == study]
        for m, name, col, mk in meth:
            xs = sorted({r[xk] for r in sel if r["method"] == m})
            ys = [stats.mean(r["cpu_s"] for r in sel if r["method"] == m and r[xk] == x) for x in xs]
            ax.plot(xs, ys, color=col, marker=mk, ms=3.5, lw=1.4, label=name)
            for x, y in zip(xs, ys):
                if any(not r["solved"] for r in sel if r["method"] == m and r[xk] == x):
                    ax.annotate("no solution\nwithin 60 s", (x, y), xytext=(-62, -22), textcoords="offset points",
                                fontsize=6.5, color=INK2)
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.set_xlabel(xl)
        ax.set_title("Planning time (s), log scale", loc="left")
        style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=4, frameon=False)
    fig.tight_layout(rect=(0, 0.1, 1, 1), w_pad=2)
    save(fig, "scaling")


# ------------------------------------------------------------------------------------- Fig: fairness
FAIR_M = [("A", "A (method of [1])", COL["A"]), ("B(inf)", "B(∞)", COL["B"]), ("D(inf)", "D(∞) = C", COL["D"]),
          ("D(4)", "D(4)", COL["D4"]), ("E(4)", "E(4)", COL["E"]), ("P-SIPP+L", "P-SIPP+L", COL["PSIPP"]),
          ("PBS+L", "PBS+L", COL["PBS"])]


def fig_fairness():
    R = [r for r in rows("results_fairness/runs.csv") if r["rule"] == "index" and r["solved"]]
    lays = ["L1", "L2", "L3", "L4"]
    keys = [("tard_p95", "p95 lateness (s)", True), ("tard_max", "Largest lateness (s)", True),
            ("gini_wait", "Gini of AGV waiting", False)]
    fig, axes = plt.subplots(2, 3, figsize=(W, 4.3))
    for i, load in enumerate(["heavy", "medium"]):
        for j, (k, lab, log) in enumerate(keys):
            ax = axes[i, j]
            vals = {(l, n): [r[k] for r in R if r["layout"] == l and r["load"] == load and r["method"] == m]
                    for l in lays for m, n, _ in FAIR_M}
            bars(ax, lays, [n for _, n, _ in FAIR_M], vals, [c for _, _, c in FAIR_M], log=log)
            if log:
                ax.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5)))
                ax.yaxis.set_minor_locator(NullLocator())
                thousands(ax)
            ax.set_title(f"{lab}, {load} load", loc="left")
            style(ax)
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=7, frameon=False)
    fig.tight_layout(rect=(0, 0.05, 1, 1), h_pad=1.2)
    save(fig, "fairness")


# ------------------------------------------------------------------------------------- Fig: priority order
def fig_priority():
    R = rows("results_fairness/runs.csv")
    meths = [("A", "A"), ("B(inf)", "B(∞)"), ("D(inf)", "D(∞) = C"), ("E(4)", "E(4)"), ("P-SIPP+L", "P-SIPP+L")]
    rules = [("random", "random", "#2a78d6"), ("most-work", "most work first", "#eb6834"),
             ("least-work", "least work first", "#c9a227"), ("EDD", "earliest due date", "#8a5bd6"),
             ("slack", "least slack", "#1baf7a")]
    fig, axes = plt.subplots(1, 2, figsize=(W, 2.3))
    for ax, (k, lab) in zip(axes, [("makespan", "Makespan"), ("tardiness", "Total tardiness")]):
        vals = {}
        for m, mn in meths:
            ref = {(r["layout"], r["load"], r["seed"]): r[k] for r in R if r["method"] == m and r["rule"] == "index"}
            for ru, rn, _ in rules:
                vals[(mn, rn)] = [r[k] / ref[(r["layout"], r["load"], r["seed"])] for r in R
                                  if r["method"] == m and r["rule"] == ru]
        bars(ax, [mn for _, mn in meths], [rn for _, rn, _ in rules], vals, [c for _, _, c in rules])
        ax.axhline(1, color=INK2, lw=0.8, ls="--")
        ax.set_ylim(0.9, 1.3)
        ax.set_title(f"{lab} divided by that of the default order", loc="left")
        style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=5, frameon=False, title="priority order", title_fontsize=7)
    fig.tight_layout(rect=(0, 0.13, 1, 1), w_pad=2)
    save(fig, "priority")


# ===================================================================================== compact versions (8 pages)
CW = 3.5                                                            # IEEE column width (in)


def fig_load_c():
    """Tardiness vs load, one column."""
    R = [r for r in rows("results_paper/runs.csv") if r["rule"] == "reverse"]
    Hs = sorted({r["horizon"] for r in R})
    fig, ax = plt.subplots(figsize=(CW, 1.9))
    for c, name, col, mk in [("A", "A", COL["A"], "o"), ("B", "B", COL["B"], "s"), ("D", "D = C", COL["D"], "^")]:
        ms, es = zip(*[ci95([r["tardiness"] / 1000 for r in R if r["config"] == c and r["horizon"] == h]) for h in Hs])
        ax.plot(Hs, ms, color=col, marker=mk, ms=3, lw=1.3, label=name)
        ax.fill_between(Hs, [m - e for m, e in zip(ms, es)], [m + e for m, e in zip(ms, es)], color=col, alpha=0.15, lw=0)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks(Hs, [f"{h:,.0f}" for h in Hs])
    ax.xaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5)))
    ax.yaxis.set_minor_locator(NullLocator())
    thousands(ax)
    ax.set_xlabel("H (s); pickup times are in [0, H]")
    ax.set_title("Total tardiness (1000 s), log scale", loc="left")
    ax.legend(frameon=False, ncol=3, loc="lower left")
    style(ax)
    fig.tight_layout()
    save(fig, "load_c")


def fig_lobby_c():
    """Makespan vs lobby size, heavy load, one column."""
    R = [r for r in rows("results_lifts/runs.csv") if r["lift"] == "car" and r["horizon"] == 600]
    ks = ["1", "2", "4", "inf"]
    fig, ax = plt.subplots(figsize=(CW, 2.0))
    a, _ = ci95([r["makespan"] for r in R if r["config"] == "A" and str(r["k"]) in ("1", "1.0")])
    ax.axhline(a, color=COL["A"], ls="--", lw=1.1, label="A (no lobbies)")
    for c, name, col, mk in [("B", "B(k)", COL["B"], "s"), ("D", "D(k)", COL["D"], "^"), ("E", "E(k)", COL["E"], "D")]:
        ms, es = zip(*[ci95([r["makespan"] for r in R if r["config"] == c and str(r["k"]).replace(".0", "") == k])
                       for k in ks])
        ax.plot(range(4), ms, color=col, marker=mk, ms=3, lw=1.3, label=name)
        ax.errorbar(range(4), ms, yerr=es, fmt="none", ecolor=col, capsize=2, lw=0.7)
    ax.set_xticks(range(4), ["1", "2", "4", "∞"])
    ax.set_xlabel("places per lobby k")
    ax.set_title("Makespan (s), L1, heavy load", loc="left")
    ax.set_ylim(0, None)
    thousands(ax)
    ax.legend(frameon=False, ncol=2, loc="lower left", fontsize=6.5)
    style(ax)
    fig.tight_layout()
    save(fig, "lobby_c")


def fig_layouts_c():
    """Makespan ratio to D(inf), heavy and medium load side by side, full width but short."""
    R = rows("results_layouts/runs.csv")
    lays = ["L1", "L2", "L3", "L4"]
    fig, axes = plt.subplots(1, 2, figsize=(W, 1.95))
    for ax, load in zip(axes, ["heavy", "medium"]):
        vals = {}
        for l in lays:
            ref = {r["seed"]: r["makespan"] for r in R if r["layout"] == l and r["load"] == load and r["method"] == "D(inf)"}
            for m, name, _ in LAY_M:
                vals[(l, name)] = [r["makespan"] / ref[r["seed"]] for r in R if r["layout"] == l and r["load"] == load
                                   and r["method"] == m and r["solved"]]
        bars(ax, lays, [n for _, n, _ in LAY_M], vals, [c for _, _, c in LAY_M], log=True)
        ax.axhline(1, color=COL["D"], lw=1.2, label="D(∞) = C")
        ax.yaxis.set_major_locator(matplotlib.ticker.FixedLocator([0.8, 1, 1.5, 2, 3, 5]))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.set_ylim(0.8, 6)
        ax.set_title(f"Makespan divided by that of D(∞), {load} load", loc="left")
        style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="center right", frameon=False, fontsize=6.5)
    fig.tight_layout(rect=(0, 0, 0.84, 1), w_pad=1.5)
    save(fig, "layouts_c")


def fig_scaling_c():
    """Planning time vs fleet size, one column."""
    R = [r for r in rows("results_layouts/scaling.csv") if r["study"] == "fleet"]
    fig, ax = plt.subplots(figsize=(CW, 1.9))
    for m, name, col, mk in [("A", "A", COL["A"], "o"), ("D(inf)", "D(∞) = C", COL["D"], "^"),
                             ("P-SIPP+L", "P-SIPP+L", COL["PSIPP"], "v"), ("PBS+L", "PBS+L", COL["PBS"], "P")]:
        xs = sorted({r["agvs"] for r in R if r["method"] == m})
        ys = [stats.mean(r["cpu_s"] for r in R if r["method"] == m and r["agvs"] == x) for x in xs]
        ax.plot(xs, ys, color=col, marker=mk, ms=3, lw=1.3, label=name)
        for x, y in zip(xs, ys):
            if any(not r["solved"] for r in R if r["method"] == m and r["agvs"] == x):
                ax.annotate("no solution\nwithin 60 s", (x, y), xytext=(-52, -20), textcoords="offset points",
                            fontsize=6, color=INK2)
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.set_xlabel("AGVs (layout L2, 5 jobs per AGV)")
    ax.set_title("Planning time (s), log scale", loc="left")
    ax.legend(frameon=False, ncol=2, fontsize=6.5, loc="lower right")
    style(ax)
    fig.tight_layout()
    save(fig, "scaling_c")


def fig_fairness_c():
    """p95 lateness and Gini of waiting, heavy load, full width but short."""
    R = [r for r in rows("results_fairness/runs.csv") if r["rule"] == "index" and r["solved"] and r["load"] == "heavy"]
    lays = ["L1", "L2", "L3", "L4"]
    fig, axes = plt.subplots(1, 2, figsize=(W, 1.95))
    for ax, (k, lab, log) in zip(axes, [("tard_p95", "95th percentile of lateness (s), heavy load", True),
                                        ("gini_wait", "Gini of waiting time per AGV, heavy load", False)]):
        vals = {(l, n): [r[k] for r in R if r["layout"] == l and r["method"] == m] for l in lays for m, n, _ in FAIR_M}
        bars(ax, lays, [n for _, n, _ in FAIR_M], vals, [c for _, _, c in FAIR_M], log=log)
        if log:
            ax.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5)))
            ax.yaxis.set_minor_locator(NullLocator())
            thousands(ax)
        ax.set_title(lab, loc="left")
        style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="center right", frameon=False, fontsize=6.5)
    fig.tight_layout(rect=(0, 0, 0.84, 1), w_pad=1.5)
    save(fig, "fairness_c")


def fig_priority_c():
    """Tardiness ratio to the default priority order, one column."""
    R = rows("results_fairness/runs.csv")
    meths = [("A", "A"), ("B(inf)", "B(∞)"), ("D(inf)", "D(∞)"), ("E(4)", "E(4)"), ("P-SIPP+L", "P-SIPP+L")]
    rules = [("random", "random", "#2a78d6"), ("most-work", "most work first", "#eb6834"),
             ("least-work", "least work first", "#c9a227"), ("EDD", "earliest due date", "#8a5bd6"),
             ("slack", "least slack", "#1baf7a")]
    fig, ax = plt.subplots(figsize=(CW, 2.2))
    vals = {}
    for m, mn in meths:
        ref = {(r["layout"], r["load"], r["seed"]): r["tardiness"] for r in R if r["method"] == m and r["rule"] == "index"}
        for ru, rn, _ in rules:
            vals[(mn, rn)] = [r["tardiness"] / ref[(r["layout"], r["load"], r["seed"])] for r in R
                              if r["method"] == m and r["rule"] == ru]
    bars(ax, [mn for _, mn in meths], [rn for _, rn, _ in rules], vals, [c for _, _, c in rules])
    ax.axhline(1, color=INK2, lw=0.8, ls="--")
    ax.set_ylim(0.9, 1.3)
    ax.set_title("Tardiness divided by that of the default order", loc="left")
    ax.tick_params(axis="x", labelsize=6.5)
    ax.legend(frameon=False, ncol=3, fontsize=6, loc="upper center", bbox_to_anchor=(0.5, -0.13))
    style(ax)
    fig.tight_layout()
    save(fig, "priority_c")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for f in (fig_main, fig_gantt, fig_load_sweep, fig_lobby, fig_layouts, fig_scaling, fig_fairness, fig_priority,
              lambda: fig_gantt(height=4.8, name="gantt_c"), fig_load_c, fig_lobby_c, fig_layouts_c, fig_scaling_c, fig_fairness_c, fig_priority_c):
        f()
