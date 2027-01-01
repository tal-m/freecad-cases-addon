# SPDX-License-Identifier: MIT
"""Cases that follow a given outline, or that of a board that is not a rectangle, and how such an outline is turned upright."""

import math

import numpy as np

import FreeCAD as App
import Part

from ..basics.outline import Outline, outline_face, rect_around
from ..basics.places import Sampled
from ..basics.solids import UP, V, CaseError, block
from ..closures import enclosure

SAME = 1.005  # sizes this close are the same
STEP = 0.5  # of the search for a place, or more in a large outline
SLACK = 0.05  # between what is put there and the walls


def upright(wire):
    """The turn about Z that puts the smallest rectangle around an outline upright, by as little as possible."""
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


def room_around(drawing, p, by):
    """The Outline of the hollow: the given one, or for a board that is not a rectangle one with this much room around it.

    None if the case is a rectangle around a board."""
    if drawing.outline:
        return Outline(drawing.outline, rounding=p.shell.rounding)
    board = shape_of(drawing.board)
    return board and around(board, by, p, (p.length_total, p.width_total))


def shape_of(wire):
    """The Outline of a board, or None for an upright rectangle."""
    outline = Outline(wire)
    return None if outline.rect else outline


def around(outline, by, p, wanted=(0.0, 0.0)):
    """The Outline of a hollow with this much room around a board, or more for these outside dimensions."""
    hollow = _grown(outline, by, p.shell)
    if not any(wanted):
        return hollow
    box = enclosure.outside(hollow, p.shell)
    more = max((size - own) / 2 for size, own in zip(wanted, (box.wide, box.high)))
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


def filled(room, by, low, high):
    """The solid inside a Rect or Outline grown by this."""
    if isinstance(room, Outline):
        return room.prism(by, low, high)
    r = room.around(by)
    return block(r.x0, r.x1, r.y0, r.y1, low, high)


def to_wire(hole, wire):
    """How far a hole is from a wire around it."""
    return Part.Vertex(hole.x, hole.y, 0).distToShape(wire)[0]


def to_edge(hole, room):
    """How far a hole is from the edge of a room, which is a Rect or an Outline."""
    if isinstance(room, Outline):
        return to_wire(hole, room.face.OuterWire)
    return min(hole.x - room.x0, room.x1 - hole.x, hole.y - room.y0, room.y1 - hole.y)


def grid(box, middle):
    """Points to try in a Rect: from this one in steps, which are longer in a large one."""
    step = max(STEP, max(box.wide, box.high) / 160)
    lines = [np.arange(-math.ceil((m - low) / step), math.ceil((high - m) / step) + 1) * step + m for m, low, high in zip(middle, (box.x0, box.y0), (box.x1, box.y1))]
    return np.stack([a.ravel() for a in np.meshgrid(*lines, indexing="ij")], axis=1)


def nearest_place(hollow, size, point, allowed=None):
    """(how far from the point, x, y) of the middle of a Rect of this size where it is inside an Outline, or None.

    allowed: whether each of an array of middles will do"""
    box, edge = hollow.bounds, Sampled(hollow.face)
    spots = grid(box, (box.x0, box.y0))
    for good in (allowed, edge.encloses, lambda found: edge.clear_of(found, 0.0, size.around(SLACK))):
        spots = spots[good(spots)] if good and len(spots) else spots
    if not len(spots):
        return None
    far = np.round(np.hypot(*(spots - (point.x, point.y)).T), 3)
    best = int(np.argmin(far))
    return (float(far[best]), *spots[best].tolist())
