# SPDX-License-Identifier: MIT
"""Names for faces, edges and corners that stay the same when parameters change.

FreeCAD keeps a sketch on a face by the face's mapped name, if the shape has one; "Face7" is only
its number in this version of the shape.  Without help the names of a computed shape are just those
numbers, which shift with every slot or hole.  So each part gets names by what its faces are:

- walls after the side they are on, or the line of the outline they come from: Outer_g1, Front
- level faces by their use: Bottom, Floor, Rim, Top, Underside, Ceiling
- small ones by the hook, tab or contact they belong to and where they point: Hook1_out_down
- edges and corners after the faces that meet there.
"""

import hashlib
import math
import re
from collections import defaultdict

import FreeCAD as App

V = App.Vector
NEAR = 1e-3


class Face:
    """What naming needs to know of a face."""

    def __init__(self, index, face):
        self.index = index
        self.area = face.Area
        self.at = face.CenterOfMass
        surface = face.Surface
        self.kind = surface.TypeId.split("::Geom")[-1]
        u0, u1, v0, v1 = face.ParameterRange
        self.normal = face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        self.axis = surface.Axis if hasattr(surface, "Axis") else None
        self.centre = surface.Center if hasattr(surface, "Center") else None
        self.radius = getattr(surface, "Radius", 0.0)
        self.convex = True
        if self.kind == "Plane":
            self.offset = self.at.dot(self.normal)
        elif self.kind == "Cylinder":
            away = face.valueAt((u0 + u1) / 2, (v0 + v1) / 2) - self.centre
            self.convex = away.dot(self.normal) > 0

    def upright(self):
        """A wall: plane or cylinder along Z."""
        if self.kind == "Plane":
            return abs(self.normal.z) < 1e-6
        return self.kind == "Cylinder" and abs(self.axis.z) > 1 - 1e-9


class Anchor:
    """A feature whose faces are named after it: a box in its own frame, without the hollow if given."""

    def __init__(self, name, placement, low, high, hollow=None):
        self.name, self.placement, self.low, self.high = name, placement, V(*low), V(*high)
        self.inverse, self.hollow = placement.inverse(), hollow

    def holds(self, point):
        if self.hollow:
            x0, x1, y0, y1 = self.hollow
            if x0 <= point.x <= x1 and y0 <= point.y <= y1:
                return False
        q = self.inverse.multVec(point)
        return all(a - NEAR <= x <= b + NEAR for a, x, b in zip(self.low, q, self.high))


def _order(faces):
    """By position, in a way that rounding errors cannot change."""
    return sorted(faces, key=lambda f: (round(f.at.x, 2), round(f.at.y, 2), round(f.at.z, 2), round(f.area, 2)))


def _largest_first(faces):
    """The largest, or the first by position among equals; then the others by position."""
    rest = _order(faces)
    limit = 0.98 * max(f.area for f in rest)
    first = next(f for f in rest if f.area >= limit)
    return [first] + [f for f in rest if f is not first]


def _planes(faces):
    """Groups of faces in the same plane and with the same direction, the largest group first."""
    groups = []
    for f in faces:
        for g in groups:
            if abs(g[0].offset - f.offset) < NEAR and g[0].normal.dot(f.normal) > 1 - 1e-9:
                g.append(f)
                break
        else:
            groups.append([f])
    return sorted(groups, key=lambda g: (-round(sum(f.area for f in g), 1), round(g[0].offset, 2)))


