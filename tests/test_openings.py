# SPDX-License-Identifier: MIT
"""Openings and mounting posts in every wall.  Run with freecadcmd; PART=walls,grills,posts,lowest,behind,holders,antennas,snapped,plugs,flat_plugs,limits"""

import math
import os

import FreeCAD as App
import Part
from helpers import expect, moved, run_parts, steep, tub

from freecad.snapfitcase.geometry.basics import screws
from freecad.snapfitcase.geometry.basics.solids import CaseError, block
from freecad.snapfitcase.geometry.on_walls import antenna_jig, antenna_tuning, grill
from freecad.snapfitcase.geometry.on_walls import cutouts as op, site

V, UP = App.Vector, App.Vector(0, 0, 1)
L, W, H = 80.0, 60.0, 40.0


def frame(name):
    """An outside plane with its origin in the middle, x to the right and y up seen from outside"""
    at, x, z = {
        "Bottom": (V(L / 2, W / 2, 0), V(1, 0, 0), V(0, 0, -1)),
        "Front": (V(L / 2, 0, H / 2), V(1, 0, 0), V(0, -1, 0)),
        "Back": (V(L / 2, W, H / 2), V(-1, 0, 0), V(0, 1, 0)),
        "Right": (V(L, W / 2, H / 2), V(0, 1, 0), V(1, 0, 0)),
        "Left": (V(0, W / 2, H / 2), V(0, -1, 0), V(-1, 0, 0)),
    }[name]
    return App.Placement(at, App.Rotation(x, z.cross(x), z, "ZXY"))


def rect(w, h, x=0, y=0):
    p = [V(x - w / 2, y - h / 2), V(x + w / 2, y - h / 2), V(x + w / 2, y + h / 2), V(x - w / 2, y + h / 2)]
    return Part.makePolygon(p + p[:1])


def ell(x=0, y=0):
    p = [V(x + a, y + b) for a, b in ((-5, -4), (5, -4), (5, 0), (0, 0), (0, 4), (-5, 4))]
    return Part.makePolygon(p + p[:1])


def slot(x=0, y=0):
    a, r = 4, 2
    return Part.Wire([
        Part.makeLine(V(x - a, y - r), V(x + a, y - r)), Part.Arc(V(x + a, y - r), V(x + a + r, y), V(x + a, y + r)).toShape(),
        Part.makeLine(V(x + a, y + r), V(x - a, y + r)), Part.Arc(V(x - a, y + r), V(x - a - r, y), V(x - a, y - r)).toShape(),
    ])


def ring(r, x=0, y=0):
    return Part.Wire(Part.makeCircle(r, V(x, y, 0)))


def placed(wires, at):
    out = []
    for w in wires:
        w = w.copy()
        w.Placement = at.multiply(w.Placement)
        out.append(w)
    return out


def through(shape, at, x, y):
    """Material met going into the case from a point of the sketch, up to the middle of the box."""
    a, b = at.multVec(V(x, y, 1)), at.multVec(V(x, y, -19))
    return sum(e.Length for e in shape.common(Part.makeLine(a, b)).Edges)


def far_side(shape, at, x, y):
    """How far in the material reaches there, whatever is cut into it from outside."""
    line = Part.makeLine(at.multVec(V(x, y, 1)), at.multVec(V(x, y, -19)))
    return max(-at.inverse().multVec(v.Point).z for v in shape.common(line).Vertexes)


def walls():
    for wall, floor in ((2.0, 1.2), (1.2, 0.8), (4.0, 3.0)):
        body = tub(L, W, H, wall, floor)
        for name in ("Bottom", "Front", "Back", "Left", "Right"):
            at, thick = frame(name), floor if name == "Bottom" else wall
            level = name == "Bottom"
            wires = placed([rect(12, 7, -12, 0), ell(4, 0), slot(16, 0), ring(2.5, -12, 10)], at)
            for style in [q for q in site.STYLES if q != site.PLUG]:
                r = op.build(body, wires, at, V(0, 0, 1), site.Params(style=style))
                tag = f"{style}, {name}, wall {thick}"
                good = r.shape.isValid() and len(r.shape.Solids) == 1 and abs(r.wall - thick) < 1e-6 and not r.warnings
                left = [through(r.shape, at, *q) for q in ((-12, 0), (2, -2), (16, 0), (-12, 10))]
                if style == site.GRILL:
                    left = []  # it has a test of its own
                want = 0.0 if style != site.SKIN else (0.4)
                good = good and all(abs(v - want) < 1e-3 for v in left)
                over = steep(r.shape, V(0, 0, 1), 0)
                # Only the short ceilings of the openings themselves may be bridged
                roof = {site.OPEN: thick, site.BEVELLED: 0.41, site.SKIN: 0.05, site.WINDOW: 0.85, site.GRILL: 2 * thick}[style] * 40
                limit = 0.05 if level else roof
                expect(good and over <= limit, f"{tag}: left {[round(v, 2) for v in left]}, overhang {over:.1f} of {limit:.1f} {r.warnings or ''} {r.hardware}")
                expect(r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3, f"{tag}: nothing sticks out")
                if style == site.WINDOW:
                    lip = 0.8 if not level else 0.6
                    pane = Part.Face(rect(16, 11, -12, 0)).extrude(V(0, 0, -1))
                    pane.translate(V(0, 0, -lip))
                    pane.Placement = at.multiply(pane.Placement)
                    slab = Part.Face(rect(16, 11, -12, 0)).extrude(V(0, 0, 0.2))
                    slab.translate(V(0, 0, -lip))
                    slab.Placement = at.multiply(slab.Placement)
                    expect(r.shape.common(pane).Volume < 1e-3 and r.shape.common(slab).Volume > 0.2 * (16 * 11 - 12 * 7) * 0.95, f"{tag}: the pane fits and rests on its ledge")


def corners(face):
    u0, u1, v0, v1 = face.ParameterRange
    return [(u, v) for u in (u0, (u0 + u1) / 2, u1) for v in (v0, v1)]


