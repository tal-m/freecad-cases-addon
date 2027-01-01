# SPDX-License-Identifier: MIT
"""Reading the outline that a case is built around from a sketch, a face or edges."""

import hashlib
import re
from dataclasses import dataclass

import FreeCAD as App
import Part

from .geometry.basics.solids import UP, V, need
from .picking import element


@dataclass
class Source:
    frame: App.Placement  # of the plane; everything else is seen from there
    outer: Part.Wire
    inner: list  # wires inside it
    edges: list  # [(name, edge)]

    def move(self, placement):
        """Move all shapes, but not the frame."""
        for shape in (self.outer, *self.inner, *(edge for _name, edge in self.edges)):
            shape.Placement = placement * shape.Placement

    def crosses(self, frame):
        """Whether the planes are perpendicular."""
        return abs(self._slope(frame)) < 1e-6

    def parallel(self, frame):
        return abs(self._slope(frame)) >= 1 - 1e-7

    def _slope(self, frame):
        """Cosine of the angle between the planes."""
        return (frame.inverse() * self.frame).Rotation.multVec(UP).z

    def move_into(self, frame):
        """As seen in another frame, flat onto its plane."""
        change = frame.inverse() * self.frame
        text = "The outline and the board must be drawn on parallel planes, or on perpendicular ones for a board that stands upright."
        need(self.parallel(frame), text)
        change.Base.z = 0
        self.move(change)
        self.frame = frame

    def along_outer(self):
        """The edges of the outer wire."""
        middle = lambda edge: Part.Vertex(edge.valueAt((edge.FirstParameter + edge.LastParameter) / 2))
        return [(name, edge) for name, edge in self.edges if middle(edge).distToShape(self.outer)[0] < 1e-5]


def read(link, reverse):
    """The Source for a property with an object and its picked sub-elements."""
    need(link and link[0], "No source shape is set.")
    obj = link[0]
    is_sketch = obj.isDerivedFrom("Sketcher::SketchObject")
    subs = [] if is_sketch else [s for s in link[1] if s]  # a sketch is always used whole
    shape = in_place(obj)
    need(not shape.isNull(), f"{obj.Label} has no shape.")
    picked = [shape.getElement(element(s)) for s in subs] or [shape]
    faces = [f for s in picked for f in s.Faces]
    frame, wires = _from_face(faces) if faces else _from_edges([e for s in picked for e in s.Edges])
    if is_sketch:
        frame = obj.getGlobalPlacement()
    if reverse:
        frame = frame * App.Placement(V(), App.Rotation(V(1, 0, 0), 180))
    wires = _nested(wires)
    to_local = frame.inverse()
    for wire in wires:
        wire.Placement = to_local * wire.Placement
    return Source(frame, wires[0], wires[1:], named_edges(shape, to_local))


def in_place(obj):
    """The object's shape, where it is in the document."""
    shape = Part.getShape(obj).copy()
    placement = getattr(obj, "Placement", App.Placement())
    shape.Placement = obj.getGlobalPlacement() * placement.inverse() * shape.Placement
    return shape


def _plane_frame(position, normal):
    """A frame on the plane that does not wander when the outline changes."""
    n = V(normal).normalize()
    return App.Placement(n * position.dot(n), App.Rotation(UP, n))


def _from_face(faces):
    """(frame, wires)"""
    need(len(faces) == 1, "Select a single flat face, or a sketch.")
    face = faces[0]
    need(face.findPlane() is not None, "The selected face is not flat.")
    u0, u1, v0, v1 = face.ParameterRange
    return _plane_frame(face.CenterOfMass, face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)), face.Wires


def _from_edges(edges):
    """(frame, wires)"""
    need(edges, "The source has no edges.")
    plane = Part.makeCompound(edges).findPlane()
    need(plane is not None, "The source outline is not flat.")
    normal = V(plane.Axis)
    if max(tuple(normal), key=abs) < 0:
        normal = normal * -1
    return _plane_frame(plane.Position, normal), [Part.Wire(group) for group in Part.sortEdges(edges)]


def _nested(wires):
    """Copies, the outer one first."""
    need(all(wire.isClosed() for wire in wires), "The source outline is not closed.")
    wires = sorted((wire.copy() for wire in wires), key=lambda wire: Part.Face(wire).Area, reverse=True)
    outer = Part.Face(wires[0])
    for wire in wires[1:]:
        hole = Part.Face(wire)
        need(outer.common(hole).Area >= 0.999 * hole.Area, "The source has several separate outlines; use one.")
    return wires


def named_edges(shape, to_local):
    """[(name, edge in another frame)] for a shape's edges; sketch lines keep their own name."""
    result = []
    for i, edge in enumerate(shape.Edges, 1):
        name = shape.getElementMappedName(f"Edge{i}") or f"Edge{i}"
        short = re.match(r"^(\w+)(;SKT)?$", name)
        name = short.group(1) if short else "e" + hashlib.md5(name.encode()).hexdigest()[:8]
        edge = edge.copy()
        edge.Placement = to_local * edge.Placement
        result.append((name, edge))
    return result
