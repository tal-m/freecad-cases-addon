# SPDX-License-Identifier: MIT
"""What a board case consists of in every layout: base and lid, posts for the board, what to look at, and notes."""

import math
from collections import Counter
from dataclasses import replace

import Part

from . import clips, hinges, latches, screw_posts
from .board_shape import to_edge
from .boards import NUT_BELOW, POSTS, SIDES, THROUGH, Wall
from .outline import Outline
from .screws import LENGTHS, bridged_hole, counted, nut_from_side
from .shell import fitted
from .solids import UP, V, cylinder, on_slope, round_up, shifted, solid_on


def with_lid(shell, split, room):
    """The parameters of base and lid for this height of the base's rim, and at least this much room under the lid."""
    shell = replace(shell, split_height=split)
    parting = shell.parting
    total = max(room, parting + 6 * shell.nozzle + shell.clearance - shell.top + 0.1, parting + 0.5)
    if shell.hooks and shell.slots_inside:
        total = max(total, parting + hinges.Tongue(shell).crest - shell.top)
    if shell.hooks and not (shell.spring or shell.inside_snap or shell.inside_spring):  # hung lower than the lid's edge if that is far up
        total, drop = latches.hang_beside(shell, total)
        shell = replace(shell, latch_drop=drop)
    elif shell.clips:
        total = max(total, parting + 2 * shell.nozzle - clips.Sizes(shell, shell.tab_width).bottom - shell.top + 0.01)
    elif shell.screws:
        total = max(total, parting + screw_posts.head(shell).lid - shell.top)
    return replace(shell, total_height=total)


def base_and_lid(build, shell, split, room, p, result):
    """build(their parameters), as high as the closure needs; its result goes into that of the case.

    Returns the hardware for the lid."""

    room = max(room, p.height_total - shell.bottom - shell.top)

    def grow(heights, more, total):
        return heights[0] + more, (max(heights[1], with_lid(shell, *heights).total_height) + total if total else heights[1])

    made, low = fitted(lambda heights: build(with_lid(shell, *heights)), (split, room), grow)
    least = made.shell.roof - made.shell.bed
    if 0 < p.height_total < least - 0.005:
        result.warnings.append(f"The case height cannot be {p.height_total:g} mm; {least:.1f} mm is the least with these parameters.")
    if p.split and made.shell.split_height > p.split + 1e-6 and low:
        result.warnings.append(f"Split height cannot be {p.split:g} mm; {made.shell.split_height:.2f} mm is the least for {low.reason}.")
    for name, value in vars(made).items():
        if name not in ("warnings", "hardware"):
            setattr(result, name, value)
    result.warnings += made.warnings
    return made.hardware


# --------------------------------------------------------------------------
# Posts
# --------------------------------------------------------------------------


BESIDE_BOARD = 0.35  # room beside a board without a tray, more than the clearance
BESIDE = 3.0  # a post this close to a wall can hang on it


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
            cylinder(x, y, under_insert - 0.5, top, f.insert_hole / 2),
            cylinder(x, y, max(f.blind, min(f.tip_at, under_insert) - 0.5), top, f.bore),
        ]
    pocket = cylinder(x, y, p.shell.bed - 1, f.head_at, f.head / 2 + 0.2)
    return bridged_hole(pocket, x, y, f.head_at, top, f.bore, p.shell.layer)


# --------------------------------------------------------------------------
# Screws, and what to look at
# --------------------------------------------------------------------------


def contents(p, outline, batteries, screws, result):
    """The board, nuts below it, screws, batteries and contacts, in place.  batteries: in their own frame, or None."""
    board = shifted(solid_on(outline, UP * p.thickness), 0, 0, p.below)
    board = board.cut([cylinder(f.hole.x, f.hole.y, p.below - 1, p.below + p.thickness + 1, f.hole.diameter / 2) for f in result.fixings])
    nuts = []
    if p.route == NUT_BELOW:
        for f in result.fixings:
            low = p.below - f.nut
            nuts.append(f.hexagon(f.nut_radius, low, p.below, result.inside).cut(cylinder(f.hole.x, f.hole.y, low, p.below, f.d / 2)))
    held = [] if batteries is None else [batteries.copy()]
    for shape in held:
        shape.Placement = result.turn * shape.Placement
    return Part.makeCompound([board, *nuts, *(screw.drawn() for screw in screws), *held])


def hardware(screws, for_latches, for_battery_lid=""):
    counts = Counter(("screw", f"M{f.d:g} x {f.length:g} mm") for f in screws) + Counter(f.part for f in screws)
    items = [counted(count, *item) for item, count in counts.items()]
    if for_latches:
        items.append(f"for the lid {for_latches}")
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
            yield (
                f"There are no common screws of {f.shortest:.1f} to {f.longest:.1f} mm; with "
                f"{round_up(raised + longer[0] - f.longest):.1f} mm from board to {to}, {longer[0]} mm ones would do."
            )
            break


def beneath_note(p, fixings):
    tallest = max(f.beneath for f in fixings)
    if not tallest or p.below >= tallest + 0.3 - 1e-6:
        return None
    what = f"screws and nuts stick out {tallest:.3g} mm below the board" if p.route == NUT_BELOW else f"screw heads are {tallest:.3g} mm high"
    return f"The {what}, too much for the {p.below:g} mm between the board and the bottom."


def edge_notes(p, outline, fixings, room):
    """room: Rect or Outline of the room for the board."""
    if p.shell.gasket > 0 and p.route == THROUGH:
        yield "The screw holes in the bottom are not sealed."
    for f in fixings:
        if Part.Vertex(f.hole.x, f.hole.y, 0).distToShape(outline)[0] < max(f.head / 2, f.outer) - 1e-6:
            yield f"The screw head or spacer at {f.hole} reaches beyond the board's outline."
            break
    for f in fixings:
        near = to_edge(f.hole, room) - p.shell.clearance
        if near < f.across + (0.0 if f.down else p.shell.nozzle):
            trouble = "the screw head does not fit beside it" if f.down else f"the {f.held} has little plastic around it"
            yield f"The mounting hole at {f.hole} is so close to the wall that {trouble}."
            break
