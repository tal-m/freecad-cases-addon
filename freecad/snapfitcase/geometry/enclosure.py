# SPDX-License-Identifier: MIT
"""The base and lid of a case around an outline or a rectangle, closed in any of the ways that there are."""

import math
from dataclasses import replace

import FreeCAD as App

from . import clips, draw_latch, edges, gasket, hinges, latches, outline_covers, outline_rim, pivots, screw_posts, springs
from .notes import STIFF, THIN, Note
from .outline import Outline
from .shell import OUTSIDE, Blanks, Result, check_printing, note_rounding, tabs_around
from .snaps import MAX_STRAIN, TARGET_STRAIN, length_for, percent, risk, strain
from .solids import UP, V, block, finished, need, need_positive, need_split, need_total, placed, placeholder


def hinge_angle(room, p):
    """Direction of the side with the hinge, for a Rect of the hollow: along the longer sides first, and at the back first."""
    if p.hinge_angle is not None:
        return p.hinge_angle
    sides = (90.0, 270.0, 0.0, 180.0) if room.wide >= room.high - 1e-6 else (0.0, 180.0, 90.0, 270.0)
    return sides[p.hinge_side % 4]


def pinned(room, p):
    """The parameters with the hinge, or the way out of a sliding lid, at its side of a Rect.  There it stays if that becomes larger.

    Only if walls depend on it."""
    if p.sideways:
        return replace(p, exit_angle=outline_covers.exit_angle(room.outline(), p))
    return replace(p, hinge_angle=hinge_angle(room, p)) if p.rim else p


def skin(room, p):
    """The Rect that is one side wall inside the outside of the case, or of its base, for a Rect or Outline of the hollow."""
    if p.screws and screw_posts.placed_as(p) != OUTSIDE:
        found = screw_posts.arrange(_outline(room, p), p)[1]
        return found.bounds if isinstance(found, Outline) else found
    if isinstance(room, Outline):
        return room.bounds
    if not p.rim:
        return room
    to = App.Placement(V(), App.Rotation(UP, 90 - hinge_angle(room, p)))
    front, back = outline_rim.rooms(p)
    return room.turned(to).grown(front=front, back=back).turned(to.inverse())


def outside(room, p):
    """The Rect around the whole case, without what stands out for hinges and the like."""
    return outline_covers.outside(_outline(room, p), p) if p.full_height else skin(room, p).around(p.side)


def sized(room, p, length, width):
    """(Rect of the hollow, its parameters) for at least this Rect inside, and these dimensions outside."""
    p = pinned(room, p)
    least = outside(room, p)
    whole = least.at_least(length, width)
    along, across = (whole.wide - least.wide) / 2, (whole.high - least.high) / 2
    return room.grown(along, along, across, across), replace(p, contents=[room], least_size=(length, width))


def least_beside(p):
    """Width of a hollow that the closure needs, along the wall with the hinge."""
    if not p.hooks:
        return 0.0
    latch, catch = draw_latch.room(p) if p.latches and p.draw_latch else 2 * pivots.Pivot(p).half + 2, p.tab_width + 12 * p.nozzle + 4
    needs = outline_rim.least_front(p) if p.rim else catch if p.spring else latch
    if p.pins:
        needs = max(needs, 4 * pivots.Pivot(p).half + p.screw_diameter + 3)
    return needs + 2 * max(0.0, p.corner - p.side)


def height(p):
    """Of the whole case."""
    below, above = outline_covers.beyond_inside(p) if p.full_height else (0.0, p.top)
    return below + p.bottom + p.total_height + above


def _outline(room, p):
    return Outline(None, room.face, p.rounding) if isinstance(room, Outline) else room.outline(p.rounding)


def build(room, p):
    """The Result with all parts, for a Rect or Outline of the hollow, which lies on the inside of the bottom."""
    result = Result(shell=p)
    _check(p, result)
    outline = _outline(room, p)
    if p.rim or p.full_height:
        if p.full_height:
            made = outline_covers.build(outline, p)
        else:
            made = outline_rim.build(outline, p if isinstance(room, Outline) else pinned(room, p))
        made.warnings = result.warnings + made.warnings
        return made
    result.skin = outline
    note_rounding(outline, result)
    hollow, dome = p.hollows(outline)
    blanks = Blanks(
        base=outline.prism(p.side, p.bed, p.split_height),
        hollow=hollow,
        lid=outline.prism(p.side, p.parting, p.roof),
        dome=dome,
    )
    if p.hooks:
        side = hinges.place(outline, p)
        hinge = hinges.build(p, result, side.hooks)
        (springs if p.spring else latches).build(outline, p, result, blanks, side, hinge)
    elif p.clips:
        clips.build(outline, p, result, blanks)
    else:
        (screw_posts.build if p.screws else _snap)(outline, p, result, blanks)
        result.clip, result.clip_placements = placeholder(), [App.Placement()]
    gasket.build(outline, p, result)
    result.base = finished(result.base, "base")
    result.lid = finished(result.lid, "lid")
    return result


def suits(outline, p):
    """Whether the outline has the sides that this closure needs."""
    if p.rim:
        return bool(outline_rim.sides(outline, p))
    return not p.sideways or bool(outline_covers.exits(outline, p))