def grills():
    """The holes are as wide as asked for, straight through, and the plastic between them is not too thin."""
    body = tub(L, W, H, 2.0, 1.2)
    for name in os.environ.get("WALLS", "Bottom,Front,Left").split(","):
        for turn in map(int, os.environ.get("TURNS", "0,90").split(",")):  # also from a sketch that lies on its side
            at = frame(name) * App.Placement(V(), App.Rotation(V(0, 0, 1), turn))
            thick = 1.2 if name == "Bottom" else 2.0
            for shape, wire in (("rectangle", rect(30, 16)), ("circle", ring(9)), ("ell", ell())):
                area = Part.Face(wire).Area
                for pattern in grill.PATTERNS:
                    for gap, bar in ((3.0, 0.0), (2.0, 2.0)):
                        r = op.build(body, placed([wire], at), at, V(0, 0, 1), site.Params(style=site.GRILL, pattern=pattern, gap=gap, bar=bar))
                        cut = body.cut(r.shape)
                        free = cut.Volume / thick / area
                        tag = f"{pattern} {gap:g}/{bar:g}, {shape} at {name} turned {turn}"
                        good = r.shape.isValid() and len(r.shape.Solids) == 1 and len(cut.Solids) > 1 and not r.warnings
                        apart = min(a.distToShape(b)[0] for i, a in enumerate(cut.Solids) for b in cut.Solids[:i] if (a.CenterOfMass - b.CenterOfMass).Length < 3 * (gap + 2))
                        inside = cut.cut(Part.Face(placed([wire], at)[0]).extrude(at.Rotation.multVec(V(0, 0, -thick)))).Volume
                        # Whatever hangs over is a bridge, or a shallow roof, that is no wider than a gap.
                        roofs = [f.BoundBox for f in r.shape.Faces if f.BoundBox.ZMin > 0.01 and any(f.normalAt(*uv).z < -0.72 for uv in corners(f))]
                        wide = max((min(b.XLength, b.YLength) if name == "Bottom" else b.YLength if name == "Left" else b.XLength for b in roofs), default=0)
                        good = good and apart > (bar or 1.2) - 1e-4 and inside < 1e-3 and wide < gap + 1e-3
                        expect(good and 0.2 < free < 0.85, f"{tag}: {len(cut.Solids)} holes, {free:.0%} open, {apart:.2f} apart, bridges {wide:.1f} {r.warnings or ''}")
    at = frame("Front")
    r = op.build(body, placed([rect(70, 30)], at), at, V(0, 0, 1), site.Params(style=site.GRILL, pattern=grill.BARS))
    expect(max(s.BoundBox.ZLength for s in body.cut(r.shape).Solids) < grill.LONGEST, "long bars are tied together")


def posts():
    for wall, floor in ((2.0, 1.2), (1.2, 0.8), (4.0, 3.0)):
        body = tub(L, W, H, wall, floor)
        for name in os.environ.get("WALLS", "Bottom,Front,Back,Left,Right").split(","):
            at, thick = frame(name), floor if name == "Bottom" else wall
            level = name == "Bottom"
            for inserts in (True, False):
                for d in (2.2, 2.7, 3.2, 4.3):
                    spots = [(-14, -9), (14, -9), (14, 9), (-14, 9)]
                    wires = placed([rect(20, 10)] + [ring(d / 2, *q) for q in spots], at)
                    r = op.build(body, wires, at, V(0, 0, 1), site.Params(circles=site.POSTS, inserts=inserts, height=8))
                    over = steep(r.shape, V(0, 0, 1), 0)
                    solid = all(through(r.shape, at, *q) >= 0.59 for q in spots)
                    carried(r, name)
                    m = screws.smallest_holding(d)
                    pocket = screws.usual_insert(m)[0] if inserts else 0.85 * m + 0.1
                    reach = r.shape.isInside(at.multVec(V(-14 + pocket / 2 + 0.5, -9, -thick - 7.9)), 1e-6, True)
                    limit = 0.05 if level else thick * 20 + 4 * (8 + thick) * 0.75 * pocket  # the opening's and the screw holes' own ceilings
                    expect(r.shape.isValid() and len(r.shape.Solids) == 1 and solid and reach and over <= limit and not r.warnings,
                           f"posts M{d}, {name}, wall {thick}: overhang {over:.1f} of {limit:.1f}; {r.hardware} {r.warnings or ''}")


def lowest():
    """Posts without a set height: the hole goes into the wall, which stays closed, and is as deep as an insert or screw needs."""
    for printer in ({}, dict(nozzle=0.6, layer=0.3)):
        for name in ("Bottom", "Front", "Left"):
            for thick in (1.2, 2.0, 3.0, 7.0):
                for inserts in (True, False):
                    at, spot = frame(name), (3, 2)
                    r = op.build(tub(L, W, H, thick, thick), placed([ring(1.25, *spot)], at), at, V(0, 0, 1), site.Params(circles=site.POSTS, inserts=inserts, **printer))
                    edge = (screws.usual_insert(2)[0] if inserts else 1.8) / 2 + 0.4
                    closed, top = through(r.shape, at, *spot), through(r.shape, at, spot[0] + edge, spot[1])
                    carried(r, name)
                    deep = 3.0 if inserts else 4.0
                    least = max(0.8, 2 * printer.get("nozzle", 0.4)) if name != "Bottom" else max(0.6, 3 * printer.get("layer", 0.2))
                    good = r.shape.isValid() and len(r.shape.Solids) == 1 and not r.warnings and closed >= least - 0.01 and top - closed >= deep - 0.01
                    expect(good and top <= max(thick + site.SHORTEST, deep + least + 0.1) + 0.01,
                           f"lowest posts in {name}, wall {thick}, {'insert' if inserts else 'screw'}: top at {top:.2f}, closed {closed:.2f}; {r.hardware} {r.warnings or ''}")


