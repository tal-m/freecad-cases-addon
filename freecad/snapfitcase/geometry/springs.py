# SPDX-License-Identifier: MIT
"""Spring catches: springs on the lid that click into housings outside the base, opposite a hinge.

Each spring hangs from a bracket on the lid.  Its teeth catch in the front wall of the housing,
at both sides of a notch; through the notch comes a pad to push the spring in with.
"""

import math

import numpy as np

import FreeCAD as App

from .hinges import swing
from .latches import ridge_groove
from .shell import gasket_room, join
from .snaps import length_for, percent, risk, strain, tooth
from .solids import V, block, need, placed, placeholder, round_up, wall_prism


class Sizes:
    """Distances outward from the wall, and heights from the parting plane."""

    def __init__(self, p):
        n, c = p.nozzle, p.clearance
        self.leg = 2 * n  # thickness of the spring
        self.catch = 1.5 * p.engagement
        self.cheek = 6 * n  # of the housing, beside the spring
        self.depth = self.catch + c
        self.front = self.depth + 2 * n  # thickness of the housing's front wall
        self.proud = self.depth + 0.3  # the pad is flush when the spring is free
        self.pad_out = c + self.front + self.proud  # of the pad from the spring
        self.tail = self.pad_out - self.depth + 2.0  # from the tooth to the end of the pad
        self.width = max(8.0, p.tab_width)
        least = max(self.depth + 1.0, 3.0)
        room = p.parting - p.bed - max(0.8, 3 * p.layer) - 0.4 - self.tail
        need(room >= least - 1e-6, f"Split height must be at least {round_up(p.split_height + least - room, 10):.1f} mm for spring catches.")
        self.length = min(room, max(least, length_for(self.leg, self.catch)))


def build(outline, p, result, blanks, side, hinge):
    need(p.latch_count >= 1, "At least one spring catch is needed.")
    s = Sizes(p)
    around = 2 * (s.cheek + 1.0)
    places = side.opposite(
        p, result, s.width + around, s.width, (-s.width / 2 - around, s.width / 2 + around, 12.0), "spring catches", "narrower tabs"
    )
    result.tabs = places
    result.bend, aside = _bending(p, s, result.lid_motion.Base, side, places)
    result.strain = strain(s.leg, result.bend, s.length)
    danger = risk(result.strain)
    if danger:
        remedy = "Hooks instead of slots, a" if p.slots else "A"
        result.warnings.append(
            f"The springs are {s.length:.1f} mm long, bend {result.bend:.1f} mm and {danger} {percent(result.strain)}. "
            f"{remedy} higher split or a lower snap engagement helps."
        )

    parts = _Parts(p, s, result.bend, aside, max(t.sag for t in places))
    everywhere = lambda *shapes: [placed(shape, t, p.parting) for t in places for shape in shapes]
    join(
        outline, p, result, blanks, parts.outer + s.proud + 15,
        base=everywhere(parts.housing()) + hinge.base, base_cuts=hinge.cuts, lid=everywhere(parts.bracket()) + hinge.lid,
    )
    result.lid = result.lid.fuse(everywhere(*parts.spring()))
    result.clip, result.clip_placements = placeholder(), [App.Placement()]


def _bending(p, s, axis, side, places):
    """(how far the springs bend, the part of a movement of the lid that is along their wall)

    While the lid turns, the springs do not leave straight up."""
    normal = side.normal
    along = lambda point: point.x * normal[0] + point.y * normal[1]
    bend, aside = s.catch, 0.0
    for t in places:
        tangent = t.placement.Rotation.multVec(V(1, 0, 0))
        aside = max(aside, math.sqrt(max(0.0, 1 - side.facing_away(np.array((tangent.x, tangent.y))) ** 2)))
        face = along(t.placement.Base) - 4.0
        points = [(face - s.catch, p.parting - s.length), (face + p.clearance, p.parting - s.length - s.depth)]
        flared = lambda z: face - s.depth * max(0.0, 1 + (z - p.parting) / (s.length - s.depth))
        bend = max(bend, swing((along(axis), axis.z), points, flared, p.parting, True))
    return bend, aside


class _Parts:
    """The parts of one catch, in the frame of its Tab, from the parting plane."""

    def __init__(self, p, s, bend, aside, sag):
        self.p, self.s = p, s
        self.half, self.pad = s.width / 2, max(4.0, 0.4 * s.width) / 2
        self.beside = 0.5 + bend * aside  # play along the wall
        self.whole = self.half + self.beside + s.cheek
        self.face = p.clearance + s.leg + 1.4 * bend + 0.4  # inner side of the housing's front wall
        self.outer = self.face + s.front
        self.embed = sag + 0.4
        self.tooth, self.end = -s.length, -s.length - s.tail
        self.ridge = p.clearance + 0.4, 1.2  # keeps the lid from sliding off its hinge: its start and height

    def housing(self):
        p, s, face, outer, whole = self.p, self.s, self.face, self.outer, self.whole
        floor, below = self.end - 0.4, self.end - 0.4 - 2 * p.nozzle
        start, high = self.ridge
        solid = wall_prism(
            [
                (-self.embed, 0), (start, 0), (start + high, high), (start + 2 * high, 0),
                (outer, 0), (outer, below), (-self.embed, below - outer - self.embed),
            ],
            -whole, whole,
        )
        if p.gasket > 0:
            solid = solid.cut(gasket_room(p, whole + 1))
        room, notch = self.half + self.beside, self.pad + self.beside
        catch = self.tooth - p.clearance
        flare = face + s.depth  # of the front wall toward the top, because the springs swing out as the lid turns
        pocket = [(0, floor), (face, floor), (face, self.tooth + s.depth), (flare, 0), (flare, 0.01), (0, 0.01)]
        return solid.cut(
            [
                wall_prism(pocket, -room, room),
                block(-room, room, -outer - 1, 0.01, 0, 9),
                block(-notch, notch, -outer - 9, 0.1 - face, floor, 9),
                wall_prism(tooth(face - 0.2, flare, catch), -room, room),
            ]
        )

    def bracket(self):
        n, outer, whole = self.p.nozzle, self.outer, self.whole
        solid = wall_prism([(-self.embed, 0), (outer, 0), (outer, 3 * n), (-self.embed, 3 * n + outer + self.embed)], -whole, whole)
        groove = ridge_groove(*self.ridge, self.p.clearance)
        aside = self.half + 0.1
        return solid.cut([wall_prism(groove, -whole - 1, -aside), wall_prism(groove, aside, whole + 1)])

    def spring(self):
        s, half, pad, z = self.s, self.half, self.pad, self.tooth
        front = self.face - self.p.clearance
        rear, out = front - s.leg, front + s.pad_out
        return [
            wall_prism([(rear, 0.3), (front, 0.3), (front, z - s.depth), (rear, z - s.depth - s.leg)], -half, half),
            wall_prism(tooth(front - 0.3, self.face + s.catch, z), -half, half),
            # The pad's upper side slopes like the tooth's, so that it prints without support.
            wall_prism([(rear, z), (front, z + s.depth), (out, z + s.depth - s.pad_out), (out, self.end), (rear, self.end)], -pad, pad),
        ]
