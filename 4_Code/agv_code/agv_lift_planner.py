"""
agv_lift_planner.py - prioritized planning with FINITE lift lobbies and a LIFT CAR model
=========================================================================================
Generalizes agv_core (Algorithms 2/3) and agv_hybrid to two physical constraints a reviewer will ask for:

1. Finite lobbies.  A lobby n holds at most cap(n) = k AGVs at a time.  An AGV is "present" at a node from
   lt - delta/2 to rt + delta/2, so for k = 1 a lobby behaves exactly like an ordinary node (gap delta).
   pi has unlimited capacity (assumption 3 of the paper).

2. Lift car.  Every lift is ONE car with capacity 1.  A trip u -> v takes  ride + 2 * door  seconds (the lift
   edge length).  Two consecutive trips are at least delta apart, and if the car ends on the other floor it
   first has to move back empty, which takes `empty` seconds:
        next.start >= prev.end + delta (+ empty if prev ended at the other floor)
   With empty = 0 this is the old model (agv_core: a lift is a track that holds one AGV within delta).

Generalized Algorithm 3: sweep back from the conflict, as in the paper, but stop at the nearest WAITING POINT
(pi or a lobby) whose window can be extended by st* without exceeding its capacity.  A full lobby is passed like
an ordinary node (its window is shifted, not extended), and the sweep continues, in the worst case to pi.
pi has unlimited capacity, so the paper's feasibility argument still holds.

Planning order: legs (the part of a route on one floor) are taken from a queue
    order="priority" : all legs of V_1, then V_2, ...   (= Algorithm 2 of the paper, configs A and B)
    order="time"     : the leg whose AGV reaches its floor first                (config D; the hybrid C gives
                       the same plans - each floor server owns its floor's windows, the central server the lifts)
In time order a sweep may move windows of an EARLIER leg of the same AGV (a full lobby forces the AGV to wait
earlier, possibly on another floor).  In the hybrid this costs messages: `cross_floor_updates` counts them.
"""
from __future__ import annotations

import heapq
from collections import Counter, defaultdict
from dataclasses import dataclass

from agv_core import EPS, INF, Plan, algorithm_1, f
from agv_hybrid import split_legs


@dataclass
class LiftModel:
    ride: float = 40.0      # car travel time between the two floors (s)
    door: float = 5.0       # door open/close + boarding at each end (s)
    empty: float = 40.0     # empty repositioning trip (s); 0 = old model (no car position)

    @property
    def trip(self):
        return self.ride + 2 * self.door


OLD_LIFTS = LiftModel(ride=40.0, door=0.0, empty=0.0)     # agv_core / agv_hybrid model


# ----------------------------------------------------------------------------------------------- obstacles
def _bad_set(windows, k, delta):
    """Time intervals in which >= k OTHER AGVs are present (presence = window padded by delta/2), enlarged by
    delta/2 so that a NEW window [lt, rt] conflicts exactly when it overlaps one of them (use f(..., 0))."""
    h = delta / 2
    if k == 1:
        return [(a - delta, b + delta) for a, b, *_ in windows]
    ev = sorted([(a - h, 1) for a, b, *_ in windows] + [(b + h, -1) for a, b, *_ in windows], key=lambda e: (e[0], e[1]))
    out, c, start = [], 0, None
    for t, d in ev:
        c += d
        if c >= k and start is None:
            start = t
        elif c < k and start is not None:
            if t > start + EPS:
                out.append((start - h, t + h))
            start = None
    return out


def _hit(lt, rt, obst):
    for a, b in obst:
        if lt < b - EPS and rt > a + EPS:
            return True
    return False


class Store:
    """Fixed windows of all AGVs planned so far: W_n (nodes) and W'_e (directed edges)."""

    def __init__(self):
        self.W, self.Wp = defaultdict(list), defaultdict(list)

    def remove(self, agv, R):
        for n in set(R):
            self.W[n] = [w for w in self.W[n] if w[2] != agv]
        for e in set(zip(R, R[1:])):
            self.Wp[e] = [w for w in self.Wp[e] if w[2] != agv]

    def add(self, agv, R, P):
        for m, n in enumerate(R):
            self.W[n].append((P[m][0], P[m][1], agv))
            if m:
                self.Wp[(R[m - 1], n)].append((P[m - 1][1], P[m][0], agv))


