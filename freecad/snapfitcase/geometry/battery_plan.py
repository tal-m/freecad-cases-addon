# SPDX-License-Identifier: MIT
"""Heights and footprint of a battery case, for each kind of closure.

Footprints are in the closure's frame, turned so that the hinge, or the front of a drawer, is
always at the back (+Y).
"""

import math
from dataclasses import dataclass, replace

from . import latches, lid_screws, pivots
from .batteries import (
    COVER, CURVED, HINGE_IN, HINGE_LATCH, HINGE_OUT, HINGE_SCREW, HINGE_SPRING, LIDLESS, OPEN, SCREWS, SLIDING,
)
from .hinges import Tongue
from .outline import Rect
from .screws import nut_size
from .shell import Params
from .snaps import tooth
from .solids import need, round_up

BESIDE = 4.6  # room beside a tab for the stops
LIP = 2.5  # how far the lip of an inside snap stands out
ENOUGH_TO_HOLD = 5.0  # height of the base that a cover should leave bare
DRAWER_GRIP, DRAWER_PLATE = 1.5, 1.6  # how far a drawer's front stands out at the sides, and its extra thickness


# --------------------------------------------------------------------------
# Sizes that depend on the closure
# --------------------------------------------------------------------------


def shared(p, split=0.0, ceiling=0.0, drop=0.0):
    """The parameters for the code shared with cases from a sketch."""
    return Params(
        total_height=ceiling, split_height=split, latch_drop=drop, nozzle=p.nozzle, layer=p.layer, side=p.side, bottom=p.bottom,
        top=p.top, gasket=p.gasket, clearance=p.clearance, engagement=p.engagement, tab_width=p.tab_width,
        tab_spacing=p.tab_spacing, hooks=True, pins=p.pins, latch_count=p.latch_count, flat_latch=p.flat_latch, screw_diameter=p.screw,
        screw_length=p.latch_screw_length, nut_clearance=p.nut_clearance, teardrop=True, hinge_angle=90.0,
        lip=p.lip if p.hinged or p.closure == SCREWS else 0.0, lip_width=p.lip_width,
    )


def sleeve(p):
    """Thickness of the walls of a cover."""
    return max(3 * p.nozzle, 1.2)


def cover_edge(p):
    """How high above the floor, without what that is raised by, a cover ends that lifts off."""
    return max(1.0, 3 * p.layer)


def grip(p, floor):
    """How far the base stands out below such a cover, if there is too little of it to hold on to.

    floor: the bottom's thickness, without what it is raised by"""
    return p.grip if cover_edge(p) + floor < ENOUGH_TO_HOLD else 0.0


def groove_depth(p, reach, what):
    """Of the groove in a side wall for teeth that reach this far into it."""
    depth = reach + p.clearance
    need(p.side - depth >= p.nozzle, f"Side wall thickness must be at least {round_up(depth + p.nozzle):.2f} mm for {what}.")
    return depth


def spring_gap(p):
    """Between the legs of a spring catch, where they are widest; a slot hinge needs more travel."""
    return 3.0 if p.slots else 2.0


def pocket_depth(p):
    """Depth of the pockets for tabs or catches in front of the batteries."""
    n, c = p.nozzle, p.clearance
    if p.closure == HINGE_IN:
        return 3 * n + 2 * c + p.engagement + 0.2
    if p.closure == HINGE_SPRING:
        return c + 4 * n + spring_gap(p) + 0.6
    if p.closure == HINGE_OUT and p.slots:
        return 3 * n + 2 * c + 0.5 * p.gasket
    return 0.0


def raised_wall(p):
    """(rim below the lid's edge, thickness of the wall with the slots behind it)"""
    wall = Tongue(p).wall
    return max(p.side if p.gasket > 0 else 2 * p.nozzle + p.clearance, p.side - wall), wall


def sliding_rail(p, head):
    """(thickness of a sliding lid, how far its sloping edges reach into the walls)"""
    thick = max(p.top, head.lid if head else 0)
    return thick, min(thick, max(1.2, 3 * p.nozzle))