def behind():
    """A display right behind its opening: the wall is thicker where its posts would be too long, too short, or in the way."""
    spots = [(2.49 + a * 13.97, -0.82 + b * 8.255) for a in (-1, 1) for b in (-1, 1)]
    for printer in ({}, dict(nozzle=0.6, layer=0.3)):
        for name in ("Bottom", "Front", "Left"):
            for height, longest in ((4.5, 0), (8, 0), (1.6, 1.6), (4.5, 1.6)):
                at, wall, up = frame(name), 1.2 if name == "Bottom" else 2.0, V(0, 0, 1)
                wires = placed([rect(24.4, 7.6)] + [ring(1.25, *q) for q in spots], at)
                r = op.build(tub(L, W, H, 2.0, 1.2), wires, at, up, site.Params(style=site.BEVELLED, circles=site.POSTS, inserts=False, height=height, longest=longest, **printer))
                way = placed([Part.Face(rect(24.39, 7.59)).extrude(V(0, 0, -20))], at)[0]
                # Beside a post and a slope: the wall's depth there, and that of the post
                thick, top = (far_side(r.shape, at, *q) for q in ((2.49, 8.5), (spots[1][0], spots[1][1] + 1.4)))
                carried(r, name)
                post = top - thick
                good = r.shape.isValid() and len(r.shape.Solids) == 1 and not r.warnings and r.shape.common(way).Volume < 1e-3
                good = good and top >= wall + height - 0.01 and (not longest or post < longest + 0.01) and float(r.hardware.split(" to ")[1].split(" mm")[0]) > 3.99
                expect(good, f"display in {name}, {height} mm posts of at most {longest}: wall {thick:.2f}, posts {post:.2f}; {r.hardware} {r.warnings or ''}")


def holders():
    """Brackets, loops and strain relief, in every wall."""
    up = V(0, 0, 1)
    for (wall, floor), printer in (((2.0, 1.2), {}), ((2.4, 1.2), dict(nozzle=0.6, layer=0.3)), ((1.2, 0.8), {})):
        body = tub(L, W, H, wall, floor)
        for name in os.environ.get("WALLS", "Bottom,Front,Back,Left,Right").split(","):
            at, thick, level = frame(name), floor if name == "Bottom" else wall, name == "Bottom"
            make = lambda wires, **k: op.build(body, placed(wires, at), at, up, site.Params(**{**printer, **k}))

            def good(r, tag, limit, parts):
                over = steep(r.shape, up, 0)
                ok = r.shape.isValid() and len(r.shape.Solids) == 1 and over <= limit and r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3
                if parts:
                    b = r.bracket
                    ok = ok and b.isValid() and len(b.Solids) == 1 and b.Placement.isIdentity() and b.common(r.shape).Volume < 1e-3
                expect(ok and not r.warnings, f"{tag}, {name}, wall {thick}: overhang {over:.1f} of {limit:.1f}; {r.hardware} {r.warnings or ''}")

            for inserts in (True, False):
                pocket = screws.usual_insert(2)[0] if inserts else 1.8
                for held in (1.6, 4.0, 9.0):
                    r = make([ring(1.1, -14), ring(1.1, 14)], circles=site.HOLD, held=held, height=6, inserts=inserts)
                    carried(r, name)
                    # The part that is held: it fits, but for the last layer, which is squeezed
                    lift = printer.get("layer", 0.2)
                    part = Part.makeBox(18, 5, held - lift - 0.01, V(-9, -2.5, -thick - held + lift))
                    part.Placement = at.multiply(part.Placement)
                    more = Part.makeBox(18, 5, held, V(-9, -2.5, -thick - held))
                    more.Placement = at.multiply(more.Placement)
                    pressed = r.bracket.common(more).Volume / 90
                    good(r, f"bracket on {held} mm", 0.05 if level else 2 * 10 * 0.75 * pocket, True)
                    expect(r.bracket.common(part).Volume < 1e-3 and abs(pressed - lift) < 0.05, f"it presses {pressed:.2f} mm on the part")
                for cable in (3.0, 5.0, 8.0):
                    r = make([ring(cable / 2)], circles=site.RELIEF, inserts=inserts)
                    good(r, f"strain relief for {cable} mm", 2 * 8 * pocket + 2 * cable * thick, True)
                    line = Part.makeCylinder(0.35 * cable, 18, V(0, 0, -17.9), V(0, 0, 1))
                    line.Placement = at.multiply(line.Placement)
                    whole = Part.makeCylinder(0.5 * cable + 0.3, 18, V(0, 0, -17.9), V(0, 0, 1))
                    whole.Placement = at.multiply(whole.Placement)
                    expect(line.common(r.shape.fuse(r.bracket)).Volume < 1e-3, "the cable passes")
                    expect(whole.common(r.bracket).Volume > 0.05 and whole.common(r.shape).Volume > 0.05, "and is held on both sides")
            for wire in (1.5, 3.0, 6.0):
                for way in site.WAYS:
                    r = make([ring(wire / 2, -12), ring(wire / 2, 12)], circles=site.LOOPS, way=way)
                    good(r, f"loops for {wire} mm, {way}", 0.05, False)
                    out = V(0, 1, 0) if way == site.UPWARD else V(1, 0, 0)
                    rods = [Part.makeCylinder(wire / 2, 12, V(x, 0, -thick - wire / 2 - 0.3) - out * 6, out) for x in (-12, 12)]
                    for rod in rods:
                        rod.Placement = at.multiply(rod.Placement)
                    expect(all(rod.common(r.shape).Volume < 1e-3 for rod in rods), "the wires pass")
                    lifted = [rod.copy() for rod in rods]
                    for rod in lifted:
                        rod.translate(at.Rotation.multVec(V(0, 0, -1)) * 1.5)
                    expect(all(rod.common(r.shape).Volume > 0.5 for rod in lifted), "and are held")


