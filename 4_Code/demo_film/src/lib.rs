//! Demo film of the project "Waiting in Lift Lobbies and Planning in Time Order".
//!
//! About 5 minutes, silent, 1920x1080 at 30 fps. Every picture of the factory, the jobs and the
//! schedules is drawn from the real plans (`data.rs`); the 3D shots are Blender renders of the same
//! plans (`4_Code/demo/blender_scene.py`) and play as clips from `media/`. Result numbers of the
//! paper are named constants below, each with the file it comes from.
mod data;

use data::{Agv, Config, Kind, PLANS, back_at, position, segments, start_wait};
use fframes::{
    AnimateRuntimeInput, AudioMap, Clip, Color, Duration, FFramesContext, Frame, Overlap, Scene, Scenes,
    Svgr, Transform, Video,
    animation::{AnimationRuntime, Easing},
    include_media_dir,
};
use std::sync::LazyLock;

include_media_dir!(pub struct DemoFilmMedia, "media");

pub const WIDTH: usize = 1920;
pub const HEIGHT: usize = 1080;
const FADE: f32 = 0.5;

// ---------------------------------------------------------------------------------------- design
const BG: &str = "#0a0e17";
const PANEL: &str = "#111826";
const INK: &str = "#e9edf5";
const MUTED: &str = "#8b93a7";
const DIM: &str = "#2c3445";
const COL_A: &str = "#ff7a45";
const COL_PBS: &str = "#e0b84f";
const COL_OURS: &str = "#39d0ff";
const WAIT: &str = "#ff8a3d";
const SERVICE: &str = "#2fd98a";
const LIFT: &str = "#c084fc";
const PI_COL: &str = "#ffd24a";
const SANS: &str = "Inter";
const MONO: &str = "JetBrains Mono";
const LEFT: f32 = 160.0;

fn floor_col(f: u8) -> &'static str {
    match f {
        1 => "#5aa7ff",
        2 => "#5fd3a0",
        _ => "#e2a85a",
    }
}

fn kind_col(k: Kind) -> &'static str {
    match k {
        Kind::Wait => WAIT,
        Kind::Service => SERVICE,
        Kind::Lift => LIFT,
        Kind::Move(f) => floor_col(f),
    }
}

// ------------------------------------------------------------------------------- paper results
// 6_Paper/paper.pdf, Table III = 4_Code/agv_code/results_layouts/summary.txt (heavy load, mean of
// 20 job sets, makespan in s): (layout, nodes, A, PBS+L, ours D(inf)).
const LAYOUTS: [(&str, u32, f32, f32, f32); 4] = [
    ("L1", 35, 10_180.0, 5_025.0, 4_364.0),
    ("L2", 116, 15_683.0, 7_596.0, 6_103.0),
    ("L3", 212, 29_309.0, 11_892.0, 9_539.0),
    ("L4", 344, 27_524.0, 9_701.0, 7_680.0),
];
// results_layouts/scaling.csv: mean planning time (s) for 10, 20, 40, 80 AGVs on L2.
const FLEET: [f32; 4] = [10.0, 20.0, 40.0, 80.0];
const TIME_OURS: [f32; 4] = [0.02, 0.06, 0.18, 0.57];
const TIME_PBS: [f32; 4] = [0.46, 4.29, 53.6, 60.31];
// results_fairness/summary.txt, heavy load: Gini of the waiting time per AGV (A, B, PBS+L, ours).
const GINI: [(&str, [f32; 4]); 4] = [
    ("L1", [0.38, 0.36, 0.38, 0.16]),
    ("L2", [0.37, 0.37, 0.39, 0.14]),
    ("L3", [0.38, 0.36, 0.38, 0.14]),
    ("L4", [0.37, 0.36, 0.36, 0.15]),
];

// ------------------------------------------------------------------------------------ motion
static EO: LazyLock<AnimationRuntime> = LazyLock::new(|| AnimationRuntime::new(0.6, &Easing::EaseOut));
static EO_LONG: LazyLock<AnimationRuntime> = LazyLock::new(|| AnimationRuntime::new(1.6, &Easing::EaseOut));
static EIO: LazyLock<AnimationRuntime> = LazyLock::new(|| AnimationRuntime::new(1.2, &Easing::EaseInOut));
static EI: LazyLock<AnimationRuntime> = LazyLock::new(|| AnimationRuntime::new(FADE, &Easing::EaseIn));
static SPRING: LazyLock<AnimationRuntime> = LazyLock::new(|| {
    AnimationRuntime::new(3.0, &Easing::Spring { mass: 1.0, stiffness: 150.0, damping: 18.0 })
});

fn run(frame: &Frame, start: f32, rt: &'static AnimationRuntime) -> f32 {
    frame.animate_runtime(AnimateRuntimeInput { on_second: start, from: 0.0, to: 1.0, animation_runtime: rt })
}
/// 0 -> 1 in 0.6 s, fast start.
fn ramp(f: &Frame, start: f32) -> f32 {
    run(f, start, &EO)
}
/// 0 -> 1 in 1.6 s: counters, long strokes.
fn slow(f: &Frame, start: f32) -> f32 {
    run(f, start, &EO_LONG)
}
/// 0 -> 1 in 1.2 s, eased at both ends: bars, morphs.
fn grow(f: &Frame, start: f32) -> f32 {
    run(f, start, &EIO)
}
/// Spring offset from `dist` to 0.
fn rise(f: &Frame, start: f32, dist: f32) -> f32 {
    dist * (1.0 - run(f, start, &SPRING))
}
/// Fade in over the overlap with the previous scene, fade out over the last 0.5 s.
fn scene_alpha(f: &Frame, total: f32, first: bool) -> f32 {
    let inn = if first { 1.0 } else { run(f, 0.0, &EO) };
    inn * (1.0 - run(f, total - FADE, &EI))
}

fn fmt_int(v: f32) -> String {
    let n = v.round() as i64;
    let s = n.abs().to_string();
    let mut out = String::new();
    for (i, c) in s.chars().enumerate() {
        if i > 0 && (s.len() - i) % 3 == 0 {
            out.push(',');
        }
        out.push(c);
    }
    if n < 0 { format!("-{out}") } else { out }
}

fn hms(sec: f32) -> String {
    let s = sec.round() as i64;
    format!("{} h {:02} min", s / 3600, (s % 3600) / 60)
}

// ------------------------------------------------------------------------------- shared pieces
/// Small caps label with a short line that draws in: "03 · THE FACTORY".
fn kicker<'a>(f: &Frame, start: f32, text: String, x: f32, y: f32, col: &'static str) -> Svgr<'a> {
    let line = 56.0 * ramp(f, start);
    fframes::svgr!(<g opacity={ramp(f, start)}>
        <rect x={x} y={y - 12.0} width={line.max(0.5)} height="3" fill={col} />
        <text x={x + 76.0} y={y} font-family={MONO} font-weight="500" font-size="28" letter-spacing="4" fill={col}>{text}</text>
    </g>)
}

/// A line of text that rises into place with a spring.
fn line<'a>(f: &Frame, start: f32, text: String, x: f32, y: f32, size: f32, weight: u16, col: &'static str) -> Svgr<'a> {
    fframes::svgr!(<g opacity={ramp(f, start)} transform={Transform::translate(0.0, rise(f, start, 46.0))}>
        <text x={x} y={y} font-family={SANS} font-weight={weight} font-size={size} letter-spacing={format!("{}", -size / 40.0)} fill={col}>{text}</text>
    </g>)
}

/// A title split into words; each word rises 60 ms after the one before.
fn words<'a>(f: &mut Frame, ctx: &FFramesContext<'a, '_>, start: f32, text: &'a str, x: f32, y: f32, size: usize, col: &'static str) -> Vec<Svgr<'a>> {
    let font = fframes::FontQuery { family: SANS, size, weight: 700, ..Default::default() };
    let space = f.text_width(ctx, font, " ").unwrap_or(size / 4) as f32;
    let mut cx = x;
    let mut out = Vec::new();
    for (i, w) in text.split(' ').enumerate() {
        let width = f.text_width(ctx, font, w).unwrap_or(w.len() * size / 2) as f32;
        let s = start + i as f32 * 0.06;
        out.push(fframes::svgr!(<g opacity={ramp(f, s)} transform={Transform::translate(0.0, rise(f, s, 70.0))}>
            <text x={cx} y={y} font-family={SANS} font-weight="700" font-size={size} letter-spacing={format!("{}", -(size as f32) / 36.0)} fill={col}>{w.to_string()}</text>
        </g>));
        cx += width + space;
    }
    out
}

