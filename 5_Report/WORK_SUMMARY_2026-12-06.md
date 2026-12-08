---
title: "Work done on 6 December 2026"
subtitle: "From the class project to a research paper"
geometry: margin=2.2cm
fontsize: 10pt
---

# 1. Starting point

At the start of the day, the project had these parts:

- the code of Guo et al.\ (Algorithms 1, 2, 3) with its fixes and the independent checker `verify()`;
- the 3-floor factory (35 nodes, 4 lifts) with lift lobbies;
- the hybrid architecture **C** (central server and one server per floor), compared with **A** (the paper) and **B** (lobbies, priority order) on 10 job sets (`agv_compare.py`, `results_hybrid/`);
- the slide deck, the numbers document and the Gantt charts.

The claim at that time was: *"the hybrid architecture beats the centralized one"*.

You asked what a publishable paper needs. This document lists everything that was done after that request, in order.

# 2. Short overview

| Step | What was done | Main result |
|---|---|---|
| 1 | Blind review by an independent agent | The project was not yet publishable; it gave a list of must-haves |
| 2 | Fair version of method A, method D, 30 job sets, statistics | The gain comes from **time order**, not from the servers (C = D in 300/300 cases) |
| 3 | Finite lobbies and a lift car model | Time order needs lobbies with about 4 places or more |
| 4 | WIP limit at the parking station (method E) | Removes most of the loss with small lobbies |
| 5 | Two standard baselines: P-SIPP and PBS | D is 15--20% better than PBS with lobbies and 40 times faster |
| 6 | Four layouts (35--344 nodes) and a scaling study | D is 13--24% better than PBS+L in all 160 cases; under 1 s |
| 7 | Fairness and priority-order study | D shares the waiting time equally; the priority order hardly matters for D |
| 8 | Formal model and proofs | The planner always finds a schedule; its running time is polynomial |
| 9 | Paper | 8-page IEEE draft in simple English, compiled to PDF |

The story of the paper changed. It is now: **"waiting in lift lobbies and planning legs in time order"**. The system of servers is a way to run this method. It does not change the plans.

# 3. Step by step

## 3.1 Blind review

An independent agent reviewed the project like a conference referee. It received only the file locations, not our opinions. Its main points:

1. **The servers add no quality.** With one shared store of windows, the plans were the same as those of the hybrid. All of the gain from B to C comes from planning the legs in time order.
2. **Method A was too weak a baseline**, and our track rule was stricter than the paper's rule.
3. **The model was too generous:** lobbies had no limit, and a lift was only a long edge (no car, no doors, no empty trips).
4. **The results depend on the load:** at light load, C was worse than B in tardiness. The order of AGV priority was never studied.
5. **The tests were too small:** one layout of 35 nodes, 10 job sets, no statistical tests.

Its must-have list: a new framing; a formal problem and proofs; finite lobbies and a lift model; standard baselines (SIPP, PBS); more and larger layouts; more job sets with statistics; fairness measures.

**Our check of the review:** the reviewer also claimed that the paper's track rule makes A 16% better. This came from its own code, which let two AGVs share a lift. With one AGV per lift, the difference is only 1--2%.

## 3.2 Fair comparison and statistics (`agv_experiments.py`, `results_paper/`)

- **Track rule:** new option `Params(track_rule="reverse")`. It uses the rule of the paper (only head-on conflicts on floor tracks). Lifts stay one AGV at a time. The default `"both"` keeps all older results the same.
- **Method D:** one central planner that plans the legs in time order (`run_hybrid(..., shared=True)`).
- **30 job sets**, 95% confidence intervals, paired Wilcoxon tests, a load sweep over 5 load levels, and a lower bound from the work of the lifts.

Results (heavy load, 30 job sets):

| | A | B | D = C |
|---|---|---|---|
| Makespan (s) | 7,713 | 3,689 | **2,708** |
| Total tardiness (s) | 309,915 | 117,134 | **83,600** |
| Longest wait of one AGV (s) | 6,864 | 2,812 | **1,840** |

- C and D gave **the same plans in 300 of 300 cases**.
- Each step (A to B, B to D) helps in 30 of 30 job sets.
- At light load, B has a lower tardiness than D (D is better in only 7 of 30 job sets). This is reported in the paper.