def antennas():
    """Jigs for coil antennas, outside every wall."""
    up = V(0, 0, 1)
    kinds = [dict(), dict(threaded=True, turns=5), dict(inside=12, wire=1.5, pitch=4, turns=4, seal=False), dict(wire=0.5, pitch=0.7, turns=8, inside=4)]
    for (wall, floor), printer in (((2.0, 1.2), {}), ((2.4, 1.8), dict(nozzle=0.6, layer=0.3)), ((6.0, 6.0), dict(nozzle=0.6, layer=0.3))):
        body = tub(L, W, H, wall, floor)
        for name in os.environ.get("WALLS", "Bottom,Front,Back,Left,Right").split(","):
            at, thick, level = frame(name), floor if name == "Bottom" else wall, name == "Bottom"
            for coil in kinds if level else kinds[::3]:
                for inserts, turn in ((True, 0), (False, 90)):
                    c = antenna_jig.Coil(**coil)
                    p = site.Params(**printer, circles=site.ANTENNA, coil=c, inserts=inserts, turn=turn)
                    r = op.build(body, placed([ring(3)], at), at, up, p)
                    tag = f"{coil} in {name}, wall {thick}, turned by {turn}"
                    pocket, step = 2.7 if inserts else 1.8, printer.get("layer", 0.2)
                    over = steep(r.shape, up, 0)
                    limit = 2.1 * math.pi * (pocket / 2) ** 2 if level else 2 * 4 * pocket + 3 * (thick + 5)
                    ok = r.shape.isValid() and len(r.shape.Solids) == 1 and r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3 and over <= limit
                    carried(r, name)
                    expect(ok and not r.warnings, f"{tag}: overhang {over:.1f}; {r.hardware} {r.warnings or ''}")
                    # The jig, standing on its flange around the origin
                    jig = r.bracket.copy()
                    jig.Placement = at.inverse()
                    gap = 2 * step if c.seal else 0
                    ok = jig.isValid() and len(jig.Solids) == 1 and abs(jig.optimalBoundingBox(False).ZMin - gap) < 1e-6
                    ok = ok and r.bracket.common(r.shape).Volume < 1e-3 and (r.seal is not None) == c.seal
                    jig.translate(V(0, 0, -gap))
                    expect(ok and hanging(jig) < 0.5 + 0.8 * (c.wire + 0.3) ** 2 / 2 + 0.15 * c.turns, f"the jig is sound, and prints standing: {hanging(jig):.2f}")
                    free, touches = wound(jig, c, 3.0 + c.wire / 2, turn)
                    expect(free and touches, f"the wire lies in the groove, free {free}, on both of its sides {touches}")
                    low = Part.makeCylinder(c.wire / 2, 30, V(c.radius, 0, -30))
                    low.rotate(V(), up, turn)
                    low.Placement = at.multiply(low.Placement)
                    expect(low.common(r.shape).Volume < 1e-6 and (not r.seal or 0 < low.common(r.seal).Volume < 0.4 * c.wire * (thick + 1)), "and through the wall, tight in the seal")
                    if r.seal:
                        flat = r.seal.copy()
                        flat.Placement = at.inverse()
                        box = flat.BoundBox
                        ok = flat.isValid() and len(flat.Solids) == 1 and abs(box.ZMin + thick) < 1e-6 and abs(box.ZMax - 4 * step) < 1e-6
                        pressed = r.seal.common(r.shape).Volume
                        expect(ok and 0.05 < pressed < 5, f"a seal on the wall, with a stub that is squeezed in the hole: {pressed:.2f}")
                        stands = flat.mirror(V(), up)
                        stands.translate(V(0, 0, -stands.BoundBox.ZMin))
                        expect(steep(stands, up, 0) < 0.05, "and prints lying")
                    d = antenna_jig.screw_distance(c, screws.fastener(2.0, inserts, 0, 0, p.nozzle))
                    for x in (-d, d):
                        spot = V(x, 0, 0)
                        spot = App.Rotation(up, turn).multVec(spot)
                        screw = Part.makeCylinder(1.0, 60, V(spot.x, spot.y, gap - 0.5))
                        expect(screw.common(moved(jig, UP * gap)).Volume < 1e-6, "the screws go in from outside")
                        hole = Part.makeCylinder(0.8, 0.1, V(spot.x, spot.y, -0.2))
                        hole.Placement = at.multiply(hole.Placement)
                        closed = Part.makeCylinder(0.8, 0.1, V(spot.x, spot.y, -far_side(r.shape, at, spot.x, spot.y) + 0.2))
                        closed.Placement = at.multiply(closed.Placement)
                        expect(hole.common(r.shape).Volume < 1e-6 and closed.common(r.shape).Volume > 0.99 * closed.Volume, "into holes that are closed inside")
    if "Bottom" not in os.environ.get("WALLS", "Bottom"):
        return
    body, at = tub(L, W, H, 2, 1.2), frame("Bottom")
    for wires, coil, why in (
        ([ring(3, -9), ring(3, 9)], {}, "exactly one circle"), ([ring(3)], dict(pitch=0.8), "pitch must be at least"), ([ring(3)], dict(inside=1.5), "too narrow"),
    ):
        try:
            op.build(body, placed(wires, at), at, up, site.Params(circles=site.ANTENNA, coil=antenna_jig.Coil(**coil)))
            expect(False, why)
        except CaseError as exc:
            expect(why in str(exc), str(exc))
    r = op.build(body, placed([ring(3, 36)], at), at, up, site.Params(circles=site.ANTENNA))
    expect(any("flange is not all" in w for w in r.warnings), f"beyond the edge: {r.warnings}")
    # The numbers of the OpenSCAD jig that the formulas are from, with a core, and with a sheath as well
    close = antenna_tuning.Cover(math.log(5.5 / 4.3))
    for cover, turns in ((antenna_tuning.Cover(), 17.2), (close, 15.6)):
        w = antenna_tuning.wind(antenna_tuning.Antenna(cover=cover), 5, 0.2)
        expect(abs(w.turns - turns) < 0.051 and w.pitch == 2.2, f"{w.turns:.2f} turns, {turns} in OpenSCAD")
    wide = antenna_tuning.wind(antenna_tuning.Antenna(cover=antenna_tuning.Cover(0.1, 15)), 5, 0.2).turns
    expect(15.6 < wide < 17.2, f"a rain cover further away does less: {wide:.2f} turns")
    # As simulated with openEMS: (gap, wall, part of what a close cover does)
    load = lambda cover: antenna_tuning._load(antenna_tuning.Antenna(cover=cover), 6.2, 1.5, 0.644, 5, 3.25, 2.2)
    none, most = load(antenna_tuning.Cover()), load(antenna_tuning.Cover(math.log(5.5 / 4.3), 4.3))
    for gap, thick, part in ((5, 1.6, 0.29), (10, 1.6, 0.10)):
        does = (load(antenna_tuning.Cover(math.log((4 + gap + thick) / (4 + gap)), 4 + gap)) - none) / (most - none)
        expect(abs(does - part) < 0.06, f"a cover {gap} mm away does {does:.2f} of a close one, {part} simulated")
    known = antenna_tuning.wind(antenna_tuning.Antenna(length=300), 20, 0.3)
    expect(known.length == 300 and abs(known.turns * math.hypot(math.pi * 6.5, 2.4) - 280) < 1e-6, "a length that is known is not made longer")
    before = 1e9
    board = Part.makeBox(50, 40, 1.6, V(15, 10, 20))
    for mhz in (315, 433.92, 868.3, 915):
        for name in ("Bottom", "Front"):
            p = site.Params(circles=site.ANTENNA, antenna=antenna_tuning.Antenna(frequency=mhz), board=board, nozzle=0.6, layer=0.3)
            r = op.build(body, placed([ring(3)], frame(name)), frame(name), up, p)
            straight = 18.8 + 1.2 + 4.35 if name == "Bottom" else 8 + 2 + 4.35
            ok = r.bracket.isValid() and len(r.bracket.Solids) == 1 and not r.warnings and f"{straight:.0f} mm of it straight" in r.coil
            expect(ok, f"{name}: {r.coil}; {r.hardware} {r.warnings or ''}")
        turns = float(r.coil.split()[0])
        expect(turns < before and (r.axis[1] - r.axis[0]).getAngle(V(0, -1, 0)) < 1e-6, "fewer for a higher frequency; the axis looks out")
        before = turns
    try:
        antenna_tuning.wind(antenna_tuning.Antenna(frequency=2450), 25, 0.3)
        expect(False, "2.4 GHz")
    except CaseError as exc:
        expect("turns" in str(exc), str(exc))
    a = antenna_tuning.Antenna(frequency=169)
    expect(any("rough guess" in q for q in antenna_tuning.doubts(a, antenna_tuning.wind(a, 25, 0.3))), "outside what was simulated")


