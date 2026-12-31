# SPDX-License-Identifier: MIT
"""How high the base and lid of a case from a sketch have to be, for what is in it and for the closure."""

from dataclasses import replace

from ..basics.outline import rect_around
from ..basics.solids import UP, round_up
from ..closures import clips, enclosure, hinges, latches, screw_posts
from ..closures.shell import fitted
from .boards import SIDES


def with_lid(shell, split, room):
    """The parameters of base and lid for this height of the base's rim, and at least this much room under the lid."""
    if shell.full_height:
        return replace(shell, total_height=room, split_height=max(shell.layer, room - shell.gasket))
    shell = replace(shell, split_height=split)
    parting = shell.parting
    total = max(room, parting + 6 * shell.nozzle + shell.clearance - shell.top + 0.1, parting + 0.5)
    if shell.hooks and shell.slots_inside:
        total = max(total, parting + hinges.Tongue(shell).crest - shell.top)
    if shell.latches:  # hung lower than the lid's edge if that is far up
        total, drop = latches.hang_beside(shell, total)
        shell = replace(shell, latch_drop=drop)
    elif shell.clips:
        total = max(total, parting + 2 * shell.nozzle - clips.Sizes(shell, shell.tab_width).bottom - shell.top + 0.01)
    elif shell.screws:
        total = max(total, parting + screw_posts.head(shell).lid - shell.top)
    return replace(shell, total_height=total)


def base_and_lid(room, shell, split, high, p, result, build=enclosure.build, limit=None):
    """build(room, their parameters), as high as the closure needs; its result goes into that of the case.

    room: Rect or Outline of the hollow; high: what is needed under the lid; limit: (the lowest rim, why) if a lower one was
    asked for.  Returns the hardware for the lid."""
    high = max(high, p.height_total - enclosure.height(replace(shell, total_height=0.0)))

    def grow(heights, more, total):
        return heights[0] + more, (max(heights[1], with_lid(shell, *heights).total_height) + total if total else heights[1])

    made, low = fitted(lambda heights: build(room, with_lid(shell, *heights)), (split, high), grow)
    result.note_least("The case height", p.height_total, enclosure.height(made.shell), "for what is inside and the closure")
    if p.split and not shell.full_height:
        if low and made.shell.split_height > p.split + 1e-6:  # that is higher than any other limit
            limit = made.shell.split_height, f" for {low.reason}"
        if limit:
            result.warnings.append(f"Split height cannot be {p.split:g} mm; {round_up(limit[0]):.2f} mm is the least{limit[1]}.")
    return adopt(made, result)


def adopt(made, result):
    """Put the Result of enclosure.build() into that of the case.  Returns the hardware for the lid."""
    for name, value in vars(made).items():
        if name not in ("warnings", "hardware"):
            setattr(result, name, value)
    result.warnings += made.warnings
    result.outer = _walls_around(result)
    return made.hardware


def _walls_around(result):
    """The Rect of the walls; on the side of a drawer's front, that of the front."""
    walls = result.main.around(result.shell.side)
    if result.shell.drawer:
        away, box = result.lid_motion.Rotation.multVec(UP) * -1, rect_around(result.base)
        for name, edge in (("Left", "x0"), ("Right", "x1"), ("Front", "y0"), ("Back", "y1")):
            if SIDES[name].dot(away) > 0.999:
                setattr(walls, edge, getattr(box, edge))
    return walls
