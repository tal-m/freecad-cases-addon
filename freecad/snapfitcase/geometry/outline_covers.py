# SPDX-License-Identifier: MIT
"""Cases around an outline whose base is as high as the inside: with a lid that slides off, a cover over
all of the base, or no lid.

A sliding lid and a drawer leave by an end that is as wide as the whole case, so the corners there are
filled up.
"""

import math
from dataclasses import dataclass, replace

import FreeCAD as App

from . import battery_closures, gasket, lid_screws
from .batteries import COVER, SLIDE_SCREW, SLIDE_SNAP, BatteryParams
from .battery_closures import Box
from .battery_plan import DRAWER_GRIP, DRAWER_PLATE, Levels, Plan, cover_edge, grip, groove_depth, sleeve, sliding_rail, tail_beyond
from .hinges import straight_sides
from .outline import Outline, Sampled, is_open, place_tabs, profile, square_from
from .outline_rim import as_batteries, finish
from .shell import Result, check_printing, note_rounding
from .snaps import note_bending, tab_length
from .solids import UP, V, block, finished, need, need_total, placed, placeholder

FILLED = 0.3  # share of the outline that may be filled up for an end to leave by


def level_with(p):
    """The parameters with the base as high as the inside."""
    if p.sideways or p.lidless:
        p = replace(p, gasket=0.0)
    total = max(p.total_height, p.parting)
    return replace(p, total_height=total, split_height=total - p.gasket)


def exits(outline, p):
    """Directions, in degrees, in which a sliding lid or drawer can leave; that of the narrowest end first."""
    if outline.rect:
        width = lambda angle: outline.rect.wide if angle % 180 else outline.rect.high
        return sorted((0.0, 90.0, 180.0, 270.0), key=lambda angle: (round(width(angle), 1), _turn(angle)))
    found = []
    for angle in straight_sides(outline.face, Sampled(outline.face), 1.0) or (0.0, 90.0, 180.0, 270.0):
        points = profile(outline.turned(_to(90, angle)).face)
        (x0, y0), (x1, y1) = points.min(0), points.max(0)
        start = square_from(points)
        x, y = points.T
        inside = abs(sum(x * _next(y) - _next(x) * y)) / 2
        behind = _clipped(points, start)
        if (x1 - x0) * (y1 - start) + behind - inside > FILLED * inside:
            continue
        if p.drawer or is_open(points, start):  # a lid is wider than what it slides out of, a box has its own room
            found.append((round(x1 - x0, 1), _turn(angle), angle))
    return [angle for _wide, _turn, angle in sorted(found)]


def _turn(angle):
    """How far this direction is from X."""
    return round(abs((angle + 180) % 360 - 180), 1)


def exit_angle(outline, p):
    """Direction of the side by which a sliding lid or drawer leaves."""
    if p.exit_angle is not None:
        return p.exit_angle
    usable = exits(outline, p)
    need(usable, f"There is no side by which {'the box' if p.drawer else 'a lid'} could slide out of this outline.")
    return usable[p.exit_side % len(usable)]


def _next(values):
    return [*values[1:], values[0]]


def _clipped(points, level):
    """Area of a polygon in front of a level."""
    kept = []
    for (x0, y0), (x1, y1) in zip(points, [*points[1:], points[0]]):
        if y0 <= level:
            kept.append((x0, y0))
        if (y0 <= level) != (y1 <= level):
            kept.append((x0 + (x1 - x0) * (level - y0) / (y1 - y0), level))
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(kept, [*kept[1:], *kept[:1]]))) / 2


def _to(wanted, angle):
    return App.Placement(V(), App.Rotation(UP, wanted - angle))


def build(outline, p):
    """The Result for the Outline of the hollow."""
    check_printing(p)
    dropped = p.gasket > 0 and p.sideways
    p = level_with(p)
    result = Result(shell=p)
    note_rounding(outline, result)
    if dropped:
        result.warnings.append("A sliding lid or drawer would drag the gasket along, so there is none.")
    if p.lidless:
        result.base = finished(outline.prism(p.side, p.bed, p.total_height).cut(outline.prism(0, 0, p.total_height + 1)), "base")
        result.lid, result.clip, result.clip_placements = placeholder(), placeholder(), [App.Placement()]
        gasket.build(outline, p, result)
        result.skin = outline
        return result
    if not p.sideways:
        _cover(outline, p, result)
        gasket.build(outline, p, result)
        result.skin, to = outline, App.Placement()
    else:
        to = _sideways(outline, p, result)
        gasket.build(result.skin, p, result)
    finish(result, to)
    return result


# --------------------------------------------------------------------------
# Sideways
# --------------------------------------------------------------------------


@dataclass
class _Way:
    """How the walls around an outline are for a lid that slides off, or a drawer."""

    to: App.Placement  # the frame that they are in
    outside: Outline  # that the outside is one wall from
    start: float  # from here on, that is as wide as the case
    plan: Plan
    level: Levels
    cells: BatteryParams  # the same parameters for the code of the battery case
    wall: float  # thickness of the side walls
    head: object = None  # of the screw