class Planner:
    def __init__(self, L, prm, buffers, lobby_cap=INF, lift=OLD_LIFTS, admission=False, bay="side"):
        self.L, self.prm, self.d = L, prm, prm.delta
        self.bay = bay      # "side": k slots for WAITING AGVs beside the door, passing AGVs use the door lane
                            # "serial": the bay is on the path, passing AGVs also take a slot
        self.buffers = set(buffers)                     # waiting points: pi (+ lobbies)
        self.lobby_cap, self.lift = lobby_cap, lift
        self.admission = admission                      # no waiting in the ARRIVAL lobby (wait before boarding)
        self.S = Store()

    def cap(self, n):
        if n == self.L.pi:
            return INF
        return self.lobby_cap if n in self.buffers else 1

    def side_bay(self, n):
        return self.bay == "side" and n in self.buffers and n != self.L.pi

    def node_obst(self, n, agv, waiting=True):
        k = self.cap(n)
        if k == INF:
            return None
        if self.side_bay(n):                       # only waiting AGVs take a slot; passing ones use the lane
            if not waiting:
                return None
            return _bad_set([w for w in self.S.W[n] if w[2] != agv and w[1] - w[0] > EPS], k, self.d)
        return _bad_set([w for w in self.S.W[n] if w[2] != agv], k, self.d)

    def edge_obst(self, u, v, agv):
        L, d = self.L, self.d
        if L.is_lift(u, v):
            E = self.lift.empty
            same = [(a - E - d, b + E + d) for a, b, x in self.S.Wp[(u, v)] if x != agv]
            return same + [(a - d, b + d) for a, b, x in self.S.Wp[(v, u)] if x != agv]
        ws = self.S.Wp[(v, u)] + (self.S.Wp[(u, v)] if self.prm.track_rule == "both" else [])
        return [(a - d, b + d) for a, b, x in ws if x != agv]

    def can_extend(self, n, lt, rt, agv):
        if n not in self.buffers:
            return False
        ob = self.node_obst(n, agv, rt - lt > EPS)
        return ob is None or not _hit(lt, rt, ob)

    # ------------------------------------------------------------------------------- generalized Algorithm 3
    def algorithm_3(self, agv, R, P, p, t_free):
        st_star, passes, fallback = 0.0, 0, False
        for k in range(1, self.prm.k_max + 1):
            passes, mt_star, broke, m = k, INF, False, p
            while True:
                arrival = self.admission and m > 0 and self.L.is_lift(R[m - 1], R[m])
                if m < p and not arrival and self.can_extend(R[m], P[m][0], P[m][1] + st_star, agv):
                    q = m                                            # wait here
                    break
                ob = self.node_obst(R[m], agv, P[m][1] - P[m][0] > EPS)
                if ob is not None:                                   # node window n_m (shifted)
                    st, mt = f(P[m][0] + st_star, P[m][1] + st_star, ob, 0.0)
                    mt_star = min(st_star + mt, mt_star)
                    st_star += st
                    if st_star > mt_star + EPS:
                        broke = True
                        break
                assert m > 0, "route must start at pi"
                st, mt = f(P[m - 1][1] + st_star, P[m][0] + st_star, self.edge_obst(R[m - 1], R[m], agv), 0.0)
                mt_star = min(st_star + mt, mt_star)
                st_star += st
                if st_star > mt_star + EPS:
                    broke = True
                    break
                m -= 1
            if not broke:
                break
        else:                                                        # worst case of the paper: wait at pi
            q, fallback = 0, True                                    # (never reached: passes are finite)
            st_star = max(st_star, t_free + self.d + self.lift.empty - P[0][1])
        for m in range(q + 1, p + 1):
            P[m][0] += st_star
            P[m][1] += st_star
        P[q][1] += st_star
        return q, st_star, passes, fallback

    def conflict(self, agv, R, P, m):
        if m and _hit(P[m - 1][1], P[m][0], self.edge_obst(R[m - 1], R[m], agv)):
            return True
        ob = self.node_obst(R[m], agv, P[m][1] - P[m][0] > EPS)
        return ob is not None and _hit(P[m][0], P[m][1], ob)


