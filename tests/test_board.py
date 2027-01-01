# SPDX-License-Identifier: MIT
"""Checks of cases with a board and batteries.  Run: freecadcmd tests/test_board.py  (VARIANTS=a,b limits)."""

import math
import time
from dataclasses import replace

import FreeCAD as App
import Part
from draw import draw_latch_works
from helpers import chosen, common, holding, moved, overhang, run_checks, started
from test_battery import params

from freecad.snapfitcase.geometry.closures import kinds
from freecad.snapfitcase.geometry.closures import enclosure
from freecad.snapfitcase.geometry.closures.shell import Params
from freecad.snapfitcase.geometry.contents import sketch_case
from freecad.snapfitcase.geometry.contents import boards as bo

V = App.Vector
UP = V(0, 0, 1)
N06 = dict(nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4)
HOOKS = dict(closure=kinds.LATCHES)
SPRING = dict(closure=kinds.SPRINGS)
INSIDE = dict(closure=kinds.INSIDE_SNAP)
CATCH = dict(closure=kinds.INSIDE_SPRING)
SCREWS = dict(closure=kinds.SCREWS)
FLUSH = dict(closure=kinds.SCREWS, screw_place="Inside")


def board(w, h, inset, d=3.2, more=(), corners=4):
    """A rectangular board with mounting holes near its corners, away from the origin."""
    at = lambda x, y: V(x + 12, y - 7, 0)
    points = [at(0, 0), at(w, 0), at(w, h), at(0, h)]
    spots = [(inset, inset), (w - inset, inset), (w - inset, h - inset), (inset, h - inset)][:corners] + list(more)
    return Part.makePolygon(points + points[:1]), [bo.Hole(f"g{i}", at(x, y).x, at(x, y).y, d) for i, (x, y) in enumerate(spots, 5)]


def polygon(points, holes, d=3.2):
    points = [V(*q) for q in points]
    return Part.makePolygon(points + points[:1]), [bo.Hole(f"h{i}", x, y, d) for i, (x, y) in enumerate(holes)]


def around(radius, count, start=0.0):
    return [(radius * math.cos(math.radians(start + 360 * k / count)), radius * math.sin(math.radians(start + 360 * k / count))) for k in range(count)]


def round_board(radius):
    return Part.Wire(Part.makeCircle(radius, V(5, 5, 0))), [bo.Hole(f"h{i}", 5 + x, 5 + y, 3.2) for i, (x, y) in enumerate(around(radius - 5, 4, 45))]


HEXAGON = polygon(around(50, 6), [around(42, 6)[k] for k in (0, 1, 3, 4)])
ELL = polygon([(0, 0), (100, 0), (100, 45), (45, 45), (45, 90), (0, 90)], [(4, 4), (96, 4), (4, 86), (96, 41), (41, 86)])
SLIM = polygon([(0, 0), (90, 0), (90, 25), (25, 25), (25, 70), (0, 70)], [(4, 4), (86, 4), (4, 66), (86, 21), (21, 66)])
SKEW = polygon([(0, 0), (90, 0), (110, 60), (20, 60)], [(8, 5), (84, 5), (102, 55), (26, 55)])
LEAST = dict(least_tray=True)
LOOSE, GRIP = dict(squeeze=0.0), dict(squeeze=0.15)
DRAW = dict(latch=kinds.DRAW, latch_on_base=True, **HOOKS)


def drawn(board, holes=(), outline=None):
    """The Drawing of a board, or one inside an outline, or only the outline."""
    named = lambda wire, letter: [(f"{letter}{i}", e) for i, e in enumerate(wire.Edges, 1)] if wire else []
    return bo.Drawing(outline, board, list(holes), named(outline, "o"), named(board, "g"))


def shell(**kw):
    p = dict(total_height=0, split_height=0, nozzle=0.4, layer=0.2, side=2.0, bottom=1.2, top=1.2, gasket=0.0, clearance=0.15,
             engagement=0.4, tab_width=12.0, tab_spacing=40.0, teardrop=True)
    return Params(**{**p, **kw})


