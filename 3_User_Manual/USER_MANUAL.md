---
title: "User manual"
subtitle: "Prioritized planning for AGVs in multi-floor factories"
author: "Soma Datta, Pudi Kireeti -- International Institute of Information Technology Bangalore"
geometry: margin=2.2cm
fontsize: 10pt
---

# 1. What the software does

The software plans the work of a fleet of automated guided vehicles (AGVs) in a factory with several floors and
lifts. For a set of transport jobs, it decides which AGV does each job, which route it takes, and when it is at
each place, so that no two AGVs collide.

It contains:

- the method of Guo et al.\ (ICARCV 2024): Algorithm 1 (job assignment), Algorithm 2 (planning the AGVs one by
  one) and Algorithm 3 (moving time windows to remove conflicts);
- our extension: waiting in lift lobbies, planning the legs of the routes in time order, a limit on the number of
  AGVs away from the parking station (WIP limit), and a model of the lift car;
- a system with one central server and one server per floor;
- two standard methods for comparison: P-SIPP and PBS;
- an independent checker that tests every plan;
- all experiments of the report, the scripts for the figures and the paper, and the Blender demo video.

Words used in this manual:

| Word | Meaning |
|---|---|
| job | move one load from a pickup station to a delivery station, with a desired pickup time and a due time |
| parking station $\pi$ | where every AGV starts and ends |
| lobby | a small waiting area next to a lift door, with $k$ places |
| leg | the part of a route on one floor |
| method A | the method of Guo et al.: waiting only at $\pi$, AGVs planned by priority |
| method B | A plus waiting in lobbies |
| method C / D | B plus legs planned in time order (C with servers per floor, D in one process; same plans) |
| method E | D plus a WIP limit |
| job set | one random set of jobs, given by a seed number |
| makespan | the time when the last job is delivered |

# 2. What is in the repository

| Folder | Contents |
|---|---|
| `1_Presentation/` | the slide deck and the document with the sources of all numbers |
| `2_Demo_Video/` | the demo film (`demo_film.mp4`, 4 min 42 s) and the short Blender video (`demo_video.mp4`) |
| `3_User_Manual/` | this manual |
| `4_Code/agv_code/` | all Python code of the planner and the experiments, and the saved results (`results_*/`) |
| `4_Code/demo/` | the scripts that build the demo video with Blender |
| `4_Code/demo_film/` | the demo film, written in Rust with fframes |
| `4_Code/paper_figures/` | the script that draws the figures of the paper |
| `5_Report/` | the full report (`Report.pdf`), the proofs (`formal_model.pdf`) and the work summary |
| `6_Paper/` | the 8-page conference paper (`paper.pdf`), its LaTeX source and figures |

# 3. Installation

1. Install **Python 3.10 or newer** (tested with 3.11 and 3.12).
2. Open a terminal in the folder `4_Code/agv_code` and install the packages:

   ```
   pip install -r requirements.txt
   ```

   This installs numpy, scipy, matplotlib, networkx and pillow.
