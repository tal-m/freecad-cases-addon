# SPDX-License-Identifier: MIT
"""Geometry checks.  Run: freecadcmd tests/test_geometry.py  (CASES=a,b limits outlines)."""

import math
import os
import sys
import time
import traceback
from dataclasses import replace

import FreeCAD as App
import Part

from freecad.snapfitcase.geometry import enclosure, latches, pivots, screws
from freecad.snapfitcase.geometry.outline import Outline
from freecad.snapfitcase.geometry.screws import nut_size, socket_head
from freecad.snapfitcase.geometry.shell import Params, fitted
from freecad.snapfitcase.geometry.solids import CaseError, placed, wall_prism

V = App.Vector


def poly(*pts):
    pts = [V(x, y, 0) for x, y in pts]
    return Part.makePolygon(pts + pts[:1])


def rounded(a, b, r):
    w = poly((0, 0), (a, 0), (a, b), (0, b))
    s = Part.Face(w).extrude(V(0, 0, 1))
    s = s.makeFillet(r, [e for e in s.Edges if e.BoundBox.ZLength > 0.5])
    return [f for f in s.Faces if f.BoundBox.ZMax < 1e-6][0].OuterWire


def spline():
    c = Part.BSplineCurve()
    c.interpolate([V(30, 0), V(15, 22), V(-10, 18), V(-34, 5), V(-20, -20), V(8, -16)], PeriodicFlag=True)
    return Part.Wire(c.toShape())


def l_fillet():
    s = Part.Face(poly((0, 0), (80, 0), (80, 35), (35, 35), (35, 70), (0, 70))).extrude(V(0, 0, 1))
    s = s.makeFillet(5, [e for e in s.Edges if e.BoundBox.ZLength > 0.5])
    return [f for f in s.Faces if f.BoundBox.ZMax < 1e-6][0].OuterWire


OUTLINES = {
    "rect": lambda: poly((0, 0), (80, 0), (80, 50), (0, 50)),
    "rounded": lambda: rounded(70, 45, 6),
    "circle": lambda: Part.Wire(Part.makeCircle(25)),
    "small_circle": lambda: Part.Wire(Part.makeCircle(9)),
    "ell": lambda: poly((0, 0), (80, 0), (80, 35), (35, 35), (35, 70), (0, 70)),
    "l_fillet": l_fillet,
    "ellipse": lambda: Part.Wire(Part.Ellipse(V(), 35, 22).toShape()),
    "spline": spline,
    "triangle": lambda: poly((0, 0), (70, 0), (20, 50)),
    "hexagon": lambda: poly(*[(30 * math.cos(i * math.pi / 3), 30 * math.sin(i * math.pi / 3)) for i in range(6)]),
}