## 3.3 Finite lobbies and the lift car (`agv_lift_planner.py`, `results_lifts/`)

New planner module; the old code stays unchanged.

- **Lift car:** one car per lift and one AGV per car. A trip takes 40 s for the ride plus 5 s for the doors at each end. When the car is at the other floor, it must first return empty (40 s).
- **Lobby with k places:** a side bay. Only waiting AGVs use a place; passing AGVs use the door lane.
- **Extended Algorithm 3 (GA3):** an AGV waits at the nearest waiting point that has a free place for the whole wait. A full lobby is passed like a normal node. In the worst case the AGV waits at the parking station $\pi$, which has no limit.
- **New checker `verify_lift()`:** counts the AGVs in each lobby and replays the trips of each lift car.
- **Regression test:** without lobby limits and with the old lift model, the new planner gives exactly the old plans of A and B.

Results (heavy load, makespan in s):

| Places per lobby k | 1 | 2 | 4 | no limit |
|---|---|---|---|---|
| B (priority order) | **6,850** | 5,831 | 5,717 | 5,418 |
| D (time order) | 12,730 | 8,583 | 5,234 | **4,383** |

With the lift car, all methods are slower (the lifts are the bottleneck). Time order works well only with about 4 places or more.

## 3.4 WIP limit at the parking station (method E)

With small lobbies, time order sends all AGVs out at once, and the lobbies fill up. Method E lets at most W AGVs be away from $\pi$. The next AGV leaves when one returns. W is chosen on separate job sets (seeds 101--110), not on the test job sets.

- With k = 2, E reaches 5,693 s (about equal to B); with k = 4, 4,583 s (better than B in 30 of 30 job sets).
- With k = 1, priority order (B) is still the best.

## 3.5 Standard baselines (`agv_baselines.py`, `results_baselines/`)

- **P-SIPP:** prioritized planning with safe intervals. An AGV may wait at any node, and a waiting AGV blocks that node.
- **PBS:** priority-based search over the orders of priority (limit 60 s).
- Both also in a version with lobbies ("+L"). All methods use the same routes, so they differ only in timing.

Results (heavy load, makespan): A 10,180; P-SIPP 7,833; PBS 7,179; P-SIPP+L 5,402; PBS+L 5,152; B 5,418; **D 4,383**; E(4) 4,583. D is better than PBS+L in 30 of 30 job sets and plans about 40 times faster (0.05 s vs 2 s).

## 3.6 Four layouts and scaling (`agv_layouts.build_generated`, `results_layouts/`)

New layout generator for factories with several floors (grid or warehouse aisles, any number of floors and lifts).

| Layout | Floors | Nodes | Jobs | AGVs |
|---|---|---|---|---|
| L1 | 3 | 35 | 100 | 20 |
| L2 | 3 | 116 | 150 | 20 |
| L3 | 4 | 212 | 200 | 30 |
| L4 | 5 | 344 | 300 | 40 |

- D is better than PBS+L in **all 160 cases** (4 layouts x 2 loads x 20 job sets), by 13--24%.
- The gap to method A grows with the layout: A is 2.3 times worse on L1 and 4.6 times worse on L4.
- Planning time of D: 0.10 s for 440 nodes and 0.57 s for 80 AGVs. PBS+L needs 54 s for 40 AGVs and found no solution within 60 s for 80 AGVs.

## 3.7 Fairness and priority order (`agv_experiments_fairness.py`, `results_fairness/`)

New measures in `agv_core.fairness()`: share of late jobs, 95th percentile and maximum of the lateness, Gini coefficient of the waiting time per AGV, and the correlation between priority and waiting time.

- **Fairness:** for D the Gini coefficient is 0.14--0.18; for A, B and the baselines it is 0.35--0.50. With priority order, the AGVs with low priority do almost all the waiting.
- **Cost of time order:** at medium load, more jobs are a little late (89--96% with D, 78--88% with B), but very late jobs are fewer.
- **Priority order:** we tested five other orders (random, most work first, least work first, earliest due date, least slack). D changes by at most 1% in makespan. A, B and P-SIPP change by up to 7.5% in makespan and 24% in tardiness.
- PBS with its 60 s limit solved only 15 of 20 job sets on L3 and 10 of 20 on L4 at heavy load in this study.

