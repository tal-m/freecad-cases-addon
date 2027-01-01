# SPDX-License-Identifier: MIT
"""Sizes far from the usual ones, and outlines that are not convex.  Run: freecadcmd tests/test_limits.py  (PART=a,b limits)

Whatever the sizes, a case is built so that it can be printed and put together, or refused with a reason."""

from dataclasses import replace

import FreeCAD as App
import Part
from helpers import common, expect, in_motion, overhang, poly, run_parts, started, tub, turn
from test_battery import params as battery_params
from test_board import N06, drawn, shell
from test_board import board as board_with_holes
from test_geometry import BASE

from freecad.snapfitcase.geometry.closures import kinds
from freecad.snapfitcase.geometry.basics.outline import Outline, Rect, rect_around
from freecad.snapfitcase.geometry.basics.solids import CaseError, block
from freecad.snapfitcase.geometry.closures import enclosure
from freecad.snapfitcase.geometry.closures.shell import Params, fitted
from freecad.snapfitcase.geometry.contents import batteries, boards, sketch_case
from freecad.snapfitcase.geometry.on_walls import component

V = App.Vector
UP, DOWN = V(0, 0, 1), V(0, 0, -1)
RECTANGLE = poly((0, 0), (80, 0), (80, 50), (0, 50))
SMALL = poly((0, 0), (24, 0), (24, 16), (0, 16))


def built(wire=RECTANGLE, **more):
    """The Result for an outline of the hollow, as high as it has to be."""
    grow = lambda p, split, total: replace(p, split_height=p.split_height + split, total_height=p.total_height + split + total)
    return fitted(lambda p: enclosure.build(Outline(wire), p), Params(**{**BASE, "gasket": 0.0, **more}), grow)[0]


def for_board(kind="AA", count=2, walls=None, more=None):
    """The BoardParams of a case with batteries, whose cells are as thick as its walls."""
    walls, more = shell(**(walls or {})), {**(more or {})}
    cells = battery_params(kind, count=count, nozzle=walls.nozzle, layer=walls.layer, clearance=walls.clearance, engagement=walls.engagement)
    if more.get("layout") == boards.TWO_LIDS:
        more["battery_shell"] = replace(walls, closure=kinds.INSIDE_SNAP)
    return boards.BoardParams(cells=cells, shell=walls, **more)


def refusal(make):
    """The text of the error, or ''."""
    try:
        make()
    except CaseError as exc:
        return str(exc)
    return ""


def opening(result, angles):
    """The largest overlap of base and lid while the lid opens, but for snaps and springs at the front, below the lid's edge, which bend."""
    out = result.hooks[0].placement
    behind = lambda q: out.inverse().multVec(q).y < 12.0
    parts = [result.base.common(in_motion(result.lid, result.lid_motion, turn(a))).Solids for a in angles]
    kept = [[q.Volume for q in solids if behind(q.CenterOfMass) or q.CenterOfMass.z > result.shell.parting] for solids in parts]
    return max(sum(volumes) for volumes in kept)


def hanging(result):
    """Area that hangs over, of the base and of the lid."""
    return round(overhang(result.base, UP), 2), round(overhang(result.lid, DOWN), 2)


def high_lips():
    for name, wire in (("80 x 50", RECTANGLE), ("24 x 16", SMALL)):
        for height in (1.2, 2.0, 3.0, 4.0):
            for closure in (dict(closure=kinds.LATCHES, teardrop=True), dict(closure=kinds.SPRINGS), dict(closure=kinds.OUTSIDE_SNAP)):
                if closure["closure"] == kinds.SPRINGS and wire is SMALL:
                    continue
                r = built(wire, lip=height, **closure)
                hit = opening(r, (0.5, 1, 2, 3, 4, 6, 9, 14))
                expect(hit < 0.02, f"{name}, lip {height}, {list(closure)}: the lid opens past it ({hit:.3f} mm3), {[w for w in r.warnings if 'lip' in w]}")
    r = built(lip=50)
    expect(any(w.startswith("The lip is") and "high" in w for w in r.warnings), f"a lip that cannot be as high is told {r.warnings}")


