# SPDX-License-Identifier: MIT
"""Screws that something turns on: they lie along the wall, through two ears, with a nut in one of them."""

import math

import Part

from .screws import corner_radius, counted, nut_size
from .solids import V, need, round_up, wall_prism


class Pivot:
    """Sizes of the ears and of what turns between them, for the screws in these parameters."""

    def __init__(self, p):
        n, c, d = p.nozzle, p.clearance, p.screw_diameter
        flats, nut = nut_size(d)
        self.radius = d / 2
        self.hole = d / 2 + c
        self.teardrop = p.teardrop
        self.nut_corner = corner_radius(flats + 2 * p.nut_clearance)
        self.nut_depth = nut + 0.6
        self.ear = self.nut_corner + 2 * n  # ear radius around the screw
        self.ear_head = max(4 * n, 0.6 * d)  # thickness of the ears
        self.ear_nut = self.nut_depth + 3 * n
        self.half = p.screw_length / 2
        self.width = p.screw_length - self.ear_head - self.ear_nut - 2 * c  # of what turns
        self.start = -self.half + self.ear_head + c  # its end at the screw's head
        self.eye = d / 2 + c + max(3 * n, 0.5 * d)  # its radius
        self.out = self.ear + 0.5  # screw's distance from the wall

    @property
    def ears(self):
        """Where they are along the screw, the one with the nut last."""
        return (-self.half, -self.half + self.ear_head), (self.half - self.ear_nut, self.half)

    def cuts(self, level):
        """The hole, with a roof that prints as a short bridge or none, and a hexagonal nut pocket.

        level: height of the screw"""
        out, half, r = self.out, self.half, self.hole
        side = r / math.sqrt(2)
        if self.teardrop:
            roof = [(out - side, side), (out, 2 * side), (out + side, side)]
        else:
            flat = r * (math.sqrt(2) - 1)
            roof = [(out - side, side), (out - flat, r), (out + flat, r), (out + side, side)]
        hole = Part.makeCylinder(r, 2 * half + 2, V(-half - 1, -out, level), V(1, 0, 0))
        hole = hole.fuse(wall_prism([(o, level + h) for o, h in roof], -half - 1, half + 1))
        first = math.pi / 6 if self.teardrop else 0.0  # a corner at the top, or a flat
        angles = [first + i * math.pi / 3 for i in range(6)]
        pocket = [(out + self.nut_corner * math.cos(a), level + self.nut_corner * math.sin(a)) for a in angles]
        return [hole, wall_prism(pocket, half - self.nut_depth, half + 1)]


def check(p, pivot, result, what):
    need(1.5 <= p.screw_diameter <= 6, "Screw diameter must be between 1.5 and 6 mm.")
    least = 2 * p.nozzle
    need(pivot.width >= least - 1e-6, f"The screws must be at least {round_up(p.screw_length + least - pivot.width, 10):.1f} mm long for this diameter.")
    if pivot.width < 4.0:
        result.warnings.append(f"The {what} are only {pivot.width:.1f} mm wide; longer screws make them stronger.")


def hardware(p, count):
    """What this many pivots need."""
    return f"{counted(count, 'screw', f'M{p.screw_diameter:g} x {p.screw_length:g} mm')} and {counted(count, 'nut')}"
