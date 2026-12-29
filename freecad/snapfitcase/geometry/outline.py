# SPDX-License-Identifier: MIT
"""Offsets of an outline, and places along it that are flat enough for tabs, hooks and latches.

``d`` always means "distance outward from the inner outline", so the enclosed volume is d <= 0.
"""

import math
from dataclasses import dataclass

import numpy as np

import FreeCAD as App
import Part

from .solids import UP, V, CaseError, need, polygon

ARC_TOLERANCE = 0.02  # for replacing splines and ellipses by arcs
THINNEST_CORNER = 0.58  # of a wall's thickness, at a round corner


@dataclass
class Tab:
    """A place on a wall."""

    placement: App.Placement  # X along the wall, Y into it, Z up; origin on the wall
    width: float
    sag: float  # how far the wall falls away behind the origin
    flip: bool = False  # latch mounts mirrored along X, with the nuts at the other end


@dataclass(frozen=True)
class Rounding:
    """How round the sharp corners of an outline are on the outside of the walls around it."""

    radius: float
    wall: float  # thickness of the wall whose outside has this radius

    def at(self, d, limit=math.inf):
        """The radius this far outside the outline."""
        radius = min(self.radius, limit)
        return radius + d - self.wall if d >= self.wall else radius * d / self.wall


@dataclass
class Corner:
    """A sharp corner of an outline between two straight sides, that points outward."""

    point: App.Vector
    bisector: App.Vector  # outward
    half: float  # of the angle by which the outline turns there
    limit: float  # largest radius on the outside of the wall

    def arc(self, d, radius):
        """(centre, radius) of the wall's outside this far from the outline."""
        return self.point + self.bisector * ((d - radius) / math.cos(self.half)), radius


# --------------------------------------------------------------------------
# Outlines
# --------------------------------------------------------------------------


def _as_arcs(edge):
    """Lines and circular arcs offset and chamfer reliably; other curves do not."""
    if edge.Curve.TypeId in ("Part::GeomLine", "Part::GeomCircle"):
        return [edge]
    curve = edge.toNurbs().Edges[0].Curve
    if curve.Degree == 1:
        poles = curve.getPoles()
        return [Part.makeLine(a, b) for a, b in zip(poles, poles[1:])]
    return [arc.toShape() for arc in curve.toBiArcs(ARC_TOLERANCE)]


def outline_face(wire):
    """Planar face, normal +Z, made of lines and arcs only."""
    edges = [arc for edge in wire.Edges for arc in _as_arcs(edge) if arc.Length > 1e-5]
    groups = Part.sortEdges(edges, 1e-4)
    need(len(groups) == 1, "The outline is not one connected loop.")
    clean = Part.Wire(groups[0])
    need(clean.isClosed(), "The outline is not closed.")
    clean.fix(1e-4, 1e-4, 1e-4)
    face = Part.Face(clean)
    if face.normalAt(0, 0).z < 0:
        face.reverse()
    need(face.isValid() and face.Area >= 1e-3, "The outline crosses itself or encloses no area.")
    return face


def _ends(edge):
    """Its first and last point, along the wire that it is in."""
    ends = [edge.valueAt(t) for t in (edge.FirstParameter, edge.LastParameter)]
    return ends if edge.Orientation == "Forward" else ends[::-1]


