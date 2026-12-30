# SPDX-License-Identifier: MIT
"""The closures that cases from a sketch share with battery cases.

Run with freecadcmd; CASES=rect,ell VARIANTS=slide,drawer to limit"""

import math
import os
import sys
import time
import traceback

import FreeCAD as App
import Part

os.environ["HELPERS"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from draw import draw_latch_works
from test_geometry import BASE, OUTLINES, common, enclosed, holding, moved, overhang, pinned, poly

from freecad.snapfitcase.geometry import enclosure
from freecad.snapfitcase.geometry.outline import Outline
from freecad.snapfitcase.geometry.screws import nut_size
from freecad.snapfitcase.geometry.shell import Params
from freecad.snapfitcase.geometry.solids import CaseError

V = App.Vector
UP = V(0, 0, 1)


def turned(name, angle):
    def make():
        wire = OUTLINES[name]()
        wire.rotate(V(), UP, angle)
        return wire
    return make


SHAPES = {
    **OUTLINES,
    "turned": turned("rounded", 23),
    "dee": lambda: Part.Wire([Part.makeLine(V(0, -20), V(50, -20)), Part.Arc(V(50, -20), V(70, 0), V(50, 20)).toShape(), Part.makeLine(V(50, 20), V(0, 20)), Part.makeLine(V(0, 20), V(0, -20))]),
    "tee": lambda: poly((0, 0), (80, 0), (80, 25), (55, 25), (55, 60), (25, 60), (25, 25), (0, 25)),
}
N06 = dict(nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4)
DRAW = dict(hooks=True, draw_latch=True, latch_on_base=True, teardrop=True, screw_diameter=2, screw_length=12, split_height=20, total_height=36)
VARIANTS = {
    "in_snap": dict(hooks=True, inside_snap=True),
    "in_snap_slots": dict(hooks=True, inside_snap=True, slots_inside=True, gasket=0),
    "in_spring": dict(hooks=True, inside_spring=True, gasket=0),
    "in_spring_gasket": dict(hooks=True, inside_spring=True),
    "in_spring_slots": dict(hooks=True, inside_spring=True, slots_inside=True, gasket=0),
    "in_spring_slots_out": dict(hooks=True, inside_spring=True, slots=True, gasket=0),
    "in_spring_pins": dict(hooks=True, inside_spring=True, pins=True, teardrop=True, gasket=0),
    "in_spring_side1": dict(hooks=True, inside_spring=True, hinge_side=1, gasket=0),
    "in_spring_n06": dict(hooks=True, inside_spring=True, gasket=0, **N06),
    "out_snap": dict(hooks=True, outside_snap=True),
    "out_snap_slots": dict(hooks=True, outside_snap=True, slots_inside=True, gasket=0),
    "out_snap_pins": dict(hooks=True, outside_snap=True, pins=True, teardrop=True),
    "hinge_screws": dict(hooks=True, hinge_screws=True),
    "hinge_screws_slots": dict(hooks=True, hinge_screws=True, slots_inside=True, gasket=0),
    "hinge_screws_pins": dict(hooks=True, hinge_screws=True, pins=True, teardrop=True, nuts=True, gasket=0),
    "latch_slots": dict(hooks=True, slots_inside=True, gasket=0),
    "catch_slots": dict(hooks=True, spring=True, slots_inside=True, gasket=0),
    "flush": dict(hooks=True, inside_snap=True, slots_inside=True, flush_back=True, gasket=0),
    "flush_spring": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True),
    "flush_latch": dict(hooks=True, slots_inside=True, flush_back=True),
    "flush_screws": dict(hooks=True, hinge_screws=True, slots_inside=True, flush_back=True, gasket=0),
    "flush_n06": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, **N06),
    "flush_low": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, total_height=22),
    "curved": dict(hooks=True, inside_snap=True, slots_inside=True, flush_back=True, gasket=0, curved_tabs=True),
    "curved_n06": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, curved_tabs=True, **N06),
    "curved_recessed": dict(hooks=True, slots_inside=True, curved_tabs=True),
    "open": dict(hooks=True, inside_snap=True, slots_inside=True, flush_back=True, gasket=0, open_slots=True),
    "open_recessed": dict(hooks=True, hinge_screws=True, slots_inside=True, open_slots=True),
    "open_low": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, open_slots=True, total_height=22),
    "open_curved_n06": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, curved_tabs=True, open_slots=True, **N06),
    "open_wide": dict(hooks=True, inside_snap=True, slots_inside=True, gasket=0, open_slots=True, tab_width=20, **{**N06, "clearance": 0.15}),
    "open_thick": dict(hooks=True, inside_snap=True, slots_inside=True, flush_back=True, gasket=0, open_slots=True, curved_tabs=True, side=4),
    "slots_out": dict(hooks=True, outside_snap=True, slots=True),
    "slots_out_nolip": dict(hooks=True, outside_snap=True, slots=True, gasket=0),
    "slots_out_lip": dict(hooks=True, outside_snap=True, slots=True, gasket=0, lip=1.2),
    "slots_out_lip_n06": dict(hooks=True, outside_snap=True, slots=True, gasket=0, lip=1.2, **{**N06, "side": 2, "clearance": 0.15}),
    "lip_high": dict(hooks=True, outside_snap=True, slots=True, gasket=0, lip=3, lip_width=1.2),
    "lip_hooks": dict(hooks=True, outside_snap=True, gasket=0, lip=1.2),
    "lip_pins": dict(hooks=True, outside_snap=True, pins=True, teardrop=True, gasket=0, lip=1.2),
    "lip_in_snap": dict(hooks=True, inside_snap=True, gasket=0, lip=1.2),
    "lip_in_slots": dict(hooks=True, inside_snap=True, slots_inside=True, flush_back=True, gasket=0, lip=1.2),
    "lip_spring": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, curved_tabs=True, open_slots=True, gasket=0, lip=1.2),
    "lip_spring_out": dict(hooks=True, inside_spring=True, slots=True, gasket=0, lip=1.2),
    "lip_screws": dict(hooks=True, hinge_screws=True, gasket=0, lip=1.2),
    "lip_corner": dict(hooks=True, outside_snap=True, slots=True, gasket=0, lip=1.2, corner=4),
    "corner": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, corner=4),
    "corner_sharp": dict(hooks=True, inside_snap=True, corner=0.1),
    "corner_out": dict(hooks=True, outside_snap=True, corner=3.5),
    "corner_slide": dict(slide=True, gasket=0, corner=4),
    "corner_slide_screw": dict(slide=True, slide_screw=True, gasket=0, corner=0.5),
    "corner_cover": dict(cover=True, corner=4),
    "corner_drawer": dict(cover=True, drawer=True, gasket=0, corner=3),
    "corner_none": dict(lidless=True, gasket=0, corner=4),
    "slide": dict(slide=True, gasket=0),
    "slide_side1": dict(slide=True, exit_side=1, gasket=0),
    "slide_n06": dict(slide=True, gasket=0, **N06),
    "slide_screw": dict(slide=True, slide_screw=True, gasket=0),
    "slide_screw_n06": dict(slide=True, slide_screw=True, gasket=0, **N06),
    "slide_nuts": dict(slide=True, slide_screw=True, nuts=True, socket_head=True, gasket=0),
    "cover": dict(cover=True),
    "cover_grip": dict(cover=True, grip=2.5, gasket=0),
    "cover_grip_n06": dict(cover=True, grip=2.5, corner=3, **N06),
    "cover_grip_thick": dict(cover=True, grip=2.5, bottom=4.5),
    "cover_nogasket": dict(cover=True, gasket=0),
    "cover_n06": dict(cover=True, **N06),
    "drawer": dict(cover=True, drawer=True, gasket=0),
    "drawer_side1": dict(cover=True, drawer=True, exit_side=1, gasket=0),
    "drawer_n06": dict(cover=True, drawer=True, gasket=0, **N06),
    "none": dict(lidless=True, gasket=0),
    "draw": dict(**DRAW),
    "draw_over": {**DRAW, "latch_on_base": False, "total_height": 46},
    "draw_slots_n06": {**DRAW, **N06, "slots": True, "gasket": 0, "lip": 1.2, "side": 2, "clearance": 0.15},
    "draw_flush": dict(**DRAW, slots_inside=True, flush_back=True, gasket=0),
    "draw_pins": dict(**DRAW, pins=True, gasket=0, hinge_side=1),
}


