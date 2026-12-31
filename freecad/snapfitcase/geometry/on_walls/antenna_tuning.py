# SPDX-License-Identifier: MIT
"""How a wire has to be wound to be an antenna for a frequency: a "spring", or normal-mode helical antenna, on a printed core.

The formulas are fits to simulations:

1. a bare coil above a large ground plane (NEC2; 300 to 930 MHz, 3 to 8 mm wide inside, pitch 1.8 to 3.5 mm; 1.5 %),
2. a small board as the ground instead, which raises the resonance (NEC2; 315 to 868 MHz, boards of 15 to 120 mm; 1 %),
3. the wire's insulation, the core, and a cover around it, which lower it (openEMS; 6 to 18 turns).

The cover was simulated close to the coil.  One further away does less, as the energy of the field around a line of this height:
simulated (openEMS, 868 MHz, 1.6 mm wall) 0.29 and 0.10 times as much at a gap of 5 and 10 mm, and calculated 0.34 and 0.12.  The straight wire from the board counts like the rest of the wire; in NEC2 that holds up to 40 mm, within 0.2 turns.
"""

import math
from dataclasses import dataclass

from ..basics.solids import need, need_not_negative

LIGHT = 299792.458  # its speed in mm x MHz
TRIM = 1.05  # wire to start with, of the calculated length
USUAL_WIRE, USUAL_COPPER, USUAL_INSIDE = 1.5, 0.644, 5.0  # AWG 22 hook-up wire
USUAL_BOARD = 30.0, 50.0  # if there is none in the case
PLASTIC, INSULATION = 2.7, 3.0  # relative permittivity of PETG and PVC
SLACK = 0.3  # of the groove that the pitch allows for
FREQUENCIES, INSIDES, PITCHES = (300, 930), (3, 8), (1.8, 3.5)  # that were simulated

BARE = -0.65711, -0.24537, 0.36572, 0.07291, -0.00121, -0.16743
UPRIGHT = -0.03186, -0.05521, 0.04730, 0.02147, 0.01013, -0.08293, 0.02161, -0.06525
EDGE = -0.30072, -0.15523, 0.02853, -0.03864, -0.00859, -0.12122, 0.01009, -0.06768
CAPACITY = -2.80, 6.01
AROUND = 1.67, 0.140
CORE_SHARE = 0.25  # of what a core and a close cover do together; the rest is the cover's
CLOSE_GAP, CLOSE_WALL = 0.3, 1.2  # of the cover that was simulated


def _sum(factors, values):
    return sum(a * b for a, b in zip(factors, values))


@dataclass(frozen=True)
class Cover:
    """A cover around the coil, not touching it."""

    share: float = 0.0  # mean of ln(outer / inner distance) of its walls, over all directions; zero for none
    distance: float = 0.0  # mean one from the coil's axis


@dataclass(frozen=True)
class Antenna:
    """What an antenna is for, and what is around it.  Zero stands for what is usual."""

    frequency: float = 433.92  # MHz
    wire: float = 0.0  # diameter, with the insulation
    copper: float = 0.0  # diameter
    inside: float = 0.0  # diameter of the coil
    pitch: float = 0.0
    length: float = 0.0  # of the wire from the board on, if it is known
    board: tuple = USUAL_BOARD  # width, and length (along the antenna, if that sticks out of the board's edge)
    edge: bool = False  # it sticks out of the board's edge, instead of standing on the board
    cover: Cover = Cover()


@dataclass(frozen=True)
class Winding:
    inside: float
    wire: float
    copper: float
    pitch: float
    turns: float  # with what is to be trimmed
    length: float  # of all the wire from the board on, likewise


def wind(a, lead, layer):
    """The Winding for an Antenna.  lead: straight wire from the board to the coil"""
    need(a.frequency > 0, "The frequency must be more than zero.")
    need_not_negative(Wire_diameter=a.wire, Copper_diameter=a.copper, Coil_diameter=a.inside, Pitch=a.pitch, Wire_length=a.length)
    wire, inside = a.wire or USUAL_WIRE, a.inside or USUAL_INSIDE
    copper, pitch = a.copper or min(USUAL_COPPER, wire), a.pitch or round(wire + SLACK + 2 * layer, 2)
    need(copper <= wire, "The copper cannot be thicker than the whole wire.")
    radius = (inside + wire) / 2
    turn = math.hypot(2 * math.pi * radius, pitch)
    long = a.length or TRIM * _length(a, lead, wire, copper, inside, pitch, radius, turn)
    turns = (long - lead) / turn
    need(turns >= 1.5, f"There would be only {max(turns, 0):.1f} turns. Make the coil narrower, or the straight wire to it shorter.")
    return Winding(inside, wire, copper, pitch, turns, long)


def _length(a, lead, wire, copper, inside, pitch, radius, turn):
    """Of the wire that is in tune.  The coil is one that would be so for another frequency, without the board and plastic."""

    def bare(frequency):
        wave = LIGHT / frequency
        u, v = math.log(radius / wave), math.log(pitch / radius)
        return wave / 4 * math.exp(_sum(BARE, (1, u, v, u * v, u * u, v * v)))

    def turns(frequency):
        return max(2.0, (bare(frequency) - lead) / turn)  # with fewer the formulas have no meaning

    now = a.frequency
    for _round in range(12):
        n = turns(now)
        now = a.frequency * math.sqrt(_load(a, n, wire, copper, inside, radius, pitch)) / _raised(a, now, lead + n * pitch, radius)
    return bare(now)


def _load(a, n, wire, copper, inside, radius, pitch):
    """The square of how much the insulation, the core and the cover lower the frequency."""
    capacity = _sum(CAPACITY, (1, math.log(n)))
    around = _sum(AROUND, (1, inside - 5)) / capacity * (PLASTIC - 1)
    close = radius + wire / 2 + CLOSE_GAP
    half = n * pitch / 2
    energy = lambda distance: 1 / (half**2 + distance**2)  # besides the 1 / r that is in the share
    covered = a.cover.share / math.log((close + CLOSE_WALL) / close) * energy(max(a.cover.distance, close)) / energy(close)
    insulated = capacity / (capacity - math.log(wire / copper) * (1 - 1 / INSULATION))
    return insulated + around * (CORE_SHARE + (1 - CORE_SHARE) * covered)


def _raised(a, frequency, height, radius):
    """How much higher the frequency is with a board of this size than with a large ground plane."""
    wave = LIGHT / frequency
    width, length = (min(max(size, 15.0), 120.0, 0.3 * wave) for size in a.board)
    if not a.edge:
        width, length = sorted((width, length))
    # Within the proportions that were simulated, rather too small than too large: too much wire can be trimmed
    length = min(length, 3 * width)
    width = min(width, length)
    x, y, h, d = math.log(math.sqrt(width * length) / wave), math.log(length / width), math.log(height / wave), math.log(radius / wave)
    return math.exp(_sum(EDGE if a.edge else UPRIGHT, (1, x, x * x, y, x * y, h, d, x * h)))


def doubts(a, winding):
    """What to warn about."""
    if a.length:
        return
    for value, (low, high), what in (
        (a.frequency, FREQUENCIES, "MHz"), (winding.inside, INSIDES, "mm inside the coil"), (winding.pitch, PITCHES, "mm from turn to turn"),
    ):
        if not low <= value <= high:
            yield f"The antenna's length was only simulated for {low:g} to {high:g} {what}, so for {value:g} it is a rough guess. Expect to trim more."
