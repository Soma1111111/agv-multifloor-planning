"""
agv_experiments_layouts.py - generality (4 layouts) and scalability of our methods vs the MAPF baselines
========================================================================================================
Layouts (all with lift lobbies, lift car model: trip 50 s, empty move 40 s; one parking station pi):
  L1  original 3-floor factory (agv_layouts.build_three_floors)        35 nodes   100 jobs  20 AGVs
  L2  3 floors, 6x6 grid, 2 lifts per floor pair                       116 nodes   150 jobs  20 AGVs
  L3  4 floors, 5x10 warehouse (aisles + 3 cross-aisles), 2 lifts     212 nodes   200 jobs  30 AGVs
  L4  5 floors, 8x8 grid, 3 lifts per floor pair                       344 nodes   300 jobs  40 AGVs
Load: pickup times in [0, H] with H = 6 s x jobs (heavy, as 100 jobs in 600 s) or 24 s x jobs (medium).
Methods: A, B(inf), D(inf) (= hybrid C), D(4) (lobbies with 4 waiting slots), E(4) (= D(4) + WIP limit at pi),
P-SIPP+L, PBS+L.
E's WIP limit W is tuned per layout and load on separate job sets (seeds 101-105).

Scalability: planning time vs layout size (3 floors, n x n grid) and vs fleet size (L2, jobs = 5 x AGVs).

Run:  python agv_experiments_layouts.py [--seeds 1-20] [--skip-scaling]   -> ./results_layouts
"""
import argparse
import math
import os
import statistics as stats
import time

from agv_baselines import run_pbs, run_psipp
from agv_compare import parse_seeds
from agv_core import AGV, INF, Log, Params, metrics
from agv_experiments import _style, ci95, paired, write_csv, INK, INK2
from agv_layouts import LIFT_LENGTHS, build_generated, build_three_floors
from agv_lift_planner import LiftModel, run_lift_planner
from agv_multifloor_demo import make_jobs

LIFT = LiftModel()
LAYOUTS = {  # name: (builder kwargs or None for the original, jobs, AGVs)
    "L1": (None, 100, 20),
    "L2": (dict(floors=3, rows=6, cols=6, kind="grid", lifts_per_pair=2), 150, 20),
    "L3": (dict(floors=4, rows=5, cols=10, kind="warehouse", lifts_per_pair=2), 200, 30),
    "L4": (dict(floors=5, rows=8, cols=8, kind="grid", lifts_per_pair=3), 300, 40),
}
LOADS = {"heavy": 6, "medium": 24}                 # seconds of pickup horizon per job
METHODS = ["A", "B(inf)", "D(inf)", "D(4)", "E(4)", "P-SIPP+L", "PBS+L"]
COLORS = {"A": "#2a78d6", "B(inf)": "#eb6834", "D(inf)": "#8a5bd6", "D(4)": "#c3a9ee", "E(4)": "#1baf7a",
          "P-SIPP+L": "#c9a227", "PBS+L": "#a87d00"}
MARKERS = {"A": "o", "B(inf)": "s", "D(inf)": "^", "D(4)": "^", "E(4)": "D", "P-SIPP+L": "v", "PBS+L": "P"}
TUNE_SEEDS = range(101, 106)
PBS_LIMIT = 60.0


def layout(kw):
    if kw is None:
        return build_three_floors(lobbies=True, lift_lengths={e: LIFT.trip for e in LIFT_LENGTHS})
    return build_generated(lift_length=LIFT.trip, **kw)


def run(method, kw, n_jobs, n_agvs, horizon, seed, wip=None):
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule="reverse")
    L = layout(kw)
    jobs = make_jobs(L, prm, n_jobs, seed, horizon)
    agvs = [AGV(f"AGV-{i:02d}", i) for i in range(1, n_agvs + 1)]
    tic = time.perf_counter()
    if method in ("P-SIPP+L", "PBS+L"):
        L.exempt = set(L.G.nodes)
        res = (run_psipp(L, jobs, agvs, prm, Log(), LIFT, lobbies=True) if method == "P-SIPP+L"
               else run_pbs(L, jobs, agvs, prm, Log(), LIFT, lobbies=True, time_limit=PBS_LIMIT))
    else:
        buffers = {L.pi} | (set() if method == "A" else L.lobbies)
        L.exempt = buffers
        res = run_lift_planner(L, jobs, agvs, prm, Log(), buffers,
                               "priority" if method in ("A", "B(inf)") else "time",
                               4 if method in ("D(4)", "E(4)") else INF, LIFT, wip=wip if method == "E(4)" else None)
    cpu = time.perf_counter() - tic
    row = dict(method=method, seed=seed, horizon=horizon, jobs=n_jobs, agvs=n_agvs, nodes=L.G.number_of_nodes(),
               cpu_s=cpu, solved=res["plans"] is not None, wip=wip or "")
    if not row["solved"]:
        return row
    assert not res["violations"], f"{method} seed {seed}: {res['violations'][:3]}"
    m = metrics(L, res["plans"], agvs, jobs, res["estimate"], res["calls"], prm)
    row.update(makespan=m["makespan_last_delivery"], tardiness=m["tardiness_final"],
               wait_max=max(m["waiting_at_parking"].values()), pbs_nodes=res.get("pbs_expanded", ""))
    return row