BASE = dict(
    total_height=36, split_height=18, nozzle=0.4, layer=0.2, side=2, bottom=1.2, top=1.2, gasket=1.6,
    clearance=0.15, engagement=0.4, tab_width=12, tab_spacing=40, clips=False,
)
VARIANTS = {
    "snap": {},
    "snap_nogasket": dict(gasket=0),
    "lip_snap": dict(gasket=0, lip=1.2),
    "lip_snap_thin": dict(gasket=0, lip=1.2, side=1.2),
    "lip_clips": dict(gasket=0, lip=1.2, clips=True),
    "lip_latches": dict(gasket=0, lip=1.2, hooks=True, teardrop=True),
    "lip_slots": dict(gasket=0, lip=1.2, hooks=True, slots=True, teardrop=True, count=2),
    "lip_spring": dict(gasket=0, lip=1.2, hooks=True, spring=True),
    "lip_screws": dict(gasket=0, lip=1.2, screws=True),
    "lip_n06": dict(gasket=0, lip=1.2, nozzle=0.6, layer=0.3, engagement=0.6, side=2, clearance=0.15),
    "snap_n06": dict(nozzle=0.6, layer=0.3, engagement=0.6, side=2.4, clearance=0.2),
    "snap_thin_g3": dict(side=1.4, gasket=3),
    # Allowed with a warning
    "thin_wall": dict(side=1.0),
    "thin_n06": dict(side=1.2, nozzle=0.6, layer=0.3, engagement=0.6, gasket=0),
    "short_tabs": dict(split_height=3),
    "short_nogasket": dict(split_height=4, gasket=0),
    "thin_clips": dict(clips=True, side=0.6),
    "clips": dict(clips=True),
    "latch": dict(hooks=True, count=2),
    "latch_nogasket": dict(hooks=True, gasket=0),
    "latch_m2": dict(hooks=True, screw_diameter=2, screw_length=12, count=2),
    "latch_n06": dict(hooks=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4),
    "latch_short": dict(hooks=True, screw_length=8),
    "flat": dict(hooks=True, flat_latch=True, count=2),
    "flat_nogasket": dict(hooks=True, flat_latch=True, gasket=0),
    "flat_m2": dict(hooks=True, flat_latch=True, screw_diameter=2, screw_length=12),
    "flat_n06": dict(hooks=True, flat_latch=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4),
    "drop": dict(hooks=True, teardrop=True, count=2),
    "down": dict(hooks=True, latch_on_base=True, count=2),
    "down_flat_m2": dict(hooks=True, latch_on_base=True, teardrop=True, flat_latch=True, screw_diameter=2, screw_length=12, count=2),
    "down_drop": dict(hooks=True, latch_on_base=True, teardrop=True, flat_latch=True, screw_diameter=2, screw_length=12, pins=True, latch_drop=4.0),
    "drop_flat_m2": dict(hooks=True, teardrop=True, flat_latch=True, screw_diameter=2, screw_length=12),
    "drop_m4": dict(hooks=True, teardrop=True, screw_diameter=4, screw_length=20, gasket=0),
    "short_lip": dict(hooks=True, side=1.8, gasket=1.2, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2),
    "short_lip_n04": dict(clips=True, side=1.3, gasket=0.9),
    "drop_loose": dict(hooks=True, teardrop=True, nut_clearance=0.4),
    "drop_n06": dict(hooks=True, teardrop=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4),
    "latch_side1": dict(hooks=True, hinge_side=1, side=1.2),
    # Slots instead of hooks, and spring catches instead of latches
    "slots": dict(hooks=True, slots=True, teardrop=True, count=2),
    "slots_flat_m2": dict(hooks=True, slots=True, teardrop=True, flat_latch=True, screw_diameter=2, screw_length=12, gasket=0),
    "slots_n06": dict(hooks=True, slots=True, teardrop=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4),
    "spring": dict(hooks=True, spring=True),
    "spring_nogasket": dict(hooks=True, spring=True, gasket=0, count=2),
    "spring_n06": dict(hooks=True, spring=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4),
    "spring_low": dict(hooks=True, spring=True, split_height=10, total_height=16, gasket=0, tab_width=8),
    "spring_slots": dict(hooks=True, spring=True, slots=True),
    "spring_slots_n06": dict(hooks=True, spring=True, slots=True, gasket=0, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=1.2),
    # Hinges on screws
    "pins": dict(hooks=True, pins=True, teardrop=True, count=2),
    "pins_bridged": dict(hooks=True, pins=True, gasket=0),
    "pins_flat": dict(hooks=True, pins=True, teardrop=True, flat_latch=True, gasket=3, side=1.4),
    "pins_m3": dict(hooks=True, pins=True, teardrop=True, screw_diameter=3, screw_length=16),
    "pins_n06": dict(hooks=True, pins=True, teardrop=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4),
    "pins_spring": dict(hooks=True, pins=True, spring=True, teardrop=True),
    "pins_spring_low": dict(hooks=True, pins=True, spring=True, teardrop=True, split_height=10, total_height=11, gasket=0, tab_width=8),
    # Screwed on
    "screws": dict(screws=True),
    "screws_nuts": dict(screws=True, nuts=True, gasket=0),
    "screws_socket": dict(screws=True, nuts=True, socket_head=True, side=3),
    "screws_m3": dict(screws=True, screw=3, insert_hole=3.9, insert_length=3, lid_screw_length=16, socket_head=True, gasket=0, side=1),
    "screws_long": dict(screws=True, lid_screw_length=16, count=6),
    "screws_n06": dict(screws=True, nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4, count=3),
    "screws_thick": dict(screws=True, side=5, gasket=0),
    "clips_nogasket": dict(clips=True, gasket=0),
}


