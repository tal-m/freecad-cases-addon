# SPDX-License-Identifier: MIT
"""A two-part case around an outline, closed by snap tabs, clips, latches, spring catches or screws."""

import math
from dataclasses import replace

import FreeCAD as App

from . import clips, edges, gasket, hinges, latches, outline_covers, outline_rim, screw_posts, springs
from .outline import Outline, place_tabs
from .shell import Blanks, Result, check_printing, fitted, note_rounding
from .snaps import MAX_STRAIN, TARGET_STRAIN, length_for, percent, risk, strain
from .solids import block, finished, need, need_positive, need_split, need_total, placed, placeholder


def build_high_enough(wire, p):
    """build(), but a case that is too low for its closure becomes higher, with a note."""
    if p.full_height:
        p = replace(p, split_height=max(0.0, p.total_height - p.gasket))
    result, low = fitted(lambda q: build(wire, q), p)
    q = result.shell
    changes = [
        f"{name} height is {new:.4g} mm instead of {old:.4g} mm"
        for name, new, old in (("Split", q.split_height, p.split_height), ("Total", q.total_height, p.total_height))
        if new > old + 1e-6 and not (p.full_height and name == "Split")
    ]
    if changes:
        result.warnings.append(f"{', and '.join(changes)}, to make room for {low.reason}.".replace("and Total", "and total"))
    _trim(Outline(wire, rounding=p.rounding), result)
    return result


def _trim(outline, result):
    p, sideways = result.shell, result.shell.sideways
    skin, lid_side = result.skin or outline, None
    walls = lid_walls = None
    if not sideways:
        walls = Outline(None, skin.at(p.side + (outline_covers.beyond(p) if p.cover else 0.0)))
        lid_walls = Outline(None, skin.at(result.lid_wall or p.side))
    if p.cover:
        lid_side = outline_covers.thickness(p)
    edges.trim(result, p, walls, lid_walls, sliding=p.slide, drawer=p.drawer, lid_side=lid_side)


def build(wire, p):
    """Build all parts for a closed planar wire lying in the XY plane, on the inside of the bottom."""
    result = Result(shell=p)
    _check(p, result)
    outline = Outline(wire, rounding=p.rounding)
    if p.rim or p.full_height:
        made = (outline_rim if p.rim else outline_covers).build(outline, p)
        made.warnings = result.warnings + made.warnings
        return made
    note_rounding(outline, result)
    blanks = Blanks(
        base=outline.prism(p.side, p.bed, p.split_height),
        hollow=outline.prism(0, 0, p.parting + 1),
        lid=outline.prism(p.side, p.parting, p.roof),
        # In the snap lid this must not reach down into the skirt's own cut.
        dome=outline.prism(0, p.parting, p.total_height),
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
        result.warnings.append(f"{where} {left:.2f} mm: {danger}.")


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
    tabs, balanced = place_tabs(outline.at(wall), p.tab_width, p.tab_spacing, skirt / 2, slit, 2 * outer + p.engagement, slide=False)
    need(len(tabs) >= 2, "Could not find two places flat enough for a tab; try narrower tabs.")
    if not balanced:
        result.warnings.append("The tabs are bunched on one side of the case; try narrower tabs.")
    result.tabs = tabs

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
        result.warnings.append(
            f"The tabs are only {length:.1f} mm long and {risk(result.strain) or 'are stiffer than ideal'} {percent(result.strain)}. "
            "Raise the split height or reduce the snap engagement."
        )
