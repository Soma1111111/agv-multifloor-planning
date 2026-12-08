# AGV prioritized planning - corrected code + 3-floor demo

Files
- `agv_core.py`            Algorithms 1, 2, 3 + independent verifier + metrics (notation = the deck)
- `agv_layouts.py`         single 3x3 floor (original demo) and the 3-floor factory (edit `LIFT_LENGTHS` here)
- `agv_viz.py`             figures, GIF replay, interactive viewer (Play/Pause/Step/Reset/A1/A2/A3/All)
- `agv_prioritized_demo.py` the ORIGINAL scenario, corrected  (`--selftest` reproduces the deck's Algorithm-3 example)
- `agv_multifloor_demo.py`  3 floors x 9 nodes, 100 random jobs, 20 AGVs  ->  `results/`

Run: `pip install -r requirements.txt` then
`python agv_core.py`, `python agv_prioritized_demo.py`, `python agv_multifloor_demo.py --gif [--viewer] [--seed N]`

## What was wrong in the original `agv_prioritized_demo.py`
1. Algorithm 3 stopped after 10 iterations (`if iteration >= 10: break`) even when conflicts remained.
   Stress test (5 AGVs, 30 random jobs): the original returned plans with 79 conflicts; the fixed code returns 0.
2. The parking station was treated as an ordinary node (paper, assumption 3: exempt), so all AGVs that start at A at
   t = 0 conflicted artificially (AGV-2 started at 23 instead of 21, AGV-3 at 31 instead of 29).
3. A service time was added at EVERY node instead of only at the pickup (eta) / delivery (eta') node, so plans disagreed
   with the completion times of Algorithm 1 and pass-through windows were not lt = rt.
4. "Algorithm 3" was not the paper's: no f(lt, rt, W), no st* / mt* check, mt was computed (wrongly) but never used,
   and the whole plan was shifted without extending the parking-station window.
5. Smaller issues: distances not divided by speed (delta_nn' = length / speed), lambda / parking "A" / 3 AGVs hard-coded,
   eta and eta' not separate, viewer hard-wired to 3 AGVs.
Algorithm 1 itself (fitness, earliest-pickup-first, return to parking) was essentially right.

## Verification
- `agv_core.py` reproduces the deck's numerical example exactly (P_i = {[0,24],[28,32]}, st* = 18, every st/mt/st*/mt*).
- `verify()` re-checks every plan WITHOUT using f or Algorithm 3: node conflicts (parking exempt), track conflicts,
  no pause on an edge, start/end at pi, every job served once.  300 random scenarios: 0 violations.
- For 19 of 20 AGVs the wait at parking equals the minimal start delay that makes the whole route conflict-free,
  i.e. Algorithm 3 is optimal inside the paper's rule "wait only at the parking station".

## Modelling choices (the paper is silent or we are stricter)
- Inter-floor links ("lifts") are normal edges with a special length (default 40 m, speed 1 m/s -> 40 s).
- One parking station for the whole factory: node `1A`.
- A track holds one AGV at a time: both directions of a track are checked (stricter than the reverse-edge check of Table I).
- AGV priorities are fixed: AGV-01 = V_1 (highest) ... AGV-20.  The paper does not say how to choose them.
- Jobs: stations uniform over the 26 non-parking nodes, t_j ~ U[0,600] s, t'_j = t_j + travel + eta + eta' + U[30,200] s.
- usage time of an AGV = time it is back at the parking station; load imbalance = max - min usage time;
  makespan = last delivery completed.

## Hybrid architecture (central server + one server per floor)
- `agv_hybrid.py`  the hybrid planner. **Central server** runs Algorithm 1, cuts every route into floor legs at the
  lifts, books lift trips (no two AGVs on one lift track within delta) and merges the result. **Floor servers** keep
  W / W' of their own floor only and plan each leg with Algorithms 2 + 3. Legs are planned first-come-first-served.
- `agv_compare.py` runs the same jobs through A = centralized (paper), B = centralized + lift lobbies,
  C = hybrid  ->  `results_hybrid/` (comparison.csv, sweep_agvs.csv, summary.txt, 4 figures).
  Run: `python agv_compare.py [--seeds 1-10] [--jobs 100] [--agvs 20]`
  `python agv_compare.py --gantts-only` writes only one A/B/C Gantt figure per seed to `results_hybrid/gantts/`.
- `agv_hybrid_example.py` prints one AGV's plan leg by leg (deck slide 49: AGV-02, seed 7) and writes
  `results_hybrid/legs_seed7.csv` for all AGVs; `--toy` runs a 2-AGV example in config A and C.
- `agv_experiments.py` (paper version) adds config **D = one centralized planner with legs in time order**
  (`run_hybrid(..., shared=True)`), the paper's track rule (`Params(track_rule="reverse")`: only head-on
  conflicts on floor tracks; lifts always one AGV at a time; default "both" keeps all older results),
  30 seeds with 95% CIs and paired Wilcoxon tests, a load sweep over the pickup horizon H and a lift lower bound
  -> `results_paper/` (summary.txt, runs.csv, 3 figures). Run: `python agv_experiments.py [--seeds 1-50]`.
- `agv_lift_planner.py` generalizes Algorithms 2/3 to **finite lift lobbies** (k AGVs per lobby) and a
  **lift car model** (one car per lift, door time, empty return trip). Algorithm 3 sweeps back to the nearest
  waiting point with a free slot for the whole wait (a full lobby is passed like a node), in the worst case to pi,
  so feasibility is kept. Legs in priority order (A, B) or time order (D = hybrid C). Own checker `verify_lift()`
  (lobby occupancy, car trip sequence). With unlimited lobbies and the old lift model it reproduces
  `run_pipeline` exactly (A and B, 10 seeds).
  `agv_experiments_lifts.py` -> `results_lifts/` (k = 1, 2, 4, inf; 30 seeds; 2 load levels).
  Lobby model `bay="side"` (default): k slots for WAITING AGVs beside the lift door, passing AGVs use the door
  lane. `bay="serial"` (bay on the path, passing AGVs also take a slot) blocks the lift exit and is unrealistic.
  `admission=True` (no waiting in the arrival lobby, wait before boarding) was tested and gives no gain.
  Admission control at pi: `wip=W` (at most W AGVs away from pi; the next leaves when one is home) and
  `stagger=g`. Config E in `agv_experiments_lifts.py` = time order + WIP limit, W tuned per lobby capacity and
  load on seeds 101-110 (never the test seeds).
- `agv_baselines.py`: MAPF baselines on the same model and routes - **P-SIPP** (prioritized safe-interval
  planning, earliest timing, may wait at any node) and **PBS** (priority-based search, depth-first, SIPP low level),
  each also with unlimited lift lobbies ("+L"). They choose timing only (routes fixed by Algorithm 1).
  `agv_experiments_baselines.py` -> `results_baselines/` (30 seeds, 2 loads, incl. planning time).
- `agv_layouts.build_generated(floors, rows, cols, kind="grid"|"warehouse", lifts_per_pair)` builds larger
  multi-floor layouts with lift lobbies. `agv_experiments_layouts.py` -> `results_layouts/`: 4 layouts
  (35-344 nodes, 100-300 jobs, 20-40 AGVs), 2 loads, 20 seeds, all methods incl. baselines; plus planning time
  vs layout size and fleet size (up to 80 AGVs).
- `agv_experiments_fairness.py` -> `results_fairness/`: fairness of the plans (`agv_core.fairness`: share of late
  jobs, 95th percentile and maximum job lateness, Gini of the waiting time per AGV, Spearman correlation of
  priority and waiting time) for every method of the layouts study, and the effect of the AGV priority order
  (index, random, most/least work first, earliest due date, least slack) on A, B(inf), D(inf), E(4), P-SIPP+L.
  The order is changed after Algorithm 1 (`reprioritize=` in `run_lift_planner` / `run_psipp`), so the routes
  stay the same. Needs `results_layouts/runs.csv` (tuned W). Runs in parallel (`--workers`); PBS runs with
  `--pbs-workers` (default 4). PBS has a 60 s limit, so on a busy computer it may not finish: `--redo-pbs` runs the
  unsolved PBS rows again, one at a time, and saves after each run; `--plots-only` redraws from `runs.csv`.
- The paper is in `../../6_Paper/` (`paper.tex`, compile with `tectonic -X compile paper.tex`), the full report and
  the proofs in `../../5_Report/` (`Report.tex`, `formal_model.tex`). `../paper_figures/make_figures.py` redraws
  every result figure as a vector PDF from the
  `results_*/` CSV files), `figs/method.svg` (drawn by hand, converted with svglib) and `WRITING_GUIDE.md`.
- New assumption (hybrid only): each lift end has a **lobby** node `<landing>~` (2 m side bay) that, like pi, can
  hold several waiting AGVs. So an AGV can wait on the floor where the conflict is, not only at pi.
  `build_three_floors(lobbies=True)`; the lobbies become waiting points when added to `Layout.exempt`.
- Checks: every plan passes `verify()`; the hybrid planned in priority order gives exactly the plans of B
  (the split into servers loses nothing); the original demo still reproduces `results/summary.txt`.
