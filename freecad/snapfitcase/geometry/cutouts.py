# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, and posts to screw things to.

Everything is worked out in the frame of the sketch, turned so that z = 0 is the outside of the
wall and z grows into the case.
"""

import math
from collections import Counter
from dataclasses import dataclass, field

import FreeCAD as App
import Part

from .screws import around_insert, chosen_insert, counted, holds, smallest_holding
from .solids import FAR, UP, V, CaseError, cylinder, need, prism, round_up, shifted

OPEN, BEVELLED, WINDOW, SKIN, GRILL = STYLES = ["Open", "Bevelled", "Window", "Thin skin", "Grill"]
HEXAGONS, GRID, BARS = PATTERNS = ["Hexagons", "Grid", "Bars"]
EPS = 0.01
NEAR = 2.0  # how far behind and in front of an opening to look for obstacles
HALF_TURN = App.Placement(V(), App.Rotation(V(1, 0, 0), 180))


@dataclass
class Params:
    style: str = OPEN
    posts: bool = False
    bevel: float = 0.0
    pane: float = 1.0
    ledge: float = 2.0
    skin: float = 0.0
    pattern: str = HEXAGONS
    gap: float = 3.0
    bar: float = 0.0  # between the gaps, zero for the usual width
    height: float = 5.0
    inserts: bool = True
    screw: float = 0.0  # diameter, zero for the smallest that holds
    insert_hole: float = 0.0
    insert_length: float = 0.0
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15


@dataclass
class Result:
    shape: Part.Shape = None
    hardware: str = ""
    warnings: list = field(default_factory=list)
    added: Part.Shape = None  # posts and frames
    wall: float = 0.0  # its thickness
    spots: list = field(default_factory=list)  # (index of a wire, placement, low corner, high corner) of what it became, small ones first
    top: float = None  # height of the posts in those frames


def is_circle(wire):
    return len(wire.Edges) == 1 and wire.Edges[0].Curve.TypeId == "Part::GeomCircle"


def build(shape, wires, frame, up, p, others=()):
    """Cut openings for closed wires, all in the part's frame.

    frame: the sketch's placement, with z out of the case; up: the part's direction when printed;
    others: (name, shape) of the parts around it"""
    return _Work(shape, wires, frame, up, p, others).run()


class _Work:
    """One call of build().  All shapes but the first and the last are in the wall's frame."""

    def __init__(self, shape, wires, frame, up, p, others):
        self.shape, self.up, self.p, self.result = shape, up, p, Result()
        self.inward = frame * HALF_TURN
        local = [self.local(wire) for wire in wires]
        self.holes = [w.Edges[0].Curve for w in local if p.posts and is_circle(w)]
        self.faces = [Part.makeFace([w], "Part::FaceMakerSimple") for w in local if not (p.posts and is_circle(w))]
        for i, a in enumerate(self.faces):
            for b in self.faces[:i]:
                need(a.common(b).Area < 1e-4, "Shapes in the sketch overlap or are inside one another. Use a separate sketch for each.")
        spots = self.faces + [Part.Face(Part.Wire(circle.toShape())) for circle in self.holes]
        need(spots, "The sketch needs at least one closed shape.")
        start, self.wall = _find_wall(self.local(shape), spots)
        self.wires = local
        self.inward = self.inward * App.Placement(V(0, 0, start), App.Rotation())  # if it was on the inside of the wall
        self.body = self.local(shape)
        self.others = [(name, self.local(other)) for name, other in others]
        self.rising = self.inward.Rotation.inverted().multVec(up)
        self.upright = abs(self.rising.z) < 0.5  # a side wall, where the upper edge of a pocket needs a slope
        # The least that may be left of a wall, or in front of a pane
        self.thinnest = max(2 * p.nozzle, 0.8) if self.upright else max(3 * p.layer, 0.6)
        self.adds, self.cuts, self.panes, self.paths, self.screws = [], [], [], [], []

    def local(self, shape):
        shape = shape.copy()
        shape.Placement = self.inward.inverse() * shape.Placement
        return shape

    def back(self, shape):
        shape.Placement = self.inward * shape.Placement
        return shape

    def warn(self, text):
        if text not in self.result.warnings:
            self.result.warnings.append(text)

    def run(self):
        p, result = self.p, self.result
        opening = {OPEN: self.open, BEVELLED: self.bevelled, SKIN: self.skin, WINDOW: self.window, GRILL: self.grill}[p.style]
        for face in self.faces:
            opening(face)
        for circle in self.holes:
            self.post(circle.Center, 2 * circle.Radius)
        self.look_around()
        result.wall, result.top = self.wall, self.wall + p.height if p.posts else None
        result.spots = [self.spot(i, wire) for i, wire in sorted(enumerate(self.wires), key=lambda q: q[1].BoundBox.DiagonalLength)]
        result.hardware = ", ".join(self.hardware())
        shape = self.shape
        if self.adds:
            result.added = self.back(Part.makeCompound(self.adds))
            shape = shape.fuse([self.back(a) for a in self.adds])
        shape = shape.cut([self.back(c) for c in self.cuts])
        need(shape.isValid() and shape.Solids, "These openings could not be cut. Move them away from edges a little.")
        if len(shape.Solids) > 1:
            self.warn("An opening cuts this part into several pieces.")
        result.shape = shape
        return result

    # The styles

    def open(self, face):
        self.cuts.append(_solid(face, -EPS, self.wall + EPS))

    def bevelled(self, face):
        p, wall = self.p, self.wall
        most = wall - max(p.nozzle, 2 * p.layer)
        need(most > 0, "The wall is too thin for a bevel.")
        bevel = min(p.bevel or most, most)
        if p.bevel > most + 1e-6:
            self.warn(f"The bevel is limited to {most:.2f} mm by the wall.")
        self.cuts += [_solid(face, -EPS, bevel, bevel + EPS, 0), _solid(face, bevel - EPS, wall + EPS)]

    def skin(self, face):
        p, wall = self.p, self.wall
        skin = p.skin or (p.nozzle if self.upright else 2 * p.layer)
        need(skin < wall - 1e-6, f"The wall is only {wall:.2f} mm thick, so a skin of {skin:.2f} mm changes nothing.")
        self.cuts.append(self.pocket(face, skin, wall + EPS))

    def grill(self, face):
        p = self.p
        need(p.gap > 0, "The gaps of a grill must be more than zero.")
        bar = p.bar or max(1.2, 3 * p.nozzle)
        if bar < 2 * p.nozzle - 1e-6:
            self.warn(f"Bars of {bar:g} mm are weak; {2 * p.nozzle:g} mm or more would be better.")
        # Bars in a side wall stand upright, to print well, and elsewhere they run the short way.
        box = face.BoundBox
        up = V(self.rising.x, self.rising.y) if self.upright else V(0, 1) if box.XLength >= box.YLength else V(1, 0)
        turn = App.Placement(V(), App.Rotation(V(0, 1), up))
        self.cuts += [_solid(hole, -EPS, self.wall + EPS) for hole in _grill(face, turn, p.pattern, p.gap, bar)]

    def window(self, face):
        p, wall, lip = self.p, self.wall, self.thinnest
        need(p.pane > 0 and p.ledge > 0, "The pane and its ledge must be more than zero.")
        deep, around = lip + p.pane, p.ledge + p.clearance
        if deep > wall + 0.01:  # a frame inside, on a slope of 45 degrees
            out = around + (p.pane if self.upright else 0.0) + max(1.2, 3 * p.nozzle)
            low = self.root()
            self.adds.append(_solid(face, low, deep, out + deep - low, out))
        else:
            deep = wall
        pocket = self.pocket(face, lip, deep + EPS, around)
        self.cuts += [_solid(face, -EPS, deep + EPS), pocket]
        if self.holes:  # the pane has to get past the posts
            self.paths.append(_solid(face, deep, max(deep, wall + p.height) + 1, around, around))
            self.cuts.append(self.paths[-1])
        pane = _solid(face, lip, lip + p.pane, p.ledge, p.ledge)
        if pane.common(pocket).Volume < pane.Volume - 0.01:
            self.warn("The pane does not fit so close to the edge of the case.")
        box = face.BoundBox
        self.panes.append(f"{box.XLength + 2 * p.ledge:.1f} x {box.YLength + 2 * p.ledge:.1f} x {p.pane:g} mm")

    def pocket(self, face, start, end, wider=0.0):
        """From this deep in the wall to its inside, with a slope if its upper edge needs one, and
        kept from breaking through a wall beside it."""
        tool = _solid(face, start, end, wider, wider + (end - start if self.upright else 0))
        return tool.common(self.local(_outside(self.shape, self.up, 0.9 * start)))

    # Posts

    def root(self):
        """Where what stands on the wall starts, a little inside it."""
        return max(0.1, self.wall - 0.2)

    def post(self, centre, diameter):
        p, n = self.p, self.p.nozzle
        d = p.screw or smallest_holding(diameter)
        need(d, f"A mounting hole of {diameter:.2f} mm is too small; the smallest screw is M2.")
        need(d <= diameter + 1e-6, f"M{d:g} screws do not go through a mounting hole of {diameter:.2f} mm.")
        if not holds(d, diameter):
            self.warn(f"The head of an M{d:g} screw may slip through a hole of {diameter:g} mm; use a washer or larger screws.")
        need(p.height > 0, "The posts need a height.")
        if p.inserts:
            hole, length = chosen_insert(d, p.insert_hole, p.insert_length)
            radius, outer, needed = hole / 2, around_insert(hole, n), length + 0.5
        else:
            length = needed = 2 * d
            radius = 0.425 * d + 0.05
            outer = radius + max(1.2, 3 * n)
        most = p.height + self.wall - self.thinnest
        deep = min(most, max(p.height, needed))
        if most < length - 1e-6:
            kind = "inserts" if p.inserts else "screws"
            self.warn(f"The posts are too short for M{d:g} {kind}; {round_up(p.height + length - most):.1f} mm or more would do.")
        low, top = self.root(), self.wall + p.height
        post = cylinder(centre.x, centre.y, low, top, outer)
        self.adds.append(post.fuse(self.slope_below(centre, outer, low, top)) if self.upright else post)
        core = cylinder(centre.x, centre.y, low, top, radius + max(0.8, 2 * n))
        if any(_touch(core, path) for path in self.paths):
            self.warn("A post is weakened to let the pane past it. A smaller ledge or window would help.")
        self.cuts.append(cylinder(centre.x, centre.y, top - deep, top + EPS, radius))
        self.screws.append((d, f"M{d:g} x {length:g} mm" if p.inserts else None, round(deep, 1)))

    def slope_below(self, centre, radius, low, top):
        """Carries a post on a side wall, at 45 degrees."""
        down = V(-self.rising.x, -self.rising.y, 0).normalize()
        side = UP.cross(down)
        at = V(centre.x, centre.y, 0) - side * radius
        points = [at + UP * low, at + UP * top, at + UP * top + down * radius, at + UP * low + down * (radius + top - low)]
        return prism(points, side * (2 * radius))

    # Notes, and what is around

    def look_around(self):
        """At the wall itself, and other parts."""
        for face in self.faces:
            slab = _solid(face, 0.3 * self.wall, 0.7 * self.wall)
            if self.body.common(slab).Volume < 0.98 * slab.Volume:
                self.warn("Part of an opening is not on a flat, closed wall, or overlaps another opening.")
                break
        near = [("rest of this part", self.body)] + [(name, other) for name, other in self.others if not name.startswith("board")]
        for where, a, b in (("right behind", self.wall + 0.05, self.wall + NEAR), ("in front of", -NEAR, -0.05)):
            slabs = [_solid(face, a, b) for face in self.faces]
            hit = [name for name, other in near if any(_touch(other, slab) for slab in slabs)]
            if hit:
                self.warn(f"The {' and the '.join(hit)} {'is' if len(hit) == 1 else 'are'} {where} an opening.")
        if self.adds:
            room = self.local(_outside(self.shape, self.up))
            self.adds = [a.common(room) for a in self.adds]
            hit = [name for name, other in self.others if any(_touch(other, a) for a in self.adds)]
            if hit:
                self.warn(f"A post or window frame runs into the {' and the '.join(hit)}.")

    def spot(self, i, wire):
        """The box around an opening or post, to name its faces after it."""
        p, box = self.p, wire.BoundBox
        margin = 0.1 + {WINDOW: 2 * p.ledge + 2 * p.pane + 3, SKIN: self.wall, BEVELLED: self.wall}.get(p.style, 0)
        if p.posts and is_circle(wire):
            margin = 4 + p.height
        return i, self.inward, (box.XMin - margin, box.YMin - margin, -0.1), (box.XMax + margin, box.YMax + margin, 100)

    def hardware(self):
        for size, count in Counter(self.panes).items():
            yield counted(count, "pane", size)
        for (d, insert, deep), count in Counter(self.screws).items():
            yield f"{counted(count, 'screw', f'M{d:g}')}, at most {deep:g} mm into the post{'s' if count > 1 else ''}"
            if insert:
                yield counted(count, "heat-set insert", insert)


