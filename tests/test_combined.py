# SPDX-License-Identifier: MIT
"""Every closure with everything that can be in a case from a sketch.  Run: freecadcmd tests/test_combined.py  (WHAT=, CLOSURES= limit)."""

import math
import os
import sys
import time
import traceback
from dataclasses import replace

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
for name in ("HELPERS", "BATTERY_HELPERS", "BOARD_HELPERS"):  # the other tests' functions, without running them
    os.environ[name] = "1"

import FreeCAD as App
import Part
from test_battery import params
from test_board import board, drawn, shell
from test_geometry import common, moved, overhang, poly

from freecad.snapfitcase import naming
from freecad.snapfitcase.geometry import boards, enclosure, sketch_case
from freecad.snapfitcase.geometry.outline import Outline
from freecad.snapfitcase.geometry.solids import CaseError

V = App.Vector
UP = V(0, 0, 1)
HINGE = dict(hooks=True, lip=1.2)
CLOSURES = {
    "snaps": dict(gasket=1.6), "clips": dict(clips=True, gasket=1.6), "latch": dict(gasket=1.6, **HINGE),
    "draw": dict(gasket=1.6, draw_latch=True, latch_on_base=True, **HINGE), "spring": dict(spring=True, **HINGE),
    "in_snap": dict(inside_snap=True, **HINGE), "in_spring": dict(inside_spring=True, slots_inside=True, **HINGE),
    "out_snap": dict(outside_snap=True, **HINGE), "hinge_screws": dict(hinge_screws=True, **HINGE),
    "slide": dict(slide=True), "slide_screw": dict(slide=True, slide_screw=True), "cover": dict(cover=True, grip=2.5), "cover_gasket": dict(cover=True, gasket=1.6),
    "drawer": dict(cover=True, drawer=True), "screws": dict(screws=True, lip=1.2), "open": dict(lidless=True),
    "screws_wall": dict(screws=True, screw_place="Through the wall"), "screws_in": dict(screws=True, screw_place="Inside"),
    "hinge_screws_wall": dict(hinge_screws=True, screw_place="Through the wall", **HINGE),
    "hinge_screws_in": dict(hinge_screws=True, screw_place="Inside", **HINGE),
}
BIG = lambda: poly((-20, -15), (125, -15), (125, 85), (-20, 85))
SMALL_ELL = lambda: poly((-25, -20), (100, -20), (100, 70), (40, 70), (40, 90), (-25, 90))
PLAIN = lambda: poly((0, 0), (100, 0), (100, 60), (0, 60))
BARE = board(60, 40, 3.5)
# name: (Drawing, layout, other parameters)
WHAT = {
    "empty": (lambda: drawn(None, outline=PLAIN()), boards.ALONE, dict(above=30.0)),
    "tray": (lambda: drawn(None, outline=PLAIN()), boards.STACKED, dict(above=20.0)),
    "tray_screwed": (lambda: drawn(None, outline=PLAIN()), boards.STACKED, dict(above=20.0, holder=2.0)),
    "tray_round": (lambda: drawn(None, outline=_circle(48)), boards.STACKED, dict(above=20.0)),
    "lying": (lambda: drawn(None, outline=PLAIN()), boards.LYING, {}),
    "lying_round": (lambda: drawn(None, outline=_circle(48)), boards.LYING, dict(height_total=40.0)),
    "alone": (lambda: drawn(*BARE), boards.ALONE, dict(above=10.0)),
    "on_lid": (lambda: drawn(*BARE), boards.ALONE, dict(above=10.0, on_lid=True)),
    "stacked": (lambda: drawn(*BARE), boards.STACKED, {}),
    "one_lid": (lambda: drawn(*BARE), boards.ONE_LID, {}),
    "two_lids": (lambda: drawn(*BARE), boards.TWO_LIDS, dict(battery_shell=shell(screws=True))),
    "in_alone": (lambda: drawn(*BARE, BIG()), boards.ALONE, dict(above=10.0)),
    "in_on_lid": (lambda: drawn(*BARE, SMALL_ELL()), boards.ALONE, dict(above=10.0, on_lid=True)),
    "in_stacked": (lambda: drawn(*BARE, BIG()), boards.STACKED, {}),
    "in_least": (lambda: drawn(*BARE, BIG()), boards.STACKED, dict(least_tray=True)),
    "in_taper": (lambda: drawn(*board(70, 50, 3.5), poly((9, -10), (85, -10), (85, 52), (9, 46))), boards.STACKED, dict(least_tray=True)),
    "in_tight": (lambda: drawn(*board(70, 50, 3.5), poly((11, -8), (83, -8), (83, 44), (11, 44))), boards.STACKED, {}),
    "in_posts": (lambda: drawn(*BARE, BIG()), boards.STACKED, dict(route=boards.POSTS)),
    "in_one_lid": (lambda: drawn(*BARE, BIG()), boards.ONE_LID, {}),
    "in_ell_beside": (lambda: drawn(*BARE, SMALL_ELL()), boards.ONE_LID, {}),
    "same_posts": (lambda: drawn(*board(90, 70, 4), board(90, 70, 4)[0]), boards.STACKED, dict(route=boards.POSTS)),
    "same_alone": (lambda: drawn(*BARE, BARE[0]), boards.ALONE, dict(above=10.0)),
    "wanted": (lambda: drawn(*BARE), boards.ALONE, dict(above=10.0, length_total=150.0, width_total=110.0, height_total=60.0)),
}


