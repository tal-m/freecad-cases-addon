# SPDX-License-Identifier: MIT
"""Sizes of screws, nuts and heat-set inserts, and the holes for them."""

import math
from dataclasses import dataclass, replace

import numpy as np

import FreeCAD as App

from .solids import UP, V, block, cylinder, need, thin_wall, turned, z_prism

SIZES = (2.0, 2.5, 3.0, 4.0, 5.0)
LENGTHS = (4, 5, 6, 8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60)  # that are easy to buy

BEYOND = 1.0  # room below an insert, for the end of the screw
SHELF = 1.0  # plastic below an insert, or below a nut that goes in from the side
GRIP = 0.75  # least part of an insert that a screw goes into
EDGE = 0.4  # least width of a head that rests on the edge of a hole

# By nominal diameter
NUTS = {2.0: (4.0, 1.6), 2.5: (5.0, 2.0), 3.0: (5.5, 2.4), 4.0: (7.0, 3.2), 5.0: (8.0, 4.7)}  # width, thickness; ISO 4032
SOCKET_HEADS = {2.0: (3.8, 2.0), 2.5: (4.5, 2.5), 3.0: (5.5, 3.0), 4.0: (7.0, 4.0), 5.0: (8.5, 5.0)}  # diameter, height; ISO 4762
FLAT_HEADS = {2.0: 3.8, 2.5: 4.7, 3.0: 5.5, 4.0: 8.4, 5.0: 9.3}  # diameter; ISO 7046
# Hole, length.  Up to M3 for inserts M2x3x2, M2.5x3.5x2.5 and M3x4.2x3; the holes are 0.3 mm narrower than these
INSERTS = {2.0: (2.7, 2.0), 2.5: (3.2, 2.5), 3.0: (3.9, 3.0), 4.0: (5.3, 7.0), 5.0: (6.4, 8.0)}


def _between_sizes(table, d):
    """The row for a diameter, interpolated if it is not listed."""
    rows = np.atleast_2d(np.array([np.atleast_1d(table[k]) for k in SIZES], dtype=float))
    return tuple(float(np.interp(d, SIZES, column)) for column in rows.T)


def nut_size(d):
    """(width across flats, thickness)"""
    return _between_sizes(NUTS, d)


def socket_head(d):
    """(diameter, height)"""
    return _between_sizes(SOCKET_HEADS, d)


def flat_head(d):
    return _between_sizes(FLAT_HEADS, d)[0]


def usual_insert(d):
    """(hole, length)"""
    return tuple(round(v, 1) for v in _between_sizes(INSERTS, d))


def chosen_insert(d, hole, length):
    """(hole, length), where zero stands for the usual one."""
    usual_hole, usual_length = usual_insert(d)
    hole, length = hole or usual_hole, length or usual_length
    need_insert(d, hole)
    return hole, length


def need_insert(d, hole):
    need(hole > d, "The insert hole must be wider than the screw.")


def need_screw(d):
    need(SIZES[0] <= d <= SIZES[-1], f"Screw diameter must be between {SIZES[0]:g} and {SIZES[-1]:g} mm.")


def around_insert(hole, nozzle):
    """Radius of the plastic around an insert."""
    return hole / 2 + max(1.6, 2 * nozzle)


def smallest_holding(hole):
    """The smallest screw whose head, or nut, does not slip through a hole, or None if the hole is too small."""
    fitting = [d for d in SIZES if d <= hole + 1e-6]
    holding = [d for d in fitting if holds(d, hole)]
    return min(holding) if holding else max(fitting, default=None)


def holds(d, hole):
    """Whether the head and the nut reach far enough beyond the edge of a hole."""
    return min(socket_head(d)[0], nut_size(d)[0]) >= hole + 2 * EDGE - 1e-6


def clearance_radius(d, clearance):
    return d / 2 + clearance + 0.05


