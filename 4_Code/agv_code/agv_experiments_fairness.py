"""
agv_experiments_fairness.py - fairness of the plans and the effect of the AGV priority order
============================================================================================
Same 4 layouts, 2 loads, 20 job sets and model as agv_experiments_layouts.py (E(4) uses the W tuned there,
read from results_layouts/runs.csv).

Part 1 - fairness (default priority order V_1 = AGV-01, ...), every method of the layouts study:
  late share     share of jobs delivered after t'_j
  p95 / max      95th percentile and maximum of the job lateness max(0, delivery done - t'_j)  (s)
  Gini wait      Gini coefficient of the total waiting time per AGV (AGVs with jobs); 0 = equal
  rho            Spearman correlation of priority number (1 = highest) and waiting time;
                 > 0: the low-priority AGVs wait more (priority bias)

Part 2 - priority order.  Algorithm 1 is run unchanged (same routes for every rule); then the priorities are
re-assigned and the planner runs:
  index      AGV-01 first (paper; Algorithm 1 breaks ties by priority, so AGV-01 gets the earliest job)
  random     random permutation (seeded by the job set)
  most-work  longest route time (travel + service) first
  least-work shortest route time first
  EDD        earliest due date t'_j among the AGV's jobs first
  slack      least slack first: min over its jobs of t'_j - estimated completion (Algorithm 1)
Methods: A, B(inf), D(inf), E(4), P-SIPP+L  (PBS searches over priorities itself).

Run:  python agv_experiments_fairness.py [--seeds 1-20] [--workers 12] [--skip-pbs]   -> ./results_fairness
"""
import argparse
import csv
import math
import os
import random
import statistics as stats
import time
from concurrent.futures import ProcessPoolExecutor

from scipy.stats import wilcoxon

from agv_baselines import run_pbs, run_psipp
from agv_compare import parse_seeds
from agv_core import AGV, INF, Log, Params, fairness, metrics
from agv_experiments import _style, ci95, paired, write_csv, INK, INK2
from agv_experiments_layouts import COLORS, LAYOUTS, LIFT, LOADS, METHODS, PBS_LIMIT, layout
from agv_lift_planner import run_lift_planner
from agv_multifloor_demo import make_jobs

RULES = ["index", "random", "most-work", "least-work", "EDD", "slack"]
PRIO_METHODS = ["A", "B(inf)", "D(inf)", "E(4)", "P-SIPP+L"]
FAIR_KEYS = [("late_share", "late jobs (%)"), ("tard_p95", "p95 lateness (s)"), ("tard_max", "max lateness (s)"),
             ("gini_wait", "Gini of AGV wait"), ("rho_prio_wait", "rho(priority, wait)")]


def make_rule(rule, L, jobs, seed):
    """Returns reprioritize(agvs, estimate) or None for the default order."""
    if rule == "index":
        return None
    due = {j.j: j.t_prime for j in jobs}

    def apply(agvs, estimate):
        if rule == "random":
            order = list(agvs)
            random.Random(seed).shuffle(order)
        else:
            work = lambda a: sum(a.dwell) + sum(L.delta_edge(a.R[m - 1], a.R[m]) for m in range(1, len(a.R)))
            key = {"most-work": lambda a: -work(a), "least-work": work,
                   "EDD": lambda a: min((due[j] for j in a.jobs), default=INF),
                   "slack": lambda a: min((due[j] - estimate[j]["ct"] for j in a.jobs), default=INF)}[rule]
            order = sorted(agvs, key=lambda a: (key(a), a.priority))
        for p, a in enumerate(order, 1):
            a.priority = p
    return apply


