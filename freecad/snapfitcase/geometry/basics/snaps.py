# SPDX-License-Identifier: MIT
"""Teeth that click into each other, and how far plastic may bend."""

import math

from .notes import STIFF, Note
from .solids import need, round_up

TARGET_STRAIN = 0.010
MAX_STRAIN = 0.020
GENTLE = 0.9 * MAX_STRAIN  # to be bent only now and then
CANTILEVER = 1.5  # strain of a tab held at one end: this times thickness * bend / length^2


def tooth(root, tip, z):
    """A triangular profile with 45 degree flanks, from `root` to its edge at `tip` and height z."""
    half = abs(tip - root)
    return [(root, z - half), (tip, z), (root, z + half)]


def strain(thickness, bend, length, factor=CANTILEVER):
    return factor * thickness * bend / length**2


def length_for(thickness, bend, limit=TARGET_STRAIN, factor=CANTILEVER):
    """How long a tab must be to bend this far without more strain."""
    return math.sqrt(factor * thickness * bend / limit)


def risk(value):
    """What too much strain does, or None."""
    if value <= MAX_STRAIN + 1e-9:
        return None
    return "are likely to break" if value > 2 * MAX_STRAIN else "may wear or crack with frequent opening"


def percent(value):
    return f"({100 * value:.1f}% strain)"


def tab_length(thickness, bend, room, least=2.0):
    """Length of a tab: as gentle as wanted, but at most the room there is."""
    need(room >= least, "The case is too low for snap tabs with this engagement and gasket.")
    return max(least, min(room, length_for(thickness, bend)))


def note_bending(result, thickness, bend, length, factor=CANTILEVER, advice="A lower snap engagement or another closure helps.", what="snap tabs"):
    """Record how far a tab bends, with a warning if that is too much.  what: it is part of"""
    result.bend = bend
    result.strain = strain(thickness, bend, length, factor)
    danger = risk(result.strain)
    if danger:
        text = f"The {what} are {length:.1f} mm long, bend {bend:.1f} mm and {danger} {percent(result.strain)}. {advice}"
        result.warnings.append(Note(STIFF, text))


# --------------------------------------------------------------------------
# Tabs at a straight wall
# --------------------------------------------------------------------------


def tail_beyond(p):
    """How far a tab goes on beyond its tooth."""
    return max(2 * p.layer, p.nozzle)


def groove_depth(p, reach, what):
    """Of the groove in a side wall for teeth that reach this far into it."""
    depth = reach + p.clearance
    need(p.side - depth >= p.nozzle, f"Side wall thickness must be at least {round_up(depth + p.nozzle):.2f} mm for {what}.")
    return depth


def ridge_and_groove(p, depth, ridge, groove):
    """Profiles at a wall: the tooth on a tab outside it, and the groove for that."""
    return tooth(p.clearance + 0.3, -p.engagement, ridge), tooth(0.2, -depth, groove)


def spread(p, low, high, beside=0.0):
    """(tab width, tab centres) over a straight stretch, with room beside each."""
    size = high - low
    width = min(p.tab_width, 0.7 * size, size - 2 * beside)
    pitch = max(1.5 * width, width + 2 * beside + 1)
    count = max(1, min(p.count or round(size / p.tab_spacing), int(size // pitch)))
    return width, [low + size * (j + 0.5) / count for j in range(count)]
