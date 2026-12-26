# SPDX-License-Identifier: MIT
"""Board case checks.  Run: freecadcmd tests/test_board.py  (VARIANTS=a,b limits)."""

import os
import sys
import time
import traceback
from dataclasses import replace

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
os.environ["HELPERS"] = os.environ["BATTERY_HELPERS"] = "1"

import FreeCAD as App
import Part
from test_battery import params
from test_geometry import common, moved, overhang

from freecad.snapfitcase import board as bo
from freecad.snapfitcase import geometry as g

V = App.Vector
UP = V(0, 0, 1)
N06 = dict(nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4)
HOOKS = dict(hooks=True)
SPRING = dict(hooks=True, spring=True)


def board(w, h, inset, d=3.2, more=(), corners=4):
    """A rectangular board with mounting holes near its corners, away from the origin."""
    at = lambda x, y: V(x + 12, y - 7, 0)
    points = [at(0, 0), at(w, 0), at(w, h), at(0, h)]
    spots = [(inset, inset), (w - inset, inset), (w - inset, h - inset), (inset, h - inset)][:corners] + list(more)
    return Part.makePolygon(points + points[:1]), [bo.Hole(f"g{i}", at(x, y).x, at(x, y).y, d) for i, (x, y) in enumerate(spots, 5)]


def shell(**kw):
    p = dict(total_height=0, split_height=0, nozzle=0.4, layer=0.2, side=2.0, bottom=1.2, top=1.2, gasket=0.0, clearance=0.15,
             engagement=0.4, tab_width=12.0, tab_spacing=40.0, teardrop=True)
    return g.Params(**{**p, **kw})


# name: (board, battery type, number of batteries, shell, other parameters)
VARIANTS = {
    "usual": (board(70, 50, 3.5), "AA", 2, {}, {}),
    "usual_nuts": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6), dict(nuts=True)),
    "hooks": (board(70, 50, 3.5), "AA", 2, dict(gasket=1.6, **HOOKS), {}),
    "hooks_slots": (board(80, 60, 4), "AA", 3, dict(slots=True, **HOOKS), {}),
    "springs": (board(70, 50, 3.5), "AA", 2, SPRING, {}),
    "springs_slots": (board(90, 60, 4), "18650", 2, dict(gasket=1.6, slots=True, **SPRING), {}),
    "clips": (board(70, 50, 3.5), "AA", 2, dict(clips=True, gasket=1.6), {}),
    "n06": (board(80, 60, 4), "AA", 2, N06, {}),
    "n06_nuts_spring": (board(80, 60, 4), "AA", 2, dict(**N06, **SPRING), dict(nuts=True)),
    # Little room
    "tight": (board(60, 40, 3), "AA", 2, {}, {}),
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
    "wanted_size": (board(60, 40, 3), "AA", 2, {}, dict(length_total=90, width_total=70)),
    "fixed": (board(100, 80, 4), "AA", 2, {}, dict(rotation=90, x=15.0, y=0.0)),
    "deep": (board(70, 50, 3.5), "AA", 2, HOOKS, dict(above=30.0, below=20.0, split=30.0)),
    "no_tabs": (board(70, 50, 3.5), "AA", 2, {}, dict(above=6.0)),
}