def snapped():
    """Jigs that go in from inside, and are held by snaps there."""
    up = V(0, 0, 1)
    kinds = [dict(), dict(seal=False), dict(threaded=True), dict(wire=2.2, pitch=3.2, inside=6, turns=4)]
    for (wall, floor), printer in (((2.0, 1.2), {}), ((2.4, 1.8), dict(nozzle=0.6, layer=0.3, clearance=0.2)), ((5.0, 5.0), {})):
        body = tub(L, W, H, wall, floor)
        for name in os.environ.get("WALLS", "Bottom,Front,Back,Left,Right").split(","):
            at, level = frame(name), name == "Bottom"
            for kind in kinds:
                c = antenna_jig.Coil(**{"turns": 5, "wire": 1.5, "pitch": 2.4, **kind, "snaps": True})
                r = op.build(body, placed([ring(3)], at), at, up, site.Params(**printer, circles=site.ANTENNA, coil=c, turn=30 if level else 0))
                tag = f"{kind} snapped into {name}, wall {floor if level else wall}"
                over = steep(r.shape, up, 0)
                limit = 0.05 if level else 12 * (wall + 1)  # the short roof of the hole
                ok = r.shape.isValid() and len(r.shape.Solids) == 1 and r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3 and over <= limit
                expect(ok and not r.warnings, f"{tag}: overhang {over:.1f}; {r.hardware} {r.warnings or ''}")
                expect("screw" not in r.hardware and ("insert" in r.hardware) == c.threaded, f"no screws: {r.hardware}")
                carried(r, name)
                jig, out = r.bracket, at.Rotation.multVec(up)
                pushed = lambda shape, by: moved(shape, out * by)
                expect(jig.isValid() and len(jig.Solids) == 1 and jig.common(r.shape).Volume < 1e-3, f"the jig fits: {jig.common(r.shape).Volume:.4f}")
                stands = jig.copy()
                stands.Placement = at.inverse()
                stands.translate(V(0, 0, -stands.optimalBoundingBox(False).ZMin))
                expect(hanging(stands) < 0.5 + 0.8 * (c.wire + 0.3) ** 2 / 2 + 0.15 * c.turns, f"and prints standing: {hanging(stands):.2f}")
                rest = r.shape.cut(r.added)
                expect(all(pushed(jig, -by).common(rest).Volume < 1e-3 for by in (3, 10, 25)), "it goes in from inside")
                held = pushed(jig, -0.5).common(r.added).Volume
                expect(held > 1 and pushed(jig, -0.05).common(r.shape).Volume < 1e-3, f"and the snaps hold it: {held:.2f}")
                bent = pushed(jig, 0.2).common(r.shape).Volume
                expect(bent > 1, f"it rests on the wall: {bent:.2f}")
                expect((r.seal is not None) == c.seal, "a seal if wanted")
                if c.seal:
                    seal, thick = r.seal, floor if level else wall
                    flat = seal.copy()
                    flat.Placement = at.inverse()
                    box = flat.BoundBox
                    ok = seal.isValid() and len(seal.Solids) == 1 and abs(box.ZMin + thick) < 1e-6 and abs(box.ZMax) < 1e-6
                    outer, inner = seal.common(r.shape).Volume, seal.common(jig).Volume
                    expect(ok and 0.1 < outer < 12 and 0.05 < inner < 2 * thick, f"the seal is squeezed by the wall, {outer:.2f}, and by the rod, {inner:.2f}")
                    expect(pushed(seal, 0.3).common(r.shape).Volume > outer + 1, "it cannot come out")
                    hole = Part.makeCylinder(20, 0.02, V(0, 0, -(thick - min(0.8, thick / 2)) / 2 - 0.01))  # at the ridge
                    hole.Placement = at.multiply(hole.Placement)
                    left = hole.common(Part.makeBox(L, W, H)).cut([r.shape, seal, jig]).Volume / 0.02
                    expect(left < math.pi * (c.wire / 2) ** 2 + 0.01, f"with the wire in it, it closes the hole: {left:.2f} mm2 for that")
                    flat.translate(V(0, 0, thick))
                    expect(steep(flat, up, 0) < 0.05, f"and it prints lying: {steep(flat, up, 0):.2f}")
    body, at = tub(L, W, H, 2, 1.2), frame("Front")
    r = op.build(body, placed([ring(3)], at), at, up, site.Params(circles=site.ANTENNA, coil=antenna_jig.Coil(turns=40, snaps=True), turn=20))
    expect(any("goes in from inside" in w for w in r.warnings) and any("side by side" in w for w in r.warnings), f"too long, and turned: {r.warnings}")
    try:
        op.build(body, placed([ring(3, 0, 14)], at), at, up, site.Params(circles=site.ANTENNA, coil=antenna_jig.Coil(snaps=True)))
        expect(False, "beyond the edge")
    except CaseError as exc:
        expect("do not fit" in str(exc), str(exc))