# name: (board, battery type, number of batteries, shell, other parameters)
VARIANTS = {
    "usual": (board(70, 50, 3.5), "AA", 2, {}, {}),
    "usual_nuts": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6), dict(nuts=True)),
    "ribs": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, hinge=kinds.SLOTS, **HOOKS), LOOSE),
    "ribs_grip": (board(70, 50, 3.5), "AA", 2, {}, GRIP),
    "ribs_n06": (board(80, 60, 4), "AA", 2, dict(hinge=kinds.SLOTS, latch=kinds.FLAT, **N06, **HOOKS), dict(height_total=50.0, **GRIP)),
    "ribs_least": (board(90, 70, 4), "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, **HOOKS), dict(height_total=48.0, **LEAST, **GRIP)),
    "ribs_shape": (ELL, "AA", 2, SCREWS, GRIP),
    "ribs_shape_loose": (round_board(45), "AA", 2, {}, dict(**LEAST, **LOOSE)),
    "ribs_round": (round_board(45), "AA", 2, dict(closure=kinds.CLIPS), GRIP),
    "ribs_slide": (board(70, 50, 3.5), "AA", 2, dict(closure=kinds.SLIDE_SNAP), dict(height_total=50.0, **GRIP)),
    "ribs_cover": (board(70, 50, 3.5), "AA", 2, dict(closure=kinds.COVER), dict(height_total=50.0, **LOOSE)),
    "ribs_open": (board(70, 50, 3.5), "AA", 2, dict(closure=kinds.OPEN), dict(route=bo.NUT_BELOW, **GRIP)),
    "ribs_split": (board(70, 50, 3.5), "AA", 2, {}, dict(split=12.0, **LOOSE)),
    "hooks": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, **HOOKS), {}),
    "hooks_down": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, latch_on_base=True, latch=kinds.FLAT, **HOOKS), {}),
    "pins_down": (board(70, 50, 3.0), "AA", 2, dict(latch_on_base=True, hinge=kinds.PINS, latch=kinds.FLAT, count=2, **HOOKS), {}),
    "in_snap": (board(70, 50, 3.5), "AA", 2, INSIDE, {}),
    "in_snap_slots": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, hinge=kinds.SLOTS_INSIDE, **INSIDE), {}),
    "in_snap_pins": (board(70, 50, 3.5), "AA", 2, dict(hinge=kinds.PINS, hinge_side=2, **INSIDE), {}),
    "in_snap_wanted": (board(60, 40, 3), "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, **INSIDE), dict(length_total=90, width_total=100)),
    "in_snap_n06": (board(80, 60, 4), "AA", 2, dict(hinge=kinds.SLOTS, **N06, **INSIDE), {}),
    "in_latch": (board(70, 50, 3.5), "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, latch=kinds.FLAT, latch_on_base=True, **HOOKS), {}),
    "in_spring": (board(70, 50, 3.5), "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, gasket=1.6, hinge_side=1, **SPRING), {}),
    "in_catch": (board(70, 50, 3.5), "AA", 2, CATCH, {}),
    "in_catch_slots": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, hinge=kinds.SLOTS_INSIDE, **CATCH), {}),
    "in_catch_pins": (board(70, 50, 3.5), "AA", 2, dict(hinge=kinds.PINS, hinge_side=1, **CATCH), {}),
    "in_catch_n06": (board(80, 60, 4), "AA", 2, dict(**N06, **CATCH), {}),
    "channels": (board(70, 50, 3.5), "AA", 2, {}, {}),
    "channels_three": (board(100, 80, 4), "AA", 3, dict(gasket=1.6, **HOOKS), {}),
    "channels_one": (board(40, 60, 3), "18650", 1, {}, dict(nuts=True)),
    "channels_tight": (board(60, 40, 3), "AA", 2, {}, dict(holder=2.0)),
    "screws_in_corners": (board(70, 50, 3.0), "AA", 2, SCREWS, {}),
    "screws_long_board": (board(110, 45, 3.5), "AA", 2, dict(count=6, **SCREWS), {}),
    "screws_nuts": (board(70, 50, 3.0), "AA", 2, dict(nuts=True, **SCREWS), {}),
    "screws_small_board": (board(25, 20, 2.5, 2.0), "AA", 2, SCREWS, {}),
    "flush": (board(70, 50, 3.0), "AA", 2, FLUSH, {}),
    "flush_gasket": (board(70, 50, 3.0), "AA", 2, dict(gasket=1.6, **FLUSH), {}),
    "flush_nuts": (board(70, 50, 3.0), "AA", 2, dict(nuts=True, **FLUSH), {}),
    "flush_n06": (board(80, 60, 4), "AA", 2, dict(**N06, **FLUSH), {}),
    "flush_wanted": (board(60, 40, 3), "AA", 2, FLUSH, dict(length_total=100, width_total=80)),
    "pins": (board(70, 50, 3.0), "AA", 2, dict(gasket=1.6, hinge=kinds.PINS, **HOOKS), {}),
    "pins_springs": (board(70, 50, 3.0), "AA", 2, dict(hinge=kinds.PINS, **SPRING), {}),
    "screwed": (board(70, 50, 3.0), "AA", 2, dict(gasket=1.6, closure=kinds.SCREWS), {}),
    "hooks_slots": (board(80, 60, 4), "AA", 3, dict(hinge=kinds.SLOTS, **HOOKS), {}),
    "springs": (board(70, 50, 3.5), "AA", 2, SPRING, {}),
    "springs_slots": (board(90, 60, 4), "18650", 2, dict(gasket=1.6, hinge=kinds.SLOTS, **SPRING), {}),
    "clips": (board(70, 50, 3.5), "AA", 2, dict(closure=kinds.CLIPS, gasket=1.6), {}),
    "n06": (board(80, 60, 4), "AA", 2, N06, {}),
    "n06_nuts_spring": (board(80, 60, 4), "AA", 2, dict(**N06, **SPRING), dict(nuts=True)),
    # Little room
    "tight": (board(60, 40, 3), "AA", 2, {}, dict(insert_length=5)),
    "tight_nuts": (board(60, 40, 3), "AA", 2, {}, dict(nuts=True)),
    "small": (board(30, 30, 3, 2.2), "AAA", 2, {}, dict(nuts=True)),
    "small_board": (board(25, 20, 2.5, 2.0), "AA", 2, {}, {}),
    "long_cell": (board(40, 60, 3), "18650", 1, {}, {}),
    "nano": (board(45, 18, 1.8, 2.0), "14500", 1, {}, dict(nuts=True)),
    # Large boards, holes in the middle, other sizes
    "large": (board(100, 80, 4), "AA", 4, {}, {}),
    "pi": (board(85, 56, 3.5, 2.7), "AA", 3, {}, dict(nuts=True)),
    "middle": (board(100, 80, 4, more=[(50, 40)]), "AA", 4, {}, {}),
    "middle_nuts": (board(100, 80, 4, more=[(35, 47)]), "AA", 4, {}, dict(nuts=True)),
    "two_holes": (board(80, 50, 4, 4.3, corners=2), "C", 1, {}, {}),
    "d_cells": (board(120, 80, 5, 4.3), "D", 2, {}, dict(nuts=True)),
    "lip": (board(70, 50, 3.5), "AA", 2, dict(lip=1.2), {}),
    "lip_slots": (board(70, 50, 3.5), "AA", 2, dict(lip=1.2, closure=kinds.OUTSIDE_SNAP, hinge=kinds.SLOTS), {}),
    "slots_stops": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, closure=kinds.OUTSIDE_SNAP, hinge=kinds.SLOTS), {}),
    "lip_in": (board(70, 50, 3.5), "AA", 2, dict(lip=1.2, hinge=kinds.SLOTS_INSIDE, **INSIDE), {}),
    "corner": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, corner=4.0), {}),
    "corner_small": (board(70, 50, 3.5), "AA", 2, dict(corner=0.5, **HOOKS), {}),
    "corner_in": (board(70, 50, 3.5), "AA", 2, dict(corner=4.0, hinge=kinds.SLOTS_INSIDE, **INSIDE), {}),
    "corner_posts": (board(70, 50, 3.5), "AA", 2, dict(corner=3.5), dict(route=bo.POSTS)),
    "wanted_height": (board(60, 40, 3), "AA", 2, {}, dict(height_total=80)),
    "wanted_size": (board(60, 40, 3), "AA", 2, {}, dict(length_total=90, width_total=70)),
    "fixed": (board(100, 80, 4), "AA", 2, {}, dict(rotation=90, x=15.0, y=0.0)),
    # Split below the tray, which hooks on the base then hold
    "low": (board(70, 50, 3.5), "AA", 2, {}, dict(split=10.0)),
    "low_least": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6), dict(split=1.0)),
    "low_hooks": (board(70, 50, 3.5), "AA", 2, HOOKS, dict(split=14.0)),
    "low_slots": (board(70, 50, 3.5), "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, **INSIDE), dict(split=14.0)),
    "low_side": (board(70, 50, 3.5), "AA", 2, dict(hinge=kinds.PINS, hinge_side=1, **SPRING), dict(split=14.0)),
    "low_n06": (board(80, 60, 4), "AA", 2, dict(hinge=kinds.SLOTS, **N06, **HOOKS), dict(split=14.0)),
    "low_deep": (board(70, 50, 3.5), "AA", 2, HOOKS, dict(above=30.0, below=20.0, split=30.0)),
    "low_screws": (board(70, 50, 3.5), "AA", 2, {}, dict(holder=2.0, split=10.0)),
    "low_posts": (board(70, 50, 3.5), "AA", 2, HOOKS, dict(route=bo.POSTS, split=12.0)),
    "low_round": (round_board(45), "AA", 2, {}, dict(split=10.0)),
    "low_ell": (ELL, "AA", 2, {}, dict(split=10.0, **LEAST)),
    # Draw latches
    "draw": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, **DRAW), {}),
    "draw_over": (board(70, 50, 3.5), "AA", 2, {**DRAW, "latch_on_base": False}, {}),
    "draw_low": (board(80, 60, 4), "AA", 2, dict(hinge=kinds.SLOTS, lip=1.2, **N06, **DRAW), dict(split=20.0)),
    # Other ways to screw it together
    "posts": (board(70, 50, 3.5), "AA", 2, {}, dict(route=bo.POSTS)),
    "posts_nuts": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, **HOOKS), dict(route=bo.POSTS, nuts=True)),
    "posts_tight": (board(60, 40, 3), "AA", 2, SPRING, dict(route=bo.POSTS)),
    "posts_n06": (board(80, 60, 4), "AA", 2, N06, dict(route=bo.POSTS, nuts=True, below=10.0)),
    "posts_middle": (board(100, 80, 4, more=[(35, 47)]), "AA", 4, {}, dict(route=bo.POSTS)),
    "posts_large": (board(120, 80, 5, 4.3), "D", 2, {}, dict(route=bo.POSTS, below=12.0)),
    "through": (board(70, 50, 3.5), "AA", 2, {}, dict(route=bo.THROUGH)),
    "through_nuts": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, **SPRING), dict(route=bo.THROUGH, nuts=True)),
    "through_small": (board(30, 30, 3, 2.2), "AAA", 2, {}, dict(route=bo.THROUGH, nuts=True)),
    "through_n06": (board(85, 56, 3.5, 2.7), "AA", 3, dict(closure=kinds.CLIPS, **N06), dict(route=bo.THROUGH)),
    "nut_below": (board(70, 50, 3.5), "AA", 2, {}, dict(route=bo.NUT_BELOW)),
    "nut_below_screws": (board(60, 40, 3), "AA", 2, HOOKS, dict(route=bo.NUT_BELOW, holder=3.0)),
    "screws": (board(70, 50, 3.5), "AA", 2, {}, dict(holder=3.0)),
    "screws_m2": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, **SPRING), dict(holder=2.0, nuts=True)),
    "screws_n06": (board(80, 60, 4), "AA", 2, N06, dict(holder=2.5)),
    "screws_small": (board(45, 18, 1.8, 2.0), "14500", 1, {}, dict(holder=2.0, nuts=True)),
    "posts_high": (board(70, 50, 3.5), "AA", 2, {}, dict(route=bo.POSTS, below=20.0)),
    "posts_high_nuts": (board(70, 50, 3.0), "AA", 2, {}, dict(route=bo.POSTS, below=20.0, nuts=True)),
    "screws_high": (board(70, 50, 3.5), "AA", 2, {}, dict(holder=2.0, below=20.0)),
    # The shape of the board
    "shape_round": (round_board(45), "AA", 2, {}, {}),
    "shape_round_least": (round_board(45), "AA", 2, dict(lip=1.2), LEAST),
    "shape_round_posts": (round_board(45), "AA", 2, dict(gasket=1.6), dict(route=bo.POSTS, nuts=True, **LEAST)),
    "shape_round_screws": (round_board(45), "AA", 1, dict(closure=kinds.SCREWS), dict(holder=2.0)),
    "shape_hexagon": (HEXAGON, "AA", 2, dict(lip=1.2, **SPRING), {}),
    "shape_hexagon_least": (HEXAGON, "AA", 1, dict(gasket=1.6, **HOOKS), LEAST),
    "shape_hexagon_through": (HEXAGON, "AA", 2, dict(**N06), dict(route=bo.THROUGH)),
    "shape_ell": (ELL, "AA", 2, {}, {}),
    "shape_ell_least": (ELL, "AAA", 2, dict(closure=kinds.CLIPS), LEAST),
    "shape_ell_posts": (ELL, "AA", 2, dict(corner=4.0), dict(route=bo.POSTS, **LEAST)),
    "shape_ell_in": (ELL, "AA", 2, INSIDE, {}),
    "shape_ell_flush": (ELL, "AA", 2, FLUSH, dict(nuts=True)),
    "shape_ell_screws": (ELL, "AAA", 2, dict(lip=1.2), dict(holder=2.0, **LEAST)),
    "shape_skew": (SKEW, "AA", 2, {}, {}),
    "shape_skew_wanted": (SKEW, "AA", 2, {}, dict(length_total=140, width_total=70)),
    "shape_not": (SLIM, "AA", 3, {}, {}),
    "least": (board(100, 80, 4), "AA", 2, {}, LEAST),
    "least_wanted": (board(60, 40, 3), "AA", 2, {}, dict(length_total=110, width_total=90, **LEAST)),
    "least_posts": (board(60, 40, 3), "AA", 2, {}, dict(length_total=110, width_total=90, route=bo.POSTS, **LEAST)),
    "least_screws": (board(60, 40, 3), "AA", 2, {}, dict(length_total=110, width_total=90, holder=2.0, **LEAST)),
    "no_tabs": (board(70, 50, 3.5), "AA", 2, {}, dict(above=6.0)),
}


