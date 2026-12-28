# SPDX-License-Identifier: MIT
"""A case around a circuit board with a battery tray above it.  For batteries beside it see board_beside,
and for none board_alone.

From the bottom up: the floor of the base, the board, loose spacers, the tray with the batteries,
and the lid.  One screw per mounting hole clamps them, along one of the ROUTES.  Either board and
tray are one unit, which stands on ribs in the base and is held down by spring fingers on the tray
or by screws at the walls.  Or the board stands on posts in the base, and the same screws hold
everything in the case.

The frame is that of the board's outline, with z = 0 on the floor inside the base.
"""

from dataclasses import dataclass, replace

import FreeCAD as App
import Part

from . import board_alone, board_beside, board_faces, board_rim, board_shape, edges, tray, tray_place, tray_shape
from .batteries import OPEN
from .battery_layout import Layout
from .battery_plan import levels as battery_levels
from .board_parts import base_and_lid, beneath_note, contents, edge_notes, hardware, length_notes, post, post_holes
from .boards import ALONE, THROUGH, BoardResult, Fixing
from .outline import Outline, Rect, rect_around
from .screws import LENGTHS, SHELF, counted
from .snaps import tooth
from .solids import UP, V, CaseError, cylinder, finished, fused, need, need_not_negative, need_positive, on_slope, round_up, without


@dataclass
class Levels:
    """Heights above the floor of the case."""

    tray: float  # its underside
    floor: float  # below the batteries
    walls: float  # top of the tray's walls
    tooth: float  # of the spring fingers
    ridge: float  # that they snap below, on the base


def build(outline, holes, p, named=()):
    """_build(), and then the edges."""
    result = _build(outline, holes, p, named)
    skin = Outline(None, (result.skin or result.shape or result.main.outline(p.shell.rounding)).at(p.shell.side))
    ears = [*result.tabs, *result.hooks] if p.shell.hooks else []
    if result.battery_box and p.cells.hinged:
        ears += [replace(t, placement=result.turn * t.placement) for t in (*result.battery_box.tabs, *result.battery_box.hooks)]
    edges.trim(result, p.shell, None if p.beside else skin, skin, ears)
    return result


def _build(outline, holes, p, named):
    """Build all parts.  outline: the board's edge in the XY plane, with the free space beside it.
    named: [(name, edge)] of it, for the lines to refer to."""
    result = BoardResult(below=p.below, named=named)
    _check(p, holes, result)
    if p.layout == ALONE:
        return board_alone.build(outline, holes, p, named, result)
    if p.beside:
        return board_beside.build(outline, holes, p, named, result)
    n, shell = p.shell.nozzle, p.shell
    p = replace(
        p,
        cells=replace(
            p.cells, closure=OPEN, side=max(1.2, 3 * n), bottom=p.floor, floor=p.floor, wire_hole=0.0, nozzle=n, layer=shell.layer,
            clearance=shell.clearance, engagement=shell.engagement, height_total=0.0, length_total=0.0, width_total=0.0,
        ),
    )
    lay = Layout(p.cells, [])  # its notes come with the tray below
    fixings = [Fixing(hole, p) for hole in holes]
    result.cells, result.layout, result.fixings = p.cells, lay, fixings

    sizes = tray_place.Sizes(p)
    place, result.ribs, held = _in_shape(outline, p, sizes, lay, fixings, result) or tray_place.choose(p, sizes, lay, fixings, outline.BoundBox, result)
    if sizes.holder:
        result.holders = [sizes.holder.at(spot) for spot in held]
    else:
        result.fingers = held
    _note_position(p, place, result)
    result.rotation, result.offset, result.raised, result.inside = place.rotation, (place.x, place.y), place.needed, place.inside
    centre, board = outline.BoundBox.Center, rect_around(outline)
    heights = _heights(p, sizes, lay, result)
    turn = App.Rotation(UP, place.rotation)
    result.turn = App.Placement(V(centre.x + place.x, centre.y + place.y, result.levels.floor) - turn.multVec(lay.inside.centre), turn)

    shell = replace(shell, hinge_angle=place.hinge, contents=_contents(p, sizes, board, result), least_size=(p.length_total, p.width_total))
    if result.shape:
        shell = replace(p.shell, contents=None)
    else:
        result.main = board_rim.skin(place.inside, shell)
    for_latches = base_and_lid(lambda q: board_rim.build(result.room, q), shell, *heights, p, result)
    result.main = result.main or (result.skin or result.shape).bounds
    result.outer = result.main.around(shell.side)
    adds, cuts = _in_base(p, sizes, result)
    result.base = finished(without(fused(result.base, adds), cuts), "base")
    screws = fixings + result.holders
    result.tray, batteries = tray.build(p, sizes, lay, screws, result)
    result.contacts = batteries.contacts
    result.warnings += batteries.warnings
    _advise(p, outline, place, result)

    result.spacers = Part.makeCompound([_spacer(p, f) for f in fixings])
    result.contents = contents(p, outline, batteries.contents, screws, result)
    result.size = result.outer.wide, result.outer.high, result.shell.roof - result.shell.bed
    result.hardware = hardware(screws, for_latches)
    result.faces = board_faces.faces(outline, named, holes, p, result)
    return result