def run_lift_planner(L, jobs, agvs, prm, log, buffers, order="priority", lobby_cap=INF, lift=OLD_LIFTS,
                     admission=False, bay="side", wip=None, stagger=0.0, reprioritize=None):
    """Algorithm 1 (unchanged) -> leg-by-leg generalized Algorithms 2/3.  Lift edges of L must have length
    lift.trip (see agv_layouts.build_three_floors(lift_lengths=...)).
    admission=True: lobby admission control - an AGV boards a lift only if it can drive on at the other end;
    a wait needed on the next floor is taken BEFORE boarding (departure lobby or earlier), so arriving AGVs
    never block the lift door.  In the hybrid the central server asks the next floor before booking the lift.
    Admission control at pi (central server decides when an AGV may leave parking; pi has unlimited capacity,
    so feasibility is kept):
      wip=W      : at most W AGVs away from pi at a time; the next one (by priority) leaves when one is home
      stagger=g  : AGV V_i does not leave pi before (i - 1) * g seconds
    reprioritize(agvs, estimate): called after Algorithm 1 to set a.priority (routes stay the same)"""
    for (u, v) in [(u, v) for u, v in L.G.edges if L.is_lift(u, v)]:
        assert abs(L.delta_edge(u, v) - lift.trip) < 1e-6, "lift edge length must equal lift.trip"
    estimate = algorithm_1(L, jobs, agvs, prm, log)
    if reprioritize:
        reprioritize(agvs, estimate)
    pl = Planner(L, prm, buffers, lobby_cap, lift, admission, bay)
    legs = {a.i: split_legs(L, a.R) for a in agvs}
    P = {a.i: [] for a in agvs}
    by_id = {a.i: a for a in agvs}
    heap, calls, t_free, cross, msgs = [], [], 0.0, 0, 0
    start = {a.i: (a.priority - 1) * stagger for a in agvs}           # earliest departure from pi

    def push_first(a):
        heapq.heappush(heap, ((a.priority, 0, start[a.i]) if order == "priority" else (start[a.i], a.priority, 0),
                              a.i, 0))

    ranked = sorted(agvs, key=lambda x: x.priority)
    waiting = ranked[wip:] if wip else []
    for a in (ranked[:wip] if wip else ranked):
        push_first(a)
    while heap:
        _, aid, k = heapq.heappop(heap)
        a = by_id[aid]
        R, dwell, Pa = a.R, a.dwell, P[aid]
        s, e = legs[aid][k]
        before = [list(w) for w in Pa]
        for m in range(s, e + 1):
            lt = 0.0 if m == 0 else Pa[m - 1][1] + L.delta_edge(R[m - 1], R[m])
            Pa.append([lt, lt + dwell[m]] if m else [0.0, max(dwell[0], start[aid])])   # wait at pi until released
            for _attempt in range(4):
                if not pl.conflict(aid, R, Pa, m):
                    break
                q, st_star, passes, fb = pl.algorithm_3(aid, R, Pa, m, t_free)
                calls.append(dict(agv=aid, m=m + 1, node=R[m], st_star=st_star, passes=passes, fallback=fb,
                                  stop=R[q], earlier_leg=q < s))      # earlier_leg: the AGV waits on a previous leg
            else:
                raise RuntimeError("generalized Algorithm 3 did not remove the conflict")
        floors_touched = {L.floor(R[m]) for m in range(len(before)) if before[m] != Pa[m]} - {L.floor(R[s])}
        cross += len(floors_touched)
        msgs += 2 + 2 * len(floors_touched)              # hybrid: plan leg + reply; update other floor + ack
        pl.S.remove(aid, R[:e + 1])
        pl.S.add(aid, R[:e + 1], Pa)
        t_free = max(t_free, Pa[-1][1])
        if k + 1 < len(legs[aid]):
            release = Pa[e][1] + L.delta_edge(R[e], R[e + 1])
            key = (a.priority, k + 1, release) if order == "priority" else (release, a.priority, k + 1)
            heapq.heappush(heap, (key, aid, k + 1))
        elif waiting:                                    # WIP limit: this AGV is home -> release the next one
            nxt = waiting.pop(0)
            start[nxt.i] = max(start[nxt.i], Pa[-1][0] + prm.delta)
            push_first(nxt)
    plans = {a.i: Plan(a.i, list(a.R), P[a.i], list(a.dwell), list(a.events)) for a in agvs}
    viol = verify_lift(L, plans, agvs, jobs, prm, buffers, lobby_cap, lift, admission, bay)
    return dict(estimate=estimate, plans=plans, calls=calls, violations=viol, messages=msgs,
                cross_floor_updates=cross, n_legs=sum(len(v) for v in legs.values()))