def sunk_roof(p, f):
    """Largest area of the bridges over a nut or screw head in the base."""
    if p.route == bo.THROUGH:
        return math.pi * (f.head / 2 + 0.2) ** 2
    return 2 * f.nut_across * (f.post + f.nut_pocket) if p.nuts and (p.trayless or p.route == bo.POSTS) else 0.0


def nut_goes_in(p, f, r):
    """Whether a nut slides from the middle of the room to its place, without falling through or turning there."""
    ways = []
    for angle in range(0, 360, 15 if r.shape else 90):
        along = App.Rotation(UP, angle)
        at = lambda out: App.Placement(V(f.hole.x, f.hole.y, f.nut_at - f.nut - 0.05) + along.multVec(V(out, 0, 0)), along)
        nut = Part.makePolygon([V(f.nut_radius * math.cos(k * math.pi / 3), f.nut_radius * math.sin(k * math.pi / 3)) for k in range(7)])
        nut = Part.Face(nut).extrude(UP * f.nut)
        put = lambda out: nut.transformed(at(out).toMatrix(), True)
        ways.append(all(common(put(out), r.base) < 0.01 for out in (0, 1, 2, 4, 6, 8)))
        held = common(moved(put(0), UP * -0.6), r.base) > 0.2 * f.nut
    return any(ways) and held


