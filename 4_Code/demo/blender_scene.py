"""
blender_scene.py - build the 3-floor factory in Blender and animate the planned AGV schedules
=============================================================================================
Run by make_demo.py, inside Blender, without a window:

  blender -b --factory-startup -P blender_scene.py -- --json plans_seed7.json --mode sim --config A --out DIR
  blender -b --factory-startup -P blender_scene.py -- --json plans_seed7.json --mode tour --out DIR

  --mode sim   one half of the side-by-side simulation (1920 x 540): the factory, the 20 AGVs of one method
               (A or C), a clock and the number of delivered jobs. One frame = --speed seconds of plan time.
  --mode tour  a short camera flight around the factory with labels (1920 x 1080).
  --still N    render only frame N (to check the picture).

Positions and times come only from the JSON file (export_plans.py), i.e. from the real plans.
AGV colour: blue = moving, orange = waiting, green = loading or unloading, purple = in the lift,
grey = finished (back at the parking station).
"""
import bisect
import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
opt = dict(json="plans_seed7.json", mode="sim", config="C", out="frames", speed="8", frames="0", fps="25")
for k, v in zip(argv[::2], argv[1::2]):
    opt[k.lstrip("-")] = v
SPEED, FPS = float(opt["speed"]), int(opt["fps"])
D = json.load(open(opt["json"]))
NODES, PI = D["nodes"], D["pi"]

C_BG = (0.006, 0.008, 0.013)
C_TRACK = {1: (0.30, 0.55, 0.85, 1), 2: (0.35, 0.75, 0.55, 1), 3: (0.85, 0.65, 0.35, 1)}
C_NODE = (0.55, 0.58, 0.63, 1)
C_STATION = (0.90, 0.92, 0.95, 1)
C_PI = (1.0, 0.80, 0.15, 1)
C_LOBBY = (0.70, 0.50, 1.0, 1)
C_SHAFT = (0.55, 0.42, 0.85, 1)
C_TEXT = (0.92, 0.93, 0.95, 1)
STATE = {"move": (0.15, 0.50, 1.0, 1), "wait": (1.0, 0.42, 0.10, 1), "service": (0.10, 0.85, 0.45, 1),
         "lift": (0.85, 0.40, 1.0, 1), "done": (0.32, 0.34, 0.38, 1)}

sc = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
sc.render.engine = "BLENDER_WORKBENCH"
sh = sc.display.shading
sh.light, sh.color_type = "STUDIO", "OBJECT"
sh.show_shadows, sh.shadow_intensity = False, 0.0
sc.world = bpy.data.worlds.new("w")
sc.world.color = C_BG
sc.render.fps = FPS
sc.render.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "Standard"


def box(name, loc, size, color, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.name, o.scale, o.color = name, size, color
    return o


def cyl(name, loc, r, h, color):
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=r, depth=h, location=loc)
    o = bpy.context.object
    o.name, o.color = name, color
    return o


def text(body, loc, size, color, align="LEFT", parent=None, rot=(math.radians(70), 0, 0)):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body, cu.size, cu.align_x = body, size, align
    o = bpy.data.objects.new("t", cu)
    sc.collection.objects.link(o)
    o.location, o.rotation_euler, o.color = loc, rot, color
    if parent:
        o.parent = parent
    return o


def P(n):
    d = NODES[n]
    return Vector((d["x"], d["y"], d["z"]))


# ------------------------------------------------------------------------------------------ factory
xs = [d["x"] for d in NODES.values()]
ys = [d["y"] for d in NODES.values()]
floors = sorted({d["floor"] for d in NODES.values()})
labels = []
for f in floors:                                                    # floor outline and label
    fx = [d["x"] for d in NODES.values() if d["floor"] == f]
    fy = [d["y"] for d in NODES.values() if d["floor"] == f]
    z = NODES[next(n for n in NODES if NODES[n]["floor"] == f)]["z"] - 0.3
    x0, x1, y0, y1 = min(fx) - 6, max(fx) + 6, min(fy) - 6, max(fy) + 6
    if f == 1:
        x0 -= 20                                                    # room for the parking slots
    edge = tuple(0.5 * c for c in C_TRACK[f][:3]) + (1,)
    for cx, cy, lx, ly in (((x0 + x1) / 2, y0, x1 - x0, 0.3), ((x0 + x1) / 2, y1, x1 - x0, 0.3),
                           (x0, (y0 + y1) / 2, 0.3, y1 - y0), (x1, (y0 + y1) / 2, 0.3, y1 - y0)):
        box(f"frame{f}", (cx, cy, z), (lx, ly, 0.2), edge)
    labels.append(text(f"Floor {f}", (x1 + 2, y0, z), 4.4, C_TRACK[f]))
