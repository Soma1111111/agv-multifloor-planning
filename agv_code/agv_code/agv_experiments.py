"""
agv_experiments.py - experiments for the paper version: 4 configurations, 30+ seeds, CIs, paired tests, load sweep
=====================================================================================================================
Configurations (all on the 3-floor layout with lift lobbies, all with the SAME Algorithm-1 job assignment):

  A  centralized, paper rule   : one planner, AGVs wait only at pi
  B  centralized + lobbies     : one planner, AGVs may also wait in lift lobbies, AGVs planned in priority order
  D  centralized, legs in time : ONE planner holding all floors, but legs planned in time order (first-come-first-served)
  C  hybrid                    : central server + 3 floor servers, legs first-come-first-served
D vs C separates the effect of the planning ORDER (B -> D) from the effect of SPLITTING the planner (D -> C).

Track rule: "reverse" = the paper's rule (only head-on conflicts on a floor track), "both" = our stricter rule.
Lifts always hold one AGV at a time.

Lift lower bound: every lift crossing in the routes takes the lift's travel time and consecutive crossings of one
lift are at least delta apart, so  fleet back at pi  >=  n * travel + (n - 1) * delta  for the busiest lift.

Run:
    python agv_experiments.py                      # 30 seeds, both rules, load sweep -> ./results_paper
    python agv_experiments.py --seeds 1-50 --horizons 600,1200,2400,4800,9600
"""
import argparse
import csv
import math
import os
import statistics as stats
from collections import Counter

from scipy import stats as sst

from agv_compare import parse_seeds, same_plans
from agv_core import AGV, Log, Params, metrics, run_pipeline
from agv_hybrid import run_hybrid
from agv_layouts import build_three_floors
from agv_multifloor_demo import make_jobs

CONFIGS = [("A", "Centralized, paper rule (wait only at π)"), ("B", "Centralized + lobbies, priority order"),
           ("D", "Centralized + lobbies, legs in time order"), ("C", "Hybrid: central + floor servers")]
COLORS = {"A": "#2a78d6", "B": "#eb6834", "D": "#8a5bd6", "C": "#1baf7a"}
MARKERS = {"A": "o", "B": "s", "D": "^", "C": "D"}
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"
METRICS = [  # key, label
    ("makespan", "Last delivery (makespan) (s)"),
    ("fleet_back", "Fleet back at π (s)"),
    ("tardiness", "Total tardiness (s)"),
    ("imbalance", "Load imbalance (s)"),
    ("wait_total", "Total waiting (s)"),
    ("wait_max", "Longest wait of one AGV (s)"),
]
PAIRS = [("B", "A", "lobbies"), ("D", "B", "time order"), ("C", "D", "splitting"), ("C", "B", "time order + splitting")]


def lift_lower_bound(L, plans, delta):
    n = Counter(frozenset((pl.R[m - 1], pl.R[m])) for pl in plans.values()
                for m in range(1, len(pl.R)) if L.is_lift(pl.R[m - 1], pl.R[m]))
    return max((k * L.delta_edge(*tuple(e)) + (k - 1) * delta for e, k in n.items()), default=0.0)