def by(shape, motion, step):
    shape = shape.copy()
    shape.Placement = motion * step * motion.inverse() * shape.Placement
    return shape


def turn(angle):
    return App.Placement(V(), App.Rotation(UP, angle))


def slide(d):
    return App.Placement(V(0, 0, d), App.Rotation())


def deepest(hit, along):
    """The largest piece of an overlap, along a direction."""
    size = 0.0
    for q in hit.Solids:
        reach = [v.Point.dot(along) for v in q.Vertexes]
        size = max(size, max(reach) - min(reach))
    return size


def hinged(r, p, wire, expect):
    if p.pins:
        r = pinned(r, p, expect)
    m = r.lid_motion
    out = UP.cross(m.Rotation.multVec(UP))  # out of the wall with the hinge; a hook near a round corner may be a degree off
    if out.dot(r.hooks[0].placement.Rotation.multVec(V(0, -1, 0))) < 0:
        out = out * -1
    if p.slots_inside:
        back_is_closed(r, p, wire, out, expect)
        slots_end(r, p, out, expect)
    front = min(v.Point.dot(out) for v in r.base.Vertexes)
    expect(90 <= r.lid_angle <= (180 if p.pins else 110), f"lid angle {r.lid_angle:.0f}")
    expect(holding(r.base, moved(r.lid, UP * 0.6)) > 0.1, "the hinge does not hold the lid")
    expect(holding(r.base, by(r.lid, m, turn(-2))) > 0.3, "lid can turn past closed")
    if p.spring:  # not always at the foremost wall
        front = min(t.placement.Base.dot(out) for t in r.tabs)
    snaps = p.inside_snap or p.outside_snap or p.inside_spring or p.spring
    for a in (0.5, 1, 2, 4, 7, 11, 16, 22, 30, 45, 70, r.lid_angle):
        hit = r.base.common(by(r.lid, m, turn(a)))
        if snaps and hit.Volume > 1e-3:  # only what snaps may touch, and by no more than it can bend
            expect(max(v.Point.dot(out) for v in hit.Vertexes) < front + p.side + 6, f"lid hits the base at {a} degrees")
            expect(deepest(hit, out) < r.bend * (1.2 if p.spring else 1) + 0.06, f"tabs bend {deepest(hit, out):.2f}, not {r.bend:.2f}, at {a} degrees")
        else:
            expect(hit.Volume < 0.02, f"lid hits the base at {a} degrees: {hit.Volume:.3f}")
    if snaps:
        expect(max(common(r.base, by(r.lid, m, turn(a))) for a in (0.2, 0.5, 1, 2, 4)) > 0.05, "snap does not hold")
        for d in (-1.0, 1.0):
            expect(common(r.base, moved(r.lid, out * d)) > 0.3, f"lid shifts {d:+.0f} mm off its hinge")
        if p.outside_snap and p.slots:  # above the snaps, stops hold it
            above = r.base.common(Part.makeBox(999, 999, 99, V(-500, -500, p.parting + 0.1)))
            expect(common(above, moved(r.lid, out * -0.5)) > 0.3, "nothing keeps the lid from sliding forward")
    if p.draw_latch:
        draw_latch_works(r, p, expect)
    if p.hinge_screws:
        expect(len(r.tabs) == 2 and all(t.placement.Base.dot(out) < front + 30 for t in r.tabs), "screws are not opposite the hinge")
        screw_way(r, p, expect)