def _way(outline, p):
    angle = exit_angle(outline, p)
    cells = as_batteries(p, COVER if p.drawer else SLIDE_SCREW if p.slide_screw else SLIDE_SNAP)
    cells = replace(cells, bare="Back" if p.drawer else "Bottom")
    total, wall = p.total_height, p.side
    to_back = _to(90, angle)
    if p.drawer:
        outside, start = outline.turned(to_back).squared()
        cover = wall + p.clearance + sleeve(cells)
        reach = (cover + DRAWER_GRIP, cover + DRAWER_GRIP, cover, wall + DRAWER_PLATE)
        level = Levels(total, total, total, p.roof, under=p.clearance + sleeve(cells))
        return _Way(to_back, outside, start, Plan(outside.bounds, reach), level, cells, wall)
    # A lid slides along X.
    head = lid_screws.head(cells) if p.slide_screw else None
    thick, rail = sliding_rail(cells, head)
    wall = max(wall, rail + p.clearance * math.sqrt(2) + 2 * p.nozzle)
    outside, start = outline.turned(to_back).squared(max(0.0, 2 * lid_screws.end_radius(cells, head) - wall) if head else 0.0)
    outside = outside.turned(_to(0, 90))
    if p.rounding:  # this wall is thicker
        outside = Outline(None, outside.face, replace(p.rounding, wall=wall))
    return _Way(_to(0, angle), outside, start, Plan(outside.bounds, (wall,) * 4), Levels(total, total, total, total + thick), cells, wall, head)


def outside(outline, p):
    """The Rect around the whole case."""
    if p.sideways:
        way = _way(outline, p)
        return way.plan.total().turned(way.to.inverse())
    return outline.bounds.around(p.side + (beyond(p) if p.cover else 0.0))


def beyond_inside(p):
    """How far the case reaches (below its bottom, above the inside)."""
    cells = as_batteries(p, COVER)
    if p.slide:
        return 0.0, sliding_rail(cells, lid_screws.head(cells) if p.slide_screw else None)[0]
    return p.clearance + sleeve(cells) if p.drawer else 0.0, p.roof - p.total_height


def _sideways(outline, p, result):
    """A sliding lid or a drawer; returns the frame that it is in."""
    way = _way(outline, p)
    if p.slide:
        result.shell = replace(p, side=way.wall, top=way.level.top - way.level.ceiling)
    hollow = outline.turned(way.to)
    box = Box(
        p=way.cells, shared=p, lay=None, levels=way.level, plan=way.plan, inner=hollow.bounds, head=way.head,
        cavity=hollow.prism(0, 0, way.level.top + 1), dome=None, result=result, hollow=hollow, outline=way.outside,
        straight=None if p.drawer else (way.start + way.outside.bounds.x1) / 2,
    )
    result.base, result.lid = battery_closures.build(box)
    result.skin = way.outside
    return way.to


# --------------------------------------------------------------------------
# A cover that lifts off
# --------------------------------------------------------------------------


def thickness(p):
    """Of a cover's walls."""
    return sleeve(as_batteries(p, COVER))


def beyond(p):
    """How far the base stands out from its walls below a cover that lifts off."""
    return p.clearance + thickness(p) + grip(p, p.bottom)


def _cover(outline, p, result):
    """Over the whole base, down to a flange, with snaps near its edge."""
    cells = as_batteries(p, COVER)
    c, side, wall, slit = p.clearance, p.side, sleeve(cells), 2 * p.nozzle
    outer, flange = side + c + wall, cover_edge(p)
    depth = groove_depth(cells, p.engagement, "these snaps")
    ridge = flange + tail_beyond(cells) + depth
    room = p.parting - 1.0 - ridge
    need_total(2.0 - room, p.total_height, "a cover with snaps")
    length = tab_length(wall, p.engagement, room)
    note_bending(result, wall, p.engagement, length)
    tabs, balanced = place_tabs(outline.at(side), p.tab_width, p.tab_spacing, wall / 2, slit, 2 * outer + p.engagement, slide=False)
    need(len(tabs) >= 2, "Could not find two places flat enough for a snap; try narrower tabs.")
    if not balanced:
        result.warnings.append("The snaps are bunched on one side of the case; try narrower tabs.")
    result.tabs, result.lid_wall = tabs, outer

    groove = ridge - min(c, 0.1)
    ridges, grooves, slits = [], [], []
    for t in tabs:
        half, back = t.width / 2, t.sag + depth + 0.5
        wide = half + slit / 2
        ridges.append(placed(block(-half, half, -c - 0.3, back, ridge - depth, ridge + depth), t))
        grooves.append(placed(block(-wide, wide, -1, back, groove - depth, groove + depth), t))
        slits += [placed(block(x, x + slit, -c - wall - 1, t.sag, flange - 1, ridge + length), t) for x in (-half - slit, half)]
    base = outline.prism(outer + grip(p, p.bottom), p.bed, flange).fuse(outline.prism(side, p.bed, p.split_height))
    result.base = base.cut([outline.prism(0, 0, p.parting + 1), *outline.wedges(grooves, side, depth, groove)])
    lid = outline.prism(outer, flange, p.roof).cut([outline.prism(side + c, flange - 1, p.parting), *slits])
    result.lid = lid.fuse(outline.wedges(ridges, side + c, depth, ridge))