def run_one(cfg, seed, n_jobs, n_agvs, horizon, rule):
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule=rule)
    L = build_three_floors(lobbies=True)
    if cfg != "A":
        L.exempt = {L.pi} | L.lobbies
    jobs = make_jobs(L, prm, n_jobs, seed, horizon)
    agvs = [AGV(f"AGV-{k:02d}", k) for k in range(1, n_agvs + 1)]
    if cfg in ("A", "B"):
        res = run_pipeline(L, jobs, agvs, prm, Log())
    else:
        res = run_hybrid(L, jobs, agvs, prm, Log(), order="fcfs", shared=(cfg == "D"))
    assert not res["violations"], f"{cfg} seed {seed} rule {rule}: {res['violations'][:2]}"
    m = metrics(L, res["plans"], agvs, jobs, res["estimate"], res["calls"], prm)
    lb = lift_lower_bound(L, res["plans"], prm.delta)
    assert m["fleet_back_at_parking"] >= lb - 1e-6
    row = dict(config=cfg, seed=seed, rule=rule, horizon=horizon, jobs=n_jobs, agvs=n_agvs,
               makespan=m["makespan_last_delivery"], fleet_back=m["fleet_back_at_parking"],
               tardiness=m["tardiness_final"], tardiness_estimate=m["tardiness_estimate"],
               imbalance=m["load_imbalance"], wait_total=sum(m["waiting_at_parking"].values()),
               wait_max=max(m["waiting_at_parking"].values()), alg3_calls=m["alg3_calls"],
               lift_crossings=m["lift_crossings"], lift_lb=lb, messages=res.get("messages", 0))
    return row, res["plans"]


def ci95(xs):
    m = stats.mean(xs)
    if len(xs) < 2:
        return m, 0.0
    return m, sst.t.ppf(0.975, len(xs) - 1) * stats.stdev(xs) / math.sqrt(len(xs))


def paired(rows, a, b, key):
    """Paired comparison of config a vs b over the same seeds: mean difference, wins of a, Wilcoxon p."""
    va = {r["seed"]: r[key] for r in rows if r["config"] == a}
    vb = {r["seed"]: r[key] for r in rows if r["config"] == b}
    d = [va[s] - vb[s] for s in sorted(va)]
    wins = sum(x < -1e-9 for x in d)
    if all(abs(x) < 1e-9 for x in d):
        return stats.mean(d), wins, len(d), float("nan")
    return stats.mean(d), wins, len(d), sst.wilcoxon(d).pvalue


def table_main(rows, rule, seeds):
    sel = [r for r in rows if r["rule"] == rule]
    out = [f"track rule = {rule!r}  ({'paper: head-on only' if rule == 'reverse' else 'stricter: one AGV per track'})",
           f"{'metric (mean ± 95% CI)':<34}" + "".join(f"{c:>22}" for c, _ in CONFIGS)]
    for key, label in METRICS:
        cells = []
        for c, _ in CONFIGS:
            m, h = ci95([r[key] for r in sel if r["config"] == c])
            cells.append(f"{m:,.0f} ± {h:,.0f}")
        out.append(f"{label:<34}" + "".join(f"{x:>22}" for x in cells))
    lb = stats.mean(r["lift_lb"] for r in sel if r["config"] == "C")
    out.append(f"{'Lift lower bound on fleet back (s)':<34}{lb:>22,.0f}   (same routes in every config)")
    out += ["", f"paired tests over {len(seeds)} seeds (Wilcoxon signed-rank; wins = seeds where the first config is lower)"]
    for a, b, what in PAIRS:
        parts = []
        for key in ("makespan", "tardiness", "imbalance", "wait_max"):
            md, wins, n, p = paired(sel, a, b, key)
            ps = "identical" if math.isnan(p) else f"p={p:.1e}"
            parts.append(f"{key} {md:+,.0f} ({wins}/{n}, {ps})")
        out.append(f"  {a} vs {b} [{what}]: " + ";  ".join(parts))
    return out