def motions(r, p):
    """The joints' motions must keep parts clear of each other, and stop where they should."""
    faults = []

    def moved_by(shape, motion, step):
        s = shape.copy()
        s.Placement = motion.multiply(step).multiply(motion.inverse()).multiply(s.Placement)
        return s

    def turn(a):
        return App.Placement(V(), App.Rotation(V(0, 0, 1), a))

    def slide(d):
        return App.Placement(V(0, 0, d), App.Rotation())

    clip = r.clip.copy()
    clip.Placement = r.clip_placements[0].multiply(clip.Placement)
    axis = r.clip_placements[0].multiply(r.clip_motion)
    if p.hooks:
        if not 90 <= r.lid_angle <= (180 if p.pins else 110):
            faults.append(f"lid angle {r.lid_angle:.0f}")
        for a in (1, 3, 8, 20, 50, 90, r.lid_angle) + ((110, 135, 160) if r.lid_angle > 160 else ()) + ((0.4, 2, 5, 12) if p.spring else ()):
            hit = r.base.common(moved_by(r.lid, r.lid_motion, turn(a)))
            v = hit.Volume
            if p.spring and v > 0.02:
                # Only the springs may touch, and by no more than they can bend; the wall is a bit sloped.
                for q in hit.Solids:
                    t = min(r.tabs, key=lambda t: (t.placement.Base - V(q.CenterOfMass.x, q.CenterOfMass.y, 0)).Length)
                    q.Placement = t.placement.inverse().multiply(q.Placement)
                    b = q.BoundBox
                    if b.YMax > -1 or b.YLength > r.bend + 0.06 + 0.13 * b.ZLength or max(-b.XMin, b.XMax) > t.width / 2 + 0.6 + r.bend:
                        faults.append(f"lid hits the base at {a} degrees: {b}")
            elif v > 0.02:
                faults.append(f"lid hits the base at {a:.0f} degrees: {v:.3f}")
        # Two angles, because the boolean operation fails now and then
        if max(common(r.base, moved_by(r.lid, r.lid_motion, turn(a))) for a in (-2, -3)) < 0.5:
            faults.append("lid can turn past closed")
        low = moved_by(r.lid, r.lid_motion, turn(r.lid_angle)).BoundBox.ZMin
        if low < -p.bottom - 0.5:
            faults.append(f"open lid goes through the table: {low:.1f}")
        if p.spring:
            return "; ".join(faults)
        for a in (5, 45, 100):
            q = moved_by(clip, axis, turn(a))
            v = common(q, r.lid) + common(q, r.base)
            if v > 0.02:
                faults.append(f"latch joint hits at {a} degrees: {v:.3f}")
        if common(moved_by(clip, axis, turn(-5)), r.base) + common(moved_by(clip, axis, turn(-5)), r.lid) > 50:
            faults.append("latch axis is off")
    elif p.clips:
        width = clip.BoundBox.DiagonalLength
        for d in (0.5, 2, 5, 10, width):
            q = moved_by(clip, axis, slide(d))
            v = common(q, r.lid) + common(q, r.base)
            if v > 0.02:
                faults.append(f"clip hits sliding off {d:.1f}: {v:.3f}")
        q = moved_by(clip, axis, slide(-1.5))
        if common(q, r.lid) + common(q, r.base) < 0.05:
            faults.append("clip does not wedge")
    return "; ".join(faults)


def pinned(r, p, expect):
    """The result with the screws of its hinge in the base."""
    z, screws, (head, high) = pivots.Pivot(p), [], socket_head(p.screw_diameter)
    level = r.lid_motion.Base.z
    expect(level + z.ear <= p.roof + 1e-6, "ears are higher than the lid")
    for t in r.hooks:
        way = -1 if t.flip else 1
        bar = lambda radius, a, b: placed(Part.makeCylinder(radius, b - a, V(way * a, -z.out, 0), V(way, 0, 0)), t, level)
        screws.append(bar(z.radius, high - z.half, z.half))
        nut = bar(nut_size(p.screw_diameter)[0] / 2 + p.nut_clearance - 0.02, z.half - z.nut_depth, z.half + 3)
        for what, tool in (("screw", bar(head / 2, -z.half - p.screw_length - 1, high - z.half)), ("nut", nut)):
            expect(common(tool, r.base) + common(tool, r.lid) < 0.01, f"no way in for a hinge's {what}")
        axis = r.lid_motion.inverse().multVec(t.placement.multVec(V(0, -z.out, level)))
        expect(math.hypot(axis.x, axis.y) < 1e-3, "hinges are not in line")
    return replace(r, base=r.base.fuse(screws))