def latch_works(r, p, expect):
    """It turns on the right part, holds the other one, and swings free of both."""
    turn, level = r.clip_placements[0] * r.clip_motion, r.shell.parting - r.shell.latch_drop
    expect((turn.Base.z < level) == p.shell.latch_on_base, "the latch turns on the wrong part")
    latch = r.clip.copy()
    latch.Placement = r.clip_placements[0] * latch.Placement
    box = latch.BoundBox
    expect(box.ZMin > r.shell.bed - 0.01 and box.ZMax < r.shell.roof + 0.01, "the latch is longer than the case is high")
    for angle in (0, 5, 20, 45, 70, 95):
        q = latch.copy()
        q.Placement = turn * App.Placement(V(), App.Rotation(UP, angle)) * turn.inverse() * q.Placement
        for n, s in (("base", r.base), ("lid", r.lid)):
            expect(common(q, s) < 0.02, f"latch at {angle} degrees hits the {n}")
    outward = r.tabs[0].placement.Rotation.multVec(V(0, -1, 0))
    reach = lambda s: max(v.Point.dot(outward) for v in s.Vertexes)
    expect(reach(q) > reach(latch) + 5, "the latch does not swing outward")


def inside_snaps(r, p, expect):
    """They hold the lid, bend within limits, and nothing stands out but the lip and the hinge."""
    turn = r.lid_motion
    ajar = lambda angle: moved(r.lid, turn * App.Placement(V(), App.Rotation(UP, angle)) * turn.inverse())
    expect(common(r.lid, r.base) < 0.02, "the closed lid overlaps the base")
    expect(common(ajar(1.5), r.base) > 0.2, "the snaps do not hold")
    for angle in (12, 20, 40, 80):
        expect(common(ajar(angle), r.base) < 0.02, f"the lid jams at {angle} degrees")
    slots = p.shell.slots or p.shell.slots_inside
    expect(r.strain < 0.02 or r.strain < 0.025 and any("may wear" in w for w in r.warnings) or slots and r.strain < 0.045 and any("another hinge style" in w for w in r.warnings), f"the snaps bend too far: {r.strain:.3f}")
    r0, b = r.outer, r.base.BoundBox
    if p.shell.slots_inside:
        expect(abs(b.XLength - r0.wide) < 1e-6 and abs(b.YLength - r0.high) < 1e-6, "something stands out")


