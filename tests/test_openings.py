# SPDX-License-Identifier: MIT
"""Openings and mounting posts in every wall.  Run with freecadcmd; PART=walls,grills,posts,limits"""

import os
import sys
import traceback

import FreeCAD as App
import Part

from freecad.snapfitcase.geometry import cutouts as op
from freecad.snapfitcase.geometry import screws

V = App.Vector
failures = 0
L, W, H = 80.0, 60.0, 40.0


def expect(ok, text):
    global failures
    failures += not ok
    print("ok  " if ok else "FAIL", text)


def tub(side, floor):
    return Part.makeBox(L, W, H).cut(Part.makeBox(L - 2 * side, W - 2 * side, H, V(side, side, floor)))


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


def steep(shape, up, floor):
    """Area of faces that hang over at more than 45 degrees, above the printer's bed."""
    total = 0.0
    for f in shape.Faces:
        points, facets = f.tessellate(0.05)
        for t in facets:
            a, b, c = (points[i] for i in t)
            normal = (b - a).cross(c - a)
            area = normal.Length / 2
            if area < 1e-9:
                continue
            if f.Surface.TypeId != "Part::GeomPlane":  # facets are a little off
                exact = f.normalAt(*f.Surface.parameter((a + b + c) / 3))
                normal = exact if exact.dot(normal) > 0 else -exact
            slope = normal.normalize().dot(up)
            if slope < -0.7072 - 1e-3 and min(q.dot(up) for q in (a, b, c)) > floor + 0.01:
                total += area
    return total


def through(shape, at, x, y, half=60):
    """Material met going into the case from a point of the sketch, up to the middle of the box."""
    a, b = at.multVec(V(x, y, 1)), at.multVec(V(x, y, -19))
    return sum(e.Length for e in shape.common(Part.makeLine(a, b)).Edges)


def walls():
    for wall, floor in ((2.0, 1.2), (1.2, 0.8), (4.0, 3.0)):
        body = tub(wall, floor)
        for name in ("Bottom", "Front", "Back", "Left", "Right"):
            at, thick = frame(name), floor if name == "Bottom" else wall
            level = name == "Bottom"
            wires = placed([rect(12, 7, -12, 0), ell(4, 0), slot(16, 0), ring(2.5, -12, 10)], at)
            for style in op.STYLES:
                r = op.build(body, wires, at, V(0, 0, 1), op.Params(style=style))
                tag = f"{style}, {name}, wall {thick}"
                good = r.shape.isValid() and len(r.shape.Solids) == 1 and abs(r.wall - thick) < 1e-6 and not r.warnings
                left = [through(r.shape, at, *q) for q in ((-12, 0), (2, -2), (16, 0), (-12, 10))]
                if style == op.GRILL:
                    left = []  # it has a test of its own
                want = 0.0 if style != op.SKIN else (0.4 if not level else 0.4)
                good = good and all(abs(v - want) < 1e-3 for v in left)
                over = steep(r.shape, V(0, 0, 1), 0)
                # Only the short ceilings of the openings themselves may be bridged
                roof = {op.OPEN: thick, op.BEVELLED: 0.41, op.SKIN: 0.05, op.WINDOW: 0.85, op.GRILL: 2 * thick}[style] * 40
                limit = 0.05 if level else roof
                expect(good and over <= limit, f"{tag}: left {[round(v, 2) for v in left]}, overhang {over:.1f} of {limit:.1f} {r.warnings or ''} {r.hardware}")
                expect(r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3, f"{tag}: nothing sticks out")
                if style == op.WINDOW:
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
    body = tub(2.0, 1.2)
    for name in os.environ.get("WALLS", "Bottom,Front,Left").split(","):
        for turn in map(int, os.environ.get("TURNS", "0,90").split(",")):  # also from a sketch that lies on its side
            at = frame(name) * App.Placement(V(), App.Rotation(V(0, 0, 1), turn))
            thick = 1.2 if name == "Bottom" else 2.0
            for shape, wire in (("rectangle", rect(30, 16)), ("circle", ring(9)), ("ell", ell())):
                area = Part.Face(wire).Area
                for pattern in op.PATTERNS:
                    for gap, bar in ((3.0, 0.0), (2.0, 2.0)):
                        r = op.build(body, placed([wire], at), at, V(0, 0, 1), op.Params(style=op.GRILL, pattern=pattern, gap=gap, bar=bar))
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
    r = op.build(body, placed([rect(70, 30)], at), at, V(0, 0, 1), op.Params(style=op.GRILL, pattern=op.BARS))
    expect(max(s.BoundBox.ZLength for s in body.cut(r.shape).Solids) < op.LONGEST, "long bars are tied together")


def posts():
    for wall, floor in ((2.0, 1.2), (1.2, 0.8), (4.0, 3.0)):
        body = tub(wall, floor)
        for name in ("Bottom", "Front", "Back", "Left", "Right"):
            at, thick = frame(name), floor if name == "Bottom" else wall
            level = name == "Bottom"
            for inserts in (True, False):
                for d in (2.2, 2.7, 3.2, 4.3):
                    spots = [(-14, -9), (14, -9), (14, 9), (-14, 9)]
                    wires = placed([rect(20, 10)] + [ring(d / 2, *q) for q in spots], at)
                    r = op.build(body, wires, at, V(0, 0, 1), op.Params(posts=True, inserts=inserts, height=8))
                    over = steep(r.shape, V(0, 0, 1), 0)
                    solid = all(through(r.shape, at, *q) >= 0.59 for q in spots)
                    m = screws.smallest_holding(d)
                    pocket = screws.usual_insert(m)[0] if inserts else 0.85 * m + 0.1
                    reach = r.shape.isInside(at.multVec(V(-14 + pocket / 2 + 0.5, -9, -thick - 7.9)), 1e-6, True)
                    limit = 0.05 if level else thick * 20 + 4 * (8 + thick) * 0.75 * pocket  # the opening's and the screw holes' own ceilings
                    expect(r.shape.isValid() and len(r.shape.Solids) == 1 and solid and reach and over <= limit and not r.warnings,
                           f"posts M{d}, {name}, wall {thick}: overhang {over:.1f} of {limit:.1f}; {r.hardware} {r.warnings or ''}")