class Names:
    def __init__(self, shape):
        self.shape = shape
        self.faces = [Face(i, f) for i, f in enumerate(shape.Faces, 1)]
        self.names = {}  # index: name

    def free(self, test):
        return [f for f in self.faces if f.index not in self.names and test(f)]

    def give(self, name, faces):
        for i, f in enumerate(_largest_first(faces) if faces else []):
            self.names[f.index] = name if i == 0 else f"{name}_{i + 1}"

    def level(self, name, up, test):
        """The level plane with the largest area that passes the test."""
        found = _planes(self.free(lambda f: f.kind == "Plane" and f.normal.z * up > 1 - 1e-9 and test(f.at.z)))
        self.give(name, found[0] if found else [])

    def details(self, anchors, inside):
        """Everything else.  inside: outline of the hollow as (x0, x1, y0, y1)."""
        x0, x1, y0, y1 = inside
        groups = defaultdict(list)
        for f in self.free(lambda f: True):
            anchor = next((a for a in anchors if a.holds(f.at)), None)
            if anchor:
                name = anchor.name
                point = anchor.placement.Rotation.inverted().multVec
                words = ("right", "left"), ("in", "out"), ("up", "down")
            else:
                sides = [n for n, on in (("Left", f.at.x < x0), ("Right", f.at.x > x1), ("Front", f.at.y < y0), ("Back", f.at.y > y1)) if on]
                name = "".join(sides) or "Middle"
                point, words = lambda v: v, (("right", "left"), ("back", "front"), ("up", "down"))
            if f.kind == "Plane":
                code = [w[v < 0] for v, w in zip(point(f.normal), words) if abs(v) > 0.2]
            else:
                code = [f.kind.lower(), "outer" if f.convex else "inner"]
                if f.axis:
                    code.append("xyz"[max(range(3), key=lambda i: abs(tuple(point(f.axis))[i]))])
            groups["_".join([name] + code)].append(f)
        for name, faces in groups.items():
            for i, f in enumerate(_order(faces)):
                self.names[f.index] = name if i == 0 else f"{name}_{i + 1}"

    def map(self):
        """{name: "Face1"} for all faces, edges and vertices."""
        result, used = {}, set()

        def put(name, element):
            while name in used:
                name += "x"
            used.add(name)
            result[name] = element

        for f in self.faces:
            put(self.names[f.index], f"Face{f.index}")
        touching = {"Edge": defaultdict(set), "Vertex": defaultdict(set)}
        for i, face in enumerate(self.shape.Faces, 1):
            for kind, parts in (("Edge", face.Edges), ("Vertex", face.Vertexes)):
                for q in parts:
                    touching[kind][q.hashCode()].add(self.names[i])
        for kind, parts, letter in (("Edge", self.shape.Edges, "E"), ("Vertex", self.shape.Vertexes, "V")):
            groups = defaultdict(list)
            for i, q in enumerate(parts, 1):
                at = q.Point if kind == "Vertex" else q.CenterOfMass
                spot = round(at.x, 2), round(at.y, 2), round(at.z, 2)
                groups["__".join([letter] + sorted(touching[kind][q.hashCode()]))].append((spot, i))
            for name, found in groups.items():
                for k, (_spot, i) in enumerate(sorted(found)):
                    put(name if k == 0 else f"{name}__{k + 1}", f"{kind}{i}")
        return result


# --------------------------------------------------------------------------
# Cases around an outline
# --------------------------------------------------------------------------


def edge_names(shape, to_local):
    """[(name, edge in the case's frame)] for the source's edges; sketch lines keep their own name."""
    result = []
    for i, e in enumerate(shape.Edges, 1):
        name = shape.getElementMappedName(f"Edge{i}") or f"Edge{i}"
        short = re.match(r"^(\w+)(;SKT)?$", name)
        name = short.group(1) if short else "e" + hashlib.md5(name.encode()).hexdigest()[:8]
        local = e.copy()
        local.Placement = to_local.multiply(local.Placement)
        result.append((name, local))
    return result


