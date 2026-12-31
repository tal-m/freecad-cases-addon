# SPDX-License-Identifier: MIT
"""A case from a sketch: around an outline, a circuit board, or a board inside an outline, with batteries or without.

This is the one with the batteries in a tray above the board, or above the free space in an empty case.
For batteries beside the board see board_beside, for only batteries battery_case, and for none without_batteries.

From the bottom up: the floor of the base, the board, loose spacers, the tray with the batteries,
and the lid.  One screw per mounting hole clamps them, along one of the ROUTES.  Either board and
tray are one unit, which stands on ribs in the base and is held down by spring fingers on the tray
or by screws at the walls.  Or the board stands on posts in the base, and the same screws hold
everything in the case.  A tray without a board is held like such a unit.

The frame is that of the drawing, with z = 0 on the floor inside the base.
"""

from dataclasses import dataclass, replace

import FreeCAD as App
import Part

from . import battery_case, battery_inside, board_beside, board_faces, board_shape, enclosure, tray, tray_place, tray_shape, without_batteries
from .battery_layout import Layout
from .board_parts import base_and_lid, beneath_note, contents, edge_notes, hardware, length_notes, post, post_holes
from .boards import ALONE, LYING, STACKED, THROUGH, TWO_LIDS, UNIT, BoardResult, Fixing
from .notes import RAISED, TILT, Note
from .outline import Outline, Rect, rect_around
from .screws import BEYOND, LENGTHS, SHELF, counted
from .snaps import tooth
from .solids import FAR, UP, V, CaseError, cylinder, finished, fused, need, need_not_negative, need_positive, on_slope, placeholder, round_up, turned, without


BEHIND = 2.0  # room behind an opening


@dataclass
class Levels:
    """Heights above the floor of the case."""

    tray: float  # its underside
    floor: float  # below the batteries
    walls: float  # top of the tray's walls
    tooth: float  # of the spring fingers
    ridge: float  # that they snap below, on the base


def build(drawing, p):
    """The BoardResult for a Drawing."""
    if not drawing.board:
        p = replace(p, below=0.0, thickness=0.0, route=UNIT)
    result = BoardResult(sides=drawing.edges, tray=placeholder(), spacers=Part.makeCompound([]), contents=Part.makeCompound([]))
    _check(drawing, p, result)
    p = replace(p, shell=replace(p.shell, crowded=bool(drawing.board) or p.layout != ALONE))
    builders = {STACKED: _stacked, ALONE: without_batteries.build, LYING: battery_case.build}
    p = builders.get(p.layout, board_beside.build)(drawing, p, result)
    result.below = p.below
    if not result.size:
        whole = enclosure.outside(result.room, result.shell)
        result.size = whole.wide, whole.high, enclosure.height(result.shell)
    result.faces = board_faces.faces(drawing, p, result)

    ears = result.ears(p.shell.slots_inside) if p.shell.hooks else []
    if result.battery_box and p.battery_shell.hooks:
        ears += result.battery_box.ears(p.battery_shell.slots_inside, result.turn)
    enclosure.trim(result, whole=p.layout != TWO_LIDS, ears=ears)
    return result


def _check(drawing, p, result):
    need(drawing.shape or p.layout == LYING, "Choose a sketch for the outline or the board, or the layout with only batteries on the bottom.")
    need(not drawing.board or p.layout != LYING, "With a board, the batteries cannot be on the bottom; choose another layout.")
    need_positive(Side_wall_thickness=p.shell.side)
    need_not_negative(
        Insert_hole=p.insert_hole, Insert_length=p.insert_length, Screw_length=p.screw_length, Spacer_diameter=p.spacer,
        Split_height=p.split, Case_length=p.length_total, Case_width=p.width_total, Case_height=p.height_total,
        Holding_screw_diameter=p.holder, Screw_diameter=p.screw,
        Nut_clearance=p.shell.nut_clearance,
    )
    need(p.floor >= 2 * p.shell.layer - 1e-6, "Tray thickness must be at least two layers.")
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
    if drawing.outline:
        board = Outline(drawing.board).face
        need(board.cut(Outline(drawing.outline).face).Area < 1e-3 * board.Area, "The board must be inside the outline.")