def thick_gaskets():
    closures = dict(latch=dict(closure=kinds.LATCHES), spring=dict(closure=kinds.SPRINGS), draw=dict(closure=kinds.LATCHES, latch=kinds.DRAW, latch_on_base=True), inside=dict(closure=kinds.INSIDE_SNAP), screws=dict(closure=kinds.HINGE_SCREWS))
    for name, closure in closures.items():
        for more in (dict(gasket=3.1), dict(gasket=4.5), dict(gasket=6), dict(gasket=4.7, nozzle=0.6, layer=0.3, engagement=0.6, side=2.4)):
            results = []
            text = refusal(lambda: results.append(built(teardrop=True, **closure, **more)))
            if text:
                expect(False, f"hooks, {name}, {more}: {text}")
                continue
            r = results[0]
            usual = hanging(built(teardrop=True, **closure, **{**more, "gasket": 1.6}))  # over screws and nuts
            hit, over = opening(r, (0, 1, 2, 4, 8, 15, 30, 60)), hanging(r)
            expect(hit < 0.02 and all(a < b + 0.3 for a, b in zip(over, usual)), f"hooks, {name}, {more}: overlap {hit:.3f}, hangs over {over}, usually {usual}")
    for more in (dict(gasket=3.1), dict(gasket=4.5), dict(gasket=6), dict(gasket=4.7, nozzle=0.6, layer=0.3, side=2.4)):
        for place in ("Outside", "Inside"):
            r = built(closure=kinds.SCREWS, screw_place=place, **more)
            expect(max(hanging(r)) < 0.3, f"lid screws {place}, {more}: hangs over {hanging(r)}")


def low_catches():
    for more in (dict(split_height=6), dict(split_height=8), dict(split_height=7.7, **N06), dict(split_height=8, **N06), dict(split_height=10, **N06)):
        for style in ({}, dict(hinge=kinds.SLOTS_INSIDE)):
            r = built(closure=kinds.INSIDE_SPRING, **style, **more)
            expect(max(hanging(r)) < 0.3, f"inside spring catch, {more} {style}: hangs over {hanging(r)}, split {r.shell.split_height:.2f}")


def bending_springs():
    """Outside spring catches bend as far as they say, also on a wall that is not parallel to the hinge."""
    shapes = {
        "trapezoid": poly((0, 0), (80, 0), (60, 50), (20, 50)),
        "triangle": poly((0, 0), (80, 0), (40, 60)),
        "rectangle": RECTANGLE,
    }
    styles = {"slots": dict(hinge=kinds.SLOTS), "hooks": {}, "pins": dict(hinge=kinds.PINS, nozzle=0.6, layer=0.3, engagement=0.6, side=2.4)}
    for name, wire in shapes.items():
        for hinge, more in styles.items():
            for side in (0, 1):
                r = built(wire, closure=kinds.SPRINGS, teardrop=True, gasket=1.6, hinge_side=side, **more)
                worst = 0.0
                for angle in (0.4, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15):
                    for solid in r.base.common(in_motion(r.lid, r.lid_motion, turn(angle))).Solids:
                        near = min(r.tabs, key=lambda t: (t.placement.Base - V(solid.CenterOfMass.x, solid.CenterOfMass.y, 0)).Length)
                        solid.Placement = near.placement.inverse() * solid.Placement
                        worst = max(worst, solid.BoundBox.YLength - 0.13 * solid.BoundBox.ZLength)
                expect(0.5 * r.bend < worst < r.bend + 0.06, f"{name}, {hinge}, hinge side {side}: bends {worst:.2f} mm, {r.bend:.2f} expected")


def sliding_snaps():
    for engagement in (0.4, 0.6, 1.0, 1.5):
        results = []
        text = refusal(lambda: results.append(built(closure=kinds.SLIDE_SNAP, engagement=engagement)))
        if text:
            expect(engagement > 0.6 and "Side wall thickness" in text, f"engagement {engagement}: {text}")
        else:
            expect(max(hanging(results[0])) < 0.3, f"engagement {engagement}: hangs over {hanging(results[0])}")
    whole = Rect(0, 60, 0, 20).turned(turn(30))
    box = rect_around(Rect(0, 60, 0, 20).wire().transformed(turn(30).toMatrix()))
    expect(abs(whole.wide - box.wide) + abs(whole.high - box.high) < 1e-6, f"the size of a turned rectangle {whole} {box}")