def fig_main(rows, path):
    import matplotlib.pyplot as plt
    keys = [("makespan", "Last delivery (s)"), ("tardiness", "Total tardiness (s)"),
            ("imbalance", "Load imbalance (s)"), ("wait_max", "Longest wait of one AGV (s)")]
    rules = [("reverse", "paper track rule"), ("both", "strict track rule")]
    fig, axes = plt.subplots(2, 4, figsize=(16, 7.4))
    for i, (rule, rname) in enumerate(rules):
        sel = [r for r in rows if r["rule"] == rule]
        for j, (key, label) in enumerate(keys):
            ax = axes[i, j]
            ms = [ci95([r[key] for r in sel if r["config"] == c]) for c, _ in CONFIGS]
            xs = range(len(CONFIGS))
            ax.bar(xs, [m for m, _ in ms], color=[COLORS[c] for c, _ in CONFIGS], width=0.62,
                   edgecolor="white", linewidth=2)
            ax.errorbar(xs, [m for m, _ in ms], yerr=[h for _, h in ms], fmt="none", ecolor=INK, capsize=4, lw=1.2)
            for x, (m, h) in zip(xs, ms):
                ax.text(x, m + h, f"{m:,.0f}", ha="center", va="bottom", fontsize=8, color=INK)
            ax.set_xticks(list(xs), [c for c, _ in CONFIGS])
            ax.set_title(f"{label}\n{rname}", fontsize=9, loc="left", color=INK)
            ax.set_ylim(0, max(m + h for m, h in ms) * 1.15)
            _style(ax)
    handles = [plt.Rectangle((0, 0), 1, 1, color=COLORS[c]) for c, _ in CONFIGS]
    fig.legend(handles, [f"{c}  {n}" for c, n in CONFIGS], loc="lower center", ncol=4, frameon=False, fontsize=9)
    n = len({r["seed"] for r in rows})
    fig.suptitle(f"Mean over {n} job sets, error bars = 95% confidence interval (100 jobs, 20 AGVs, pickups in [0, 600] s)",
                 fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def fig_load(rows, path, rule):
    import matplotlib.pyplot as plt
    sel = [r for r in rows if r["rule"] == rule]
    hs = sorted({r["horizon"] for r in sel})
    keys = [("fleet_back", "Fleet back at π (s)"), ("tardiness", "Total tardiness (s)"),
            ("imbalance", "Load imbalance (s)"), ("wait_max", "Longest wait of one AGV (s)")]
    fig, axes = plt.subplots(1, 4, figsize=(17, 4.8))
    for ax, (key, label) in zip(axes, keys):
        for c, name in CONFIGS:
            ms = [ci95([r[key] for r in sel if r["config"] == c and r["horizon"] == h]) for h in hs]
            y = [m for m, _ in ms]
            ax.fill_between(hs, [m - h for m, h in ms], [m + h for m, h in ms], color=COLORS[c], alpha=0.15, lw=0)
            ax.plot(hs, y, color=COLORS[c], lw=2, ls="--" if c == "D" else "-", marker=MARKERS[c], ms=6, mec="white",
                    mew=1.5, zorder=3 if c == "D" else 2, label=f"{c}  {name}")
            if c != "D":                                   # D lies exactly on C (same plans): one label "C = D"
                ax.annotate("C = D" if c == "C" else c, (hs[-1], y[-1]), xytext=(6, 0), textcoords="offset points",
                            va="center", fontsize=9, color=INK2)
        if key == "fleet_back":
            lb = [stats.mean(r["lift_lb"] for r in sel if r["config"] == "C" and r["horizon"] == h) for h in hs]
            ax.plot(hs, lb, color=INK2, lw=1.2, ls="--", label="lift lower bound")
            ax.plot(hs, hs, color=INK2, lw=1, ls=":", label="pickup horizon")
        ax.set_xscale("log")
        ax.set_xticks(hs, [f"{h:,}" for h in hs])
        ax.minorticks_off()
        ax.set_xlabel("pickup times spread over [0, H] s", color=INK2, fontsize=9)
        ax.set_title(label, fontsize=10, loc="left", color=INK)
        ax.set_ylim(bottom=0)
        _style(ax)
    h1, l1 = axes[0].get_legend_handles_labels()
    fig.legend(h1, l1, loc="lower center", ncol=6, frameon=False, fontsize=9)
    n = len({r["seed"] for r in sel})
    fig.suptitle(f"Load sweep ({'paper' if rule == 'reverse' else 'strict'} track rule): 100 jobs, 20 AGVs, "
                 f"mean over {n} job sets, band = 95% CI. Smaller H = heavier load.", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.08, 1, 0.95))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=INK2, labelsize=8)