def inside_springs(r, p, expect):
    """They hold the lid until they are pushed in, and only their teeth touch the base when it opens."""
    turn = r.lid_motion
    ajar = lambda angle: moved(r.lid, turn * App.Placement(V(), App.Rotation(UP, angle)) * turn.inverse())
    expect(common(r.lid, r.base) < 0.02, "the closed lid overlaps the base")
    expect(max(common(ajar(angle), r.base) for angle in (0.5, 1, 1.5, 2.5, 3.5)) > 0.2, "the spring does not hold")
    for angle in (1.5, 3, 5, 8):
        deep = [min(q.BoundBox.XLength, q.BoundBox.YLength) for q in ajar(angle).common(r.base).Solids if q.Volume > 0.01]
        expect(max(deep, default=0) < 1.5 * p.shell.engagement + 0.25, f"the lid jams {max(deep, default=0):.2f} mm deep at {angle} degrees")
    for angle in (25, 40, 80):
        expect(common(ajar(angle), r.base) < 0.02, f"the lid jams at {angle} degrees")
    expect(0 < r.strain < 0.03, f"the springs bend too far: {r.strain:.3f}")


def wire_hole(r, p, expect):
    """Both wires fit through the tray to the board, and there is nothing below."""
    lay = r.layout
    x, wide = lay.out * (lay.back + lay.backing + lay.duct / 2), p.cells.wire
    found = []
    for k in range(int(-4 * lay.half), int(4 * lay.half) + 1):
        a, b = (r.turn.multVec(V(x, k / 4 + d, 0)) for d in (-wide / 2, wide / 2))
        line = Part.makeLine(V(a.x, a.y, r.levels.tray - 1.5), V(a.x, a.y, r.levels.floor + 2)).fuse(
            Part.makeLine(V(b.x, b.y, r.levels.tray - 1.5), V(b.x, b.y, r.levels.floor + 2)))
        found.append(min(s.distToShape(line)[0] for s in (r.tray, r.base)) >= wide / 2 - 0.05)
    expect(any(found), "no way for the wires to the board")


def lid_screws_fit(r, p, expect):
    """The screws have their way, the case is no larger than it must be, and nothing stands out if it should not."""
    expect(len(r.posts) == (p.shell.count or 4) or r.shape and len(r.posts) > 4, f"{len(r.posts)} screws")
    s = r.shell
    for q in r.posts:
        rod = Part.makeCylinder(p.shell.screw / 2, s.roof - s.parting + 4, V(q.x, q.y, s.parting - 4))
        expect(common(rod, r.lid) < 0.01 and common(rod, r.base) < 0.05 * rod.Volume, "no way for a screw")
        around = q.column(s.split_height - 1.5, s.split_height - 0.5).cut(Part.makeCylinder(q.radius * 0.8, 9, V(q.x, q.y, s.split_height - 5)))
        expect(p.shell.nuts or common(around, r.base) > 0.9 * around.Volume, "a post is not whole")
    box = r.base.BoundBox
    lid = r.lid.BoundBox
    box.add(lid)
    outside = box.XLength - max(r.outer.wide, r.size[0]), box.YLength - max(r.outer.high, r.size[1])  # the batteries' half may be wider
    if p.shell.screw_place == "Inside":
        expect(max(outside) < 1e-4, f"posts stand out: {outside}")
    return outside


