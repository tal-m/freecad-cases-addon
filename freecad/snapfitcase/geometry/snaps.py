# SPDX-License-Identifier: MIT
"""Teeth that click into each other, and how far plastic may bend."""

import math

from .solids import need

TARGET_STRAIN = 0.010
MAX_STRAIN = 0.020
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


def note_bending(result, thickness, bend, length, factor=CANTILEVER, advice="A lower snap engagement or another closure helps."):
    """Record how far a tab bends, with a warning if that is too much."""
    result.bend = bend
    result.strain = strain(thickness, bend, length, factor)
    danger = risk(result.strain)
    if danger:
        result.warnings.append(f"The snap tabs are {length:.1f} mm long, bend {bend:.1f} mm and {danger} {percent(result.strain)}. {advice}")