def check(name, spec):
    t0 = time.time()
    (outline, holes), kind, count, sh, other = spec
    cells = params(kind, count=count)
    if name == "no_tabs":
        cells = replace(cells, tab_length=0.0)
    p = bo.BoardParams(cells=cells, shell=shell(**sh), **other)
    r = bo.build(outline, holes, p, [(f"g{i}", e) for i, e in enumerate(outline.Edges, 1)])
    took = time.time() - t0
    bad = []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    for n, s in (("base", r.base), ("lid", r.lid), ("tray", r.tray), ("gasket", r.gasket)):
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid")
    e, c = p.shell.engagement, p.shell.clearance
    # Overhangs of the outline case's own parts are its tests' business; here what was added.
    plain = g.build(r.ring, r.shell)
    expect(overhang(r.base, UP) - overhang(plain.base, UP) < 0.05, f"base overhang {overhang(r.base, UP):.2f}")
    expect(overhang(r.tray, UP) < 0.05, f"tray overhang {overhang(r.tray, UP):.2f}")

    unit = [("tray", r.tray), ("spacers", r.spacers), ("contents", r.contents)]
    for i, (a, s) in enumerate(unit):
        for b, q in (("base", r.base), ("lid", r.lid), *unit[i + 1 :]):
            v = common(s, q)
            expect(v < 0.02, f"{a} and {b} overlap by {v:.2f}")
    # Pressed down it rests on the ribs, pulled up the fingers hold it, and it cannot shift.
    expect(common(moved(r.tray, UP * -0.05), r.base) > 0.3 * len(r.ribs), "ribs do not carry the tray")
    expect(common(moved(r.tray, UP * (e + 0.15)), r.base) > 0.05 * len(r.fingers), "fingers do not hold the tray")
    for d in (V(1, 0, 0), V(0, 1, 0)):
        for sign in (-1, 1):
            expect(common(moved(r.tray, d * sign * (c + 0.1)), r.base) > 0.5, "tray is loose")
    # Lifted out, only the teeth of the fingers touch, no deeper than they bend.
    height = r.levels["total"] + 5
    x0, x1, y0, y1 = r.inside
    for d in [0.7, 1.5, 3, 6] + [height * k / 8 for k in range(2, 9)]:
        hit = moved(r.tray, UP * d).common(r.base)
        for q in hit.Solids:
            deep = min(q.BoundBox.XLength, q.BoundBox.YLength)
            expect(q.Volume < 0.01 or deep < e + 0.02, f"tray jams {deep:.2f} mm deep when lifted {d:.1f}")
        for n, s in unit[1:]:
            expect(common(moved(s, UP * d), r.base) < 0.02, f"{n} jams when lifted {d:.1f}")
    # Screws and batteries
    for f in r.fixings:
        spot = V(f.hole.x, f.hole.y, r.levels["tray"])
        above = Part.makeCylinder(f.pocket, 60, spot + UP * (f.top + 0.05))
        expect(common(above, r.tray) < 0.02, f"no way in for the nut or insert at {f.hole.name}")
        seat = Part.makeCylinder(f.across - 0.1, f.seat, spot).cut(Part.makeCylinder(f.bore + 0.05, f.seat, spot))
        expect(common(seat, r.tray) > 0.98 * seat.Volume, f"no seat for the nut or insert at {f.hole.name}")
        grip = Part.makeCylinder(f.boss, f.top - f.seat, spot + UP * f.seat).cut(Part.makeCylinder(f.pocket, f.top, spot))
        expect(common(grip, r.tray) > 0.35 * grip.Volume, f"little plastic around the nut or insert at {f.hole.name}")
        expect(f.tip >= f.least - 1e-6, "screw too short")
    lay = r.layout
    for y in lay.ys:
        cell = Part.makeCylinder(p.cells.diameter / 2, p.cells.length - 2 * p.cells.nub - 1, V(-p.cells.length / 2 + 0.5 + p.cells.nub, y, lay.axis), V(1, 0, 0))
        for d in (0, 1, 3, 7, 15, 40):
            q = cell.copy()
            q.Placement = r.turn.multiply(App.Placement(UP * d, App.Rotation())).multiply(q.Placement)
            expect(common(q, r.tray) < 0.02 or d == 0 and common(q, r.tray) < 0.05, f"battery at {y:.1f} stuck at {d}")
    # The lid opens without touching what is inside.
    for step in (1, 2, 4, 8, 15, 30, 60, 85) if p.shell.hooks else (0.5, 2, 5, 12, 30):
        q = r.lid.copy()
        if p.shell.hooks:
            q.Placement = r.lid_motion.multiply(App.Placement(V(), App.Rotation(UP, step))).multiply(r.lid_motion.inverse()).multiply(q.Placement)
        else:
            q.translate(UP * step)
        for n, s in unit:
            expect(common(q, s) < 0.02, f"lid hits {n} when opened by {step}: {common(q, s):.2f}")
    # Lines to refer to
    for face, (place, lines) in r.faces.items():
        names = [n for n, _l in lines]
        expect(len(set(names)) == len(names), f"{face}: names repeat")
        normal = place.Rotation.multVec(UP)
        ends = [normal.dot(v.Point) for s in ((r.lid,) if face == "Top" else (r.base,)) for f in s.Faces for v in f.Vertexes if abs(f.normalAt(0, 0).dot(normal)) > 0.999]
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
    if name in ("usual", "usual_nuts", "large", "pi"):
        expect(r.raised == 0 and len(r.warnings) == 0, "should need no notes")
    if name in ("tight", "small", "middle_nuts"):
        expect(r.raised > 0 and any("raised" in w for w in r.warnings), "should be raised, with a note")
    if name == "fixed":
        expect(r.rotation == 90 and abs(r.offset[0] - 15) < 1e-6, "tray not where it was put")
    if name == "wanted_size":
        expect(abs(r.size[0] - 90) < 1e-6 and abs(r.size[1] - 70) < 1e-6, "not the wanted size")
    if name == "deep":
        expect(any("Split height" in w for w in r.warnings), "should note the split height")
    print(f"{'FAIL' if bad else 'ok  '} {name} {' x '.join(f'{v:.1f}' for v in r.size)} rot={r.rotation} raised={r.raised} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


def main():
    good = True
    for name in os.environ.get("VARIANTS", ",".join(VARIANTS)).split(","):
        try:
            good &= check(name, VARIANTS[name])
        except g.CaseError as exc:
            good = False
            print(f"REFUSED {name}: {exc}")
        except Exception:
            good = False
            print(f"CRASH {name}")
            traceback.print_exc(file=sys.stdout)
        sys.stdout.flush()
    print("ALL OK" if good else "SOME FAILED")


main()
