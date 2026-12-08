# Demo film (fframes)

This folder makes `2_Demo_Video/demo_film.mp4`: a silent film of about 4 min 42 s, 1920x1080, 30 fps.
It is made with [fframes](https://github.com/dmtrKovalenko/fframes), a Rust library that draws every frame
as SVG and encodes the video with ffmpeg.

Nothing in the film is invented:

- The factory, the jobs and all schedules are drawn from the real plans in
  [`../demo/plans_seed7.json`](../demo/plans_seed7.json) (layout L1, 100 jobs, 20 AGVs, seed 7). That file is
  written by [`../demo/export_plans.py`](../demo/export_plans.py), which runs the planner of `agv_code`.
- The 3D shots in `footage/` are Blender renders of the same plans, made by
  [`../demo/blender_scene.py`](../demo/blender_scene.py).
- The results of the experiments (four layouts, planning time, fairness) are named constants in
  `src/lib.rs`, and each one names the result folder it comes from.

| file | what |
| --- | --- |
| `src/lib.rs` | the film: 19 scenes, the design and all the animation |
| `src/data.rs` | reads `plans_seed7.json`; schedule segments and AGV positions at any plan time |
| `src/main.rs` | the command line (`fframes::cli`); loads `footage/` at run time |
| `media/` | the fonts (Inter, JetBrains Mono; licenses in `licenses/`), embedded into the program |
| `footage/` | the Blender clips (25 fps), read from disk because video files cannot be embedded |

## The scenes

| # | scene | what it shows |
|---|---|---|
| 0 | Cold | Blender: the parking station in the method of Guo et al.; a live count of waiting AGVs |
| 1 | Title | title, authors; the route of AGV-19 draws itself |
| 2 | Tour | Blender: camera flight over the 3-floor factory |
| 3 | Plan | the same factory as a graph: floors, lifts, lobbies, parking station |
| 4 | Jobs | the 100 jobs appear in time order and are assigned to AGVs (Algorithm 1) |
| 5 | Staircase | the schedules of method A, one AGV after another |
| 6 | Shift | AGV-19 in method A: the whole route moves later (9,527 s of waiting) |
| 7 | Lobby | AGV-19 in our method: short waits in lift lobbies, 6,354 s earlier |
| 8 | Order | legs sorted from priority order into time order |
| 9 | Servers | one central server and one server per floor |
| 10 | Race | Blender: method A and our method side by side, with live progress bars |
| 11 | Orbit | Blender: our plan seen from above, AGVs moving and waiting in lobbies |
| 12 | Morph | the schedule of method A turns into ours; the last job is done 57% sooner |
| 13 | Layouts | four factories, 20 job sets each: Guo et al., PBS with lobbies, ours |
| 14 | Speed | planning time against the number of AGVs |
| 15 | Fair | Gini coefficient of the waiting time per AGV |
| 16 | Proof | what is proved in the report |
| 17 | Limits | what the method does not do yet |
| 18 | End | authors and the repository link |

## Build and render

fframes needs Linux or macOS for this project (on Windows use WSL with Ubuntu). Install Rust from
<https://rustup.rs> and the libraries ffmpeg is built with:

```sh
sudo apt-get install -y yasm nasm pkg-config libx264-dev libx265-dev libopus-dev libclang-dev clang \
    ninja-build libvpx-dev libasound2-dev
```

Then, in this folder:

```sh
export FFMPEG_FORCE_BUILD=1     # build ffmpeg against the installed x264 (first build: about 15 min)
cargo build --release
cargo run --release -- render -o ../../2_Demo_Video/demo_film.mp4
```

`FFMPEG_FORCE_BUILD=1` is needed on Ubuntu 24.04: the prebuilt ffmpeg of fframes is linked to an older x264
(`x264_encoder_open_163`) and the link fails with the system x264 (version 164).

Commands to check the film without rendering it:

```sh
cargo run --release -- timeline            # scenes with their times
cargo run --release -- inspect --pops      # missing fonts, text off the canvas, elements that pop
cargo run --release -- strip Race -n 8     # contact sheet of one scene, writes strip.png
cargo run --release -- frame Lobby@8s      # one frame as PNG, into frames/
```

## How the footage was made

In `4_Code/demo/`, with Blender 4.2 or newer (`blender -b --factory-startup -P blender_scene.py -- ...`), each
shot writes PNG frames that are encoded at 25 fps:

| clip | Blender options | plan time |
|---|---|---|
| `tour.mp4` | `--mode tour` (175 frames) | - |
| `parking.mp4` | `--mode hero --shot parking --config A --t0 0 --speed 10 --frames 300` | 0 to 3,000 s |
| `race_a.mp4`, `race_c.mp4` | `--mode sim --config A` and `--config C` (1394 frames, 1920x540) | 8 s per frame |
| `orbit.mp4` | `--mode hero --shot orbit --config C --t0 200 --speed 5 --frames 420` | 200 to 2,300 s |

```sh
ffmpeg -framerate 25 -i DIR/%04d.png -c:v libx264 -pix_fmt yuv420p -crf 17 -preset slow -movflags +faststart footage/NAME.mp4
```

The film reads plan time from these settings (comments in `src/lib.rs`), so the counters drawn by fframes match
the AGVs in the Blender pictures. If you render a clip with other options, change those comments and numbers too.