def _walls(names, outline, sources, offsets):
    """Name the walls along the outline: offsets is {name: distance outside the outline}."""
    import Part

    pieces = []  # (source's name, point, outward direction, arc's centre or None, signed radius, edge)
    face = outline.face
    ring = Part.sortEdges(face.OuterWire.Edges)[0]
    count = defaultdict(int)
    for e in ring:
        middle = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        along = e.tangentAt((e.FirstParameter + e.LastParameter) / 2)
        out = V(along.y, -along.x, 0)
        if face.isInside(middle + out * 1e-3, 1e-6, True):
            out = out * -1
        spot = Part.Vertex(middle)
        name = min(sources, key=lambda s: spot.distToShape(s[1])[0])[0] if sources else "side"
        count[name] += 1
        if count[name] > 1:  # a curve that was split into arcs
            name += f"p{count[name]}"
        centre, radius = None, 0.0
        if e.Curve.TypeId == "Part::GeomCircle":
            centre = e.Curve.Center
            radius = e.Curve.Radius * (1 if (middle - centre).dot(out) > 0 else -1)
        pieces.append((name, middle, out, centre, radius, e))
    walls = names.free(lambda f: f.upright())
    for prefix, d in offsets.items():
        sign = 1 if d > 0 else -1
        found = defaultdict(list)
        for f in walls:
            best = None
            for name, middle, out, centre, radius, e in pieces:
                if f.kind == "Plane":
                    on = centre is None and f.normal.dot(out) * sign > 1 - 1e-7 and abs((middle + out * d - f.at).dot(out)) < NEAR
                else:
                    on = (
                        centre is not None
                        and math.hypot(f.centre.x - centre.x, f.centre.y - centre.y) < NEAR
                        and abs(f.radius - abs(radius + d)) < NEAR
                        and f.convex == (radius * sign > 0)
                    )
                if on:
                    far = Part.Vertex(V(f.at.x, f.at.y, 0)).distToShape(e)[0]
                    if best is None or far < best[0] - NEAR:
                        best = far, name
            if best:
                found[f"{prefix}_{best[1]}"].append(f)
        if d > 0:  # round corners between two of them
            for (a, *_x, e), (b, *_y, g) in zip(pieces, pieces[1:] + pieces[:1]):
                corner = min((v.Point for v in e.Vertexes), key=lambda p: min((p - w.Point).Length for w in g.Vertexes))
                for f in walls:
                    if f.kind == "Cylinder" and f.convex and abs(f.radius - d) < NEAR and math.hypot(f.centre.x - corner.x, f.centre.y - corner.y) < NEAR:
                        found[f"{prefix}_{a}_{b}"].append(f)
        for name, faces in found.items():
            names.give(name, [f for f in faces if f.index not in names.names])


def _spots(kind, tabs, turn, wide, hollow=None):
    """Anchors at tabs or hooks: X along the wall, Y into it."""
    return [
        Anchor(f"{kind}{i}", turn.multiply(t.placement), (-t.width / 2 - wide, -30, -999), (t.width / 2 + wide, 6, 999), hollow)
        for i, t in enumerate(tabs, 1)
    ]


def for_outline(result, p, outline, sources, more=()):
    """{part: element map} for geometry.build()'s result.  more: anchors of other features inside."""
    none = App.Placement()
    parting = p.split_height + p.gasket
    box = outline.face.BoundBox
    inside = box.XMin, box.XMax, box.YMin, box.YMax
    kind = "Latch" if p.hooks and not p.spring else "Catch" if p.hooks else "Clip" if p.clips else "Tab"
    anchors = list(more) + _spots(kind, result.tabs, none, 12) + _spots("Hook", result.hooks, none, 4)
    maps = {}
    for part in ("base", "lid", "gasket"):
        q = Names(getattr(result, part))
        low, high = q.shape.BoundBox.ZMin, q.shape.BoundBox.ZMax
        at = lambda level: lambda z: abs(z - level) < NEAR
        if part == "base":
            q.level("Bottom", -1, at(low))
            q.level("Floor", 1, at(0))
            q.level("Rim", 1, at(p.split_height))
        elif part == "lid":
            q.level("Top", 1, at(high))
            q.level("Ceiling", -1, at(p.total_height))
            q.level("Underside", -1, at(parting))
        else:
            q.level("Bottom", -1, at(low))
        _walls(q, outline, sources, {"Outer": p.side, "Inner": 0.0})
        q.details(anchors, inside)
        maps[part] = q.map()
    maps["clip"] = _alone(result.clip)
    return maps


# --------------------------------------------------------------------------
# Battery cases
# --------------------------------------------------------------------------


