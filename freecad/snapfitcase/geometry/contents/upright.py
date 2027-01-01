# SPDX-License-Identifier: MIT
"""A case in which the board and the batteries stand upright: one unit, that slides into a deep base from above.

The unit is that of a stacked case, and is laid out in the same frame: the board's, with z from the front wall to the back.
The tray's two upright edges run in channels on the side walls.  It stands on the bottom, and the lid keeps it down.

The case has a frame of its own: X along the front wall, Y from the board to the batteries, and Z up, from the floor inside the base.
Its X = 0 and Y = 0 are at the drawing's origin, on the side of the board that faces the front wall.
"""

from dataclasses import replace

import FreeCAD as App
import Part

from ..basics.notes import LARGER, Note
from ..basics.outline import Rect, rect_around
from ..basics.solids import FAR, UP, V, block, finished, fused, turned, without, x_prism
from ..closures import enclosure, hinges, kinds
from ..closures.hinges import touches_as_it_opens
from . import battery_inside, tray, tray_place, unit
from .board_parts import contents, hardware
from .boards import SIDES, BoardResult, Spot, Wall
from .heights import base_and_lid

STANDS_OUT = 15.0  # of the base, to take hold of the unit
HARD_TO_HOLD = 5.0
WORTH_A_NOTE = 4.0  # of room for a hinged lid
LEAST_BASE = 10.0  # height of one that still guides the unit
FLARE = 1.5  # of the channels at their upper end
GRIPS = 2.0, 6.0  # from the ends of the channels to a friction ridge, and its length
PAD = 8.0, 1.0  # width of what the lid keeps the tray down with, and how far it is wider than the tray's floor


class _Sizes(tray_place.Sizes):
    """Channels for two edges of the tray, instead of ribs below it."""

    def __init__(self, p, pair):
        super().__init__(p)
        self.pair, self.channel = pair, self.rib
        self.beside = self.zone = self.across = self.rib + self.clear
        self.thick_rib = max(2.0, 3 * p.shell.nozzle)


def build(drawing, p, result):
    p = unit.prepare(drawing, p, result)
    board, lay, fixings = rect_around(drawing.board), result.layout, result.fixings
    up = SIDES[p.up or ("Right" if board.wide > board.high + 1e-6 else "Back")]

    # The unit by itself, as if it was in a flat case
    flat = replace(
        p, shell=replace(p.shell, closure=kinds.SNAP), least_tray=False, blocked=(), split=0.0, length_total=0.0, width_total=0.0, height_total=0.0
    )
    sizes = _Sizes(flat, "y" if up.x else "x")
    place, _ribs, _held = tray_place.choose(flat, sizes, lay, fixings, drawing.board.BoundBox, result)
    floor = p.under + p.floor + place.needed
    turn, centre = App.Rotation(UP, place.rotation), drawing.middle
    inner = BoardResult(
        inside=place.inside, warnings=result.warnings, layout=lay, cells=p.cells, fixings=fixings, rotation=place.rotation, raised=place.needed,
        levels=unit.Levels(p.under, floor, floor + lay.walls),
        turn=App.Placement(V(centre.x + place.x, centre.y + place.y, floor) - turn.multVec(lay.inside.centre), turn),
    )
    result.rotation, result.offset, result.raised, result.levels, result.unit = place.rotation, (place.x, place.y), place.needed, inner.levels, inner

    # Where that is in the case
    lowest = -place.inside.reach(up * -1) + sizes.clear
    top = place.inside.reach(up) - sizes.clear - lowest
    right = UP.cross(up)
    result.stand = App.Placement(up * lowest, App.Rotation(right, UP, up, "ZXY"))
    to_case = (App.Placement(V(0, 0, p.below), App.Rotation()) * result.stand).inverse()
    result.turn = to_case * inner.turn

    split = p.split or round((top - STANDS_OUT) / p.shell.layer) * p.shell.layer
    lowest_split = min(LEAST_BASE, top / 2)
    limit = (lowest_split, ", to guide the board and batteries") if p.split and p.split < lowest_split - 1e-6 else None
    split = max(split, lowest_split)
    highest = floor + max(lay.walls, lay.axis + p.cells.diameter / 2)
    behind = max(floor + lay.ceiling, highest) + sizes.clear
    room = Rect(-place.inside.reach(right * -1), place.inside.reach(right), -p.below, behind - p.below)
    room, shell = _with_hinge(p, room, top - split, behind - highest, sizes, result)
    whole, shell = enclosure.sized(room, shell, p.length_total, p.width_total)
    spare = whole.y1 - room.y1
    result.inside = whole.grown(front=spare, back=-spare)  # in front, as the back wall keeps the batteries in the tray
    for_lid = base_and_lid(result.inside, shell, split, top + unit.ABOVE, p, result, limit=limit)

    # The tray is as wide as the case has become
    across = [right * result.inside.x0, right * result.inside.x1]
    low, high = (sorted(q.dot(V(1, 1, 0)) for q in ends) for ends in (across, [up * (lowest - sizes.clear), up * (lowest + top + sizes.clear)]))
    inner.inside = Rect(*high, *low) if up.x else Rect(*low, *high)
    made = turned(tray.build(flat, sizes, lay, fixings, inner), to_case)
    result.tray = finished(without(made, _above_rim(result, sizes, top)), "tray")
    inner.tray = turned(result.tray, to_case.inverse())
    result.spacers = turned(Part.makeCompound(unit.spacers(p, fixings)), to_case)
    result.contents = turned(contents(flat, drawing.board, battery_inside.contents(p.cells, lay), fixings, inner), to_case)
    result.contacts = battery_inside.needed(p.cells, lay)

    plate = p.under - p.below
    channels = [_channel(p, sizes, Wall.of(side, result.inside), plate, result) for side in ("Left", "Right")]
    result.base = finished(fused(result.base, channels), "base")
    _keep_down(p, plate, top, result)
    unit.advise(p, drawing.board, place, inner)
    _note_holding(p, top, board, result)
    result.hardware = hardware(fixings, for_lid)
    return p


