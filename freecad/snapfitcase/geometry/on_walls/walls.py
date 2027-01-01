# SPDX-License-Identifier: MIT
"""Walls of a case, and what stands on their insides.

Everything is in a frame on the wall whose z = 0 is the outside, and whose z grows into the case.  What is on
a side wall sticks out sideways when it is printed, so it needs a slope of 45 degrees below it.
"""

import Part

from ..basics.solids import FAR, UP, V, CaseError, cylinder, face_prism, need, polygon, prism, shifted, x_prism, y_prism

EPS = 0.01
BITE, PLAY, WIDTH = 0.6, 0.1, 8.0  # usual snaps for loose parts: how far they reach over them, room below the teeth, and their width
GUSSET = 1.0  # at the foot of a snap
WITHIN_AT = 0.2, 0.3, 0.4, 0.5, 0.6  # of the height of a base: where its walls are looked at
ROOT = 0.2  # how far what stands on a wall starts inside it


def thinnest(upright, nozzle, layer):
    """The least that may be left of a wall."""
    return max(2 * nozzle, 0.8) if upright else max(3 * layer, 0.6)


def arm_thickness(nozzle):
    """Of usual snaps."""
    return max(1.2, 2 * nozzle)


def root_of(wall):
    """Depth at which what stands on a wall this thick starts, a little inside it."""
    return max(0.1, wall - ROOT)


def is_solid(body, spot, least=0.98):
    """Whether there is plastic nearly everywhere in this spot, such as a piece of a wall."""
    return body.common(spot).Volume > least * spot.Volume


# --------------------------------------------------------------------------
# The wall
# --------------------------------------------------------------------------


NO_WALL = "The sketch is not on a wall of this part. Put it on one of the outside planes or faces."


def find_wall(shape, faces, text=NO_WALL, reach=40.0):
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
    need(found, text)
    found.sort()  # ribs behind some of the places do not count
    thick, near = found[(len(found) - 1) // 2]
    return near, thick


def outside(shape, up, inset=EPS):
    """All the room the part may use: the outline of its outer plate, from there on up."""
    box = shape.optimalBoundingBox(False)  # the quick one is too large around cones
    low = box.ZMin if up.z > 0 else box.ZMax
    outlines = [Part.Face(w) for w in shape.slice(UP, low + 0.3 * up.z)]
    need(outlines, "The outside plate of this part was not found.")
    face = max(outlines, key=lambda f: f.Area)
    if inset > EPS:
        face = grown(face, -inset)
    return shifted(face, 0, 0, (inset - 0.3) * up.z).extrude(up * FAR)


def is_within(shape, point):
    """Whether a point is, seen from above, inside the walls of a base, which may have a flange below and mounts above."""
    box = shape.BoundBox
    found = 0
    for share in WITHIN_AT:
        z = box.ZMin + share * box.ZLength
        faces = [Part.Face(wire) for wire in shape.slice(UP, z) if wire.isClosed()]
        found += any(face.isInside(V(point.x, point.y, z), 1e-6, True) for face in faces)
    return found > len(WITHIN_AT) / 2


def touch(a, b):
    return a.BoundBox.intersect(b.BoundBox) and a.common(b).Volume > 0.02


# --------------------------------------------------------------------------
# Solids from faces on it
# --------------------------------------------------------------------------


def grown(face, by, rounded=False):
    """A face without its holes, by so much wider all around, with sharp corners or round ones."""
    whole, join = Part.Face(face.OuterWire), 0 if rounded else 2
    if abs(by) < 1e-6:
        return whole
    result = whole.makeOffset2D(by, join, False, False, False).Faces[0]
    if (result.Area > whole.Area) != (by > 0):  # the outline runs the other way round
        result = whole.makeOffset2D(-by, join, False, False, False).Faces[0]
    return Part.Face(result.OuterWire)


def solid_between(face, z0, z1, by0=0.0, by1=0.0):
    """Between z0 and z1, wider by by0 and by1 there."""
    if abs(by0 - by1) < 1e-6:
        return face_prism(grown(face, by0), z0, z1)
    outlines = low, middle, high = [grown(face, by).OuterWire for by in (by0, (by0 + by1) / 2, by1)]
    a, m, b = (Part.Face(outline).Area for outline in outlines)
    volume = (z1 - z0) / 6 * (a + 4 * m + b)
    low, high = shifted(low, 0, 0, z0), shifted(high, 0, 0, z1)
    body = _facets(low, high) or Part.makeLoft([low, high], True, True)
    if not body.isValid() or abs(abs(body.Volume) - volume) > 0.02 * volume + 0.01:
        raise CaseError("This shape is too intricate to widen at 45 degrees. Use a simpler one, or an open style.")
    if body.Volume < 0:
        body.reverse()
    return body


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
    return Part.makeSolid(Part.makeShell([Part.Face(polygon(q)) for q in (*sides, ring, top)]))


# --------------------------------------------------------------------------
# What stands on it
# --------------------------------------------------------------------------


def standing_post(centre, radius, start, length, rising=None):
    """A round post on a wall that is this thick.  rising: the direction that is up when printed, for a side wall"""
    low, top = root_of(start), start + length
    post = cylinder(centre.x, centre.y, low, top, radius)
    if rising is None:
        return post
    down = V(-rising.x, -rising.y, 0).normalize()
    side = UP.cross(down)
    at = V(centre.x, centre.y, 0) - side * radius
    points = [at + UP * low, at + UP * top, at + UP * top + down * radius, at + UP * low + down * (radius + top - low)]
    return post.fuse(prism(points, side * (2 * radius)))


def with_slope(solid, x0, x1, y0, y1, start, end):
    """What a solid along Y keeps so that, with Y up, there is a slope below it.  It must reach down to y0 - (end - start)."""
    return solid.common(x_prism([(y1, start), (y1, end), (y0, end), (y0 - (end - start), start)], x0, x1))


def tooth_end(start, out):
    """Where a snap arm ends whose tooth begins at this depth and stands out so far."""
    return start + 2.5 * out + 0.4


def snap_arm(wall, start, out, thick, width, upright):
    """An arm on a wall, with a tooth, for something that is on its side towards -X; its inner side is at x = 0, its middle at y = 0.

    start: depth where the tooth begins; out: how far it stands out.  Both flanks slope, so it can be opened again.
    upright: on a side wall, with Y up; it bends along X, and the slope below it with it."""
    root, end = wall - min(ROOT, wall / 2), tooth_end(start, out)
    profile = [
        (0, root), (0, start), (-out, start + out), (-out, start + out + 0.4), (0, end),
        (thick, end), (thick, wall + GUSSET), (thick + GUSSET, wall), (thick + GUSSET, root),
    ]
    half = width / 2
    if not upright:
        return y_prism(profile, -half, half)
    arm = y_prism(profile, -half - (end - root), half)
    return with_slope(arm, -FAR, FAR, -half, half, root, end)