def for_batteries(result, p):
    """{part: element map} for battery.build()'s result.  Sides are those of the batteries."""
    lay = result.layout
    inside = lay.x0, lay.x1, lay.y0, lay.y1
    here = App.Placement()
    anchors = []
    for end, name in ((-1, "LeftContact"), (1, "RightContact")):
        for i, q in enumerate([q for q in lay.plates if q.end == end], 1):
            a, b = sorted((end * (lay.rail - 0.1), end * (lay.back + 0.4)))
            anchors.append(Anchor(f"{name}{i}", here, (a, q.y0 - 1.5, -99), (b, q.y1 + 1.5, lay.rim + 0.1)))
    for i, y in enumerate(lay.ys, 1):
        half = p.pitch / 2 if p.count > 1 else 99
        anchors.append(Anchor(f"Battery{i}", here, (-lay.rail, y - half, -99), (lay.rail, y + half, 99)))
    closing = _spots("Latch", result.tabs, result.turn, 12, inside) + _spots("Hook", result.hooks, result.turn, 4, inside)
    walls = (
        ("Front", V(0, -1, 0), -lay.y0),
        ("Back", V(0, 1, 0), lay.y1),
        ("Left", V(-1, 0, 0), -lay.x0),
        ("Right", V(1, 0, 0), lay.x1),
    )
    maps = {}
    for part in ("base", "lid", "gasket"):
        q = Names(getattr(result, part))
        low, high = q.shape.BoundBox.ZMin, q.shape.BoundBox.ZMax
        middle = (low + high) / 2
        if part == "lid":
            q.level("Top", 1, lambda z: z > high - NEAR)
            if p.closure == "Cover over the box" and p.bare != "Bottom":
                q.level("Bottom", -1, lambda z: z < low + NEAR)
            q.level("Underside", -1, lambda z: z < high - 0.1)
            under = min((f.at.z for f in q.faces if q.names.get(f.index) == "Underside"), default=low)
            q.level("Ceiling", -1, lambda z: z > under + NEAR)
        else:
            q.level("Bottom", -1, lambda z: z < low + NEAR)
            if part == "base":
                q.level("Floor", 1, lambda z: abs(z - max(0.0, lay.lift)) < NEAR)
                q.level("Rim", 1, lambda z: z > middle)
        unused = q.shape.Volume < 1.01  # a small cube then stands in; name its sides all the same
        for name, out, edge in walls:
            # Outside the hollow, and of those the plane with the largest area
            found = _planes(q.free(lambda f: f.kind == "Plane" and f.normal.dot(out) > 1 - 1e-9 and (unused or f.offset > edge - 0.3)))
            q.give(name, found[0] if found else [])
        if part == "base":
            for name, out, edge in walls:
                found = _planes(q.free(lambda f: f.kind == "Plane" and f.normal.dot(out) < -1 + 1e-9 and abs(-f.offset - edge) < NEAR))
                q.give("Inner" + name, found[0] if found else [])
        # Rounded corners
        for sx, side in ((-1, "Left"), (1, "Right")):
            for sy, face in ((-1, "Front"), (1, "Back")):
                found = q.free(lambda f: f.kind == "Cylinder" and f.convex and f.upright() and f.centre.x * sx >= max(lay.x1 * sx, lay.x0 * sx) - 2 and f.centre.y * sy >= max(lay.y1 * sy, lay.y0 * sy) - 2)
                q.give(face + side, found)
        q.details(closing + anchors, inside)
        maps[part] = q.map()
    maps["clip"] = _alone(result.clip)
    return maps


# --------------------------------------------------------------------------
# Cases for a board with batteries
# --------------------------------------------------------------------------