# --------------------------------------------------------------------------
# Solids from faces in the sketch
# --------------------------------------------------------------------------


def _grow(face, by):
    """The outline of a face, by so much wider all around, with sharp corners."""
    if abs(by) < 1e-6:
        return face.OuterWire
    return Part.Face(face.OuterWire).makeOffset2D(by, 2, False, False, False).Faces[0].OuterWire


def _solid(face, z0, z1, by0=0.0, by1=0.0):
    """Between z0 and z1, wider by by0 and by1 there."""
    if abs(by0 - by1) < 1e-6:
        return shifted(Part.Face(_grow(face, by0)), 0, 0, z0).extrude(V(0, 0, z1 - z0))
    outlines = low, middle, high = [_grow(face, by) for by in (by0, (by0 + by1) / 2, by1)]
    a, m, b = (Part.Face(outline).Area for outline in outlines)
    volume = (z1 - z0) / 6 * (a + 4 * m + b)
    low, high = shifted(low, 0, 0, z0), shifted(high, 0, 0, z1)
    body = _facets(low, high) or Part.makeLoft([low, high], True, True)
    if not body.isValid() or abs(abs(body.Volume) - volume) > 0.02 * volume + 0.01:
        raise CaseError("This shape is too intricate to widen at 45 degrees. Use a simpler one, or an open style.")
    if body.Volume < 0:
        body.reverse()
    return body