## 3.8 Formal model and proofs (`paper/formal_model.tex/.pdf`)

- Problem statement: plan rules (P1)--(P3) and safety rules (S1)--(S4).
- Lemmas and a theorem: the planner always returns a schedule without conflicts, for any lobby size, either planning order, with or without the WIP limit, and for any priority order. The number of passes of GA3 is finite.
- Proposition: the system of servers (C) and one planner in time order (D) give the same schedule.
- Running time: polynomial ($O(M^5)$ in the worst case); in practice about 1.1 passes per conflict.
- Checked in the code: in 27,124 conflicts, one call of GA3 was always enough.

## 3.9 The paper (`paper/`)

- **Writing rules** from published guidance (AJE, Nature, Gopen and Swan, Peyton Jones and others): short sentences, active voice, one term per idea, numbers instead of vague words, no boosters such as "clearly" or "novel". Saved in `WRITING_GUIDE.md` and in memory.
- **LaTeX:** Tectonic was installed in `C:\Users\3kp05\tools\tectonic\`. Compile with `tectonic.exe -X compile paper.tex`.
- **Figures:** `make_figures.py` draws all result figures as vector PDFs from the CSV files. The method diagram was drawn as an SVG (`figs/method.svg`) and converted to PDF.
- **Related work:** four papers on robots that use lifts between floors were found and checked (Yuan 2023, Han 2025, Lee 2026, Habl 2021).
- **Length:** cut to **8 pages** including the references. The longer 11-page version is kept as `paper_long.tex`.

# 4. Changes to existing files

| File | Change | Effect on old results |
|---|---|---|
| `agv_core.py` | `Params.track_rule`, `make_wtrack()`, `gini()`, `fairness()` | none (default keeps old rule) |
| `agv_hybrid.py` | `run_hybrid(..., shared=True)` for method D | none |
| `agv_layouts.py` | `build_generated()` for new layouts | none |
| `README.md` | new sections for every new script | -- |

# 5. New files

| File | Purpose |
|---|---|
| `agv_experiments.py` | fair comparison, 30 job sets, load sweep -> `results_paper/` |
| `agv_lift_planner.py` | lift car, finite lobbies, GA3, time order, WIP limit, checker |
| `agv_experiments_lifts.py` | lobby sizes and method E -> `results_lifts/` |
| `agv_baselines.py` | P-SIPP and PBS |
| `agv_experiments_baselines.py` | baselines on L1 -> `results_baselines/` |
| `agv_experiments_layouts.py` | four layouts and scaling -> `results_layouts/` |
| `agv_experiments_fairness.py` | fairness and priority order -> `results_fairness/` |
| `paper/paper.tex`, `paper.pdf` | the 8-page paper |
| `paper/paper_long.tex` | the 11-page version |
| `paper/formal_model.tex`, `.pdf` | long version of the proofs |
| `paper/make_figures.py`, `figs/` | all figures of the paper |
| `paper/WRITING_GUIDE.md` | writing rules and sources |

Each experiment script writes `summary.txt` (tables and tests), `runs.csv` (one row per run) and figures.

# 6. Mistakes found and corrected during the day

- **First lobby model:** the lobby was on the path to the lift, so a waiting AGV blocked the lift exit. Changed to a side bay, and the results were run again.
- **Idea "board the lift only if you can drive on":** tested, it made all methods slightly worse. It is kept as an option but is off.
- **Paired tests** failed when PBS did not solve a job set. They now use only the job sets that both methods solved.
- **PBS and the computer load:** when several PBS runs ran in parallel, or the computer was busy, PBS reached its 60 s limit more often. The paper states that the success of PBS depends on its time limit.
- **Small code fix:** the rarely used fallback "wait at $\pi$" now also includes the empty trip of the lift car. It was never used in any test, so no result changed.

# 7. What you need to do

1. Add the author names, the affiliation and the link to the code repository (marked TODO in the paper).
2. Check every reference (authors, venue, year, pages).
3. Choose the conference and check its page limit and template rules.
4. Read the paper and check that you agree with every claim.

# 8. Git

All work is committed on a new branch **`paper-extension`** (2 commits). The branch `main` is unchanged, and nothing was pushed. Python cache files are no longer tracked, and PDF and Word files are marked as binary.
