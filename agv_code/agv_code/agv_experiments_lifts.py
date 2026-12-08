"""
agv_experiments_lifts.py - finite lift lobbies + lift car model (agv_lift_planner.py)
====================================================================================
Configurations (3-floor layout with lift lobbies, the same Algorithm-1 assignment, paper track rule):
  A      AGVs wait only at pi, legs in priority order (the paper)
  B(k)   pi + lobbies holding k AGVs each, priority order
  D(k)   pi + lobbies holding k AGVs each, legs in time order  (the hybrid C gives the same plans; its messages,
         incl. updates of windows on another floor when a full lobby pushes a wait back, are reported)
  E(k)   D(k) + admission control at pi: at most W AGVs away from pi at a time (WIP limit, central server).
         W is TUNED per (k, load) on separate job sets (seeds 101-110) and then evaluated on the test seeds.
Lift: one car per lift, trip = ride + 2 door, empty repositioning (LiftModel); "old" = earlier model
(trip = ride, no car position) for k = inf only.

Lift lower bound (car model): a lift with n_up and n_down trips needs at least
    n * trip + (n - 1) * delta + max(0, |n_up - n_down| - 1) * empty
seconds, and every trip ends before the fleet is back at pi.

Run:  python agv_experiments_lifts.py [--seeds 1-30] [--horizons 600,2400]   -> ./results_lifts
"""
import argparse
import csv
import math
import os
import statistics as stats
from collections import Counter, defaultdict

from agv_core import AGV, INF, Log, Params, metrics
from agv_experiments import _style, ci95, paired, write_csv, INK, INK2
from agv_compare import parse_seeds
from agv_layouts import LIFT_LENGTHS, build_three_floors
from agv_lift_planner import OLD_LIFTS, LiftModel, run_lift_planner
from agv_multifloor_demo import make_jobs

CAPS = [1, 2, 4, INF]
WIPS = [2, 3, 4, 6, 8, 10, 12, 14, 16, 20]          # candidates for the WIP limit (20 = no limit = D)
TUNE_SEEDS = range(101, 111)
COLORS = {"A": "#2a78d6", "B": "#eb6834", "D": "#8a5bd6", "E": "#1baf7a"}
MARKERS = {"A": "o", "B": "s", "D": "^", "E": "D"}
NAMES = {"A": "A  wait only at π (paper)", "B": "B  lobbies, priority order", "D": "D = C  lobbies, time order",
         "E": "E  = C + WIP limit at π (tuned)"}


def kname(k):
    return "inf" if k == INF else str(k)


def lift_lb(L, plans, delta, lift):
    per_lift = defaultdict(Counter)                       # lift -> trips per direction
    for pl in plans.values():
        for m in range(1, len(pl.R)):
            u, v = pl.R[m - 1], pl.R[m]
            if L.is_lift(u, v):
                per_lift[frozenset((u, v))][(u, v)] += 1
    best = 0.0
    for c in per_lift.values():
        n_up, n_dn = (list(c.values()) + [0])[:2]
        n = n_up + n_dn
        best = max(best, n * lift.trip + (n - 1) * delta + max(0, abs(n_up - n_dn) - 1) * lift.empty)
    return best


def run_one(cfg, k, seed, horizon, lift, n_jobs=100, n_agvs=20, wip=None):
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule="reverse")
    L = build_three_floors(lobbies=True, lift_lengths={e: lift.trip for e in LIFT_LENGTHS})
    buffers = {L.pi} | (set() if cfg == "A" else L.lobbies)
    L.exempt = buffers                                  # waiting points (used by metrics for "waiting")
    jobs = make_jobs(L, prm, n_jobs, seed, horizon)
    agvs = [AGV(f"AGV-{i:02d}", i) for i in range(1, n_agvs + 1)]
    res = run_lift_planner(L, jobs, agvs, prm, Log(), buffers, "time" if cfg in ("D", "E") else "priority",
                           INF if cfg == "A" else k, lift, wip=wip if cfg == "E" else None)
    assert not res["violations"], f"{cfg} k={k} seed {seed}: {res['violations'][:3]}"
    m = metrics(L, res["plans"], agvs, jobs, res["estimate"], res["calls"], prm)
    lb = lift_lb(L, res["plans"], prm.delta, lift)
    assert m["fleet_back_at_parking"] >= lb - 1e-6
    return dict(config=cfg, k=kname(k), lift="car" if lift.empty else "old", seed=seed, horizon=horizon,
                makespan=m["makespan_last_delivery"], fleet_back=m["fleet_back_at_parking"],
                tardiness=m["tardiness_final"], imbalance=m["load_imbalance"],
                wait_total=sum(m["waiting_at_parking"].values()), wait_max=max(m["waiting_at_parking"].values()),
                lift_lb=lb, alg3_calls=len(res["calls"]), fallbacks=sum(c["fallback"] for c in res["calls"]),
                messages=res["messages"] if cfg in ("D", "E") else 0,
                cross_floor_updates=res["cross_floor_updates"] if cfg in ("D", "E") else 0, wip=wip or "")