def fasteners():
    for d in (1.5, 6.0):
        text = refusal(lambda: built(closure=kinds.LATCHES, teardrop=True, screw_diameter=d, screw_length=30))
        expect("between 2 and 5 mm" in text, f"M{d:g} for latches: {text}")
        text = refusal(lambda: built(closure=kinds.SCREWS, screw=d, insert_hole=d + 1, lid_screw_length=12))
        expect("between 2 and 5 mm" in text, f"M{d:g} for the lid: {text}")
    r = built(closure=kinds.SCREWS, count=1)
    expect(len(r.posts) == 2 and any("one alone" in w for w in r.warnings), f"one screw is not enough: {len(r.posts)} {r.warnings}")
    r = built(closure=kinds.HINGE_SCREWS, count=1)
    expect(len(r.posts) == 1, "but it is with a hinge")
    r = built(closure=kinds.LATCHES, teardrop=True, engagement=2.0, screw_length=8)
    expect(any("likely to break" in w for w in r.warnings) == (r.strain > 0.04), f"latches that break: {r.strain:.3f} {r.warnings}")
    r = built(closure=kinds.INSIDE_SPRING, engagement=1.0, side=2.5, split_height=9)
    expect(not any("snap tabs" in w for w in r.warnings), f"the spring catch is not called a tab {r.warnings}")


def wide_angles():
    """The limits of the assembly's joints: nothing runs into anything else, or through the table."""
    for more in (dict(split_height=3.5), dict(split_height=6), dict(split_height=18), dict(split_height=6, **N06)):
        r = built(closure=kinds.OUTSIDE_SNAP, **more)
        low = in_motion(r.lid, r.lid_motion, turn(r.lid_angle)).BoundBox.ZMin
        expect(low > r.shell.bed - 0.1, f"hooks, {more}: open by {r.lid_angle:.0f} degrees the lid's lowest point is at {low:.2f}")
    for more in (dict(nozzle=0.25, layer=0.1, engagement=0.25, side=1.2, clearance=0.1), {}, N06):
        r = built(closure=kinds.LATCHES, hinge=kinds.SLOTS, teardrop=True, **more)
        hit = opening(r, (r.lid_angle / 2, 0.8 * r.lid_angle, r.lid_angle))
        expect(hit < 0.05 and r.lid_angle > 60, f"slots, {more}: open by {r.lid_angle:.0f} degrees, overlap {hit:.3f}")
    for more in (dict(screw_diameter=5, screw_length=25), {}, dict(latch=kinds.FLAT)):
        r = built(closure=kinds.LATCHES, teardrop=True, **more)
        latch = r.clip.copy()
        latch.Placement = r.clip_placements[0] * r.clip_motion * turn(r.clip_angle) * r.clip_motion.inverse() * latch.Placement
        hit = common(latch, r.lid) + common(latch, r.base)
        expect(hit < 0.05 and r.clip_angle >= 45, f"latch {more}: open by {r.clip_angle:.0f} degrees, overlap {hit:.3f}")


