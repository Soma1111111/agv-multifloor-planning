"""
agv_layouts.py - factory layouts G = {N, E}

build_single_floor()  : the 3x3 grid of the original demo (parking station A)
build_three_floors()  : 3 floors x 9 nodes = 27 nodes, ONE parking station pi for the whole factory

Every undirected edge is a bidirectional track.  Edge attribute  length  (metres) / AGV speed
gives the non-stop travel time delta_nn'.  Inter-floor links ("lifts") are ordinary edges with
kind = 'lift' and their own, longer "special" length (LIFT_LENGTHS below).
"""
from __future__ import annotations

import math

import networkx as nx

from agv_core import Layout

# ------------------------------------------------------------------------------------------
# EDIT HERE: special distance (metres) of every inter-floor lift link
# ------------------------------------------------------------------------------------------
LIFT_LENGTHS = {
    ("1C", "2E"): 40.0,   # floor 1 <-> floor 2, lift a
    ("1I", "2G"): 40.0,   # floor 1 <-> floor 2, lift b
    ("2A", "3A"): 40.0,   # floor 2 <-> floor 3, lift a
    ("2C", "3F"): 40.0,   # floor 2 <-> floor 3, lift b
}
PARKING_THREE_FLOORS = "1A"
# hybrid architecture only: every lift end gets a lobby node "<landing>~" (a side bay that can hold
# several waiting AGVs, like pi) joined to its landing by a short track of LOBBY_LENGTH metres
LOBBY_LENGTH = 2.0


def build_single_floor() -> Layout:
    """Original demo graph. Horizontal edges 2, vertical edges 1 (time units), parking A."""
    pos = dict(zip("ABCDEFGHI", [(0, 2), (2, 2), (4, 2), (0, 1), (2, 1), (4, 1), (0, 0), (2, 0), (4, 0)]))
    G = nx.Graph()
    G.graph["floor_names"] = {1: "Factory floor (3x3 grid)"}
    for n, p in pos.items():
        G.add_node(n, pos=p, floor=1)
    for u, v in [("A", "B"), ("B", "C"), ("D", "E"), ("E", "F"), ("G", "H"), ("H", "I"),
                 ("A", "D"), ("D", "G"), ("B", "E"), ("E", "H"), ("C", "F"), ("F", "I")]:
        G.add_edge(u, v, length=math.dist(pos[u], pos[v]), kind="floor")
    return Layout(G, "A", speed=1.0)


def build_three_floors(speed: float = 1.0, lift_lengths=None, lobbies: bool = False) -> Layout:
    """lobbies=True inserts a lobby node at both ends of every lift: landing - lobby ~~lift~~ lobby - landing.
    The lobbies are ordinary nodes until they are added to Layout.exempt (see agv_compare.py)."""
    lift_lengths = lift_lengths or LIFT_LENGTHS
    G = nx.Graph()
    G.graph["floor_names"] = {1: "Floor 1 - 3x3 grid", 2: "Floor 2 - ring with hub", 3: "Floor 3 - comb with two loops"}

    def add(floor, names, coords, edges):
        for n, p in zip(names, coords):
            G.add_node(f"{floor}{n}", pos=p, floor=floor)
        for u, v in edges:
            a, b = f"{floor}{u}", f"{floor}{v}"
            G.add_edge(a, b, length=round(math.dist(G.nodes[a]["pos"], G.nodes[b]["pos"]), 3), kind="floor")

    # floor 1: 3x3 grid, spacing 15 m
    add(1, "ABCDEFGHI", [(x * 15, 30 - y * 15) for y in range(3) for x in range(3)],
        [("A", "B"), ("B", "C"), ("D", "E"), ("E", "F"), ("G", "H"), ("H", "I"),
         ("A", "D"), ("D", "G"), ("B", "E"), ("E", "H"), ("C", "F"), ("F", "I")])
    # floor 2: ring of 8 nodes (radius 20 m) + hub I, four spokes
    ring = [(20 * math.cos(math.radians(45 * k)), 20 * math.sin(math.radians(45 * k))) for k in range(8)]
    add(2, "ABCDEFGHI", ring + [(0, 0)],
        [("A", "B"), ("B", "C"), ("C", "D"), ("D", "E"), ("E", "F"), ("F", "G"), ("G", "H"), ("H", "A"),
         ("I", "A"), ("I", "C"), ("I", "E"), ("I", "G")])
    # floor 3: spine A-E with four branches F,H (above) G,I (below) and two connectors F-H, G-I
    add(3, "ABCDEFGHI", [(0, 0), (15, 0), (30, 0), (45, 0), (60, 0), (15, 15), (30, -15), (45, 15), (60, -15)],
        [("A", "B"), ("B", "C"), ("C", "D"), ("D", "E"), ("B", "F"), ("D", "H"), ("F", "H"),
         ("C", "G"), ("E", "I"), ("G", "I")])
    # lifts = special inter-floor distances
    for (u, v), length in lift_lengths.items():
        if lobbies:
            for n in (u, v):
                b = f"{n}~"
                if b not in G:
                    x, y = G.nodes[n]["pos"]
                    G.add_node(b, pos=(x + 4, y + 4), floor=G.nodes[n]["floor"], lobby=True)
                    G.add_edge(n, b, length=LOBBY_LENGTH, kind="floor")
            u, v = f"{u}~", f"{v}~"
        G.add_edge(u, v, length=float(length), kind="lift")
    n_lobby = sum(1 for _, d in G.nodes(data=True) if d.get("lobby"))
    assert G.number_of_nodes() == 27 + n_lobby and nx.is_connected(G)
    return Layout(G, PARKING_THREE_FLOORS, speed=speed)


