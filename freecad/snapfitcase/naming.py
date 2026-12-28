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

import math
from collections import defaultdict

import FreeCAD as App
import Part

from .geometry.battery_layout import ENDS
from .geometry.boards import SIDES
from .geometry.outline import Rect
from .geometry.solids import UP, V

HERE = App.Placement()
NEAR = 1e-3
PARALLEL = 1 - 1e-9  # the least dot product of two directions that are the same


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

    def faces(self, direction):
        """A flat face that looks this way."""
        return self.kind == "Plane" and self.normal.dot(direction) > PARALLEL

    def upright(self):
        """A wall: plane or cylinder along Z."""
        if self.kind == "Plane":
            return abs(self.normal.z) < 1e-6
        return self.kind == "Cylinder" and abs(self.axis.z) > PARALLEL


class Anchor:
    """A feature whose faces are named after it: a box in its own frame, without the hollow (a Rect) if given."""

    def __init__(self, name, placement, low, high, hollow=None):
        self.name, self.placement, self.low, self.high = name, placement, V(*low), V(*high)
        self.inverse, self.hollow = placement.inverse(), hollow

    def holds(self, point):
        r = self.hollow
        if r and r.x0 <= point.x <= r.x1 and r.y0 <= point.y <= r.y1:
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
            if abs(g[0].offset - f.offset) < NEAR and f.faces(g[0].normal):
                g.append(f)
                break
        else:
            groups.append([f])
    return sorted(groups, key=lambda g: (-round(sum(f.area for f in g), 1), round(g[0].offset, 2)))


def _at(level):
    """A test for heights."""
    return lambda z: abs(z - level) < NEAR


class Names:
    def __init__(self, shape):
        self.shape = shape
        self.faces = [Face(i, f) for i, f in enumerate(shape.Faces, 1)]
        self.names = {}  # index: name

    def free(self, test):
        return [f for f in self.faces if f.index not in self.names and test(f)]

    def give(self, name, faces):
        self._number(name, _largest_first(faces) if faces else [])

    def _number(self, name, faces):
        for i, f in enumerate(faces):
            self.names[f.index] = name if i == 0 else f"{name}_{i + 1}"

    def plane(self, name, direction, test):
        """Of the planes that look this way and pass the test, the one with the largest area."""
        found = _planes(self.free(lambda f: f.faces(direction) and test(f)))
        self.give(name, found[0] if found else [])

    def level(self, name, up, test):
        """The same for level ones that look up (1) or down (-1), with a test of their height."""
        self.plane(name, UP * up, lambda f: test(f.at.z))

    def details(self, anchors, inside):
        """Everything else, by the anchor it is at, or else by its side of the hollow, a Rect."""
        groups = defaultdict(list)
        for f in self.free(lambda f: True):
            anchor = next((a for a in anchors if a.holds(f.at)), None)
            if anchor:
                name = anchor.name
                point = anchor.placement.Rotation.inverted().multVec
                words = ("right", "left"), ("in", "out"), ("up", "down")
            else:
                beyond = f.at.x < inside.x0, f.at.x > inside.x1, f.at.y < inside.y0, f.at.y > inside.y1
                name = "".join(side for side, on in zip(SIDES, beyond) if on) or "Middle"
                point, words = lambda v: v, (("right", "left"), ("back", "front"), ("up", "down"))
            if f.kind == "Plane":
                code = [w[v < 0] for v, w in zip(point(f.normal), words) if abs(v) > 0.2]
            else:
                code = [f.kind.lower(), "outer" if f.convex else "inner"]
                if f.axis:
                    code.append("xyz"[max(range(3), key=lambda i: abs(tuple(point(f.axis))[i]))])
            groups["_".join([name] + code)].append(f)
        for name, faces in groups.items():
            self._number(name, _order(faces))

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