def _stacked(drawing, p, result):
    n, shell = p.shell.nozzle, p.shell
    p = replace(
        p,
        cells=p.cells.within(shell, side=max(1.2, 3 * n), bottom=p.floor, floor=p.floor),
    )
    lay = Layout(p.cells, result.warnings)
    fixings = [Fixing(hole, p) for hole in drawing.holes]
    result.cells, result.layout, result.fixings = p.cells, lay, fixings

    sizes = tray_place.Sizes(p)
    place, result.ribs, held = _in_shape(drawing, p, sizes, lay, result) or _around_openings(
        lambda p: tray_place.choose(p, sizes, lay, fixings, drawing.board.BoundBox, result), p, result
    )
    if sizes.holder:
        result.holders = [sizes.holder.at(spot) for spot in held]
    else:
        result.fingers = held
    _note_position(p, place, result)
    result.rotation, result.offset, result.raised, result.inside = place.rotation, (place.x, place.y), place.needed, place.inside
    centre = drawing.middle
    heights = _heights(p, sizes, lay, result)
    turn = App.Rotation(UP, place.rotation)
    result.turn = App.Placement(V(centre.x + place.x, centre.y + place.y, result.levels.floor) - turn.multVec(lay.inside.centre), turn)

    if not result.shape:
        taken = _contents(p, sizes, rect_around(drawing.board), result)
        shell = replace(place.shell, contents=taken, least_size=(p.length_total, p.width_total))
    for_lid = base_and_lid(result.room, shell, *heights, p, result)
    adds, cuts = _in_base(p, sizes, result)
    result.base = finished(without(fused(result.base, adds), cuts), "base")
    screws = fixings + result.holders
    result.tray = tray.build(p, sizes, lay, screws, result)
    result.contacts = battery_inside.needed(p.cells, lay)
    _advise(p, drawing.board, place, result)
    result.spacers = Part.makeCompound([_spacer(p, f) for f in fixings])
    result.contents = contents(p, drawing.board, battery_inside.contents(p.cells, lay), screws, result)
    if sizes.free and shell.hooks:
        _note_opening(result)
    result.hardware = hardware(screws, for_lid)
    return p


def _contents(p, sizes, board, result):
    """Rects of what is inside, seen from above."""
    lay, zone = result.layout, max(sizes.zone, sizes.beside)
    taken = [board, lay.inside.around(p.cells.side).turned(result.turn)]
    for f in result.fixings:
        taken.append(Rect(f.hole.x, f.hole.x, f.hole.y, f.hole.y).around(max(f.boss, f.outer, f.post)))
    for q in p.blocked:  # and openings, that screws must not be behind
        corner = q.inner - q.out * max(0.0, p.shell.side + BEHIND - q.deep)
        taken.append(Rect(*sorted((q.outer.x, corner.x)), *sorted((q.outer.y, corner.y))))
    for spot in [*result.ribs, *result.fingers, *(h.spot for h in result.holders)]:
        wall, half = spot.wall, spot.width / 2 + 0.6
        a, b = wall.point(spot.middle - half, 0, 0), wall.point(spot.middle + half, zone, 0)
        taken.append(Rect(min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y)))
    return taken


def _in_shape(drawing, p, sizes, lay, result):
    """tray_shape.choose() in a hollow with the shape of the drawing, or None if the case is a rectangle.

    That is so around a rectangular board, or if the batteries do not fit inside the shape of the board."""
    fixings, given = result.fixings, drawing.outline is not None
    beside = sizes.beside
    if p.in_one and not given:
        board = board_shape.shape_of(drawing.board)
        beside += tray_shape.MAX_SAG if board and board.curved else 0.0
    try:
        hollow = board_shape.room_around(drawing, p, beside)
        if not hollow:
            return None
        found = _around_openings(
            lambda p: tray_shape.choose(p, sizes, lay, fixings, hollow, drawing.middle, result.warnings, drawing.board if given else None), p, result
        )
    except CaseError:
        if given:
            raise
        result.warnings.append("The batteries do not fit inside the board's shape, so the case is a rectangle around both.")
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
    """(split height, room under the lid) at least; the Levels go into the result."""
    shell = p.shell
    floor = p.under + p.floor + result.raised
    walls = floor + lay.walls
    result.levels = Levels(p.under, floor, walls, sizes.tooth, sizes.ridge)

    split = max(sizes.usual, floor + lay.axis)
    if shell.hooks and (shell.slots or shell.slots_inside):
        split = max(split, walls + 0.2)  # as it opens, the lid's back tips inward
    if p.split and not shell.full_height:
        if p.split < sizes.least - 1e-6:
            why = ", so that the base reaches up to the board" if p.below else ""
            result.warnings.append(f"Split height cannot be {p.split:g} mm; {round_up(sizes.least):.2f} mm is the least{why}.")
        split = sizes.split
    return split, max(floor + lay.ceiling, walls + 0.2)


# --------------------------------------------------------------------------
# In the base
# --------------------------------------------------------------------------