def spacers():
    """What is in a stacked case fits between its walls."""
    boards_at = {
        "2.5 mm": (board_with_holes(70, 50, 2.5), {}, {}),
        "2.5 mm, in the case": (board_with_holes(70, 50, 2.5), {}, dict(route=boards.THROUGH)),
        "3 mm, 0.6": (board_with_holes(60, 40, 3), N06, {}),
        "1.8 mm": (board_with_holes(70, 50, 1.8, 2.2), {}, {}),
        "wide spacers": (board_with_holes(70, 50, 3.5), {}, dict(spacer=8.0)),
        "usual": (board_with_holes(100, 80, 5), {}, {}),
        "usual, in the case": (board_with_holes(100, 80, 5), {}, dict(route=boards.THROUGH)),
        "hinged": (board_with_holes(70, 50, 2.5), dict(closure=kinds.INSIDE_SNAP, hinge=kinds.SLOTS_INSIDE), {}),
    }
    for name, ((outline, holes), walls, more) in boards_at.items():
        r = sketch_case.build(drawn(outline, holes), for_board("AA", 2, walls, more))
        plate = r.contents.Solids[0]
        hit = common(r.spacers, r.base), common(r.contents, r.base), common(r.spacers, r.lid)
        a, b = plate.BoundBox, r.inside
        room = min(a.XMin - b.x0, b.x1 - a.XMax, a.YMin - b.y0, b.y1 - a.YMax)
        expect(max(hit) < 0.02 and room > 0.4, f"holes {name}: overlaps {[round(v, 2) for v in hit]}, {room:.2f} mm beside the board")
    ell = Part.makePolygon([V(*q) for q in ((0, 0), (100, 0), (100, 45), (45, 45), (45, 90), (0, 90), (0, 0))])
    holes = [boards.Hole(f"h{i}", x, y, 3.2) for i, (x, y) in enumerate(((2.5, 2.5), (97.5, 2.5), (2.5, 87.5), (97.5, 42.5), (42.5, 87.5)))]
    r = sketch_case.build(drawn(ell, holes), for_board("AA", 2, {}, {}))
    expect(common(r.spacers, r.base) < 0.02 and r.shape is not None, f"in the shape of the board too: {common(r.spacers, r.base):.2f} {r.warnings}")


def screw_heads():
    for name, walls, more in (
        ("stacked", {}, dict(below=1.0)),
        ("no batteries", {}, dict(layout=boards.ALONE, above=1.0)),
        ("on the lid", dict(closure=kinds.LATCHES), dict(layout=boards.ALONE, below=2.0, on_lid=True)),
        ("nuts below the board", {}, dict(below=1.0, route=boards.NUT_BELOW)),
        ("one lid", {}, dict(layout=boards.ONE_LID, above=1.0)),
    ):
        outline, holes = board_with_holes(70, 50, 3.5)
        r = sketch_case.build(drawn(outline, holes), for_board("AA", 2, walls, more))
        hit = common(r.contents, r.base), common(r.contents, r.lid)
        told = name == "one lid" or any("is the least" in w and w.startswith("Board to") for w in r.warnings)
        expect(max(hit) < 0.02 and told, f"{name}, {more}: overlaps {[round(v, 2) for v in hit]} {r.warnings}")


def hidden_values():
    """What the panel does not show for a closure cannot be wrong either."""
    for name, value in dict(tab_width=0.0, tab_spacing=0.0, engagement=0.0).items():
        for closure in (kinds.SCREWS, kinds.OPEN, *(() if name == "engagement" else kinds.SLIDING)):
            text = refusal(lambda: built(closure=closure, **{name: value}))
            expect(not text, f"{closure} does not need {name}: {text}")
        text = refusal(lambda: built(closure=kinds.SNAP, **{name: value}))
        expect("must be positive" in text, f"{kinds.SNAP} needs {name}: {text}")
    outline, holes = board_with_holes(70, 50, 3.5)
    trays = [sketch_case.build(drawn(outline, holes), for_board("AA", 2, dict(closure=kinds.SCREWS, tab_width=width))).tray.Volume for width in (12.0, 0.0)]
    expect(abs(trays[0] - trays[1]) < 1e-3, f"nor does the tray {trays}")
    for more in (dict(squeeze=0.0), dict(squeeze=0.15), dict(squeeze=0.0, layout=boards.UPRIGHT), dict(squeeze=None, holder=2.0)):
        text = refusal(lambda: sketch_case.build(drawn(outline, holes), for_board("AA", 2, dict(closure=kinds.SCREWS, engagement=0.0), more)))
        expect(not text, f"{more}: nothing snaps, so it needs no engagement: {text}")
    text = refusal(lambda: sketch_case.build(drawn(outline, holes), for_board("AA", 2, dict(closure=kinds.SCREWS, engagement=0.0), {})))
    expect("must be positive" in text, f"snaps of the tray need it: {text}")