def carried(r, name):
    """What is added to a wall, before the holes in it, prints without supports."""
    if name != "Bottom" and r.added:
        over = steep(r.added, V(0, 0, 1), 0.02)  # a slope that runs into the floor ends 0.01 above the bed
        expect(over < 0.05, f"what is added to {name} has slopes below it: {over:.2f} mm2 without")


def hanging(jig):
    """Area that hangs over at clearly more than 45 degrees, above the bed.  Faster than steep(), for a long groove."""
    total = 0.0
    for face in jig.Faces:
        points, facets = face.tessellate(0.02)
        for a, b, c in ((points[i] for i in t) for t in facets):
            normal = (b - a).cross(c - a)
            if a.z + b.z + c.z > 0.03 and normal.z < -0.74 * normal.Length:
                total += normal.Length / 2
    return total


def wound(jig, coil, start, turn):
    """(whether a coil's wire is free of the jig's plastic, whether it touches the groove on both sides)"""
    free, touches = True, True
    solid = jig.Solids[0]
    for k in range(3):
        angle = 0.7 + 2 * math.pi * (coil.turns - 1.5) * k / 2
        z, out = start + coil.pitch * angle / (2 * math.pi), App.Rotation(V(0, 0, 1), turn + math.degrees(angle)).multVec(V(1, 0, 0))
        near = lambda radius, a: solid.isInside(out * (coil.radius + radius * math.cos(a)) + V(0, 0, z + radius * math.sin(a)), 1e-6, True)
        free = free and not any(near(coil.wire / 2 - 0.02, math.radians(45 * i)) for i in range(8))
        touches = touches and all(near(coil.wire / 2 + 0.03, math.radians(a)) for a in (135, 225))
    return free, touches