def trim(result, whole=True, ears=()):
    """Shape the edges around the bottom and the top of the finished parts.

    whole: whether the base has no other walls than those around the result's skin; ears: Tabs where more stands out from the walls"""
    p, around = result.shell, lambda d: Outline(None, result.skin.at(d))
    walls = lid_walls = None
    if not p.sideways:
        walls = around(p.side + (outline_covers.beyond(p) if p.cover else 0.0)) if whole else None
        if p.flush_back or not p.slots_inside:  # otherwise the lid stands before a wall of the base
            lid_walls = around(result.lid_wall or p.side)
    lid_side = outline_covers.sleeve(p) if p.cover else None
    edges.trim(result, p, walls, lid_walls, ears, sliding=p.slide, drawer=p.drawer, lid_side=lid_side)


def _check(p, result):
    need_positive(
        Total_height=p.total_height, Split_height=p.split_height, Nozzle_diameter=p.nozzle, Layer_height=p.layer,
        Tab_width=p.tab_width, Tab_spacing=p.tab_spacing, Snap_engagement=p.engagement,
    )
    check_printing(p)
    if not p.full_height:
        need_total(p.parting + 0.5 - p.total_height, p.total_height, "this split height and gasket")
    # Only refuse what cannot exist; a merely weak wall gets a warning.
    solid_wall = not p.snaps
    groove = 0 if solid_wall else p.engagement + p.clearance
    need(
        p.side >= groove + 0.05 - 1e-6,
        f"Side wall thickness must be at least {groove + 0.05:.2f} mm, or the snap groove cuts "
        "right through it. A smaller snap engagement needs less.",
    )
    left = p.side - groove
    if left < 2 * p.nozzle - 1e-6:
        where = "The side wall is" if solid_wall else "Behind the snap groove the side wall is only"
        danger = (
            "less than one nozzle width, so it may print with gaps"
            if left < p.nozzle - 1e-6
            else "less than two nozzle widths, so it may be weak or leak"
        )
        result.warnings.append(Note(THIN, f"{where} {left:.2f} mm: {danger}."))


# --------------------------------------------------------------------------
# Snap tabs: a skirt on the lid, with slits beside the tabs and a ridge on each
# --------------------------------------------------------------------------


def _snap(outline, p, result, blanks):
    n, c, wall = p.nozzle, p.clearance, p.side
    skirt, depth = 3 * n, p.engagement + c
    tail = max(2 * p.layer, n)  # skirt below the ridge
    length = _tab_length(p, skirt, depth, tail)
    _note_strain(p, result, skirt, length)
    flare_top = p.parting + skirt + c + skirt
    need_total(flare_top - p.roof, p.total_height, "a snap lid at this split height")

    slit, outer = 2 * n, c + skirt
    outline.at(wall + outer)  # refuses outlines with a gap that is too narrow
    tabs = tabs_around(outline, p, result, "tabs", "flat enough for a tab; try narrower tabs.", skirt / 2, slit, 2 * outer + p.engagement)

    ridge = p.parting - length
    # The ridge's upper flank rests on the groove's, so the lid cannot rattle upward.
    groove = ridge - c
    low = ridge - depth - tail
    ridges, grooves, slits = [], [], []
    for t in tabs:
        half, back = t.width / 2, t.sag + depth + 0.5
        ridges.append(placed(block(-half, half, -c - 0.3, back, ridge - depth, ridge + depth), t))
        wide = half + slit / 2
        grooves.append(placed(block(-wide, wide, -1, back, groove - depth, groove + depth), t))
        slits += [placed(block(x, x + slit, -outer - 1, t.sag, low - 1, p.parting), t) for x in (-half - slit, half)]
    result.base = blanks.base.cut([blanks.hollow] + outline.wedges(grooves, wall, depth, groove))
    around = outline.beveled(wall + outer, low, flare_top, outer, top=True)
    lid = blanks.lid.fuse(around).cut([blanks.dome, outline.prism(wall + c, low - 1, p.parting)] + slits)
    result.lid = lid.fuse(outline.wedges(ridges, wall + c, depth, ridge))


def _tab_length(p, skirt, depth, tail):
    """From the lid's edge down to the ridge."""
    n = p.nozzle
    length = max(length_for(skirt, p.engagement), p.gasket + depth + 2 * n)
    length = math.ceil(length / p.layer - 1e-6) * p.layer
    room = p.parting - p.bed - depth - tail  # if the skirt reached the bed
    safe = max(length_for(skirt, p.engagement, MAX_STRAIN), p.gasket + depth + n)
    # Leave 2 mm of base below the skirt to push against, but give that up before tab length.
    length = min(length, max(room - 2.0, min(safe, room - 0.5)))
    shortest = p.gasket + depth + p.layer  # or the groove would break through the rim
    need_split(shortest - length, p.split_height, "the snap groove below the rim")
    return length


def _note_strain(p, result, skirt, length):
    result.strain = strain(skirt, p.engagement, length)
    if result.strain > 1.25 * TARGET_STRAIN:
        text = f"The tabs are only {length:.1f} mm long and {risk(result.strain) or 'are stiffer than ideal'} {percent(result.strain)}. "
        result.warnings.append(Note(STIFF, text + "Raise the split height or reduce the snap engagement."))