class _Piece:
    """An edge of the outline, for the walls along it."""

    def __init__(self, edge, face):
        self.edge, self.name = edge, ""
        half = (edge.FirstParameter + edge.LastParameter) / 2
        self.middle, along = edge.valueAt(half), edge.tangentAt(half)
        self.out = V(along.y, -along.x, 0)
        if face.isInside(self.middle + self.out * 1e-3, 1e-6, True):
            self.out = self.out * -1
        self.centre, self.radius = None, 0.0  # of an arc; the radius of a hollow one is negative
        if edge.Curve.TypeId == "Part::GeomCircle":
            self.centre = edge.Curve.Center
            self.radius = edge.Curve.Radius * (1 if (self.middle - self.centre).dot(self.out) > 0 else -1)

    def carries(self, f, d):
        """Whether an upright face is on the wall that is d outside the outline here."""
        sign = 1 if d > 0 else -1
        if f.kind == "Plane":
            return self.centre is None and f.normal.dot(self.out) * sign > 1 - 1e-7 and abs((self.middle + self.out * d - f.at).dot(self.out)) < NEAR
        return self.centre is not None and _around(f, self.centre, abs(self.radius + d)) and f.convex == (self.radius * sign > 0)

    def corner(self, following):
        """The point that it shares with the next one."""
        return min((v.Point for v in self.edge.Vertexes), key=lambda p: min((p - w.Point).Length for w in following.edge.Vertexes))


def _around(f, centre, radius):
    """Whether an upright cylinder has this axis and radius."""
    return math.hypot(f.centre.x - centre.x, f.centre.y - centre.y) < NEAR and abs(f.radius - radius) < NEAR


def _pieces(outline, sources):
    pieces, count = [], defaultdict(int)
    for edge in Part.sortEdges(outline.face.OuterWire.Edges)[0]:
        piece = _Piece(edge, outline.face)
        spot = Part.Vertex(piece.middle)
        name = min(sources, key=lambda s: spot.distToShape(s[1])[0])[0] if sources else "side"
        count[name] += 1
        # A curve may have been split into arcs.
        piece.name = name if count[name] == 1 else f"{name}p{count[name]}"
        pieces.append(piece)
    return pieces


def _walls(names, pieces, prefix, d, outline):
    """Name the walls that are d outside the outline."""
    walls = names.free(Face.upright)
    found = defaultdict(list)
    for f in walls:
        best = None
        for piece in pieces:
            if piece.carries(f, d):
                far = Part.Vertex(V(f.at.x, f.at.y, 0)).distToShape(piece.edge)[0]
                if best is None or far < best[0] - NEAR:
                    best = far, piece.name
        if best:
            found[f"{prefix}_{best[1]}"].append(f)
    if d > 0:  # round corners between two of them
        for piece, following in zip(pieces, pieces[1:] + pieces[:1]):
            centre, radius = outline.corner_arc(piece.corner(following), d)
            found[f"{prefix}_{piece.name}_{following.name}"] += [f for f in walls if f.kind == "Cylinder" and f.convex and _around(f, centre, radius)]
    for name, faces in found.items():
        names.give(name, [f for f in faces if f.index not in names.names])


def _edges(names, pieces, trimmed):
    """Name fillets and chamfers after the piece of the outline that they are along."""
    for prefix, (low, high) in trimmed.items():
        found = defaultdict(list)
        for f in names.free(lambda f: low + NEAR < f.at.z < high - NEAR and not f.upright() and not (f.kind == "Plane" and abs(f.normal.z) > PARALLEL)):
            spot = Part.Vertex(V(f.at.x, f.at.y, 0))
            found[f"{prefix}Edge_{min(pieces, key=lambda q: round(spot.distToShape(q.edge)[0], 3)).name}"].append(f)
        for name, faces in found.items():
            names.give(name, faces)


def _along_walls(kind, tabs, turn, wide, hollow=None):
    """Anchors at tabs or hooks: X along the wall, Y into it."""
    return [
        Anchor(f"{kind}{i}", turn * t.placement, (-t.width / 2 - wide, -30, -999), (t.width / 2 + wide, 6, 999), hollow)
        for i, t in enumerate(tabs, 1)
    ]


def _posts(tabs):
    """Anchors at the posts for a lid's screws."""
    reach = lambda t: t.width / 2 + 0.5
    return [Anchor(f"Screw{i}", t.placement, (-reach(t), -reach(t), -999), (reach(t), reach(t), 999)) for i, t in enumerate(tabs, 1)]