def plugs():
    """A notch from the rim, and a soft plug that slides into it"""
    out = {"Front": V(0, -1, 0), "Right": V(1, 0, 0)}
    for wall, nozzle, layer, name in ((2.4, 0.6, 0.3, "Front"), (2.0, 0.4, 0.2, "Right"), (4.0, 0.4, 0.2, "Right")):
        body, outward = tub(L, W, H, wall, 1.6), out[name]
        at = frame(name)
        for shape, x, y, slit in ((rect(20, 1.6), 3, 15, False), (rect(20, 1.6), 0, 5, True), (rect(2, 12), -4, 10, False), (slot(), 0, 14, True)):
            shape = shape.copy()
            shape.translate(V(x, y))
            wires = placed([shape], at)
            r = op.build(body, wires, at, V(0, 0, 1), site.Params(style=site.PLUG, nozzle=nozzle, layer=layer, slit=slit))
            tag = f"plug, {name}, wall {wall}, at {x}, {y}, slit {slit}"
            case, plug = r.shape, r.bracket
            expect(not r.warnings and case.isValid() and len(case.Solids) == 1 and plug.isValid() and len(plug.Solids) == 1, f"{tag}: one part each {r.warnings}")
            expect(steep(case, V(0, 0, 1), 0) < 0.05, f"{tag}: the case has no overhang {steep(case, V(0, 0, 1), 0):.2f}")
            bed = min((v.Point.dot(outward) for v in plug.Vertexes))
            expect(steep(plug, outward, bed) < 0.05, f"{tag}: the plug has no overhang {steep(plug, outward, bed):.2f}")
            box = Part.makeBox(L, W, H)
            expect(plug.cut(box).Volume < 1e-3 and abs(plug.BoundBox.ZMax - H) < 1e-3, f"{tag}: level with the outside and the rim")
            tight = case.common(plug).Volume
            expect(tight < 1e-3, f"{tag}: it fits without force, {tight:.3f} mm3")
            up = lambda d, way=V(0, 0, 1): (lambda q: (q.translate(way * d), case.common(q).Volume)[1])(plug.copy())
            expect(all(up(d) < 0.001 for d in (0.1, 0.5, 3, 6, 12)), f"{tag}: slides in from the rim {[round(up(d), 2) for d in (3, 6, 12)]}")
            expect(up(1, outward) > 10 and up(1, outward * -1) > 10, f"{tag}: cannot be pushed in or pulled out {up(1, outward):.0f}, {up(1, outward * -1):.0f}")
            board = Part.Face(shape).extrude(V(0, 0, 100))
            board.translate(V(0, 0, -50))
            board.Placement = at.multiply(board.Placement)
            pressed, size = plug.common(board), sorted((shape.BoundBox.XLength, shape.BoundBox.YLength))
            if size[1] < 4 * size[0]:
                expect(pressed.Volume < 1e-3, f"{tag}: the board fits through")
            else:
                deep = min(0.15, 0.1 * size[0])
                want = 2 * size[1] * deep * (layer + deep)
                expect(len(pressed.Solids) >= 2 and 0.9 * want < pressed.Volume < 1.01 * want, f"{tag}: only two ridges press on the board, {pressed.Volume:.2f} of {want:.2f} mm3")

    body, at = tub(L, W, H, 2.4, 1.6), frame("Front")
    one, two = (op.build(body, placed([rect(20, 1.6, 0, 14)], at), at, V(0, 0, 1), site.Params(style=site.PLUG, play=q)) for q in (0.1, 0.3))
    same = one.shape.cut(two.shape).Volume + two.shape.cut(one.shape).Volume
    expect(same < 1e-6 and two.bracket.Volume < one.bracket.Volume - 5, f"more clearance changes only the plug {same:.4f}")
    make = lambda wires, where=at, b=body, **k: op.build(b, placed(wires, where), where, V(0, 0, 1), site.Params(style=site.PLUG, **k))
    for text, args, k in (
        ("too close to the rim", ([rect(20, 1.6, 0, 19)],), {}),
        ("too deep into the case", ([rect(20, 1.6, 0, -16)],), {}),
        ("exactly one slot", ([rect(5, 1.6, -10, 5), rect(5, 1.6, 10, 5)],), {}),
        ("in the way of the plug's flange", ([rect(20, 1.6, 23, 14)],), {}),
        ("cannot share", ([rect(20, 1.6, 0, 14), ring(1.6, -30, 0), ring(1.6, 30, 0)],), dict(circles=site.HOLD)),
        ("between the slot and the rim", ([rect(20, 1.6)], at, body.cut(Part.makeBox(5, 10, 5, V(L / 2, -2, H - 12)))), {}),
        ("not straight", ([rect(20, 1.6)], at, body.cut(Part.makeBox(9, 10, 5, V(L / 2 + 1, -2, H - 5)))), {}),
    ):
        try:
            make(*args, **k)
            expect(False, f"should refuse: {text}")
        except CaseError as exc:
            expect(text in str(exc), f"refuses: {exc}")
    for name, refused in (("lid", True), ("board", False)):  # what is there cannot move away, or can
        behind = block(L / 2 - 5, L / 2 + 5, 2.5, 9, H - 14, H - 11)
        try:
            r = op.build(body, placed([rect(20, 1.6, 0, 14)], at), at, V(0, 0, 1), site.Params(style=site.PLUG), [(name, behind)])
            expect(not refused and any(name in text for text in r.warnings), f"only a note about the {name} {r.warnings}")
        except CaseError as exc:
            expect(refused and name in str(exc), f"refuses a plug that runs into the {name}: {exc}")


def flat_plugs():
    """Soft plugs in the bottom, which click into a ring"""
    up, at = V(0, 0, 1), frame("Bottom")
    ell = Part.makePolygon([V(*q) for q in ((-8, -6), (8, -6), (8, -3), (-4, -3), (-4, 6), (-8, 6), (-8, -6))])
    for wall, nozzle, layer in ((1.2, 0.4, 0.2), (1.8, 0.6, 0.3)):
        body = tub(L, W, H, 2.0, wall)
        for name, shape, slit in (("board", rect(20, 1.6), True), ("upright", rect(1.6, 16), False), ("cable", slot(), True), ("round", ring(3), True), ("L", ell, False)):
            r = op.build(body, placed([shape], at), at, up, site.Params(style=site.PLUG, nozzle=nozzle, layer=layer, slit=slit, circles=site.CUT))
            tag, case, plug = f"flat plug, {name}, {wall}", r.shape, r.bracket
            expect(not r.warnings and case.isValid() and len(case.Solids) == 1 and plug.isValid() and len(plug.Solids) == 1, f"{tag}: one part each {r.warnings}")
            expect(steep(case, up, 0) < 0.05, f"{tag}: the case has no overhang {steep(case, up, 0):.2f}")
            bed = min(-v.Point.z for v in plug.Vertexes)
            expect(steep(plug, up * -1, bed) < 0.05, f"{tag}: the plug has no overhang {steep(plug, up * -1, bed):.2f}")
            expect(abs(plug.BoundBox.ZMin) < 1e-3 and case.common(plug).Volume < 1e-3, f"{tag}: level outside, and it fits without force")
            hit = lambda d: (lambda q: (q.translate(up * d), case.common(q).Volume)[1])(plug.copy())
            expect(hit(-0.5) > 10, f"{tag}: cannot be pulled out {hit(-0.5):.1f}")
            expect(hit(0.1) < 1e-3 and 0.3 < hit(1.2) < 40 and hit(5) < 1e-3, f"{tag}: clicks in from inside {hit(1.2):.1f}")


