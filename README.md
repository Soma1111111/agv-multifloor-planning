# Prioritized Planning for AGVs in Multi-Floor Factories

**Authors:** Soma Datta (tsvnm.krishna@iiitb.ac.in) and Pudi Kireeti (pudi.kireeti@iiitb.ac.in),
International Institute of Information Technology Bangalore, India.

20-credit project. It starts from the method of Guo et al., *"Prioritized Planning for Large-Scale Multiple-AGV
Scheduling Problem in Smart Manufacturing"* (ICARCV 2024), and extends it to factories with several floors and
lifts.

**Main idea.** In the original method, an AGV may wait only at the parking station, and the AGVs are planned
strictly by priority. In a factory with lifts, a busy lift then delays whole routes. We let AGVs also **wait in
small lobbies next to the lifts**, and we **plan the parts of the routes (legs) in the order of time**. A system
with one central server and one server per floor gives the same plans as one planner. A limit on the number of
AGVs away from the parking station (WIP limit) helps when the lobbies are small.

**Main results** (lift car model, 4 layouts with 35 to 344 nodes, up to 300 jobs and 40 AGVs):

- the last delivery is 13–24% earlier than with priority-based search (PBS) with lobbies, in all 160 test cases;
- the planner needs less than 1 s, PBS needs 1–50 s;
- the waiting time is shared more equally among the AGVs (Gini coefficient 0.15 instead of about 0.36);
- we prove that the planner always finds a schedule without conflicts, in polynomial time.

## The six folders

| Folder | Contents |
|---|---|
| [`1_Presentation/`](1_Presentation/) | the slide deck (51 slides) and [the sources of all its numbers](1_Presentation/Number_Sources_for_Walkthrough_Deck.docx) |
| [`2_Demo_Video/`](2_Demo_Video/) | [`demo_film.mp4`](2_Demo_Video/demo_film.mp4): the demo film, 4 min 42 s, made with fframes and Blender from the real plans; [`demo_video.mp4`](2_Demo_Video/demo_video.mp4): a short Blender-only version (1 min 46 s) |
| [`3_User_Manual/`](3_User_Manual/) | [`USER_MANUAL.pdf`](3_User_Manual/USER_MANUAL.pdf): installation, all commands, options, using the planner in your own code |
| [`4_Code/`](4_Code/) | all code and all outputs: the planner and the experiments with every result folder ([`agv_code/`](4_Code/agv_code/)), the Blender demo scripts ([`demo/`](4_Code/demo/)), the demo film ([`demo_film/`](4_Code/demo_film/)), the figure script ([`paper_figures/`](4_Code/paper_figures/)) |
| [`5_Report/`](5_Report/) | [`Report.pdf`](5_Report/Report.pdf): the full project report with references (11 pages); [`formal_model.pdf`](5_Report/formal_model.pdf): the full proofs; [`WORK_SUMMARY_2026-12-06.pdf`](5_Report/WORK_SUMMARY_2026-12-06.pdf): summary of the research work |
| [`6_Paper/`](6_Paper/) | [`paper.pdf`](6_Paper/paper.pdf): the 8-page conference paper (IEEE format) with its LaTeX source and figures |

**Note on the slides.** Part II of the slide deck shows the state of the project in November 2026. The report and
the paper (December 2026) use more job sets, a lift car model and stronger baselines. They show that the gain comes
from the lobbies and from planning in time order, not from splitting the planner over several servers. Where the
slides and the report differ, the report is correct.

## Quick start

```
cd 4_Code/agv_code
pip install -r requirements.txt
python agv_core.py                  # self-test: reproduces the example of the paper
python agv_multifloor_demo.py --viewer
python agv_experiments_baselines.py --seeds 1-5
```

See the [user manual](3_User_Manual/USER_MANUAL.pdf) for all experiments, the options, the report and the demo
video.

## Outputs in `4_Code/agv_code/`

| Folder | Experiment |
|---|---|
| `results/` | first 3-floor demo (method A, one job set) |
| `results_hybrid/` | methods A, B, C on 10 job sets, Gantt charts of every job set |
| `results_paper/` | effect of each change and load sweep (30 job sets) |
| `results_lifts/` | lobby sizes, lift car model, WIP limit |
| `results_baselines/` | comparison with P-SIPP and PBS |
| `results_layouts/` | four layouts and planning time |
| `results_fairness/` | fairness and the priority order |
| `*_log.txt` | console logs of the long runs |

Each folder has `summary.txt` (tables and statistical tests), `runs.csv` (one row per run) and figures.

## The demo video

The video is not a mock-up: [`4_Code/demo/export_plans.py`](4_Code/demo/export_plans.py) plans one job set (100
jobs, 20 AGVs) with the method of Guo et al. and with our method, and
[`4_Code/demo/blender_scene.py`](4_Code/demo/blender_scene.py) builds the 3-floor factory in Blender and moves each
AGV exactly as planned. [`4_Code/demo/make_demo.py`](4_Code/demo/make_demo.py) renders everything and joins it with
ffmpeg into `2_Demo_Video/demo_video.mp4`.

The longer demo film `2_Demo_Video/demo_film.mp4` is a Rust program in [`4_Code/demo_film/`](4_Code/demo_film/),
written with [fframes](https://github.com/dmtrKovalenko/fframes). It draws the graph of the factory, the jobs and
all schedules from the same plans, and plays the Blender shots of those plans in between. See its
[README](4_Code/demo_film/README.md).

## Reference

Y. Guo, J. Yao, J. Li, R. Su, and K. V. Ling, "Prioritized planning for large-scale multiple-AGV scheduling
problem in smart manufacturing," in *Proc. Int. Conf. Control, Automation, Robotics and Vision (ICARCV)*, 2024.
The paper itself is not included in this repository for copyright reasons.
