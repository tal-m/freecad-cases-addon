# SPDX-License-Identifier: MIT
"""Cases that follow the outline of a board that is not a rectangle, and how such a board is turned upright."""

import math

import FreeCAD as App
import Part

from . import screw_posts
from .outline import Outline, outline_face, rect_around
from .solids import UP, V, CaseError

SAME = 1.005  # sizes this close are the same


def upright(wire):
    """The turn about Z that puts the smallest rectangle around a board upright, by as little as possible."""
    angles = {0.0}
    for edge in wire.Edges:
        if edge.Curve.TypeId in ("Part::GeomLine", "Part::GeomLineSegment"):
            a, b = (v.Point for v in (edge.Vertexes[0], edge.Vertexes[-1]))
            angle = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
            angles.add(round((angle + 45) % 90 - 45, 6))
    turns = [App.Placement(V(), App.Rotation(UP, -angle)) for angle in sorted(angles, key=abs)]

    def area(turn):
        box = rect_around(wire.transformed(turn.toMatrix(), True))
        return box.wide * box.high

    areas = [area(turn) for turn in turns]
    return next(turn for turn, size in zip(turns, areas) if size <= SAME * min(areas))


def shape_of(wire):
    """The Outline of a board, or None for an upright rectangle."""
    outline = Outline(wire)
    return None if outline.rect else outline


def around(outline, by, p, wanted=(0.0, 0.0)):
    """The Outline of a hollow with this much room around a board, or more for these outside dimensions."""
    hollow = _grown(outline, by, p.shell)
    skin = screw_posts.arrange(hollow, p.shell)[1] if p.shell.screws and p.shell.screws_inside else hollow
    box = skin.bounds
    more = max((size - own) / 2 - p.shell.side for size, own in zip(wanted, (box.wide, box.high)))
    return _grown(outline, by + more, p.shell) if more > 1e-6 else hollow


def _grown(outline, by, shell):
    if by < 1e-6:
        return Outline(outline.face.OuterWire, rounding=shell.rounding)
    for join in (2, 0):  # with sharp corners if possible
        try:
            faces = outline.face.makeOffset2D(by, join=join).Faces
            if len(faces) == 1 and len(faces[0].Wires) == 1 and faces[0].isValid():
                return Outline(outline_face(faces[0].OuterWire).OuterWire, rounding=shell.rounding)
        except Exception:
            pass
    raise CaseError(f"A gap in the board's outline is too narrow for {by:.1f} mm of room around the board.")


def to_edge(hole, room):
    """How far a hole is from the edge of a room, which is a Rect or an Outline."""
    if isinstance(room, Outline):
        return Part.Vertex(hole.x, hole.y, 0).distToShape(room.face.OuterWire)[0]
    return min(hole.x - room.x0, room.x1 - hole.x, hole.y - room.y0, room.y1 - hole.y)
