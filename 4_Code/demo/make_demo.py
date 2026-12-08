"""
make_demo.py - build the demo video (Blender + ffmpeg) in one command
=====================================================================
  1. export_plans.py      plan the same job set with method A and our method C -> plans_seed7.json
  2. Blender (no window)  render the factory tour and the two halves of the simulation (blender_scene.py)
  3. Pillow               draw the title, explanation and result cards
  4. ffmpeg               stack the two halves, add captions, join all parts -> 2_Demo_Video/demo_video.mp4

Run:  python make_demo.py [--blender PATH] [--ffmpeg PATH] [--repo URL] [--keep]
Needs: Blender 4.2 or newer, ffmpeg, Python with pillow and pymupdf (for the method figure).
Time: about 10-20 minutes, mostly Blender rendering.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1920, 1080, 25
BG, FG, DIM = (14, 18, 26), (235, 237, 242), (160, 166, 176)
COL = {"move": (38, 128, 255), "wait": (255, 107, 26), "service": (26, 217, 115), "lift": (217, 102, 255),
       "done": (82, 87, 97)}
FONT = r"C:\Windows\Fonts\segoeui.ttf"
FONT_B = r"C:\Windows\Fonts\segoeuib.ttf"


def font(size, bold=False):
    for f in ((FONT_B if bold else FONT), "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def find(name, candidates):
    for c in candidates:
        if c and os.path.exists(c):
            return c
    p = shutil.which(name)
    if p:
        return p
    sys.exit(f"cannot find {name}; pass --{name} PATH")


def card(path, title, lines, foot=None, image=None):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((120, 110), title, font=font(64, True), fill=FG)
    d.rectangle((120, 200, 300, 206), fill=COL["move"])
    y = 260
    for ln in lines:
        if isinstance(ln, tuple):                                 # (colour, text): legend line
            c, t = ln
            d.rounded_rectangle((140, y + 10, 190, y + 42), 6, fill=c)
            d.text((215, y), t, font=font(40), fill=FG)
            y += 70
        else:
            d.text((120, y), ln, font=font(42), fill=FG)
            y += 68
    if image:
        fig = Image.open(image).convert("RGB")
        fig.thumbnail((W - 240, H - y - 150))
        im.paste(fig, ((W - fig.width) // 2, y + 20))
    if foot:
        d.text((120, H - 110), foot, font=font(32), fill=DIM)
    im.save(path)


def caption(path, text, size=(W, 90)):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0) + size, fill=(10, 12, 18, 200))
    d.text((40, 18), text, font=font(40), fill=FG)
    im.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender")
    ap.add_argument("--ffmpeg")
    ap.add_argument("--repo", default="see README.md")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--speed", type=float, default=8.0, help="seconds of factory time per video frame")
    ap.add_argument("--keep", action="store_true", help="keep the rendered frames")
    a = ap.parse_args()
    blender = find("blender", [a.blender, r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
                               r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe"])
    ffmpeg = find("ffmpeg", [a.ffmpeg])
    work = os.path.join(HERE, "build")
    os.makedirs(work, exist_ok=True)
    J = lambda *p: os.path.join(work, *p)

    # 1. plans
    subprocess.run([sys.executable, os.path.join(HERE, "export_plans.py"), "--seed", str(a.seed)], check=True)
    plans = os.path.join(HERE, f"plans_seed{a.seed}.json")
    D = json.load(open(plans))
    A, C = D["configs"]["A"], D["configs"]["C"]
    n_sim = int(max(A["fleet_back"], C["fleet_back"]) / a.speed) + 60

    # 2. Blender renders
    def render(mode, config, frames):
        out = J(f"{mode}_{config}")
        if os.path.isdir(out) and len(os.listdir(out)) >= frames:
            print("reuse", out)
            return out
        cmd = [blender, "-b", "--factory-startup", "-P", os.path.join(HERE, "blender_scene.py"), "--",
               "--json", plans, "--mode", mode, "--config", config, "--out", out,
               "--frames", str(frames), "--speed", str(a.speed)]
        print("Blender:", mode, config, frames, "frames")
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
        return out

    tour = render("tour", "T", 175)
    simA = render("sim", "A", n_sim)
    simC = render("sim", "C", n_sim)

    # 3. cards and captions
    method_png = J("method.png")
    try:
        import pymupdf
        pymupdf.open(os.path.join(HERE, "..", "..", "6_Paper", "figs", "method.pdf"))[0].get_pixmap(dpi=220).save(method_png)
    except Exception as e:                                         # the method card then has no figure
        print("method figure skipped:", e)
        method_png = None
    speedup = a.speed * FPS
    cards = [
        ("01_title", 5, "Waiting in Lift Lobbies and Planning in Time Order",
         ["Prioritized planning for AGVs in a factory with several floors", "",
          "Demo of the 20-credit project", "",
          "Soma Datta and Pudi Kireeti",
          "International Institute of Information Technology Bangalore"], "Simulation built from the real plans of our planner, rendered in Blender"),
        ("02_problem", 8, "The problem",
         ["20 AGVs must do 100 transport jobs on 3 floors with 4 lifts.",
          "They must not collide, and each job should arrive on time.",
          "",
          "Method of Guo et al. (2024): the AGVs are planned one by one,",
          "in a fixed order of priority. An AGV may wait only at the parking station.",
          "So a busy lift on floor 3 delays the whole route of the AGV."], None),
        ("04_method", 9, "Our method",
         ["(a) AGVs may also wait in a small lobby next to each lift.",
          "(b) The parts of the routes (legs) are planned in the order of time."],
         "The central server and the floor servers give the same plans as one planner.", method_png),
        ("05_legend", 6, "Next: the same 100 jobs, planned by both methods",
         ["Top: method A (Guo et al. 2024).   Bottom: our method C.",
          f"1 second of video = {speedup:.0f} seconds in the factory.", "",
          (COL["move"], "AGV moving"), (COL["wait"], "AGV waiting"),
          (COL["service"], "AGV loading or unloading"), (COL["lift"], "AGV in a lift"),
          (COL["done"], "AGV finished (back at the parking station)")], None),
        ("07_results", 10, "Results",
         [f"This job set: last delivery after {A['makespan']:,.0f} s (A) and {C['makespan']:,.0f} s (ours).",
          "",
          "In the paper (4 layouts with 35-344 nodes, 20 job sets each):",
          "  -  last delivery 13-24% earlier than priority-based search (PBS),",
          "     in all 160 test cases",
          "  -  planning time below 1 s (PBS: 1-50 s)",
          "  -  waiting shared more equally among the AGVs (Gini 0.15 vs 0.36)",
          "  -  proof: the planner always finds a schedule without conflicts"], None),
        ("08_end", 5, "Thank you",
         ["Code, report, user manual and slides:", a.repo], None),
    ]
    for name, _, title, lines, foot, *img in cards:
        card(J(name + ".png"), title, lines, foot, img[0] if img else None)
    caption(J("cap_tour.png"), "The factory in Blender: 3 floors, 4 lifts, a lobby at each lift landing, "
                                "parking station \u03c0 on floor 1")

    # 4. video parts
    enc = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS), "-crf", "20", "-preset", "medium"]
    parts = []

    def still(name, sec):
        out = J(name + ".mp4")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-loop", "1", "-t", str(sec), "-i", J(name + ".png"),
                        "-vf", f"fade=in:0:12,fade=out:{sec * FPS - 12}:12"] + enc + [out], check=True)
        return out

    durations = {n: s for n, s, *_ in cards}
    parts.append(still("01_title", durations["01_title"]))
    parts.append(still("02_problem", durations["02_problem"]))
    out = J("03_tour.mp4")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(tour, "%04d.png"),
                    "-i", J("cap_tour.png"), "-filter_complex", f"[0][1]overlay=0:{H - 90}"] + enc + [out], check=True)
    parts.append(out)
    parts.append(still("04_method", durations["04_method"]))
    parts.append(still("05_legend", durations["05_legend"]))
    out = J("06_sim.mp4")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", os.path.join(simA, "%04d.png"),
                    "-framerate", str(FPS), "-i", os.path.join(simC, "%04d.png"),
                    "-filter_complex", "[0][1]vstack,drawbox=x=0:y=538:w=1920:h=4:color=0x2a3240:t=fill"]
                   + enc + [out], check=True)
    parts.append(out)
    parts.append(still("07_results", durations["07_results"]))
    parts.append(still("08_end", durations["08_end"]))

    lst = J("parts.txt")
    open(lst, "w").write("".join(f"file '{p}'\n".replace("\\", "/") for p in parts))
    final = os.path.join(HERE, "..", "..", "2_Demo_Video", "demo_video.mp4")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-c", "copy", final], check=True)
    print("wrote", final)
    if not a.keep:
        for d in (tour, simA, simC):
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main()
