# SPDX-License-Identifier: MIT
"""Checks of cases in which the board and the batteries stand upright.  Run: freecadcmd tests/test_upright.py  (VARIANTS=a,b limits)."""

import time
from dataclasses import replace

import FreeCAD as App
import Part
from helpers import UP, V, chosen, common, in_motion, moved, overhang, run_checks, started, turn
from test_battery import params
from test_board import CATCH, FLUSH, GRIP, HOOKS, INSIDE, LOOSE, N06, SCREWS, SPRING, board, drawn, round_board, shell

from freecad.snapfitcase.geometry.closures import enclosure, kinds
from freecad.snapfitcase.geometry.contents import boards as bo
from freecad.snapfitcase.geometry.contents import sketch_case

USUAL = dict(hinge=kinds.SLOTS, latch=kinds.FLAT, **N06, **HOOKS)
TALL, WIDE = board(50, 70, 3.5), board(90, 50, 3.5)
ACROSS = V(0, 1, 0)


def opening(out, at, wide, low, high, deep):
    """In a side wall: at = the outside of the wall, and the middle along it"""
    along = UP.cross(out)
    return bo.Blocked(at - along * (wide / 2) + UP * low, at + along * (wide / 2) + UP * high - out * deep, out)


def around(*points, circle=0.0, turn=0.0, off=0.0):
    """An outline that is perpendicular to TALL, seen from above with the board in front: its points from the middle of the board's width, and from its lower side."""
    wire = Part.Wire(Part.makeCircle(circle, V(0, 13, 0))) if circle else Part.makePolygon([V(*q) for q in points + points[:1]])
    wire.rotate(V(0, 13, 0), UP, turn)
    return wire, App.Placement(V(37 + off, 7, 0), App.Rotation(V(-1, 0, 0), UP, ACROSS, "ZXY"))


def box(x0, x1, y0, y1, **more):
    return around((x0, y0), (x1, y0), (x1, y1), (x0, y1), **more)


