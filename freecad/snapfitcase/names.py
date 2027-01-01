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

from collections import defaultdict

import FreeCAD as App

from .geometry.basics.solids import UP, V
from .geometry.contents.boards import SIDES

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


def _steady(value, digits=2):
    """Rounded, in a way that tiny errors do not change: sizes such as 28.625 are not halfway between two results."""
    return round(value + 0.137 * 10**-digits, digits)


def _spot(point):
    return tuple(_steady(v) for v in point)


def _order(faces):
    """By position."""
    return sorted(faces, key=lambda f: (_spot(f.at), _steady(f.area)))


def largest_first(faces):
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
    return sorted(groups, key=lambda g: (-_steady(sum(f.area for f in g), 1), _steady(g[0].offset)))


def at(level):
    """A test for heights."""
    return lambda z: abs(z - level) < NEAR


class Names:
    def __init__(self, shape):
        self.shape = shape
        self.faces = [Face(i, f) for i, f in enumerate(shape.Faces, 1)]
        self.names = {}  # index: name
        self.also = {}  # another name: name, for what is in one plane with something else

    def free(self, test):
        return [f for f in self.faces if f.index not in self.names and test(f)]

    def give(self, name, faces):
        self._number(name, largest_first(faces) if faces else [])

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
        for other, name in self.also.items():
            if name in result:
                put(other, result[name])
        touching = {"Edge": defaultdict(set), "Vertex": defaultdict(set)}
        for i, face in enumerate(self.shape.Faces, 1):
            for kind, parts in (("Edge", face.Edges), ("Vertex", face.Vertexes)):
                for q in parts:
                    touching[kind][q.hashCode()].add(self.names[i])
        for kind, parts, letter in (("Edge", self.shape.Edges, "E"), ("Vertex", self.shape.Vertexes, "V")):
            groups = defaultdict(list)
            for i, q in enumerate(parts, 1):
                at = q.Point if kind == "Vertex" else q.CenterOfMass
                groups["__".join([letter] + sorted(touching[kind][q.hashCode()]))].append((_spot(at), i))
            for name, found in groups.items():
                for k, (_at, i) in enumerate(sorted(found)):
                    put(name if k == 0 else f"{name}__{k + 1}", f"{kind}{i}")
        return result
