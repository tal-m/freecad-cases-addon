# SPDX-License-Identifier: MIT
"""What a case from a sketch consists of in every layout: posts for the board, what to look at, hardware and notes."""

import math
from collections import Counter

import Part

from ..basics.notes import UNCOMMON, Note
from ..basics.outline import Outline
from ..basics.screws import BEYOND, LENGTHS, bridged_hole, counted, nut_from_side
from ..basics.solids import FAR, UP, V, cylinder, on_slope, round_up, shifted, solid_on
from .board_shape import filled, to_edge, to_wire
from .boards import NUT_BELOW, POSTS, SIDES, THROUGH, Wall


# --------------------------------------------------------------------------
# Posts
# --------------------------------------------------------------------------


BESIDE_BOARD = 0.35  # room beside a board without a tray, more than the clearance
BESIDE_HEAD = 0.3  # between a screw's head or end and the bottom or lid
BESIDE = 3.0  # a post this close to a wall can hang on it


def beside_board(clearance, beyond):
    """How far the walls are from a board.  beyond: how far each spacer or screw head reaches beyond its edge"""
    return clearance + max([BESIDE_BOARD, *beyond])


def beyond_edge(board, fixings):
    """For beside_board(): at any side of the board."""
    return [f.widest - to_wire(f.hole, board) for f in fixings]


def _walls(f, room):
    """[(distance, Wall)] of the straight ones, the nearest first.  room: Rect or Outline of the room for the board"""
    if isinstance(room, Outline):
        walls = [wall for wall in map(_straight, room.lines()) if f.post <= wall.spot(f.hole)[0] <= wall.length - f.post]
    else:
        walls = [Wall.of(side, room) for side in SIDES]
    return sorted(((wall.spot(f.hole)[1], wall) for wall in walls), key=lambda w: round(w[0], 3))


def _straight(line):
    """The Wall at a side of an outline, given by its ends."""
    a, b = line
    along = (b - a).normalize()
    return Wall("", V(along.y, -along.x), (b - a).Length, a, along)


def _inward(f, room):
    """The direction away from the nearest wall, in degrees."""
    if isinstance(room, Outline):
        near = Part.Vertex(f.hole.x, f.hole.y, 0).distToShape(room.face.OuterWire)[1][0][1]
        return math.degrees(math.atan2(f.hole.y - near.y, f.hole.x - near.x))
    return _walls(f, room)[0][1].inward


def post(p, f, room, carries=lambda side, bracket: True):
    """A column that merges with the bottom or, if it takes less plastic, a bracket on a wall beside it.

    carries: whether there is a wall for a bracket on this side of the room"""
    x, y, r, root = f.hole.x, f.hole.y, f.post, p.shell.bed / 2
    column = cylinder(x, y, root, p.below, r)
    if p.route != POSTS:  # the screw comes from below
        return column
    for off, wall in _walls(f, room):
        if off > r + BESIDE:
            break
        s, _off = wall.spot(f.hole)
        solid = column.fuse(wall.prism([(-0.2, root), (off, root), (off, p.below), (-0.2, p.below)], s - r, s + r))
        bracket = solid.common(wall.prism(on_slope(-0.2, off + r, f.post_low, p.below), s - r - 1, s + r + 1))
        if carries(wall.side, bracket):
            return min((column, bracket), key=lambda q: q.Volume)
    return column


def space_for_posts(room, shell, wall, root=None):
    """Where they may be: a little into the walls, up to this height, and clear of the other part above it.

    root: how far into the walls, if not a third of them"""
    return filled(room, root or shell.side / 3, -FAR, wall).fuse(filled(room, -shell.clearance, wall - 1, FAR))


