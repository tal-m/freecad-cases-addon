# SPDX-License-Identifier: MIT
"""The smallest convex shell that can be slid over something from above.

A half-space is (angle, slope, offset): the points where  x cos(angle) + y sin(angle) + slope * z <= offset.
Slope 0 is an upright wall.  Angles are in degrees.  No slope is over 1 (45 degrees), so that the shell can
be printed standing on its top.
"""

import math

import numpy as np

import Part

from ..basics.mesh import crossings, triangles
from ..basics.solids import V, need, round_up, z_prism

SIMPLER = 0.1  # how far corners may move out, to replace many small sides by fewer
SLOPES = (1.0, 0.5, 0.25)  # of shoulders
WORTH = 1.0  # a shoulder is added if it comes this much closer
LEAST_TOP = 5.0  # radius that shoulders leave flat at the top, to print on
ROUNDING = 30.0  # largest angle between sides of a rounded corner
FAR = 1e4
SAME = 1e-6
NEAR = 1e-4  # corners this close are one
FAILED = "Could not build a shell around this entity."


def direction(angle):
    a = math.radians(angle)
    return np.array([math.cos(a), math.sin(a)])


class Mesh:
    """Triangles of a shape, to look up outlines quickly."""

    def __init__(self, shape):
        self.triangles = triangles(shape)
        need(len(self.triangles), "The entity has no faces.")
        self.low, self.high = self.triangles[..., 2].min(), self.triangles[..., 2].max()

    def _crossing(self, z):
        """Where edges go through a level: (n, 2, 3), two points for each triangle that does."""
        return np.stack(crossings(self.triangles, 2, z), axis=1)

    def above(self, z):
        """Points whose convex hull is that of everything above a level."""
        points = self.triangles.reshape(-1, 3)
        return np.concatenate([points[points[:, 2] >= z], self._crossing(z).reshape(-1, 3)])

    def slice(self, z):
        """The outline at a level, as line segments (n, 2, 2)."""
        return self._crossing(z)[..., :2]


def ray_hits(segments, start, along):
    """Distances from a point at which a ray meets segments, in order."""
    if not len(segments):
        return np.empty(0)
    across = np.array([-along[1], along[0]])
    a, b = segments[:, 0] - start, segments[:, 1] - start
    ya, yb = a @ across, b @ across
    hit = (ya > 0) != (yb > 0)
    a, b, ya, yb = a[hit], b[hit], ya[hit], yb[hit]
    xa, xb = a @ along, b @ along
    return np.sort(xa + (xb - xa) * ya / (ya - yb))


# --------------------------------------------------------------------------
# Polygons
# --------------------------------------------------------------------------


def convex(points):
    """The corners of the convex hull of 2D points, counterclockwise."""
    points = [tuple(p) for p in np.unique(np.round(points, 4), axis=0)]  # sorted

    def chain(points):
        line = []
        for p in points:
            while len(line) > 1 and _turn(line[-2], line[-1], p) <= 1e-9:
                line.pop()
            line.append(p)
        return line[:-1]

    return np.array(chain(points) + chain(points[::-1]))


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def clipped(polygon, normal, offset):
    """What a half-plane or half-space leaves of a convex polygon, given as an array of points."""
    if not len(polygon):
        return polygon
    sides = polygon @ normal - offset
    if sides.max() <= SAME:
        return polygon
    result = []
    for i, (p, d) in enumerate(zip(polygon, sides)):
        q, e = polygon[i - 1], sides[i - 1]
        if (d > SAME and e < -SAME) or (d < -SAME and e > SAME):
            result.append(q + (p - q) * (e / (e - d)))
        if d <= SAME:
            result.append(p)
    return np.array(result)


def sides(polygon):
    """[(angle, offset)] of the half-planes that a convex polygon is the inside of."""
    return [(a, (polygon @ direction(a)).max()) for a in side_angles(polygon)]


def around(sides):
    """The convex polygon with these sides, [(angle, offset)]."""
    polygon = np.array([(-FAR, -FAR), (FAR, -FAR), (FAR, FAR), (-FAR, FAR)])
    for angle, offset in sides:
        polygon = clipped(polygon, direction(angle), offset)
    return polygon


def side_angles(polygon):
    """Directions of the sides of a polygon around `polygon`, with fewer of them where it is round."""
    after = np.roll(polygon, -1, axis=0)
    edges = after - polygon
    angles = np.round(np.degrees(np.arctan2(-edges[:, 0], edges[:, 1])), 2) % 360
    sides = sorted({round(a, 2): None for a in angles})
    support = {a: (polygon @ direction(a)).max() for a in sides}

    def cost(i):
        """How far the corner that is there without this side is from the polygon."""
        a, b = sides[i - 1], sides[(i + 1) % len(sides)]
        if (b - a) % 360 > 60:
            return math.inf
        corner = np.linalg.solve(np.array([direction(a), direction(b)]), [support[a], support[b]])
        share = np.clip(((corner - polygon) * edges).sum(1) / (edges**2).sum(1), 0, 1)
        return np.linalg.norm(polygon + edges * share[:, None] - corner, axis=1).min()

    costs = [cost(i) for i in range(len(sides))]
    while len(sides) > 4 and min(costs) < SIMPLER:
        i = costs.index(min(costs))
        del sides[i], costs[i]
        for k in (i - 1, i % len(sides)):
            costs[k] = cost(k % len(sides))
    return sides


