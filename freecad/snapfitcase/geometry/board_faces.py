# SPDX-License-Identifier: MIT
"""The outside faces of a board case, each with the lines worth measuring from.

The origins are the board sketch's origin, on the side of the board that faces the bottom, so that
places measured from there do not depend on the thickness of a wall.
"""

import math

import FreeCAD as App
import Part

from .boards import SIDES
from .outline import Rect
from .solids import UP, V


def faces(outline, named, holes, p, result):
    """{name: (placement, [(line's name, geometry)])}.  named: [(name, edge)] of the board's outline."""
    outer, main = result.outer, result.main.grown(*(p.shell.side,) * 4)  # main: under the main lid
    found = {
        "Bottom": _level(_facing(p.shell.bed, 180), True, outer, named, holes, p, result),
        "Top": _level(_facing(result.shell.roof, 0), False, main, named, holes, p, result),
    }
    box = outline.BoundBox
    board = Rect(box.XMin, box.XMax, box.YMin, box.YMax)
    for name in SIDES:
        found[name] = _upright(name, outer, board, p, result)
    return found


def _facing(level, turn):
    return App.Placement(V(0, 0, level), App.Rotation(V(1, 0, 0), turn))


def _rectangle(prefix, names, r):
    """names: of the lines at the Rect's x0, x1, y0 and y1"""
    points = [V(r.x0, r.y0), V(r.x1, r.y0), V(r.x1, r.y1), V(r.x0, r.y1)]
    left, right, low, high = names
    return [(prefix + name, Part.LineSegment(points[i], points[(i + 1) % 4])) for i, name in enumerate((low, right, high, left))]


def _level(place, from_below, outer, named, holes, p, result):
    lay = result.layout
    back = place.inverse()
    rects = [("Outer", outer), ("Inner", result.inside)] if not result.shape else []
    if p.beside:
        rects.append(("Batteries", lay.inside.turned(result.turn)))
    elif not p.trayless:
        tray = lay.inside.around(p.cells.side)
        if not result.rotation % 90:
            rects.append(("Tray", tray.turned(result.turn)))
    lines = []
    if result.shape:
        skin = result.skin or result.shape
        for prefix, face in (("Outer", skin.at(p.shell.side)), ("Inner", result.shape.face)):
            lines += [(f"{prefix}{i}", _flat(edge, back)) for i, edge in enumerate(face.OuterWire.OrderedEdges, 1)]
    for prefix, r in rects:
        names = ("Left", "Right", "Front", "Back")
        if from_below:
            r, names = Rect(r.x0, r.x1, -r.y1, -r.y0), ("Left", "Right", "Back", "Front")
        lines += _rectangle(prefix, names, r)
    if not p.trayless and result.rotation % 90:
        edges = tray.wire().transformed(result.turn.toMatrix(), True).Edges
        lines += [(f"Tray{name}", _flat(edge, back)) for name, edge in zip(("Front", "Right", "Back", "Left"), edges)]
    lines += [(f"Board_{key}", _flat(edge, back)) for key, edge in named]
    lines += [(f"Hole_{h.name}", Part.Circle(back.multVec(V(h.x, h.y, place.Base.z)), UP, h.diameter / 2)) for h in holes]
    return place, lines


def _upright(name, outer, board, p, result):
    out = SIDES[name]
    right = UP.cross(out)  # seen from outside
    far = {"Left": -outer.x0, "Right": outer.x1, "Front": -outer.y0, "Back": outer.y1}[name]
    place = App.Placement(out * far + V(0, 0, p.below), App.Rotation(right, UP, out, "ZXY"))
    sign = right.x + right.y
    ends = ("Left", "Right") if out.y else ("Front", "Back")
    names = (*ends[:: int(sign)], "Bottom", "Top")

    def span(r):
        return sorted(sign * v for v in ((r.x0, r.x1) if out.y else (r.y0, r.y1)))

    def across(r, z):
        a, b = span(r)
        return Part.LineSegment(V(a, z - p.below), V(b, z - p.below))

    lev, shell = result.levels, result.shell
    lines = _rectangle("Outer", names, Rect(*span(outer), shell.bed - p.below, shell.roof - p.below))
    lines += _rectangle("Inner", names, Rect(*span(result.inside), -p.below, shell.total_height - p.below))
    if not p.trayless:
        lines.append(("TrayUnderside", across(result.inside, lev.tray)))
    return place, lines + [
        ("Rim", across(outer, shell.split_height)),
        ("BoardLower", across(board, p.below)),
        ("BoardUpper", across(board, p.below + p.thickness)),
    ]


def _flat(edge, to_plane):
    """A sketch's geometry for an edge, seen in a plane parallel to it."""
    edge = edge.copy()
    edge.Placement = to_plane.multiply(edge.Placement)
    down = lambda v: V(v.x, v.y, 0)
    a, b = edge.FirstParameter, edge.LastParameter
    kind = edge.Curve.TypeId
    if kind == "Part::GeomLine":
        return Part.LineSegment(down(edge.valueAt(a)), down(edge.valueAt(b)))
    if kind == "Part::GeomCircle":
        circle = Part.Circle(down(edge.Curve.Center), UP, edge.Curve.Radius)
        if edge.isClosed():
            return circle
        ends = [down(edge.valueAt(t)) - circle.Center for t in (a, (a + b) / 2, b)]
        first, middle, last = (math.atan2(v.y, v.x) % (2 * math.pi) for v in ends)
        if (middle - first) % (2 * math.pi) > (last - first) % (2 * math.pi):  # it runs clockwise
            first, last = last, first
        return Part.ArcOfCircle(circle, first, last if last >= first else last + 2 * math.pi)
    curve = edge.Curve.toBSpline(a, b)
    for i, pole in enumerate(curve.getPoles(), 1):
        curve.setPole(i, down(pole))
    return curve