def tail_beyond(p):
    """How far a tab goes on beyond its tooth."""
    return max(2 * p.layer, p.nozzle)


def catch_width(p, beside=False):
    return min(p.tab_width, 8.0) if beside else p.tab_width


def latch_length(p):
    """Along the wall, for a latch with the space beside it to put its nuts in."""
    return p.latch_screw_length + latches.Sizes(shared(p)).nut_depth + 1.0


# --------------------------------------------------------------------------
# Tabs along a wall
# --------------------------------------------------------------------------


def spread(p, low, high, beside=0.0):
    """(tab width, tab centres) over a straight stretch, with room beside each."""
    size = high - low
    width = min(p.tab_width, 0.7 * size, size - 2 * beside)
    pitch = max(1.5 * width, width + 2 * beside + 1)
    count = max(1, min(round(size / p.tab_spacing), int(size // pitch)))
    return width, [low + size * (j + 0.5) / count for j in range(count)]


def ridge_and_groove(p, depth, ridge, groove):
    """Profiles at a wall: the tooth on a tab outside it, and the groove for that."""
    return tooth(p.clearance + 0.3, -p.engagement, ridge), tooth(0.2, -depth, groove)


# --------------------------------------------------------------------------
# Heights
# --------------------------------------------------------------------------


@dataclass
class Levels:
    split: float  # top of the base's rim
    parting: float  # underside of the lid
    ceiling: float  # of the hollow in the lid
    top: float
    drop: float = 0.0  # of the latches
    under: float = 0.0  # of a cover, below the box


def levels(p, lay, head=None):
    split = max(lay.rim, lay.divider + lay.lift)
    if p.closure in LIDLESS:
        split = max(split, lay.axis + (lay.grip.rise + lay.grip.thick if lay.grip else 0.0))
        return Levels(split, split, split, split)
    parting = split + p.gasket
    ceiling = max(lay.ceiling, parting)
    if p.drawer:
        # The box is as high as the batteries, so that the cover slides over them.
        return Levels(ceiling, ceiling, ceiling, ceiling + p.clearance + p.top, under=p.clearance + sleeve(p))
    if p.closure in SLIDING:
        return Levels(ceiling, ceiling, ceiling, ceiling + sliding_rail(p, head)[0])
    if head:
        # Over low contacts the lid would be deep.  Split higher if the screws would not reach.
        grip = nut_size(p.screw)[1] + 2.5 if p.nuts else 0.8 * p.insert_length
        parting = max(parting, min(ceiling, ceiling + p.top - head.recess - p.screw_length + grip))
        split = parting - p.gasket
        ceiling = max(ceiling, parting + head.lid - p.top)
    if p.hinged and p.slots:
        ceiling = max(ceiling, parting + Tongue(p).crest - p.top)
    drop = 0.0
    if p.closure == HINGE_LATCH:
        ceiling, drop = latches.hang_beside(shared(p, split), ceiling)
    return Levels(split, parting, ceiling, ceiling + p.top, drop)


# --------------------------------------------------------------------------
# Footprint
# --------------------------------------------------------------------------


@dataclass
class Plan:
    """One way to arrange a closure around the box."""

    shell: Rect  # the case is this, plus the side walls
    reach: tuple  # outermost parts beyond the shell: left, right, front, back
    beside: bool = False  # screws or latches are where they are not in the preferred place

    def total(self):
        return self.shell.grown(*self.reach)


def plans(p, lay, inner, head, exit_beside):
    """Possible arrangements, the usual one first.

    inner: Rect of the hollow; exit_beside: wires leave at the left or right."""
    c, wall = p.clearance, p.side
    around = (wall,) * 4
    if p.closure in SLIDING:
        wide = max(wall, sliding_rail(p, head)[1] + c * math.sqrt(2) + 2 * p.nozzle)
        if not head:
            return [Plan(inner, (wide,) * 4)]
        # The screw is in the end wall, or in a corner beside the batteries.
        thicker = max(0.0, 2 * lid_screws.end_radius(p, head) - wide)
        return [Plan(inner.grown(right=thicker), (wide,) * 4), Plan(inner.grown(back=2 * head.radius), (wide,) * 4, True)]
    if p.closure == OPEN:
        return [Plan(inner, around)]
    if p.closure == CURVED:
        side = max(wall, lay.grip.thick)
        return [Plan(inner, (wall, wall, side, side))]
    if p.closure == COVER:
        cover = wall + c + sleeve(p)
        if p.drawer:
            return [Plan(inner, (cover + DRAWER_GRIP, cover + DRAWER_GRIP, cover, wall + DRAWER_PLATE))]
        return [Plan(inner, (cover + grip(p, p.floor),) * 4)]
    if p.closure == SCREWS:
        zone = 2 * head.radius
        hole = p.wire_hole / 2 + 0.8 + zone if lay.channels else 0.0
        half = max(hole, zone + p.nozzle) - wall
        ends = inner.grown(zone, zone)
        ends.y0, ends.y1 = min(ends.y0, -half), max(ends.y1, half)
        return [Plan(ends, around), Plan(inner.grown(front=zone, back=zone), around, True)]
    return _hinged_plans(p, lay, inner, head, exit_beside)


def _hinged_plans(p, lay, inner, head, exit_beside):
    n, c, wall = p.nozzle, p.clearance, p.side
    back = sum(raised_wall(p)) if p.slots else wall + 9 * n + c
    if p.pins:
        pivot = pivots.Pivot(shared(p))
        back = wall + pivot.out + pivot.ear
    around = (wall, wall, wall, back)
    deep = pocket_depth(p)
    pocketed = 2 * BESIDE + 7  # the least width of a case with a pocket for a tab
    if p.closure == HINGE_SCREW:
        zone = 2 * head.radius
        ends = inner.grown(zone, zone)
        if exit_beside and lay.channels:
            ends.y0 = min(ends.y0, wall - p.wire_hole / 2 - 0.8 - zone)
        found = [Plan(ends, around), Plan(inner.grown(front=zone).at_least(2 * zone + n - 2 * wall), around)]
        return found if exit_beside else found[::-1]  # at the ends of the batteries
    if p.closure == HINGE_IN:
        # Between the pockets and the batteries is a wall.
        return [Plan(inner.grown(front=deep + 2 * n).at_least(pocketed), (wall, wall, wall + LIP, back))]
    if p.closure == HINGE_OUT:
        shell = inner.grown(front=deep + 2 * n).at_least(pocketed) if deep else inner
        return [Plan(shell, (wall, wall, wall + c + 3 * n, back))]
    if p.closure == HINGE_SPRING:
        behind = wall if p.gasket > 0 else 2 * n
        end = wall + catch_width(p, True) + 2 * BESIDE
        return [Plan(inner.grown(front=deep + behind).at_least(pocketed), around), Plan(inner.grown(end, end), around, True)]
    out = latches.Sizes(shared(p)).reach
    front = inner.at_least(p.latch_screw_length + 3.5 - 2 * wall)
    # Beside the batteries: the corners of the case step back to make room for two latches.
    corner = inner.grown(latch_length(p), latch_length(p))
    behind = p.wire_hole + 1.2 if exit_beside and lay.channels else 4.0 - wall
    corner.y0 = min(corner.y0, corner.y1 - behind - out + wall)
    return [Plan(front, (wall, wall, wall + out, back)), Plan(corner, around, True)]


def choose(options, wide, high, smallest=False):
    """(the arrangement with the smallest footprint of at least this size, stretched to it;
    its whole Rect; that of the least size)

    Without a wanted size it is the usual one, unless `smallest`."""

    def area(plan):
        total = plan.total()
        return max(wide, total.wide) * max(high, total.high)

    best = options[0]
    for plan in options[1:] if wide or high or smallest else ():
        if area(plan) < area(best) - 0.01:
            best = plan
    least = best.total()
    full = least.at_least(wide, high)
    return replace(best, shell=full.grown(*(-reach for reach in best.reach))), full, least