LONGEST = 25.0  # bars without another one across them
MOST_HOLES = 1000


def _grill(face, turn, pattern, gap, bar):
    """The holes of a grill in a face.  turn: of its upright direction, from y"""
    straight = face.copy()
    straight.Placement = turn.inverse() * straight.Placement
    box = straight.optimalBoundingBox(False)
    centre = box.Center
    columns = _shared(box.XLength, gap, bar)
    if pattern == HEXAGONS:
        radius, across, along = gap / math.sqrt(3), gap + bar, (gap + bar) * math.sqrt(3) / 2
        many = math.ceil(box.XLength / across / 2) + 1, math.ceil(box.YLength / along / 2) + 1
        need(4 * many[0] * many[1] <= 2 * MOST_HOLES, "This grill has too many holes. Make the gaps larger, or the opening smaller.")
        corners = [(radius * math.sin(k * math.pi / 3), radius * math.cos(k * math.pi / 3)) for k in range(6)]
        middles = [((i + j % 2 / 2) * across, j * along) for i in range(-many[0], many[0] + 1) for j in range(-many[1], many[1] + 1)]
    else:
        high = box.YLength + bar
        rows = _shared(box.YLength, gap if pattern == GRID else high / math.ceil(high / LONGEST) - bar, bar)
        need(len(columns[1]) * len(rows[1]) <= MOST_HOLES, "This grill has too many holes. Make the gaps larger, or the opening smaller.")
        x, y = columns[0] / 2, rows[0] / 2
        corners = [(-x, -y), (x, -y), (x, y), (-x, y)]
        middles = [(a, b) for a in columns[1] for b in rows[1]]
    holes = []
    for x, y in middles:
        ring = [V(centre.x + x + a, centre.y + y + b) for a, b in corners]
        holes.append(Part.Face(Part.makePolygon(ring + ring[:1])))
    whole = holes[0].Area
    found = [f for f in straight.common(Part.makeCompound(holes)).Faces if f.Area > 0.15 * whole or len(holes) == 1]
    need(found, "The opening is too small for a grill with these gaps.")
    for hole in found:
        hole.Placement = turn * hole.Placement
    return found


