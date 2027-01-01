# SPDX-License-Identifier: MIT
"""The outside faces of a case from a sketch, each with the lines worth measuring from.

The origins are the sketch's origin; with a board, that of its sketch, on the side of the board that faces the bottom, so that
places measured from there do not depend on the thickness of a wall.
"""

import math

import FreeCAD as App
import Part

from ..basics.outline import Rect, rect_around
from ..basics.solids import UP, V
from .boards import SIDES


def faces(drawing, p, result):
    """{name: (placement, [(line's name, geometry)])}"""
    if result.unit:
        return _around_upright(drawing, p, result)
    outer, main = result.outer, result.main.around(result.shell.side)  # main: under the main lid
    found = {
        "Bottom": _level(_facing(p.shell.bed, 180), True, outer, drawing, p, result),
        "Top": _level(_facing(result.shell.roof, 0), False, main, drawing, p, result),
    }
    board = rect_around(drawing.board) if drawing.board else None
    for name in SIDES:
        found[name] = _upright(name, outer, board, p, result)
    return found


def _around_upright(drawing, p, result):
    """Each has the board as it is seen from there, and the drawing's origin."""
    outer, inner, shell = result.outer, result.inside, result.shell
    to_case = result.stand.inverse()
    origin, tray, board = to_case.multVec(V()), p.under - p.below, rect_around(drawing.board)
    ends = [to_case.multVec(V(*q)).z for q in ((board.x0, board.y0), (board.x1, board.y1))]
    found, ways = {}, {**SIDES, "Bottom": UP * -1, "Top": UP}
    for name, out in ways.items():
        right = V(1, 0, 0) if out.z else UP.cross(out)
        level = {"Bottom": -shell.bed, "Top": shell.roof}.get(name) or outer.reach(out)
        place = App.Placement(origin - out * origin.dot(out) + out * level, App.Rotation(right, V(), out, "ZXY"))
        back = place.inverse()

        def rectangle(prefix, r, low, high, place=place, out=out, back=back):
            """Around a box in the case, with a name for each side."""
            corners = [back.multVec(V(x, y, z)) for x in (r.x0, r.x1) for y in (r.y0, r.y1) for z in (low, high)]
            x, y = [q.x for q in corners], [q.y for q in corners]
            seen = [next(n for n, v in ways.items() if v.dot(place.Rotation.multVec(way)) > 0.99) for way in (V(-1, 0, 0), V(1, 0, 0), V(0, -1, 0), V(0, 1, 0))]
            return _rectangle(prefix, seen, Rect(min(x), max(x), min(y), max(y)))

        line = lambda a, b, back=back: Part.LineSegment(*(V(q.x, q.y) for q in map(back.multVec, (a, b))))
        if out.z and result.shape:
            lines = _shape_lines(result, back)
        else:
            lines = rectangle("Outer", outer, shell.bed, shell.roof) + rectangle("Inner", inner, 0.0, shell.total_height)
        if out.y:
            lines += [(f"Board_{key}", _flat(edge, back * to_case)) for key, edge in drawing.board_edges]
            lines += [(f"Hole_{h.name}", Part.Circle(_level_point(back * to_case, h), UP, h.diameter / 2)) for h in drawing.holes]
        else:
            for key, y in (("BoardLower", 0.0), ("BoardUpper", p.thickness), ("TrayUnderside", tray)):
                a, b = (V(0, y, min(ends)), V(0, y, max(ends))) if out.x else (V(inner.x0, y, 0), V(inner.x1, y, 0))
                lines.append((key, line(a, b)))
        if not out.z:
            a, b = (V(x, y, shell.split_height) for x, y in ((outer.x0, outer.y0), (outer.x1, outer.y1)))
            lines.append(("Rim", line(a, b)))
        found[name] = place, lines
    return found


def _shape_lines(result, back):
    """The walls of a case that is not a rectangle, from above or below."""
    both = ("Outer", result.skin.at(result.shell.side)), ("Inner", result.shape.face)
    return [(f"{prefix}{i}", _flat(edge, back)) for prefix, face in both for i, edge in enumerate(face.OuterWire.OrderedEdges, 1)]


def _level_point(back, hole):
    q = back.multVec(V(hole.x, hole.y))
    return V(q.x, q.y)


def _facing(level, turn):
    return App.Placement(V(0, 0, level), App.Rotation(V(1, 0, 0), turn))


def _rectangle(prefix, names, r):
    """names: of the lines at the Rect's x0, x1, y0 and y1"""
    points = [V(r.x0, r.y0), V(r.x1, r.y0), V(r.x1, r.y1), V(r.x0, r.y1)]
    left, right, low, high = names
    return [(prefix + name, Part.LineSegment(points[i], points[(i + 1) % 4])) for i, name in enumerate((low, right, high, left))]


def _level(place, from_below, outer, drawing, p, result):
    lay = result.layout
    back = place.inverse()
    tray = None if p.trayless else lay.inside.around(p.cells.side)
    straight = not result.rotation % 90
    rects = [("Outer", outer), ("Inner", result.inside)] if not result.shape else []
    if p.trayless and lay:
        rects.append(("Batteries", lay.inside.turned(result.turn)))
    elif tray and straight:
        rects.append(("Tray", tray.turned(result.turn)))
    lines = _shape_lines(result, back) if result.shape else []
    for prefix, r in rects:
        names = ("Left", "Right", "Front", "Back")
        if from_below:
            r, names = Rect(r.x0, r.x1, -r.y1, -r.y0), ("Left", "Right", "Back", "Front")
        lines += _rectangle(prefix, names, r)
    if tray and not straight:
        edges = tray.wire().transformed(result.turn.toMatrix(), True).Edges
        lines += [(f"Tray{name}", _flat(edge, back)) for name, edge in zip(("Front", "Right", "Back", "Left"), edges)]
    lines += [(f"Board_{key}", _flat(edge, back)) for key, edge in drawing.board_edges]
    lines += [(f"Hole_{h.name}", Part.Circle(back.multVec(V(h.x, h.y, place.Base.z)), UP, h.diameter / 2)) for h in drawing.holes]
    return place, lines


def _upright(name, outer, board, p, result):
    out = SIDES[name]
    right = UP.cross(out)  # seen from outside
    place = App.Placement(out * outer.reach(out) + V(0, 0, p.below), App.Rotation(right, UP, out, "ZXY"))
    sign = right.x + right.y
    ends = ("Left", "Right") if out.y else ("Front", "Back")
    names = (*ends[:: int(sign)], "Bottom", "Top")

    def span(r):
        return sorted(sign * v for v in ((r.x0, r.x1) if out.y else (r.y0, r.y1)))

    def across(r, z):
        a, b = span(r)
        return Part.LineSegment(V(a, z - p.below), V(b, z - p.below))

    shell = result.shell
    lines = _rectangle("Outer", names, Rect(*span(outer), shell.bed - p.below, shell.roof - p.below))
    lines += _rectangle("Inner", names, Rect(*span(result.inside), -p.below, shell.total_height - p.below))
    if not p.trayless:
        lines.append(("TrayUnderside", across(result.inside, p.under)))
    lines.append(("Rim", across(outer, shell.split_height)))
    if board:
        lines += [("BoardLower", across(board, p.below)), ("BoardUpper", across(board, p.below + p.thickness))]
    return place, lines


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