def screwed(name, r, p, expect):
    """The lid lies on stops, lifts off freely, and its screws fit and hold."""
    roof = p.total_height + p.top
    expect(len(r.tabs) == (p.count or 4), f"{len(r.tabs)} screws")
    box, spots = r.gasket.BoundBox, [t.placement.Base for t in r.tabs]
    if name.split("/")[0] in ("rect", "rounded") and len(spots) == 4:
        expect(all(min(math.hypot(q.x - x, q.y - y) for q in spots) < max(6, 1.5 * p.side) for x in (box.XMin, box.XMax) for y in (box.YMin, box.YMax)), "not at the corners")
    expect(common(r.base, moved(r.lid, V(0, 0, -0.2))) > 0.2 * len(r.tabs), "nothing stops the lid")
    for d in (0.3, 2, 10):
        expect(common(r.base, moved(r.lid, V(0, 0, d))) < 0.01, f"the lid hits the base when raised {d}")
    for t in r.tabs:
        at = t.placement.Base
        rod = lambda a, b, radius: Part.makeCylinder(radius, b - a, V(at.x, at.y, a))
        tube = lambda a, b, outer, inner: rod(a, b, outer).cut(rod(a, b, inner))
        # From above: how far down there is room for the head, and what is under it
        wide = (socket_head(p.screw)[0] if p.socket_head else screws.flat_head(p.screw)) / 2
        edge = V(at.x + wide - 0.05, at.y, 0)
        seat = next(z for z in (roof - 0.05 * k for k in range(800)) if r.lid.isInside(edge + V(0, 0, z), 1e-4, False)) + 0.05
        tip = seat - p.lid_screw_length
        expect(common(rod(tip, seat, p.screw / 2), r.base) + common(rod(tip, roof, p.screw / 2), r.lid) < 0.01, "a screw does not fit")
        expect(common(tube(p.split_height + p.gasket, seat, wide, p.screw / 2 + 0.3), r.lid) > 3, "nothing under a screw's head")
        if p.nuts:
            flats = nut_size(p.screw)[0] / 2
            out = t.placement.Rotation.multVec(V(0, -1, 0))
            disc = rod(tip + 0.45, tip + 0.45 + nut_size(p.screw)[1], flats)
            expect(all(common(moved(disc, out * k), r.base) < 0.01 for k in (0, 1, 2, 4, 8)), "a nut does not go in")
            expect(common(moved(disc, V(0, 0, -0.6)), r.base) > 1, "a nut falls out")
            expect(common(tube(tip + nut_size(p.screw)[1] + 0.9, tip + nut_size(p.screw)[1] + 2.4, flats, flats - 0.5), r.base) > 1, "a nut holds on nothing")
        else:
            top = p.split_height + p.gasket
            expect(tip < top - 1 - 0.75 * p.insert_length, "a screw is too short for its insert")
            ring = tube(top - 1 - p.insert_length, p.split_height, p.insert_hole / 2 + 1.1, p.insert_hole / 2 + 0.05)
            expect(common(ring, r.base) > 0.9 * ring.Volume, "little plastic around an insert")
    expect(r.hardware.startswith(f"{len(r.tabs)} screws M{p.screw:g} x {p.lid_screw_length:g} mm"), r.hardware)


def slices(shape, along, positions):
    result = []
    for x in positions:
        wires = shape.slice(along, x)
        faces = Part.makeFace(wires, "Part::FaceMakerBullseye") if wires else None
        result.append(faces)
    return result