def back_is_closed(r, p, wire, out, expect):
    """Nothing is missing in the walls away from the front, all the way up."""
    o = Outline(wire)
    above = p.parting + 0.1 + (p.lip + 0.1 if p.lip else 0.0)  # and above the groove for the lip
    ring = o.prism(0.06, above, p.total_height).cut(o.prism(0, 0, 99))
    middle = r.base.BoundBox.Center.dot(out)
    gaps = [q for q in ring.cut(r.lid).Solids if q.CenterOfMass.dot(out) > middle]
    expect(sum(q.Volume for q in gaps) / 0.06 < 1.5, f"holes of {sum(q.Volume for q in gaps) / 0.06:.1f} mm2 in the back of the lid")
    if p.flush_back:
        far = lambda shape: max(v.Point.dot(out) for v in shape.Vertexes)
        expect(abs(far(r.lid) - far(r.base)) < 0.01, f"the lid's back is not flush: {far(r.lid) - far(r.base):.2f}")


def lip_fits(r, p, wire, expect):
    """There is a lip as large as asked for, and a gap around it in the lid."""
    above = r.base.common(Outline(wire).prism(9 if p.in_walls else p.side - 0.05, p.parting + 0.05, p.parting + p.lip + 1))
    m = r.lid_motion
    out = UP.cross(m.Rotation.multVec(UP))
    if out.dot(r.hooks[0].placement.Rotation.multVec(V(0, -1, 0))) < 0:
        out = out * -1
    lips = [q for q in above.Solids if q.CenterOfMass.dot(out) < m.Base.dot(out) - 11]
    expect(lips and abs(max(q.BoundBox.ZMax for q in lips) - p.parting - p.lip) < 1e-3, "no lip of the height asked for")
    around = Outline(wire).face.OuterWire.Length
    expect(sum(q.Volume for q in lips) > 0.35 * around * (p.lip - 0.05) * p.nozzle, f"little of a lip: {sum(q.Volume for q in lips):.1f} mm3")
    gap = r.lid.distToShape(Part.makeCompound([q.common(Part.makeBox(999, 999, p.lip - 0.1, V(-500, -500, p.parting + 0.1))) for q in lips]))[0]
    expect(0.08 < gap < p.clearance + 0.05, f"{gap:.2f} mm between the lip and the lid")