def small_totals():
    outline, holes = board_with_holes(70, 50, 3.5)
    for layout in (boards.STACKED, boards.UPRIGHT, boards.ALONE, boards.ONE_LID, boards.TWO_LIDS):
        squeeze = 0.0 if layout == boards.UPRIGHT else None
        r = sketch_case.build(drawn(outline, holes), for_board("AA", 2, {}, dict(layout=layout, squeeze=squeeze, length_total=20, width_total=20, height_total=5)))
        told = [any(w.startswith(f"The case {name} cannot be") for w in r.warnings) for name in ("length", "width", "height")]
        expect(all(told), f"{layout}: too small a size is told {told} {r.warnings}")
        r = sketch_case.build(drawn(outline, holes), for_board("AA", 2, {}, dict(layout=layout, squeeze=squeeze, length_total=160, width_total=160)))
        expect(not any("cannot be" in w for w in r.warnings), f"{layout}: not one that is large enough {r.warnings}")
    r = sketch_case.build(drawn(None, (), RECTANGLE), for_board("AA", 2, {}, dict(layout=boards.ALONE, floor=0.2, above=20.0)))
    expect(r.base.isValid(), "the thickness of a tray does not matter without one")


def flat_batteries():
    for kind in ("10440", "14500", "18650", "26650"):
        for walls in ({}, N06):
            size = batteries.BATTERIES[kind]
            r = sketch_case.build(drawn(None), for_board(kind, 2, dict(closure=kinds.SCREWS, screw_place="Inside", **walls), dict(layout=boards.LYING)))
            hit = common(r.contents, r.base)
            expect(hit < 0.02, f"{kind} {size}, {walls.get('nozzle', 0.4)}: overlap {hit:.2f} {r.warnings}")


def notched_components():
    body = tub(80.0, 60.0, 40.0, 2.0, 1.2)
    ell = block(25, 55, 1, 7, 15, 25).fuse(block(25, 35, 1, 7, 15, 40))
    face = next(f for f in ell.removeSplitter().Faces if f.normalAt(0, 0).y < -0.99)
    lid, side = body.mirror(V(0, 0, 20), UP), V(1, 0, 0)
    corner = ell.translated(V(0, 23, 0))
    place = component.locate(corner, next(f for f in corner.removeSplitter().Faces if f.normalAt(0, 0).y < -0.99), [], lid, V(80, 30, 20), side, (0, 0), 0)
    told = component.build(lid, DOWN, place, component.Params(held=component.BRACKET, gap=2.0)).warnings
    expect(any("slide a little" in text for text in told), f"a post beside a corner: {told}")
    for held in component.HOLDS:
        for angle in (0, 90, 180, 270):
            place = component.locate(ell, face, [], body, V(40, 0, 20), V(0, -1, 0), (0, 0), angle)
            results = []
            text = refusal(lambda: results.append(component.build(body, UP, place, component.Params(held=held))))
            if text:
                print("refused", held, angle, text)
                continue
            hit = common(results[0].added, results[0].component)
            expect(hit < 0.02, f"{held}, turned by {angle}: the holder is {hit:.2f} mm3 inside the component")
            held_at = results[0].component
            loose = [way for way in (V(1, 0, 0), V(-1, 0, 0), V(0, 0, 1), V(0, 0, -1)) if common(results[0].shape, held_at.translated(way)) < 0.02]
            told = [text for text in results[0].warnings if "slide" in text]
            expect(not loose or told, f"{held}, turned by {angle}: tells if it can move, {loose} {told}")


if started(__file__):
    run_parts({
        "lips": high_lips, "gaskets": thick_gaskets, "catches": low_catches, "springs": bending_springs, "sliding": sliding_snaps, "fasteners": fasteners,
        "angles": wide_angles, "spacers": spacers, "heads": screw_heads, "totals": small_totals, "hidden": hidden_values, "flat": flat_batteries, "notched": notched_components,
    })