/// A slowly drifting grid of dots behind everything, so holds never look frozen.
fn backdrop<'a>(f: &Frame) -> Svgr<'a> {
    let dx = (f.seconds() * 6.0) % 64.0;
    let mut dots = Vec::new();
    for gy in 0..18 {
        for gx in 0..32 {
            let x = gx as f32 * 64.0 + dx;
            let y = gy as f32 * 64.0 + 20.0;
            dots.push(fframes::svgr!(<circle cx={x} cy={y} r="1.3" fill="#1b2232" />));
        }
    }
    fframes::svgr!(<g>{dots}</g>)
}

// ------------------------------------------------------------------------------- the factory
/// An oblique projection of the 3D plan positions onto the screen, fitted into a box.
#[derive(Debug, Clone, Copy)]
struct Proj {
    s: f32,
    ox: f32,
    oy: f32,
}

impl Proj {
    fn raw(p: [f32; 3]) -> (f32, f32) {
        (p[0] + p[1] * 0.62, -p[1] * 0.42 - p[2] * 1.25)
    }
    fn fit(x: f32, y: f32, w: f32, h: f32) -> Self {
        let pts: Vec<(f32, f32)> = PLANS
            .nodes
            .values()
            .flat_map(|n| {
                // the floor outlines and the parking slots reach a little further than the nodes
                [[n.x - 22.0, n.y - 6.0, n.z], [n.x + 6.0, n.y + 8.0, n.z]]
            })
            .map(Self::raw)
            .collect();
        let (x0, x1) = pts.iter().fold((f32::MAX, f32::MIN), |a, p| (a.0.min(p.0), a.1.max(p.0)));
        let (y0, y1) = pts.iter().fold((f32::MAX, f32::MIN), |a, p| (a.0.min(p.1), a.1.max(p.1)));
        let s = (w / (x1 - x0)).min(h / (y1 - y0));
        Proj { s, ox: x + (w - (x1 - x0) * s) / 2.0 - x0 * s, oy: y + (h - (y1 - y0) * s) / 2.0 - y0 * s }
    }
    fn at(&self, p: [f32; 3]) -> (f32, f32) {
        let (a, b) = Self::raw(p);
        (self.ox + a * self.s, self.oy + b * self.s)
    }
    fn node(&self, n: &str) -> (f32, f32) {
        let d = &PLANS.nodes[n];
        self.at([d.x, d.y, d.z])
    }
}

/// The factory as a line drawing. `draw` runs from 0 (nothing) to 1 (all tracks drawn): floors
/// appear one after another, lifts grow upwards, lobbies and the parking station pop in.
fn factory<'a>(f: &Frame, pr: Proj, start: f32, alpha: f32) -> Svgr<'a> {
    let p = &*PLANS;
    let mut out = Vec::new();
    for fl in 1..=3u8 {
        let fs = start + (fl - 1) as f32 * 0.9;
        let nodes: Vec<&data::Node> = p.nodes.values().filter(|n| n.floor == fl).collect();
        let (x0, x1) = nodes.iter().fold((f32::MAX, f32::MIN), |a, n| (a.0.min(n.x), a.1.max(n.x)));
        let (y0, y1) = nodes.iter().fold((f32::MAX, f32::MIN), |a, n| (a.0.min(n.y), a.1.max(n.y)));
        let z = nodes[0].z;
        let xl = if fl == 1 { x0 - 22.0 } else { x0 - 6.0 };
        let c = [pr.at([xl, y0 - 6.0, z]), pr.at([x1 + 6.0, y0 - 6.0, z]), pr.at([x1 + 6.0, y1 + 6.0, z]), pr.at([xl, y1 + 6.0, z])];
        let d = format!("M{} {} L{} {} L{} {} L{} {} Z", c[0].0, c[0].1, c[1].0, c[1].1, c[2].0, c[2].1, c[3].0, c[3].1);
        out.push(fframes::svgr!(<path d={d} fill={PANEL} fill-opacity={0.55 * ramp(f, fs)} stroke={floor_col(fl)} stroke-opacity={0.35 * ramp(f, fs)} stroke-width="1.5" />));
        out.push(fframes::svgr!(<text x={c[1].0 + 14.0} y={c[1].1 + 8.0} font-family={MONO} font-weight="500" font-size="26" letter-spacing="3" fill={floor_col(fl)} opacity={ramp(f, fs + 0.3)}>{format!("FLOOR {fl}")}</text>));
        for (i, e) in p.edges.iter().filter(|e| !e.lift && p.nodes[&e.u].floor == fl).enumerate() {
            let (ax, ay) = pr.node(&e.u);
            let (bx, by) = pr.node(&e.v);
            let len = ((bx - ax).powi(2) + (by - ay).powi(2)).sqrt().max(1.0);
            let k = ramp(f, fs + 0.15 + i as f32 * 0.025);
            out.push(fframes::svgr!(<line x1={ax} y1={ay} x2={bx} y2={by} stroke={floor_col(fl)} stroke-width="3.2" stroke-linecap="round" stroke-dasharray={len} stroke-dashoffset={len * (1.0 - k)} />));
        }
    }
    let ls = start + 2.9;
    for (i, e) in p.edges.iter().filter(|e| e.lift).enumerate() {
        let (ax, ay) = pr.node(&e.u);
        let (bx, by) = pr.node(&e.v);
        let (lo, hi) = if ay > by { ((ax, ay), (bx, by)) } else { ((bx, by), (ax, ay)) };
        let k = grow(f, ls + i as f32 * 0.12);
        let ty = lo.1 + (hi.1 - lo.1) * k;
        out.push(fframes::svgr!(<g>
            <line x1={lo.0 - 6.0} y1={lo.1} x2={lo.0 - 6.0} y2={ty} stroke={LIFT} stroke-width="2" stroke-opacity="0.8" />
            <line x1={lo.0 + 6.0} y1={lo.1} x2={lo.0 + 6.0} y2={ty} stroke={LIFT} stroke-width="2" stroke-opacity="0.8" />
        </g>));
    }
    for (i, (n, d)) in p.nodes.iter().filter(|(_, d)| d.lobby).enumerate() {
        let (x, y) = pr.node(n);
        let s = ls + 0.6 + i as f32 * 0.05;
        let r = 9.0 * (1.0 - rise(f, s, 1.0)).max(0.0);
        let _ = d;
        out.push(fframes::svgr!(<circle cx={x} cy={y} r={r.max(0.5)} fill={LIFT} fill-opacity="0.35" stroke={LIFT} stroke-width="2" />));
    }
    for n in p.nodes.keys().filter(|n| !p.nodes[*n].lobby && **n != p.pi) {
        let (x, y) = pr.node(n);
        let fl = p.nodes[n].floor;
        let s = start + (fl - 1) as f32 * 0.9 + 0.5;
        let r = if p.stations.contains(n) { 5.5 } else { 3.5 };
        out.push(fframes::svgr!(<circle cx={x} cy={y} r={r} fill={INK} opacity={ramp(f, s)} />));
    }
    let (px, py) = pr.node(&p.pi);
    let ps = start + 3.6;
    let pulse = 1.0 + 0.15 * (f.seconds() * 2.2).sin();
    out.push(fframes::svgr!(<g opacity={ramp(f, ps)}>
        <circle cx={px} cy={py} r={16.0 * pulse} fill={PI_COL} fill-opacity="0.18" />
        <circle cx={px} cy={py} r="9" fill={PI_COL} />
    </g>));
    fframes::svgr!(<g opacity={alpha}>{out}</g>)
}

// --------------------------------------------------------------------------------- schedules
/// One schedule row: segments of `agv` between plan times 0 and `tmax`, drawn up to `upto`.
fn row<'a>(agv: &Agv, x: f32, y: f32, w: f32, h: f32, tmax: f32, upto: f32, alpha: f32) -> Svgr<'a> {
    let sx = w / tmax;
    let mut out = Vec::new();
    for s in segments(agv) {
        if s.t0 >= upto {
            break;
        }
        let t1 = s.t1.min(upto);
        let ww = ((t1 - s.t0) * sx).max(0.5);
        let op = if s.kind == Kind::Wait { 0.55 } else { 0.95 };
        out.push(fframes::svgr!(<rect x={x + s.t0 * sx} y={y} width={ww} height={h} fill={kind_col(s.kind)} fill-opacity={op} />));
    }
    fframes::svgr!(<g opacity={alpha}>{out}</g>)
}