def tune_wip(kw, n_jobs, n_agvs, horizon):
    cands = sorted({max(2, round(n_agvs * x)) for x in (0.25, 0.35, 0.5, 0.7, 1.0)})
    score = {w: stats.mean(run("E(4)", kw, n_jobs, n_agvs, horizon, s, w)["makespan"] for s in TUNE_SEEDS)
             for w in cands}
    return min(score, key=score.get), score


def fig_layouts(rows, path):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(16, 8.6))
    for i, load in enumerate(LOADS):
        for j, (key, lab) in enumerate([("makespan", "Last delivery"), ("tardiness", "Total tardiness")]):
            ax = axes[i, j]
            names = list(LAYOUTS)
            width = 0.8 / len(METHODS)
            for t, mth in enumerate(METHODS):
                ys, es = [], []
                for ln in names:
                    ref = {r["seed"]: r[key] for r in rows if r["layout"] == ln and r["load"] == load
                           and r["method"] == "D(inf)"}
                    rel = [r[key] / ref[r["seed"]] for r in rows if r["layout"] == ln and r["load"] == load
                           and r["method"] == mth and r["solved"] and ref.get(r["seed"])]
                    m, e = ci95(rel)
                    ys.append(m)
                    es.append(e)
                xs = [x + (t - (len(METHODS) - 1) / 2) * width for x in range(len(names))]
                ax.bar(xs, ys, width=width * 0.92, color=COLORS[mth], label=mth, edgecolor="white", lw=1)
                ax.errorbar(xs, ys, yerr=es, fmt="none", ecolor=INK, capsize=2, lw=0.8)
            ax.axhline(1.0, color=INK2, lw=1, ls="--")
            ax.set_xticks(range(len(names)), [f"{n}\n{rows_nodes(rows, n)} nodes" for n in names])
            ax.set_yscale("log")
            ax.set_yticks([0.75, 1, 1.5, 2, 3, 4, 6, 10], ["0.75", "1", "1.5", "2", "3", "4", "6", "10"])
            ax.minorticks_off()
            ax.set_title(f"{lab} relative to D(inf) = hybrid C (lower is better), {load} load", fontsize=10,
                         loc="left", color=INK)
            _style(ax)
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=7, frameon=False, fontsize=9)
    n = len({r["seed"] for r in rows})
    fig.suptitle(f"Four layouts: mean ratio to D(inf) over {n} job sets (paired per job set), 95% CI",
                 fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def rows_nodes(rows, name):
    return next(r["nodes"] for r in rows if r["layout"] == name)


def fig_scaling(srows, path):
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.8))
    for ax, study, xkey, xlab in ((axes[0], "size", "nodes", "nodes in the layout (3 floors, n x n grid)"),
                                  (axes[1], "fleet", "agvs", "AGVs (jobs = 5 x AGVs, layout L2)")):
        sel = [r for r in srows if r["study"] == study]
        for mth in ("A", "D(inf)", "P-SIPP+L", "PBS+L"):
            xs = sorted({r[xkey] for r in sel if r["method"] == mth})
            ys = [stats.mean(r["cpu_s"] for r in sel if r["method"] == mth and r[xkey] == x) for x in xs]
            ax.plot(xs, ys, color=COLORS[mth], marker=MARKERS[mth], lw=2, ms=6, mec="white", mew=1.2, label=mth)
            fails = [x for x in xs if any(not r["solved"] for r in sel if r["method"] == mth and r[xkey] == x)]
            for x in fails:
                ax.annotate("time limit", (x, ys[xs.index(x)]), xytext=(4, 6), textcoords="offset points",
                            fontsize=8, color=INK2)
        ax.set_yscale("log")
        ax.set_xlabel(xlab, color=INK2, fontsize=9)
        ax.set_title("Planning time (s), mean over job sets", fontsize=10, loc="left", color=INK)
        ax.legend(frameon=False, fontsize=8)
        _style(ax)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main():
    import sys
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1-20")
    ap.add_argument("--scaling-seeds", default="1-3")
    ap.add_argument("--skip-scaling", action="store_true")
    ap.add_argument("--outdir", default="results_layouts")
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    os.makedirs(a.outdir, exist_ok=True)
    out = lambda f: os.path.join(a.outdir, f)
    seeds = parse_seeds(a.seeds)

    rows, tuned = [], {}
    for ln, (kw, nj, na) in LAYOUTS.items():
        for load, per_job in LOADS.items():
            h = per_job * nj
            tuned[(ln, load)] = tune_wip(kw, nj, na, h)
            w = tuned[(ln, load)][0]
            for s in seeds:
                for mth in METHODS:
                    r = run(mth, kw, nj, na, h, s, w)
                    r.update(layout=ln, load=load)
                    rows.append(r)
            print(f"{ln} {load}: done (W = {w})", flush=True)
            write_csv(out("runs.csv"), rows)

    txt = [f"FOUR LAYOUTS - {len(seeds)} job sets per cell, lift car model, paper track rule; every plan verified",
           f"PBS+L: depth-first PBS with SIPP low level, time limit {PBS_LIMIT:g} s", ""]
    for ln, (kw, nj, na) in LAYOUTS.items():
        for load in LOADS:
            sel = [r for r in rows if r["layout"] == ln and r["load"] == load]
            w, sc = tuned[(ln, load)]
            txt.append(f"=== {ln}: {sel[0]['nodes']} nodes, {nj} jobs, {na} AGVs, {load} load (H = {LOADS[load] * nj} s); "
                       f"E(4) W = {w}  (tuning: " + ", ".join(f"{x}:{v:,.0f}" for x, v in sc.items()) + ")")
            txt.append(f"{'method':<10}{'solved':>8}{'makespan':>20}{'tardiness':>24}{'longest wait':>20}{'time (s)':>16}")
            for mth in METHODS:
                s_ = [r for r in sel if r["method"] == mth]
                ok = [r for r in s_ if r["solved"]]
                c = [ci95([r[k] for r in ok]) for k in ("makespan", "tardiness", "wait_max", "cpu_s")]
                txt.append(f"{mth:<10}{len(ok):>5}/{len(s_):<2}" + f"{c[0][0]:>12,.0f} ± {c[0][1]:<5,.0f}"
                           + f"{c[1][0]:>14,.0f} ± {c[1][1]:<7,.0f}" + f"{c[2][0]:>12,.0f} ± {c[2][1]:<5,.0f}"
                           + f"{c[3][0]:>9.2f} ± {c[3][1]:.2f}")
            pairs = [dict(r, config=r["method"]) for r in sel if r["solved"]]
            for x, y in (("D(inf)", "PBS+L"), ("E(4)", "PBS+L"), ("D(inf)", "B(inf)"), ("E(4)", "D(4)")):
                both = {r["seed"] for r in pairs if r["config"] == x} & {r["seed"] for r in pairs if r["config"] == y}
                pr = [r for r in pairs if r["seed"] in both]
                parts = []
                for key in ("makespan", "tardiness"):
                    md, wins, n, p = paired(pr, x, y, key)
                    parts.append(f"{key} {md:+,.0f} ({wins}/{n}, " + ("identical" if math.isnan(p) else f"p={p:.1e}") + ")")
                txt.append(f"  {x:>7} vs {y:<7}: " + ";  ".join(parts))
            txt.append("")

    srows = []
    if not a.skip_scaling:
        sseeds = parse_seeds(a.scaling_seeds)
        for n in (4, 6, 8, 10, 12):
            kw = dict(floors=3, rows=n, cols=n, kind="grid", lifts_per_pair=2)
            for s in sseeds:
                for mth in ("A", "D(inf)", "P-SIPP+L", "PBS+L"):
                    r = run(mth, kw, 100, 20, 600, s)
                    r.update(study="size")
                    srows.append(r)
            print(f"scaling size n={n}: done", flush=True)
        kw = LAYOUTS["L2"][0]
        for na in (10, 20, 40, 80):
            for s in sseeds:
                for mth in ("A", "D(inf)", "P-SIPP+L", "PBS+L"):
                    r = run(mth, kw, 5 * na, na, 6 * 5 * na, s)
                    r.update(study="fleet")
                    srows.append(r)
            print(f"scaling fleet {na}: done", flush=True)
        write_csv(out("scaling.csv"), srows)
        txt.append("=== SCALABILITY: mean planning time (s) [solved/runs]")
        for study, xkey in (("size", "nodes"), ("fleet", "agvs")):
            sel = [r for r in srows if r["study"] == study]
            txt.append(f"{study:<6} {xkey:>6}" + "".join(f"{m:>18}" for m in ("A", "D(inf)", "P-SIPP+L", "PBS+L")))
            for x in sorted({r[xkey] for r in sel}):
                cells = []
                for mth in ("A", "D(inf)", "P-SIPP+L", "PBS+L"):
                    rs = [r for r in sel if r["method"] == mth and r[xkey] == x]
                    cells.append(f"{stats.mean(r['cpu_s'] for r in rs):.2f} [{sum(r['solved'] for r in rs)}/{len(rs)}]")
                txt.append(f"{'':<6} {x:>6}" + "".join(f"{c:>18}" for c in cells))
        txt.append("")

    open(out("summary.txt"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("\n".join(txt))
    fig_layouts(rows, out("fig1_layouts.png"))
    if srows:
        fig_scaling(srows, out("fig2_scaling.png"))
    print(f"\nfiles written to {os.path.abspath(a.outdir)}")


if __name__ == "__main__":
    main()
