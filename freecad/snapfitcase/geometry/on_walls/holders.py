# SPDX-License-Identifier: MIT
"""What stands on the inside of a wall to hold wires, cables and loose parts.

Everything is made around the origin of its own frame, which is on the outside of the wall: Z goes
into the case, and Y points up when the part is printed, unless Z does.  All of it prints without supports.
"""

import math
from dataclasses import dataclass

import FreeCAD as App
import Part

from ..basics.screws import clearance_radius, socket_head
from ..basics.solids import V, block, cylinder, need, x_prism, z_prism
from .walls import root_of

ROOT2 = math.sqrt(2)


@dataclass
class Wall:
    """Where something stands."""

    inside: float  # its thickness
    upright: bool  # in the printer
    nozzle: float
    layer: float

    @property
    def root(self):
        """Where what stands on it starts, a little inside it."""
        return root_of(self.inside)


# --------------------------------------------------------------------------
# A bracket over two posts
# --------------------------------------------------------------------------

BESIDE = 0.5  # beside the posts


def bracket_thickness(distance):
    return max(3.0, distance / 15)


def bracket(wall, distance, height, held, f, clearance):
    """The bar from post to post along X.  height: of the posts; held: thickness of what it keeps down.

    In the middle it reaches down between the posts.  It prints upside down."""
    thick, half = bracket_thickness(distance), distance / 2
    low, wide = wall.inside + height, f.around
    pad = half - f.around - BESIDE
    need(pad >= 1.5, "The two circles are too close together for something between the posts.")
    bar = block(-half, half, -wide, wide, low, low + thick).fuse([cylinder(x, 0, low, low + thick, wide) for x in (-half, half)])
    # It is one layer too deep, so that it presses.
    bar = bar.fuse(block(-pad, pad, -wide, wide, wall.inside + held - wall.layer, low + 0.1))
    bore = clearance_radius(f.d, clearance)
    return bar.cut([cylinder(x, 0, low - 1, low + thick + 1, bore) for x in (-half, half)]).removeSplitter()


# --------------------------------------------------------------------------
# Loops for wires
# --------------------------------------------------------------------------

LOOP_WIDTH = 4.0
WIRE_PLAY = 0.3


def loop(wall, wire, up_and_down=False):
    """(solid, hole through it) for a wire along the wall: along X, or along Y if up_and_down, which is only for an upright wall."""
    r, t, half = wire / 2 + WIRE_PLAY, max(1.2, 2 * wall.nozzle), LOOP_WIDTH / 2
    z, root, far = wall.inside, wall.root, 50.0
    front = z + 2 * r + t
    if up_and_down:
        solid = x_prism([(half, root), (half, front), (-half, front), (-half - (front - root), root)], -r - t, r + t)
        return solid, block(-r, r, -far, far, z, z + 2 * r)
    eaves = lambda radius: (ROOT2 - 1) * radius  # above the middle, of a roof at 45 degrees over a circle
    peak = lambda radius: ROOT2 * radius
    if wall.upright:
        hole = [(-r, z), (-r, z + 2 * r), (eaves(r), z + 2 * r), (peak(r), z + r), (eaves(r), z)]
        low = -r - t
        outside = [(low - (front - root), root), (low, front), (eaves(r + t), front), (peak(r + t), z + r), (peak(r + t), root)]
    else:
        gable = lambda radius, start: [
            (-radius, start), (-radius, z + r + eaves(radius)), (0, z + r + peak(radius)), (radius, z + r + eaves(radius)), (radius, start)
        ]
        hole, outside = gable(r, z), gable(r + t, root)
    return x_prism(outside, -half, half), x_prism(hole, -far, far)


# --------------------------------------------------------------------------
# Strain relief for a cable
# --------------------------------------------------------------------------


@dataclass
class Relief:
    block: Part.Shape  # on the wall, below the cable
    cuts: list  # into it
    clamp: Part.Shape  # over the cable
    path: Part.Shape  # of the cable inside
    screw: float  # length
    size: float  # how far everything reaches from the cable


def relief(wall, cable, f, clearance):
    """A cable comes through the wall along Z and is squeezed between two notches, by two screws beside it."""
    r = cable / 2
    gap = max(0.6, 0.2 * cable)  # that the screws can close
    notch = ROOT2 * r - gap / 2  # its depth, and half its width
    long = max(2 * f.around, 8.0)
    side = notch + 0.8 + max(socket_head(f.d)[0] / 2, f.around)
    half, thick = side + f.around, max(3.0, notch + 1.5)
    f = f.below(thick)
    deep = max(f.deep + 1.0, notch + 1.5)
    z, end, top = wall.inside, wall.inside + long, -gap / 2
    low = top - deep
    if wall.upright:
        solid = x_prism([(top, wall.root), (top, end), (low, end), (low - (end - wall.root), wall.root)], -half, half)
    else:
        solid = block(-half, half, low, top, wall.root, end)
    corner = ROOT2 * r
    wedge = lambda sign: z_prism([(-corner - 1, sign), (0, -sign * corner), (corner + 1, sign)], z, end + 1)
    middle = (z + end) / 2
    bores = lambda radius, start, length: [Part.makeCylinder(radius, length, V(x, start, middle), V(0, -1, 0)) for x in (-side, side)]
    clamp = block(-half, half, -top, -top + thick, z + BESIDE, end)
    return Relief(
        block=solid,
        cuts=[wedge(1), *bores(f.radius, top + 0.01, f.deep)],
        clamp=clamp.cut([wedge(-1), *bores(clearance_radius(f.d, clearance), -top + thick + 1, thick + 2)]),
        path=cylinder(0, 0, z + 0.05, end + 10, r),
        screw=f.screw_through(thick, f.deep),
        size=max(half, deep + long, thick + 1),
    )


def standing(x, y, right):
    """The frame at this place on the wall, with X in this direction."""
    return App.Placement(V(x, y), App.Rotation(right, V(0, 0, 1).cross(right), V(0, 0, 1), "ZXY"))
