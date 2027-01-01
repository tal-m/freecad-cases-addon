# SPDX-License-Identifier: MIT
"""A case from a sketch: around an outline, a circuit board, or a board inside an outline, with batteries or without.

This is the one with the batteries in a tray above the board, or above the free space in an empty case.
For both upright in a deep base see upright, for batteries beside the board board_beside, for only batteries battery_case, and for none without_batteries.

From the bottom up: the floor of the base, the board, loose spacers, the tray with the batteries,
and the lid.  One screw per mounting hole clamps them, along one of the ROUTES.  Either board and
tray are one unit, which stands on ribs in the base and is held down by spring fingers on the tray,
by screws at the walls, or only by the lid.  Or the board stands on posts in the base, and the same screws hold
everything in the case.  A tray without a board is held like such a unit.

The frame is that of the drawing, with z = 0 on the floor inside the base.
"""

from dataclasses import replace

import FreeCAD as App
import Part

from ..basics.notes import TILT, Note
from ..basics.outline import Outline, Rect, rect_around
from ..basics.screws import BEYOND, SHELF, counted
from ..basics.snaps import tooth
from ..basics.solids import (
    FAR, UP, V, CaseError, block, cylinder, finished, fused, need, need_not_negative, need_positive, on_slope, placeholder, round_up, turned, without,
)
from ..closures import enclosure
from ..closures.hinges import touches_as_it_opens
from . import battery_case, battery_inside, board_beside, board_faces, board_shape, tray, tray_place, tray_shape, unit, upright, without_batteries
from .board_parts import beside_board, beyond_edge, contents, hardware, post, post_holes
from .board_shape import filled, to_edge
from .boards import ALONE, LYING, STACKED, TWO_LIDS, UNIT, UPRIGHT, BoardResult
from .heights import base_and_lid

BEHIND = 2.0  # room behind an opening
GRIP_WIDTH = 2.0  # of a ridge that squeezes the tray
TOO_TIGHT = 0.4  # squeeze per side
PAD_LENGTH, PAD_WIDTH = 10.0, 2.5  # of what keeps the tray down in the lid


def build(drawing, p):
    """The BoardResult for a Drawing."""
    if not drawing.board:
        p = replace(p, below=0.0, thickness=0.0, route=UNIT)
    result = BoardResult(sides=drawing.edges, tray=placeholder(), spacers=Part.makeCompound([]), contents=Part.makeCompound([]))
    _check(drawing, p, result)
    p = replace(p, shell=replace(p.shell, crowded=bool(drawing.board) or p.layout != ALONE))
    builders = {STACKED: _stacked, UPRIGHT: upright.build, ALONE: without_batteries.build, LYING: battery_case.build}
    p = builders.get(p.layout, board_beside.build)(drawing, p, result)
    result.below = p.below
    result.stand = result.stand or App.Placement(V(0, 0, -p.below), App.Rotation())
    if not result.size:
        whole = enclosure.outside(result.room, result.shell)
        result.size = whole.wide, whole.high, enclosure.height(result.shell)
    if not drawing.outline:
        for name, wanted, least in (("length", p.length_total, result.size[0]), ("width", p.width_total, result.size[1])):
            result.note_least(f"The case {name}", wanted, least, "for what is inside and the closure")
    result.faces = board_faces.faces(drawing, p, result)

    ears = result.ears(p.shell.slots_inside) if p.shell.hinged else []
    if result.battery_box and p.battery_shell.hinged:
        ears += result.battery_box.ears(p.battery_shell.slots_inside, result.turn)
    enclosure.trim(result, whole=p.layout != TWO_LIDS, ears=ears)
    result.whole = _whole(p, result)
    return result


def _whole(p, result):
    """Length, width and height of the closed case with everything that stands out."""
    parts = [result.base]
    if not p.shell.lidless:
        parts.append(result.lid)
    if p.layout == TWO_LIDS:
        parts.append(result.battery_lid)
    if p.shell.clips or p.shell.latches:
        parts += [turned(result.clip, placement) for placement in result.clip_placements]
    box = Part.makeCompound(parts).optimalBoundingBox(False)
    return box.XLength, box.YLength, box.ZLength


