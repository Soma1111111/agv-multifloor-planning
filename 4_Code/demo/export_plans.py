"""
export_plans.py - export the planned schedules of one job set to JSON, for the Blender demo
=========================================================================================
Runs the planner of agv_code (layout L1, 100 jobs, 20 AGVs, heavy load, lift car model) twice on the same
jobs:  A = method of Guo et al. (wait only at the parking station, priority order) and
       C = our method (lift lobbies, legs in time order; C and D give the same plans).
Every plan is checked by verify_lift() before it is written.

3D positions: the floors of L1 are drawn independently, so the two ends of a lift do not have the same (x, y).
For the picture only, each floor gets a similarity transform (rotation, scale, shift) that puts both lobbies of
each lift exactly above each other. Times are not changed.

Run:  python export_plans.py [--seed 7]      -> plans_seed7.json
"""
import argparse
import cmath
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "agv_code"))

from agv_core import AGV, INF, Log, Params, final_job_times, metrics      # noqa: E402
from agv_experiments_layouts import LIFT, layout                          # noqa: E402
from agv_lift_planner import run_lift_planner                             # noqa: E402
from agv_multifloor_demo import make_jobs                                 # noqa: E402

FLOOR_HEIGHT = 16.0


def floor_transforms(L):
    """Similarity transform z -> a*z + b (complex numbers) per floor, so that lifts are vertical."""
    G = L.G
    lifts = [(u, v) if G.nodes[u]["floor"] < G.nodes[v]["floor"] else (v, u)
             for u, v in G.edges if L.is_lift(u, v)]
    pos = lambda n: complex(*G.nodes[n]["pos"])
    T = {1: (1 + 0j, 0j)}
    for f in sorted({G.nodes[n]["floor"] for n in G.nodes})[1:]:
        pair = [(lo, hi) for lo, hi in lifts if G.nodes[hi]["floor"] == f]
        assert len(pair) == 2, "need two lifts per pair of floors"
        a0, b0 = T[f - 1]
        (l1, h1), (l2, h2) = pair
        t1, t2 = a0 * pos(l1) + b0, a0 * pos(l2) + b0          # targets: the lower lobbies, transformed
        a = (t2 - t1) / (pos(h2) - pos(h1))
        T[f] = (a, t1 - a * pos(h1))
    return T


def run(meth, seed):
    prm = Params(eta=16.0, eta_p=16.0, delta=10.0, lam=1.0, track_rule="reverse")
    L = layout(None)
    jobs = make_jobs(L, prm, 100, seed, 600)
    agvs = [AGV(f"AGV-{i:02d}", i) for i in range(1, 21)]
    buf = {L.pi} | (set() if meth == "A" else L.lobbies)
    L.exempt = buf
    r = run_lift_planner(L, jobs, agvs, prm, Log(), buf, "priority" if meth == "A" else "time", INF, LIFT)
    assert not r["violations"], r["violations"][:3]
    m = metrics(L, r["plans"], agvs, jobs, r["estimate"], r["calls"], prm)
    fin = final_job_times(r["plans"], agvs, prm)
    out = dict(makespan=m["makespan_last_delivery"], fleet_back=m["fleet_back_at_parking"],
               tardiness=m["tardiness_final"], deliveries=sorted(v["delivery_done"] for v in fin.values()),
               assign={jid: e["agv"] for jid, e in r["estimate"].items()}, agvs=[])
    for a in agvs:
        p = r["plans"][a.i]
        kinds = {}
        for idx, kind, _ in p.events:
            kinds[idx] = kind
        out["agvs"].append(dict(id=a.i, R=p.R, P=[[float(x), float(y)] for x, y in p.P], dwell=list(p.dwell),
                                service={str(k): v for k, v in kinds.items()}))
    return L, jobs, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    L, jobs, A = run("A", a.seed)
    _, _, C = run("C", a.seed)
    T = floor_transforms(L)
    nodes = {}
    for n, d in L.G.nodes(data=True):
        f = d["floor"]
        z = T[f][0] * complex(*d["pos"]) + T[f][1]
        nodes[n] = dict(x=round(z.real, 3), y=round(z.imag, 3), z=(f - 1) * FLOOR_HEIGHT, floor=f,
                        lobby=bool(d.get("lobby")))
    edges = [dict(u=u, v=v, lift=L.is_lift(u, v)) for u, v in L.G.edges]
    stations = sorted({j.p for j in jobs} | {j.p_prime for j in jobs})
    job_list = [dict(id=j.j, p=j.p, t=j.t, q=j.p_prime, tq=j.t_prime, agv=A["assign"][j.j]) for j in jobs]
    data = dict(seed=a.seed, pi=L.pi, floor_height=FLOOR_HEIGHT, nodes=nodes, edges=edges, stations=stations,
                jobs=job_list, configs={"A": A, "C": C})
    path = os.path.join(HERE, f"plans_seed{a.seed}.json")
    json.dump(data, open(path, "w"), indent=1)
    print(f"wrote {path}: A makespan {A['makespan']:.0f} s, C makespan {C['makespan']:.0f} s")


if __name__ == "__main__":
    main()