# ------------------------------------------------------------------------------------------ independent check
def verify_lift(L, plans, agvs, jobs, prm, buffers, lobby_cap, lift, admission=False, bay="side", unlimited=()):
    """Does NOT use f / Algorithm 3.  Checks: start/end at pi, no pause on edges, node windows = dwell except at
    waiting points, node capacity (1, k for lobbies, unlimited at pi), floor-track rule, lift car sequences."""
    bad, d, h = [], prm.delta, prm.delta / 2
    buffers = set(buffers)
    cap = lambda n: INF if n == L.pi or n in unlimited else (lobby_cap if n in buffers else 1)
    node_w, track_w, lift_w = defaultdict(list), defaultdict(list), defaultdict(list)
    for a in agvs:
        pl = plans[a.i]
        if pl.R[0] != L.pi or pl.R[-1] != L.pi or abs(pl.P[0][0]) > 1e-6:
            bad.append(f"{a.i}: must start at time 0 at pi and end at pi")
        for m, n in enumerate(pl.R):
            lt, rt = pl.P[m]
            if n not in buffers and abs((rt - lt) - pl.dwell[m]) > 1e-6:
                bad.append(f"{a.i}: waits at n{m + 1}={n}, which is not a waiting point")
            if admission and m and L.is_lift(pl.R[m - 1], n) and abs((rt - lt) - pl.dwell[m]) > 1e-6:
                bad.append(f"{a.i}: waits in arrival lobby {n} (admission control)")
            if rt - lt < pl.dwell[m] - 1e-6:
                bad.append(f"{a.i}: window at n{m + 1}={n} shorter than its dwell")
            node_w[n].append((lt, rt, a.i))
            if m:
                u = pl.R[m - 1]
                e0, e1 = pl.edge_window(m)
                if abs((e1 - e0) - L.delta_edge(u, n)) > 1e-6:
                    bad.append(f"{a.i}: pauses on edge {u}-{n}")
                (lift_w if L.is_lift(u, n) else track_w)[frozenset((u, n))].append((e0, e1, a.i, (u, n)))
    for n, ws in node_w.items():                       # capacity: distinct AGVs present at the same time
        k = cap(n)
        if k == INF:
            continue
        if bay == "side" and n in buffers:              # side bay: count waiting AGVs only
            ws = [w for w in ws if w[1] - w[0] > EPS]
        ev = sorted([(lt - h + 1e-6, 1, x) for lt, rt, x in ws] + [(rt + h, -1, x) for lt, rt, x in ws],  # 1e-6: rounding
                    key=lambda e: (e[0], e[1]))
        cnt = Counter()
        for t, dlt, x in ev:
            cnt[x] += dlt
            if dlt > 0 and sum(1 for v in cnt.values() if v > 0) > k:
                bad.append(f"node {n}: more than {k} AGV(s) at t={t + h:.1f}")
                break
    for key, ws in track_w.items():
        ws.sort()
        for i in range(len(ws)):
            for j in range(i + 1, len(ws)):
                if ws[j][0] >= ws[i][1] + d - EPS:
                    break
                if ws[i][2] == ws[j][2] or (prm.track_rule == "reverse" and ws[i][3] == ws[j][3]):
                    continue
                if ws[j][0] < ws[i][1] + d - EPS and ws[j][1] > ws[i][0] - d + EPS:
                    bad.append(f"track {sorted(key)}: {ws[i][2]} vs {ws[j][2]}")
    for key, ws in lift_w.items():                     # replay the car: one trip at a time, empty moves
        ws.sort()
        for prev, nxt in zip(ws, ws[1:]):
            need = prev[1] + d + (lift.empty if prev[3][1] != nxt[3][0] else 0.0)
            if nxt[0] < need - 1e-6:
                bad.append(f"lift {sorted(key)}: trip of {nxt[2]} at {nxt[0]:.1f} before car is ready ({need:.1f})")
    if sorted(j for a in agvs for j in a.jobs) != sorted(j.j for j in jobs):
        bad.append("some job is not served exactly once")
    return bad