def limits():
    body = tub(2, 1.2)
    at = frame("Right")
    make = lambda wires, where=at, b=body, others=(), **k: op.build(b, placed(wires, where), where, V(0, 0, 1), op.Params(**k), others)

    def refused(text, *args, **k):
        try:
            make(*args, **k)
            expect(False, f"should refuse: {text}")
        except op.CaseError as exc:
            expect(text in str(exc), f"refuses: {exc}")

    refused("inside one another", [rect(20, 10), ring(2)])
    refused("not on a wall", [rect(5, 5, 200, 0)])
    refused("not on a wall", [rect(5, 5)], at.multiply(App.Placement(V(0, 0, 7), App.Rotation())))
    refused("too small", [ring(0.8)], posts=True)
    refused("changes nothing", [rect(5, 5)], style=op.SKIN, skin=2.5)
    r = make([rect(10, 10, 0, 18)])
    expect(any("flat, closed wall" in w for w in r.warnings), f"beyond the edge: {r.warnings}")
    r = make([rect(8, 6)], style=op.BEVELLED, bevel=5)
    expect(any("limited" in w for w in r.warnings), f"wide bevel: {r.warnings}")
    r = make([ring(1.6)], posts=True, height=2)
    expect(any("too short" in w for w in r.warnings), f"short posts: {r.warnings}")
    # Rib behind, another part behind, another in front
    rib = body.fuse(Part.makeBox(3, 2, H, V(L - 5, W / 2 - 1, 0)))
    r = make([rect(10, 6)], b=rib)
    expect(abs(r.wall - 2) < 1e-6 and any("rest of this part is right behind" in w for w in r.warnings), f"rib: {r.warnings}")
    tray, latch = Part.makeBox(60, 50, 3, V(17.5, 5, H / 2)), Part.makeBox(3, 6, 6, V(L, W / 2, H / 2))
    r = make([rect(10, 6)], others=[("battery tray", tray), ("latch", latch)])
    expect(any("battery tray is right behind" in w for w in r.warnings) and any("latch is in front" in w for w in r.warnings), f"others: {r.warnings}")
    r = make([ring(1.6)], others=[("battery tray", tray)], posts=True)
    expect(any("runs into the battery tray" in w for w in r.warnings), f"post: {r.warnings}")
    # Posts and frames near the floor and corner stay inside the case
    for name in ("Right", "Front", "Bottom"):
        for k in (dict(posts=True, height=12), dict(style=op.WINDOW, pane=3)):
            q = (-25, 0) if name == "Bottom" else (-24, -14)
            r = make([ring(1.6, *q)], frame(name), **k)
            tight = [w for w in r.warnings if "pane does not fit" in w]
            sealed = r.shape.common(Part.makeBox(L, W, H).cut(Part.makeBox(L - 0.8, W - 0.8, H, V(0.4, 0.4, 0.4)))).Volume
            whole = Part.makeBox(L, W, H).cut(Part.makeBox(L - 0.8, W - 0.8, H, V(0.4, 0.4, 0.4))).Volume
            expect(whole - sealed < 0.4 * 3.2 ** 2 * 0.79 + 1e-3, f"only the opening itself breaks the skin {tight}")
            expect(r.shape.isValid() and len(r.shape.Solids) == 1 and r.shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3, f"near a corner of {name}: {k}")
    r = make([rect(6, 6, -24, -15)], style=op.WINDOW)
    expect(any("pane does not fit" in w for w in r.warnings), f"window at the floor: {r.warnings}")
    # A window between posts: the pane can be put in from inside, and a post too close to it is reported
    for name in ("Bottom", "Right"):
        for x, close in ((14, False), (11.2, False), (9, True)):
            r = make([rect(12, 8)] + [ring(1.6, a, b) for a in (-x, x) for b in (-6, 6)], frame(name), style=op.WINDOW, posts=True)
            lip = 0.6 if name == "Bottom" else 0.8
            way = Part.Face(rect(16, 12)).extrude(V(0, 0, -15))
            way.translate(V(0, 0, -lip - 0.001))
            way.Placement = frame(name).multiply(way.Placement)
            expect(r.shape.common(way).Volume < 1e-3 and len(r.shape.Solids) == 1 and any("weakened" in w for w in r.warnings) == close, f"pane past posts at {x}, {name} {r.warnings}")
    # The same from a sketch on the inside of the wall
    inner = at.multiply(App.Placement(V(0, 0, -2), App.Rotation()))
    a, b = make([rect(8, 6)], style=op.BEVELLED), make([rect(8, 6)], inner, style=op.BEVELLED)
    expect(abs(a.shape.Volume - b.shape.Volume) < 1e-6 and a.shape.cut(b.shape).Volume < 1e-6, "a sketch on the inside face gives the same")


try:
    for name in os.environ.get("PART", "walls,grills,posts,limits").split(","):
        {"walls": walls, "grills": grills, "posts": posts, "limits": limits}[name]()
except Exception:
    failures += 1
    traceback.print_exc()
print("ALL OK" if not failures else f"{failures} FAILED")
sys.stdout.flush()
os._exit(bool(failures))