def _check(drawing, p, result):
    need(drawing.shape or p.layout == LYING, "Choose a sketch for the outline or the board, or the layout with only batteries on the bottom.")
    need(not drawing.board or p.layout != LYING, "With a board, the batteries cannot be on the bottom; choose another layout.")
    need_positive(Side_wall_thickness=p.shell.side)
    need_not_negative(
        Insert_hole=p.insert_hole, Insert_length=p.insert_length, Screw_length=p.screw_length, Spacer_diameter=p.spacer,
        Split_height=p.split, Case_length=p.length_total, Case_width=p.width_total, Case_height=p.height_total,
        Holding_screw_diameter=p.holder, Screw_diameter=p.screw, Squeeze_per_side=p.squeeze or 0.0,
        Nut_clearance=p.shell.nut_clearance,
    )
    if p.ribs_only and p.squeeze > TOO_TIGHT:
        result.warnings.append(f"With {p.squeeze:g} mm of squeeze per side, the board and batteries may be too hard to put in and take out; 0.1 to 0.3 mm is usual.")
    need(p.trayless or p.floor >= 2 * p.shell.layer - 1e-6, "Tray thickness must be at least two layers.")
    if p.layout == STACKED and p.in_one and not p.holder and not p.ribs_only:
        need_positive(Snap_engagement=p.shell.engagement)
    if p.layout == UPRIGHT:
        need(drawing.board, "Only a board can stand upright: choose a sketch for it, or another layout.")
        need(drawing.plan or not drawing.outline, "Around a board that stands upright, the outline must be on a plane that is perpendicular to the board's sketch.")
        need(p.ribs_only, "An upright board has to be one unit with the tray, and only ribs can hold it.")
    else:
        need(not drawing.plan, f"The outline is perpendicular to the board, so the board stands in the case: choose the layout {UPRIGHT}.")
    if p.layout == TWO_LIDS:
        need(not drawing.outline, "With a separate battery lid the case is made of two boxes, so it cannot follow an outline.")
        need(board_beside.fits_beside_lid(p.shell), "There is no room for this closure between the two lids; choose another one.")
    if not drawing.board:
        if p.layout != LYING:
            need_positive(Free_height=p.above)
        need(not p.beside, "Batteries beside a board need one: choose a sketch for the board, or another layout.")
        return
    need_positive(Board_thickness=p.thickness, Board_to_bottom=p.below, Board_to_tray=p.above)
    need(drawing.holes, "The board sketch needs a circle for each mounting hole.")
    if len(drawing.holes) < 3:
        result.warnings.append(Note(TILT, f"The board has only {counted(len(drawing.holes), 'mounting hole')}, so it may tilt."))
    if drawing.outline and not drawing.plan:
        board = Outline(drawing.board).face
        need(board.cut(Outline(drawing.outline).face).Area < 1e-3 * board.Area, "The board must be inside the outline.")


def _stacked(drawing, p, result):
    shell = p.shell
    p = unit.prepare(drawing, p, result)
    lay, fixings = result.layout, result.fixings
    sizes = tray_place.Sizes(p)
    place, result.ribs, held = _in_shape(drawing, p, sizes, lay, result) or _around_openings(
        lambda p: tray_place.choose(p, sizes, lay, fixings, drawing.board.BoundBox, result), p, result
    )
    if sizes.holder:
        result.holders = [sizes.holder.at(spot) for spot in held]
    elif p.ribs_only:
        result.grips = held
    else:
        result.fingers = held
    _note_position(p, place, result)
    result.rotation, result.offset, result.raised, result.inside = place.rotation, (place.x, place.y), place.needed, place.inside
    centre = drawing.middle
    split, high, limit = _heights(p, sizes, lay, result)
    turn = App.Rotation(UP, place.rotation)
    result.turn = App.Placement(V(centre.x + place.x, centre.y + place.y, result.levels.floor) - turn.multVec(lay.inside.centre), turn)

    if not result.shape:  # posts for the lid's screws keep out of the contents; a case with a shape keeps to its outline, whatever is in it
        taken = _contents(p, sizes, rect_around(drawing.board), result)
        shell = replace(place.shell, contents=taken, least_size=(p.length_total, p.width_total))
    for_lid = base_and_lid(result.room, shell, split, high, p, result, limit=limit)
    adds, cuts = _in_base(p, sizes, result)
    result.base = finished(without(fused(result.base, adds), cuts), "base")
    if p.ribs_only:
        _keep_down(p, result)
    screws = fixings + result.holders
    result.tray = tray.build(p, sizes, lay, screws, result)
    result.contacts = battery_inside.needed(p.cells, lay)
    unit.advise(p, drawing.board, place, result)
    result.spacers = Part.makeCompound(unit.spacers(p, fixings))
    result.contents = contents(p, drawing.board, battery_inside.contents(p.cells, lay), screws, result)
    if sizes.free and shell.hinged:
        _note_opening(result)
    result.hardware = hardware(screws, for_lid)
    return p