def _check(p, holes, result):
    need_positive(Board_thickness=p.thickness, Board_to_bottom=p.below, Board_to_tray=p.above, Side_wall_thickness=p.shell.side)
    need_not_negative(
        Insert_hole=p.insert_hole, Insert_length=p.insert_length, Screw_length=p.screw_length, Spacer_diameter=p.spacer,
        Split_height=p.split, Case_length=p.length_total, Case_width=p.width_total, Case_height=p.height_total,
        Holding_screw_diameter=p.holder, Screw_diameter=p.screw,
        Nut_clearance=p.shell.nut_clearance,
    )
    need(p.floor >= 2 * p.shell.layer - 1e-6, "Tray thickness must be at least two layers.")
    need(holes, "The board sketch needs a circle for each mounting hole.")
    if len(holes) < 3:
        result.warnings.append(f"The board has only {counted(len(holes), 'mounting hole')}, so it may tilt.")


def _contents(p, sizes, board, result):
    """Rects of what is inside, seen from above."""
    lay, zone = result.layout, max(sizes.zone, sizes.beside)
    taken = [board, lay.inside.around(p.cells.side).turned(result.turn)]
    for f in result.fixings:
        taken.append(Rect(f.hole.x, f.hole.x, f.hole.y, f.hole.y).around(max(f.boss, f.outer, f.post)))
    for spot in [*result.ribs, *result.fingers, *(h.spot for h in result.holders)]:
        wall, half = spot.wall, spot.width / 2 + 0.6
        a, b = wall.point(spot.middle - half, 0, 0), wall.point(spot.middle + half, zone, 0)
        taken.append(Rect(min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y)))
    return taken


def _in_shape(outline, p, sizes, lay, fixings, result):
    """tray_shape.choose() in a hollow with the board's shape, or None if that is a rectangle or the batteries do not fit."""
    board = board_shape.shape_of(outline)
    if not board:
        return None
    found = None
    try:
        hollow = board_shape.around(board, sizes.beside + (tray_shape.MAX_SAG if p.in_one and board.curved else 0.0), p, (p.length_total, p.width_total))
        found = tray_shape.choose(p, sizes, lay, fixings, hollow, outline.BoundBox.Center)
    except CaseError:
        pass  # too narrow somewhere
    if found:
        result.shape = hollow
    else:
        result.warnings.append("The batteries do not fit inside the board's shape, so the case is a rectangle around both.")
    return found


def _note_position(p, place, result):
    if p.rotation is not None:
        for name, wanted, got in (("X", p.x, place.x), ("Y", p.y, place.y)):
            if abs(wanted - got) > 1e-6:
                result.warnings.append(f"Tray {name} is limited to {got:.2f} mm, or the tray would not fit; a larger case gives more room.")


