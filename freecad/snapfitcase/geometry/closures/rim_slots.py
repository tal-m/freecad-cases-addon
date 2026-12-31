# SPDX-License-Identifier: MIT
"""A hinge with its slots inside the wall behind the lid, which is thicker for that."""

from dataclasses import replace

import FreeCAD as App
import Part

from ..basics.solids import FAR, UP, V, block, placed, turned, wall_prism
from . import hinges


def raised_wall(p):
    """(rim below the lid's edge, thickness of the wall with the slots behind it)"""
    wall = hinges.Tongue(p).wall
    return max(p.side if p.gasket > 0 else 2 * p.nozzle + p.clearance, p.side - wall), wall


def build(rim, hooks):
    """(base, lid, Hinge, Outline of the outside) with a raised wall behind the lid, and slots in it.

    The lid's tongues have a sloping top, along which they leave the slots when the front of the
    lid is lifted.  The raised wall is low enough to stay clear of the lid's back wall as that turns
    over it.  With flush_back it is only raised at the slots, and elsewhere the lid is as deep as the base.
    """
    p, s, result = rim.p, rim.shell, rim.result
    c, side, z, top = p.clearance, p.side, p.parting, p.roof
    before, wall = raised_wall(p)
    edge = s.y1 + before  # the raised wall's inner side
    tongue = hinges.Tongue(p)
    half = hooks[0].width / 2
    # Exactly along the wall: hooks near a rounded corner may be a degree off, which is too much here.
    along = App.Rotation(UP, 180)
    space = c + 0.1  # beside a tab in its slot
    everywhere = lambda profile, more: [
        placed(wall_prism(profile, a - more, b + more), replace(t, placement=App.Placement(V(t.placement.Base.x, edge), along)), z)
        for t in hooks for a, b in tongue.pieces(half, space)
    ]
    whole_length = lambda profile: turned(wall_prism(profile, -FAR, FAR), App.Placement(V(0, edge, z), along))
    crest, height = tongue.crest, top - z
    low = min(height, tongue.most)
    wall_bevel = whole_length([(-1, crest - 1), (low - crest, low), (50, low), (50, height + 9), (-1, height + 9)])

    axis_y, axis_z = tongue.axis(edge)
    result.hooks = hooks
    result.lid_motion = App.Placement(V(hooks[0].placement.Base.x, axis_y, z + axis_z), along * hinges.ALONG_X)
    result.lid_angle = tongue.opening(height, low, c)

    outline = rim.outline.stretched(back=before + wall - side)
    whole = outline.bounds.around(side)
    beyond = lambda y: block(whole.x0 - 1, whole.x1 + 1, y, whole.y1 + 1, p.split_height - 2, top + 1)
    raised, room = beyond(edge), [beyond(edge - c)]
    if p.flush_back:
        wide = half + space + 2 * p.nozzle
        at_slots = lambda reach, y, high: [
            block(t.placement.Base.x - reach, t.placement.Base.x + reach, y, whole.y1 + 1, p.split_height - 2, high) for t in hooks
        ]
        raised = Part.makeCompound(at_slots(wide, edge, top + 1))
        room = [*at_slots(wide + c + 0.3, edge - c, z + tongue.above(wall) + c), whole_length(tongue.heel(wall))]
    base = outline.prism(side, p.bed, p.split_height).fuse(outline.prism(side, p.split_height - 0.2, top).common(raised))
    lid = outline.prism(side, z, top).cut(room)
    slots = everywhere(tongue.slot(0), space) + [wall_bevel]
    return base, lid, hinges.Hinge([], everywhere(tongue.profile(0, c + 0.6), 0.0), slots), outline