def rounded_as_asked(r, p, wire, expect):
    """The corners of the base have the radius, unless the outline has none that are sharp."""
    outline = r.skin if p.slide else Outline(wire, rounding=p.rounding)  # the walls beside a sliding lid are thicker
    radii = [f.Surface.Radius for f in r.base.Faces if f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Axis.z) > 0.999]
    if outline.corners:
        wanted = min(p.corner, max(q.limit for q in outline.corners))
        expect(any(abs(q - wanted) < 1e-3 for q in radii), f"no corner has a radius of {wanted:.2f} mm: {sorted({round(q, 2) for q in radii})}")
    else:
        expect(any("no effect" in w for w in r.warnings), "no note that the radius has no effect")


def slots_end(r, p, out, expect):
    """The slots go through the back wall, or do not, and nothing long hangs over those that do."""
    back = max(v.Point.dot(out) for v in r.base.Vertexes)
    along = UP.cross(out)
    for t in r.hooks:
        at = t.placement.Base
        level = V(at.x, at.y, p.parting + 2 * p.layer) + out * (back - at.dot(out) - 0.1)  # the wall's outer face
        half = t.width / 2 + p.clearance + 0.1  # further on there may be a rounded corner
        cut = Part.makeLine(level - along * half, level + along * half)
        gaps = cut.cut(r.base).Edges
        if p.open_slots:
            expect(gaps, "a slot does not go through")
            expect(max((e.Length for e in gaps), default=0) < 5.01, f"bridges of {max((e.Length for e in gaps), default=0):.1f} mm over the slots")
            expect(sum(e.Length for e in gaps) > 0.55 * t.width, f"little is left of a tab: {sum(e.Length for e in gaps):.1f} of {t.width:.1f} mm")
        else:
            expect(sum(e.Length for e in gaps) < 0.5, "a slot is open at the back")  # the ends may reach a rounded corner


def screw_way(r, p, expect):
    """There are holes for the screws, and something to hold on to."""
    top = r.lid.BoundBox.ZMax
    for t in r.tabs:
        at = t.placement.Base
        rod = Part.makeCylinder(p.screw / 2, 5, V(at.x, at.y, top - 5))
        expect(common(rod, r.lid) < 0.01 and common(moved(rod, UP * -3), r.base) < 0.01, "a screw does not fit")


def sliding(r, p, wire, expect):
    way = r.lid_motion.Rotation.multVec(UP)
    across = way.cross(UP)
    expect(holding(r.base, moved(r.lid, UP * 0.5)) > 1, "lid lifts off")
    for d in (0.6, -0.6):
        expect(holding(r.base, moved(r.lid, across * d)) > 1, "lid moves sideways")
    expect(holding(r.base, moved(r.lid, way * -0.6)) > 0.5, "lid slides through")
    size = r.base.BoundBox.DiagonalLength
    for d in (0.5, 1, 2, 5, 20, 0.5 * size):
        hit = r.base.common(moved(r.lid, way * d))
        limit = p.engagement + 0.01 if not p.slide_screw and d < 5 else 0.001
        expect(deepest(hit, UP) <= limit, f"lid hits {deepest(hit, UP):.2f} deep sliding {d}")
    if not p.slide_screw:
        expect(holding(r.base, moved(r.lid, way * 0.8)) > 0.1, "snap does not hold")
    if p.slide_screw:
        ahead = lambda shape: max(v.Point.dot(way) for v in shape.Vertexes)
        thick, least = ahead(r.base) - ahead(Outline(wire).prism(0, 0, 1)), nut_size(p.screw)[0] + 0.3 + 4 * p.nozzle
        expect(thick < least + 1.6, f"the wall with the screw is {thick:.1f} mm thick")
        print(f"     end wall {thick:.2f} mm")
    opening = Outline(wire).prism(-0.01, p.total_height - 0.5, p.total_height + 0.01)
    expect(common(opening, r.base) < 0.01, "the opening is not free")