/// Time axis with ticks every `step` seconds.
fn axis<'a>(x: f32, y: f32, w: f32, tmax: f32, step: f32, alpha: f32) -> Svgr<'a> {
    let mut ticks = Vec::new();
    let mut t = 0.0;
    while t <= tmax + 1.0 {
        let tx = x + t / tmax * w;
        ticks.push(fframes::svgr!(<g>
            <rect x={tx - 0.75} y={y} width="1.5" height="10" fill={MUTED} />
            <text x={tx} y={y + 40.0} text-anchor="middle" font-family={MONO} font-weight="500" font-size="24" fill={MUTED}>{format!("{} s", fmt_int(t))}</text>
        </g>));
        t += step;
    }
    fframes::svgr!(<g opacity={alpha}>
        <rect x={x} y={y} width={w} height="1.5" fill={MUTED} />
        {ticks}
    </g>)
}

/// Legend of the segment colours.
fn legend<'a>(x: f32, y: f32, alpha: f32) -> Svgr<'a> {
    let items = [(WAIT, "waiting"), ("#5aa7ff", "moving"), (LIFT, "in a lift"), (SERVICE, "loading / unloading")];
    let mut out = Vec::new();
    let mut cx = x;
    for (c, t) in items {
        out.push(fframes::svgr!(<g>
            <rect x={cx} y={y - 18.0} width="22" height="22" rx="4" fill={c} />
            <text x={cx + 34.0} y={y} font-family={SANS} font-weight="500" font-size="28" fill={MUTED}>{t}</text>
        </g>));
        cx += 70.0 + t.len() as f32 * 15.5;
    }
    fframes::svgr!(<g opacity={alpha}>{out}</g>)
}

// ------------------------------------------------------------------------------------- scenes
#[derive(Debug, Clone, Copy, PartialEq)]
enum Id {
    Cold,
    Title,
    Tour,
    Plan,
    Jobs,
    Staircase,
    Shift,
    Lobby,
    Order,
    Servers,
    Race,
    Orbit,
    Morph,
    Layouts,
    Speed,
    Fair,
    Proof,
    Limits,
    End,
}

#[derive(Debug)]
struct Part {
    id: Id,
    secs: f32,
    clip: Option<Clip<'static>>,
    clip2: Option<Clip<'static>>,
}

const FOCUS: &str = "AGV-19"; // the AGV that waits longest in method A (9,527 s at the parking station)

impl Part {
    fn new(id: Id, secs: f32) -> Self {
        Part { id, secs, clip: None, clip2: None }
    }
    fn with(mut self, file: &'static str) -> Self {
        self.clip = Some(Clip::new(file, 0.0..));
        self
    }
    fn total(&self) -> f32 {
        self.secs + if self.id == Id::Cold { 0.0 } else { FADE }
    }
}

impl Scene for Part {
    fn duration(&self) -> Duration<'_> {
        Duration::Seconds(self.secs)
    }
    fn overlap(&self) -> Overlap {
        if self.id == Id::Cold { Overlap::None } else { Overlap::Previous(FADE) }
    }
    fn name(&self) -> &'static str {
        match self.id {
            Id::Cold => "Cold",
            Id::Title => "Title",
            Id::Tour => "Tour",
            Id::Plan => "Plan",
            Id::Jobs => "Jobs",
            Id::Staircase => "Staircase",
            Id::Shift => "Shift",
            Id::Lobby => "Lobby",
            Id::Order => "Order",
            Id::Servers => "Servers",
            Id::Race => "Race",
            Id::Orbit => "Orbit",
            Id::Morph => "Morph",
            Id::Layouts => "Layouts",
            Id::Speed => "Speed",
            Id::Fair => "Fair",
            Id::Proof => "Proof",
            Id::Limits => "Limits",
            Id::End => "End",
        }
    }
    fn render_frame<'a>(&'a self, mut frame: Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        let alpha = scene_alpha(&frame, self.total(), self.id == Id::Cold);
        let body = match self.id {
            Id::Cold => self.cold(&frame, ctx),
            Id::Title => self.title(&mut frame, ctx),
            Id::Tour => self.tour(&frame, ctx),
            Id::Plan => self.plan(&frame),
            Id::Jobs => self.jobs(&frame),
            Id::Staircase => self.staircase(&frame),
            Id::Shift => self.shift(&frame),
            Id::Lobby => self.lobby(&frame),
            Id::Order => self.order(&frame),
            Id::Servers => self.servers(&frame),
            Id::Race => self.race(&frame, ctx),
            Id::Orbit => self.orbit(&frame, ctx),
            Id::Morph => self.morph(&frame),
            Id::Layouts => self.layouts(&frame),
            Id::Speed => self.speed(&frame),
            Id::Fair => self.fair(&frame),
            Id::Proof => self.proof(&frame),
            Id::Limits => self.limits(&frame),
            Id::End => self.end(&mut frame, ctx),
        };
        fframes::svgr!(<g opacity={alpha}>{body}</g>)
    }
}

/// A full-frame clip image, or nothing while it is not decoded.
fn clip_image<'a>(clip: &Option<Clip<'static>>, f: &Frame, ctx: &FFramesContext<'a, '_>, y: f32, h: f32) -> Svgr<'a> {
    let Some(img) = clip.as_ref().and_then(|c| c.image(f, ctx)) else { return Svgr::empty() };
    fframes::svgr!(<image href={img.href()} x="0" y={y} width="1920" height={h} preserveAspectRatio="none" />)
}

