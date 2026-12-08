"""
agv_experiments_baselines.py - our methods vs standard MAPF baselines (agv_baselines.py), same jobs and model
=============================================================================================================
All methods: same Algorithm-1 routes, lift car model, paper track rule, checked by verify_lift().

  A          wait only at pi, priority order (the paper)
  P-SIPP     wait at ANY node (a waiting AGV blocks the node), earliest timing per AGV, priority order
  PBS        priority-based search over AGV orders, SIPP low level, wait at any node
  P-SIPP+L   P-SIPP + unlimited lift lobbies
  PBS+L      PBS + unlimited lift lobbies
  B(inf)     wait at pi / unlimited lobbies, priority order
  D(inf)     = hybrid C: wait at pi / unlimited lobbies, legs in time order
  E(4)       = hybrid C + WIP limit at pi, lobbies with 4 waiting slots (W tuned in agv_experiments_lifts.py)

Run:  python agv_experiments_baselines.py [--seeds 1-30] [--horizons 600,2400]   -> ./results_baselines
"""
import argparse
import csv
import math
import os
import statistics as stats
import time

from agv_baselines import run_pbs, run_psipp
from agv_compare import parse_seeds
from agv_core import AGV, INF, Log, Params, metrics
from agv_experiments import _style, ci95, paired, write_csv, INK, INK2
from agv_layouts import LIFT_LENGTHS, build_three_floors
from agv_lift_planner import LiftModel, run_lift_planner
from agv_multifloor_demo import make_jobs

METHODS = ["A", "P-SIPP", "PBS", "P-SIPP+L", "PBS+L", "B(inf)", "D(inf)", "E(4)"]
OURS = ["B(inf)", "D(inf)", "E(4)"]
COLORS = {"A": "#2a78d6", "P-SIPP": "#9a9890", "PBS": "#6b6a64", "P-SIPP+L": "#c9a227", "PBS+L": "#a87d00",
          "B(inf)": "#eb6834", "D(inf)": "#8a5bd6", "E(4)": "#1baf7a"}


def tuned_wip(horizon, path="results_lifts/runs.csv"):
    """W chosen for E(k=4) by agv_experiments_lifts.py on its tuning seeds."""
    for r in csv.DictReader(open(path)):
        if r["config"] == "E" and r["k"] == "4" and int(float(r["horizon"])) == horizon:
            return int(float(r["wip"]))
    raise SystemExit("run agv_experiments_lifts.py first (needs the tuned WIP limit)")


def run_one(method, seed, horizon, wip4, n_jobs=100, n_agvs=20):
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule="reverse")
    lift = LiftModel()
    L = build_three_floors(lobbies=True, lift_lengths={e: lift.trip for e in LIFT_LENGTHS})
    jobs = make_jobs(L, prm, n_jobs, seed, horizon)
    agvs = [AGV(f"AGV-{i:02d}", i) for i in range(1, n_agvs + 1)]
    tic = time.perf_counter()
    if method in ("P-SIPP", "PBS", "P-SIPP+L", "PBS+L"):
        L.exempt = set(L.G.nodes)                       # waiting anywhere (for the "waiting" metric)
        lob = method.endswith("+L")
        res = (run_psipp(L, jobs, agvs, prm, Log(), lift, lobbies=lob) if method.startswith("P-SIPP")
               else run_pbs(L, jobs, agvs, prm, Log(), lift, lobbies=lob))
    else:
        buffers = {L.pi} | (set() if method == "A" else L.lobbies)
        L.exempt = buffers
        order = "priority" if method in ("A", "B(inf)") else "time"
        k = 4 if method == "E(4)" else INF
        res = run_lift_planner(L, jobs, agvs, prm, Log(), buffers, order, k, lift,
                               wip=wip4 if method == "E(4)" else None)
    cpu = time.perf_counter() - tic
    if res["plans"] is None:
        return dict(method=method, seed=seed, horizon=horizon, solved=False, cpu_s=cpu)
    assert not res["violations"], f"{method} seed {seed}: {res['violations'][:3]}"
    m = metrics(L, res["plans"], agvs, jobs, res["estimate"], res["calls"], prm)
    return dict(method=method, seed=seed, horizon=horizon, solved=True, cpu_s=cpu,
                makespan=m["makespan_last_delivery"], fleet_back=m["fleet_back_at_parking"],
                tardiness=m["tardiness_final"], wait_total=sum(m["waiting_at_parking"].values()),
                wait_max=max(m["waiting_at_parking"].values()), pbs_nodes=res.get("pbs_expanded", ""))