def swings(r, p):
    """Raise the front of the lid in steps; at each angle some small shift must be free.

    The motion stays in planes across the hooks, so 2D slices show every collision in them.
    """
    place = r.hooks[0].placement
    out = place.Rotation.multVec(V(0, -1, 0))
    along = place.Rotation.multVec(V(1, 0, 0))
    pivot = place.Base + out * 5 * p.nozzle + V(0, 0, p.split_height + p.gasket)
    spots = {round(t.placement.Base.dot(along), 3) for t in r.hooks}
    for t in r.tabs:
        for e in (-0.5 * p.screw_length + 0.8, 0.5 * p.screw_length - 0.8, 0):
            spots.add(round(t.placement.multVec(V(e, 0, 0)).dot(along), 3))
    box = [v.Point.dot(along) for v in r.base.Vertexes]
    lo, hi = min(box), max(box)
    spots |= {round(lo + (hi - lo) * f, 3) for f in (0.02, 0.2, 0.5, 0.8, 0.98)}
    spots = sorted(spots)
    front = App.Rotation(along, 10).multVec(out * -1)
    assert front.z > 0, "the simulated lid must open upward"
    pairs = [q for q in zip(slices(r.base, along, spots), slices(r.lid, along, spots)) if all(q)]
    shift = 0.0
    for angle in (1, 2, 4, 8, 15, 25, 40):
        found = None
        for k in range(0, 40):
            for dz in (0, 0.2, 0.5, 1.0):
                for i, (base, lid) in enumerate(pairs):
                    q = lid.copy()
                    q.rotate(pivot, along, angle)
                    q.translate(out * (shift + 0.1 * k) + V(0, 0, dz))
                    if base.common(q).Area > 0.02:
                        pairs.insert(0, pairs.pop(i))  # likely to collide again: try it first
                        break
                else:
                    found = shift + 0.1 * k
                    break
            if found is not None:
                break
        if found is None:
            return f"lid jams at {angle} degrees"
        shift = found
    return "" if shift < 6 else "lid needs too large a shift"


def bridges(shape, up, bed):
    """Flat ceilings short enough to print as bridges (over screw holes and nut pockets)."""
    found = []
    for f in shape.Faces:
        b = f.BoundBox
        if f.Surface.TypeId == "Part::GeomPlane" and b.ZLength < 1e-6 and f.normalAt(0, 0).dot(up) < -0.99:
            e = sorted(q.Length for q in f.Edges)
            if e[0] < 4.2 and f.Area < 25 and abs(b.ZMin - bed) > 0.01:
                found.append(f.Area)
    return found


def enclosed(wire, p):
    """The finished Result around a wire, higher if the closure needs that."""
    if p.full_height:
        p = replace(p, split_height=max(0.0, p.total_height - p.gasket))
    grow = lambda q, split, total: replace(q, split_height=q.split_height + split, total_height=q.total_height + total)
    result, _low = fitted(lambda q: enclosure.build(Outline(wire), q), p, grow)
    enclosure.trim(result)
    return result


def overhang(shape, up):
    """Area of faces steeper than 45 degrees that are not on the bed.

    3 degrees of slack, because flat facets on a 45 degree cone are not exactly 45.
    """
    pts, tris = shape.tessellate(0.02)
    bed = min(p.dot(up) for p in pts)
    bad = 0.0
    for a, b, c in tris:
        a, b, c = pts[a], pts[b], pts[c]
        n = (b - a).cross(c - a)
        if n.Length < 1e-9:
            continue
        if n.dot(up) / n.Length < -math.cos(math.radians(42)) and max(a.dot(up), b.dot(up), c.dot(up)) > bed + 0.01:
            bad += n.Length / 2
    return bad


def moved(s, v):
    s = s.copy()
    s.translate(v)
    return s


def common(a, b):
    return a.common(b).Volume


def holding(a, b):
    """The overlap of parts that should hold each other.

    FreeCAD sometimes finds none at all between parts that clearly overlap.  Then it looks again with b
    shifted a little, both ways, so that parts that only touch do not count.
    """
    nudge = V(0.003, 0.002, 0.004)
    return common(a, b) or min(common(a, moved(b, nudge)), common(a, moved(b, nudge * -1)))