def _circle(radius):
    return Part.Wire(Part.makeCircle(radius))


def refused(p, drawing):
    """Whether these do not go together."""
    s = p.shell
    if p.layout == boards.TWO_LIDS and (s.clips or s.cover or s.slide):
        return "two lids"
    if p.on_lid and (s.slide or s.drawer or s.lidless):
        return "carry the board"
    if drawing.outline and not enclosure.suits(Outline(drawing.outline), s):
        return " "
    return ""


def ways(r):
    """The lid on its way."""
    motion = r.lid_motion
    if r.shell.hooks:
        for angle in (2, 5, 10, 20, 40, 80):
            yield f"by {angle} degrees", motion * App.Placement(V(), App.Rotation(UP, angle)) * motion.inverse()
    else:
        for far in (1, 3, 8, 20, 50, 90):
            yield f"by {far} mm", motion * App.Placement(UP * far, App.Rotation()) * motion.inverse()


def held_evenly(what, r, expect):
    """The batteries are not turned, and what holds the tray is symmetric, or missing with a warning."""
    expect(r.rotation % 90 == 0, f"the batteries are turned by {r.rotation}")
    tight = what == "in_tight"
    expect(tight == any("not enough room around the board" in str(w) for w in r.warnings), "warning about the snaps")
    expect((len(r.ribs), len(r.fingers)) == ((0, 0) if tight else (4, 2)), f"{len(r.ribs)} ribs, {len(r.fingers)} snaps")
    if what in ("in_stacked", "in_least"):
        middle = r.shape.bounds.centre
        for spots in (r.ribs, r.fingers):
            at = [s.wall.point(s.middle, 0, 0) - V(middle.x, middle.y) for s in spots]
            same = [all(min(math.hypot(q.x * x - o.x, q.y * y - o.y) for o in at) < 0.05 for q in at) for x, y in ((-1, 1), (1, -1))]
            # The smallest tray follows the board, which is not in the middle.
            expect(any(same) if r.shape and what == "in_least" else all(same), "ribs or snaps are not symmetric")