def _with_hinge(p, room, above, behind, sizes, result):
    """(the Rect of the hollow, parameters of the shell) with room for the lid to turn past what stands out of the base.

    above: how far that is; behind: how far the batteries are from the back wall"""
    shell = p.shell
    if not shell.hinged:
        return room, shell
    angle = enclosure.hinge_angle(room, shell)
    shell = replace(shell, hinge_angle=angle)
    sideways, least = angle % 180 == 0, enclosure.least_beside(shell)
    room = room.at_least(high=least) if sideways else room.at_least(wide=least)
    near, far = (need + 0.2 for need in hinges.rooms_to_turn(tray_place.hinge_axis(shell), room.wide if sideways else room.high, above - shell.gasket))
    if sideways:  # equal on both sides, as the channels are
        more = max(0.0, near - sizes.across, far - sizes.across)
        grown = room.grown(left=more, right=more)
    else:
        front, back = (far, near) if angle == 90 else (near, far)
        before = p.below - max((f.beneath for f in result.fixings), default=0.0)
        grown = room.grown(front=max(0.0, front - before), back=max(0.0, back - behind))
    larger = grown.wide + grown.high - room.wide - room.high
    if larger > WORTH_A_NOTE:
        text = f"The case is {larger:.1f} mm larger, so that the lid can turn past what stands out of the base. A higher split height needs less."
        result.warnings.append(Note(LARGER, text))
    return grown, shell


def _above_rim(result, sizes, top):
    """What to cut off from the edges of the tray where they are above the channels."""
    rim, r = result.shell.split_height + 0.5, result.inside
    if rim > top - 1:
        return []
    deep = sizes.across
    return [block(x0, x1, -FAR, FAR, rim, FAR) for x0, x1 in ((-FAR, r.x0 + deep), (r.x1 - deep, FAR))]