def tune_wip(k, horizon, lift):
    """WIP limit with the lowest mean makespan on the tuning job sets (never the test seeds)."""
    score = {w: stats.mean(run_one("E", k, s, horizon, lift, wip=w)["makespan"] for s in TUNE_SEEDS) for w in WIPS}
    return min(score, key=score.get), score


def label(cfg, k):
    return "A" if cfg == "A" else f"{cfg}(k={k})"


def fig_caps(rows, horizons, path):
    import matplotlib.pyplot as plt
    keys = [("makespan", "Last delivery (s)"), ("tardiness", "Total tardiness (s)"), ("wait_max", "Longest wait of one AGV (s)")]
    ks = [kname(k) for k in CAPS]
    fig, axes = plt.subplots(len(horizons), 3, figsize=(15, 4.4 * len(horizons)), squeeze=False)
    for i, h in enumerate(horizons):
        sel = [r for r in rows if r["horizon"] == h and r["lift"] == "car"]
        for j, (key, lab) in enumerate(keys):
            ax = axes[i, j]
            xs = list(range(len(ks)))
            mA, hA = ci95([r[key] for r in sel if r["config"] == "A"])
            ax.axhline(mA, color=COLORS["A"], lw=1.6, ls=":", label=NAMES["A"])
            ax.axhspan(mA - hA, mA + hA, color=COLORS["A"], alpha=0.10, lw=0)
            for c in ("B", "D", "E"):
                ms = [ci95([r[key] for r in sel if r["config"] == c and r["k"] == k]) for k in ks]
                ax.errorbar(xs, [m for m, _ in ms], yerr=[e for _, e in ms], color=COLORS[c], lw=2, marker=MARKERS[c],
                            ms=7, mec="white", mew=1.5, capsize=4, label=NAMES[c])
                ax.annotate({"D": "D = C"}.get(c, c), (xs[-1], ms[-1][0]), xytext=(8, {"D": 7, "E": -7}.get(c, 0)),
                            textcoords="offset points",
                            va="center", fontsize=9, color=INK2)
            ax.set_xticks(xs, ks)
            ax.set_xlim(-0.3, len(ks) - 0.5)
            ax.set_xlabel("lobby capacity k (AGVs per lobby)", color=INK2, fontsize=9)
            ax.set_title(f"{lab}, pickups in [0, {h:,}] s", fontsize=10, loc="left", color=INK)
            ax.set_ylim(bottom=0)
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
            _style(ax)
    hd, lb = axes[0, 0].get_legend_handles_labels()
    fig.legend(hd, lb, loc="lower center", ncol=4, frameon=False, fontsize=9)
    n = len({r["seed"] for r in rows})
    fig.suptitle(f"Finite lift lobbies with a lift car model: mean over {n} job sets, error bars = 95% CI "
                 f"(100 jobs, 20 AGVs)", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main():
    import sys
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1-30")
    ap.add_argument("--horizons", default="600,2400")
    ap.add_argument("--outdir", default="results_lifts")
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    os.makedirs(a.outdir, exist_ok=True)
    out = lambda f: os.path.join(a.outdir, f)
    seeds, horizons = parse_seeds(a.seeds), [int(x) for x in a.horizons.split(",")]
    car = LiftModel()

    rows, tuned = [], {}
    for h in horizons:
        for k in CAPS:
            tuned[(h, k)] = tune_wip(k, h, car)
            print(f"horizon {h}, k={kname(k)}: tuned WIP limit W = {tuned[(h, k)][0]}")
        for s in seeds:
            rows.append(run_one("A", 1, s, h, car))
            for k in CAPS:
                rows.append(run_one("B", k, s, h, car))
                rows.append(run_one("D", k, s, h, car))
                rows.append(run_one("E", k, s, h, car, wip=tuned[(h, k)][0]))
            for c in ("A", "B", "D"):                        # old lift model, unlimited lobbies (reference)
                rows.append(run_one(c, INF, s, h, OLD_LIFTS))
        print(f"horizon {h}: done")
    write_csv(out("runs.csv"), rows)

    keys = [("makespan", "makespan"), ("fleet_back", "fleet back"), ("tardiness", "tardiness"),
            ("wait_max", "longest wait"), ("imbalance", "imbalance")]
    txt = [f"FINITE LOBBIES + LIFT CAR MODEL - 100 jobs, 20 AGVs, {len(seeds)} job sets, paper track rule",
           f"lift car: trip = {car.ride:g} s ride + 2 x {car.door:g} s doors = {car.trip:g} s, empty move {car.empty:g} s, "
           "one AGV per car; every plan verified (capacity, car sequence, tracks) by verify_lift()", "",
           *[f"  {NAMES[c]}" for c in "ABDE"], "  k = waiting slots per lobby (side bay beside the lift door; passing AGVs use the door lane)",
           "  'old lifts' = earlier model (trip 40 s, no car position)", ""]
    for h in horizons:
        txt.append(f"=== pickups in [0, {h}] s  -  mean ± 95% CI")
        txt.append("tuned WIP limit W (mean makespan on tuning seeds 101-110 per candidate):")
        for k in CAPS:
            w, sc = tuned[(h, k)]
            txt.append(f"  k={kname(k):<4} W={w:<3} " + "  ".join(f"{x}:{v:,.0f}" for x, v in sc.items()))
        txt.append(f"{'config':<20}" + "".join(f"{lab:>23}" for _, lab in keys) + f"{'lift LB':>10}{'fallbacks':>10}"
                   + f"{'msgs (C)':>10}{'x-floor':>9}")
        groups = [("car", "A", "1")] + [("car", c, kname(k)) for k in CAPS for c in ("B", "D", "E")] + \
                 [("old", c, "inf") for c in ("A", "B", "D")]
        for lift, c, k in groups:
            sel = [r for r in rows if r["horizon"] == h and r["lift"] == lift and r["config"] == c and r["k"] == k]
            cells = [f"{m:,.0f} ± {e:,.0f}" for m, e in (ci95([r[key] for r in sel]) for key, _ in keys)]
            name = label(c, k) + (" old lifts" if lift == "old" else "")
            txt.append(f"{name:<20}" + "".join(f"{x:>23}" for x in cells)
                       + f"{stats.mean(r['lift_lb'] for r in sel):>10,.0f}{sum(r['fallbacks'] for r in sel):>10}"
                       + (f"{stats.mean(r['messages'] for r in sel):>10,.0f}{stats.mean(r['cross_floor_updates'] for r in sel):>9,.1f}"
                          if c in ("D", "E") else f"{'-':>10}{'-':>9}"))
        txt.append("")
        txt.append("paired tests (Wilcoxon; wins = job sets where the first is lower):")
        for k in [kname(x) for x in CAPS]:
            sel = [dict(r, config=r["config"]) for r in rows if r["horizon"] == h and r["lift"] == "car" and r["k"] == k]
            for x, y in (("D", "B"), ("E", "B"), ("E", "D")):
                parts = []
                for key in ("makespan", "tardiness", "wait_max"):
                    md, wins, n, p = paired(sel, x, y, key)
                    ps = "identical" if math.isnan(p) else f"p={p:.1e}"
                    parts.append(f"{key} {md:+,.0f} ({wins}/{n}, {ps})")
                txt.append(f"  {x} vs {y}, k={k:<4}: " + ";  ".join(parts))
        for c in ("B", "D"):
            sel = [dict(r, config=r["k"]) for r in rows
                   if r["horizon"] == h and r["lift"] == "car" and r["config"] == c and r["k"] in ("1", "inf")]
            md, wins, n, p = paired(sel, "1", "inf", "makespan")
            txt.append(f"  {c}: k=1 vs k=inf makespan {md:+,.0f} (k=1 lower in {wins}/{n}, p={p:.1e})")
        txt.append("")
    open(out("summary.txt"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("\n".join(txt))
    fig_caps(rows, horizons, out("fig1_lobby_capacity.png"))
    print(f"\nfiles written to {os.path.abspath(a.outdir)}")


if __name__ == "__main__":
    main()