def run(task):
    method, lname, load, seed, rule, wip = task
    kw, n_jobs, n_agvs = LAYOUTS[lname]
    horizon = LOADS[load] * n_jobs
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule="reverse")
    L = layout(kw)
    jobs = make_jobs(L, prm, n_jobs, seed, horizon)
    agvs = [AGV(f"AGV-{i:02d}", i) for i in range(1, n_agvs + 1)]
    rp = make_rule(rule, L, jobs, seed)
    tic = time.perf_counter()
    if method in ("P-SIPP+L", "PBS+L"):
        L.exempt = set(L.G.nodes)
        res = (run_psipp(L, jobs, agvs, prm, Log(), LIFT, lobbies=True, reprioritize=rp) if method == "P-SIPP+L"
               else run_pbs(L, jobs, agvs, prm, Log(), LIFT, lobbies=True, time_limit=PBS_LIMIT))
    else:
        buffers = {L.pi} | (set() if method == "A" else L.lobbies)
        L.exempt = buffers
        res = run_lift_planner(L, jobs, agvs, prm, Log(), buffers,
                               "priority" if method in ("A", "B(inf)") else "time",
                               4 if method in ("D(4)", "E(4)") else INF, LIFT,
                               wip=wip if method == "E(4)" else None, reprioritize=rp)
    row = dict(method=method, layout=lname, load=load, seed=seed, rule=rule, cpu_s=time.perf_counter() - tic,
               solved=res["plans"] is not None)
    if not row["solved"]:
        return row
    assert not res["violations"], f"{method} {lname} seed {seed}: {res['violations'][:3]}"
    m = metrics(L, res["plans"], agvs, jobs, res["estimate"], res["calls"], prm)
    row.update(makespan=m["makespan_last_delivery"], tardiness=m["tardiness_final"],
               wait_max=max(m["waiting_at_parking"].values()), **fairness(L, res["plans"], agvs, jobs, prm))
    return row


def tuned_wips(path="results_layouts/runs.csv"):
    out = {}
    for r in csv.DictReader(open(path)):
        if r["method"] == "E(4)":
            out[(r["layout"], r["load"])] = int(float(r["wip"]))
    if not out:
        raise SystemExit("run agv_experiments_layouts.py first (needs the tuned WIP limits)")
    return out


def fmt(key, v):
    return f"{100 * v:.0f}" if key == "late_share" else (f"{v:.2f}" if key in ("gini_wait", "rho_prio_wait")
                                                          else f"{v:,.0f}")


def fig_fairness(rows, path):
    import matplotlib
    import matplotlib.pyplot as plt
    keys = [("tard_p95", "95th percentile of job lateness (s)"), ("tard_max", "Largest job lateness (s)"),
            ("gini_wait", "Gini of waiting time per AGV (0 = equal)")]
    sel = [r for r in rows if r["rule"] == "index" and r["solved"]]
    fig, axes = plt.subplots(len(LOADS), len(keys), figsize=(17, 8.4), squeeze=False)
    names = list(LAYOUTS)
    meths = [m for m in METHODS if any(r["method"] == m for r in sel)]
    width = 0.8 / len(meths)
    for i, load in enumerate(LOADS):
        for j, (key, lab) in enumerate(keys):
            ax = axes[i, j]
            for t, mth in enumerate(meths):
                ms = [ci95([(100 if key == "late_share" else 1) * r[key] for r in sel
                            if r["layout"] == ln and r["load"] == load and r["method"] == mth]) for ln in names]
                xs = [x + (t - (len(meths) - 1) / 2) * width for x in range(len(names))]
                ax.bar(xs, [m for m, _ in ms], width=width * 0.92, color=COLORS[mth], label=mth,
                       edgecolor="white", lw=1)
                ax.errorbar(xs, [m for m, _ in ms], yerr=[e for _, e in ms], fmt="none", ecolor=INK, capsize=2,
                            lw=0.8)
            ax.set_xticks(range(len(names)), names)
            if key in ("tard_p95", "tard_max"):
                ax.set_yscale("log")
                ax.yaxis.set_major_locator(matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
                ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
                ax.minorticks_off()
            ax.set_title(f"{lab}, {load} load", fontsize=10, loc="left", color=INK)
            _style(ax)
    h, l = axes[0, 0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=len(meths), frameon=False, fontsize=9)
    n = len({r["seed"] for r in sel})
    fig.suptitle(f"Fairness: mean over {n} job sets per layout, 95% CI (lower is better)", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def fig_priority(rows, path):
    """Mean ratio to the index rule (paired per layout, load and job set) for makespan and tardiness."""
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 3, figsize=(17, 4.8))
    rule_col = {"index": "#9a9890", "random": "#2a78d6", "most-work": "#eb6834", "least-work": "#c9a227",
                "EDD": "#8a5bd6", "slack": "#1baf7a"}
    width = 0.8 / len(RULES)
    for ax, (key, lab) in zip(axes, [("makespan", "Last delivery"), ("tardiness", "Total tardiness"),
                                     ("tard_p95", "p95 job lateness")]):
        for t, rule in enumerate(RULES):
            ys, es = [], []
            for mth in PRIO_METHODS:
                ref = {(r["layout"], r["load"], r["seed"]): r[key] for r in rows
                       if r["method"] == mth and r["rule"] == "index"}
                rel = [r[key] / ref[(r["layout"], r["load"], r["seed"])] for r in rows
                       if r["method"] == mth and r["rule"] == rule and ref.get((r["layout"], r["load"], r["seed"]))]
                m, e = ci95(rel)
                ys.append(m)
                es.append(e)
            xs = [x + (t - (len(RULES) - 1) / 2) * width for x in range(len(PRIO_METHODS))]
            ax.bar(xs, ys, width=width * 0.92, color=rule_col[rule], label=rule, edgecolor="white", lw=1)
            ax.errorbar(xs, ys, yerr=es, fmt="none", ecolor=INK, capsize=2, lw=0.8)
        ax.axhline(1.0, color=INK2, lw=1, ls="--")
        ax.set_xticks(range(len(PRIO_METHODS)), PRIO_METHODS)
        lo = min(b.get_height() for b in ax.patches)
        ax.set_ylim(min(0.8, lo - 0.05), None)
        ax.set_title(f"{lab} relative to the index order (lower is better)", fontsize=10, loc="left", color=INK)
        _style(ax)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=len(RULES), frameon=False, fontsize=9, title="priority rule",
               title_fontsize=9)
    n = len({(r["layout"], r["load"], r["seed"]) for r in rows})
    fig.suptitle(f"AGV priority order: mean ratio over {n} cases (4 layouts x 2 loads x job sets), 95% CI",
                 fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0.1, 1, 0.94))
    fig.savefig(path, dpi=140)
    plt.close(fig)