def enclosing_circle(polygon):
    """(centre, radius) of a circle around a polygon, the smallest to within a hair."""
    centre = polygon.mean(0)
    for i in range(1, 2000):
        away = polygon - centre
        centre = centre + away[np.linalg.norm(away, axis=1).argmax()] / (i + 1)
    return centre, np.linalg.norm(polygon - centre, axis=1).max()


# --------------------------------------------------------------------------
# Solids
# --------------------------------------------------------------------------


def polyhedron(half_spaces, low, high):
    """The solid between two levels that is inside all of the half-spaces."""
    if not any(slope for _angle, slope, _offset in half_spaces):
        ring = around([(angle, offset) for angle, _slope, offset in half_spaces])
        ring = [tuple(p) for p, q in zip(ring, np.roll(ring, 1, axis=0)) if np.abs(p - q).max() > NEAR]
        need(len(ring) > 2 and high > low, FAILED)
        return z_prism(ring, low, high)
    planes = [((0.0, 0.0, 1.0), high), ((0.0, 0.0, -1.0), -low)]
    for angle, slope, offset in half_spaces:
        size = math.hypot(1, slope)
        planes.append(((*(direction(angle) / size), slope / size), offset / size))
    planes = [(np.array(n), d) for n, d in planes]
    corners, faces = [], []
    for i, (n, d) in enumerate(planes):
        x = np.cross(n, (1.0, 0, 0) if abs(n[0]) < 0.6 else (0, 1.0, 0))
        x /= np.linalg.norm(x)
        y = np.cross(n, x)
        face = np.array([n * d + FAR * (x * a + y * b) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        for k, (m, e) in enumerate(planes):
            if k != i:
                face = clipped(face, m, e)
        ring = []
        for p in face:
            at = _corner(corners, p)
            if at not in ring:
                ring.append(at)
        if len(ring) > 2:
            faces.append(ring)
    corners = [V(*p) for p in corners]
    shell = Part.makeShell([Part.Face(Part.makePolygon([corners[i] for i in (*ring, ring[0])])) for ring in faces])
    shell.sewShape()
    solid = Part.makeSolid(shell)
    if solid.Volume < 0:
        solid.reverse()
    need(solid.isValid() and solid.Volume > 0, FAILED)
    return solid


def _corner(corners, p):
    """The index of a point; adds it if it is not known yet."""
    if corners:
        away = np.abs(np.array(corners) - p).max(1)
        if away.min() < NEAR:
            return int(away.argmin())
    corners.append(p)
    return len(corners) - 1


class Hull:
    """The shell around points; `d` is a distance outward from it.  Its top does not move out."""

    def __init__(self, points):
        self.top = round_up(points[:, 2].max(), 100)
        flat, z = points[:, :2], points[:, 2]
        outline = convex(flat)
        area = abs(sum(_turn((0, 0), a, b) for a, b in zip(outline, np.roll(outline, -1, axis=0)))) / 2
        need(len(outline) > 2 and area > 1, "What the cover goes over is too thin, seen in its direction.")
        crown = flat[z > self.top - 0.02].mean(0)
        self.angles = side_angles(outline)
        self.half_spaces = []
        for angle in self.angles:
            out = direction(angle)
            reach = flat @ out
            wall = round_up(reach.max(), 100)
            self.half_spaces.append((angle, 0.0, wall))
            profile = np.array([(wall, -FAR), (wall, self.top), (-FAR, self.top), (-FAR, -FAR)])
            for slope in SLOPES:
                offset = round_up(max((reach + slope * z).max(), crown @ out + LEAST_TOP + slope * self.top), 100)
                normal = np.array([1.0, slope])
                if ((profile @ normal).max() - offset) / math.hypot(1, slope) > WORTH:
                    profile = clipped(profile, normal, offset)
                    self.half_spaces.append((angle, slope, offset))

    def grown(self, d):
        return [(angle, slope, offset + d * math.hypot(1, slope)) for angle, slope, offset in self.half_spaces]

    def solid(self, d, low):
        return polyhedron(self.grown(d), low, self.top)

    def section(self, d, z):
        """The polygon at a level."""
        return around([(angle, offset - slope * z) for angle, slope, offset in self.grown(d)])

    def recess(self, angle, z):
        """How far a side is behind its lowest part at a level."""
        levels = {slope: offset for a, slope, offset in self.half_spaces if a == angle}
        return levels[0.0] - min(offset - slope * z for slope, offset in levels.items())

    def shoulder(self, angle):
        """Where a side starts to slope at 45 degrees."""
        levels = {slope: offset for a, slope, offset in self.half_spaces if a == angle}
        flat = levels.pop(1.0, None)
        return self.top if flat is None else max((flat - offset) / (1 - slope) for slope, offset in levels.items())

    def outside(self, d, thickness, low):
        """Half-spaces of the outside of a shell whose inside is at d, with corners rounded a little."""
        section = self.section(d, low)
        extra = []
        for a, b in zip(self.angles, self.angles[1:] + [self.angles[0] + 360]):
            count = math.ceil((b - a) / ROUNDING - 1e-6)
            extra += [(a + (b - a) * i / count) % 360 for i in range(1, count)]
        return self.grown(d + thickness) + [(a, 0.0, (section @ direction(a)).max() + thickness) for a in extra]
