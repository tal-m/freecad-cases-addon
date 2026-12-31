# SPDX-License-Identifier: MIT
"""An antenna jig that goes in from inside a case: its rod comes out through a round hole, and two snaps on the wall hold its flange.

In the jig's frame, z = 0 is the outside of the wall and the case is below it, so that the jig prints standing on its flange here too.
From the flange a collar reaches through the hole, for the wire, and to keep the jig in its middle.  The seal is a ring around
the collar, with a thin lip that leans outward and is bent by the wall: snaps are too weak to squeeze a flat one.
"""

import math
from dataclasses import dataclass
from functools import lru_cache

import Part

from . import antenna
from .snaps import MAX_STRAIN, length_for
from .solids import FAR, V, block, cylinder, round_up, x_prism, y_prism, z_prism

LEAST = 3.0  # thickness of the flange
BITE = 0.6  # of the snaps
WIDTH = 8.0  # of the snaps
PLAY = 0.1  # of the flange between the wall and the snaps
CORNER = 2.5  # cut off the flange
ROOT = 0.2  # how far the snaps start inside the wall
GUSSET = 1.0  # at the foot of a snap


@dataclass(frozen=True)
class Snap:
    """The sizes.  Depths are from the outside of the wall into the case."""

    coil: antenna.Coil
    f: object  # the Fastener for the top end
    wall: float  # thickness
    nozzle: float
    layer: float
    clearance: float

    @property
    def collar(self):
        """Its radius, which all that is above it is within."""
        around = self.coil.radius + self.coil.wire / 2 + 0.15 + max(0.8, 1.5 * self.nozzle)
        return max(around, antenna.top_radius(self.coil, self.f))

    @property
    def hole(self):
        """Radius of the hole in the wall."""
        return self.collar + self.clearance + 0.1

    # The seal

    @property
    def foot(self):
        """Height of its flat ring."""
        return 2 * self.layer

    @property
    def lip(self):
        """(thickness, height) of its lip"""
        return 1.1 * self.nozzle, max(1.4, 2.5 * self.nozzle)

    @property
    def squeeze(self):
        """By how much the lip is bent."""
        return 0.75 * self.nozzle

    @property
    def gap(self):
        """Between the wall and the flange."""
        return self.foot + self.lip[1] - self.squeeze if self.coil.seal else 0.0

    # The flange and its snaps

    @property
    def half(self):
        """Half of the flange's width."""
        return self.hole + (0.5 + sum(self.lip) if self.coil.seal else 1.6)

    @property
    def thick(self):
        """Of a snap."""
        return max(1.2, 2 * self.nozzle)

    @property
    def flange(self):
        """Its thickness, which gives the snaps the length that they need to bend."""
        return round_up(max(LEAST, length_for(self.thick, BITE, 0.9 * MAX_STRAIN) + PLAY - self.gap), 1 / self.layer)

    @property
    def bed(self):
        """Depth of the flange's inner side."""
        return self.wall + self.gap + self.flange

    @property
    def tooth(self):
        """(where the tooth of a snap begins, how far it stands out, where the snap ends)"""
        out = self.clearance + BITE
        start = self.bed - self._bevel - self.clearance + PLAY
        return start, out, start + 2.5 * out + 0.4

    @property
    def _bevel(self):
        """Of the flange's edge below the tooth."""
        return BITE + 0.2

    @property
    def outer(self):
        """From the middle to the outside of the snaps when these are bent."""
        return self.half + self.clearance + self.thick + max(GUSSET, BITE + 0.2)

    def footprint(self, z0, z1):
        """What the jig and its snaps take of the wall."""
        return block(-self.outer, self.outer, -self.half, self.half, z0, z1)

    def flange_solid(self):
        a, b = self.half, self.half - CORNER
        solid = z_prism([(b, -a), (a, -b), (a, b), (b, a), (-b, a), (-a, b), (-a, -b), (-b, -a)], -self.bed, -self.wall - self.gap)
        c = self._bevel
        edge = [(a - c - 1, -self.bed - 1), (a + 1, -self.bed + c + 1), (a + 1, -self.bed - 1)]
        return solid.cut([y_prism([(side * x, z) for x, z in edge], -a - 1, a + 1) for side in (-1, 1)])

    def opening(self, up):
        """The hole.  up: along Y, 1 or -1, for a roof that prints as a short bridge; 0 for none"""
        r, z0, z1 = self.hole, -self.wall - 0.01, 0.01
        solid = cylinder(0, 0, z0, z1, r)
        if not up:
            return solid
        side, flat = r / math.sqrt(2), r * (math.sqrt(2) - 1)
        return solid.fuse(z_prism([(x, up * y) for x, y in ((-side, side), (-flat, r), (flat, r), (side, side))], z0, z1))

    def snaps(self, up):
        """The two on the wall.  up: along Y, 1 or -1, in a side wall, where they have a slope below them; or 0"""
        start, out, end = self.tooth
        near, root = self.half + self.clearance, self.wall - min(ROOT, self.wall / 2)
        far, tip = near + self.thick, start + out
        profile = [
            (near, root), (near, start), (near - out, tip), (near - out, tip + 0.4), (near, end),
            (far, end), (far, self.wall + GUSSET), (far + GUSSET, self.wall), (far + GUSSET, root),
        ]
        reach = WIDTH / 2 + (end - root if up else 0)
        found = [y_prism([(side * x, -depth) for x, depth in profile], -reach, reach) for side in (-1, 1)]
        if up:
            half = WIDTH / 2
            sloped = [(up * half, -root), (up * half, -end), (-up * half, -end), (-up * reach, -root)]
            found = [snap.common(x_prism(sloped, -FAR, FAR)) for snap in found]
        return found

    def seal(self):
        """As it is printed.  It reaches into the flange, not the wall, by as much as it is bent."""
        low = -self.wall - self.gap - self.squeeze
        top = low + self.foot
        thick, high = self.lip
        inner = self.hole + 0.2
        ring = cylinder(0, 0, low, top, inner + thick + 0.2)
        ring = ring.cut(cylinder(0, 0, low - 1, top + 1, self.collar + 0.2))
        root = min(0.2, self.foot / 2)
        corners = [V(inner - root, 0, top - root), V(inner - root + thick, 0, top - root), V(inner + high + thick, 0, top + high), V(inner + high, 0, top + high)]
        lip = Part.Face(Part.makePolygon(corners + corners[:1])).revolve(V(), V(0, 0, 1), 360)
        return ring.fuse(Part.makeSolid(lip) if lip.ShapeType == "Shell" else lip).removeSplitter()


@lru_cache(maxsize=8)  # as in antenna
def build(sizes):
    """The Jig for a Snap, in its place, whose shapes must not be changed."""
    s, coil = sizes, sizes.coil
    rod, cuts = antenna.standing_rod(coil, s.f, s.nozzle, s.layer, 0.0)
    solid = s.flange_solid().fuse([cylinder(0, 0, -s.wall - s.gap - 0.1, 0, s.collar), rod])
    cuts.append(antenna.channel(coil, 0.3, -s.bed - 1, coil.wire))
    return antenna.Jig(solid.cut(cuts).removeSplitter(), s.seal() if coil.seal else None, 0.0, s.flange)
