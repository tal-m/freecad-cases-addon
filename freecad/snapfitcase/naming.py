# SPDX-License-Identifier: MIT
"""The names of the faces, edges and corners of each kind of part: its element map, see names.py."""

import math
from collections import defaultdict

import FreeCAD as App
import Part

from .geometry.basics.outline import Rect
from .geometry.basics.solids import UP, V
from .geometry.contents.battery_layout import ENDS
from .geometry.contents.boards import SIDES
from .names import HERE, NEAR, PARALLEL, Anchor, Face, Names, at, largest_first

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


def _moved_walls(names, pieces, everywhere):
    """Name the straight walls of a lid or box that slides, which are not where those of other cases are.  They may slope.

    everywhere: also those that are not outside the hollow"""
    for piece in pieces:
        name = f"Outer_{piece.name}"
        if piece.centre is None and name not in names.names.values():
            beyond = lambda f: everywhere or (f.at - piece.middle).dot(piece.out) > -0.3
            level = V(-piece.out.y, piece.out.x)
            found = names.free(lambda f: f.kind == "Plane" and f.normal.dot(piece.out) > 0.5 and abs(f.normal.dot(level)) < 1e-6 and beyond(f))
            if found:
                names.give(name, largest_first(found)[:1])


def _edges(names, pieces, trimmed):
    """Name fillets and chamfers after the piece of the outline that they are along."""
    for prefix, (low, high) in trimmed.items():
        found = defaultdict(list)
        for f in names.free(lambda f: low + NEAR < f.at.z < high - NEAR and not f.upright() and not (f.kind == "Plane" and abs(f.normal.z) > PARALLEL)):
            spot = Part.Vertex(V(f.at.x, f.at.y, 0))
            found[f"{prefix}Edge_{min(pieces, key=lambda q: round(spot.distToShape(q.edge)[0], 3)).name}"].append(f)
        for name, faces in found.items():
            names.give(name, faces)


def _along_walls(kind, tabs, wide):
    """Anchors at tabs or hooks: X along the wall, Y into it."""
    return [
        Anchor(f"{kind}{i}", t.placement, (-t.width / 2 - wide, -30, -999), (t.width / 2 + wide, 6, 999))
        for i, t in enumerate(tabs, 1)
    ]


def _posts(tabs):
    """Anchors at the posts for a lid's screws."""
    reach = lambda t: t.width / 2 + 0.5
    return [Anchor(f"Screw{i}", t.placement, (-reach(t), -reach(t), -999), (reach(t), reach(t), 999)) for i, t in enumerate(tabs, 1)]


def for_enclosure(result, p, outline, sources, more=()):
    """{part: element map} for enclosure.build()'s result around the Outline of a hollow.

    sources: [(name, edge)] that it comes from; more: anchors of other features inside"""
    kind = "Latch" if p.hinged and not p.spring else "Catch" if p.hinged else "Clip" if p.clips else "Tab"
    fasteners = _posts(result.tabs) if p.screws or p.hinge_screws else _along_walls(kind, result.tabs, 12)
    anchors = list(more) + fasteners + _along_walls("Hook", result.hooks, 4)
    box = outline.face.BoundBox
    pieces, outer = _pieces(outline, sources), _pieces(result.skin, sources)
    maps = {"clip": alone(result.clip)}
    for part in ("base", "lid", "gasket"):
        q = Names(getattr(result, part))
        if part == "lid":
            q.level("Top", 1, at(q.shape.BoundBox.ZMax))
            q.level("Ceiling", -1, at(p.total_height))
            q.level("Underside", -1, at(p.parting))
            if p.cover:
                q.level("Bottom", -1, at(q.shape.BoundBox.ZMin))
        else:
            q.level("Bottom", -1, at(q.shape.BoundBox.ZMin))
        if part == "base":
            q.level("Floor", 1, at(0))
            q.level("Rim", 1, at(p.split_height))
        _walls(q, outer, "Outer", part == "lid" and result.lid_wall or p.side, result.skin)
        unused = part == "lid" and p.lidless or part == "gasket" and p.gasket <= 0  # a small cube then stands in; name its sides all the same
        if p.sideways or unused:
            _moved_walls(q, outer, everywhere=unused)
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
    q.level("Top", 1, at(q.shape.BoundBox.ZMax))
    q.level("Ceiling", -1, at(hull.top))
    q.level("Bottom", -1, at(result.edge))
    for angle in hull.angles:
        out = App.Rotation(UP, angle).multVec(V(1, 0, 0))
        q.plane(f"Outer_{angle:.0f}", out, lambda f: f.at.z < roof)
        q.plane(f"Inner_{angle:.0f}", out * -1, lambda f: f.at.z < roof)
    anchors = _along_walls("Snap", [s.tab for s in result.snaps], 3.5 if p.hoods else 1.1) + _along_walls("Rib", result.ribs, 0.1)
    if p.hat:
        anchors.insert(0, Anchor("Hat", HERE, (-far, -far, roof), (far, far, far)))
    box = q.shape.BoundBox
    q.details(anchors, Rect(box.XMin + 1, box.XMax - 1, box.YMin + 1, box.YMax - 1))
    return q.map()


# --------------------------------------------------------------------------
# Batteries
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


# --------------------------------------------------------------------------
# Cases from a sketch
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


def for_sketch_case(result, p):
    """{part: element map} for sketch_case.build()'s result."""
    ribs, fingers = _at_wall("Rib", result.ribs), _at_wall("Finger", result.fingers)
    if p.foot == "lid":
        posts = [_post(f, f.post, 99, result.shell.total_height - p.above - 0.1) for f in result.fixings]
    else:
        posts = [_post(f, f.post, p.below + 0.1) for f in result.fixings if f.post]
    posts += [_post(h, max(h.off, h.half), result.levels.tray + 0.1) for h in result.holders]
    more = posts + ribs + fingers + _at_wall("Grip", result.grips)
    if p.trayless and result.layout:
        more += _in_cells(result.cells, result.layout, result.turn, 99) + _beside(result)
    if result.shape:
        ring, sides = result.shape, result.sides
    else:
        ring, sides = result.inside.outline(), _sides(result.inside)
    maps = for_enclosure(result, result.shell, ring, sides, more)
    maps["tray"] = alone(result.tray) if p.trayless else _for_tray(result.unit or result, p, fingers)
    box = result.battery_box
    maps["battery_lid"] = for_enclosure(box, box.shell, box.inside.outline(), _sides(box.inside))["lid"] if box else alone(result.battery_lid)
    return maps


def _sides(r):
    """[(name, edge)] of a Rect."""
    return list(zip(("Front", "Right", "Back", "Left"), r.wire().Edges))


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
    q.level("Bottom", -1, at(lev.tray))
    q.level("Plate", 1, at(lev.tray + p.floor))
    q.level("Floor", 1, at(lev.floor + max(0.0, lay.lift)))
    q.level("Rim", 1, lambda z: z > lev.floor + lay.seat)
    ends = lambda r: {"Front": -r.y0, "Back": r.y1, "Left": -r.x0, "Right": r.x1}
    edges = ends(inside.around(-p.shell.clearance))
    walls = ends(lay.inside.around(result.cells.side).turned(result.turn)) if not result.rotation % 90 else {}
    for name, out in SIDES.items():
        for prefix, far in (("Edge", edges), ("Outer", walls)):
            if name in far:
                q.give(prefix + name, q.free(lambda f: f.faces(out) and abs(f.offset - far[name]) < NEAR))
        if name in walls and abs(walls[name] - edges[name]) < NEAR:  # the batteries are at the edge
            q.also["Outer" + name] = "Edge" + name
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