impl Part {
    // 0:00 - parking station of method A in Blender, with a live count of the waiting AGVs
    fn cold<'a>(&'a self, f: &Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        // parking.mp4: plan time 0 at the first frame, 10 s of plan time per Blender frame, 25 fps
        let t = f.seconds() * 25.0 * 10.0;
        let waiting = PLANS.a().agvs.iter().filter(|a| t < start_wait(a)).count();
        let longest = PLANS.a().agvs.iter().map(start_wait).fold(0.0, f32::max);
        fframes::svgr!(<g>
            {clip_image(&self.clip, f, ctx, 0.0, 1080.0)}
            <rect width="1920" height="1080" fill="url(#vignette)" />
            {kicker(f, 0.6, "METHOD OF GUO ET AL. · PARKING STATION π".into(), LEFT, 150.0, PI_COL)}
            <g opacity={ramp(f, 1.2)}>
                <text x={LEFT} y="880" font-family={MONO} font-weight="700" font-size="150" fill={INK}>{waiting.to_string()}</text>
                <text x={LEFT + 210.0} y="820" font-family={SANS} font-weight="600" font-size="44" fill={INK}>"AGVs still waiting here"</text>
                <text x={LEFT + 210.0} y="872" font-family={MONO} font-weight="500" font-size="30" fill={MUTED}>{format!("factory time {} s", fmt_int(t))}</text>
            </g>
            {line(f, 6.0, "In this method, an AGV may wait nowhere else.".into(), LEFT, 960.0, 40.0, 500, INK)}
            {line(f, 8.6, format!("The last one leaves after {}.", hms(longest)), LEFT, 1016.0, 40.0, 500, WAIT)}
        </g>)
    }

    // title card: words rise, a real route of the plan draws itself underneath
    fn title<'a>(&'a self, f: &mut Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        let w1 = words(f, ctx, 0.4, "Waiting in lift lobbies,", LEFT, 420.0, 118, INK);
        let w2 = words(f, ctx, 0.75, "planning in time order", LEFT, 560.0, 118, COL_OURS);
        let pr = Proj::fit(1060.0, 560.0, 760.0, 420.0);
        let agv = PLANS.c().agvs.iter().find(|a| a.id == FOCUS).unwrap_or(&PLANS.c().agvs[0]);
        let pts: Vec<(f32, f32)> = agv.route.iter().map(|n| pr.node(n)).collect();
        let d: String = pts.iter().enumerate().map(|(i, p)| format!("{}{} {} ", if i == 0 { "M" } else { "L" }, p.0, p.1)).collect();
        let len: f32 = pts.windows(2).map(|w| ((w[1].0 - w[0].0).powi(2) + (w[1].1 - w[0].1).powi(2)).sqrt()).sum();
        let k = slow(f, 1.4) * 0.6 + slow(f, 3.0) * 0.4;
        fframes::svgr!(<g>
            {backdrop(f)}
            <g opacity="0.85">{factory(f, pr, 0.2, 0.55)}</g>
            <path d={d} fill="none" stroke={COL_OURS} stroke-width="4" stroke-linejoin="round" stroke-dasharray={len} stroke-dashoffset={len * (1.0 - k)} />
            {kicker(f, 0.2, "20-CREDIT PROJECT · DEMO".into(), LEFT, 250.0, MUTED)}
            {w1}
            {w2}
            {line(f, 1.6, "Prioritized planning for AGVs in multi-floor factories".into(), LEFT, 660.0, 46.0, 500, MUTED)}
            {line(f, 2.4, "Soma Datta · Pudi Kireeti".into(), LEFT, 820.0, 40.0, 600, INK)}
            {line(f, 2.6, "International Institute of Information Technology Bangalore".into(), LEFT, 870.0, 32.0, 500, MUTED)}
        </g>)
    }

    // Blender tour with counters
    fn tour<'a>(&'a self, f: &Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        let facts = [(3.0, "floors"), (4.0, "lifts"), (20.0, "AGVs"), (100.0, "jobs")];
        let items: Vec<Svgr> = facts
            .iter()
            .enumerate()
            .map(|(i, (v, l))| {
                let s = 0.8 + i as f32 * 0.25;
                let x = LEFT + i as f32 * 300.0;
                fframes::svgr!(<g opacity={ramp(f, s)} transform={Transform::translate(0.0, rise(f, s, 40.0))}>
                    <text x={x} y="930" font-family={MONO} font-weight="700" font-size="96" fill={INK}>{fmt_int(v * slow(f, s))}</text>
                    <text x={x} y="985" font-family={SANS} font-weight="500" font-size="36" fill={MUTED}>{l.to_string()}</text>
                </g>)
            })
            .collect();
        fframes::svgr!(<g>
            {clip_image(&self.clip, f, ctx, 0.0, 1080.0)}
            <rect y="760" width="1920" height="320" fill="url(#fadeup)" />
            {kicker(f, 0.3, "01 · THE FACTORY, BUILT IN BLENDER".into(), LEFT, 150.0, INK)}
            {items}
        </g>)
    }

    // the factory as a drawing, with labels
    fn plan<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let pr = Proj::fit(LEFT, 210.0, 1600.0, 700.0);
        let (px, py) = pr.node(&PLANS.pi);
        let lobby = PLANS.nodes.iter().filter(|(_, d)| d.lobby && d.floor == 2).map(|(n, _)| pr.node(n)).fold((0.0f32, f32::MAX), |a, p| if p.1 < a.1 { p } else { a });
        let callout = |s: f32, x: f32, y: f32, tx: f32, ty: f32, col: &'static str, text: &'static str| {
            let k = ramp(f, s);
            fframes::svgr!(<g opacity={k}>
                <line x1={x} y1={y} x2={x + (tx - x) * k} y2={y + (ty - y) * k} stroke={col} stroke-width="1.5" />
                <circle cx={x} cy={y} r="4" fill={col} />
                <text x={tx + 10.0} y={ty + 10.0} font-family={SANS} font-weight="600" font-size="32" fill={col} stroke={BG} stroke-width="10" stroke-linejoin="round" paint-order="stroke">{text}</text>
            </g>)
        };
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "02 · THE SAME FACTORY AS A GRAPH".into(), LEFT, 150.0, INK)}
            {factory(f, pr, 0.6, 1.0)}
            {callout(5.2, px, py, px - 40.0, py + 120.0, PI_COL, "parking station π: every AGV starts and ends here")}
            {callout(6.4, lobby.0, lobby.1, lobby.0 - 160.0, lobby.1 - 150.0, LIFT, "lift, with a lobby on each floor")}
            {line(f, 8.0, "Nodes are stations and crossings. Edges are tracks and lifts.".into(), LEFT, 1000.0, 40.0, 500, MUTED)}
        </g>)
    }

    // the 100 jobs: they appear on their pickup stations in the order of their desired time
    fn jobs<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let pr = Proj::fit(860.0, 230.0, 960.0, 520.0);
        let horizon = 600.0;
        // the first 6 s show the 600 s pickup horizon
        let tj = (f.seconds() - 1.0).max(0.0) / 6.0 * horizon;
        let mut marks = Vec::new();
        let mut bars = Vec::new();
        let ids: Vec<&String> = PLANS.a().agvs.iter().map(|a| &a.id).collect();
        let mut count = 0;
        for j in &PLANS.jobs {
            if j.t > tj {
                continue;
            }
            count += 1;
            let age = (tj - j.t) / horizon * 6.0;
            let (x, y) = pr.node(&j.p);
            let r = (12.0 * (1.0 - age.min(1.0)) + 5.0) * (age / 0.25).min(1.0).max(0.05);
            marks.push(fframes::svgr!(<circle cx={x} cy={y} r={r} fill={COL_OURS} fill-opacity={(0.9 - age * 0.5).max(0.25)} />));
            let ax = LEFT + j.t / horizon * 600.0;
            let row = ids.iter().position(|i| **i == j.agv).unwrap_or(0) as f32;
            let hgt = 18.0 * (age / 0.25).min(1.0).max(0.05);
            bars.push(fframes::svgr!(<rect x={ax - 2.0} y={309.0 + row * 26.0 - hgt / 2.0} width="4" height={hgt} rx="2" fill={COL_OURS} />));
        }
        let labels: Vec<Svgr> = (0..20)
            .map(|i| fframes::svgr!(<text x={LEFT - 14.0} y={315.0 + i as f32 * 26.0} text-anchor="end" font-family={MONO} font-weight="500" font-size="18" fill={MUTED}>{format!("V{}", i + 1)}</text>))
            .collect();
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "03 · 100 JOBS IN THE FIRST 10 MINUTES".into(), LEFT, 150.0, INK)}
            {factory(f, pr, -10.0, 0.6)}
            {marks}
            <g opacity={ramp(f, 0.6)}>
                <rect x={LEFT} y="290" width="600" height="530" fill={PANEL} fill-opacity="0.6" />
                {labels}
                {bars}
                {axis(LEFT, 834.0, 600.0, 600.0, 200.0, 1.0)}
            </g>
            <text x={LEFT} y="250" font-family={MONO} font-weight="700" font-size="44" fill={INK}>{format!("{count:>3} / 100 jobs assigned")}</text>
            {line(f, 8.0, "Algorithm 1 of the paper gives each job to the AGV with the best score.".into(), LEFT, 960.0, 40.0, 500, INK)}
            {line(f, 9.0, "This fixes every route. Now the question is only: when?".into(), LEFT, 1016.0, 40.0, 500, MUTED)}
        </g>)
    }

    // method A builds its schedule one AGV after another: a staircase of waiting
    fn staircase<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let (x, y0, w) = (300.0, 250.0, 1460.0);
        let tmax = 11_000.0;
        let mut rows = Vec::new();
        for (i, a) in PLANS.a().agvs.iter().enumerate() {
            let s = 1.0 + i as f32 * 0.42;
            let k = grow(f, s);
            let y = y0 + i as f32 * 30.0;
            rows.push(fframes::svgr!(<g>
                <text x={x - 20.0} y={y + 18.0} text-anchor="end" font-family={MONO} font-weight="500" font-size="20" fill={MUTED} opacity={ramp(f, s)}>{format!("V{}", i + 1)}</text>
                {row(a, x, y, w, 22.0, tmax, back_at(a) * k, ramp(f, s))}
            </g>));
        }
        let last = PLANS.a().agvs.iter().max_by(|a, b| start_wait(a).total_cmp(&start_wait(b)));
        let note = last.map(|a| format!("{} waits {} at the parking station before it may leave.", a.id.replace("AGV-", "V"), hms(start_wait(a))));
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "04 · THE METHOD OF GUO ET AL.: ONE AGV AFTER ANOTHER".into(), LEFT, 150.0, COL_A)}
            {rows}
            {axis(x, y0 + 20.0 * 30.0 + 6.0, w, tmax, 2000.0, ramp(f, 0.6))}
            {legend(x, 940.0, ramp(f, 1.0))}
            {line(f, 10.5, "Each AGV must fit around all AGVs planned before it.".into(), LEFT, 996.0, 40.0, 500, INK)}
            {note.map(|n| line(f, 13.0, n, LEFT, 1044.0, 34.0, 500, WAIT))}
        </g>)
    }

    // one route of method A: the whole route moves later
    fn shift<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let a = PLANS.a().agvs.iter().find(|a| a.id == FOCUS).unwrap_or(&PLANS.a().agvs[0]);
        let (x, w, tmax) = (LEFT, 1600.0, 11_000.0);
        let wait = start_wait(a);
        // the same route at its earliest times (no wait) slides right by the wait
        let k = grow(f, 4.0) * 0.15 + run(f, 4.6, &EO_LONG) * 0.85;
        let dx = wait * k / tmax * w;
        let free = fframes::svgr!(<g clip-path="url(#chart)"><g transform={Transform::translate(dx - wait / tmax * w, 0.0)}>{row(a, x, 520.0, w, 60.0, tmax, f32::MAX, 1.0)}</g></g>);
        let wait_w = (dx).max(0.5);
        let bump = ramp(f, 2.8) * (1.0 - ramp(f, 4.0));
        // the first lift ride of the route at its earliest time: there the lift is already booked
        let ride = segments(a).into_iter().find(|s| s.kind == Kind::Lift);
        let rx = ride.map(|s| x + ((s.t0 + s.t1) / 2.0 - wait) / tmax * w).unwrap_or(x);
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, format!("05 · ONE ROUTE: {}", FOCUS), LEFT, 150.0, COL_A)}
            {line(f, 0.6, "Its route meets busy lifts that AGVs of higher priority booked first.".into(), LEFT, 300.0, 44.0, 600, INK)}
            <rect x={x} y="520" width={wait_w} height="60" fill="url(#hatch)" />
            {free}
            <g opacity={bump}>
                <circle cx={rx} cy="550" r={70.0 - 25.0 * bump} fill="none" stroke="#ff4d4d" stroke-width="4" />
                <text x={rx} y="455" text-anchor="middle" font-family={MONO} font-weight="700" font-size="30" fill="#ff4d4d">"lift busy"</text>
            </g>
            {axis(x, 620.0, w, tmax, 2000.0, 1.0)}
            {line(f, 6.5, "Algorithm 3 moves the whole route later.".into(), LEFT, 800.0, 44.0, 600, INK)}
            {line(f, 7.3, "The only allowed waiting place is the parking station.".into(), LEFT, 860.0, 40.0, 500, MUTED)}
            <g opacity={ramp(f, 9.0)}>
                <text x={x + dx} y="500" text-anchor="end" font-family={MONO} font-weight="700" font-size="40" fill={WAIT}>{format!("waits {} s", fmt_int(wait * k))}</text>
            </g>
            {line(f, 10.5, format!("Back at the parking station after {} s.", fmt_int(back_at(a))), LEFT, 980.0, 40.0, 600, COL_A)}
        </g>)
    }

    // the same AGV with our method: short waits in lobbies
    fn lobby<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let a = PLANS.a().agvs.iter().find(|a| a.id == FOCUS).unwrap_or(&PLANS.a().agvs[0]);
        let c = PLANS.c().agvs.iter().find(|a| a.id == FOCUS).unwrap_or(&PLANS.c().agvs[0]);
        let (x, w, tmax) = (LEFT, 1600.0, 11_000.0);
        let k = grow(f, 2.2);
        let lobby_waits: f32 = segments(c).iter().skip(1).filter(|s| s.kind == Kind::Wait).map(|s| s.t1 - s.t0).sum();
        let saved = back_at(a) - back_at(c);
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, format!("06 · OUR METHOD, SAME ROUTE: {}", FOCUS), LEFT, 150.0, COL_OURS)}
            <text x={x} y="300" font-family={SANS} font-weight="600" font-size="32" fill={COL_A} opacity="0.8">"method of Guo et al."</text>
            {row(a, x, 320.0, w, 44.0, tmax, f32::MAX, 0.6)}
            <text x={x} y="470" font-family={SANS} font-weight="600" font-size="32" fill={COL_OURS} opacity={ramp(f, 1.6)}>"our method"</text>
            {row(c, x, 490.0, w, 44.0, tmax, back_at(c) * k, 1.0)}
            {axis(x, 560.0, w, tmax, 2000.0, 1.0)}
            {line(f, 4.0, "It may also wait in the lobby next to a lift,".into(), LEFT, 720.0, 44.0, 600, INK)}
            {line(f, 4.6, "only as long as that lift is busy.".into(), LEFT, 780.0, 44.0, 600, INK)}
            {line(f, 6.5, format!("Waiting in lobbies on the way: {} s in total.", fmt_int(lobby_waits)), LEFT, 880.0, 38.0, 500, WAIT)}
            <g opacity={ramp(f, 8.5)}>
                <text x={LEFT} y="990" font-family={MONO} font-weight="700" font-size="56" fill={COL_OURS}>{format!("{} s earlier", fmt_int(saved * slow(f, 8.5)))}</text>
            </g>
        </g>)
    }

    // legs sorted from priority order into time order
    fn order<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        // legs of our plan: (AGV number, floor, time the AGV reaches that floor)
        let mut legs: Vec<(usize, u8, f32)> = Vec::new();
        for (i, a) in PLANS.c().agvs.iter().enumerate() {
            let mut start = 0usize;
            for m in 1..a.route.len() {
                if PLANS.is_lift(&a.route[m - 1], &a.route[m]) {
                    start = m;
                    legs.push((i + 1, PLANS.nodes[&a.route[m]].floor, a.windows[m][0]));
                }
            }
            let _ = start;
        }
        legs.sort_by(|x, y| x.2.total_cmp(&y.2));
        let mut shown: Vec<(usize, u8, f32)> = legs.into_iter().take(8).collect();
        let by_time = shown.clone();
        shown.sort_by(|x, y| x.0.cmp(&y.0).then(x.2.total_cmp(&y.2)));
        let k = grow(f, 6.0);
        let mut cards = Vec::new();
        for (pi, leg) in shown.iter().enumerate() {
            let ti = by_time.iter().position(|l| l == leg).unwrap_or(pi);
            let y = 300.0 + (pi as f32 + (ti as f32 - pi as f32) * k) * 78.0;
            let s = 0.8 + pi as f32 * 0.08;
            cards.push(fframes::svgr!(<g opacity={ramp(f, s)} transform={Transform::translate(rise(f, s, 80.0), 0.0)}>
                <rect x="1000" y={y} width="760" height="62" rx="10" fill={PANEL} stroke={floor_col(leg.1)} stroke-opacity="0.6" />
                <text x="1030" y={y + 42.0} font-family={MONO} font-weight="700" font-size="30" fill={INK}>{format!("V{}", leg.0)}</text>
                <text x="1150" y={y + 42.0} font-family={SANS} font-weight="500" font-size="30" fill={floor_col(leg.1)}>{format!("leg on floor {}", leg.1)}</text>
                <text x="1730" y={y + 42.0} text-anchor="end" font-family={MONO} font-weight="500" font-size="28" fill={MUTED}>{format!("arrives {} s", fmt_int(leg.2))}</text>
            </g>));
        }
        let swap = ramp(f, 5.8);
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "07 · PLANNING IN TIME ORDER".into(), LEFT, 150.0, COL_OURS)}
            {line(f, 0.5, "We cut each route at the lifts into legs.".into(), LEFT, 340.0, 46.0, 600, INK)}
            {line(f, 1.2, "One leg = one visit to one floor.".into(), LEFT, 405.0, 40.0, 500, MUTED)}
            <g clip-path="url(#head)">
                <text x="1000" y={270.0 - 40.0 * swap} font-family={MONO} font-weight="700" font-size="28" letter-spacing="2" fill={COL_A} opacity={1.0 - swap}>"PRIORITY ORDER: V1 FIRST"</text>
                <text x="1000" y={310.0 - 40.0 * swap} font-family={MONO} font-weight="700" font-size="28" letter-spacing="2" fill={COL_OURS} opacity={swap}>"TIME ORDER: EARLIEST ARRIVAL FIRST"</text>
            </g>
            {cards}
            {line(f, 8.0, "The planner always takes the leg".into(), LEFT, 600.0, 46.0, 600, INK)}
            {line(f, 8.3, "whose AGV reaches its floor first.".into(), LEFT, 662.0, 46.0, 600, COL_OURS)}
            {line(f, 10.5, "So high priority no longer means".into(), LEFT, 800.0, 40.0, 500, MUTED)}
            {line(f, 10.8, "first choice of every lift.".into(), LEFT, 852.0, 40.0, 500, MUTED)}
        </g>)
    }

    // central server and floor servers with travelling messages
    fn servers<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let cx = 960.0;
        let floors = [(1u8, 520.0), (2u8, 960.0), (3u8, 1400.0)];
        let mut out = Vec::new();
        for (i, (fl, x)) in floors.iter().enumerate() {
            let s = 1.2 + i as f32 * 0.25;
            let k = ramp(f, s);
            let len = 300.0;
            out.push(fframes::svgr!(<g opacity={k}>
                <line x1={cx} y1="430" x2={*x} y2="640" stroke={DIM} stroke-width="3" stroke-dasharray={len} stroke-dashoffset={len * (1.0 - k)} />
                <rect x={x - 170.0} y="640" width="340" height="150" rx="16" fill={PANEL} stroke={floor_col(*fl)} stroke-width="2" />
                <text x={*x} y="702" text-anchor="middle" font-family={SANS} font-weight="700" font-size="34" fill={INK}>{format!("Floor server {fl}")}</text>
                <text x={*x} y="748" text-anchor="middle" font-family={SANS} font-weight="500" font-size="26" fill={MUTED}>"time windows · GA3"</text>
            </g>));
            // a message every 1.3 s per floor: down (leg to plan) and up (planned windows)
            for m in 0..6 {
                let t0 = 3.0 + i as f32 * 0.4 + m as f32 * 1.3;
                let p = ((f.seconds() - t0) / 0.9).clamp(0.0, 1.0);
                if p <= 0.0 || p >= 1.0 {
                    continue;
                }
                let up = m % 2 == 1;
                let q = if up { 1.0 - p } else { p };
                let (mx, my) = (cx + (x - cx) * q, 430.0 + 210.0 * q);
                let col = if up { COL_OURS } else { INK };
                out.push(fframes::svgr!(<circle cx={mx} cy={my} r="9" fill={col} opacity={(p * std::f32::consts::PI).sin().min(0.5) * 2.0} />));
            }
        }
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "08 · ONE CENTRAL SERVER, ONE SERVER PER FLOOR".into(), LEFT, 150.0, INK)}
            <g opacity={ramp(f, 0.6)} transform={Transform::translate(0.0, rise(f, 0.6, 40.0))}>
                <rect x={cx - 300.0} y="270" width="600" height="160" rx="18" fill={PANEL} stroke={COL_OURS} stroke-width="2.5" />
                <text x={cx} y="335" text-anchor="middle" font-family={SANS} font-weight="700" font-size="40" fill={INK}>"Central server"</text>
                <text x={cx} y="385" text-anchor="middle" font-family={SANS} font-weight="500" font-size="28" fill={MUTED}>"jobs · lift bookings · queue of legs"</text>
            </g>
            {out}
            {line(f, 8.5, "It gives exactly the same plans as one planner. Proved, and checked in 300 of 300 cases.".into(), LEFT, 930.0, 38.0, 500, INK)}
        </g>)
    }

    // the race: both Blender simulations stacked, with live progress
    fn race<'a>(&'a self, f: &Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        // race_a/c.mp4: 8 s of plan time per Blender frame at 25 fps = 200 s per second
        let t = (f.seconds() - 0.5).max(0.0) * 200.0;
        let bar = |cfg: &Config, y: f32, col: &'static str| {
            let k = cfg.deliveries.partition_point(|d| *d <= t) as f32 / cfg.deliveries.len() as f32;
            let done = t >= cfg.makespan;
            let glow = if done { 0.6 + 0.4 * (f.seconds() * 4.0).sin().abs() } else { 1.0 };
            fframes::svgr!(<g>
                <rect x="0" y={y} width="1920" height="6" fill="#000" fill-opacity="0.5" />
                <rect x="0" y={y} width={(1920.0 * k).max(0.5)} height="6" fill={col} opacity={glow} />
            </g>)
        };
        let a_done = ramp(f, PLANS.a().makespan / 200.0 + 0.5);
        let c_done = ramp(f, PLANS.c().makespan / 200.0 + 0.5);
        fframes::svgr!(<g>
            {clip_image(&self.clip, f, ctx, 0.0, 540.0)}
            {clip_image(&self.clip2, f, ctx, 540.0, 540.0)}
            {bar(PLANS.a(), 534.0, COL_A)}
            {bar(PLANS.c(), 1074.0, COL_OURS)}
            <g opacity={c_done} transform={Transform::translate(0.0, rise(f, PLANS.c().makespan / 200.0 + 0.5, 30.0))}>
                <rect x="1300" y="610" width="560" height="110" rx="16" fill={BG} fill-opacity="0.85" stroke={COL_OURS} stroke-width="2" />
                <text x="1330" y="660" font-family={SANS} font-weight="700" font-size="36" fill={COL_OURS}>"Our method: all 100 jobs done"</text>
                <text x="1330" y="702" font-family={MONO} font-weight="500" font-size="30" fill={INK}>{format!("after {} s", fmt_int(PLANS.c().makespan))}</text>
            </g>
            <g opacity={a_done}>
                <rect x="1300" y="70" width="560" height="110" rx="16" fill={BG} fill-opacity="0.85" stroke={COL_A} stroke-width="2" />
                <text x="1330" y="120" font-family={SANS} font-weight="700" font-size="36" fill={COL_A}>"Method A: all 100 jobs done"</text>
                <text x="1330" y="162" font-family={MONO} font-weight="500" font-size="30" fill={INK}>{format!("after {} s", fmt_int(PLANS.a().makespan))}</text>
            </g>
        </g>)
    }

    // Blender orbit over our plan, with the number of AGVs waiting in lobbies
    fn orbit<'a>(&'a self, f: &Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        // orbit.mp4: plan time 200 s at the first frame, 5 s of plan time per Blender frame at 25 fps
        let t = 200.0 + f.seconds() * 125.0;
        let c = PLANS.c();
        let lobby_wait = c.agvs.iter().filter(|a| {
            let (_, w) = position(a, t);
            w && t > start_wait(a) && t < back_at(a)
        }).count();
        let moving = c.agvs.iter().filter(|a| {
            let (_, w) = position(a, t);
            !w && t > start_wait(a) && t < back_at(a)
        }).count();
        fframes::svgr!(<g>
            {clip_image(&self.clip, f, ctx, 0.0, 1080.0)}
            <rect y="760" width="1920" height="320" fill="url(#fadeup)" />
            {kicker(f, 0.4, "09 · OUR PLAN, SEEN FROM ABOVE".into(), LEFT, 150.0, COL_OURS)}
            <g opacity={ramp(f, 1.0)}>
                <text x={LEFT} y="960" font-family={MONO} font-weight="700" font-size="88" fill="#2f8bff">{moving.to_string()}</text>
                <text x={LEFT} y="1010" font-family={SANS} font-weight="500" font-size="32" fill={MUTED}>"AGVs moving"</text>
                <text x={LEFT + 330.0} y="960" font-family={MONO} font-weight="700" font-size="88" fill={WAIT}>{lobby_wait.to_string()}</text>
                <text x={LEFT + 330.0} y="1010" font-family={SANS} font-weight="500" font-size="32" fill={MUTED}>"waiting, mostly in lobbies"</text>
                <text x="1760" y="1010" text-anchor="end" font-family={MONO} font-weight="500" font-size="32" fill={MUTED}>{format!("factory time {} s", fmt_int(t))}</text>
            </g>
        </g>)
    }

    // the whole schedule: staircase -> flat
    fn morph<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let (x, y0, w) = (300.0, 250.0, 1460.0);
        let tmax = 11_000.0;
        let mut rows = Vec::new();
        for (i, (a, c)) in PLANS.a().agvs.iter().zip(PLANS.c().agvs.iter()).enumerate() {
            let y = y0 + i as f32 * 30.0;
            let s = 2.5 + i as f32 * 0.12;
            let k = grow(f, s);
            rows.push(fframes::svgr!(<g>
                <text x={x - 20.0} y={y + 18.0} text-anchor="end" font-family={MONO} font-weight="500" font-size="20" fill={MUTED}>{format!("V{}", i + 1)}</text>
                {row(a, x, y, w, 22.0, tmax, f32::MAX, 0.9 - 0.75 * k)}
                {row(c, x, y, w, 22.0, tmax, back_at(c) * k, 1.0)}
            </g>));
        }
        let ma = PLANS.a().makespan / tmax * w + x;
        let mc = PLANS.c().makespan / tmax * w + x;
        let less = 1.0 - PLANS.c().makespan / PLANS.a().makespan;
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "10 · THE SAME 100 JOBS, THE SAME ROUTES".into(), LEFT, 150.0, INK)}
            {rows}
            {axis(x, y0 + 600.0 + 6.0, w, tmax, 2000.0, 1.0)}
            <g opacity={ramp(f, 0.8)}>
                <rect x={ma - 1.0} y={y0 - 30.0} width="2" height="640" fill={COL_A} />
                <text x={ma - 10.0} y={y0 - 40.0} text-anchor="end" font-family={MONO} font-weight="700" font-size="30" fill={COL_A}>{format!("{} s", fmt_int(PLANS.a().makespan))}</text>
            </g>
            <g opacity={ramp(f, 5.5)}>
                <rect x={mc - 1.0} y={y0 - 30.0} width="2" height="640" fill={COL_OURS} />
                <text x={mc + 10.0} y={y0 - 40.0} font-family={MONO} font-weight="700" font-size="30" fill={COL_OURS}>{format!("{} s", fmt_int(PLANS.c().makespan))}</text>
            </g>
            {line(f, 7.0, format!("The last job is done {:.0}% sooner.", less * 100.0 * slow(f, 7.0)), LEFT, 1000.0, 56.0, 700, COL_OURS)}
        </g>)
    }

    // four layouts: makespan relative to method A
    fn layouts<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let (x, w) = (420.0, 1200.0);
        let mut out = Vec::new();
        for (i, (name, nodes, a, pbs, ours)) in LAYOUTS.iter().enumerate() {
            let y = 280.0 + i as f32 * 165.0;
            let s = 1.0 + i as f32 * 0.5;
            let vals = [(*a, COL_A), (*pbs, COL_PBS), (*ours, COL_OURS)];
            out.push(fframes::svgr!(<g opacity={ramp(f, s)}>
                <text x={x - 30.0} y={y + 40.0} text-anchor="end" font-family={MONO} font-weight="700" font-size="40" fill={INK}>{name.to_string()}</text>
                <text x={x - 30.0} y={y + 80.0} text-anchor="end" font-family={SANS} font-weight="500" font-size="26" fill={MUTED}>{format!("{nodes} nodes")}</text>
            </g>));
            for (j, (v, c)) in vals.iter().enumerate() {
                let k = grow(f, s + 0.15 + j as f32 * 0.12);
                let bw = (v / a * w * k).max(0.5);
                let by = y + j as f32 * 38.0;
                out.push(fframes::svgr!(<g>
                    <rect x={x} y={by} width={bw} height="30" rx="4" fill={*c} />
                    <text x={x + bw + 14.0} y={by + 25.0} font-family={MONO} font-weight="500" font-size="24" fill={INK} opacity={k}>{format!("{} s", fmt_int(*v))}</text>
                </g>));
            }
            let save = 1.0 - ours / pbs;
            out.push(fframes::svgr!(<g opacity={ramp(f, s + 1.2)}>
                <text x="1760" y={y + 104.0} text-anchor="end" font-family={MONO} font-weight="700" font-size="34" fill={COL_OURS}>{format!("-{:.0}% vs PBS+L", save * 100.0)}</text>
            </g>));
        }
        let key = [(COL_A, "method of Guo et al."), (COL_PBS, "PBS with lobbies (strongest baseline)"), (COL_OURS, "our method")];
        let mut keys = Vec::new();
        let mut kx = LEFT;
        for (c, t) in key {
            keys.push(fframes::svgr!(<g>
                <rect x={kx} y="224" width="20" height="20" rx="4" fill={c} />
                <text x={kx + 30.0} y="242" font-family={SANS} font-weight="500" font-size="26" fill={MUTED}>{t}</text>
            </g>));
            kx += 60.0 + t.len() as f32 * 13.5;
        }
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "11 · FOUR FACTORIES, 20 JOB SETS EACH (HEAVY LOAD)".into(), LEFT, 150.0, INK)}
            <g opacity={ramp(f, 0.5)}>{keys}</g>
            {out}
            {line(f, 5.0, "Our method finished earlier than PBS with lobbies in all 160 test cases: 13-24%.".into(), LEFT, 1010.0, 38.0, 600, INK)}
        </g>)
    }

    // planning time, log scale
    fn speed<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let (x, y, w, h) = (360.0, 260.0, 1200.0, 560.0);
        let ly = |v: f32| y + h - (v.log10() + 2.0) / 4.0 * h; // 0.01 .. 100 s
        let lx = |n: f32| x + (n.log2() - 10f32.log2()) / (80f32.log2() - 10f32.log2()) * w;
        let path = |vals: &[f32; 4]| -> (String, f32) {
            let pts: Vec<(f32, f32)> = FLEET.iter().zip(vals.iter()).map(|(n, v)| (lx(*n), ly(*v))).collect();
            let d = pts.iter().enumerate().map(|(i, p)| format!("{}{} {} ", if i == 0 { "M" } else { "L" }, p.0, p.1)).collect();
            let len = pts.windows(2).map(|q| ((q[1].0 - q[0].0).powi(2) + (q[1].1 - q[0].1).powi(2)).sqrt()).sum();
            (d, len)
        };
        let (dp, lp) = path(&TIME_PBS);
        let (dc, lc) = path(&TIME_OURS);
        let kp = slow(f, 1.2);
        let kc = slow(f, 2.4);
        let mut grid = Vec::new();
        for (v, l) in [(0.01, "0.01 s"), (0.1, "0.1 s"), (1.0, "1 s"), (10.0, "10 s"), (100.0, "100 s")] {
            grid.push(fframes::svgr!(<g>
                <rect x={x} y={ly(v)} width={w} height="1" fill={DIM} />
                <text x={x - 16.0} y={ly(v) + 8.0} text-anchor="end" font-family={MONO} font-weight="500" font-size="22" fill={MUTED}>{l}</text>
            </g>));
        }
        for n in FLEET {
            grid.push(fframes::svgr!(<text x={lx(n)} y={y + h + 40.0} text-anchor="middle" font-family={MONO} font-weight="500" font-size="24" fill={MUTED}>{format!("{n:.0} AGVs")}</text>));
        }
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "12 · PLANNING TIME".into(), LEFT, 150.0, INK)}
            <g opacity={ramp(f, 0.5)}>{grid}</g>
            <rect x={x} y={ly(60.0)} width={w} height="2" fill={COL_PBS} opacity={0.5 * ramp(f, 1.0)} />
            <text x={x + w} y={ly(60.0) - 12.0} text-anchor="end" font-family={SANS} font-weight="500" font-size="24" fill={COL_PBS} opacity={ramp(f, 1.0)}>"60 s limit"</text>
            <path d={dp} fill="none" stroke={COL_PBS} stroke-width="5" stroke-dasharray={lp} stroke-dashoffset={lp * (1.0 - kp)} />
            <path d={dc} fill="none" stroke={COL_OURS} stroke-width="5" stroke-dasharray={lc} stroke-dashoffset={lc * (1.0 - kc)} />
            <text x={x + 20.0} y={ly(60.0) - 14.0} font-family={SANS} font-weight="600" font-size="28" fill={COL_PBS} opacity={ramp(f, 3.2)}>"PBS: no solution within 60 s at 80 AGVs"</text>
            <text x={lx(80.0) - 10.0} y={ly(0.57) - 26.0} text-anchor="end" font-family={SANS} font-weight="600" font-size="28" fill={COL_OURS} opacity={ramp(f, 4.2)}>"ours: 0.57 s at 80 AGVs"</text>
            {line(f, 5.5, "Our planner always finds a plan, and stays below one second.".into(), LEFT, 1000.0, 40.0, 600, INK)}
        </g>)
    }

    // fairness: Gini of the waiting time per AGV
    fn fair<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let cols = [COL_A, "#9aa3b5", COL_PBS, COL_OURS];
        let names = ["Guo et al.", "lobbies, priority order", "PBS with lobbies", "our method"];
        let (x0, base, hmax) = (300.0, 820.0, 520.0);
        let mut out = Vec::new();
        for (i, (l, vals)) in GINI.iter().enumerate() {
            let gx = x0 + i as f32 * 360.0;
            for (j, v) in vals.iter().enumerate() {
                let s = 1.0 + i as f32 * 0.3 + j as f32 * 0.08;
                let k = grow(f, s);
                let bh = (v / 0.5 * hmax * k).max(0.5);
                let bx = gx + j as f32 * 64.0;
                out.push(fframes::svgr!(<rect x={bx} y={base - bh} width="52" height={bh} rx="4" fill={cols[j]} />));
                if j == 3 {
                    out.push(fframes::svgr!(<text x={bx + 26.0} y={base - bh - 16.0} text-anchor="middle" font-family={MONO} font-weight="700" font-size="26" fill={COL_OURS} opacity={k}>{format!("{v:.2}")}</text>));
                }
            }
            out.push(fframes::svgr!(<text x={gx + 120.0} y={base + 46.0} text-anchor="middle" font-family={MONO} font-weight="700" font-size="32" fill={INK}>{l.to_string()}</text>));
        }
        let mut keys = Vec::new();
        let mut kx = LEFT;
        for (c, t) in cols.iter().zip(names.iter()) {
            keys.push(fframes::svgr!(<g>
                <rect x={kx} y="224" width="20" height="20" rx="4" fill={*c} />
                <text x={kx + 30.0} y="242" font-family={SANS} font-weight="500" font-size="26" fill={MUTED}>{t.to_string()}</text>
            </g>));
            kx += 64.0 + t.len() as f32 * 13.5;
        }
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "13 · WHO WAITS? GINI OF WAITING TIME PER AGV (0 = EQUAL)".into(), LEFT, 150.0, INK)}
            <g opacity={ramp(f, 0.5)}>{keys}</g>
            <rect x={x0 - 20.0} y={base} width="1440" height="2" fill={MUTED} />
            {out}
            {line(f, 4.5, "With priority order, low-priority AGVs do almost all the waiting.".into(), LEFT, 964.0, 38.0, 500, MUTED)}
            {line(f, 5.4, "Time order shares it out.".into(), LEFT, 1020.0, 40.0, 600, COL_OURS)}
        </g>)
    }

    // the guarantee
    fn proof<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let k = slow(f, 2.2);
        let len = 190.0;
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "14 · PROVED IN THE REPORT".into(), LEFT, 150.0, INK)}
            <path d="M200 520 L270 590 L400 430" fill="none" stroke={SERVICE} stroke-width="16" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray={len} stroke-dashoffset={len * (1.0 - k)} />
            {line(f, 0.8, "The planner always returns a schedule without conflicts:".into(), 480.0, 470.0, 46.0, 600, INK)}
            {line(f, 1.4, "for any lobby size, any planning order and any priority order,".into(), 480.0, 535.0, 40.0, 500, MUTED)}
            {line(f, 1.9, "in polynomial time.".into(), 480.0, 595.0, 40.0, 500, MUTED)}
            {line(f, 4.0, "An independent checker tested every plan in every experiment.".into(), 480.0, 760.0, 36.0, 500, INK)}
        </g>)
    }

    // honest limits
    fn limits<'a>(&'a self, f: &Frame) -> Svgr<'a> {
        let items = [
            "The routes come from Algorithm 1 and are not changed.",
            "Travel times are fixed; delays would need new planning.",
            "With one place per lobby, priority order is still better.",
        ];
        let rows: Vec<Svgr> = items.iter().enumerate().map(|(i, t)| line(f, 0.7 + i as f32 * 0.5, t.to_string(), LEFT, 420.0 + i as f32 * 110.0, 46.0, 500, INK)).collect();
        fframes::svgr!(<g>
            {backdrop(f)}
            {kicker(f, 0.2, "15 · WHAT IT DOES NOT DO YET".into(), LEFT, 150.0, MUTED)}
            {rows}
        </g>)
    }

    // credits
    fn end<'a>(&'a self, f: &mut Frame, ctx: &FFramesContext<'a, '_>) -> Svgr<'a> {
        let w = words(f, ctx, 0.3, "Thank you.", LEFT, 380.0, 140, INK);
        fframes::svgr!(<g>
            {backdrop(f)}
            {w}
            {line(f, 1.0, "Soma Datta · Pudi Kireeti".into(), LEFT, 520.0, 48.0, 600, INK)}
            {line(f, 1.2, "International Institute of Information Technology Bangalore".into(), LEFT, 580.0, 36.0, 500, MUTED)}
            {line(f, 2.0, "Code, report, paper, slides and manual:".into(), LEFT, 740.0, 36.0, 500, MUTED)}
            {line(f, 2.2, "github.com/Soma1111111/agv-multifloor-planning".into(), LEFT, 800.0, 44.0, 600, COL_OURS)}
            {line(f, 3.0, "Planner in Python · 3D in Blender · film in fframes".into(), LEFT, 960.0, 32.0, 500, MUTED)}
        </g>)
    }
}

