//! The planned schedules of one job set, read once from `4_Code/demo/plans_seed7.json`.
//!
//! The file is written by `4_Code/demo/export_plans.py`, which runs the planner of
//! `4_Code/agv_code` on layout L1 (100 jobs, 20 AGVs, heavy load, lift car model) twice:
//! "A" = method of Guo et al. (wait only at the parking station, priority order) and
//! "C" = our method (lift lobbies, legs in time order). Every plan was checked by
//! `verify_lift()` before it was written. Positions are the 3D positions used by Blender.
use serde::Deserialize;
use std::collections::HashMap;
use std::sync::LazyLock;

#[derive(Debug, Deserialize)]
pub struct Node {
    pub x: f32,
    pub y: f32,
    pub z: f32,
    pub floor: u8,
    pub lobby: bool,
}

#[derive(Debug, Deserialize)]
pub struct Edge {
    pub u: String,
    pub v: String,
    pub lift: bool,
}

#[derive(Debug, Deserialize)]
#[allow(dead_code)] // every field of the JSON is read, not all are drawn
pub struct Job {
    pub id: String,
    pub p: String,
    pub t: f32,
    pub q: String,
    pub tq: f32,
    pub agv: String,
}

#[derive(Debug, Deserialize)]
pub struct Agv {
    pub id: String,
    #[serde(rename = "R")]
    pub route: Vec<String>,
    #[serde(rename = "P")]
    pub windows: Vec<[f32; 2]>,
    pub dwell: Vec<f32>,
}

#[derive(Debug, Deserialize)]
#[allow(dead_code)]
pub struct Config {
    pub makespan: f32,
    pub fleet_back: f32,
    pub deliveries: Vec<f32>,
    pub agvs: Vec<Agv>,
}

#[derive(Debug, Deserialize)]
pub struct Plans {
    pub pi: String,
    pub nodes: HashMap<String, Node>,
    pub edges: Vec<Edge>,
    pub stations: Vec<String>,
    pub jobs: Vec<Job>,
    pub configs: HashMap<String, Config>,
}

impl Plans {
    pub fn a(&self) -> &Config {
        &self.configs["A"]
    }
    pub fn c(&self) -> &Config {
        &self.configs["C"]
    }
    pub fn is_lift(&self, u: &str, v: &str) -> bool {
        self.edges
            .iter()
            .any(|e| e.lift && ((e.u == u && e.v == v) || (e.u == v && e.v == u)))
    }
}

pub static PLANS: LazyLock<Plans> = LazyLock::new(|| {
    serde_json::from_str(include_str!("../../demo/plans_seed7.json")).unwrap_or_else(|e| {
        panic!("4_Code/demo/plans_seed7.json could not be read: {e}");
    })
});

/// What an AGV does in one part of its schedule.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Kind {
    Wait,
    Service,
    Move(u8),
    Lift,
}

#[derive(Debug, Clone, Copy)]
pub struct Segment {
    pub kind: Kind,
    pub t0: f32,
    pub t1: f32,
}

/// The schedule of one AGV as a list of segments: waiting (at the parking station or in a
/// lobby), loading/unloading, moving on a floor, riding a lift. Moves on the same floor that
/// follow each other are merged.
pub fn segments(agv: &Agv) -> Vec<Segment> {
    let p = &*PLANS;
    let mut out: Vec<Segment> = Vec::new();
    let mut push = |kind: Kind, t0: f32, t1: f32| {
        if t1 - t0 < 1e-3 {
            return;
        }
        if let Some(last) = out.last_mut() {
            if last.kind == kind && (last.t1 - t0).abs() < 1e-3 {
                last.t1 = t1;
                return;
            }
        }
        out.push(Segment { kind, t0, t1 });
    };
    for (m, n) in agv.route.iter().enumerate() {
        let [lt, rt] = agv.windows[m];
        let d = agv.dwell[m];
        if d > 0.0 {
            push(Kind::Service, lt, lt + d);
            push(Kind::Wait, lt + d, rt);
        } else {
            push(Kind::Wait, lt, rt);
        }
        if m + 1 < agv.route.len() {
            let next = &agv.route[m + 1];
            let t1 = agv.windows[m + 1][0];
            if p.is_lift(n, next) {
                push(Kind::Lift, rt, t1);
            } else {
                push(Kind::Move(p.nodes[n].floor), rt, t1);
            }
        }
    }
    out
}

/// Position (x, y, z) of an AGV at plan time `t`, and whether it is waiting there.
pub fn position(agv: &Agv, t: f32) -> ([f32; 3], bool) {
    let p = &*PLANS;
    let w = &agv.windows;
    let at = |m: usize| {
        let n = &p.nodes[&agv.route[m]];
        [n.x, n.y, n.z]
    };
    if t <= w[0][1] {
        return (at(0), true);
    }
    let last = w.len() - 1;
    if t >= w[last][0] {
        return (at(last), false);
    }
    // the last window that starts at or before t
    let m = w.partition_point(|win| win[0] <= t).saturating_sub(1);
    if t <= w[m][1] {
        let waiting = w[m][1] - w[m][0] > agv.dwell[m] + 1e-3;
        return (at(m), waiting);
    }
    let (a, b) = (at(m), at(m + 1));
    let s = ((t - w[m][1]) / (w[m + 1][0] - w[m][1]).max(1e-3)).clamp(0.0, 1.0);
    ([a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s, a[2] + (b[2] - a[2]) * s], false)
}

/// How long the AGV waits at the parking station before it leaves.
pub fn start_wait(agv: &Agv) -> f32 {
    agv.windows[0][1]
}

/// When the AGV is back at the parking station.
pub fn back_at(agv: &Agv) -> f32 {
    agv.windows[agv.windows.len() - 1][0]
}