def limits():
    body = tub(L, W, H, 2, 1.2)
    at = frame("Right")
    make = lambda wires, where=at, b=body, others=(), **k: op.build(b, placed(wires, where), where, V(0, 0, 1), site.Params(**k), others)

    def refused(text, *args, **k):
        try:
            make(*args, **k)
            expect(False, f"should refuse: {text}")
        except CaseError as exc:
            expect(text in str(exc), f"refuses: {exc}")

    refused("inside one another", [rect(20, 10), ring(2)])
    refused("not on a wall", [rect(5, 5, 200, 0)])
    refused("not on a wall", [rect(5, 5)], at.multiply(App.Placement(V(0, 0, 7), App.Rotation())))
    refused("too small", [ring(0.8)], circles=site.POSTS)
    refused("changes nothing", [rect(5, 5)], style=site.SKIN, skin=2.5)
    r = make([rect(10, 10, 0, 18)])
    expect(any("flat, closed wall" in w for w in r.warnings), f"beyond the edge: {r.warnings}")
    r = make([rect(8, 6)], style=site.BEVELLED, bevel=5)
    expect(any("limited" in w for w in r.warnings), f"wide bevel: {r.warnings}")
    r = make([ring(1.6)], circles=site.POSTS, height=1)
    expect(any("too short" in w for w in r.warnings), f"short posts: {r.warnings}")
    # Rib behind, another part behind, another in front
    rib = body.fuse(Part.makeBox(3, 2, H, V(L - 5, W / 2 - 1, 0)))
    r = make([rect(10, 6)], b=rib)
    expect(abs(r.wall - 2) < 1e-6 and any("rest of this part is right behind" in w for w in r.warnings), f"rib: {r.warnings}")
    tray, latch = Part.makeBox(60, 50, 3, V(17.5, 5, H / 2)), Part.makeBox(3, 6, 6, V(L, W / 2, H / 2))
    r = make([rect(10, 6)], others=[("battery tray", tray), ("latch", latch)])
    expect(any("battery tray is right behind" in w for w in r.warnings) and any("latch is in front" in w for w in r.warnings), f"others: {r.warnings}")
    refused("runs into the battery tray", [ring(1.6)], others=[("battery tray", tray)], circles=site.POSTS)
    # Into the walls beside, or out of the case
    for name, x in (("Bottom", 38.5), ("Front", 38.5)):
        refused("mounting post", [ring(1.6, x, 0)], frame(name), circles=site.POSTS)
    refused("does not fit on this wall", [ring(1.6, 0, 18.5)], circles=site.POSTS)
    refused("too close to an opening", [rect(10, 6), ring(1.6, 0, 5)], circles=site.POSTS)
    spots = [(q * 30, w) for q in (-1, 1) for w in (-24, 24)]
    for x, close in ((0, False), (5.5, True)):  # the posts are clear of the wall, but the edge of the display is not
        r = make([ring(1.6, a + x, b) for a, b in spots], frame("Bottom"), circles=site.POSTS, inserts=False)
        expect(bool(r.warnings) == close and all("What is screwed" in w for w in r.warnings), f"a display {x} mm from the middle: {r.warnings}")
    for kind in (site.LOOPS, site.RELIEF):
        r = make([ring(2, 37)], frame("Bottom"), circles=kind)
        expect(any("runs into a wall" in w for w in r.warnings), f"{kind} at a wall: {r.warnings}")
    refused("exactly two circles", [ring(1.6)], circles=site.HOLD)
    refused("at the same place", [ring(1.6), ring(1.6)], circles=site.HOLD)
    refused("cannot share its sketch", [rect(20, 2), ring(2, 25)], style=site.PLUG, circles=site.ANTENNA)
    refused("too close together", [ring(1.6, -3), ring(1.6, 3)], circles=site.HOLD)
    refused("exactly one circle", [ring(1.6, -3), ring(1.6, 3)], circles=site.RELIEF)
    # Posts and frames near the floor and corner stay inside the case
    for name in ("Right", "Front", "Bottom"):
        for k in (dict(circles=site.POSTS, height=12), dict(style=site.WINDOW, pane=3)):
            q = (-25, 0) if name == "Bottom" else (-24, -14)
            r = make([ring(1.6, *q)], frame(name), **k)
            tight = [w for w in r.warnings if "pane does not fit" in w]
            sealed = r.shape.common(Part.makeBox(L, W, H).cut(Part.makeBox(L - 0.8, W - 0.8, H, V(0.4, 0.4, 0.4)))).Volume
            whole = Part.makeBox(L, W, H).cut(Part.makeBox(L - 0.8, W - 0.8, H, V(0.4, 0.4, 0.4))).Volume
            expect(whole - sealed < 0.4 * 3.2 ** 2 * 0.79 + 1e-3, f"only the opening itself breaks the skin {tight}")
            expect(r.shape.isValid() and len(r.shape.Solids) == 1 and r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3, f"near a corner of {name}: {k}")
    r = make([rect(6, 6, -24, -15)], style=site.WINDOW)
    expect(any("pane does not fit" in w for w in r.warnings), f"window at the floor: {r.warnings}")
    # A window between posts: the pane can be put in from inside, and a post too close to it is reported
    for name in ("Bottom", "Right"):
        for x, close in ((14, False), (11.2, False), (9.5, True)):
            r = make([rect(12, 8)] + [ring(1.6, a, b) for a in (-x, x) for b in (-6, 6)], frame(name), style=site.WINDOW, circles=site.POSTS)
            lip = 0.6 if name == "Bottom" else 0.8
            way = Part.Face(rect(16, 12)).extrude(V(0, 0, -15))
            way.translate(V(0, 0, -lip - 0.001))
            way.Placement = frame(name).multiply(way.Placement)
            expect(r.shape.common(way).Volume < 1e-3 and len(r.shape.Solids) == 1 and any("weakened" in w for w in r.warnings) == close, f"pane past posts at {x}, {name} {r.warnings}")
    for name in ("Bottom", "Right"):
        r = make([rect(12, 8)] + [ring(1.6, a, b) for a in (-9, 9) for b in (-6, 6)], frame(name), style=site.WINDOW, circles=site.POSTS, insert_hole=3.7, insert_length=5)
        expect(len(r.shape.Solids) == 1 and r.shape.isValid(), f"the pane's way does not cut off a post on {name}, even one with a large insert")
    # The same from a sketch on the inside of the wall
    inner = at.multiply(App.Placement(V(0, 0, -2), App.Rotation()))
    a, b = make([rect(8, 6)], style=site.BEVELLED), make([rect(8, 6)], inner, style=site.BEVELLED)
    expect(abs(a.shape.Volume - b.shape.Volume) < 1e-6 and a.shape.cut(b.shape).Volume < 1e-6, "a sketch on the inside face gives the same")


run_parts({"walls": walls, "grills": grills, "posts": posts, "lowest": lowest, "behind": behind, "holders": holders, "antennas": antennas, "snapped": snapped, "plugs": plugs, "flat_plugs": flat_plugs, "limits": limits})
