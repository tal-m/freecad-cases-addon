# SPDX-License-Identifier: MIT
"""Checks of cases with the batteries beside the board.  Run: freecadcmd tests/test_beside.py  (VARIANTS=a,b limits)."""

import math
import os
import sys
import time
import traceback
from dataclasses import replace

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
os.environ["HELPERS"] = os.environ["BATTERY_HELPERS"] = os.environ["BOARD_HELPERS"] = "1"

import FreeCAD as App
import Part
from test_battery import CLOSURES, params
from test_board import CATCH, FLUSH, HOOKS, INSIDE, N06, SCREWS, SPRING, board, drawn, inside_snaps, inside_springs, lid_screws_fit, nut_goes_in, shell, sunk_roof
from test_geometry import common, moved, overhang

from freecad.snapfitcase.geometry import boards, enclosure, sketch_case
from freecad.snapfitcase.geometry.solids import CaseError

V, UP = App.Vector, App.Vector(0, 0, 1)
ONE, TWO = dict(layout=boards.ONE_LID), dict(layout=boards.TWO_LIDS)
USUAL = board(70, 50, 3.5)


def at(side, toward):
    return dict(battery_side=side, toward=toward)


# name: (board, battery type, number of batteries, shell, other parameters, for the battery lid)
VARIANTS = {
    "one": (USUAL, "AA", 2, {}, ONE, {}),
    "one_gasket": (USUAL, "AA", 3, dict(gasket=1.6), ONE, {}),
    "one_hooks": (USUAL, "AA", 2, dict(gasket=1.6, **HOOKS), ONE, {}),
    "one_pins": (USUAL, "AA", 2, dict(gasket=1.6, pins=True, **HOOKS), ONE, {}),
    "one_slots": (USUAL, "AA", 2, dict(slots=True, **SPRING), ONE, {}),
    "one_springs": (USUAL, "AA", 2, SPRING, dict(**ONE, nuts=True), {}),
    "one_clips": (USUAL, "AA", 1, dict(clips=True, gasket=1.6), ONE, {}),
    "one_n06": (board(80, 60, 4), "AA", 2, N06, ONE, {}),
    "one_screws": (USUAL, "AA", 2, dict(gasket=1.6, screws=True), ONE, {}),
    "one_high": (USUAL, "AA", 2, {}, dict(**ONE, nuts=True, below=16.0), {}),
    "two_high": (USUAL, "AA", 2, {}, dict(**TWO, below=16.0), {}),
    "one_in": (USUAL, "AA", 2, dict(slots_inside=True, **INSIDE), ONE, {}),
    "two_in": (USUAL, "AA", 2, dict(gasket=1.6, slots_inside=True, **INSIDE), TWO, dict(lid="in_snap")),
    "two_in_toward": (USUAL, "AA", 3, INSIDE, dict(**TWO, toward=True, length_total=130, width_total=80), dict(lid="in_snap")),
    "one_catch": (USUAL, "AA", 2, CATCH, ONE, {}),
    "two_catch": (USUAL, "AA", 2, dict(gasket=1.6, slots_inside=True, **CATCH), TWO, dict(lid="in_catch")),
    "one_compact": (USUAL, "AA", 2, SCREWS, ONE, {}),
    "one_flush": (USUAL, "AA", 2, dict(gasket=1.6, **FLUSH), ONE, {}),
    "one_flush_wanted": (USUAL, "AA", 2, FLUSH, dict(**ONE, length_total=130, width_total=80), {}),
    "two_flush": (USUAL, "AA", 2, FLUSH, TWO, dict(lid="screws")),
    "two_flush_wanted": (USUAL, "AA", 2, FLUSH, dict(**TWO, length_total=130, width_total=80), {}),
    "one_lip": (USUAL, "AA", 2, dict(lip=1.2), ONE, {}),
    "two_lip": (USUAL, "AA", 2, dict(lip=1.2), TWO, {}),
    "two_lip_in": (USUAL, "AA", 2, dict(lip=1.2, slots_inside=True, **INSIDE), TWO, dict(lid="in_snap")),
    "one_corner": (USUAL, "AA", 2, dict(gasket=1.6, corner=4.0), ONE, {}),
    "one_corner_small": (USUAL, "AA", 2, dict(corner=0.5, **HOOKS), ONE, {}),
    "two_corner": (USUAL, "AA", 2, dict(corner=4.0), TWO, {}),
    "one_height": (USUAL, "AA", 2, {}, dict(**ONE, height_total=60), {}),
    "two_height": (USUAL, "AA", 2, {}, dict(**TWO, height_total=60), {}),
    "one_long": (board(40, 30, 3), "18650", 1, {}, ONE, {}),
    "one_flat": (USUAL, "AA", 2, {}, dict(**ONE, above=3.0), {}),
    "one_d": (board(120, 80, 5, 4.3), "D", 2, {}, dict(**ONE, nuts=True), {}),
    "one_nearly": (board(62, 50, 3.5), "AA", 2, {}, dict(**ONE, **at("Back", False)), {}),
    "one_wanted": (USUAL, "AA", 2, {}, dict(**ONE, length_total=130, width_total=80), {}),
    "one_parallel": (USUAL, "AAA", 4, {}, ONE, dict(parallel=True)),
    "one_bare": (USUAL, "AA", 2, {}, ONE, dict(channels=False)),
    **{f"one_{side}_{int(t)}".lower(): (USUAL, "AA", 3, {}, dict(**ONE, **at(side, t)), {}) for side in boards.SIDES for t in (False, True)},
    "two": (USUAL, "AA", 2, {}, TWO, {}),
    "two_gasket": (USUAL, "AA", 2, dict(gasket=1.6, **HOOKS), TWO, dict(lid="screws")),
    "two_hooks": (USUAL, "AA", 2, HOOKS, TWO, dict(lid="in_catch")),
    "two_pins": (USUAL, "AA", 2, dict(pins=True, **HOOKS), TWO, dict(lid="in_catch")),
    "two_pins_toward": (USUAL, "AA", 3, dict(pins=True, **SPRING), dict(**TWO, toward=True), dict(lid="in_snap")),
    "two_slots": (USUAL, "AA", 2, dict(slots=True, **SPRING), TWO, dict(lid="in_snap")),
    "two_side1": (USUAL, "AA", 2, dict(hinge_side=1, **SPRING), TWO, dict(lid="out_snap")),
    "two_slide_screw": (USUAL, "AA", 2, {}, TWO, dict(lid="slide_screw")),
    "two_hinge_screw": (USUAL, "AA", 2, {}, TWO, dict(lid="hinge_screws")),
    "two_nuts": (USUAL, "AA", 2, {}, dict(**TWO, nuts=True), dict(lid="screws", nuts=True)),
    "two_screws_toward": (USUAL, "AA", 3, {}, TWO, dict(lid="screws")),
    "two_screws": (USUAL, "AA", 2, dict(screws=True), TWO, {}),
    "two_screws_both": (USUAL, "AA", 2, dict(screws=True, gasket=1.6), dict(**TWO, toward=True), dict(lid="screws")),
    "two_n06": (board(80, 60, 4), "AA", 2, N06, TWO, {}),
    "two_behind": (USUAL, "AAA", 2, dict(gasket=1.6, **SPRING), dict(**TWO, nuts=True), {}),  # wires pass behind a post
    "two_long": (board(40, 30, 3), "18650", 1, {}, TWO, {}),
    "two_d": (board(120, 80, 5, 4.3), "D", 2, {}, TWO, {}),
    "two_nearly": (board(62, 50, 3.5), "AA", 2, {}, dict(**TWO, **at("Back", False)), {}),
    "two_wanted": (USUAL, "AA", 2, {}, dict(**TWO, length_total=130, width_total=80), {}),
    "two_bare": (USUAL, "AA", 2, {}, TWO, dict(channels=False)),
    **{f"two_{side}_{int(t)}".lower(): (USUAL, "AA", 3, {}, dict(**TWO, **at(side, t)), {}) for side in boards.SIDES for t in (False, True)},
    **{f"two_{side}_{int(t)}_hinge".lower(): (USUAL, "AA", 2, SPRING, dict(**TWO, **at(side, t)), dict(lid="in_catch")) for side, t in (("Right", True), ("Back", False), ("Front", True))},
}


