# Prioritized Planning for AGVs in Multi-Floor Factories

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

## Contents

| # | Item | Where |
|---|---|---|
| 1 | **Presentation** (slides) | [`presentation/Prioritized_Planning_AGV_Walkthrough_with_Extension.pptx`](presentation/Prioritized_Planning_AGV_Walkthrough_with_Extension.pptx) and the sources of all its numbers: [`presentation/Number_Sources_for_Walkthrough_Deck.docx`](presentation/Number_Sources_for_Walkthrough_Deck.docx) |
| 2 | **Demo video** (made with Blender) | [`demo/demo_video.mp4`](demo/demo_video.mp4) — how it is built: [`demo/`](demo/) |
| 3 | **User manual** | [`docs/USER_MANUAL.pdf`](docs/USER_MANUAL.pdf) ([Markdown](docs/USER_MANUAL.md)) |
| 4 | **Code** | [`agv_code/agv_code/`](agv_code/agv_code/) ([code README](agv_code/agv_code/README.md)) |
| 5 | **Report with references** | [`paper/paper.pdf`](paper/paper.pdf) (8 pages, IEEE format) |
| | Extra: long version of the report | [`paper/paper_long.pdf`](paper/paper_long.pdf) (11 pages) |
| | Extra: full proofs | [`paper/formal_model.pdf`](paper/formal_model.pdf) |
| | Extra: all experiment results | `agv_code/agv_code/results_*/` (`summary.txt`, `runs.csv`, figures) |
| | Extra: summary of the research work | [`paper/WORK_SUMMARY_2026-12-06.pdf`](paper/WORK_SUMMARY_2026-12-06.pdf) |
| | Extra: writing rules used for the report | [`paper/WRITING_GUIDE.md`](paper/WRITING_GUIDE.md) |

**Note on the slides.** Part II of the slide deck shows the state of the project in November 2026. The report
(December 2026) uses more job sets, a lift car model and stronger baselines. It shows that the gain comes from
the lobbies and from planning in time order, not from splitting the planner over several servers. Where the
slides and the report differ, the report is correct.

## Quick start

```
cd agv_code/agv_code
pip install -r requirements.txt
python agv_core.py                  # self-test: reproduces the example of the paper
python agv_multifloor_demo.py --viewer
python agv_experiments_baselines.py --seeds 1-5
```

See the [user manual](docs/USER_MANUAL.pdf) for all experiments, the options, the report and the demo video.

## The demo video

The video is not a mock-up: [`demo/export_plans.py`](demo/export_plans.py) plans one job set (100 jobs, 20 AGVs)
with the method of Guo et al. and with our method, and [`demo/blender_scene.py`](demo/blender_scene.py) builds the
3-floor factory in Blender and moves each AGV exactly as planned. [`demo/make_demo.py`](demo/make_demo.py) renders
everything and joins it with ffmpeg.

## Repository structure

```
agv_code/agv_code/   Python code, experiment scripts, saved results (results_*/)
demo/                demo video and the Blender scripts that make it
docs/                user manual
paper/               report (LaTeX + PDF), proofs, figures (make_figures.py), summaries
presentation/        slide deck and the sources of its numbers
```

## Reference

Y. Guo, J. Yao, J. Li, R. Su, and K. V. Ling, "Prioritized planning for large-scale multiple-AGV scheduling
problem in smart manufacturing," in *Proc. Int. Conf. Control, Automation, Robotics and Vision (ICARCV)*, 2024.
The paper itself is not included in this repository for copyright reasons.