def springs(r, p, expect):
    """Spring catches hold, let go when pushed in, and can be reached."""
    out = r.hooks[0].placement.Rotation.multVec(V(0, -1, 0))
    turn = lambda a: r.lid_motion.multiply(App.Placement(V(), App.Rotation(V(0, 0, 1), a))).multiply(r.lid_motion.inverse())

    def held(lid, most):
        worst = 0
        for a in most:
            s = lid.copy()
            s.Placement = turn(a).multiply(s.Placement)
            worst = max(worst, common(r.base, s))
        return worst

    expect(held(r.lid, (0.3, 0.6, 1, 2)) > 0.1 * len(r.tabs), "springs do not hold")
    catch, half = 1.5 * p.engagement, r.tabs[0].width / 2
    parting = p.split_height + p.gasket
    below = Part.makeBox(1000, 1000, 100, V(-500, -500, parting - 100))
    for t in r.tabs:
        zone = Part.makeBox(2 * half, 40, 100, V(-half, -40.3, parting - 100))
        zone.Placement = t.placement.multiply(zone.Placement)
        spring = r.lid.common(zone)
        inward = t.placement.Rotation.multVec(V(0, 1, 0))
        box = t.placement.inverse()
        s = spring.copy()
        s.Placement = box.multiply(s.Placement)
        lid_edge = r.base.copy()
        lid_edge.Placement = box.multiply(lid_edge.Placement)
        reach = -s.BoundBox.YMin
        wall = -lid_edge.common(Part.makeBox(2 * half + 8, 60, 3, V(-half - 4, -60, parting - 4))).BoundBox.YMin
        expect(catch < reach - wall < 3, f"pad stands out {reach - wall:.2f}")
        # Bent like a beam: shifting the lower part shows whether there is room.
        low = spring.common(moved(below, V(0, 0, -3 - p.gasket)))
        for d in (0.5, 1.0):
            expect(common(r.base, moved(low, inward * d * (catch + 0.05))) < 0.02, "no room to push the spring in")
        free = moved(low, inward * (catch + 0.05))
        for up in (1, 3, 6):
            expect(common(r.base, moved(free, V(0, 0, up))) < 0.02, f"pushed in, the spring is still held at {up}")


def check(name, wire, variant):
    p = Params(**{**BASE, **variant})
    r, bad, took = faults(p, name, wire)
    print(f"{'FAIL' if bad else 'ok  '} {name:13s} tabs={len(r.tabs)} w={sorted({round(t.width,1) for t in r.tabs})} "
          f"strain={r.strain:.4f} {took:.1f}s {'; '.join(bad)} {r.warnings or ''}")
    return not bad


