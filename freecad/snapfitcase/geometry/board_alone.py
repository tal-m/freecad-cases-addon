# SPDX-License-Identifier: MIT
"""A case for a circuit board without batteries, which is screwed onto posts in the base or in the lid.

Posts in the lid are built as if the lid were a base, and then turned over: its ceiling is the floor there.
"""

from dataclasses import replace

import FreeCAD as App
import Part

from . import board_faces, board_rim, board_shape
from .board_parts import BESIDE_BOARD, base_and_lid, contents, edge_notes, hardware, length_notes, post, post_holes
from .board_shape import to_edge
from .boards import POSTS, Fixing
from .outline import Outline, rect_around
from .solids import FAR, UP, V, block, finished, placeholder, turned

ABOVE_LIP = 0.3  # from the lip on the base's rim to a post on the lid's wall
BESIDE_HEAD = 1.5  # room beside a screw head for it to swing past the base's rim
STEPS = (1, 2, 3, 5, 8, 12, 20, 30, 45)  # degrees by which a lid is opened to see whether the board stays clear of the base


def build(outline, holes, p, named, result):
    p = replace(p, route=POSTS, holder=0.0)
    seen = _from_the_lid(p) if p.on_lid else p  # as the posts see it
    result.fixings = [Fixing(hole, seen) for hole in holes]
    board = board_shape.shape_of(outline)
    if board:
        wanted = p.length_total, p.width_total
        result.shape, shell = board_shape.around(board, p.shell.clearance + BESIDE_BOARD, p, wanted), p.shell
        result.inside = result.shape.bounds
    else:
        result.inside, shell = _room(outline, p)
        result.main = board_rim.skin(result.inside, shell)

    room = max(p.under, p.height_total - shell.bottom - shell.top)
    low = room - p.above - p.thickness if p.on_lid else p.below  # of the board
    # When a hinged lid turns, a board on it must not hang into the base, nor one in the base stand up into the lid.
    heads = _heads_at_walls(result) if shell.hooks else 0.0
    split = p.split or (low - heads if p.on_lid and shell.hooks else low + p.thickness + heads)
    for_lid = base_and_lid(lambda q: board_rim.build(result.room, q), shell, split, room, p, result)
    made = result.shell
    result.main = result.main or (result.skin or result.shape).bounds
    result.outer = result.main.around(shell.side)

    wall = made.total_height - made.parting - made.lip - ABOVE_LIP if p.on_lid else made.parting
    space = _space(result.room, shell, wall)
    posts = [post(seen, f, result.room, lambda _side, bracket: bracket.BoundBox.ZMax <= wall + 1e-6).common(space) for f in result.fixings]
    cuts = [cut for f in result.fixings for cut in post_holes(seen, f, result.room)]
    result.contents = contents(seen, outline, None, result.fixings, result)
    if p.on_lid:
        over = lambda shape: shape.mirror(V(0, 0, made.total_height / 2), UP)
        posts, cuts, result.contents = [over(s) for s in posts], [over(s) for s in cuts], over(result.contents)
        p = replace(p, below=made.total_height - p.above - p.thickness)  # extra height is between the board and the bottom
        result.below = p.below
        result.lid = finished(result.lid.fuse(posts).cut(cuts), "lid")
    else:
        result.base = finished(result.base.fuse(posts).cut(cuts), "base")

    result.tray, result.spacers = placeholder(), Part.makeCompound([])
    result.size = result.outer.wide, result.outer.high, made.roof - made.bed
    result.hardware = hardware(result.fixings, for_lid)
    result.warnings += [*length_notes(seen, result.fixings), *edge_notes(seen, outline, result.fixings, result.room), *_notes(p, result)]
    result.faces = board_faces.faces(outline, named, holes, p, result)
    return result


def _from_the_lid(p):
    """The same, with the lid as the bottom."""
    return replace(p, below=p.above, above=p.below, shell=replace(p.shell, bottom=p.shell.top, top=p.shell.bottom))


def _room(outline, p):
    """(Rect of the hollow, parameters of base and lid)"""
    board = rect_around(outline).around(p.shell.clearance + BESIDE_BOARD)
    shell = replace(p.shell, hinge_angle=board_rim.hinge_angle(board, p.shell) if p.shell.in_walls else p.shell.hinge_angle)
    least = board_rim.skin(board, shell).grown(*(shell.side,) * 4)
    whole = least.at_least(p.length_total, p.width_total)
    along, across = (whole.wide - least.wide) / 2, (whole.high - least.high) / 2
    return board.grown(along, along, across, across), replace(shell, contents=[board], least_size=(p.length_total, p.width_total))


def _heads_at_walls(result):
    """Height of the screw heads that are close to a wall."""
    gaps = [to_edge(f.hole, result.room) - f.head / 2 for f in result.fixings]
    return max((f.head_height for f, gap in zip(result.fixings, gaps) if gap < BESIDE_HEAD), default=0.0)


def _space(room, shell, wall):
    """Where posts may be: a little into the wall, up to this height, and clear of the other part above it."""
    if isinstance(room, Outline):
        return room.prism(shell.side / 3, -FAR, wall).fuse(room.prism(-shell.clearance, wall - 1, FAR))
    a, b = room.around(shell.side / 3), room.around(-shell.clearance)
    return block(a.x0, a.x1, a.y0, a.y1, -FAR, wall).fuse(block(b.x0, b.x1, b.y0, b.y1, wall - 1, FAR))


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