# Those inside an outline, which is the last of their parameters
IN_BOX, TAPERED = box(-32, 32, -12, 40), around((-36, -12), (36, -12), (36, 20), (15, 48), (-15, 48), (-36, 20))
OUTLINED = {
    "in_box": (TALL, "AA", 2, USUAL, dict(plan=IN_BOX, **GRIP)),
    "in_round": (TALL, "AA", 2, dict(gasket=1.6), dict(plan=around(circle=40), **LOOSE)),
    "in_taper": (TALL, "AA", 2, dict(gasket=1.6, hinge_side=1, **USUAL), dict(plan=TAPERED, **GRIP)),
    "in_taper_front": (TALL, "AA", 2, USUAL, dict(plan=TAPERED, up="Front", **LOOSE)),
    "in_slant": (TALL, "AA", 2, USUAL, dict(plan=box(-46, 46, -22, 48, turn=20), **GRIP)),
    "in_bend": (TALL, "AA", 2, {}, dict(plan=around((-32, -12), (60, -12), (60, 5), (32, 5), (32, 60), (-32, 60)), **LOOSE)),
    "in_tight": (TALL, "AA", 2, USUAL, dict(plan=box(-28.5, 28.5, -5, 31.5), **GRIP)),
    "in_funnel": (TALL, "AA", 2, {}, dict(plan=around((-50, -12), (50, -12), (50, 0), (30, 20), (30, 45), (-30, 45), (-30, 20), (-50, 0)), **GRIP)),
    "in_small_cells": (TALL, "AAA", 4, {}, dict(plan=box(-32, 32, -12, 40), **LOOSE)),
    "in_side_hinge": (TALL, "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, hinge_side=2, **HOOKS), dict(plan=box(-34, 34, -14, 42), **GRIP)),
    "in_wide": (TALL, "AA", 2, SCREWS, dict(plan=box(-60, 40, -25, 50), **GRIP)),
    "in_box_slide": (TALL, "AA", 2, dict(closure=kinds.SLIDE_SNAP), dict(plan=IN_BOX, **GRIP)),
    "in_box_opening": (TALL, "AA", 2, {}, dict(plan=IN_BOX, blocked=(opening(ACROSS, V(-44, 42, 0), 12, 20, 30, 2.0),), **LOOSE)),
}


# name: (board, battery type, number of batteries, shell, other parameters)
VARIANTS = {
    "usual": (TALL, "AA", 2, USUAL, LOOSE),
    "usual_grip": (WIDE, "AA", 2, dict(gasket=1.6, **USUAL), GRIP),
    "left": (WIDE, "AA", 2, {}, dict(up="Left", **LOOSE)),
    "front": (TALL, "AA", 2, {}, dict(up="Front", **GRIP)),
    "short_end": (TALL, "AA", 2, {}, dict(up="Right", **LOOSE)),
    "nut_below": (TALL, "AA", 2, dict(gasket=1.6), dict(route=bo.NUT_BELOW, **LOOSE)),
    "three": (board(60, 90, 4), "AA", 3, dict(gasket=1.6, hinge_side=1, **HOOKS), GRIP),
    "big_cell": (board(40, 90, 3), "18650", 1, N06, LOOSE),
    "small_board": (board(25, 30, 2.5, 2.0), "AAA", 2, USUAL, LOOSE),
    "round": (round_board(35), "AA", 2, {}, LOOSE),
    "fixed": (board(60, 100, 4), "AA", 2, {}, dict(rotation=90, x=5.0, y=-8.0, **GRIP)),
    "low": (TALL, "AA", 2, USUAL, dict(split=30.0, **GRIP)),
    "too_low": (TALL, "AA", 2, {}, dict(split=3.0, **LOOSE)),
    "high": (TALL, "AA", 2, {}, dict(split=66.0, **LOOSE)),
    "wanted": (TALL, "AA", 2, USUAL, dict(length_total=80.0, width_total=60.0, height_total=90.0, **GRIP)),
    "pins_side": (TALL, "AA", 2, dict(hinge_side=2, hinge=kinds.PINS, **HOOKS), LOOSE),
    "hooks_side": (TALL, "AA", 2, dict(hinge=kinds.HOOKS, hinge_side=2, **HOOKS), LOOSE),
    "slots_inside_side": (TALL, "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, hinge_side=3, **HOOKS), LOOSE),
    "hooks_side_low": (TALL, "AA", 2, dict(hinge=kinds.HOOKS, hinge_side=2, **HOOKS), dict(split=20.0, **LOOSE)),
    "front_low": (TALL, "AA", 2, dict(hinge_side=1, **USUAL), dict(split=20.0, **LOOSE)),
    "too_high": (TALL, "AA", 2, {}, dict(split=200.0, **LOOSE)),
    "tight": (TALL, "AA", 2, {}, dict(squeeze=0.45)),
    "slots_inside": (TALL, "AA", 2, dict(hinge=kinds.SLOTS_INSIDE, **HOOKS), GRIP),
    "springs": (TALL, "AA", 2, SPRING, LOOSE),
    "in_snap": (TALL, "AA", 2, INSIDE, LOOSE),
    "in_catch": (TALL, "AA", 2, CATCH, LOOSE),
    "clips": (TALL, "AA", 2, dict(closure=kinds.CLIPS, gasket=1.6), GRIP),
    "screws": (TALL, "AA", 2, dict(gasket=1.6, **SCREWS), LOOSE),
    "flush": (TALL, "AA", 2, FLUSH, GRIP),
    "cover": (TALL, "AA", 2, dict(closure=kinds.COVER), LOOSE),
    "slide": (TALL, "AA", 2, dict(closure=kinds.SLIDE_SNAP), GRIP),
    "open": (TALL, "AA", 2, dict(closure=kinds.OPEN), GRIP),
    "beside_opening": (TALL, "AA", 2, {}, dict(blocked=(opening(V(-1, 0, 0), V(-64, 12, 0), 8, 20, 30, 2.0),), **GRIP)),
    "beside_plug": (TALL, "AA", 2, {}, dict(blocked=(opening(V(0, 1, 0), V(-37, 33, 0), 8, 20, 30, 8.0),), **LOOSE)),
}
VARIANTS |= OUTLINED
WARNED = {"in_box_slide": "hard to pull", "small_board": "raised", "big_cell": "beyond the board", "low": "turn past", "hooks_side_low": "turn past", "front_low": "behind the batteries end", "too_high": "mm is the most", "tight": "too hard to put in", "too_low": "guide the board", "high": "hard to pull", "cover": "hard to pull", "slide": "hard to pull", "open": "Without a lid", "beside_plug": "slide in"}


def check(name):
    (outline, holes), kind, count, sh, other = VARIANTS[name]
    began, other = time.time(), dict(other)
    wire, place = other.pop("plan", (None, None))
    drawing = drawn(outline, holes, wire)
    drawing.plan = place
    p = bo.BoardParams(cells=params(kind, count=count), shell=shell(**sh), layout=bo.UPRIGHT, **other)
    r = sketch_case.build(drawing, p)
    took, bad = time.time() - began, []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    c, lidded = p.shell.clearance, not p.shell.lidless
    for n, s in (("base", r.base), ("lid", r.lid), ("tray", r.tray)):
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid")
    plain = enclosure.build(r.room, r.shell)
    expect(overhang(r.base, UP) - overhang(plain.base, UP) < 0.05, f"base overhang {overhang(r.base, UP):.2f}")
    expect(not lidded or p.shell.slide or overhang(r.lid, UP * -1) - overhang(plain.lid, UP * -1) < 0.05, f"lid overhang {overhang(r.lid, UP * -1):.2f}")
    expect(abs(r.base.BoundBox.ZMin - plain.base.BoundBox.ZMin) < 1e-6, f"the base does not lie flat: {r.base.BoundBox.ZMin:.2f}")
    expect(common(r.base, enclosure_walls(plain, r)) < 0.01, "something comes out of the walls")
    expect(overhang(r.tray, ACROSS) < 0.05, f"tray overhang {overhang(r.tray, ACROSS):.2f}")

    parts = [("tray", r.tray), ("spacers", r.spacers), ("contents", r.contents)]
    for i, (a, s) in enumerate(parts):
        for b, q in (("base", r.base), *((("lid", r.lid),) if lidded else ()), *parts[i + 1 :]):
            v, most = common(s, q), 4 * (6.0 + 2 * p.squeeze) * p.floor * (p.squeeze + 0.02) if p.squeeze and (a, b) == ("tray", "base") else 0.0
            expect(v < most + 0.02 and v >= most / 5, f"{a} and {b} overlap by {v:.2f} of {most:.2f}")
    # It stands on the bottom, the lid keeps it down, and the channels keep it where it is.
    expect(common(moved(r.tray, UP * -0.05), r.base) > 0.5, "the tray does not stand on the bottom")
    top = r.tray.BoundBox.ZMax
    if lidded and not p.shell.sideways:
        expect(common(moved(r.tray, UP * 0.25), r.lid) < 0.02 and common(moved(r.tray, UP * 0.4), r.lid) > 0.5, "the lid does not keep the tray down")
    for d in (V(1, 0, 0), V(-1, 0, 0), V(0, 1, 0), V(0, -1, 0)):
        expect(common(moved(r.tray, d * (c + 0.1)), r.base) > 1.0, f"the tray can move to {tuple(d)}")
    for height in (0.4, 2, 6, 15, 30, 50, top - 3):
        hit = moved(r.tray, UP * height).common(r.base)
        expect(all(min(q.BoundBox.XLength, q.BoundBox.YLength) < (p.squeeze or 0.0) + 0.02 for q in hit.Solids if q.Volume > 0.01), f"the tray jams when lifted {height:g} mm")
        expect(all(common(moved(s, UP * height), r.base) < 0.02 for _n, s in parts[1:]), f"the board or batteries jam when lifted {height:g} mm")
    # The batteries cannot fall out of the tray.
    lay = r.layout
    if wire:
        cells = Part.makeCompound([s for s in r.contents.Solids if min(s.BoundBox.XLength, s.BoundBox.YLength, s.BoundBox.ZLength) > 0.9 * p.cells.diameter])
        for y in lay.ys:
            a = r.turn.multVec(V(0, y, lay.axis))
            one = Part.makeCompound([s for s in cells.Solids if abs(s.CenterOfMass.x - a.x) < 1 and s.CenterOfMass.y > 5])
            expect(common(moved(one, ACROSS * (p.cells.diameter / 2)), r.base) > 0.5, "a battery can leave the tray")
        edge = r.room.face.OuterWire.optimalBoundingBox(False)
        seen = Part.Wire(Part.sortEdges([e.copy() for _n, e in r.sides])[0]).BoundBox
        expect(abs(edge.XMin - r.inside.x0) < 0.1 and abs(seen.XMin - r.inside.x0) + abs(seen.YMax - r.inside.y1) < 1e-4, "the outline has moved")
        expect(name != "in_box" or near_all((r.inside.x0, r.inside.x1, r.inside.y0, r.inside.y1), (-69, -5, -12, 40)), f"the hollow is at {r.inside}")
    else:
        gap = r.inside.y1 - max(r.turn.multVec(V(0, y, lay.axis + p.cells.diameter / 2)).y for y in lay.ys)
        expect(0.05 < gap < p.cells.diameter / 2 or name == "front_low", f"{gap:.1f} mm between the batteries and the wall")
    touches = [
        (n, step)
        for step in ((1, 4, 10, 20, 35, 60, 85) if p.shell.hinged else (0.5, 3, 12)) if lidded and not p.shell.sideways
        for n, s in parts
        if common(in_motion(r.lid, r.lid_motion, turn(step)) if p.shell.hinged else moved(r.lid, UP * step), s) > 0.02
    ]
    expect(not touches, f"the lid touches {touches}")
    # Where the drawing is, and what is seen of it from outside
    there = lambda shape: moved(shape, r.stand).optimalBoundingBox(False)
    plate, flat = there(r.contents.Solids[0]), outline.BoundBox
    off = [plate.XMin - flat.XMin, plate.XMax - flat.XMax, plate.YMin - flat.YMin, plate.YMax - flat.YMax, plate.ZMin, plate.ZMax - p.thickness]
    expect(max(map(abs, off)) < 1e-4, f"the board is not on its sketch {off}")
    for face, (place, lines) in r.faces.items():
        named = dict(lines)
        expect(len(named) == len(lines), f"{face}: names repeat")
        for h in holes if face in ("Front", "Back") else ():
            at = r.stand.multVec(place.multVec(named["Hole_" + h.name].Center))
            expect(abs(at.x - h.x) + abs(at.y - h.y) < 1e-6, f"{face}: {h.name} is misplaced")
        if not (p.shell.slide or p.shell.lidless):
            at, box = place.Base, (r.lid if face == "Top" else plain.base).optimalBoundingBox(False)
            sheet = {"Bottom": at.z - box.ZMin, "Top": at.z - box.ZMax}.get(face, 0.0)
            expect(abs(sheet) < 1e-4, f"{face}: the plane is not on the case")
            for n, axis, value in (("OuterLeft", "x", r.outer.x0), ("InnerRight", "x", r.inside.x1), ("OuterTop", "z", r.shell.roof), ("InnerBottom", "z", 0.0), ("InnerBack", "y", r.inside.y1),
                                   ("Rim", "z", r.shell.split_height), ("BoardLower", "y", 0.0), ("TrayUnderside", "y", r.levels.tray - r.below)):
                if n in named:
                    expect(all(abs(getattr(place.multVec(q), axis) - value) < 1e-6 for q in (named[n].StartPoint, named[n].EndPoint)), f"{face}: {n} is misplaced")
    # What each variant is for
    out = top - r.shell.split_height
    if name in ("usual", "usual_grip", "left", "front", "clips"):
        expect(14.5 < out < 15.6, f"it stands out {out:.1f} mm")
    if name in ("left", "front", "short_end"):
        where = {"left": plate.XMin, "front": plate.YMin, "short_end": plate.XMax}[name]
        back = r.stand.multVec(V(0, 0, top))
        expect(abs(back.y - where if name == "front" else back.x - where) < 1, "another end is at the top")
    if name == "fixed":
        expect(r.rotation == 90 and abs(r.offset[0] - 5) + abs(r.offset[1] + 8) < 1e-6, f"the tray is at {r.rotation}, {r.offset}")
    if name == "low":
        high = float(next(w for w in r.warnings if "turn past" in w).split("split height of ")[1].split()[0])
        for split, larger in ((high, False), (high - 2, True)):
            again = sketch_case.build(drawing, replace(p, split=split))
            expect(any("turn past" in w for w in again.warnings) == larger, f"another split is enough: {split}, {again.size}")
        expect(abs(r.shell.split_height - 30) < 1e-6, "another split height")
    if name == "wanted":
        expect(max(abs(a - b) for a, b in zip(r.size, (80, 60, 90))) < 1e-4, f"not the wanted size {r.size}")
    if name == "beside_opening":
        clear = Part.makeBox(5, 8 - 0.02, 10, V(r.inside.x0 + 0.01, 8.01, 20))
        expect(common(clear, r.base) < 1e-3, "a channel is behind the opening")
    if name == "in_tight":
        expect(out < 14, f"it stands out {out:.1f} mm, although the lid needs room")
    if name == "in_box_opening":
        expect(common(Part.makeBox(11.9, 9, 9.9, V(-50, r.inside.y1 - 9.05, 20)), r.base) < 1e-3, "a rib is behind the opening")
    told = WARNED.get(name)
    expect(any(told in w for w in r.warnings) if told else not r.warnings, "another note is expected" if told else "should need no notes")
    print(f"{'FAIL' if bad else 'ok  '} {name} {' x '.join(f'{v:.1f}' for v in r.size)} out {out:.1f} {took:.1f}+{time.time() - began - took:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


def enclosure_walls(plain, r):
    """Everything around the plain base, next to what stands on its floor"""
    box = plain.base.BoundBox
    box.enlarge(20)
    around = Part.makeBox(box.XLength, box.YLength, r.shell.split_height, V(box.XMin, box.YMin, 0))
    return around.cut(Part.makeCompound([plain.base, r.room.face.extrude(UP * 500) if hasattr(r.room, "face") else r.inside.block(0, 500)]))


def near_all(some, others):
    return max(abs(a - b) for a, b in zip(some, others)) < 1e-4


def refused(text, plan=(None, None), on=TALL, **changes):
    """What is not possible, and says so"""
    def run():
        d = drawn(*on, plan[0])
        d.plan = plan[1]
        p = bo.BoardParams(cells=params("AA", count=2), shell=shell(), **{"layout": bo.UPRIGHT, **LOOSE, **changes})
        try:
            sketch_case.build(d, p)
        except sketch_case.CaseError as exc:
            print("ok  " if text in str(exc) else "FAIL", exc)
            return text in str(exc)
        print("FAIL not refused", changes)
        return False

    return run


if started(__file__):
    refusals = {
        "snaps": refused("only ribs", squeeze=None), "posts": refused("one unit", route=bo.POSTS),
        "aside": refused("mm to the left", plan=box(-32, 32, -12, 40, off=12)),
        "small": refused("along the board", plan=box(-26, 26, -12, 30)),
        "other_side": refused("faces the left or right side", on=WIDE, plan=box(-32, 32, -12, 40)),
        "parallel": refused("perpendicular", plan=(IN_BOX[0], None)),
        "other_end": refused("Upper end cannot be Left", plan=IN_BOX, up="Left"),
        "flat": refused("Stacked, upright", plan=IN_BOX, layout=bo.STACKED, squeeze=None),
    }
    run_checks([(name, refusals.get(name) or (lambda name=name: check(name))) for name in chosen("VARIANTS", [*VARIANTS, *refusals])])