def post_holes(p, f, room):
    """For an insert in the top of the post, a nut from the side, or a screw head from below."""
    x, y, top = f.hole.x, f.hole.y, p.below + 1
    if p.route == POSTS and p.nuts:
        away = _inward(f, room)
        blind = cylinder(x, y, max(f.blind, f.tip_at - 0.5), f.nut_at, f.bore)
        return [blind, *nut_from_side(x, y, away, f.d, p.shell.nut_clearance, f.nut_at, top, f.bore, p.shell.layer, f.post + 1)]
    if p.route == POSTS:
        under_insert = p.below - f.insert_length
        return [
            cylinder(x, y, under_insert - BEYOND, top, f.insert_hole / 2),
            cylinder(x, y, max(f.blind, min(f.tip_at - 0.5, under_insert - BEYOND)), top, f.bore),
        ]
    pocket = cylinder(x, y, p.shell.bed - 1, f.head_at, f.head / 2 + 0.2)
    return bridged_hole(pocket, x, y, f.head_at, top, f.bore, p.shell.layer)


# --------------------------------------------------------------------------
# Screws, and what to look at
# --------------------------------------------------------------------------


def contents(p, board, batteries, screws, result):
    """The board, nuts below it, screws, batteries and contacts, in place.  batteries: in their own frame, or None."""
    solids, nuts = [], []
    if board:
        plate = shifted(solid_on(board, UP * p.thickness), 0, 0, p.below)
        solids.append(plate.cut([cylinder(f.hole.x, f.hole.y, p.below - 1, p.below + p.thickness + 1, f.hole.diameter / 2) for f in result.fixings]))
    if p.route == NUT_BELOW:
        for f in result.fixings:
            low = p.below - f.nut
            nuts.append(f.hexagon(f.nut_radius, low, p.below, result.inside).cut(cylinder(f.hole.x, f.hole.y, low, p.below, f.d / 2)))
    held = [] if batteries is None else [batteries.copy()]
    for shape in held:
        shape.Placement = result.turn * shape.Placement
    return Part.makeCompound([*solids, *nuts, *(screw.drawn() for screw in screws), *held])


def hardware(screws, for_lid, for_battery_lid=""):
    counts = Counter(("screw", f"M{f.d:g} x {f.length:g} mm") for f in screws) + Counter(f.part for f in screws)
    items = [counted(count, *item) for item, count in counts.items()]
    if for_lid:
        items.append(f"for the lid {for_lid}" if items or for_battery_lid else for_lid)
    if for_battery_lid:
        items.append(f"for the battery lid {for_battery_lid}")
    return ", ".join(items)


# --------------------------------------------------------------------------
# Notes about what may not fit
# --------------------------------------------------------------------------


def length_notes(p, fixings):
    """About the first screw of each kind of problem."""
    loose = next((f for f in fixings if f.loose), None)
    if loose:
        yield f"The head of an M{loose.d:g} screw may slip through the hole at {loose.hole}; use washers or larger screws."
    short = next((f for f in fixings if f.length < f.shortest - 1e-6), None)
    if short:
        yield f"The {short.length:g} mm screws are too short; at least {round_up(short.shortest):.1f} mm is needed at {short.hole}."
    to, raised = (p.foot, p.below) if p.trayless else ("tray", p.above)
    for f in fixings:
        longer = [v for v in LENGTHS if v > f.longest]
        if f.odd and longer:
            other = f"with {round_up(raised + longer[0] - f.longest):.1f} mm from board to {to}, {longer[0]} mm ones would do."
            yield Note(UNCOMMON, f"There are no common screws of {f.shortest:.1f} to {f.longest:.1f} mm; {other}")
            break


def edge_notes(p, board, fixings, room):
    """room: Rect or Outline of the room for the board."""
    if p.shell.gasket > 0 and p.route == THROUGH:
        yield "The screw holes in the bottom are not sealed."
    for f in fixings:
        if to_wire(f.hole, board) < max(f.head / 2, f.outer) - 1e-6:
            yield f"The screw head or spacer at {f.hole} reaches beyond the board's outline."
            break
    for f in fixings:
        near = to_edge(f.hole, room) - p.shell.clearance
        if near < f.across + (0.0 if f.down else p.shell.nozzle):
            trouble = "the screw head does not fit beside it" if f.down else f"the {f.held} has little plastic around it"
            yield f"The mounting hole at {f.hole} is so close to the wall that {trouble}."
            break