def fig(rows, horizons, path):
    import matplotlib.pyplot as plt
    keys = [("makespan", "Last delivery (s)"), ("tardiness", "Total tardiness (s)"), ("cpu_s", "Planning time (s)")]
    fig, axes = plt.subplots(len(horizons), 3, figsize=(16, 4.6 * len(horizons)), squeeze=False)
    for i, h in enumerate(horizons):
        for j, (key, lab) in enumerate(keys):
            ax = axes[i, j]
            ms = [ci95([r[key] for r in rows if r["horizon"] == h and r["method"] == mth and r["solved"]])
                  for mth in METHODS]
            xs = range(len(METHODS))
            ax.bar(xs, [m for m, _ in ms], color=[COLORS[x] for x in METHODS], width=0.66, edgecolor="white", lw=2)
            ax.errorbar(xs, [m for m, _ in ms], yerr=[e for _, e in ms], fmt="none", ecolor=INK, capsize=3, lw=1)
            for x, (m, e) in zip(xs, ms):
                ax.text(x, m + e, f"{m:,.0f}" if key != "cpu_s" else f"{m:.2f}", ha="center", va="bottom",
                        fontsize=7.5, color=INK)
            ax.set_xticks(list(xs), METHODS, rotation=30, ha="right", fontsize=8)
            ax.set_title(f"{lab}, pickups in [0, {h:,}] s", fontsize=10, loc="left", color=INK)
            ax.set_ylim(0, max(m + e for m, e in ms) * 1.15)
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}" if v >= 10 else f"{v:g}"))
            _style(ax)
    n = len({r["seed"] for r in rows})
    fig.suptitle(f"Our methods (orange, purple, green) vs MAPF baselines (grey: wait anywhere; gold: + lobbies). "
                 f"Mean over {n} job sets, 95% CI; 100 jobs, 20 AGVs, lift car model", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main():
    import sys
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1-30")
    ap.add_argument("--horizons", default="600,2400")
    ap.add_argument("--outdir", default="results_baselines")
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    os.makedirs(a.outdir, exist_ok=True)
    out = lambda f: os.path.join(a.outdir, f)
    seeds, horizons = parse_seeds(a.seeds), [int(x) for x in a.horizons.split(",")]

    rows = []
    for h in horizons:
        w = tuned_wip(h)
        for s in seeds:
            for mth in METHODS:
                rows.append(run_one(mth, s, h, w))
        print(f"horizon {h}: done (E(4) uses W = {w})")
    write_csv(out("runs.csv"), [dict(r) for r in rows])

    keys = [("makespan", "makespan"), ("fleet_back", "fleet back"), ("tardiness", "tardiness"),
            ("wait_max", "longest wait"), ("cpu_s", "planning time (s)")]
    txt = [f"OUR METHODS vs MAPF BASELINES - 100 jobs, 20 AGVs, {len(seeds)} job sets, lift car model, paper track rule",
           "same Algorithm-1 routes for every method (SIPP/PBS choose timing only); every plan verified by verify_lift()",
           "PBS: depth-first, SIPP low level, limit 2000 nodes / 60 s", ""]
    for h in horizons:
        txt.append(f"=== pickups in [0, {h}] s  -  mean ± 95% CI   (E(4): W = {tuned_wip(h)})")
        txt.append(f"{'method':<11}{'solved':>8}" + "".join(f"{lab:>22}" for _, lab in keys) + f"{'PBS nodes':>11}")
        for mth in METHODS:
            sel = [r for r in rows if r["horizon"] == h and r["method"] == mth]
            ok = [r for r in sel if r["solved"]]
            cells = []
            for key, _ in keys:
                m, e = ci95([r[key] for r in ok])
                cells.append(f"{m:,.0f} ± {e:,.0f}" if key != "cpu_s" else f"{m:.3f} ± {e:.3f}")
            nodes = f"{stats.mean(r['pbs_nodes'] for r in ok):,.0f}" if mth.startswith("PBS") else "-"
            txt.append(f"{mth:<11}{len(ok):>5}/{len(sel):<2}" + "".join(f"{x:>22}" for x in cells) + f"{nodes:>11}")
        txt.append("")
        txt.append("paired tests (Wilcoxon; wins = job sets where the first is lower; only job sets both solved):")
        sel = [dict(r, config=r["method"]) for r in rows if r["horizon"] == h and r["solved"]]
        for x, y in (("PBS", "P-SIPP"), ("PBS+L", "P-SIPP+L"), ("P-SIPP+L", "P-SIPP"), ("D(inf)", "PBS+L"),
                     ("E(4)", "PBS+L"), ("D(inf)", "P-SIPP+L"), ("B(inf)", "P-SIPP+L"), ("E(4)", "PBS")):
            both = ({r["seed"] for r in sel if r["config"] == x} & {r["seed"] for r in sel if r["config"] == y})
            pair = [r for r in sel if r["seed"] in both]
            parts = []
            for key in ("makespan", "tardiness", "wait_max"):
                md, wins, n, p = paired(pair, x, y, key)
                ps = "identical" if math.isnan(p) else f"p={p:.1e}"
                parts.append(f"{key} {md:+,.0f} ({wins}/{n}, {ps})")
            txt.append(f"  {x:>9} vs {y:<9}: " + ";  ".join(parts))
        txt.append("")
    open(out("summary.txt"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("\n".join(txt))
    fig(rows, horizons, out("fig1_vs_baselines.png"))
    print(f"\nfiles written to {os.path.abspath(a.outdir)}")


if __name__ == "__main__":
    main()