class Outline:
    def __init__(self, wire, face=None, rounding=None):
        """rounding: a Rounding, or None for corners that are as round as the distance to the outline"""
        self.face = face or outline_face(wire)
        self.rounding = rounding
        self._grown, self._corners = {}, None

    def at(self, d):
        """The face enclosed by the outline grown by d."""
        d = round(d, 6)
        if d == 0:
            return self.face
        if d not in self._grown:
            edges = self.face.OuterWire.Edges
            if len(edges) == 1 and edges[0].Curve.TypeId == "Part::GeomCircle" and edges[0].Curve.Radius + d > 0:
                # FreeCAD may offset one the wrong way.
                self._grown[d] = outline_face(Part.Wire(Part.makeCircle(edges[0].Curve.Radius + d, edges[0].Curve.Center)))
                return self._grown[d]
            try:
                faces = self.face.makeOffset2D(d, join=0).Faces
            except Exception as exc:
                raise CaseError(f"Could not offset the outline by {d:.2f} mm.") from exc
            need(
                len(faces) == 1 and len(faces[0].Wires) == 1,
                f"A gap in the outline is too narrow: the case walls need {2 * d:.1f} mm between facing sides.",
            )
            self._grown[d] = self._rounded(faces[0], d) if self.rounding and d > 0 else faces[0]
        return self._grown[d]

    @property
    def corners(self):
        """The Corners that a Rounding is for."""
        if self._corners is None:
            self._corners = self._find_corners()
        return self._corners

    def _find_corners(self):
        wall = self.rounding.wall
        sides = [(*_ends(e), e.Curve.TypeId == "Part::GeomLine") for e in self.face.OuterWire.OrderedEdges]
        if sum(a.x * b.y - b.x * a.y for a, b, _line in sides) < 0:
            sides = [(b, a, line) for a, b, line in reversed(sides)]  # counter-clockwise
        found = []
        for (a, b, one), (c, d, two) in zip(sides, sides[1:] + sides[:1]):
            u, v = (b - a).normalize(), (d - c).normalize()
            turn = math.atan2(u.cross(v).z, u.dot(v))
            if not (one and two) or not 0.01 < turn < 3.1:
                continue
            cos, tan = math.cos(turn / 2), math.tan(turn / 2)
            # The corner must stay thick enough, and leave something of the straight sides.
            thick = wall * (1 / cos - THINNEST_CORNER) / (1 / cos - 1)
            long = wall + 0.45 * min((b - a).Length, (d - c).Length) / tan
            found.append(Corner(b, (u - v).normalize(), turn / 2, min(thick, long)))
        return found

    def corner_arc(self, point, d):
        """(centre, radius) of the round corner this far outside the outline, for the point of a corner in it."""
        corner = next((q for q in self.corners if q.point.isEqual(point, 1e-3)), None) if self.rounding else None
        return corner.arc(d, self.rounding.at(d, corner.limit)) if corner else (point, d)

    def _rounded(self, face, d):
        """The grown face with other radii at the corners."""
        edges = face.OuterWire.OrderedEdges
        ends, arcs = [_ends(e) for e in edges], {}
        for i, edge in enumerate(edges):
            if edge.Curve.TypeId != "Part::GeomCircle" or abs(edge.Curve.Radius - d) > 1e-6:
                continue
            corner = next((q for q in self.corners if q.point.isEqual(edge.Curve.Center, 1e-4)), None)
            if corner:
                centre, radius = corner.arc(d, max(0.0, self.rounding.at(d, corner.limit)))
                away = [(q - edge.Curve.Center).normalize() for q in ends[i]]
                first, last = (centre + way * radius for way in away)
                arcs[i] = first, centre + corner.bisector * radius, last, radius
        # Far outside, the arcs of two corners may meet, with no straight side between them.
        lines = [e.Curve.TypeId == "Part::GeomLine" for e in edges]
        arcs = {i: arc for i, arc in arcs.items() if lines[i - 1] and lines[(i + 1) % len(edges)]}
        if not arcs:
            return face
        for i, (first, _middle, last, _radius) in arcs.items():
            ends[i - 1][1], ends[(i + 1) % len(edges)][0] = first, last
        made = []
        for i, edge in enumerate(edges):
            if i in arcs:
                first, middle, last, radius = arcs[i]
                if radius > 1e-3:
                    made.append(Part.Arc(first, middle, last).toShape())
            elif edge.Curve.TypeId == "Part::GeomLine":
                made.append(Part.makeLine(*ends[i]))
            else:
                made.append(edge)
        return outline_face(Part.Wire(Part.sortEdges(made, 1e-4)[0]))

    def rounding_note(self):
        """What to tell if the corners cannot be as round as asked for, or None."""
        if not self.rounding:
            return None
        if not self.corners:
            return "The corner radius has no effect, as this outline has no sharp corners between straight sides."
        least = min(q.limit for q in self.corners)
        if self.rounding.radius <= least + 1e-6:
            return None
        return (
            f"The corner radius is limited to {math.floor(10 * least + 1e-6) / 10:.1f} mm, or the walls would be too thin at the corners. "
            "Thicker side walls allow more."
        )

    def sharpened(self, least):
        """With sharp corners instead of round ones between straight sides that have a smaller radius than this."""
        edges = self.face.OuterWire.OrderedEdges
        ends, gone = [_ends(e) for e in edges], set()
        for i, edge in enumerate(edges):
            before, after = i - 1, (i + 1) % len(edges)
            if edge.Curve.TypeId != "Part::GeomCircle" or edge.Curve.Radius >= least:
                continue
            if any(edges[k].Curve.TypeId != "Part::GeomLine" for k in (before, after)):
                continue
            (a, b), (c, d) = ends[before], ends[after]
            u, v = (b - a).normalize(), (d - c).normalize()
            turn = u.cross(v).z
            if abs(turn) < 1e-3:
                continue
            point = b + u * ((c - b).cross(v).z / turn)
            if self.face.isInside(point, 1e-6, True):
                continue  # a hollow corner
            ends[before][1] = ends[after][0] = point
            gone.add(i)
        if not gone:
            return self
        made = [Part.makeLine(*ends[i]) if e.Curve.TypeId == "Part::GeomLine" else e for i, e in enumerate(edges) if i not in gone]
        return Outline(Part.Wire(Part.sortEdges(made, 1e-4)[0]))

    @property
    def curved(self):
        return any(e.Curve.TypeId != "Part::GeomLine" for e in self.face.OuterWire.Edges)

    def lines(self):
        """[(start, end)] of the straight sides, counter-clockwise."""
        sides = [(*_ends(e), e.Curve.TypeId == "Part::GeomLine") for e in self.face.OuterWire.OrderedEdges]
        if sum(a.x * b.y - b.x * a.y for a, b, _line in sides) < 0:
            sides = [(b, a, line) for a, b, line in reversed(sides)]
        return [(a, b) for a, b, line in sides if line]

    @property
    def rect(self):
        """The Rect that this is, or None."""
        box = rect_around(self.face)
        return box if abs(box.wide * box.high - self.face.Area) < 1e-4 else None

    @property
    def bounds(self):
        return rect_around(self.face)

    def turned(self, placement):
        """Turned about Z."""
        rect = self.rect
        turned = self.face.transformed(placement.toMatrix(), True)
        if rect:  # exactly upright again, if it was turned that way
            box = rect_around(turned)
            if abs(box.wide * box.high - self.face.Area) < 1e-4:
                return box.outline(self.rounding)
        return Outline(None, turned, self.rounding)  # its edges are as clean as before

    def flat(self, back):
        """(first, last x) of the longest straight stretch at the front (-Y) or back end, or None."""
        box = self.bounds
        level = box.y1 if back else box.y0
        found = [
            (e.BoundBox.XMin, e.BoundBox.XMax) for e in self.face.OuterWire.Edges
            if e.Curve.TypeId == "Part::GeomLine" and max(abs(v.Y - level) for v in e.Vertexes) < 0.01
        ]
        joined = []
        for a, b in sorted(found):
            if joined and a - joined[-1][1] < 0.01:
                joined[-1] = joined[-1][0], b
            else:
                joined.append((a, b))
        return max(joined, key=lambda q: round(q[1] - q[0], 2), default=None)

    def stretched(self, front=0.0, back=0.0):
        """Longer by this at the front (-Y) and back, around at least the same area."""
        if front <= 0 and back <= 0:
            return self
        if self.rect:
            return self.rect.grown(front=max(front, 0), back=max(back, 0)).outline(self.rounding)
        face = self.face
        for by, sign in ((front, -1), (back, 1)):
            if by > 0:
                level = stretching_line(profile(face), sign)
                need(level is not None, "This outline is too jagged to make room at that side; choose another side or closure.")
                face = _stretched_at(face, level, sign * by)
        return Outline(face.OuterWire, rounding=self.rounding)

    def squared(self, more=0.0):
        """(the Outline with its back end filled up to a rectangle of the full width, and longer by this;
        where the rectangle starts)"""
        box, start = self.bounds, square_from(profile(self.face))
        if self.rect:
            return box.grown(back=more).outline(self.rounding), start
        end = Part.Face(Rect(box.x0, box.x1, start, box.y1 + more).wire())
        rest = self.face.common(_half(box, start, -1))
        return Outline(_joined([*rest.Faces, end]).OuterWire, rounding=self.rounding), start

    def prism(self, d, z0, z1):
        face = self.at(d).copy()
        face.translate(V(0, 0, z0))
        return face.extrude(V(0, 0, z1 - z0))

    def beveled(self, d, z0, z1, bevel, top):
        """prism() with a 45 degree bevel around its top or bottom edge."""
        if self.rounding and self.rounding.radius > 0 and any(self.rounding.at(d, q.limit) < bevel + 0.05 for q in self.corners):
            # A bevel would use up corners that are this small, so it is made on sharp ones.
            sharp = Outline(None, self.face, Rounding(0.0, d))
            return sharp.beveled(d, z0, z1, bevel, top).common(self.prism(d, z0, z1)).Solids[0]
        solid = self.prism(d, z0, z1)
        z = z1 if top else z0
        rim = [e for e in solid.Edges if abs(e.BoundBox.ZMin - z) + abs(e.BoundBox.ZMax - z) < 1e-4]
        whole, middle, narrow = (self.at(d - bevel * share).Area for share in (0, 0.5, 1))
        expected = whole * (z1 - z0 - bevel) + bevel * (whole + 4 * middle + narrow) / 6
        try:
            result = solid.makeChamfer(bevel, rim)
            if result.isValid() and abs(result.Volume - expected) < 0.01 * whole * bevel:
                return result.Solids[0]
        except Exception:
            pass
        return self._stepped(d, z0, z1, bevel, top)

    def _stepped(self, d, z0, z1, bevel, top):
        """beveled() as a fine staircase, which is what a sliced slope is anyway."""
        count = max(4, math.ceil(bevel / 0.1))
        step = bevel / count
        steps = []
        for i in range(count):
            low = z1 - bevel + i * step if top else z0 + bevel - (i + 1) * step
            steps.append(self.prism(d - (i + 1) * step, low, low + step))
        rest = self.prism(d, z0, z1 - bevel) if top else self.prism(d, z0 + bevel, z1)
        return rest.fuse(steps)

    def wedges(self, blanks, d, depth, z):
        """Cut box blanks down to a triangular section following the outline.

        The apex is at d - depth at height z, with 45 degree flanks.  Working on
        short blanks instead of a full ring keeps this quick on curvy outlines.
        """
        below = self.beveled(d, z - depth - 2, z, depth, top=True)
        above = self.beveled(d, z, z + depth + 2, depth, top=False)
        # One at a time: together, the two large tools would be intersected as well.
        return Part.makeCompound(blanks).cut(below).cut(above).Solids