def faults(p, name, wire):
    t0 = time.time()
    r = enclosure.build(Outline(wire), p)
    took = time.time() - t0
    bad = []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    up = V(0, 0, 1)
    parts = {"base": (r.base, up), "lid": (r.lid, up * -1), "gasket": (r.gasket, up), "clip": (r.clip, up)}
    for n, (s, u) in parts.items():
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} not a valid solid")
        o = overhang(s, u)
        latched, hinged = len(r.tabs) * (p.hooks and not p.spring), len(r.hooks) * p.pins
        if latched + hinged and n in ("base", "lid"):
            spans = bridges(s, u, s.BoundBox.ZMin if u.z > 0 else s.BoundBox.ZMax)
            expect(len(spans) == (0 if p.teardrop else 4 * latched + (4 if n == "base" else 1) * hinged), f"{n} has {len(spans)} bridges")
            o -= sum(spans)
            if p.teardrop:  # the two upper sides of each nut pocket slope 30 degrees
                roofs = [
                    f.Area
                    for f in s.Faces
                    if f.Surface.TypeId == "Part::GeomPlane"
                    and abs(f.normalAt(0, 0).dot(u) + math.cos(math.radians(30))) < 1e-3
                ]
                expect(len(roofs) == 2 * (latched + hinged * (n == "base")), f"{n} has {len(roofs)} nut pocket roofs")
                o -= sum(roofs)
        if p.screws and (n == "base" and p.nuts or n == "lid" and p.socket_head):
            bed = s.BoundBox.ZMin if u.z > 0 else s.BoundBox.ZMax
            level = [f for f in s.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).dot(u) < -0.99]
            o -= sum(f.Area for f in level if abs(f.BoundBox.ZMin - bed) > 0.01 and f.Area < 25)  # printed as bridges
        expect(o < 0.05, f"{n} overhang {o:.2f} mm2")
    inner = Outline(wire).prism(0, 0, p.total_height)
    for n in ("base", "lid", "gasket"):
        v = common(inner, parts[n][0])
        expect(v < 0.01, f"{n} intrudes {v:.3f}")
    v = common(r.base, r.lid)
    expect(v < 0.02, f"base/lid collide {v:.3f}")
    v = common(r.base, r.gasket)
    expect(v < 0.02 or p.lip and not p.gasket, f"base/gasket collide {v:.3f}")
    if p.gasket > 0 and p.side >= 2.7 * p.nozzle + 0.11:
        # A lip on the base holds the gasket, level with the part that does not bend.
        for d in (V(0.5, 0, 0), V(-0.5, 0, 0), V(0, 0.5, 0), V(0, -0.5, 0)):
            expect(holding(r.base, moved(r.gasket, d)) > 0.05, "gasket can slide off")
        flat = [f.BoundBox.ZMin for f in r.gasket.Faces if f.BoundBox.ZLength < 1e-6]
        level = min(q for q in flat if q > p.split_height + 0.01)
        if abs(r.gasket.BoundBox.ZLength - p.gasket) < 1e-6:  # a plain flat ring
            level = p.split_height + p.gasket / 2
        lip = [f for f in r.base.Faces if f.BoundBox.ZLength < 1e-6 and abs(f.BoundBox.ZMin - level) < 1e-6]
        expect(sum(f.Area for f in lip) > 0.8 * p.nozzle * r.gasket.BoundBox.XLength, "lip is not level with the gasket")
        expect(level < p.split_height + p.gasket - 0.1, "lip could touch the lid")
        width = 2 * sum(f.Area for f in lip) / sum(w.Length for f in lip for w in f.Wires)
        expect(width >= p.nozzle, f"lip is {width:.2f} mm wide, narrower than the nozzle")
    # Lifting the lid must meet resistance.
    lifted = moved(r.lid, up * (0.3 if p.clips else 0.5))
    if (p.side < 1.3 and not p.hooks and not p.screws) or p.split_height < 10:
        expect(any("side wall" in w or "tabs are only" in w for w in r.warnings), "no warning given")
    if p.pins:
        count = 2 * len(r.tabs) * (not p.spring) + len(r.hooks)
        expect(r.hardware.startswith(f"{count} screw") and r.hardware.endswith((f"{count} nut", f"{count} nuts")), r.hardware)
        r = pinned(r, p, expect)
    fault = motions(r, p)
    expect(not fault, fault)
    if p.hooks:
        out = r.hooks[0].placement.Rotation.multVec(V(0, -1, 0))
        expect(common(r.base, lifted) > 0.3 * len(r.hooks), "hooks do not hold the lid down")
        for d in (-0.6, 0.6):
            expect(common(r.base, moved(r.lid, out * d)) > 0.1, f"lid slides {d} off its hinge")
        if p.spring:
            springs(r, p, expect)
            return r, bad, took
        for pl, t in list(zip(r.clip_placements, r.tabs))[:1]:
            c = r.clip.copy()
            c.Placement = pl.multiply(c.Placement)
            z = latches.Sizes(p)
            axis = t.placement.multVec(V(0, -z.out, 0))
            local = c.copy()
            local.Placement = t.placement.inverse().multiply(local.Placement)
            stick = -local.BoundBox.YMin - z.front
            if p.flat_latch:
                expect(stick < 0.01, f"flat latch sticks out {stick:.2f}")
            # Only the preload may overlap the screw it closes under.
            turning = r.clip_placements[0].multiply(r.clip_motion).Base.z
            expect((turning < p.parting - p.latch_drop) == p.latch_on_base, "the latch turns on the wrong part")
            low = 2 * (p.parting - p.latch_drop) - turning
            screw = Part.makeCylinder(z.radius, 60, V(-30, -z.out, low), V(1, 0, 0))
            overlap = local.common(screw).Volume / z.width
            expect(0 < overlap < 2 * z.radius * z.preload, f"catch overlap {overlap:.3f} mm2")
            expect(c.BoundBox.ZMin > -p.bottom - 0.01 and c.BoundBox.ZMax < p.roof + 0.01, "latch is longer than the case is high")
            for angle in (0, 5, 20, 45, 70, 95):
                for n in ("base", "lid"):
                    q = c.copy()
                    q.rotate(V(axis.x, axis.y, turning), t.placement.Rotation.multVec(V(1, 0, 0)), angle if p.latch_on_base else -angle)
                    v = common(q, parts[n][0])
                    expect(v < 0.02, f"latch at {angle} degrees hits the {n}: {v:.3f}")
        # A nut with a little less than the clearance around it fits; with a little more it does not.
        t, z = r.tabs[0], latches.Sizes(p)
        turning, level = r.clip_placements[0].multiply(r.clip_motion).Base.z, p.parting - p.latch_drop
        low = level - abs(turning - level)
        flats, depth = screws.nut_size(p.screw_diameter)
        for extra, fits in ((-0.01, True), (0.02, False)):
            size = (flats / 2 + p.nut_clearance + extra) * 2 / math.sqrt(3)
            first = math.pi / 6 if p.teardrop else 0
            ring = [
                (z.out + size * math.cos(first + i * math.pi / 3), low + size * math.sin(first + i * math.pi / 3))
                for i in range(6)
            ]
            nut = placed(wall_prism(ring, z.half - depth, z.half), t, 0)
            v = common(r.base, nut)
            expect((v < 0.001) == fits, f"nut with {extra:+} mm: overlap {v:.4f}")
        # The head goes in all the way, and the latch is in the middle between equal ears.
        head, high = screws.socket_head(p.screw_diameter)
        rod = lambda radius, a, b: placed(Part.makeCylinder(radius, b - a, V(a, -z.out, low), V(1, 0, 0)), t, 0)
        screw = rod(head / 2, -z.half - 5, high - z.half).fuse(rod(p.screw_diameter / 2, high - z.half, high + p.screw_length - z.half))
        expect(common(r.base, screw) < 1e-3 and abs(high + p.screw_length - 2 * z.half) < 0.01, f"the screw is in the way by {common(r.base, screw):.3f}")
        expect(common(r.base, rod(head / 2, -z.half, high + 0.2 - z.half)) > 0.1, "the head has nothing to rest on")
        (a, b), (c, d) = z.ears
        x = [q.x for q in (v.Point for v in local.Vertexes)]
        expect(abs(a + d) + abs(b + c) + abs(min(x) + max(x)) < 1e-6 and max(x) < c - 0.5 * p.clearance, f"latch from {min(x):.2f} to {max(x):.2f} between ears at {b:.2f} and {c:.2f}")
        jam = "" if p.slots or p.pins else swings(r, p)
        expect(not jam, jam)
    elif p.screws:
        screwed(name, r, p, expect)
    elif not p.clips:
        v = common(r.base, lifted)
        expect(v > 0.02 * len(r.tabs), f"snap does not engage {v:.3f}")
        # A tab only has to flex by the engagement.
        v = common(r.lid, Outline(wire).prism(p.side - p.engagement - 0.01, -5, p.split_height))
        expect(v < 0.05, f"ridge deeper than engagement {v:.3f}")
    else:
        for t, pl in zip(r.tabs, r.clip_placements):
            c = r.clip.copy()
            c.Placement = pl.multiply(c.Placement)
            along = t.placement.Rotation.multVec(V(1, 0, 0))
            out = t.placement.Rotation.multVec(V(0, -1, 0))
            for d in (0, 2, t.width / 2, t.width):
                for n in ("base", "lid"):
                    v = common(moved(c, along * d), parts[n][0])
                    expect(v < 0.02, f"clip hits {n} at slide {d}: {v:.3f}")
            expect(common(moved(c, out * 0.6), r.base) > 0.1, "clip pulls off outward")
            expect(common(moved(c, along * -0.8), r.base) > 0.05, "clip does not wedge")
            expect(common(c, lifted) > 0.1, "clip does not hold the lid")
    return r, bad, took


TOO_SMALL = {
    ("small_circle", "lip_snap_thin"),  # no two places for tabs
    ("small_circle", "drop_m4"),  # a latch around a 20 mm screw is wider than the wall is flat
}


def main():
    names = os.environ.get("CASES", ",".join(OUTLINES)).split(",")
    chosen = os.environ.get("VARIANTS", ",".join(VARIANTS)).split(",")
    ok = True
    for n in names:
        for vn, v in ((k, VARIANTS[k]) for k in chosen):
            try:
                ok &= check(f"{n}/{vn}", OUTLINES[n](), v)
            except CaseError as e:
                print(f"REFUSED {n}/{vn}: {e}")
                ok &= (n, vn) in TOO_SMALL
            except Exception:
                ok = False
                print(f"CRASH {n}/{vn}\n{traceback.format_exc()}")
            sys.stdout.flush()
    print("ALL OK" if ok else "SOME FAILED")


if "HELPERS" not in os.environ:  # test_battery.py uses the functions above
    main()
