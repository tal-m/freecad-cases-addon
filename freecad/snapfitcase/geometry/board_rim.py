# SPDX-License-Identifier: MIT
"""The base and lid of a board case.

Most are those of an outline case.  With the snaps, or the slots of the hinge, inside the case they
are those of a battery case instead: two of the walls are thicker there, around the same hollow.
"""

from dataclasses import replace

import FreeCAD as App

from . import battery_case, battery_rim, gasket, outline_case, screw_posts
from .batteries import HINGE_IN, HINGE_LATCH, HINGE_SPRING
from .battery_closures import Box
from .battery_plan import Levels, Plan, pocket_depth, raised_wall
from .shell import Result, check_printing
from .solids import UP, V, block, finished, placeholder


def hinge_angle(room, shell):
    """Direction of the side with the hinge, for a Rect of the hollow: along the longer sides first, and at the back first."""
    if shell.hinge_angle is not None:
        return shell.hinge_angle
    sides = (90.0, 270.0, 0.0, 180.0) if room.wide >= room.high - 1e-6 else (0.0, 180.0, 90.0, 270.0)
    return sides[shell.hinge_side % 4]


def skin(room, shell, cells):
    """The Rect that is one side wall inside the outside of the case, for that of the hollow."""
    if shell.screws and shell.screws_inside:
        return screw_posts.arrange(room.outline(), shell)[1]
    if not shell.in_walls:
        return room
    to, p = _to_back(room, shell), _as_batteries(shell, cells)
    front = pocket_depth(p)
    if front:  # behind it is a wall, on which a gasket may lie
        front += p.side if shell.inside_spring and p.gasket > 0 else 2 * p.nozzle
    back = sum(raised_wall(p)) - p.side if shell.slots_inside else 0.0
    return room.turned(to).grown(front=front, back=back).turned(to.inverse())


def _to_back(room, shell):
    """Into a frame with the hinge at the back."""
    return App.Placement(V(), App.Rotation(UP, 90 - hinge_angle(room, shell)))


def _as_batteries(shell, cells):
    """The same parameters for the code of the battery case."""
    closure = HINGE_IN if shell.inside_snap else HINGE_SPRING if shell.inside_spring else HINGE_LATCH
    return replace(
        cells, closure=closure, slots=shell.slots_inside, pins=shell.pins, side=shell.side,
        bottom=shell.bottom, floor=shell.bottom, top=shell.top, gasket=shell.gasket, nozzle=shell.nozzle, layer=shell.layer,
        clearance=shell.clearance, engagement=shell.engagement, tab_width=shell.tab_width, tab_spacing=shell.tab_spacing,
    )


def build(room, shell, cells):
    """The Result for a Rect of the hollow."""
    if not shell.in_walls:
        return outline_case.build(room.wire(), shell)
    result = Result(shell=shell)
    check_printing(shell)
    to, p = _to_back(room, shell), _as_batteries(shell, cells)
    inner, outer = room.turned(to), skin(room, shell, cells).turned(to)
    # The raised wall behind the lid is added there.
    plan = Plan(inner.grown(front=inner.y0 - outer.y0), (shell.side,) * 4)
    level = Levels(shell.split_height, shell.parting, shell.total_height, shell.roof, shell.latch_drop)
    box = Box(
        p=p, shared=replace(shell, hinge_angle=90.0), lay=None, levels=level, plan=plan, inner=inner, head=None,
        cavity=block(inner.x0, inner.x1, inner.y0, inner.y1, 0, level.top + 1),
        dome=block(inner.x0, inner.x1, inner.y0, inner.y1, level.parting - 1, level.ceiling), result=result,
    )
    result.base, result.lid = battery_rim.build(box)
    gasket.build(battery_rim.gasket_ring(p, plan, inner).outline(), box.shared, result)
    result.base, result.lid = finished(result.base, "base"), finished(result.lid, "lid")
    if result.clip is None:
        result.clip, result.clip_placements = placeholder(), [App.Placement()]
    battery_case.turn_back(result, to.inverse())
    result.hooks, result.tabs = ([replace(t, placement=to.inverse() * t.placement) for t in tabs] for tabs in (result.hooks, result.tabs))
    return result
