# SPDX-License-Identifier: MIT
"""A case without batteries: empty, or with a circuit board that is screwed onto posts in the base or in the lid.

Posts in the lid are built as if the lid were a base, and then turned over: its ceiling is the floor there.
"""

from dataclasses import replace

import FreeCAD as App

from . import enclosure
from .board_parts import BESIDE_BOARD, base_and_lid, contents, edge_notes, hardware, length_notes, post, post_holes, space_for_posts
from .board_shape import room_around, to_edge
from .boards import POSTS, Fixing
from .outline import rect_around
from .solids import UP, V, finished, need, turned

ABOVE_LIP = 0.3  # from the lip on the base's rim to a post on the lid's wall
BESIDE_HEAD = 1.5  # room beside a screw head for it to swing past the base's rim
STEPS = (1, 2, 3, 5, 8, 12, 20, 30, 45)  # degrees by which a lid is opened to see whether the board stays clear of the base


def build(drawing, p, result):
    """The result; its height above the floor to the board, if that is on the lid, may be more than asked for."""
    p = replace(p, route=POSTS, holder=0.0)
    need(not p.on_lid or not (p.shell.sideways or p.shell.lidless), "Only a lid that lifts or turns can carry the board; choose another closure.")
    seen = _from_the_lid(p) if p.on_lid else p  # as the posts see it
    result.fixings = [Fixing(hole, seen) for hole in drawing.holes]
    shell = p.shell
    result.shape = room_around(drawing, p, shell.clearance + BESIDE_BOARD)
    if result.shape:
        result.inside = result.shape.bounds
    else:
        result.inside, shell = _room(drawing.board, p)

    high = max(p.under, p.height_total - enclosure.height(replace(shell, total_height=0.0)))
    low = high - p.above - p.thickness if p.on_lid else p.below  # of the board
    # When a hinged lid turns, a board on it must not hang into the base, nor one in the base stand up into the lid.
    heads = _heads_at_walls(result) if shell.hooks else 0.0
    if not drawing.board:
        split = round(high / 2 / shell.layer) * shell.layer
    elif p.on_lid and shell.hooks:
        split = low - heads
    else:
        split = low + p.thickness + heads
    for_lid = base_and_lid(result.room, shell, p.split or split, high, p, result)
    if drawing.board:
        p = _add_posts(drawing.board, p, seen, result)
    elif result.shell.total_height > high + 1e-6:
        result.warnings.append(f"The inside is {result.shell.total_height:.4g} mm high instead of {high:.4g} mm, to make room for the closure.")
    result.hardware = hardware(result.fixings, for_lid)
    return p


def _add_posts(board, p, seen, result):
    """Screw the board to the base or the lid; returns the parameters with the board where it is then."""
    made = result.shell
    wall = made.total_height - made.parting - made.lip - ABOVE_LIP if p.on_lid else made.parting
    space = space_for_posts(result.room, p.shell, wall)
    posts = [post(seen, f, result.room, lambda _side, bracket: bracket.BoundBox.ZMax <= wall + 1e-6).common(space) for f in result.fixings]
    cuts = [cut for f in result.fixings for cut in post_holes(seen, f, result.room)]
    result.contents = contents(seen, board, None, result.fixings, result)
    if p.on_lid:
        over = lambda shape: shape.mirror(V(0, 0, made.total_height / 2), UP)
        posts, cuts, result.contents = [over(s) for s in posts], [over(s) for s in cuts], over(result.contents)
        p = replace(p, below=made.total_height - p.above - p.thickness)  # extra height is between the board and the bottom
        result.lid = finished(result.lid.fuse(posts).cut(cuts), "lid")
    else:
        result.base = finished(result.base.fuse(posts).cut(cuts), "base")
    result.warnings += [*length_notes(seen, result.fixings), *edge_notes(seen, board, result.fixings, result.room), *_notes(p, result)]
    return p


def _from_the_lid(p):
    """The same, with the lid as the bottom."""
    return replace(p, below=p.above, above=p.below, shell=replace(p.shell, bottom=p.shell.top, top=p.shell.bottom))


def _room(board, p):
    """(Rect of the hollow, parameters of base and lid)"""
    board = rect_around(board).around(p.shell.clearance + BESIDE_BOARD)
    shell = enclosure.pinned(board, p.shell)
    least = enclosure.outside(board, shell)
    whole = least.at_least(p.length_total, p.width_total)
    along, across = (whole.wide - least.wide) / 2, (whole.high - least.high) / 2
    return board.grown(along, along, across, across), replace(shell, contents=[board], least_size=(p.length_total, p.width_total))


def _heads_at_walls(result):
    """Height of the screw heads that are close to a wall."""
    gaps = [to_edge(f.hole, result.room) - f.head / 2 for f in result.fixings]
    return max((f.head_height for f, gap in zip(result.fixings, gaps) if gap < BESIDE_HEAD), default=0.0)


def _notes(p, result):
    head, free = max(f.head_height for f in result.fixings), p.below if p.on_lid else p.above
    if head + 0.3 > free + 1e-6:
        other = "bottom" if p.on_lid else "lid"
        yield f"The screw heads are {head:.3g} mm high, too much for the {free:g} mm between the board and the {other}."
    if p.on_lid and p.shell.hooks and any(_opened(result, step).common(result.base).Volume > 0.05 for step in STEPS):
        yield "The board touches the base while the lid opens; use a lower split height, or more height below the board."


def _opened(result, step):
    """What hangs on a hinged lid, when that is open by this angle."""
    motion = result.lid_motion
    return turned(result.contents, motion * App.Placement(V(), App.Rotation(UP, step)) * motion.inverse())