def main():
    import sys
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1-20")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--pbs-workers", type=int, default=4, help="fewer, so PBS keeps its 60 s of CPU")
    ap.add_argument("--skip-pbs", action="store_true")
    ap.add_argument("--plots-only", action="store_true", help="redraw from runs.csv")
    ap.add_argument("--redo-pbs", action="store_true",
                    help="re-run the unsolved PBS+L rows of runs.csv one at a time (parallel runs slow PBS down)")
    ap.add_argument("--outdir", default="results_fairness")
    a = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    os.makedirs(a.outdir, exist_ok=True)
    out = lambda f: os.path.join(a.outdir, f)
    seeds = parse_seeds(a.seeds)

    if a.plots_only or a.redo_pbs:
        rows = [{k: (v if k in ("method", "layout", "load", "rule") else
                     (v == "True" if k == "solved" else (float(v) if v != "" else v))) for k, v in r.items()}
                for r in csv.DictReader(open(out("runs.csv")))]
        for r in rows:
            r["seed"] = int(r["seed"])
        if a.redo_pbs:
            for k, r in enumerate(rows):
                if r["method"] == "PBS+L" and not r["solved"]:
                    rows[k] = run(("PBS+L", r["layout"], r["load"], r["seed"], "index", None))
                    print(r["layout"], r["load"], r["seed"], "solved" if rows[k]["solved"] else "FAILED", flush=True)
                    write_csv(out("runs.csv"), rows)                 # after every run: an interrupted redo resumes
    else:
        W = tuned_wips()
        tasks = [(m, ln, ld, s, "index", W[(ln, ld)]) for ln in LAYOUTS for ld in LOADS for s in seeds
                 for m in METHODS if m != "PBS+L"]
        tasks += [(m, ln, ld, s, rule, W[(ln, ld)]) for ln in LAYOUTS for ld in LOADS for s in seeds
                  for m in PRIO_METHODS for rule in RULES if rule != "index"]
        tic = time.perf_counter()
        with ProcessPoolExecutor(a.workers) as ex:
            rows = list(ex.map(run, tasks, chunksize=4))
        print(f"{len(rows)} runs in {time.perf_counter() - tic:.0f} s")
        if not a.skip_pbs:
            pt = [("PBS+L", ln, ld, s, "index", None) for ln in LAYOUTS for ld in LOADS for s in seeds]
            with ProcessPoolExecutor(a.pbs_workers) as ex:
                rows += list(ex.map(run, pt))
            print(f"PBS done, {time.perf_counter() - tic:.0f} s")
        write_csv(out("runs.csv"), rows)

    txt = [f"FAIRNESS AND PRIORITY ORDER - 4 layouts x 2 loads x {len(seeds)} job sets, lift car model, "
           "paper track rule; every plan verified",
           "lateness_j = max(0, delivery done - t'_j);  Gini over the waiting time of the AGVs with jobs;",
           "rho = Spearman(priority number, waiting time) - > 0 means low-priority AGVs wait more", ""]
    txt.append("=== PART 1: fairness with the default priority order (mean ± 95% CI)")
    for ln in LAYOUTS:
        for ld in LOADS:
            txt.append(f"--- {ln}, {ld} load")
            txt.append(f"{'method':<10}{'solved':>7}" + "".join(f"{lab:>24}" for _, lab in FAIR_KEYS))
            for mth in METHODS:
                sel = [r for r in rows if r["layout"] == ln and r["load"] == ld and r["method"] == mth
                       and r["rule"] == "index"]
                ok = [r for r in sel if r["solved"]]
                if not sel:
                    continue
                cells = []
                for key, _ in FAIR_KEYS:
                    mm, e = ci95([r[key] for r in ok])
                    cells.append(f"{fmt(key, mm)} ± {fmt(key, e)}")
                txt.append(f"{mth:<10}{len(ok):>4}/{len(sel):<2}" + "".join(f"{c:>24}" for c in cells))
            for x, y in (("D(inf)", "PBS+L"), ("D(inf)", "B(inf)"), ("E(4)", "D(4)")):
                pr = [dict(r, config=r["method"]) for r in rows if r["layout"] == ln and r["load"] == ld
                      and r["rule"] == "index" and r["solved"] and r["method"] in (x, y)]
                both = ({r["seed"] for r in pr if r["config"] == x} & {r["seed"] for r in pr if r["config"] == y})
                pr = [r for r in pr if r["seed"] in both]
                if not both:
                    continue
                parts = []
                for key in ("tard_p95", "tard_max", "gini_wait"):
                    md, wins, n, p = paired(pr, x, y, key)
                    ps = "identical" if math.isnan(p) else f"p={p:.1e}"
                    parts.append(f"{key} {md:+,.2f} ({wins}/{n}, {ps})" if key == "gini_wait"
                                 else f"{key} {md:+,.0f} ({wins}/{n}, {ps})")
                txt.append(f"   {x:>7} vs {y:<7}: " + ";  ".join(parts))
            txt.append("")

    txt.append("=== PART 2: priority order - mean ratio to the index order, pooled over layouts, loads and job sets")
    txt.append("    (wins = cases where the rule is better than index; Wilcoxon on the paired differences)")
    for mth in PRIO_METHODS:
        txt.append(f"--- {mth}")
        for key in ("makespan", "tardiness", "tard_p95", "gini_wait"):
            line = f"   {key:<10}"
            ref = {(r["layout"], r["load"], r["seed"]): r[key] for r in rows
                   if r["method"] == mth and r["rule"] == "index"}
            for rule in RULES[1:]:
                pairs = [(r[key], ref[(r["layout"], r["load"], r["seed"])]) for r in rows
                         if r["method"] == mth and r["rule"] == rule]
                if key == "gini_wait":
                    diff = stats.mean(x - y for x, y in pairs)
                    val = f"{diff:+.2f}"
                else:
                    val = f"x{stats.mean(x / y for x, y in pairs if y > 0):.3f}"
                d = [x - y for x, y in pairs]
                wins = sum(v < -1e-9 for v in d)
                p = float("nan") if all(abs(v) < 1e-9 for v in d) else wilcoxon(d).pvalue
                line += f"  {rule}: {val} ({wins}/{len(d)}, p={p:.0e})"
            txt.append(line)
        best = {}
        for ln in LAYOUTS:
            for ld in LOADS:
                ms = {rule: stats.mean(r["makespan"] for r in rows if r["method"] == mth and r["rule"] == rule
                                       and r["layout"] == ln and r["load"] == ld) for rule in RULES}
                best[(ln, ld)] = min(ms, key=ms.get)
        txt.append("   best rule for makespan per cell: " +
                   ", ".join(f"{ln}/{ld[0]}: {b}" for (ln, ld), b in best.items()))
    txt.append("")
    open(out("summary.txt"), "w", encoding="utf-8").write("\n".join(txt) + "\n")
    print("\n".join(txt))
    fig_fairness(rows, out("fig1_fairness.png"))
    fig_priority([r for r in rows if r["method"] in PRIO_METHODS], out("fig2_priority_order.png"))
    print(f"\nfiles written to {os.path.abspath(a.outdir)}")


if __name__ == "__main__":
    main()
