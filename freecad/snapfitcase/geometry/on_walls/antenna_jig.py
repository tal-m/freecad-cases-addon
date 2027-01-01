# SPDX-License-Identifier: MIT
"""An antenna jig: a rod with a groove that a wire is wound in, on a flange that is screwed to the outside of a case.
For one that goes in from inside, and clicks in there, see antenna_snap.

It is made standing on the flange, as it is printed: around Z, with the flange's lower side at z = 0, the screws along X
and the wire coming up through the flange at positive X.  A soft seal lies below the flange, with a stub that
fills the hole in the wall around the wire.
"""

import math
from dataclasses import dataclass
from functools import lru_cache

import FreeCAD as App
import Part

from ..basics.screws import clearance_radius, socket_head
from ..basics.solids import V, block, cylinder, need, need_not_negative, need_positive, polygon, round_up, turned

FLANGE = 3.0  # thickness
EDGE = 1.6  # least width of the flange around the wire and the heads of the screws
WIRE_ROOM = 0.8  # of the hole through the case, more than the wire
WRAP = 1.2  # thickness of a seal around the wire
TIGHT = 0.05  # by how much a seal is too narrow for what goes through it, all around; soft filament prints narrower still
RIDGE = 0.25  # how far the ridge around a seal reaches into the hole's wall
LOOSE = 0.1  # between that wall and the rest of the seal


@dataclass(frozen=True)
class Coil:
    """What to wind."""

    inside: float = 5.0  # diameter
    wire: float = 0.8  # diameter
    pitch: float = 2.0
    turns: float = 17.0
    end: float = 3.0  # bare rod above the coil
    seal: bool = True
    threaded: bool = False  # a hole for a screw in the top end
    snaps: bool = False  # held by snaps inside the case, instead of screws from outside

    @property
    def radius(self):
        """To the middle of the wire."""
        return (self.inside + self.wire) / 2


@dataclass
class Jig:
    solid: Part.Shape
    seal: Part.Shape  # as printed, with its upper side at z = 0; or None
    gap: float  # between the case and the flange, with the seal squeezed
    thick: float  # all that the screws go through


def screw_distance(coil, f):
    """From the middle of the coil to each screw, so that its head passes the wire, and its hole the one for the wire."""
    beside = coil.radius + coil.wire / 2 + socket_head(f.d)[0] / 2 + 1.5
    return max(beside, coil.radius + wire_hole(coil) + 1.0 + f.radius)


def wire_hole(coil):
    """Radius of the hole in the case."""
    return coil.wire / 2 + WRAP if coil.seal else (coil.wire + WIRE_ROOM) / 2


def flange(layer):
    """Its thickness."""
    return round_up(FLANGE, 1 / layer)


def seal_gap(coil, layer):
    """Between the case and the flange, with the seal squeezed."""
    return 2 * layer if coil.seal else 0.0


def lead(coil, layer):
    """Straight wire from the outside of the case to the coil."""
    return (0.0 if coil.snaps else seal_gap(coil, layer) + flange(layer)) + coil.wire / 2


def _half_width(coil, f):
    return max(coil.radius + (coil.wire + WIRE_ROOM) / 2, socket_head(f.d)[0] / 2) + EDGE


def footprint(coil, f, z0, z1):
    """The outline of the flange, between two heights."""
    far, half = screw_distance(coil, f), _half_width(coil, f)
    return block(-far, far, -half, half, z0, z1).fuse([cylinder(x, 0, z0, z1, half) for x in (-far, far)]).removeSplitter()


@lru_cache(maxsize=8)  # because the groove takes a while, and the case changes more often
def build(coil, f, nozzle, layer, clearance, wall):
    """The Jig for a Coil, whose shapes must not be changed.  f: the Fastener of its screws; wall: thickness"""
    low, seal, gap = flange(layer), None, seal_gap(coil, layer)
    rod, cuts = standing_rod(coil, f, nozzle, layer, low)
    solid = footprint(coil, f, 0, low).fuse(rod)
    distance, bore = screw_distance(coil, f), clearance_radius(f.d, clearance)
    screws = lambda z0, z1: [cylinder(x, 0, z0, z1, bore) for x in (-distance, distance)]
    cuts += [channel(coil, 0.3, -1, low + coil.wire), *screws(-1, low + 1)]  # beside the rod as well, for the bend into the groove
    if coil.seal:
        thick = 4 * layer
        stub = turned(stopper(wire_hole(coil), 0.0, wall), App.Placement(V(coil.radius, 0, -thick), App.Rotation()))
        seal = footprint(coil, f, -thick, 0).fuse(stub).cut([channel(coil, -2 * TIGHT, -thick - wall - 1, 1), *screws(-thick - 1, 1)])
    return Jig(solid.cut(cuts).removeSplitter(), seal, gap, low + gap)