def cover(r, p, wire, expect):
    way = r.lid_motion.Rotation.multVec(UP)
    expect(way.isEqual(UP, 1e-6), "cover does not move up")
    low = r.lid.BoundBox.ZMin
    more = (r.base.BoundBox.XLength - r.lid.BoundBox.XLength) / 2
    expect(abs(more - (p.grip if low - p.bed < 5 else 0)) < 0.01, f"the base sticks out {more:.2f} mm below the cover")
    expect(r.base.common(Outline(wire).prism(30, low + 0.01, 99)).BoundBox.XLength < r.lid.BoundBox.XLength, "and only there")
    for d in (0.3, 1, 3, 10, 30):
        hit = r.base.common(moved(r.lid, UP * d))
        expect(hit.Volume < 1.1 * sum(t.width for t in r.tabs) * p.engagement**2 + 0.02, f"cover jams {hit.Volume:.2f} at {d}")
    expect(holding(r.base, moved(r.lid, UP * 0.6)) > 0.1, "snap does not hold")
    expect(holding(r.base, moved(r.lid, UP * -0.2)) > 1, "cover has no stop")


def drawer(r, p, wire, expect):
    way = r.lid_motion.Rotation.multVec(UP)
    aside = way.cross(UP)
    expect(abs(way.z) < 1e-6, "drawer does not move sideways")
    for d in (0.3, 1, 3, 10, 40):
        hit = r.base.common(moved(r.lid, way * d))
        expect(deepest(hit, aside) < p.engagement + 0.02, f"drawer jams {deepest(hit, aside):.2f} at {d}")
        expect(common(Outline(wire).prism(0, 0, p.total_height), moved(r.lid, way * d)) < 0.01, "the cover hits what is inside")
    expect(holding(r.base, moved(r.lid, way * 0.6)) > 0.1, "snap does not hold")
    expect(holding(r.base, moved(r.lid, way * -0.2)) > 1, "drawer has no stop")
    for d in (aside * 0.4, aside * -0.4, UP * 0.4, UP * -0.4):
        expect(holding(r.base, moved(r.lid, d)) > 1, "drawer is loose")


def check(name, wire, variant):
    p, bad, t0 = Params(**{**BASE, **variant}), [], time.time()

    def expect(ok, text):
        if not ok:
            bad.append(text)

    fits = enclosure.suits(Outline(wire), p) and not (p.draw_latch and name.startswith("small_circle"))
    try:
        r = enclosed(wire, p)
    except CaseError as exc:
        if fits:
            print(f"FAIL {name} should fit: {exc}")
        else:
            print(f"ok   {name} not possible: {exc}")
        return not fits
    took = time.time() - t0
    expect(fits, "fits after all")
    p = r.shell
    inner = Outline(wire).prism(0, 0, p.total_height)
    parts = {"base": (r.base, UP)} if p.lidless else {"base": (r.base, UP), "lid": (r.lid, UP * -1)}
    if p.drawer:  # stands on its closed end
        parts["lid"] = (r.lid, r.lid_motion.Rotation.multVec(UP * -1))
    for n, (s, up) in parts.items():
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid")
        roofs = sum(f.Area for f in s.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).dot(up) < -0.5 and f.Area < 25)
        most = roofs if p.pins or p.nuts or p.socket_head or p.draw_latch or p.open_slots and n == "base" or p.hooks and not p.snaps and p.slots_inside and n else 0
        o = overhang(s, up)
        expect(o - most < 0.05, f"{n} overhang {o - most:.2f} mm2")
        expect(common(inner, s) < 0.01, f"{n} intrudes {common(inner, s):.3f}")
    if not p.lidless:
        expect(common(r.base, r.lid) < 0.02, f"base and lid collide {common(r.base, r.lid):.3f}")
    if p.gasket > 0:
        expect(common(r.base, r.gasket) < 0.02 and common(inner, r.gasket) < 0.01, "gasket collides")
    if p.lip and p.hooks:
        lip_fits(r, p, wire, expect)
    if p.corner:
        rounded_as_asked(r, p, wire, expect)
    if p.hooks:
        hinged(r, p, wire, expect)
    elif not p.lidless:
        (sliding if p.slide else drawer if p.drawer else cover)(r, p, wire, expect)
    print(f"{'FAIL' if bad else 'ok  '} {name} tabs={len(r.tabs)} strain={r.strain:.4f} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(dict.fromkeys(bad))} {r.warnings or ''}")
    return not bad


def main():
    ok = True
    for name in os.environ.get("CASES", ",".join(SHAPES)).split(","):
        for variant in os.environ.get("VARIANTS", ",".join(VARIANTS)).split(","):
            try:
                ok &= check(f"{name}/{variant}", SHAPES[name](), VARIANTS[variant])
            except Exception:
                ok = False
                print(f"CRASH {name}/{variant}\n{traceback.format_exc()}")
            sys.stdout.flush()
    print("ALL OK" if ok else "SOME FAILED")


if "HELPERS_ONLY" not in os.environ:
    main()
