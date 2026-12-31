# SPDX-License-Identifier: MIT
"""Snap tabs all around: a skirt on the lid, with slits beside the tabs and a ridge on each.

The skirt hangs outside the base's wall, which has a groove for the ridges.  A cover that lifts off has the
same tabs in its walls, see outline_covers.
"""

import math

from ..basics.notes import STIFF, Note
from ..basics.snaps import MAX_STRAIN, TARGET_STRAIN, length_for, percent, risk, strain
from ..basics.solids import block, need_split, need_total, placed
from .shell import tabs_around


def ring_snaps(outline, p, tabs, depth, ridge, groove, thick, low, high):
    """(ridges to add to the lid, grooves to cut into the base, slits to cut into the lid beside the tabs)

    depth: of the ridges, whose edges are at the height `ridge`, and those of the grooves at `groove`;
    thick: of the lid's wall, which has slits from low to high"""
    c, slit = p.clearance, 2 * p.nozzle
    ridges, grooves, slits = [], [], []
    for t in tabs:
        half, back = t.width / 2, t.sag + depth + 0.5
        wide = half + slit / 2
        ridges.append(placed(block(-half, half, -c - 0.3, back, ridge - depth, ridge + depth), t))
        grooves.append(placed(block(-wide, wide, -1, back, groove - depth, groove + depth), t))
        slits += [placed(block(x, x + slit, -c - thick - 1, t.sag, low, high), t) for x in (-half - slit, half)]
    return outline.wedges(ridges, p.side + c, depth, ridge), outline.wedges(grooves, p.side, depth, groove), slits


def build(outline, p, result, blanks):
    """The base and lid; into the result."""
    n, c, wall = p.nozzle, p.clearance, p.side
    skirt, depth = 3 * n, p.engagement + c
    tail = max(2 * p.layer, n)  # skirt below the ridge
    length = _tab_length(p, skirt, depth, tail)
    _note_strain(p, result, skirt, length)
    flare_top = p.parting + skirt + c + skirt
    need_total(flare_top - p.roof, p.total_height, "a snap lid at this split height")

    outer = c + skirt
    outline.at(wall + outer)  # refuses outlines with a gap that is too narrow
    tabs = tabs_around(outline, p, result, "tabs", "flat enough for a tab; try narrower tabs.", skirt / 2, 2 * n, 2 * outer + p.engagement)

    ridge = p.parting - length
    # The ridge's upper flank rests on the groove's, so the lid cannot rattle upward.
    groove = ridge - c
    low = ridge - depth - tail
    ridges, grooves, slits = ring_snaps(outline, p, tabs, depth, ridge, groove, skirt, low - 1, p.parting)
    result.base = blanks.base.cut([blanks.hollow, *grooves])
    around = outline.beveled(wall + outer, low, flare_top, outer, top=True)
    lid = blanks.lid.fuse(around).cut([blanks.dome, outline.prism(wall + c, low - 1, p.parting), *slits])
    result.lid = lid.fuse(ridges)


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
    result.bend, result.strain = p.engagement, strain(skirt, p.engagement, length)
    if result.strain > 1.25 * TARGET_STRAIN:
        text = f"The tabs are only {length:.1f} mm long and {risk(result.strain) or 'are stiffer than ideal'} {percent(result.strain)}. "
        result.warnings.append(Note(STIFF, text + "Raise the split height or reduce the snap engagement."))