def channel(coil, more, z0, z1):
    """For the straight wire."""
    return cylinder(coil.radius, 0, z0, z1, (coil.wire + more) / 2)


def round_solid(z0, z1, r0, r1):
    """Around Z, from radius r0 at z0 to r1 at z1."""
    return cylinder(0, 0, z0, z1, r0) if abs(r0 - r1) < 1e-9 else Part.makeCone(r0, r1, z1 - z0, V(0, 0, z0))


def stopper(radius, bevel, wall, rounded=round_solid):
    """What fills a hole of this radius through a wall, from z = 0 down, with a ridge around it that is squeezed.

    bevel: of the hole's inner edge; rounded: makes a round solid from (z0, z1, radius at z0, radius at z1)"""
    r, deep = radius - LOOSE, wall - bevel  # deep: where the bevel starts
    high = min(LOOSE + RIDGE, 0.45 * deep)
    middle, out = -deep / 2, r + high
    parts = [rounded(-deep, 0, r, r), rounded(middle - high, middle, r, out), rounded(middle, middle + high, out, r)]
    if bevel:
        parts.append(rounded(-wall, -deep, r + bevel, r))
    return parts[0].fuse(parts[1:]).removeSplitter()


def top_radius(coil, f):
    """Of a top end with a hole for a screw."""
    return f.around if coil.threaded else 0.0


def _land(layer):
    """What is left between two turns."""
    return max(layer, 0.2)


def _depths(coil, layer):
    """(radius of the groove's bottom, how deep it is)

    It is a V at 45 degrees, which prints without support and centres the wire."""
    seat = coil.wire / math.sqrt(2)  # from its bottom to the wire's middle
    return coil.radius - seat, min(seat, (coil.pitch - _land(layer)) / 2)


def rod_radius(coil, layer):
    return sum(_depths(coil, layer))


def standing_rod(coil, f, nozzle, layer, low):
    """(the rod from this height on, what to cut from it) with the wire lying on what the rod stands on"""
    need_positive(Coil_diameter=coil.inside, Wire_diameter=coil.wire, Number_of_turns=coil.turns)
    need_not_negative(Bare_end=coil.end)
    land = _land(layer)
    need(coil.pitch >= max(coil.wire + 0.1, 2 * land) - 1e-6, f"The pitch must be at least {max(coil.wire + 0.1, 2 * land):.2f} mm for this wire.")
    bottom, deep = _depths(coil, layer)
    need(bottom >= max(1.0, 1.5 * nozzle), "The coil is too narrow for this wire: too little would be left of the rod inside it.")
    rod = bottom + deep

    start = low + coil.wire / 2  # of the coil, so that the wire lies on the flange and not in it
    end = start + coil.turns * coil.pitch + coil.end
    solid = cylinder(0, 0, low - 0.1, end, rod)
    cuts = [_groove(coil, bottom, rod, deep, start)]
    if coil.threaded:
        head = max(top_radius(coil, f), rod)
        if head > rod + 1e-6:
            solid = solid.fuse(Part.makeCone(rod, head, head - rod, V(0, 0, end)))
            end += head - rod
        top = end + f.deep + 1.5
        solid = solid.fuse(cylinder(0, 0, end, top, head))
        cuts.append(cylinder(0, 0, top - f.deep, top + 1, f.radius))
    return solid, cuts


def _groove(coil, bottom, rod, deep, start):
    """What the wire is wound in, as a solid.  It reaches a little out of the rod."""
    out = 0.05
    corners = [V(bottom, 0, start), V(rod + out, 0, start + deep + out), V(rod + out, 0, start - deep - out)]
    # Not makeLongHelix, along which the profile gets distorted
    helix = Part.makeHelix(coil.pitch, coil.pitch * coil.turns, coil.radius)
    helix.translate(V(0, 0, start))
    return Part.Wire(helix.Edges).makePipeShell([polygon(corners)], True, True)