def for_outline(result, p, outline, sources, more=(), skin=None):
    """{part: element map} for outline_case.build()'s result.

    more: anchors of other features inside; skin: the outline that the outside is one wall from, if not the same"""
    kind = "Latch" if p.hooks and not p.spring else "Catch" if p.hooks else "Clip" if p.clips else "Tab"
    fasteners = _posts(result.tabs) if p.screws or p.hinge_screws else _along_walls(kind, result.tabs, HERE, 12)
    anchors = list(more) + fasteners + _along_walls("Hook", result.hooks, HERE, 4)
    box = outline.face.BoundBox
    pieces, outer = _pieces(outline, sources), _pieces(skin or outline, sources)
    maps = {"clip": alone(result.clip)}
    for part in ("base", "lid", "gasket"):
        q = Names(getattr(result, part))
        if part == "lid":
            q.level("Top", 1, _at(q.shape.BoundBox.ZMax))
            q.level("Ceiling", -1, _at(p.total_height))
            q.level("Underside", -1, _at(p.parting))
            if p.cover:
                q.level("Bottom", -1, _at(q.shape.BoundBox.ZMin))
        else:
            q.level("Bottom", -1, _at(q.shape.BoundBox.ZMin))
        if part == "base":
            q.level("Floor", 1, _at(0))
            q.level("Rim", 1, _at(p.split_height))
        _walls(q, outer, "Outer", part == "lid" and result.lid_wall or p.side, skin or outline)
        _walls(q, pieces, "Inner", 0.0, outline)
        if part != "gasket":
            _edges(q, outer, result.trimmed)
        q.details(anchors, Rect(box.XMin, box.XMax, box.YMin, box.YMax))
        maps[part] = q.map()
    return maps


# --------------------------------------------------------------------------
# Rain covers
# --------------------------------------------------------------------------


def for_cover(result, p):
    """The element map for rain_cover.build()'s result.  Walls are named after the direction they face, in degrees."""
    q, hull, far = Names(result.cover), result.hull, 1e4
    roof = hull.top + p.top
    q.level("Top", 1, _at(q.shape.BoundBox.ZMax))
    q.level("Ceiling", -1, _at(hull.top))
    q.level("Bottom", -1, _at(result.edge))
    for angle in hull.angles:
        out = App.Rotation(UP, angle).multVec(V(1, 0, 0))
        q.plane(f"Outer_{angle:.0f}", out, lambda f: f.at.z < roof)
        q.plane(f"Inner_{angle:.0f}", out * -1, lambda f: f.at.z < roof)
    anchors = _along_walls("Snap", [s.tab for s in result.snaps], HERE, 3.5 if p.hoods else 1.1) + _along_walls("Rib", result.ribs, HERE, 0.1)
    if p.hat:
        anchors.insert(0, Anchor("Hat", HERE, (-far, -far, roof), (far, far, far)))
    box = q.shape.BoundBox
    q.details(anchors, Rect(box.XMin + 1, box.XMax - 1, box.YMin + 1, box.YMax - 1))
    return q.map()


# --------------------------------------------------------------------------
# Battery cases
# --------------------------------------------------------------------------


def _in_cells(p, lay, placement, contact_top):
    """Anchors of the contacts and batteries."""
    anchors = []
    for end, name in zip(ENDS, ("LeftContact", "RightContact")):
        a, b = sorted((end * (lay.rail - 0.1), end * (lay.back + 0.4)))
        for i, plate in enumerate(lay.plates_at(end), 1):
            anchors.append(Anchor(f"{name}{i}", placement, (a, plate.y0 - 1.5, -99), (b, plate.y1 + 1.5, contact_top)))
    half = p.pitch / 2 if p.count > 1 else 99
    for i, y in enumerate(lay.ys, 1):
        anchors.append(Anchor(f"Battery{i}", placement, (-lay.rail, y - half, -99), (lay.rail, y + half, 99)))
    return anchors