3. Optional, only for some tasks:

   | Task | Extra software |
   |---|---|
   | build the paper PDF | Tectonic (<https://tectonic-typesetting.github.io>) or another LaTeX system |
   | redraw the paper figures | `pip install pymupdf` |
   | build the demo video | Blender 4.2 or newer, ffmpeg, `pip install pymupdf` |
   | Word versions of documents | pandoc |

4. Check the installation:

   ```
   python agv_core.py
   ```

   The last line must be `OK: matches the deck (P_i = {[0,24],[28,32]}, st* = 18)`. This reproduces the numerical
   example of the paper by Guo et al.

All commands in sections 4 to 7 run in the folder `4_Code/agv_code`.

# 4. Quick start

| Command | What it does | Time |
|---|---|---|
| `python agv_prioritized_demo.py` | the original small example (one floor, 3 AGVs) with a viewer | seconds |
| `python agv_prioritized_demo.py --selftest` | checks the example of the paper | seconds |
| `python agv_multifloor_demo.py` | 3 floors, 100 jobs, 20 AGVs with method A; results in `results/` | seconds |
| `python agv_multifloor_demo.py --viewer` | the same, with an interactive viewer (Play, Pause, Step) | seconds |
| `python agv_multifloor_demo.py --gif` | also writes a replay as a GIF | 1 minute |
| `python agv_compare.py` | methods A, B and C on 10 job sets; results in `results_hybrid/` | 1 minute |
| `python agv_hybrid_example.py` | prints the plan of one AGV leg by leg (`--toy`: a 2-AGV example) | seconds |
| `python agv_stress_test.py` | 300 random cases, all checked by the checker | 1 minute |

Useful options: `--seed N` chooses the job set, `--jobs` and `--agvs` change the size, `--lift-length` changes the
length of all lifts (in `agv_multifloor_demo.py`).

# 5. The experiments of the report

Each script writes a folder with `summary.txt` (tables and statistical tests), `runs.csv` (one row per run) and
figures. The saved results are already in the repository, so you only need to run a script to repeat it.

| Command | Report section | Output folder | Time |
|---|---|---|---|
| `python agv_experiments.py` | effect of each change, load sweep (30 job sets) | `results_paper/` | 5 min |
| `python agv_experiments_lifts.py` | lobby sizes, lift car, WIP limit | `results_lifts/` | 10 min |
| `python agv_experiments_baselines.py` | comparison with P-SIPP and PBS | `results_baselines/` | 10 min |
| `python agv_experiments_layouts.py` | four layouts and planning time | `results_layouts/` | about 1 h |
| `python agv_experiments_fairness.py` | fairness and priority order | `results_fairness/` | about 45 min |

Main options:

- `--seeds 1-30` (or `1,5,9`): the job sets;
- `--horizons 600,2400`: the load (pickup times in $[0, H]$ seconds; small $H$ = heavy load);
- `--outdir NAME`: write to another folder, so the saved results stay unchanged;
- `agv_experiments_layouts.py --skip-scaling`: skip the planning-time study;
- `agv_experiments_fairness.py --workers 4`: number of parallel processes; `--plots-only` redraws the figures from
  `runs.csv`; `--redo-pbs` repeats only the PBS runs that did not finish.

**Note on PBS.** PBS stops after 60 s. On a slow or busy computer, more PBS runs reach this limit and count as
"not solved". Close other programs, or use `--redo-pbs`, which runs them again one at a time.

The order matters for two scripts: `agv_experiments_baselines.py` reads the tuned WIP limits from
`results_lifts/`, and `agv_experiments_fairness.py` reads them from `results_layouts/`.

# 6. Reading the results

- `summary.txt`: mean $\pm$ 95% confidence interval for each method, and paired tests in the form
  `makespan -769 (30/30, p=1.9e-09)`: the first method is 769 s lower on average, lower in 30 of 30 job sets, and
  the Wilcoxon test gives $p = 1.9 \times 10^{-9}$.
- `runs.csv`: one row per method and job set. Open it in Excel or with pandas.
- Every plan is checked by `verify()` or `verify_lift()`. If a check fails, the script stops with an error; this
  did not happen in any experiment.

# 7. Using the planner in your own code

```python
from agv_core import AGV, INF, Log, Params, metrics
from agv_layouts import build_three_floors, LIFT_LENGTHS
from agv_lift_planner import LiftModel, run_lift_planner
from agv_multifloor_demo import make_jobs

prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule="reverse")
lift = LiftModel()                                   # ride 40 s, doors 5 s, empty return 40 s
L = build_three_floors(lobbies=True, lift_lengths={e: lift.trip for e in LIFT_LENGTHS})
jobs = make_jobs(L, prm, n_jobs=100, seed=7, horizon=600)
agvs = [AGV(f"AGV-{i:02d}", i) for i in range(1, 21)]
buffers = {L.pi} | L.lobbies                         # waiting points: parking station and lobbies
L.exempt = buffers
res = run_lift_planner(L, jobs, agvs, prm, Log(), buffers, order="time", lobby_cap=INF, lift=lift)
assert not res["violations"]
m = metrics(L, res["plans"], agvs, jobs, res["estimate"], res["calls"], prm)
print(m["makespan_last_delivery"])
```

Main settings of `run_lift_planner`:

| Argument | Values |
|---|---|
| `order` | `"priority"` (methods A, B) or `"time"` (methods C, D, E) |
| `lobby_cap` | places per lobby: `1`, `2`, `4`, ... or `INF` |
| `wip` | WIP limit (method E), e.g. `12`; `None` = no limit |
| `buffers` | `{L.pi}` for method A, `{L.pi} | L.lobbies` for the others |

Larger layouts: `agv_layouts.build_generated(floors=4, rows=5, cols=10, kind="warehouse", lifts_per_pair=2)`.
The baselines are in `agv_baselines.py` (`run_psipp`, `run_pbs`).

# 8. The report and the figures

```
python 4_Code/paper_figures/make_figures.py   # all figures as PDF -> 6_Paper/figs/
cd 6_Paper
tectonic -X compile paper.tex                 # the 8-page paper -> paper.pdf
cd ../5_Report
tectonic -X compile Report.tex                # the 11-page report -> Report.pdf
tectonic -X compile formal_model.tex          # the proofs
```

`6_Paper/WRITING_GUIDE.md` lists the writing rules used for the report and the paper.

# 9. The demo videos

`2_Demo_Video/` has two videos made from the same plans:

- `demo_film.mp4` (4 min 42 s, silent): the full demo film. It explains the problem, the method and the results.
  It is made with fframes in `4_Code/demo_film/`; see section 9.2.
- `demo_video.mp4` (1 min 46 s): the short Blender video; see section 9.1.

## 9.1 The short Blender video

In the folder `4_Code/demo/`:

```
python make_demo.py --repo "https://github.com/<user>/<repository>"
```

The script plans one job set with method A and with our method C (`export_plans.py`), builds the factory in
Blender and animates the 20 AGVs from the plans (`blender_scene.py`), draws the title and result cards, and joins
everything with ffmpeg into `2_Demo_Video/demo_video.mp4`. It finds Blender in its usual Windows folder; otherwise pass
`--blender PATH` and `--ffmpeg PATH`. Rendering takes about 10 to 20 minutes.

To open the factory in Blender yourself:

```
blender -P blender_scene.py -- --json plans_seed7.json --mode sim --config C --still 200
```

## 9.2 The demo film (fframes)

The film is a Rust program in `4_Code/demo_film/`. It uses [fframes](https://github.com/dmtrKovalenko/fframes),
which draws every frame as SVG and encodes the video with ffmpeg. All schedules in the film are drawn from
`4_Code/demo/plans_seed7.json`; the 3D shots in `4_Code/demo_film/footage/` are Blender renders of the same plans.

It needs Linux or macOS (on Windows: WSL with Ubuntu) and Rust (<https://rustup.rs>). On Ubuntu:

```
sudo apt-get install -y yasm nasm pkg-config libx264-dev libx265-dev \
    libopus-dev libclang-dev clang ninja-build libvpx-dev libasound2-dev
cd 4_Code/demo_film
export FFMPEG_FORCE_BUILD=1
cargo build --release
cargo run --release -- render -o ../../2_Demo_Video/demo_film.mp4
```

The first build compiles ffmpeg and takes about 15 minutes; rendering takes about 4 minutes on the CPU.
`cargo run --release -- timeline` lists the 19 scenes, and `cargo run --release -- frame Race@20s` writes one
frame as a PNG. `4_Code/demo_film/README.md` lists the scenes and how each Blender clip was made.

# 10. Problems and solutions

| Problem | Solution |
|---|---|
| `UnicodeEncodeError` in the Windows console | run `chcp 65001` first, or ignore it: the files are written in UTF-8 |
| `ModuleNotFoundError: scipy` | `pip install -r requirements.txt` |
| PBS runs "not solved" | the computer was busy; use `--redo-pbs` (fairness study) or close other programs |
| the fairness or baseline script stops with "run ... first" | run `agv_experiments_lifts.py` or `agv_experiments_layouts.py` first (section 5) |
| the film does not link: `undefined reference` to an x264 function | set `FFMPEG_FORCE_BUILD=1` and build again |
| Blender not found | pass `--blender "C:\path\to\blender.exe"` to `make_demo.py` |
