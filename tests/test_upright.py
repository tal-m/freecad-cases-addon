# SPDX-License-Identifier: MIT
"""Checks of cases in which the board and the batteries stand upright.  Run: freecadcmd tests/test_upright.py  (VARIANTS=a,b limits)."""

import time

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
WARNED = {"small_board": "raised", "big_cell": "beyond the board", "low": "turn past", "too_low": "guide the board", "high": "hard to pull", "cover": "hard to pull", "slide": "hard to pull", "open": "Without a lid", "beside_plug": "slide in"}


def check(name):
    (outline, holes), kind, count, sh, other = VARIANTS[name]
    began = time.time()
    p = bo.BoardParams(cells=params(kind, count=count), shell=shell(**sh), layout=bo.UPRIGHT, **other)
    r = sketch_case.build(drawn(outline, holes), p)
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
    expect(overhang(r.tray, ACROSS) < 0.05, f"tray overhang {overhang(r.tray, ACROSS):.2f}")

    parts = [("tray", r.tray), ("spacers", r.spacers), ("contents", r.contents)]
    for i, (a, s) in enumerate(parts):
        for b, q in (("base", r.base), *((("lid", r.lid),) if lidded else ()), *parts[i + 1 :]):
            v, most = common(s, q), 4 * 6.0 * p.floor * (p.squeeze + 0.02) if p.squeeze and (a, b) == ("tray", "base") else 0.0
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
    gap = r.inside.y1 - max(r.turn.multVec(V(0, y, lay.axis + p.cells.diameter / 2)).y for y in lay.ys)
    expect(0.05 < gap < p.cells.diameter / 2, f"{gap:.1f} mm between the batteries and the wall")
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
        expect(abs(r.shell.split_height - 30) < 1e-6, "another split height")
    if name == "wanted":
        expect(max(abs(a - b) for a, b in zip(r.size, (80, 60, 90))) < 1e-4, f"not the wanted size {r.size}")
    if name == "beside_opening":
        clear = Part.makeBox(5, 8 - 0.02, 10, V(r.inside.x0 + 0.01, 8.01, 20))
        expect(common(clear, r.base) < 1e-3, "a channel is behind the opening")
    told = WARNED.get(name)
    expect(any(told in w for w in r.warnings) if told else not r.warnings, "another note is expected" if told else "should need no notes")
    print(f"{'FAIL' if bad else 'ok  '} {name} {' x '.join(f'{v:.1f}' for v in r.size)} out {out:.1f} {took:.1f}+{time.time() - began - took:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


def refused(text, **changes):
    """What is not possible, and says so"""
    def run():
        p = bo.BoardParams(cells=params("AA", count=2), shell=shell(), layout=bo.UPRIGHT, **{**LOOSE, **changes})
        try:
            sketch_case.build(drawn(*TALL), p)
        except sketch_case.CaseError as exc:
            print("ok  " if text in str(exc) else "FAIL", exc)
            return text in str(exc)
        print("FAIL not refused", changes)
        return False

    return run


if started(__file__):
    refusals = {"snaps": refused("only ribs", squeeze=None), "posts": refused("one unit", route=bo.POSTS)}
    run_checks([(name, refusals.get(name) or (lambda name=name: check(name))) for name in chosen("VARIANTS", [*VARIANTS, *refusals])])
