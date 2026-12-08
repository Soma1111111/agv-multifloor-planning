"""
agv_baselines.py - standard MAPF baselines on the SAME model (routes, lift car, track rule, checker)
====================================================================================================
Both baselines keep the routes of Algorithm 1 (fixed node sequences) and only decide WHEN each AGV is where.
(The original SIPP / PBS also search over paths; here the path is given, which is the setting of the paper.)

P-SIPP  prioritized planning with safe-interval path planning (Phillips & Likhachev 2011).
        AGVs V_1, V_2, ... are planned in turn; every AGV gets the EARLIEST timing of its route that avoids
        the higher-priority AGVs, and it may wait at ANY node (an AGV waiting at a node blocks it: capacity 1,
        pi unlimited).  Lifts: the lift car model of agv_lift_planner.  Complete for fixed routes: every
        obstacle ends, and pi (start and end) has unlimited capacity.

PBS     priority-based search (Ma, Harabor, Stuckey, Li, Koenig, AAAI 2019), depth-first, with P-SIPP's
        low level.  It starts with every AGV planned alone, picks the earliest conflict between two AGVs and
        branches on which of the two gets priority; the lower one and everything below it is re-planned.
        Objective: sum of the times the AGVs are back at pi.  Stopped after `node_limit` expansions or
        `time_limit` seconds (then reported as a failure).
"""
from __future__ import annotations

import bisect
import time
from collections import defaultdict

from agv_core import EPS, INF, Plan, algorithm_1
from agv_lift_planner import OLD_LIFTS, Planner, verify_lift


# ------------------------------------------------------------------------------------------- low level
def _safe_intervals(bad):
    """Closed gaps between the (open) bad intervals; a window [x, y] is conflict-free iff it lies in one."""
    if bad is None:
        return [(-INF, INF)]
    merged = []
    for a, b in sorted(bad):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out, lo = [], -INF
    for a, b in merged:
        if a >= lo - EPS:
            out.append((lo, a))
        lo = max(lo, b)
    out.append((lo, INF))
    return out


def _earliest_departure(t, d, obst):
    """Earliest t' >= t such that the edge window [t', t' + d] avoids every (open) obstacle interval."""
    moved = True
    while moved:
        moved = False
        for a, b in obst:
            if t < b - EPS and t + d > a + EPS:
                t, moved = b, True
    return t


def sipp(pl: Planner, agv, R, dwell):
    """Earliest-arrival timing of the fixed route R (waiting allowed at every node).  Returns P or None."""
    L = pl.L
    M = len(R)
    ivs = [_safe_intervals(pl.node_obst(n, agv)) for n in R]
    best = [dict() for _ in range(M)]                # interval index -> (arrival, prev interval, departure)
    j0 = next(j for j, (s, e) in enumerate(ivs[0]) if s <= EPS and e >= dwell[0])
    best[0][j0] = (0.0, None, None)
    for m in range(M - 1):
        d = L.delta_edge(R[m], R[m + 1])
        eo = pl.edge_obst(R[m], R[m + 1], agv)
        starts = [s for s, _ in ivs[m + 1]]
        for j, (arr, _, _) in sorted(best[m].items(), key=lambda x: x[1][0]):
            lo, hi = arr + dwell[m], ivs[m][j][1]
            if lo > hi + EPS:
                continue
            first = max(0, bisect.bisect_right(starts, lo + d) - 1)
            for j2 in range(first, len(ivs[m + 1])):
                s2, e2 = ivs[m + 1][j2]
                if s2 - d > hi + EPS:
                    break
                a_lo, a_hi = max(lo, s2 - d), min(hi, e2 - dwell[m + 1] - d)
                if a_lo > a_hi + EPS:
                    continue
                t = _earliest_departure(a_lo, d, eo)
                if t > a_hi + EPS:
                    continue
                if j2 not in best[m + 1] or t + d < best[m + 1][j2][0] - EPS:
                    best[m + 1][j2] = (t + d, j, t)
    if not best[-1]:
        return None
    j = min(best[-1], key=lambda x: best[-1][x][0])
    P = [None] * M
    dep_next = None
    for m in range(M - 1, -1, -1):
        arr, jp, dep_in = best[m][j]
        P[m] = [arr, arr + dwell[m] if dep_next is None else dep_next]
        dep_next, j = dep_in, jp
    return P


def _store_planner(L, prm, lift, plans, unlimited):
    """Waiting allowed at every node; capacity 1 except the nodes in `unlimited` (pi, and the lobbies in the
    '+L' variants)."""
    pl = Planner(L, prm, buffers=set(L.G.nodes), lobby_cap=1, lift=lift, bay="serial")
    pl.cap = lambda n: INF if n in unlimited else 1
    for aid, (R, P) in plans.items():
        pl.S.add(aid, R, P)
    return pl


def _result(L, jobs, agvs, prm, lift, estimate, P, extra, unlimited):
    plans = {a.i: Plan(a.i, list(a.R), P[a.i], list(a.dwell), list(a.events)) for a in agvs}
    viol = verify_lift(L, plans, agvs, jobs, prm, set(L.G.nodes), 1, lift, False, "serial", unlimited)
    return dict(estimate=estimate, plans=plans, calls=[], violations=viol, **extra)


# ----------------------------------------------------------------------------------------------- P-SIPP
def _unlimited(L, lobbies):
    return {L.pi} | (set(L.lobbies) if lobbies else set())