def _heights(p, sizes, lay, result):
    """(split height, room under the lid) at least; the Levels go into the result."""
    shell, c, e = p.shell, p.shell.clearance, p.shell.engagement
    under, plate = p.under, p.under + p.floor
    floor = plate + result.raised
    walls = floor + battery_levels(p.cells, lay).top
    tooth_at = plate + sizes.height
    ridge = tooth_at + 0.3 + e + 0.1
    result.levels = Levels(under, floor, walls, tooth_at, ridge)

    least = ridge + c + e + 0.2 if result.fingers else plate + 0.2
    split = max(least, floor + lay.axis)
    if shell.hooks and (shell.slots or shell.slots_inside):
        split = max(split, walls + 0.2)  # as it opens, the lid's back tips inward
    if p.split:
        if p.split < least - 1e-6:
            result.warnings.append(f"Split height cannot be {p.split:g} mm; {round_up(least):.2f} mm is the least with these parameters.")
        split = max(least, p.split)
    return split, max(floor + lay.ceiling, walls + 0.2)


# --------------------------------------------------------------------------
# In the base
# --------------------------------------------------------------------------


def _in_base(p, sizes, result):
    """(ribs, ridges and posts to add to the base, holes to cut into them)"""
    room, lev, adds, cuts = result.room, result.levels, [], []
    for spot in result.ribs:
        half = spot.width / 2 + 0.1
        root = spot.wall.root
        profile = [(root, -0.2), (sizes.rib, -0.2), (sizes.rib, lev.tray), (root, lev.tray)]
        adds.append(spot.wall.prism(profile, spot.middle - half, spot.middle + half))
    for spot in result.fingers:
        half = spot.width / 2 - 0.3
        profile = tooth(spot.wall.root, p.shell.clearance + p.shell.engagement, lev.ridge)
        adds.append(spot.wall.prism(profile, spot.middle - half, spot.middle + half))
    root = p.shell.bed / 2  # inside the bottom, so that the posts merge with it
    for f in result.fixings:
        if f.post:
            adds.append(post(p, f, room))
            cuts += post_holes(p, f, room)
    for h in result.holders:
        front, x, y = h.off + h.half, h.hole.x, h.hole.y
        wall, ends = h.spot.wall, (h.spot.middle - h.half, h.spot.middle + h.half)
        column = wall.prism([(wall.root, root), (front, root), (front, lev.tray), (wall.root, lev.tray)], *ends)
        adds.append(column.common(wall.prism(on_slope(wall.root, front, lev.tray - h.insert_length - 1 - SHELF, lev.tray), *ends)))
        cuts.append(cylinder(x, y, lev.tray - h.insert_length - 1, lev.tray + 1, h.insert_hole / 2))
        cuts.append(cylinder(x, y, lev.tray - h.deep, lev.tray + 1, h.bore))
    return adds, cuts


# --------------------------------------------------------------------------
# Spacers, and what to look at
# --------------------------------------------------------------------------


def _spacer(p, f):
    low = p.below + p.thickness
    return cylinder(f.hole.x, f.hole.y, low, p.under, f.outer).cut(cylinder(f.hole.x, f.hole.y, low, p.under, f.inner))


# --------------------------------------------------------------------------
# Notes about what may not fit
# --------------------------------------------------------------------------


def _advise(p, outline, place, result):
    notes = [
        _raised_note(p, place, result.raised),
        *length_notes(p, result.fixings),
        beneath_note(p, result.fixings),
        *edge_notes(p, outline, result.fixings, result.room),
        _tab_note(p, result),
    ]
    result.warnings += [note for note in notes if note]


def _raised_note(p, place, raised):
    if raised <= 0:
        return None
    f = place.culprit
    text = f"The batteries are raised {raised:.1f} mm to make room for the {f.held} at {f.hole} below them."
    over = 0.0 if f.down or p.route == THROUGH else f.tip - f.top
    if over > 0.3:
        shorter = [v for v in LENGTHS if v < f.length and v - f.least - p.thickness > 0]
        if shorter:
            above = shorter[-1] - f.least - p.thickness
            text += f" Its screw ends {over:.1f} mm above it; with {above:.1f} mm from board to tray, {shorter[-1]} mm screws would do."
    return text


def _tab_note(p, result):
    below = p.cells.tab_length - result.layout.seat - (result.levels.floor - result.levels.tray)
    if p.cells.tab_length > 0 and below + 1.0 > p.above:
        return f"The solder tabs reach {below:.1f} mm below the tray and may touch the board."
    return None