# ------------------------------------------------------------------------------------------
# generated multi-floor layouts (for the scaling / generality experiments)
# ------------------------------------------------------------------------------------------
def build_generated(floors=3, rows=6, cols=6, kind="grid", lifts_per_pair=2, spacing=10.0, lift_length=50.0,
                    speed=1.0) -> Layout:
    """`floors` floors of rows x cols nodes, spacing m apart, nodes named "<floor>:<row>,<col>".
    kind="grid"      : every neighbour pair is a bidirectional track (open floor, many alternative paths)
    kind="warehouse" : vertical picking aisles in every column, horizontal tracks only on 3 cross-aisles
                       (top, middle, bottom row) - few alternative paths, bottlenecks
    Every pair of consecutive floors is joined by `lifts_per_pair` lifts, each with a lobby at both ends
    (landing - lobby ~~lift~~ lobby - landing), lift edge length = lift_length (= lift car trip time).
    One parking station pi = node 1:0,0 for the whole factory."""
    G = nx.Graph()
    G.graph["floor_names"] = {f: f"Floor {f} - {kind} {rows}x{cols}" for f in range(1, floors + 1)}
    name = lambda f, r, c: f"{f}:{r},{c}"
    cross = {0, rows // 2, rows - 1}
    for f in range(1, floors + 1):
        for r in range(rows):
            for c in range(cols):
                G.add_node(name(f, r, c), pos=(c * spacing, -r * spacing), floor=f)
        for r in range(rows):
            for c in range(cols):
                if c + 1 < cols and (kind == "grid" or r in cross):
                    G.add_edge(name(f, r, c), name(f, r, c + 1), length=spacing, kind="floor")
                if r + 1 < rows:
                    G.add_edge(name(f, r, c), name(f, r + 1, c), length=spacing, kind="floor")
    spots = [(0, cols - 1), (rows - 1, cols - 1), (rows - 1, 0), (0, cols // 2), (rows - 1, cols // 2), (rows // 2, 0)]
    for f in range(1, floors):
        for j in range(lifts_per_pair):
            r, c = spots[(j + (f - 1) * lifts_per_pair) % len(spots)]    # next floor pair: other spots
            ends = []
            for g in (f, f + 1):
                land, b = name(g, r, c), name(g, r, c) + "~"
                x, y = G.nodes[land]["pos"]
                G.add_node(b, pos=(x + 3, y + 3), floor=g, lobby=True)
                G.add_edge(land, b, length=LOBBY_LENGTH, kind="floor")
                ends.append(b)
            G.add_edge(ends[0], ends[1], length=float(lift_length), kind="lift")
    assert nx.is_connected(G) and sum(1 for _, d in G.nodes(data=True) if d.get("lobby")) == 4 * lifts_per_pair * (floors - 1) // 2
    return Layout(G, name(1, 0, 0), speed=speed)