def _shared(size, gap, bar):
    """(width of the gaps, their middles) across an opening, with bars that are at least this wide between them"""
    count = int((size + bar) / (gap + bar) + 1e-6)
    if count < 2:
        return min(size, gap) if count else size, [0.0]
    pitch = (size - gap) / (count - 1)
    return gap, [(i - (count - 1) / 2) * pitch for i in range(count)]


def _facets(low, high):
    """A solid between two outlines, with real planes and cones, which a loft does not make; None if they have other curves."""
    kinds = {e.Curve.TypeId for e in low.Edges + high.Edges}
    if kinds == {"Part::GeomCircle"} and len(low.Edges) == len(high.Edges) == 1:
        a, b = low.Edges[0].Curve, high.Edges[0].Curve
        return Part.makeCone(a.Radius, b.Radius, b.Center.z - a.Center.z, a.Center)
    if kinds != {"Part::GeomLine"} or len(low.Edges) != len(high.Edges):
        return None
    ends = [v.Point for v in high.Vertexes]
    over = lambda q: min(ends, key=lambda e: (e.x - q.x) ** 2 + (e.y - q.y) ** 2)
    ring = [v.Point for v in low.OrderedVertexes]
    top = [over(q) for q in ring]
    if len({(round(q.x, 5), round(q.y, 5)) for q in top}) < len(ring):
        return None
    sides = []
    for i in range(len(ring)):
        a, b, c, d = ring[i - 1], ring[i], top[i], top[i - 1]
        if (b - a).cross(c - d).Length > 1e-5 or (b - a).dot(c - d) <= 0:
            return None  # not the same side
        sides.append([a, b, c, d])
    return Part.makeSolid(Part.makeShell([Part.Face(Part.makePolygon(q + q[:1])) for q in (*sides, ring, top)]))