@dataclass
class Rect:
    """An upright rectangle."""

    x0: float
    x1: float
    y0: float
    y1: float

    @property
    def wide(self):
        return self.x1 - self.x0

    @property
    def high(self):
        return self.y1 - self.y0

    @property
    def centre(self):
        return V((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def around(self, by):
        """Grown by the same on all sides."""
        return self.grown(by, by, by, by)

    def grown(self, left=0.0, right=0.0, front=0.0, back=0.0):
        return Rect(self.x0 - left, self.x1 + right, self.y0 - front, self.y1 + back)

    def turned(self, placement):
        a, b = placement.multVec(V(self.x0, self.y0)), placement.multVec(V(self.x1, self.y1))
        return Rect(min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y))

    def at_least(self, wide=0.0, high=0.0):
        return Rect(*_stretched(self.x0, self.x1, wide), *_stretched(self.y0, self.y1, high))

    def wire(self):
        return polygon([V(self.x0, self.y0), V(self.x1, self.y0), V(self.x1, self.y1), V(self.x0, self.y1)])

    def outline(self, rounding=None):
        return Outline(self.wire(), rounding=rounding)


def rect_around(shape):
    box = shape.BoundBox
    return Rect(box.XMin, box.XMax, box.YMin, box.YMax)


# --------------------------------------------------------------------------
# Making one longer, and moving out of it
# --------------------------------------------------------------------------


def profile(face):
    """Points all around, close enough together to tell what is in the way of what."""
    points = []
    for edge in face.OuterWire.OrderedEdges:
        along = [(v.x, v.y) for v in edge.discretize(Number=2 if edge.Curve.TypeId == "Part::GeomLine" else 25)]
        points.append(along if edge.Orientation == "Forward" else along[::-1])
    return np.array([p for along in points for p in along[:-1]])


def is_open(points, level, sign=1):
    """Whether everything in front of a level (sign 1) can move straight back to it without leaving the
    outline, or from behind it forward (sign -1)."""
    x, y = points[:, 0], sign * points[:, 1]
    after_x, after_y = np.roll(x, -1), np.roll(y, -1)
    low, high = x.min(), x.max()
    for column in np.append(np.linspace(low, high, 101)[1:-1] + 1e-4, [v + s for v in np.unique(np.round(x, 4)) for s in (-1e-3, 1e-3)]):
        hit = (x > column) != (after_x > column)
        if hit.any():
            at = y[hit] + (after_y[hit] - y[hit]) * (column - x[hit]) / (after_x[hit] - x[hit])
            if (at < sign * level - 1e-3).sum() > 1:
                return False
    return True


def stretching_line(points, sign):
    """A y at which the outline can be cut to pull its front (sign -1) or back away, or None."""
    low, high = points[:, 1].min(), points[:, 1].max()
    shares = sorted(np.arange(1, 40) / 40, key=lambda share: abs(share - 0.5))
    levels = [low + (high - low) * share for share in shares]
    clear = [level for level in levels if np.abs(points[:, 1] - level).min() > 0.05]  # of corners
    return next((float(level) for level in clear or levels if is_open(points, level, -sign)), None)


def square_from(points):
    """The y from which the outline has its full width, but for its corners at the back."""
    x, y = points.T
    full = max(y[x < x.min() + 1e-3].min(), y[x > x.max() - 1e-3].min())
    return float(max(y.min(), min(full, y.max() - LEAST_STRAIGHT)))


LEAST_STRAIGHT = 6.0  # of the sides, for a drawer or sliding lid


def _half(box, level, sign):
    """A face that covers what is in front of a level (sign -1), or behind it."""
    y0, y1 = (box.y0 - 1, level) if sign < 0 else (level, box.y1 + 1)
    return Part.Face(Rect(box.x0 - 1, box.x1 + 1, y0, y1).wire())


def _joined(faces):
    """One face from several that touch.  Only the faces of solids are merged, so this makes some."""
    plates = [face.extrude(UP) for face in faces]
    solid = plates[0].fuse(plates[1:]).removeSplitter() if plates[1:] else plates[0]
    level = [f for f in solid.Faces if f.BoundBox.ZMax < 1e-6]
    need(len(level) == 1, "This outline is too jagged for that closure.")
    return level[0]


def _stretched_at(face, level, by):
    """Cut along a level, and the part on one side moved; what is between is filled."""
    box = rect_around(face)
    away, stays = (face.common(_half(box, level, sign)) for sign in ((-1, 1) if by < 0 else (1, -1)))
    away.translate(V(0, by, 0))
    pieces = [*away.Faces, *stays.Faces]
    for edge in stays.Edges:
        b = edge.BoundBox
        if max(abs(b.YMin - level), abs(b.YMax - level)) < 1e-6 and b.XLength > 1e-6:
            pieces.append(Part.Face(Rect(b.XMin, b.XMax, min(level, level + by), max(level, level + by)).wire()))
    return _joined(pieces)


def _stretched(low, high, wanted):
    """Extend a range to a wanted size, centred on zero as far as possible."""
    if high - low >= wanted - 1e-9:
        return low, high
    start = min(low, -wanted / 2)
    if start + wanted < high:
        start = high - wanted
    return start, start + wanted


# --------------------------------------------------------------------------
# Places along an outline
# --------------------------------------------------------------------------


def outward(tangent):
    """To the right of the direction of travel, which is counter-clockwise."""
    return np.array((tangent[1], -tangent[0]))


class Sampled:
    """Evenly spaced points on an outline, to look for places flat enough for a tab."""

    def __init__(self, face):
        wire = face.OuterWire
        self.length = wire.Length
        self.count = int(min(2000, max(400, self.length / 0.4)))
        points = np.array([(p.x, p.y) for p in wire.discretize(Number=self.count + 1)][:-1])
        following = np.roll(points, -1, axis=0)
        if np.sum(points[:, 0] * following[:, 1] - following[:, 0] * points[:, 1]) < 0:
            points = points[::-1].copy()  # counter-clockwise
        self.points = points
        self.step = self.length / self.count

    def _reach(self, window):
        """Samples to each side of the middle of a window."""
        return max(1, int(round(window / 2 / self.step)))

    def frame(self, i, window):
        """(origin, tangent, sag) of the stretch of wall centred on sample i."""
        reach = self._reach(window)
        points = self.points[np.arange(i - reach, i + reach + 1) % self.count]
        chord = points[-1] - points[0]
        size = np.hypot(*chord)
        if size < 1e-6:
            return None
        tangent = chord / size
        out = outward(tangent)
        middle = (points[0] + points[-1]) / 2
        offsets = (points - middle) @ out
        return middle + out * offsets.max(), tangent, float(offsets.max() - offsets.min())

    def sags(self, window):
        """The sag of frame() for every sample at once."""
        reach = self._reach(window)
        around = (np.arange(self.count)[:, None] + np.arange(-reach, reach + 1)) % self.count
        points = self.points[around]
        chord = points[:, -1] - points[:, 0]
        size = np.maximum(np.hypot(chord[:, 0], chord[:, 1]), 1e-9)
        out = np.stack((chord[:, 1], -chord[:, 0]), axis=1) / size[:, None]
        offsets = np.einsum("ijk,ik->ij", points - points[:, :1], out)
        return offsets.max(axis=1) - offsets.min(axis=1)

    def blocked(self, origin, tangent, x0, x1, reach):
        """Does other wall stand in the way of x0..x1 along, 0..reach outward?"""
        relative = self.points - origin
        x, y = relative @ tangent, relative @ outward(tangent)
        return bool(np.any((x > x0) & (x < x1) & (y > 0.05) & (y < reach)))

    def encloses(self, points):
        """Which points are inside the outline."""
        a = self.points
        b = np.roll(a, -1, axis=0)
        inside = np.zeros(len(points), bool)
        for (x0, y0), (x1, y1) in zip(a, b):
            if y0 != y1:
                crosses = (points[:, 1] < y0) != (points[:, 1] < y1)
                inside ^= crosses & (points[:, 0] < x0 + (points[:, 1] - y0) * (x1 - x0) / (y1 - y0))
        return inside

    def clear_of(self, middles, angle, size):
        """For which of these places of its middle a turned Rect of this size does not touch the outline."""
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        turn = np.array(((cos, -sin), (sin, cos)))  # to the frame of the Rect, for rows
        edge, seen = self.points @ turn, middles @ turn
        good = np.ones(len(middles), bool)
        for k in range(0, len(middles), 4000):
            some = seen[k : k + 4000]
            near = (np.abs(some[:, None, 0] - edge[None, :, 0]) < size.wide / 2) & (np.abs(some[:, None, 1] - edge[None, :, 1]) < size.high / 2)
            good[k : k + 4000] = ~near.any(axis=1)
        return good

    def farthest(self, normal):
        """How far the outline reaches in this direction."""
        return (self.points @ normal).max()

    def tab(self, i, window, width):
        origin, tangent, sag = self.frame(i, window)
        turn = App.Rotation(UP, math.degrees(math.atan2(tangent[1], tangent[0])))
        return Tab(App.Placement(V(origin[0], origin[1], 0), turn), width, sag)

    def spread(self, good, count, width, pitch):
        """Up to count sample indices, evenly spread over the usable ones, at least pitch apart."""
        good = np.asarray(good)
        if not len(good):
            return []
        # Start after the largest gap, so that a stretch across the seam stays in one piece.
        gaps = np.diff(np.append(good, good[0] + self.count))
        first = (int(np.argmax(gaps)) + 1) % len(good)
        order = np.concatenate((good[first:], good[:first] + self.count))
        start, end = order[0] * self.step, order[-1] * self.step
        usable = end - start + width

        def far_enough(picks):
            following = picks[1:] + [picks[0] + self.count]
            return len(picks) == 1 or all((b - a) * self.step >= pitch for a, b in zip(picks, following))

        for k in range(count, 0, -1):
            even = [start - width / 2 + usable * (j + 0.5) / k for j in range(k)]
            # If evenly spread ones are too close together, move them out to the ends.
            apart = [start + (end - start) * j / (k - 1) for j in range(k)] if k > 1 else even
            for wanted in (even, apart):
                picks = [int(order[np.argmin(np.abs(order * self.step - x))]) for x in wanted]
                if far_enough(picks):
                    return [i % self.count for i in picks]
        return []


def place_tabs(face, width, spacing, max_sag, margin, reach, slide, count=0, min_width=5.0):
    """Spread tabs over the straight-enough parts of the outline: (tabs, whether they are all around).

    count: at most this many instead, as evenly as possible; zero to go by the spacing
    margin: free wall wanted either side of a tab.  slide: extra free length on
    the +X side, for clips.  Narrower tabs are tried where the full width does
    not fit; clips all share one width.
    """
    sampled = Sampled(face)
    length = sampled.length
    widths = list(dict.fromkeys(w for w in (max(min_width, width * share) for share in (1, 0.8, 0.6, 0.45)) if w <= width)) or [width]
    chosen = []  # (position, Tab)

    def clear(position, others, distance):
        return all(min((position - o) % length, (o - position) % length) >= distance for o, _tab in others)

    def balanced():
        return _balanced([position for position, _tab in chosen], length)

    for w in widths:
        window = w + 2 * margin
        if window >= length / 2:
            continue
        slide_length = w * 1.05 if slide else 0
        pitch = window + 2 + slide_length
        good = [False] * sampled.count
        for i in np.flatnonzero(sampled.sags(window) <= max_sag):
            frame = sampled.frame(i, window)
            good[i] = frame is not None and not sampled.blocked(*frame[:2], -window / 2, window / 2 + slide_length, reach)
        if count:
            picks = sampled.spread(np.flatnonzero(good), count, w, pitch)
            if len(picks) > len(chosen):
                chosen = [(i * sampled.step, sampled.tab(i, window, w)) for i in picks]
            if len(picks) == count:
                break
            continue
        found = []
        for centre in _centres(good, sampled, w, spacing, pitch):
            # Tabs from an earlier, wider pass already serve their neighbourhood.
            if clear(centre, chosen, max(pitch, 0.6 * spacing)) and clear(centre, found, pitch):
                found.append((centre, sampled.tab(int(round(centre / sampled.step)) % sampled.count, window, w)))
        chosen += found
        if slide:
            if balanced():
                break
            if w != widths[-1]:
                chosen = []
    chosen.sort(key=lambda item: item[0])
    return [tab for _position, tab in chosen], balanced()


def _centres(good, sampled, width, spacing, pitch):
    """Positions for tabs, spread evenly over each stretch of good samples."""
    if all(good):
        count = int(min(max(3, round(sampled.length / spacing)), sampled.length // pitch))
        return [sampled.length * k / count for k in range(count)]
    centres, run = [], []
    start = good.index(False)
    for k in range(start, start + sampled.count + 1):
        if good[k % sampled.count] and k < start + sampled.count:
            run.append(k)
        elif run:
            a, b = run[0] * sampled.step, run[-1] * sampled.step
            usable = b - a + width
            count = max(1, min(round(usable / spacing), int((b - a) // pitch) + 1))
            centres += [min(max(a - width / 2 + usable * (j + 0.5) / count, a), b) for j in range(count)]
            run = []
    return centres


def _balanced(positions, length):
    if len(positions) < 2:
        return False
    positions = sorted(positions)
    gaps = [b - a for a, b in zip(positions, positions[1:])] + [positions[0] + length - positions[-1]]
    return max(gaps) <= 0.62 * length