def opened(shape, motion, hinged, step):
    q = shape.copy()
    move = App.Placement(V(), App.Rotation(UP, step)) if hinged else App.Placement(UP * step, App.Rotation())
    q.Placement = motion.multiply(move).multiply(motion.inverse()).multiply(q.Placement)
    return q


def check(name, spec):
    t0 = time.time()
    (outline, holes), kind, count, sh, other, more = spec
    more = dict(dict(channels=True, lid="slide", nuts=False), **more)
    lid = {**CLOSURES[more.pop("lid")], "nuts": more.pop("nuts")}
    cells = replace(params(kind, count=count), tab_length=0.0, **more)
    walls = shell(**sh)
    of_batteries = {**dict.fromkeys(("hooks", "spring", "inside_snap", "inside_spring", "screws", "clips"), False), "screw_place": walls.screw_place, **lid}
    p = boards.BoardParams(cells=cells, shell=walls, battery_shell=replace(walls, **of_batteries), **other)
    r = sketch_case.build(drawn(outline, holes), p)
    took = time.time() - t0
    bad = []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    two, hooks = p.layout == boards.TWO_LIDS, p.shell.hooks
    lids = [("lid", r.lid, r.lid_motion, hooks)]
    if two:
        lids.append(("battery lid", r.battery_lid, r.battery_lid_motion, p.battery_shell.hooks))
    parts = [("base", r.base), *((n, s) for n, s, _m, _h in lids)] + ([("gasket", r.gasket)] if p.shell.gasket else [])
    for n, s in parts:
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid")
    for i, (a, s) in enumerate(parts[: 1 + len(lids)] + [("contents", r.contents)]):
        for b, q in (parts[: 1 + len(lids)] + [("contents", r.contents)])[i + 1 :]:
            v = common(s, q)
            expect(v < 0.05, f"{a} and {b} overlap by {v:.2f}")
    low = min(s.BoundBox.ZMin for _n, s in parts)
    expect(abs(low + p.shell.bottom) < 1e-6, f"something is below the bottom: {low:.2f}")

    # Printing: nothing hangs in the air that does not in the outline and battery cases themselves
    plain = enclosure.build(r.inside, r.shell)
    known = overhang(plain.base, UP)
    if two:
        known += overhang(r.battery_box.base, UP)
    sunk = sum(sunk_roof(p, f) for f in r.fixings)
    expect(overhang(r.base, UP) < known + sunk + 0.1, f"base overhang {overhang(r.base, UP):.2f}, not {known + sunk:.2f}")
    expect(overhang(r.lid, UP * -1) < overhang(plain.lid, UP * -1) + 0.1, "lid overhang")

    # The board rests on its posts, and it and the batteries come out when the lids are off.
    rest = common(moved(r.contents.Solids[0], UP * -0.05), r.base)
    expect(rest > 0.15 * len(r.fixings), f"posts do not carry the board {rest:.2f}")
    expect(not p.nuts or all(nut_goes_in(p, f, r) for f in r.fixings), "no way in for a nut")
    for d in (0.5, 2, 6, 15, 40):
        expect(common(moved(r.contents.Solids[0], UP * d), r.base) < 0.02, f"board jams when lifted {d}")
    lay = r.layout
    turn = lambda s, up=0.0: moved(s.transformed(r.turn.toMatrix(), True), UP * up)
    for y in lay.ys:
        cell = Part.makeCylinder(cells.diameter / 2, cells.length - 2 * cells.nub - 1, V(-cells.length / 2 + 0.5 + cells.nub, y, lay.axis), V(1, 0, 0))
        for d in (0, 1, 3, 7, 15, 40):
            expect(common(turn(cell, d), r.base) < 0.05, f"battery at {y:.1f} stuck at {d}")
        if not two:  # the lid keeps it down
            expect(common(turn(cell, 1.2), r.lid) > 0.05, "battery is loose under the lid")
    # Each lid opens, whatever the other does
    for i, (n, s, motion, hinged) in enumerate(lids):
        for step in (1, 2, 4, 8, 15, 30, 60, 85) if hinged else (0.5, 2, 5, 12, 30):
            q = opened(s, motion, hinged, step)
            expect(common(q, r.contents) < 0.05, f"{n} hits the contents when opened by {step}: {common(q, r.contents):.2f}")
            if two:
                expect(common(q, lids[1 - i][1]) < 0.02, f"{n} hits the other lid when opened by {step}")
                put = r.turn * r.battery_box.turn.inverse()
                other_half = r.battery_box.base.transformed(put.toMatrix(), True) if i == 0 else plain.base
                expect(common(q, other_half) < 0.02, f"{n} hits the other half when opened by {step}")

    # A wire can go from the contacts to the board, and nothing else opens the wall.
    if lay.channels:
        # At the inside of the wall, in the middle of the trench, and at the height of the hole or notch
        z = 1.8 if two else lay.walls - 1.2
        start = V(lay.x0 - 0.01, 0, z) if r.toward else V(-(lay.back + lay.backing + lay.duct / 2), lay.y0 - 0.01, z)
        out, side = (V(-1, 0, 0), V(0, 1, 0)) if r.toward else (V(0, -1, 0), V(1, 0, 0))
        r0, a, way = r.inside, r.turn.multVec(start), r.turn.Rotation.multVec(out)
        far = {(-1, 0): a.x - r0.x1, (1, 0): r0.x0 - a.x, (0, -1): a.y - r0.y1, (0, 1): r0.y0 - a.y}[round(way.x), round(way.y)] if two else 1.2
        reach = far + (1.2 if name in ("two_behind", "one_high") else 3.5)
        wires = [Part.makeCylinder(0.35 * cells.wire, reach, start, out + side * (k / 16)) for k in range(-16, 17)]
        ends = [r.turn.multVec(start + (out + side * (k / 16)).normalize() * reach) for k in range(-16, 17)]
        inside = [r0.x0 < q.x < r0.x1 and r0.y0 < q.y < r0.y1 for q in ends]
        expect(any(ok and common(turn(wire), r.base) < 0.01 for ok, wire in zip(inside, wires)), "no way for the wires to the board")
    if p.shell.inside_snap:
        inside_snaps(r, p, expect)
    if p.shell.inside_spring:
        inside_springs(r, p, expect)
    if p.shell.screws:
        lid_screws_fit(r, p, expect)
    b = r.base.BoundBox
    expect(b.XLength > r.size[0] - 1e-4 and b.YLength > r.size[1] - 1e-4, "case is smaller than its size")
    expect(not any("The case" in w for w in r.warnings), "note about a size that nobody asked for")
    if name.endswith("wanted"):
        expect(abs(r.size[0] - 130) < 1e-4 and abs(r.size[1] - 80) < 1e-4, f"not the wanted size {r.size}")
    if name.endswith("_height"):
        expect(abs(r.size[2] - 60) < 1e-4, f"not the wanted height {r.size}")
    for f in r.fixings:
        expect(p.below + p.thickness - f.head_at == 0 and f.length >= f.shortest - 1e-6, "screw does not fit")
    # Planes on the outside
    for face, (place, lines) in r.faces.items():
        names = [n for n, _l in lines]
        expect(len(set(names)) == len(names), f"{face}: names repeat")
        normal, body = place.Rotation.multVec(UP), r.lid if face == "Top" else r.base
        ends = [normal.dot(f.CenterOfMass) for f in body.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).dot(normal) > 0.999]
        expect(any(abs(normal.dot(place.Base) - k) < 1e-4 for k in ends), f"{face} plane is not on the case")
    if name in ("one", "two"):
        expect(not r.warnings, "should need no notes")
    where = f"{r.battery_side} {'toward' if r.toward else 'along'}"
    print(f"{'FAIL' if bad else 'ok  '} {name} {' x '.join(f'{v:.1f}' for v in r.size)} {where} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


def main():
    good = True
    for name in os.environ.get("VARIANTS", ",".join(VARIANTS)).split(","):
        try:
            good &= check(name, VARIANTS[name])
        except CaseError as exc:
            good = False
            print(f"REFUSED {name}: {exc}")
        except Exception:
            good = False
            print(f"CRASH {name}")
            traceback.print_exc(file=sys.stdout)
        sys.stdout.flush()
    print("ALL OK" if good else "SOME FAILED")


main()