// --------------------------------------------------------------------------------------- video
pub struct DemoFilmVideo<'a> {
    pub media: &'a DemoFilmMedia,
    parts: Vec<Part>,
}

impl std::fmt::Debug for DemoFilmVideo<'_> {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("DemoFilmVideo").finish()
    }
}

impl<'a> DemoFilmVideo<'a> {
    pub fn new(media: &'a DemoFilmMedia) -> Self {
        LazyLock::force(&PLANS);
        let mut race = Part::new(Id::Race, 55.2).with("race_a.mp4"); // race_*.mp4: 1394 frames = 55.76 s
        race.clip2 = Some(Clip::new("race_c.mp4", 0.0..));
        let parts = vec![
            Part::new(Id::Cold, 12.0).with("parking.mp4"),
            Part::new(Id::Title, 8.0),
            Part::new(Id::Tour, 6.5).with("tour.mp4"), // tour.mp4: 175 frames at 25 fps = 7.0 s
            Part::new(Id::Plan, 13.0),
            Part::new(Id::Jobs, 14.0),
            Part::new(Id::Staircase, 19.0),
            Part::new(Id::Shift, 15.0),
            Part::new(Id::Lobby, 14.0),
            Part::new(Id::Order, 16.0),
            Part::new(Id::Servers, 13.0),
            race,
            Part::new(Id::Orbit, 16.3).with("orbit.mp4"), // orbit.mp4: 420 frames = 16.8 s
            Part::new(Id::Morph, 13.0),
            Part::new(Id::Layouts, 15.0),
            Part::new(Id::Speed, 12.0),
            Part::new(Id::Fair, 12.0),
            Part::new(Id::Proof, 10.0),
            Part::new(Id::Limits, 8.0),
            Part::new(Id::End, 10.0),
        ];
        DemoFilmVideo { media, parts }
    }
}