for e in D["edges"]:
    a, b = P(e["u"]), P(e["v"])
    if e["lift"]:
        lo, hi = (a, b) if a.z < b.z else (b, a)
        for dx, dy in ((-1.9, -1.9), (1.9, -1.9), (-1.9, 1.9), (1.9, 1.9)):
            box("shaft", (lo.x + dx, lo.y + dy, (lo.z + hi.z) / 2 + 1), (0.3, 0.3, hi.z - lo.z + 4), C_SHAFT)
        continue
    mid, vec = (a + b) / 2, b - a
    box("track", mid, (vec.length, 0.6, 0.15), C_TRACK[NODES[e["u"]]["floor"]],
        rot=(0, 0, math.atan2(vec.y, vec.x)))
stations = set(D["stations"])
for n, d in NODES.items():
    p = P(n)
    if n == PI:
        cyl("pi", p, 2.6, 0.3, C_PI)
    elif d["lobby"]:
        cyl("lobby", p, 1.6, 0.3, C_LOBBY)
    else:
        cyl("node", p, 1.4 if n in stations else 1.0, 0.25, C_STATION if n in stations else C_NODE)
pp = P(PI)
SLOTS = [Vector((pp.x - 6 - 3.4 * (i % 4), pp.y + 5 - 2.6 * (i // 4), pp.z)) for i in range(20)]
for s in SLOTS:
    box("slot", s - Vector((0, 0, 0.05)), (3.0, 2.2, 0.08), (0.30, 0.25, 0.08, 1))
labels.append(text("parking station π", (pp.x - 19, pp.y + 7.5, pp.z + 0.3), 3.4, C_PI))
AGV_SIZE = (2.6, 1.8, 1.1)
ORTHO = 232


def lobby_slot(n, i):
    p = P(n)
    return Vector((p.x - 4.4 - 2.9 * (i % 3), p.y - 3.3 + 2.2 * ((i // 3) % 4), p.z))


# ------------------------------------------------------------------------------------------ camera
center = Vector(((min(xs) + max(xs)) / 2 - 8, (min(ys) + max(ys)) / 2,
                 max(d["z"] for d in NODES.values()) / 2 + (4 if opt["mode"] == "sim" else 0)))
target = bpy.data.objects.new("target", None)
sc.collection.objects.link(target)
target.location = center
cam_data = bpy.data.cameras.new("cam")
cam = bpy.data.objects.new("cam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
tr = cam.constraints.new("TRACK_TO")
tr.target, tr.track_axis, tr.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"


def place_camera(az_deg, el_deg, dist):
    az, el = math.radians(az_deg), math.radians(el_deg)
    return center + Vector((dist * math.cos(el) * math.cos(az), dist * math.cos(el) * math.sin(az),
                            dist * math.sin(el)))


def face_camera(objs):
    for o in objs:
        c = o.constraints.new("TRACK_TO")
        c.target, c.track_axis, c.up_axis = cam, "TRACK_Z", "UP_Y"


# ------------------------------------------------------------------------------------------ modes
if opt["mode"] == "tour":
    sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
    cam_data.lens = 32
    n_frames = int(opt["frames"]) or 175
    for i, (az, el, dist) in enumerate([(-125, 34, 250), (-92, 26, 225), (-62, 30, 240)]):
        cam.location = place_camera(az, el, dist)
        cam.keyframe_insert("location", frame=1 + i * (n_frames - 1) / 2)
    top = max((P(e["u"]) if P(e["u"]).z > P(e["v"]).z else P(e["v"]) for e in D["edges"] if e["lift"]),
              key=lambda v: (v.z, v.x))
    st = max((P(n) for n in stations if NODES[n]["floor"] == 3), key=lambda v: v.y)
    labels += [text("lift with a lobby on each floor", top + Vector((-20, 0, 14)), 3.8, C_LOBBY),
               text("job station", st + Vector((-5, 0, 3.5)), 3.4, C_STATION)]
    face_camera(labels)
    for i in range(20):
        box(f"agv{i}", SLOTS[i] + Vector((0, 0, 0.6)), AGV_SIZE, STATE["wait"])
    sc.frame_start, sc.frame_end = 1, n_frames
else:
    T0 = float(opt.get("t0", 0))                                   # plan time of frame 1
    if opt["mode"] == "hero":                                       # perspective shot, no overlay text
        sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
        n_hero = int(opt["frames"]) or 300
        if opt.get("shot") == "parking":                            # close to the parking station, slow push in
            cam_data.lens = 50
            for o in labels:                                        # fframes labels this shot itself
                o.hide_render = True
            target.location = P(PI) + Vector((-8, 2, 0))
            for f_, (az, el, dist) in ((1, (-120, 32, 95)), (n_hero, (-98, 24, 62))):
                cam.location = target.location + Vector((dist * math.cos(math.radians(el)) * math.cos(math.radians(az)),
                                                         dist * math.cos(math.radians(el)) * math.sin(math.radians(az)),
                                                         dist * math.sin(math.radians(el))))
                cam.keyframe_insert("location", frame=f_)
        else:                                                       # wide orbit over the whole factory
            cam_data.lens = 30
            for f_, (az, el, dist) in ((1, (-140, 40, 245)), (n_hero, (-55, 24, 205))):
                cam.location = place_camera(az, el, dist)
                cam.keyframe_insert("location", frame=f_)
    else:
        sc.render.resolution_x, sc.render.resolution_y = 1920, 540
        cam_data.type, cam_data.ortho_scale = "ORTHO", ORTHO
        cam.location = place_camera(-84, 21, 400)
    face_camera(labels)
    cfg = D["configs"][opt["config"]]
    lobbies = {n for n, d in NODES.items() if d["lobby"]}
    waiting_points = {PI} | (lobbies if opt["config"] != "A" else set())
    frame = lambda t: 1 + (t - T0) / SPEED
    prefs = bpy.context.preferences.edit
    lift_edges = [{e["u"], e["v"]} for e in D["edges"] if e["lift"]]
    for i, a in enumerate(cfg["agvs"]):
        o = box(f"agv{i}", SLOTS[i] + Vector((0, 0, 0.6)), AGV_SIZE, STATE["wait"])
        R, Pw, dwell = a["R"], a["P"], a["dwell"]
        keys, cols = [], []
        for m, n in enumerate(R):
            lt, rt = Pw[m]
            wait = n in waiting_points and rt - lt > dwell[m] + 1e-6
            if n == PI:
                pos = SLOTS[i]
            elif wait and n in lobbies:
                pos = lobby_slot(n, i)
            else:
                pos = P(n)
            pos = pos + Vector((0, 0, 0.6))
            keys += [(lt, pos), (rt, pos)]
            last = m == len(R) - 1 and len(R) > 1
            cols.append((lt, STATE["done"] if last else STATE["wait"] if wait
                         else STATE["service"] if dwell[m] > 0 else STATE["move"]))
            if m + 1 < len(R):
                cols.append((rt, STATE["lift"] if {n, R[m + 1]} in lift_edges else STATE["move"]))
        prefs.keyframe_new_interpolation_type = "LINEAR"
        for t, pos in keys:
            o.location = pos
            o.keyframe_insert("location", frame=frame(t))
        prefs.keyframe_new_interpolation_type = "CONSTANT"
        for t, col in cols:
            o.color = col
            o.keyframe_insert("color", frame=frame(t))
if opt["mode"] == "hero":
    sc.frame_start, sc.frame_end = 1, n_hero
elif opt["mode"] == "sim":
    # overlay text fixed to the camera (orthographic: units = scene metres)
    title = {"A": "Method A (Guo et al. 2024): AGVs may wait only at the parking station",
             "C": "Our method C: AGVs also wait in lift lobbies, legs planned in time order"}[opt["config"]]
    flat = (0, 0, 0)
    w, h = ORTHO / 2, ORTHO / 2 * 540 / 1920
    text(title, (-w + 4, h - 7, -10), 5.0, C_TEXT, parent=cam, rot=flat)
    status = text("", (-w + 4, -h + 3, -10), 4.6, C_TEXT, parent=cam, rot=flat)
    banner = text("", (w - 4, -h + 3, -10), 4.6, STATE["service"], align="RIGHT", parent=cam, rot=flat)
    deliveries, makespan = cfg["deliveries"], cfg["makespan"]

    def update(scene, *_):
        t = (scene.frame_current - 1) * SPEED
        k = bisect.bisect_right(deliveries, t)
        status.data.body = f"time {t:>7,.0f} s      jobs delivered {k:>3} / {len(deliveries)}"
        banner.data.body = f"all jobs delivered after {makespan:,.0f} s" if t >= makespan else ""

    bpy.app.handlers.frame_change_pre.append(update)
    n_frames = int(opt["frames"]) or int(cfg["fleet_back"] / SPEED) + 50
    sc.frame_start, sc.frame_end = 1, n_frames

os.makedirs(opt["out"], exist_ok=True)
sc.render.filepath = os.path.join(opt["out"], "")
if opt.get("still"):
    sc.frame_set(int(opt["still"]))
    sc.render.filepath = os.path.join(opt["out"], f"still_{opt['mode']}_{opt['config']}.png")
    bpy.ops.render.render(write_still=True)
else:
    bpy.ops.render.render(animation=True)
print("DONE", opt["mode"], opt.get("config"), sc.frame_end)