def _contents(p, sizes, board, result):
    """Rects of what is inside, seen from above."""
    lay = result.layout
    taken = [board, lay.inside.around(p.cells.side).turned(result.turn)]
    for f in result.fixings:
        taken.append(Rect(f.hole.x, f.hole.x, f.hole.y, f.hole.y).around(max(f.boss, f.outer, f.post)))
    for q in p.blocked:  # and openings, that screws must not be behind
        corner = q.inner - q.out * max(0.0, p.shell.side + BEHIND - q.deep)
        taken.append(Rect(*sorted((q.outer.x, corner.x)), *sorted((q.outer.y, corner.y))))
    for spot in [*result.ribs, *result.fingers, *result.grips, *(h.spot for h in result.holders)]:
        wall, half = spot.wall, spot.width / 2 + 0.6
        a, b = wall.point(spot.middle - half, 0, 0), wall.point(spot.middle + half, sizes.across, 0)
        taken.append(Rect(min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y)))
    return taken


def _in_shape(drawing, p, sizes, lay, result):
    """tray_shape.choose() in a hollow with the shape of the drawing, or None if the case is a rectangle.

    That is so around a rectangular board, or if the batteries do not fit inside the shape of the board."""
    fixings, given = result.fixings, drawing.outline is not None
    beside = sizes.beside
    if not given:
        board = board_shape.shape_of(drawing.board)
        beside += tray_shape.MAX_SAG if p.in_one and board and board.curved else 0.0
        beside = max(beside, beside_board(sizes.clear, beyond_edge(drawing.board, fixings)))
    else:
        for f in fixings:
            missing = f.widest + sizes.clear - board_shape.to_wire(f.hole, drawing.outline)
            what = "smaller spacers or " if f.outer > f.head / 2 else ""
            need(missing <= 1e-6, f"What is around the screw at {f.hole} does not fit beside the wall. Use {what}an outline that is {round_up(missing, 10):.1f} mm larger there.")
    try:
        hollow = board_shape.room_around(drawing, p, beside)
        if not hollow:
            return None
        found = _around_openings(
            lambda p: tray_shape.choose(p, sizes, lay, fixings, hollow, drawing.middle, result.warnings, drawing.board if given else None), p, result
        )
    except CaseError as exc:
        if given:
            raise
        result.warnings.append(f"{exc} So the case does not follow the board's shape, but is a rectangle around both.")
        return None
    result.shape = hollow
    return found


def _around_openings(choose, p, result):
    """What choose() finds for the parameters, if there is no other way with something behind an opening."""
    if p.blocked:
        try:
            return choose(p)
        except CaseError:
            p = replace(p, blocked=())
            found = choose(p)
            if found[1] or found[2]:
                result.warnings.append(
                    "The openings leave no other place for the ribs and snaps that hold the tray, so something is behind an opening. "
                    "Move the opening, or make the case larger."
                )
            return found
    return choose(p)


def _note_position(p, place, result):
    if p.rotation is not None:
        for name, wanted, got in (("X", p.x, place.x), ("Y", p.y, place.y)):
            if abs(wanted - got) > 1e-6:
                result.warnings.append(f"Tray {name} is limited to {got:.2f} mm, or the tray would not fit; a larger case gives more room.")


def _heights(p, sizes, lay, result):
    """(split height, room under the lid, limit of the split height for base_and_lid()) at least; the Levels go into the result."""
    shell, limit = p.shell, None
    floor = p.under + p.floor + result.raised
    walls = floor + lay.walls
    result.levels = unit.Levels(p.under, floor, walls)

    split = max(sizes.usual, floor + lay.axis)
    if shell.slots or shell.slots_inside:
        split = max(split, walls + 0.2)  # as it opens, the lid's back tips inward
    if p.split and not shell.full_height:
        if p.split < sizes.least - 1e-6:
            why = ", so that the base's ribs hold the tray" if p.ribs_only else ", so that the base reaches up to the board" if p.below else ""
            limit = sizes.least, why
        split = sizes.split
    return split, max(floor + lay.ceiling, walls + (unit.ABOVE if p.ribs_only else 0.2)), limit


# --------------------------------------------------------------------------
# In the base
# --------------------------------------------------------------------------


def _in_base(p, sizes, result):
    """(ribs, ridges and posts to add to the base, holes to cut into them)"""
    adds, cuts = [_squeezing(p, spot, result.room) for spot in result.grips], []
    rim = result.shell.split_height if sizes.free else FAR  # what is higher stands beside the lid's wall
    for spot in result.ribs:
        half = spot.width / 2 + 0.1
        profiles = _hooked_rib(p, sizes, spot.wall.root) if sizes.hooked else [_plain_rib(p, sizes, spot.wall.root, rim)]
        adds += [spot.wall.prism(profile, spot.middle - half, spot.middle + half) for profile in profiles]
    adds += [_ridge(p, sizes, spot, result.shell.split_height) for spot in result.fingers]
    for f in result.fixings:
        if f.post:
            adds.append(post(p, f, result.room))
            cuts += post_holes(p, f, result.room)
    for holder in result.holders:
        solid, holes = _holder_post(p, holder, rim)
        adds.append(solid)
        cuts += holes
    return adds, cuts