def for_batteries(result, p, parts=("base", "lid", "gasket")):
    """{part: element map} for battery_case.build()'s result, and the clip.  Sides are those of the batteries."""
    lay, inside = result.layout, result.layout.inside
    anchors = _along_walls("Latch", result.tabs, result.turn, 12, inside) + _along_walls("Hook", result.hooks, result.turn, 4, inside)
    anchors += _in_cells(p, lay, HERE, lay.rim + 0.1)
    walls = [(name, SIDES[name], edge) for name, edge in (("Front", -lay.y0), ("Back", lay.y1), ("Left", -lay.x0), ("Right", lay.x1))]
    maps = {"clip": alone(result.clip)}
    for part in parts:
        q = Names(getattr(result, part))
        low, high = q.shape.BoundBox.ZMin, q.shape.BoundBox.ZMax
        if part == "lid":
            q.level("Top", 1, lambda z: z > high - NEAR)
            if p.drawer:
                q.level("Bottom", -1, lambda z: z < low + NEAR)
            q.level("Underside", -1, lambda z: z < high - 0.1)
            under = min((f.at.z for f in q.faces if q.names.get(f.index) == "Underside"), default=low)
            q.level("Ceiling", -1, lambda z: z > under + NEAR)
        else:
            q.level("Bottom", -1, lambda z: z < low + NEAR)
        if part == "base":
            q.level("Floor", 1, _at(max(0.0, lay.lift)))
            q.level("Rim", 1, lambda z: z > (low + high) / 2)
        unused = q.shape.Volume < 1.01  # a small cube then stands in; name its sides all the same
        for name, out, edge in walls:
            q.plane(name, out, lambda f: unused or f.offset > edge - 0.3)
        if part == "base":
            for name, out, edge in walls:
                q.plane("Inner" + name, out * -1, lambda f: abs(-f.offset - edge) < NEAR)
        _round_corners(q, inside, max(2.0, p.side))
        q.details(anchors, inside)
        maps[part] = q.map()
    return maps


def _round_corners(names, inside, reach):
    for sx, side, x in ((-1, "Left", inside.x0), (1, "Right", inside.x1)):
        for sy, face, y in ((-1, "Front", inside.y0), (1, "Back", inside.y1)):
            here = lambda f: (f.centre.x - x) * sx >= -reach and (f.centre.y - y) * sy >= -reach
            names.give(face + side, names.free(lambda f: f.kind == "Cylinder" and f.convex and f.upright() and here(f)))


# --------------------------------------------------------------------------
# Cases for a board with batteries
# --------------------------------------------------------------------------


def _at_wall(kind, spots):
    """Anchors for what stands at an inside wall."""
    anchors = []
    for i, spot in enumerate(spots, 1):
        wall, reach = spot.wall, spot.width / 2 + 0.6
        ends = wall.point(spot.middle - reach, -0.1, -99), wall.point(spot.middle + reach, 3.5, 199)
        anchors.append(Anchor(f"{kind}{i}", HERE, tuple(map(min, *ends)), tuple(map(max, *ends))))
    return anchors


def _post(screw, radius, top, low=-99):
    x, y, r = screw.hole.x, screw.hole.y, radius + 0.1
    return Anchor(f"Post_{screw.hole.name}", HERE, (x - r, y - r, low), (x + r, y + r, top))


def for_board(result, p):
    """{part: element map} for board_case.build()'s result."""
    ribs, fingers = _at_wall("Rib", result.ribs), _at_wall("Finger", result.fingers)
    if p.foot == "lid":
        posts = [_post(f, f.post, 99, result.shell.total_height - p.above - 0.1) for f in result.fixings]
    else:
        posts = [_post(f, f.post, p.below + 0.1) for f in result.fixings if f.post]
    posts += [_post(h, max(h.off, h.half), result.levels.tray + 0.1) for h in result.holders]
    more = posts + ribs + fingers
    if p.beside:
        more += _in_cells(result.cells, result.layout, result.turn, 99) + _beside(result)
    if result.shape:
        ring, skin, sides = result.shape, result.skin or result.shape, result.named
    else:
        ring, skin = result.inside.outline(), result.main.outline(p.shell.rounding)
        sides = list(zip(("Front", "Right", "Back", "Left"), result.inside.wire().Edges))
    maps = for_outline(result, result.shell, ring, sides, more, skin)
    maps["tray"] = alone(result.tray) if p.trayless else _for_tray(result, p, fingers)
    box = result.battery_box
    maps["battery_lid"] = for_batteries(box, result.cells, ("lid",))["lid"] if box else alone(result.battery_lid)
    return maps


