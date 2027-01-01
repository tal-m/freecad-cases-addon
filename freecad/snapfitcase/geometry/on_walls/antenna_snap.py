# SPDX-License-Identifier: MIT
"""An antenna jig that goes in from inside a case: its rod comes out through a round hole, and two snaps on the wall hold its flange.

In the jig's frame, z = 0 is the outside of the wall and the case is below it, so that the jig prints standing on its flange here too.
Without a seal, a collar on the flange fills the hole, and the wire goes through it.  With one, a soft sleeve around the rod fills it,
and the wire goes through that.  It is squeezed between rod and wall, because snaps are too weak to squeeze a flat one, and a
bevel on the hole's inner edge keeps it from coming out.
"""

import math
from dataclasses import dataclass
from functools import lru_cache, partial

import FreeCAD as App
import Part

from ..basics.snaps import GENTLE, length_for
from ..basics.solids import V, block, cylinder, polygon, revolved, round_up, shifted, turned, y_prism
from . import antenna_jig
from .walls import BITE, GUSSET, PLAY, WIDTH, arm_thickness, snap_arm, tooth_end

LEAST = 3.0  # thickness of the flange
REST = 0.8  # least width of the flange that lies on the wall, around a seal
RIM = 1.2  # thickness of the flange at its edge, away from the snaps


@dataclass(frozen=True)
class Snap:
    """The sizes.  Depths are from the outside of the wall into the case."""

    coil: antenna_jig.Coil
    f: object  # the Fastener for the top end
    wall: float  # thickness
    nozzle: float
    layer: float
    clearance: float

    @property
    def collar(self):
        """Radius of the jig in the hole."""
        top = antenna_jig.top_radius(self.coil, self.f)
        if self.coil.seal:  # which must go over the rod; the wire goes through the seal
            return max(antenna_jig.rod_radius(self.coil, self.layer), top)
        return max(self.coil.radius + self.coil.wire / 2 + 0.15 + max(0.8, 1.5 * self.nozzle), top)

    @property
    def wire_at(self):
        """From the middle to the straight wire."""
        return self.collar + 1.2 * self.nozzle + self.coil.wire / 2 if self.coil.seal else self.coil.radius

    @property
    def around(self):
        """Radius of all that is outside."""
        return max(self.collar, self.wire_at + self.coil.wire / 2)

    @property
    def hole(self):
        """Radius of the hole in the wall."""
        return self.around + antenna_jig.WRAP if self.coil.seal else self.collar + self.clearance + 0.1

    @property
    def bevel(self):
        """Of the hole's inner edge, so that the seal cannot come out."""
        return min(0.8, self.wall / 2) if self.coil.seal else 0.0

    # The flange and its snaps

    @property
    def half(self):
        """Half of the flange's width."""
        return self.hole + self.bevel + (REST if self.coil.seal else 1.6)

    @property
    def thick(self):
        """Of a snap."""
        return arm_thickness(self.nozzle)

    @property
    def flange(self):
        """Its thickness, which gives the snaps the length that they need to bend."""
        return round_up(max(LEAST, length_for(self.thick, BITE, GENTLE) + PLAY), 1 / self.layer)

    @property
    def bed(self):
        """Depth of the flange's inner side."""
        return self.wall + self.flange

    @property
    def tooth(self):
        """(where the tooth of a snap begins, how far it stands out, where the snap ends)"""
        out = self.clearance + BITE
        start = self.bed - self._bevel - self.clearance + PLAY
        return start, out, tooth_end(start, out)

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
        return cylinder(0, 0, z0, z1, self.half).fuse(block(-self.outer, self.outer, -self._across, self._across, z0, z1))

    @property
    def _across(self):
        """Half the width of the bar that reaches from snap to snap."""
        return max(self.collar, WIDTH / 2)

    def flange_solid(self):
        """A bar between the snaps, as thick as these are long, and around it a round rim, which a slope carries."""
        a, low, top = self.half, -self.bed, -self.wall
        slope = min(a - self.collar, self.flange - RIM)
        rim = revolved([(0, low), (a - slope, low), (a - slope, top - RIM - slope), (a, top - RIM), (a, top), (0, top)])
        solid = rim.fuse(block(-a, a, -self._across, self._across, low, top))
        c = self._bevel
        edge = [(a - c - 1, low - 1), (a + 1, low + c + 1), (a + 1, low - 1)]
        return solid.cut([y_prism([(side * x, z) for x, z in edge], -a - 1, a + 1) for side in (-1, 1)])

    def opening(self, up):
        """The hole.  up: along Y, 1 or -1, for a roof that prints as a short bridge; 0 for none"""
        r, deep = self.hole, self.wall - self.bevel
        hole = _roofed(up, -self.wall - 0.01, 0.01, r, r)
        return hole.fuse(_roofed(up, -self.wall - 0.01, -deep, r + self.bevel + 0.01, r)) if self.bevel else hole

    def snaps(self, up):
        """The two on the wall.  up: along Y, 1 or -1, in a side wall, where they have a slope below them; or 0"""
        start, out, _end = self.tooth
        near = self.half + self.clearance
        arm = shifted(snap_arm(self.wall, start, out, self.thick, WIDTH, bool(up)), near, 0)
        found = []
        for side, axis in ((1, V(1, 0, 0)), (-1, V(0, 1, 0))):  # turned over, one of them to the other side
            snap = turned(arm, App.Placement(V(), App.Rotation(axis, 180)))
            found.append(snap.mirror(V(), V(0, 1, 0)) if up == side else snap)
        return found

    def seal(self, up):
        """A sleeve around the rod that fills the hole, which has a roof if up is not 0, with a tight hole for the wire."""
        sleeve = antenna_jig.stopper(self.hole, self.bevel, self.wall, partial(_roofed, up))
        tight, low = antenna_jig.TIGHT, -self.wall - 1
        return sleeve.cut([cylinder(0, 0, low, 1, self.collar - tight), cylinder(self.wire_at, 0, low, 1, self.coil.wire / 2 - tight)])


def _roofed(up, z0, z1, r0, r1):
    """Around Z, from radius r0 at z0 to r1 at z1, with a flat roof that touches the circle."""
    solid = antenna_jig.round_solid(z0, z1, r0, r1)
    if not up:
        return solid

    def outline(r, z):
        side, flat = r / math.sqrt(2), r * (math.sqrt(2) - 1)
        return polygon([V(x, up * y, z) for x, y in ((-side, side), (-flat, r), (flat, r), (side, side))])

    return solid.fuse(Part.makeLoft([outline(r0, z0), outline(r1, z1)], True, True))


@lru_cache(maxsize=8)  # as in antenna
def build(sizes):
    """The Jig for a Snap, in its place, whose shapes must not be changed."""
    s, coil = sizes, sizes.coil
    rod, cuts = antenna_jig.standing_rod(coil, s.f, s.nozzle, s.layer, 0.0)
    solid = s.flange_solid().fuse([cylinder(0, 0, -s.wall - 0.1, 0, s.collar), rod])
    cuts.append(cylinder(s.wire_at, 0, -s.bed - 1, coil.wire, coil.wire / 2 + 0.15))
    return antenna_jig.Jig(solid.cut(cuts).removeSplitter(), None, 0.0, s.flange)