def _off_lid(p):
    """How far what goes up beside the lid's wall is from it."""
    return p.shell.clearance + 0.1


def _plain_rib(p, sizes, root, rim):
    """Profile of a rib that the tray stands on; above the base's rim it is free of the wall."""
    profile = [(root, -0.2), (sizes.rib, -0.2), (sizes.rib, p.under)]
    off = _off_lid(p)
    return [*profile, *([(off, p.under), (off, rim), (root, rim)] if rim < p.under else [(root, p.under)])]


def _hooked_rib(p, sizes, root):
    """Profiles of a rib that the tray's edge stands on, and that is a spring with a hook over that edge."""
    c, e, tray, edge, front = p.shell.clearance, p.shell.engagement, p.under, sizes.edge, sizes.rib
    top = sizes.hook + c + e
    spring = [
        (root, -0.2), (edge, -0.2), (edge, sizes.hook - c - e), (edge + c + e, sizes.hook), (edge, top), (sizes.behind, top),
        (sizes.behind, sizes.root), (root, sizes.root),
    ]
    return [spring, on_slope(edge - 0.3, front, tray - 0.6, tray)]


def _ridge(p, sizes, spot, top):
    """What a spring finger of the tray snaps below.  top: of the wall"""
    wall, half = spot.wall, spot.width / 2 - 0.3
    ridge = wall.prism(tooth(wall.root, p.shell.clearance + p.shell.engagement, sizes.ridge), spot.middle - half, spot.middle + half)
    if wall.sag:  # it goes further into a curved wall, and so also higher, but not into the lid
        ridge = ridge.common(wall.prism([(-FAR, -1), (FAR, -1), (FAR, top), (-FAR, top)], spot.middle - half - 1, spot.middle + half + 1))
    return ridge


def _squeezing(p, spot, room):
    """A ridge that presses on the tray's edge."""
    wall, half = spot.wall, GRIP_WIDTH / 2
    back = to_edge(wall.point(spot.middle, 0, 0), room) if wall.sag else 0.0  # of a curved wall behind its line
    tip = p.shell.clearance + p.squeeze - back
    return wall.prism(unit.squeezing(wall.root, tip, p.under - 0.3, p.under + p.floor + 0.2, -back), spot.middle - half, spot.middle + half)


def _keep_down(p, result):
    """Pads in the lid, just above the corners of the walls around the batteries."""
    shell, low = result.shell, result.levels.walls + unit.ABOVE
    unit.note_play(p, result, result.levels.walls)
    if shell.sideways or shell.lidless or shell.total_height < low + 2 * shell.layer:
        return
    r, pads = result.layout.inside, []
    wide = max(PAD_WIDTH, p.cells.side)
    for x in (r.x0 + 1, r.x1 - 1 - PAD_LENGTH):
        pads += [block(x, x + PAD_LENGTH, y, y + wide, low, shell.total_height + 0.2) for y in (r.y0 - wide, r.y1)]
    edge = shell.parting + result.lip_height + unit.ABOVE  # what is lower goes into the base
    space = filled(result.room, shell.side / 3, edge, FAR).fuse(filled(result.room, -shell.clearance, -FAR, edge + 1))
    result.lid = finished(result.lid.fuse([turned(pad, App.Placement(V(result.turn.Base.x, result.turn.Base.y, 0), result.turn.Rotation)).common(space) for pad in pads]), "lid")


def _holder_post(p, h, rim):
    """(the post at a wall for a screw that holds the tray, holes in it)"""
    front, top, x, y = h.off + h.half, p.under, h.hole.x, h.hole.y
    wall, ends = h.spot.wall, (h.spot.middle - h.half, h.spot.middle + h.half)
    in_floor, below_insert = p.shell.bed / 2, top - h.insert_length - BEYOND
    column = wall.prism([(wall.root, in_floor), (front, in_floor), (front, top), (wall.root, top)], *ends)
    if rim < top:  # it cannot hang on the lid, so it stands on the bottom
        off = _off_lid(p)
        solid = column.cut(wall.prism([(wall.root - 1, rim), (off, rim), (off, top + 1), (wall.root - 1, top + 1)], *ends))
    else:
        solid = column.common(wall.prism(on_slope(wall.root, front, below_insert - SHELF, top), *ends))
    return solid, [cylinder(x, y, below_insert, top + 1, h.insert_hole / 2), cylinder(x, y, top - h.deep, top + 1, h.bore)]


def _note_opening(result):
    """Whether the hinged lid touches what is inside as it opens."""
    if touches_as_it_opens(result, result.lid, Part.makeCompound([result.tray, result.spacers, result.contents]), (3, 8, 15, 25, 40, 60)):
        result.warnings.append("The lid touches what is inside as it opens; a higher split, a larger case or another hinge side helps.")