def for_board(result, p, holes):
    """{part: element map} for board.build()'s result."""
    from .board import _Wall
    from .geometry import Outline

    none, lay = App.Placement(), result.layout
    inside = result.inside
    along_wall = []
    for kind, places in (("Rib", result.ribs), ("Finger", result.fingers)):
        for i, (side, s, width) in enumerate(places, 1):
            wall = _Wall(side, inside)
            a, b = wall.point(s - width / 2 - 0.6, -0.1, -99), wall.point(s + width / 2 + 0.6, 3.5, 199)
            along_wall.append((kind, Anchor(f"{kind}{i}", none, tuple(map(min, a, b)), tuple(map(max, a, b)))))
    column = lambda name, f, r, z0, z1: Anchor(name, none, (f.hole.x - r, f.hole.y - r, z0), (f.hole.x + r, f.hole.y + r, z1))
    in_base = [column(f"Post_{f.hole.name}", f, f.post + 0.1, -99, p.below + 0.1) for f in result.fixings if f.post]
    in_base += [column(f"Post_{f.hole.name}", f, max(f.off, f.half) + 0.1, -99, result.levels["tray"] + 0.1) for f in result.holders]
    sides = list(zip(("Front", "Right", "Back", "Left"), result.ring.Edges))
    maps = for_outline(result, result.shell, Outline(result.ring), sides, in_base + [a for _k, a in along_wall])

    # The tray, as seen from the case; its batteries and contacts have their own frame.
    q = Names(result.tray)
    z = result.levels
    level = lambda want: lambda at: abs(at - want) < NEAR
    q.level("Bottom", -1, level(z["tray"]))
    q.level("Plate", 1, level(z["plate"]))
    q.level("Floor", 1, level(z["floor"] + max(0.0, lay.lift)))
    q.level("Rim", 1, lambda at: at > z["floor"] + lay.seat)
    c = p.shell.clearance
    x0, x1, y0, y1 = inside
    side = result.cells.side
    long, short = lay.back + side, lay.y1 + side
    for name, out in (("Front", V(0, -1, 0)), ("Back", V(0, 1, 0)), ("Left", V(-1, 0, 0)), ("Right", V(1, 0, 0))):
        far = V(x1, y1, 0).dot(out) if out.x + out.y > 0 else V(x0, y0, 0).dot(out)
        turned = result.turn.Rotation.inverted().multVec(out)
        box = result.turn.Base.dot(out) + (long if abs(turned.x) > 0.5 else short)
        for prefix, at in (("Edge", far - c), ("Outer", box)):
            q.give(prefix + name, q.free(lambda f: f.kind == "Plane" and f.normal.dot(out) > 1 - 1e-9 and abs(f.offset - at) < NEAR))
    anchors = [a for k, a in along_wall if k == "Finger"]
    anchors += [column(f"Post_{f.hole.name}", f, f.boss + 0.1, -99, 199) for f in result.fixings + result.holders]
    for end, name in ((-1, "LeftContact"), (1, "RightContact")):
        for i, k in enumerate([k for k in lay.plates if k.end == end], 1):
            a, b = sorted((end * (lay.rail - 0.1), end * (lay.back + 0.4)))
            anchors.append(Anchor(f"{name}{i}", result.turn, (a, k.y0 - 1.5, -99), (b, k.y1 + 1.5, 99)))
    for i, y in enumerate(lay.ys, 1):
        half = p.cells.pitch / 2 if p.cells.count > 1 else 99
        anchors.append(Anchor(f"Battery{i}", result.turn, (-lay.rail, y - half, -99), (lay.rail, y + half, 99)))
    q.details(anchors, inside)
    maps["tray"] = q.map()
    return maps


# --------------------------------------------------------------------------
# Openings
# --------------------------------------------------------------------------


def _inner_point(face):
    """A point on the face itself, not in one of its holes."""
    if face.isInside(face.CenterOfMass, 1e-5, True):
        return face.CenterOfMass
    points, facets = face.tessellate(0.2)
    a, b, c = (points[i] for i in max(facets, key=lambda t: (points[t[1]] - points[t[0]]).cross(points[t[2]] - points[t[0]]).Length))
    return (a + b + c) / 3


def for_openings(shape, before, spots, top=None):
    """Element map of a part with openings.  before: the part without them, with its names, which
    its faces keep; spots: anchors of the openings and posts; top: height of the posts there."""
    import Part

    q = Names(shape)
    old = defaultdict(list)
    for name, element in before.ElementMap.items():
        if element.startswith("Face"):
            face = before.getElement(element)
            old[face.Surface.TypeId.split("::Geom")[-1]].append((name.split(";")[0], Face(0, face), face))
    kept = defaultdict(list)
    for f in q.faces:
        point = _inner_point(shape.Faces[f.index - 1])
        spot = Part.Vertex(point)
        for name, was, face in old[f.kind]:
            if f.kind == "Plane":
                if was.normal.dot(f.normal) < 1 - 1e-9 or abs(was.offset - f.offset) > NEAR:
                    continue
            elif f.kind == "Cylinder" and (abs(was.radius - f.radius) > NEAR or was.convex != f.convex):
                continue
            box = face.BoundBox
            box.enlarge(0.01)
            if box.isInside(point) and spot.distToShape(face)[0] < NEAR:
                kept[name].append(f)
                break
    for name, faces in kept.items():
        q.give(name, faces)
    for a in spots if top else ():
        into = a.placement.Rotation.multVec(V(0, 0, 1))
        level = lambda f: f.kind == "Plane" and f.normal.dot(into) > 1 - 1e-9 and abs(a.inverse.multVec(f.at).z - top) < NEAR
        q.give(a.name + "_Top", q.free(lambda f: level(f) and a.holds(f.at)))
    q.details(spots, (-1e9, 1e9, -1e9, 1e9))
    return q.map()


def _alone(shape):
    """A clip or latch, in its own frame."""
    q = Names(shape)
    box = shape.BoundBox
    q.details([Anchor("Side", App.Placement(), (box.XMin, box.YMin, box.ZMin), (box.XMax, box.YMax, box.ZMax))], (0, 0, 0, 0))
    return q.map()