@dataclass(frozen=True)
class Fastener:
    """A screw, and the hole that it holds on to."""

    d: float
    radius: float  # of the hole
    around: float  # radius of the plastic
    length: float  # that holds
    deep: float  # that the hole should be
    grip: float  # least that a screw must go into it
    insert: str = None  # its size

    def below(self, thick):
        """The same with a hole that is deep enough for a common screw through a loose part this thick."""
        shortest = min((length for length in LENGTHS if length >= thick + self.grip), default=0.0)
        return replace(self, deep=max(self.deep, shortest - thick))

    def screw_through(self, thick, deep):
        """Length of the longest common screw through a loose part into a hole."""
        fitting = [length for length in LENGTHS if thick + self.grip <= length <= thick + deep + 1e-6]
        need(fitting, f"There is no common M{self.d:g} screw that goes through {thick:.1f} mm and {self.grip:.1f} to {deep:.1f} mm into its hole. Try another diameter or higher posts.")
        return fitting[-1]


def fastener(d, inserts, hole, length, nozzle):
    """hole, length: of the insert, zero for the usual one"""
    if inserts:
        hole, length = chosen_insert(d, hole, length)
        return Fastener(d, hole / 2, around_insert(hole, nozzle), length, length + BEYOND, GRIP * length, f"M{d:g} x {length:g} mm")
    radius = 0.425 * d + 0.05
    return Fastener(d, radius, radius + thin_wall(nozzle), 2 * d, 2 * d, 1.5 * d)


def counted(count, thing, size=""):
    """Such as "2 screws M3 x 8 mm"."""
    return f"{count} {thing}{'' if count == 1 else 's'} {size}".rstrip()


# --------------------------------------------------------------------------
# Holes
# --------------------------------------------------------------------------


def corner_radius(flats):
    return flats / math.sqrt(3)


def hexagon_points(x, y, radius, first=0.0):
    """With a corner in this direction."""
    angles = [first + i * math.pi / 3 for i in range(6)]
    return [(x + radius * math.cos(a), y + radius * math.sin(a)) for a in angles]


def hexagon(x, y, radius, z0, z1, first=0.0):
    """Upright, with a corner in this direction."""
    return z_prism(hexagon_points(x, y, radius, first), z0, z1)


def nut_slot(d):
    """Height of the slot for a nut from the side."""
    return nut_size(d)[1] + 0.4


def nut_from_side(x, y, angle, d, clearance, seat, end, radius, layer, reach):
    """Cuts for a nut that slides in below `seat`, from this direction (in degrees), and the hole above it up to `end`.

    clearance: around the nut; radius: of the hole; reach: how far the slot goes."""
    low, across = seat - nut_slot(d), nut_size(d)[0] + 2 * clearance
    pocket = hexagon(0, 0, corner_radius(across), low, seat).fuse(block(0, reach, -across / 2, across / 2, low, seat))
    to = App.Placement(V(x, y), App.Rotation(UP, angle))
    return [turned(cut, to) for cut in bridged_hole(pocket.removeSplitter(), 0, 0, seat, end, radius, layer)]


def bridged_hole(pocket, x, y, seat, end, radius, layer):
    """Cuts for a pocket whose roof at `seat` has a round hole in it that goes on to `end`.

    To print without support, the first layer (a negative height if the part prints upside down)
    leaves a slot as wide as the hole, so it is made of plain bridges from wall to wall.  The second
    closes the slot to a square, with bridges resting on the first, and the round hole follows on
    that.  This is the "overhanging counterbore trick" of Rahix's Design for 3D-Printing guide and
    FusedFilamentDesign add-on.
    """
    half = radius + 0.02  # not quite touching the round hole, which makes for sound solids
    far = pocket.BoundBox.DiagonalLength
    one, two = seat + layer, seat + 2 * layer
    outline = pocket.copy()
    outline.translate(V(0, 0, one - seat))
    slot = block(x - half, x + half, y - far, y + far, min(seat, one), max(seat, one)).common(outline)
    square = block(x - half, x + half, y - half, y + half, min(seat, two), max(seat, two))
    return [pocket, slot, square, cylinder(x, y, min(seat, end), max(seat, end), radius)]