def _channel(p, sizes, wall, plate, result):
    """On a side wall, for the edge of the tray, whose lower side is this far from the board's.  It leaves openings free."""
    c, thick, rim = sizes.clear, sizes.thick_rib, result.shell.split_height
    y0, y1 = plate - c, plate + p.floor + c
    start = wall.corner.y
    ends = y0 - thick - start, y1 + thick - start
    result.ribs.append(Spot(wall, sum(ends) / 2, ends[1] - ends[0]))
    taken = sorted(
        (min(z) - c, max(z) + c)
        for q in p.blocked
        if q.out.dot(wall.out) > 0.7 and min(q.outer.y, q.inner.y) < y1 + thick and max(q.outer.y, q.inner.y) > y0 - thick
        for z in [(q.outer.z, q.inner.z)]
    )
    parts, low = [], -0.2  # from there up
    for a, b in [*taken, (rim, rim)]:
        slope = 0.0 if low < 0 else sizes.rib - wall.root  # above an opening it starts at the wall
        if min(a, rim) > low + slope + 1:
            parts.append(wall.prism([(wall.root, low), (sizes.rib, low + slope), (sizes.rib, min(a, rim)), (wall.root, min(a, rim))], *ends))
        low = max(low, b)
    x = sorted((wall.corner.x, wall.point(0, sizes.rib + 1, 0).x))
    slot = x_prism([(y0, -1), (y1, -1), (y1, rim - FLARE), (y1 + FLARE + 1, rim + 1), (y0 - FLARE - 1, rim + 1), (y0, rim - FLARE)], *x)
    ridges = list(_grips(p, wall, (y0 - start, y1 - start), rim, taken)) if p.squeeze else []
    return fused(Part.makeCompound([part.cut(slot) for part in parts]), ridges)


def _grips(p, wall, ends, rim, taken):
    """Friction ridges near the lower and upper end of a channel."""
    tip, (away, long) = p.shell.clearance + p.squeeze, GRIPS
    lead = unit.LEAD * tip + FLARE
    long = min(long, rim / 2 - away - lead)
    places = [(away, away + long), (rim - lead - long, rim - lead)]
    for low, high in places:
        if all(b < low or a > high + lead for a, b in taken):
            yield wall.prism(unit.squeezing(wall.root, tip, low, high), *ends)


def _keep_down(p, plate, top, result):
    """Pads in the lid above the tray's upper edge, unless the lid itself is there."""
    shell, low = result.shell, top + unit.ABOVE
    unit.note_play(p, result, top)
    if shell.sideways or shell.lidless or shell.total_height < low + 2 * shell.layer:
        return
    (wide, more), r = PAD, result.inside
    middles = (r.x0 + r.wide * share for share in (0.3, 0.7))
    pads = [block(x - wide / 2, x + wide / 2, plate - more, plate + p.floor + more, low, shell.total_height + 0.2) for x in middles]
    result.lid = finished(result.lid.fuse(pads), "lid")


def _note_holding(p, top, board, result):
    out = top - result.shell.split_height
    if out < HARD_TO_HOLD:
        result.warnings.append(
            f"The board and batteries {f'stand out only {out:.1f} mm from' if out > 0.05 else 'do not stand out from'} the base, so they are hard to pull out; "
            "a closure with a lower split height helps."
        )
    if p.shell.hinged and out > 0 and touches_as_it_opens(result, result.lid, Part.makeCompound([result.tray, result.spacers, result.contents]), (3, 8, 15, 25, 40, 60)):
        result.warnings.append("The lid touches the board or the batteries as it opens; a higher split, a larger case or another hinge side helps.")
    if any(_in_the_way(q, p, result) for q in p.blocked):
        result.warnings.append("An opening or its plug reaches into where the board and batteries slide in. Move it, or make the case larger.")


def _in_the_way(blocked, p, result):
    """Whether something at an opening is above any part of the unit, or beside it."""
    if blocked.deep <= p.shell.side + 0.05:
        return False
    solid = blocked.solid(0.0).common(result.inside.block(0, FAR))
    swept = [result.tray, result.contents, result.spacers]
    boxes = [s.BoundBox for shape in swept for s in shape.Solids if s.BoundBox.ZMin < FAR]
    return any(solid.common(block(b.XMin, b.XMax, b.YMin, b.YMax, 0, FAR)).Volume > 0.05 for b in boxes)
