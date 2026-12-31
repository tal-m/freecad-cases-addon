# SPDX-License-Identifier: MIT
"""Spring catches: springs on the lid that click into housings outside the base, opposite a hinge.

Each spring hangs from a bracket on the lid.  Its teeth catch in the front wall of the housing,
at both sides of a notch; through the notch comes a pad to push the spring in with.
"""

import FreeCAD as App

from ..basics.notes import STIFF, Note
from ..basics.snaps import length_for, percent, risk, strain, tooth
from ..basics.solids import UP, V, block, need_split, placed, wall_prism
from .shell import gasket_room, join, ridge, ridge_groove, ridge_profile

FACE = -4.0  # about where the housing's front wall is, from the base's wall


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
        need_split(least - room, p.split_height, "spring catches")
        self.length = min(room, max(least, length_for(self.leg, self.catch)))


def build(outline, p, result, blanks, side, hinge):
    s = Sizes(p)
    around = 2 * (s.cheek + 1.0)
    places = side.opposite(
        p, result, s.width + around, s.width, (-s.width / 2 - around, s.width / 2 + around, 12.0), "spring catches", "narrower tabs"
    )
    result.tabs = places
    result.bend, aside = _bending(p, s, result.lid_motion, places)
    result.strain = strain(s.leg, result.bend, s.length)
    danger = risk(result.strain)
    if danger:
        remedy = "Hooks instead of slots, a" if p.slots else "A"
        text = f"The springs are {s.length:.1f} mm long, bend {result.bend:.1f} mm and {danger} {percent(result.strain)}. "
        result.warnings.append(Note(STIFF, f"{text}{remedy} higher split or a lower snap engagement helps."))

    parts = _Parts(p, s, result.bend, aside, max(t.sag for t in places))
    everywhere = lambda *shapes: [placed(shape, t, p.parting) for t in places for shape in shapes]
    join(
        p, result, blanks,
        base=everywhere(parts.housing()) + hinge.base, base_cuts=hinge.cuts, lid=everywhere(parts.bracket()) + hinge.lid,
    )
    result.lid = result.lid.fuse(everywhere(*parts.spring()))
    result.without_clip()


def _bending(p, s, motion, places):
    """(how far the springs bend, how far they move along their wall) until the turning lid has pulled them out

    They do not leave straight up.  On a slanted wall they also move sideways, and one end of a tooth digs in deeper than the other."""
    bend, aside = s.catch, 0.0
    low, half = p.parting - s.length, s.width / 2
    flared = lambda z: FACE - s.depth * max(0.0, 1 + (z - p.parting) / (s.length - s.depth))
    teeth = [V(x, y, z) for x in (-half, half) for y, z in ((FACE - s.catch, low), (FACE + p.clearance, low - s.depth))]
    pad = V(0, FACE + p.clearance - s.pad_out, low - s.tail)  # its lower end leaves last
    for t in places:
        wall = App.Placement(V(t.placement.Base.x, t.placement.Base.y, 0), t.placement.Rotation)
        axis = wall.inverse() * motion
        for angle in range(1, 70):
            opened = axis * App.Placement(V(), App.Rotation(UP, angle)) * axis.inverse()
            for point in (*teeth, pad):
                at = opened.multVec(point)
                if at.z < p.parting:
                    aside = max(aside, abs(at.x - point.x))
                    if point is not pad:
                        bend = max(bend, flared(at.z) - at.y)
    return bend, aside


class _Parts:
    """The parts of one catch, in the frame of its Tab, from the parting plane."""

    def __init__(self, p, s, bend, aside, sag):
        self.p, self.s = p, s
        self.half, self.pad = s.width / 2, max(4.0, 0.4 * s.width) / 2
        self.beside = 0.5 + aside  # play along the wall
        self.whole = self.half + self.beside + s.cheek
        self.face = p.clearance + s.leg + 1.4 * bend + 0.4  # inner side of the housing's front wall
        self.outer = self.face + s.front
        self.embed = sag + 0.4
        self.tooth, self.end = -s.length, -s.length - s.tail
        self.ridge = ridge(p)

    def housing(self):
        p, s, face, outer, whole = self.p, self.s, self.face, self.outer, self.whole
        floor, below = self.end - 0.4, self.end - 0.4 - 2 * p.nozzle
        solid = wall_prism(
            [
                (-self.embed, 0), *ridge_profile(*self.ridge),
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