def _find_wall(shape, faces, reach=40.0):
    """(where the wall's near side is, its thickness) in the shape's frame, where z grows into the case."""
    found = []
    for face in faces:
        box = face.BoundBox
        for i in range(5):
            for j in range(5):
                x, y = box.XMin + (i + 0.5) / 5 * box.XLength, box.YMin + (j + 0.5) / 5 * box.YLength
                if not face.isInside(V(x, y, 0), 1e-6, True):
                    continue
                for edge in shape.common(Part.makeLine(V(x, y, -reach), V(x, y, reach))).Edges:
                    z = sorted(v.Point.z for v in edge.Vertexes)
                    if len(z) == 2 and min(abs(z[0]), abs(z[1])) < 0.02:
                        found.append((round(z[1] - z[0], 4), z[0]))
    need(found, "The sketch is not on a wall of this part. Put it on one of the outside planes or faces.")
    found.sort()  # ribs behind some of the places do not count
    thick, near = found[(len(found) - 1) // 2]
    return near, thick


def _outside(shape, up, inset=EPS):
    """All the room the part may use: the outline of its outer plate, from there on up."""
    box = shape.optimalBoundingBox(False)  # the quick one is too large around cones
    low = box.ZMin if up.z > 0 else box.ZMax
    outlines = [Part.Face(w) for w in shape.slice(UP, low + 0.3 * up.z)]
    need(outlines, "The outside plate of this part was not found.")
    face = max(outlines, key=lambda f: f.Area)
    if inset > EPS:
        face = Part.Face(_grow(face, -inset))
    return shifted(face, 0, 0, (inset - 0.3) * up.z).extrude(up * FAR)


def _touch(a, b):
    return a.BoundBox.intersect(b.BoundBox) and a.common(b).Volume > 0.02