def check(name, spec):
    t0 = time.time()
    (outline, holes), kind, count, sh, other = spec
    cells = params(kind, count=count)
    if name == "no_tabs":
        cells = replace(cells, tab_length=0.0)
    if name.startswith("channels"):
        cells = replace(cells, tab_length=0.0, channels=True)
    p = bo.BoardParams(cells=cells, shell=shell(**sh), **other)
    r = sketch_case.build(drawn(outline, holes), p)
    took = time.time() - t0
    bad = []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    for n, s in (("base", r.base), ("lid", r.lid), ("tray", r.tray), ("gasket", r.gasket)):
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid")
    e, c = p.shell.engagement, p.shell.clearance
    # Overhangs of the enclosure's own parts are its tests' business; here what was added.
    plain = enclosure.build(r.room, r.shell)
    # Slots for nuts and sunk screw heads have a roof, printed as bridges.
    roofs = sum(sunk_roof(p, f) for f in r.fixings)
    expect(overhang(r.base, UP) - overhang(plain.base, UP) < roofs + 0.05, f"base overhang {overhang(r.base, UP):.2f}")
    expect(overhang(r.tray, UP) < 0.05, f"tray overhang {overhang(r.tray, UP):.2f}")

    unit = [("tray", r.tray), ("spacers", r.spacers), ("contents", r.contents)]
    for i, (a, s) in enumerate(unit):
        for b, q in (("base", r.base), ("lid", r.lid), *unit[i + 1 :]):
            v = common(s, q)
            squeezed = 0.15 * 3 * 2.0 * len(r.grips) if (a, b) == ("tray", "base") else 0.0
            expect(v < 0.02 + squeezed and (v > squeezed / 5 or not squeezed), f"{a} and {b} overlap by {v:.2f}")
    hooked = p.in_one and not p.holder and not r.fingers and not p.ribs_only  # by the ribs
    # Pressed down it rests on the ribs, pulled up the fingers hold it, and it cannot shift.
    if p.in_one:
        expect(len(r.ribs) == 4 and common(moved(r.tray, UP * -0.05), r.base) > 0.3 * len(r.ribs), "ribs do not carry the tray")
        expect(len(r.holders) == 2 if p.holder else hooked or len(r.grips if p.squeeze else r.fingers) >= 2 or p.squeeze == 0.0, "nothing holds the tray")
    else:
        expect(not r.ribs and not r.fingers, "ribs or fingers that are not needed")
        rest = common(moved(r.contents.Solids[0], UP * -0.05), r.base)
        expect(rest > 0.05 * len(r.fixings) * 3, f"posts do not carry the board {rest:.2f}")
    expect(common(moved(r.tray, UP * (e + 0.15)), r.base) >= 0.05 * len(r.ribs if hooked else r.fingers), "nothing holds the tray down")
    if p.ribs_only and not (p.shell.lidless or p.shell.sideways):
        expect(common(moved(r.tray, UP * 0.25), r.lid) < 0.02 and common(moved(r.tray, UP * 0.4), r.lid) > 0.4, "the lid does not keep the tray down")
    elif p.ribs_only:
        expect(any("holds the board" in w or "keeps the board" in w for w in r.warnings), "should tell that nothing keeps the tray down")
    for d in (V(1, 0, 0), V(0, 1, 0)):
        for sign in (-1, 1):
            if hooked or not (name.startswith("low") or p.least_tray and not p.in_one):  # else only the screws hold it
                expect(common(moved(r.tray, d * sign * (c + 0.1)), r.base) > (0.5 if not r.shape else 0.1), "tray is loose")
    # Lifted out, only the teeth of the fingers touch, no deeper than they bend.
    height = r.shell.total_height + 5
    x0, y1 = r.main.x0, r.main.y1
    for d in [0.7, 1.5, 3, 6] + [height * k / 8 for k in range(2, 9)]:
        hit = moved(r.tray, UP * d).common(r.base)
        for q in hit.Solids:
            seen = [q.transformed(App.Rotation(s.wall.out, V(1, 0, 0)).toMatrix(), True) if r.shape else q for s in r.fingers or r.grips or (r.ribs if hooked else [None])]
            deep = min(min(s.BoundBox.XLength, s.BoundBox.YLength) for s in seen)
            expect(q.Volume < 0.01 or deep < (p.squeeze + 0.02 if r.grips else e + 0.02), f"tray jams {deep:.2f} mm deep when lifted {d:.1f}")
        for n, s in unit[1:] if p.route != bo.THROUGH else unit[1:2]:  # there, the screws go out below
            expect(common(moved(s, UP * d), r.base) < 0.02, f"{n} jams when lifted {d:.1f}")
    # Screws and batteries
    for f in r.fixings + r.holders:
        spot = V(f.hole.x, f.hole.y, r.levels.tray)
        above = Part.makeCylinder(f.pocket, 60, spot + UP * (f.top + 0.05))
        expect(common(above, r.tray) < 0.02, f"no way in for the nut or insert at {f.hole.name}")
        wide = f.across - 0.1 if f.down or p.nuts else f.insert_hole / 2 + 0.15  # of what rests on it; an insert is wider than its hole
        seat = Part.makeCylinder(wide, f.seat, spot).cut(Part.makeCylinder(f.bore + 0.05, f.seat, spot))
        expect(common(seat, r.tray) > 0.98 * seat.Volume, f"no seat for the nut or insert at {f.hole.name}")
        grip = Part.makeCylinder(f.boss, f.top - f.seat, spot + UP * f.seat).cut(Part.makeCylinder(f.pocket, f.top, spot))
        expect(f.down or holding(grip, r.tray) > 0.35 * grip.Volume, f"little plastic around the nut or insert at {f.hole.name}: {common(grip, r.tray) / grip.Volume:.2f}")
        expect(f.length >= f.shortest - 1e-6 and (f.down or f.tip >= f.least - 1e-6), "screw too short")
        # What it holds on to in the base
        column = lambda radius, z0, z1: Part.makeCylinder(radius, z1 - z0, V(f.hole.x, f.hole.y, z0))
        if p.route == bo.POSTS or f in r.holders:
            top = p.below if f in r.fixings else r.levels.tray
            end = f.head_at - f.length
            if p.nuts and f in r.fixings:
                expect(end <= f.nut_at - f.nut and p.below - f.nut_at >= bo.ROOF - 1e-6, "nut out of reach")
                expect(nut_goes_in(p, f, r), f"no way in for the nut at {f.hole.name}")
                roof = column(f.nut_across - 0.1, f.nut_at + 2 * p.shell.layer, p.below).cut(column(f.bore + 0.05, f.nut_at, p.below))
                expect(common(roof, r.base) > 0.98 * roof.Volume, "nothing above the nut")
            else:
                expect(top - end >= 0.75 * f.insert_length - 1e-6, "too little in the insert")
                expect(common(column(f.insert_hole / 2 - 0.05, top - f.insert_length, top), r.base) < 0.02, "insert does not fit")
                ring = column(f.insert_hole / 2 + 1.1, top - f.insert_length, top).cut(column(f.insert_hole / 2 + 0.05, 0, top))
                expect(common(ring, r.base) > 0.9 * ring.Volume, "little plastic around an insert in the base")
            floor = column(f.d / 2, -p.shell.bottom, -p.shell.bottom + 0.7)
            expect(common(floor, r.base) > 0.99 * floor.Volume, "hole through the bottom")
        if p.route == bo.THROUGH:
            seat = column(f.head / 2 - 0.05, f.head_at + 2 * p.shell.layer, p.below).cut(column(f.bore + 0.05, f.head_at, p.below))
            expect(f.head_at - f.head_height >= -p.shell.bottom and common(seat, r.base) > 0.98 * seat.Volume, "nothing for the screw head")
            expect(common(column(f.head / 2, -9, f.head_at), r.base) < 0.02, "no way in for the screw")
    lay = r.layout
    for y in lay.ys:
        cell = Part.makeCylinder(p.cells.diameter / 2, p.cells.length - 2 * p.cells.nub - 1, V(-p.cells.length / 2 + 0.5 + p.cells.nub, y, lay.axis), V(1, 0, 0))
        for d in (0, 1, 3, 7, 15, 40):
            q = cell.copy()
            q.Placement = r.turn.multiply(App.Placement(UP * d, App.Rotation())).multiply(q.Placement)
            expect(common(q, r.tray) < 0.02 or d == 0 and common(q, r.tray) < 0.05, f"battery at {y:.1f} stuck at {d}")
    # The lid opens without touching what is inside.
    for step in (1, 2, 4, 8, 15, 30, 60, 85) if p.shell.hinged else (0.5, 2, 5, 12, 30):
        q = r.lid.copy()
        if p.shell.hinged:
            q.Placement = r.lid_motion.multiply(App.Placement(V(), App.Rotation(UP, step))).multiply(r.lid_motion.inverse()).multiply(q.Placement)
        else:
            q.translate(UP * step)
        for n, s in unit:
            expect(common(q, s) < 0.02, f"lid hits {n} when opened by {step}: {common(q, s):.2f}")
    if p.shell.hinged and not (p.shell.spring or p.shell.inside_snap or p.shell.inside_spring or p.shell.outside_snap):
        draw_latch_works(r, r.shell, expect) if p.shell.draw_latch else latch_works(r, p, expect)
    if p.shell.outside_snap:
        out = r.hooks[0].placement.Rotation.multVec(V(0, -1, 0))
        for d in (-1.0, 1.0):
            expect(common(r.base, moved(r.lid, out * d)) > 0.3, f"the lid shifts {d:+.0f} mm off its hinge")
    if p.shell.inside_snap:
        inside_snaps(r, p, expect)
    if p.shell.inside_spring:
        inside_springs(r, p, expect)
    if p.cells.channels:
        wire_hole(r, p, expect)
    if p.shell.screws:
        print(f"     {name}: posts stand out {lid_screws_fit(r, p, expect)}")
    # Lines to refer to
    for face, (place, lines) in r.faces.items() if not (p.shell.slide or p.shell.lidless) else ():  # those have other walls, see test_closures
        names = [n for n, _l in lines]
        expect(len(set(names)) == len(names), f"{face}: names repeat")
        normal = place.Rotation.multVec(UP)
        ends = [normal.dot(v.Point) for s in ((r.lid,) if face == "Top" else (r.base,)) for f in s.Faces for v in f.Vertexes if abs(f.normalAt(0, 0).dot(normal)) > 0.999]
        if r.shape:  # it may only touch a round wall, or a corner
            plate = Part.makePlane(400, 400, V(-200, -200, 0))
            plate.Placement = App.Placement(place.multVec(V()), place.Rotation).multiply(plate.Placement)
            touches = lambda by: moved(plate, normal * by).distToShape(r.lid if face == "Top" else r.base)[0] < 1e-3
            expect(touches(0) and (touches(-0.5) or not r.hooks), f"{face} plane is not on the case")
        else:
            expect(any(abs(normal.dot(place.Base) - k) < 1e-4 for k in ends), f"{face} plane is not on the case")
        for n, line in lines:
            if n.startswith("Hole_"):
                at = place.multVec(line.Center)
                expect(any(abs(at.x - h.x) + abs(at.y - h.y) < 1e-6 for h in holes), f"{face}: {n} is misplaced")
            if n == "OuterLeft":
                expect(abs(place.multVec(line.StartPoint).x - x0 + p.shell.side) < 1e-6, f"{face}: OuterLeft is misplaced")
            if n == "OuterBack":
                expect(abs(place.multVec(line.StartPoint).y - y1 - p.shell.side) < 1e-6, f"{face}: OuterBack is misplaced")
            if n == "BoardLower":
                expect(abs(place.multVec(line.StartPoint).z - p.below) < 1e-6, f"{face}: BoardLower is misplaced")
    # What each variant is for
    if name.startswith("shape_"):
        expect(bool(r.shape) == (name != "shape_not") == (not any("do not fit" in w for w in r.warnings)), "the shape of the board")
    if name.endswith("_wanted") and r.shape:
        expect(r.size[0] >= 140 - 1e-4 and r.size[1] >= 70, f"smaller than wanted {r.size}")
    if p.least_tray:
        full = sketch_case.build(drawn(outline, holes), replace(p, least_tray=False)).tray.Volume
        expect(r.tray.Volume < 0.995 * full, f"the tray is not smaller: {r.tray.Volume:.0f} of {full:.0f}")
    if name in ("usual", "usual_nuts", "large", "pi"):
        expect(r.raised == 0 and len(r.warnings) == 0, "should need no notes")
    if name in ("tight", "small", "middle_nuts"):
        expect(r.raised > 0 and any("raised" in w for w in r.warnings), "should be raised, with a note")
    if name in ("posts", "through", "nut_below", "screws", "screws_m2"):
        expect(not [w for w in r.warnings if "wall" not in w], "should need no notes")
    if name.endswith(("_high", "_high_nuts")):
        near = [V(f.hole.x, f.hole.y, 1.0) for f in (r.holders or r.fixings)]
        expect(not any(r.base.isInside(q, 1e-6, True) for q in near), "a post goes down to the floor")
    if name == "fixed":
        expect(r.rotation == 90 and abs(r.offset[0] - 15) < 1e-6, "tray not where it was put")
    if name == "wanted_size":
        expect(abs(r.size[0] - 90) < 1e-6 and abs(r.size[1] - 70) < 1e-6, "not the wanted size")
    if name == "wanted_height":
        expect(abs(r.size[2] - 80) < 1e-4, f"not the wanted height {r.size}")
    if name == "flush_wanted":
        expect(abs(r.size[0] - 100) < 1e-4 and abs(r.size[1] - 80) < 1e-4, "not the wanted size")
    if name == "in_snap_wanted":
        expect(abs(r.size[0] - 90) < 1e-6 and abs(r.size[1] - 100) < 1e-6, "not the wanted size")
    if name.startswith("low"):
        expect(hooked or p.holder or not p.in_one, "should have hooks")
        limited = name == "low_least"
        expect(limited or abs(r.shell.split_height - p.split) < 1e-6, f"split at {r.shell.split_height}")
        expect(any("reaches up to the board" in w for w in r.warnings) == limited, "should say why the split height is limited")
    print(f"{'FAIL' if bad else 'ok  '} {name} {' x '.join(f'{v:.1f}' for v in r.size)} rot={r.rotation} raised={r.raised} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


if started(__file__):
    run_checks((name, lambda name=name: check(name, VARIANTS[name])) for name in chosen("VARIANTS", VARIANTS))