def check(what, closure):
    make, layout, more = WHAT[what]
    drawing, bad, t0 = make(), [], time.time()
    channels = layout in (boards.ONE_LID, boards.TWO_LIDS, boards.LYING)
    cells = params("AA", count=2, channels=channels)
    if channels:
        cells = replace(cells, tab_length=0.0)
    p = boards.BoardParams(cells=cells, shell=shell(**CLOSURES[closure]), layout=layout, **more)

    def expect(ok, text):
        if not ok:
            bad.append(text)

    why = refused(p, drawing)
    try:
        r = sketch_case.build(drawing, p)
    except CaseError as exc:
        expect(why and why in str(exc), f"refused: {exc}")
        print(f"{'FAIL' if bad else 'ok  '} {what}/{closure} not possible: {exc}")
        return not bad
    expect(not why, "should be refused")
    parts = {"base": r.base}
    if not p.shell.lidless:
        parts["lid"] = r.lid
    if layout == boards.STACKED:
        parts["tray"] = r.tray
    if layout == boards.TWO_LIDS:
        parts["battery_lid"] = r.battery_lid
    for n, s in parts.items():
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid, {len(s.Solids)}")
    unit = {**parts, "spacers": r.spacers, "contents": r.contents}
    names = list(unit)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            v = common(unit[a], unit[b]) if unit[a].Solids and unit[b].Solids else 0
            expect(v < 0.05, f"{a} and {b} overlap by {v:.2f}")
    # What is printed needs no more support than the empty case, but for the roofs of slots and pockets
    plain = enclosure.build(r.room, r.shell)
    if layout != boards.TWO_LIDS:
        expect(overhang(r.base, UP) - overhang(plain.base, UP) < 0.1, f"base overhang {overhang(r.base, UP) - overhang(plain.base, UP):.2f}")
    # The lid comes off without touching what is inside, but for a board that hangs on it
    if "lid" in parts and not p.on_lid:
        for text, move in ways(r):
            lid = r.lid.transformed(move.toMatrix(), True)
            for n in ("tray", "contents", "spacers", "battery_lid"):
                if n in unit and unit[n].Solids:
                    v = common(lid, unit[n])
                    expect(v < 0.05, f"the lid hits the {n} when opened {text}: {v:.2f}")
    if layout == boards.STACKED:
        for up in (0.5, 3, 10, 40):
            v = common(moved(r.tray, UP * up), r.base)
            expect(v < 6, f"the tray jams at {up}: {v:.2f}")
    # An outline is followed exactly, and has everything in it
    if drawing.outline:
        inside = Outline(drawing.outline)
        z = -p.shell.bottom
        within = inside.prism(0.02, z - 60, 200)
        if r.contents.Solids:
            expect(sum(s.cut(within).Volume for s in r.contents.Solids) < 0.05, "something is outside the outline")
        room = inside.prism(-0.05, 1, 2)
        expect(p.layout != boards.ALONE or drawing.board or common(room, r.base) < 0.05, "the hollow is not that of the outline")
        near = inside.at(p.shell.side - 0.1).copy()
        near.translate(V(0, 0, 3.0))
        ring = near.cut(inside.prism(0.1, 0, 9)).extrude(UP * 0.5)
        expect(what != "empty" or p.shell.slide or common(ring, r.base) > 0.9 * ring.Volume, "the wall is not around the outline")
    box = r.base.BoundBox
    if not p.shell.lidless:
        box.add(r.lid.BoundBox)
    if closure in ("snaps", "slide", "slide_screw", "cover", "drawer", "open") and layout != boards.TWO_LIDS:
        spare = (1.4, 1.4, 0.02) if closure == "snaps" else (0.02, 0.02, 0.02)  # its skirt
        for got, size, more in zip((box.XLength, box.YLength, box.ZLength), r.size, spare):
            expect(-0.02 < got - size < 2 * more + 0.02 or closure == "drawer" and abs(got - size) < 3, f"it is {got:.2f} mm, not {size:.2f}")
    for want, got in zip((p.length_total, p.width_total, p.height_total), r.size):
        expect(not want or abs(got - want) < 0.01, f"not the wanted size: {got:.2f} instead of {want}")
    if what == "empty":
        expect(abs(r.shell.total_height - 30) < 0.01 or "to make room" in " ".join(r.warnings), f"inside height {r.shell.total_height}")
    if what.startswith("in_") and layout == boards.STACKED and p.in_one:
        held_evenly(what, r, expect)
    maps = naming.for_sketch_case(r, p)
    for n in ("base", "lid", "tray"):
        expect(sum(v.startswith("Face") for v in maps[n].values()) == len(getattr(r, n).Faces), f"{n}: not all faces have names")
    for face, (_place, lines) in r.faces.items():
        found = [n for n, _l in lines]
        expect(len(set(found)) == len(found), f"{face}: lines")
    size = " x ".join(f"{v:.1f}" for v in r.size)
    print(f"{'FAIL' if bad else 'ok  '} {what}/{closure} {size} {time.time() - t0:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


def main():
    good = True
    for what in os.environ.get("WHAT", ",".join(WHAT)).split(","):
        for closure in os.environ.get("CLOSURES", ",".join(CLOSURES)).split(","):
            try:
                good &= check(what, closure)
            except Exception:
                good = False
                print(f"CRASH {what}/{closure}\n{traceback.format_exc()}")
            sys.stdout.flush()
    print("ALL OK" if good else "SOME FAILED")


main()