def _beside(result):
    """Anchors for the walls of the batteries' half, which reach beyond the hollow under the main lid."""
    r = result.layout.inside
    ends = (("BatteryLeft", -99, r.x0), ("BatteryRight", r.x1, 99))
    across = (("BatteryFront", -99, r.y0), ("BatteryBack", r.y1, 99))
    main = result.inside if result.battery_box else None  # with one lid all is in one hollow
    anchors = [Anchor(name, result.turn, (a, -99, -99), (b, 99, 99), main) for name, a, b in ends]
    anchors += [Anchor(name, result.turn, (r.x0, a, -99), (r.x1, b, 99), main) for name, a, b in across]
    return anchors + [Anchor("Batteries", result.turn, (r.x0, r.y0, -99), (r.x1, r.y1, 99))]


def _for_tray(result, p, fingers):
    """As seen from the case; its batteries and contacts have their own frame."""
    q, lay, lev, inside = Names(result.tray), result.layout, result.levels, result.inside
    q.level("Bottom", -1, _at(lev.tray))
    q.level("Plate", 1, _at(lev.tray + p.floor))
    q.level("Floor", 1, _at(lev.floor + max(0.0, lay.lift)))
    q.level("Rim", 1, lambda z: z > lev.floor + lay.seat)
    edges = [("Edge", inside.around(-p.shell.clearance))]
    if not result.rotation % 90:
        edges.append(("Outer", lay.inside.around(result.cells.side).turned(result.turn)))
    for name in ("Front", "Back", "Left", "Right"):
        for prefix, r in edges:
            far = {"Front": -r.y0, "Back": r.y1, "Left": -r.x0, "Right": r.x1}[name]
            q.give(prefix + name, q.free(lambda f: f.faces(SIDES[name]) and abs(f.offset - far) < NEAR))
    posts = [_post(screw, screw.boss, 199) for screw in result.fixings + result.holders]
    q.details(fingers + posts + _in_cells(p.cells, lay, result.turn, 99), inside)
    return q.map()


# --------------------------------------------------------------------------
# Openings
# --------------------------------------------------------------------------


def _inner_point(face):
    """A point on the face itself, not in one of its holes."""
    if face.isInside(face.CenterOfMass, 1e-5, True):
        return face.CenterOfMass
    points, facets = face.tessellate(0.2)
    area = lambda t: (points[t[1]] - points[t[0]]).cross(points[t[2]] - points[t[0]]).Length
    a, b, c = (points[i] for i in max(facets, key=area))
    return (a + b + c) / 3


class _Old:
    """A named face of a part before it was cut."""

    def __init__(self, name, face):
        self.name, self.face, self.was = name, face, Face(0, face)
        self.box = face.BoundBox
        self.box.enlarge(0.01)

    def holds(self, f, point):
        """Whether a face with this point is what is left of it."""
        was = self.was
        if f.kind != was.kind:
            return False
        if f.kind == "Plane" and (not f.faces(was.normal) or abs(was.offset - f.offset) > NEAR):
            return False
        if f.kind == "Cylinder" and (abs(was.radius - f.radius) > NEAR or was.convex != f.convex):
            return False
        return self.box.isInside(point) and Part.Vertex(point).distToShape(self.face)[0] < NEAR


def for_openings(shape, before, spots, top=None):
    """Element map of a part with openings.  before: the part without them, with its names, which
    its faces keep; spots: anchors of the openings and posts; top: height of the posts there."""
    q = Names(shape)
    old = [_Old(name.split(";")[0], before.getElement(element)) for name, element in before.ElementMap.items() if element.startswith("Face")]
    kept = defaultdict(list)
    for f in q.faces:
        point = _inner_point(shape.Faces[f.index - 1])
        was = next((o for o in old if o.holds(f, point)), None)
        if was:
            kept[was.name].append(f)
    for name, faces in kept.items():
        q.give(name, faces)
    for a in spots if top else ():
        into = a.placement.Rotation.multVec(UP)
        q.give(a.name + "_Top", q.free(lambda f: f.faces(into) and abs(a.inverse.multVec(f.at).z - top) < NEAR and a.holds(f.at)))
    q.details(spots, Rect(-1e9, 1e9, -1e9, 1e9))
    return q.map()


def alone(shape):
    """A clip or latch, in its own frame."""
    q, box = Names(shape), shape.BoundBox
    q.details([Anchor("Side", HERE, (box.XMin, box.YMin, box.ZMin), (box.XMax, box.YMax, box.ZMax))], Rect(0, 0, 0, 0))
    return q.map()