def write_csv(path, rows):
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1-30")
    ap.add_argument("--jobs", type=int, default=100)
    ap.add_argument("--agvs", type=int, default=20)
    ap.add_argument("--horizons", default="600,1200,2400,4800,9600")
    ap.add_argument("--outdir", default="results_paper")
    a = ap.parse_args()

    import sys
    sys.stdout.reconfigure(errors="replace")      # the Windows console cannot print pi / +-; the file is UTF-8
    import matplotlib
    matplotlib.use("Agg")
    os.makedirs(a.outdir, exist_ok=True)
    out = lambda f: os.path.join(a.outdir, f)
    seeds = parse_seeds(a.seeds)
    horizons = [int(x) for x in a.horizons.split(",")]

    rows, identical = [], Counter()
    for rule in ("reverse", "both"):
        for h in horizons:
            for s in seeds:
                plans = {}
                for c, _ in CONFIGS:
                    r, plans[c] = run_one(c, s, a.jobs, a.agvs, h, rule)
                    rows.append(r)
                identical[(rule, h)] += same_plans(plans["C"], plans["D"])
            print(f"rule {rule:<7} horizon {h:>5}: done ({len(seeds)} seeds)")
    write_csv(out("runs.csv"), rows)

    main_rows = [r for r in rows if r["horizon"] == horizons[0]]
    txt = [f"PAPER EXPERIMENTS - {a.jobs} jobs, {a.agvs} AGVs, {len(seeds)} job sets (seeds {seeds[0]}..{seeds[-1]})",
           "every plan verified conflict-free by agv_core.verify() under its own track rule", ""]
    txt += [f"  {c}  {n}" for c, n in CONFIGS] + [""]
    txt.append("D (one planner) vs C (floor servers), same leg order: identical plans in "
               + ", ".join(f"{v}/{len(seeds)} ({k[0]}, H={k[1]})" for k, v in identical.items()))
    txt.append("")
    for rule in ("reverse", "both"):
        txt += [f"=== MAIN RESULT, pickup horizon H = {horizons[0]} s " + "=" * 40] + table_main(main_rows, rule, seeds) + [""]

    for rule in ("reverse", "both"):
        txt += [f"=== LOAD SWEEP, track rule {rule!r}: mean (95% CI half-width); fleet back / lift lower bound"]
        txt.append(f"{'H (s)':>7} {'metric':<12}" + "".join(f"{c:>20}" for c, _ in CONFIGS) + f"{'lift LB':>10}")
        for h in horizons:
            sel = [r for r in rows if r["rule"] == rule and r["horizon"] == h]
            lb = stats.mean(r["lift_lb"] for r in sel if r["config"] == "C")
            for key in ("fleet_back", "tardiness", "imbalance", "wait_max"):
                cells = []
                for c, _ in CONFIGS:
                    m, hw = ci95([r[key] for r in sel if r["config"] == c])
                    cells.append(f"{m:,.0f} ({hw:,.0f})")
                txt.append(f"{h:>7} {key:<12}" + "".join(f"{x:>20}" for x in cells)
                           + (f"{lb:>10,.0f}" if key == "fleet_back" else ""))
            parts = []
            for x, y, _ in PAIRS[1:2] + PAIRS[3:]:
                md, wins, n, p = paired(sel, x, y, "tardiness")
                parts.append(f"{x}<{y} tardiness in {wins}/{n} (p={p:.1e})")
            txt.append(f"{'':>7} {'':<12}" + ";  ".join(parts))
        txt.append("")

    open(out("summary.txt"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("\n".join(txt))
    fig_main(main_rows, out("fig1_main_ci.png"))
    fig_load(rows, out("fig2_load_sweep_paper_rule.png"), "reverse")
    fig_load(rows, out("fig3_load_sweep_strict_rule.png"), "both")
    print(f"\nfiles written to {os.path.abspath(a.outdir)}")


if __name__ == "__main__":
    main()
