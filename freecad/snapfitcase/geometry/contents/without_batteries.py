# SPDX-License-Identifier: MIT
"""A case without batteries: empty, or with a circuit board that is screwed onto posts in the base or in the lid.

Posts in the lid are built as if the lid were a base, and then turned over: its ceiling is the floor there.
"""

from dataclasses import replace

from ..basics.outline import rect_around
from ..basics.solids import UP, V, finished, need, round_up
from ..closures import enclosure
from ..closures.hinges import touches_as_it_opens
from .board_parts import BESIDE_HEAD, beside_board, beyond_edge, contents, edge_notes, hardware, length_notes, post, post_holes, space_for_posts
from .board_shape import room_around, to_edge
from .boards import POSTS, Fixing
from .heights import base_and_lid

ABOVE_LIP = 0.3  # from the lip on the base's rim to a post on the lid's wall
BESIDE_HEAD = 1.5  # room beside a screw head for it to swing past the base's rim
STEPS = (1, 2, 3, 5, 8, 12, 20, 30, 45)  # degrees by which a lid is opened to see whether the board stays clear of the base


def build(drawing, p, result):
    """The result; its height above the floor to the board, if that is on the lid, may be more than asked for."""
    p = replace(p, route=POSTS, holder=0.0)
    need(not p.on_lid or not (p.shell.sideways or p.shell.lidless), "Only a lid that lifts or turns can carry the board; choose another closure.")
    p = _room_for_heads(drawing.holes, p, result)
    seen = _from_the_lid(p) if p.on_lid else p  # as the posts see it
    result.fixings = [Fixing(hole, seen) for hole in drawing.holes]
    shell = p.shell
    beside = beside_board(shell.clearance, beyond_edge(drawing.board, result.fixings) if drawing.board else [])
    result.shape = room_around(drawing, p, beside)
    if result.shape:
        result.inside = result.shape.bounds
    else:
        result.inside, shell = enclosure.sized(rect_around(drawing.board).around(beside), shell, p.length_total, p.width_total)

    high = max(p.under, p.height_total - enclosure.height(replace(shell, total_height=0.0)))
    low = high - p.above - p.thickness if p.on_lid else p.below  # of the board
    # When a hinged lid turns, a board on it must not hang into the base, nor one in the base stand up into the lid.
    heads = _heads_at_walls(result) if shell.hinged else 0.0
    if not drawing.board:
        split = round(high / 2 / shell.layer) * shell.layer
    elif p.on_lid and shell.hinged:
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


def _room_for_heads(holes, p, result):
    """The parameters with room for the screws' heads on the other side of the board, if the case is not high enough for it anyway."""
    heads = [Fixing(hole, _from_the_lid(p) if p.on_lid else p).head_height for hole in holes]
    least = round_up(max((high + BESIDE_HEAD for high in heads), default=0.0), 10)
    free, name = ("below", "Board to bottom") if p.on_lid else ("above", "Board to lid")
    given = p.height_total - enclosure.height(replace(p.shell, total_height=0.0)) - p.under
    if getattr(p, free) + max(0.0, given) >= least - 1e-6:
        return p
    result.note_least(name, getattr(p, free), least, "for the screw heads")
    return replace(p, **{free: least})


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


def _heads_at_walls(result):
    """Height of the screw heads that are close to a wall."""
    gaps = [to_edge(f.hole, result.room) - f.head / 2 for f in result.fixings]
    return max((f.head_height for f, gap in zip(result.fixings, gaps) if gap < BESIDE_HEAD), default=0.0)


def _notes(p, result):
    if p.on_lid and p.shell.hinged and touches_as_it_opens(result, result.contents, result.base, STEPS):
        yield "The board touches the base while the lid opens; use a lower split height, or more height below the board."