def _in_base(p, sizes, result):
    """(ribs, ridges and posts to add to the base, holes to cut into them)"""
    room, lev, adds, cuts = result.room, result.levels, [], []
    rim = result.shell.split_height if sizes.free else FAR
    off = p.shell.clearance + 0.1  # from the lid's wall, for what goes up beside it
    for spot in result.ribs:
        half = spot.width / 2 + 0.1
        root = spot.wall.root
        if sizes.hooked:
            adds += [spot.wall.prism(q, spot.middle - half, spot.middle + half) for q in _hooked_rib(p, sizes, root)]
            continue
        profile = [(root, -0.2), (sizes.rib, -0.2), (sizes.rib, lev.tray)]
        profile += [(off, lev.tray), (off, rim), (root, rim)] if rim < lev.tray else [(root, lev.tray)]
        adds.append(spot.wall.prism(profile, spot.middle - half, spot.middle + half))
    for spot in result.fingers:
        half = spot.width / 2 - 0.3
        profile = tooth(spot.wall.root, p.shell.clearance + p.shell.engagement, lev.ridge)
        ridge = spot.wall.prism(profile, spot.middle - half, spot.middle + half)
        if spot.wall.sag:  # it goes further into a curved wall, and so also higher, but not into the lid
            top = result.shell.split_height
            ridge = ridge.common(spot.wall.prism([(-FAR, -1), (FAR, -1), (FAR, top), (-FAR, top)], spot.middle - half - 1, spot.middle + half + 1))
        adds.append(ridge)
    root = p.shell.bed / 2  # inside the bottom, so that the posts merge with it
    for f in result.fixings:
        if f.post:
            adds.append(post(p, f, room))
            cuts += post_holes(p, f, room)
    for h in result.holders:
        front, x, y = h.off + h.half, h.hole.x, h.hole.y
        wall, ends = h.spot.wall, (h.spot.middle - h.half, h.spot.middle + h.half)
        column = wall.prism([(wall.root, root), (front, root), (front, lev.tray), (wall.root, lev.tray)], *ends)
        solid = column.common(wall.prism(on_slope(wall.root, front, lev.tray - h.insert_length - BEYOND - SHELF, lev.tray), *ends))
        if rim < lev.tray:  # it cannot hang on the lid, so it stands on the bottom
            solid = column.cut(wall.prism([(wall.root - 1, rim), (off, rim), (off, lev.tray + 1), (wall.root - 1, lev.tray + 1)], *ends))
        adds.append(solid)
        cuts.append(cylinder(x, y, lev.tray - h.insert_length - BEYOND, lev.tray + 1, h.insert_hole / 2))
        cuts.append(cylinder(x, y, lev.tray - h.deep, lev.tray + 1, h.bore))
    return adds, cuts


def _hooked_rib(p, sizes, root):
    """Profiles of a rib that the tray's edge stands on, and that is a spring with a hook over that edge."""
    c, e, tray, edge, front = p.shell.clearance, p.shell.engagement, p.under, sizes.edge, sizes.rib
    top = sizes.hook + c + e
    spring = [
        (root, -0.2), (edge, -0.2), (edge, sizes.hook - c - e), (edge + c + e, sizes.hook), (edge, top), (sizes.behind, top),
        (sizes.behind, sizes.root), (root, sizes.root),
    ]
    return [spring, on_slope(edge - 0.3, front, tray - 0.6, tray)]


def _note_opening(result):
    """Whether the hinged lid touches what is inside as it opens."""
    motion, inside = result.lid_motion, Part.makeCompound([result.tray, result.spacers, result.contents])
    for angle in (3, 8, 15, 25, 40, 60):
        lid = turned(result.lid, motion * App.Placement(V(), App.Rotation(UP, angle)) * motion.inverse())
        if lid.common(inside).Volume > 0.05:
            result.warnings.append("The lid touches what is inside as it opens; a higher split, a larger case or another hinge side helps.")
            return


# --------------------------------------------------------------------------
# Spacers, and what to look at
# --------------------------------------------------------------------------


def _spacer(p, f):
    low = p.below + p.thickness
    return cylinder(f.hole.x, f.hole.y, low, p.under, f.outer).cut(cylinder(f.hole.x, f.hole.y, low, p.under, f.inner))


# --------------------------------------------------------------------------
# Notes about what may not fit
# --------------------------------------------------------------------------


def _advise(p, board, place, result):
    notes = [
        _raised_note(p, place, result.raised),
        *length_notes(p, result.fixings),
        beneath_note(p, result.fixings),
        *edge_notes(p, board, result.fixings, result.room),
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
    return Note(RAISED, text)


def _tab_note(p, result):
    below = p.cells.tab_length - result.layout.seat - (result.levels.floor - result.levels.tray)
    if p.cells.tab_length > 0 and below + 1.0 > p.above:
        return f"The solder tabs reach {below:.1f} mm below the tray and may touch the board."
    return None
