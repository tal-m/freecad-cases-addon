# SPDX-License-Identifier: MIT
"""The base and lid of a board case: those of an outline case, around a rectangle."""

from dataclasses import replace

import FreeCAD as App

from . import outline_case, outline_rim, screw_posts
from .outline import Outline
from .solids import UP, V


def hinge_angle(room, shell):
    """Direction of the side with the hinge, for a Rect of the hollow: along the longer sides first, and at the back first."""
    if shell.hinge_angle is not None:
        return shell.hinge_angle
    sides = (90.0, 270.0, 0.0, 180.0) if room.wide >= room.high - 1e-6 else (0.0, 180.0, 90.0, 270.0)
    return sides[shell.hinge_side % 4]


def skin(room, shell):
    """The Rect that is one side wall inside the outside of the case, for that of the hollow."""
    if shell.screws and shell.screws_inside:
        return screw_posts.arrange(room.outline(shell.rounding), shell)[1]
    if not shell.in_walls:
        return room
    to = App.Placement(V(), App.Rotation(UP, 90 - hinge_angle(room, shell)))
    front, back = outline_rim.rooms(shell)
    return room.turned(to).grown(front=front, back=back).turned(to.inverse())


def build(room, shell):
    """The Result for a Rect or Outline of the hollow."""
    if isinstance(room, Outline):
        return outline_case.build(room.face.OuterWire, shell)
    if not shell.in_walls:
        return outline_case.build(room.wire(), shell)
    return outline_rim.build(room.outline(shell.rounding), replace(shell, hinge_angle=hinge_angle(room, shell)))