impl Video for DemoFilmVideo<'_> {
    const FPS: usize = 30;
    const WIDTH: usize = WIDTH;
    const HEIGHT: usize = HEIGHT;
    const BACKGROUND_COLOR: Color = Color::BLACK;

    fn duration(&self) -> Duration<'_> {
        Duration::Auto
    }

    fn audio(&self) -> AudioMap<'_> {
        AudioMap::none() // silent by choice
    }

    fn define_scenes(&self) -> Scenes<'_> {
        Scenes::from(self.parts.iter().map(|p| p as &dyn Scene).collect::<Vec<_>>())
    }

    fn render_frame<'b>(&'b self, frame: Frame, ctx: &FFramesContext<'b, '_>) -> Svgr<'b> {
        fframes::svgr!(
            <svg xmlns="http://www.w3.org/2000/svg" width={WIDTH} height={HEIGHT} viewBox="0 0 1920 1080">
                <defs>
                    <radialGradient id="vignette" cx="50%" cy="45%" r="75%">
                        <stop offset="55%" stop-color="#000" stop-opacity="0" />
                        <stop offset="100%" stop-color="#000" stop-opacity="0.75" />
                    </radialGradient>
                    <linearGradient id="fadeup" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stop-color="#0a0e17" stop-opacity="0" />
                        <stop offset="100%" stop-color="#0a0e17" stop-opacity="0.95" />
                    </linearGradient>
                    <clipPath id="head"><rect x="990" y="236" width="800" height="44" /></clipPath>
                    <clipPath id="chart"><rect x="160" y="0" width="1600" height="1080" /></clipPath>
                    <pattern id="hatch" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                        <rect width="14" height="14" fill="#ff8a3d" fill-opacity="0.18" />
                        <rect width="5" height="14" fill="#ff8a3d" fill-opacity="0.55" />
                    </pattern>
                </defs>
                <rect width="1920" height="1080" fill={BG} />
                {ctx.render_scenes(&frame)}
            </svg>
        )
    }
}