def run_psipp(L, jobs, agvs, prm, log, lift=OLD_LIFTS, lobbies=False, reprioritize=None):
    """lobbies=True ('P-SIPP+L'): the lift lobbies are unlimited waiting bays, as in configs B/D with k = inf.
    reprioritize(agvs, estimate): called after Algorithm 1 to set a.priority (routes stay the same)."""
    estimate = algorithm_1(L, jobs, agvs, prm, log)
    if reprioritize:
        reprioritize(agvs, estimate)
    X = _unlimited(L, lobbies)
    pl = _store_planner(L, prm, lift, {}, X)
    P = {}
    for a in sorted(agvs, key=lambda x: x.priority):
        P[a.i] = sipp(pl, a.i, a.R, a.dwell)
        assert P[a.i] is not None, "SIPP found no timing (cannot happen for fixed routes ending at pi)"
        pl.S.add(a.i, a.R, P[a.i])
    return _result(L, jobs, agvs, prm, lift, estimate, P, {}, X)


# -------------------------------------------------------------------------------------------------- PBS
def first_conflict(L, prm, lift, routes, P, unlimited):
    """Earliest pair of AGVs whose windows conflict under the planner's rules (nodes: gap < delta, pi exempt;
    floor tracks: track rule; lifts: car model), or None.  Returns (time, agv_a, agv_b)."""
    d, E = prm.delta, lift.empty
    best = None
    node_w, edge_w = defaultdict(list), defaultdict(list)
    for aid, R in routes.items():
        for m, n in enumerate(R):
            if n not in unlimited:
                node_w[n].append((P[aid][m][0], P[aid][m][1], aid))
            if m:
                edge_w[frozenset((R[m - 1], n))].append((P[aid][m - 1][1], P[aid][m][0], aid, (R[m - 1], n)))

    def found(t, x, y):
        nonlocal best
        if best is None or t < best[0]:
            best = (t, x, y)

    for ws in node_w.values():                       # sorted by start: conflict iff next start < end + delta
        ws.sort()
        for i in range(len(ws)):
            for j in range(i + 1, len(ws)):
                if ws[j][0] >= ws[i][1] + d - EPS:
                    break
                if ws[i][2] != ws[j][2]:
                    found(ws[j][0], ws[i][2], ws[j][2])
                    break
    for key, ws in edge_w.items():
        lift_e = L.is_lift(*tuple(key))
        ws.sort()
        for i in range(len(ws)):
            a1, b1, x, dir1 = ws[i]
            for j in range(i + 1, len(ws)):
                a2, b2, y, dir2 = ws[j]
                if a2 >= b1 + d + (E if lift_e else 0.0) - EPS:
                    break
                if x == y or (not lift_e and prm.track_rule == "reverse" and dir1 == dir2):
                    continue
                pad = d + (E if lift_e and dir1 == dir2 else 0.0)
                if a2 < b1 + pad - EPS:
                    found(a2, x, y)
                    break
    return best


def run_pbs(L, jobs, agvs, prm, log, lift=OLD_LIFTS, node_limit=2000, time_limit=60.0, lobbies=False):
    estimate = algorithm_1(L, jobs, agvs, prm, log)
    X = _unlimited(L, lobbies)
    tic = time.perf_counter()
    routes = {a.i: a.R for a in agvs}
    dwell = {a.i: a.dwell for a in agvs}
    ids = [a.i for a in sorted(agvs, key=lambda x: x.priority)]

    def plan_one(aid, higher, P):
        pl = _store_planner(L, prm, lift, {h: (routes[h], P[h]) for h in higher}, X)
        return sipp(pl, aid, routes[aid], dwell[aid])

    def ancestors(prio, x):
        out, stack = set(), [x]
        while stack:
            y = stack.pop()
            for h, lo in prio:
                if lo == y and h not in out:
                    out.add(h)
                    stack.append(h)
        return out

    def replan(prio, P, root):
        """Re-plan `root` and every AGV below it, in topological order (ties: original priority)."""
        below = {root}
        changed = True
        while changed:
            changed = False
            for h, lo in prio:
                if h in below and lo not in below:
                    below.add(lo)
                    changed = True
        order, done = [], set()
        while len(order) < len(below):
            for x in ids:
                if x in below and x not in done and all(h not in below or h in done for h in ancestors(prio, x)):
                    order.append(x)
                    done.add(x)
                    break
        P = dict(P)
        for x in order:
            new = plan_one(x, ancestors(prio, x), P)
            if new is None:
                return None
            P[x] = new
        return P

    cost = lambda P: sum(P[x][-1][1] for x in ids)
    root = {x: plan_one(x, set(), {}) for x in ids}
    stack, expanded, result = [(frozenset(), root)], 0, None
    while stack:
        if expanded >= node_limit or time.perf_counter() - tic > time_limit:
            break
        prio, P = stack.pop()
        expanded += 1
        c = first_conflict(L, prm, lift, routes, P, X)
        if c is None:
            result = P
            break
        _, x, y = c
        children = []
        for hi, lo in ((x, y), (y, x)):
            if lo in ancestors(prio, hi) or hi == lo:
                continue
            nprio = prio | {(hi, lo)}
            NP = replan(nprio, P, lo)
            if NP is not None:
                children.append((cost(NP), nprio, NP))
        for _, nprio, NP in sorted(children, key=lambda z: -z[0]):      # best child on top (depth first)
            stack.append((nprio, NP))
    extra = dict(pbs_expanded=expanded, pbs_time=time.perf_counter() - tic, pbs_solved=result is not None)
    if result is None:
        return dict(estimate=estimate, plans=None, calls=[], violations=["PBS: no solution within limits"], **extra)
    return _result(L, jobs, agvs, prm, lift, estimate, result, extra, X)
