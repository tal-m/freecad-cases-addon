# SPDX-License-Identifier: MIT
"""Lids that leave sideways: one that slides off in grooves, and a cover that the box pulls out of like a drawer.

The base is as high as the inside.  A lid slides off along +X, and a drawer comes out toward +Y.
"""

import math
from dataclasses import dataclass

import FreeCAD as App
import Part

from ..basics.outline import Outline, Rect
from ..basics.snaps import groove_depth, note_bending, ridge_and_groove, tab_length, tail_beyond
from ..basics.solids import UP, V, block, need, round_up, thin_wall, x_prism, y_prism, z_prism
from . import hinges, lid_screws
from .shell import Params, Result

DRAWER_GRIP, DRAWER_PLATE = 1.5, 1.6  # how far a drawer's front stands out at the sides, and its extra thickness


@dataclass
class Box:
    """What they are built from, in the frame of their motion."""

    p: Params
    outline: Outline  # that the outside is one wall from
    wall: float  # thickness of the side walls
    cavity: Part.Shape
    result: Result
    straight: float = 0.0  # from here on, a sliding lid is as wide as the shell
    head: lid_screws.Head = None  # of the screw that holds it

    @property
    def shell(self) -> Rect:
        return self.outline.bounds


def sleeve(p):
    """Thickness of the walls of a cover."""
    return thin_wall(p.nozzle)


def rail(p, head):
    """(thickness of a sliding lid, how far its sloping edges reach into the walls)"""
    thick = max(p.top, head.lid if head else 0)
    return thick, min(thick, thin_wall(p.nozzle))


def tab_height(p):
    """(lower, upper edge) of the snap tab in each side of a drawer's cover."""
    slit = 2 * p.nozzle
    floor, roof = p.bed + slit + 1.0, p.total_height - slit - 1.0
    width = min(p.tab_width, roof - floor)
    low = floor + (roof - floor - width) / 2
    return low, low + width


# --------------------------------------------------------------------------
# A sliding lid
# --------------------------------------------------------------------------


def sliding(box):
    """(base, lid) with a lid in 45 degree grooves."""
    p, s, split, head, result = box.p, box.shell, box.p.total_height, box.head, box.result
    side = box.wall
    thick, deep = rail(p, head)
    top = split + thick
    end = s.x1 + side
    middle, half = (s.y0 + s.y1) / 2, s.high / 2
    outer = box.outline.prism(side, p.bed, top)

    def slab(gap, above):
        """The lid, or the room for it: wider by a gap, and open above."""
        gap += 0.05  # keeps the corners of the sloping edges from ending in a point
        a, b, high = s.y0 - gap, s.y1 + gap, top + above
        across = [(a - deep, split), (b + deep, split), (b, split + deep), (b, high), (a, high), (a, split + deep)]
        # A bevel cannot take all of the height, so it starts deeper.
        deeper = box.outline.beveled(gap + deep, split - 1, split + deep, deep, top=True)
        parts = [deeper.cut(box.outline.prism(gap + deep + 1, split - 2, split))]
        if high > split + deep + 1e-6:  # upright above the sloping edges
            parts.append(box.outline.prism(gap, split + deep, high))
        else:
            across = across[:2] + across[3:5]
        return x_prism(across, box.straight, end + 2).fuse(parts)

    result.rim_beside_lid = side - p.clearance * math.sqrt(2) - 0.05
    base = outer.cut([box.cavity, slab(p.clearance * math.sqrt(2), 1.0)])  # clearance across the sloping faces
    lid = slab(0.0, 0.0).common(outer)
    result.lid_motion = App.Placement(V(), hinges.ALONG_X)
    if head:
        radius = lid_screws.end_radius(p, head)
        base_cuts, lid_cuts = lid_screws.cuts(p, head, [(end - radius, middle)], split, top, result, nut_turn=math.pi / 2)
        base, lid = base.cut(base_cuts), lid.cut(lid_cuts)
        grip = end - 2 * radius - 6
    else:
        base, lid, root = _end_snap(box, base, lid, thick, top, end - side / 2, middle, min(12.0, 1.2 * half) / 2)
        grip = root - 4
    # Grooves for a fingertip
    sunk = min(0.5, thick / 3)
    grooves = [[(x - sunk - 0.1, top + 0.1), (x, top - sunk), (x + sunk + 0.1, top + 0.1)] for x in (grip, grip - 2.0, grip - 4.0)]
    return base, lid.cut([y_prism(q, middle - 0.6 * half, middle + 0.6 * half) for q in grooves])


def _end_snap(box, base, lid, thick, top, x, middle, half):
    """(base, lid, where the tab starts): a tongue between two slits lifts over the end wall, at x,
    and its ridge drops into a groove there."""
    p, s, split = box.p, box.shell, box.p.total_height
    e, slit = p.engagement, 2 * p.nozzle
    least = 2 * (e + p.clearance) + p.nozzle  # with half a line at both sides of the groove
    need(box.wall >= least - 1e-6, f"Side wall thickness must be at least {round_up(least):.2f} mm for a snap with this engagement.")
    end = s.x1 + box.wall
    length = tab_length(thick, e, 0.5 * (end - s.x0))
    note_bending(box.result, thick, e, length)
    root = x - length

    def downward(deep):
        """A tooth with its edge this far below the lid."""
        return [(x - deep - 0.2, split + 0.2), (x, split - deep), (x + deep + 0.2, split + 0.2)]

    slits = [block(root, end + 1, y, y + slit, split - 1, top + 1) for y in (middle - half - slit, middle + half)]
    lid = lid.cut(slits).fuse(y_prism(downward(e), middle - half, middle + half))
    base = base.cut(y_prism(downward(e + p.clearance), middle - half - slit, middle + half + slit))
    return base, lid, root


# --------------------------------------------------------------------------
# A drawer
# --------------------------------------------------------------------------


def drawer(box):
    """(base, cover): the box pulls out of a sleeve, which prints standing on its closed end."""
    p, s, split, top = box.p, box.shell, box.p.total_height, box.p.roof
    c, side = p.clearance, box.wall
    wall = sleeve(p)
    around = c + wall
    outside = s.around(side)
    x0, x1, y0, edge = outside.x0, outside.x1, outside.y0, outside.y1
    # The front plate ends level with the floor, which lies on the printer's bed.
    base = box.outline.prism(side, p.bed, split).fuse(
        [
            block(x0, x1, edge - side - 0.1, edge, p.bed, split),
            block(x0 - around - DRAWER_GRIP, x1 + around + DRAWER_GRIP, edge, edge + DRAWER_PLATE, p.bed, top),
        ]
    )
    a, b, front, corner = x0 - around, x1 + around, y0 - around, 0.8 * wall  # its corners on the bed are cut at 45 degrees
    footprint = [(a + corner, front), (b - corner, front), (b, front + corner), (b, edge), (a, edge), (a, front + corner)]
    lid = z_prism(footprint, p.bed - around, top)
    lid = lid.cut(block(x0 - c, x1 + c, y0 - c, edge + 1, p.bed - c, split + c))
    grooves, slits, ridges = _side_snaps(box, x0, x1, y0, edge)
    box.result.lid_motion = App.Placement(V(), App.Rotation(UP, V(0, -1, 0)))
    return base.cut([box.cavity] + grooves), lid.cut(slits).fuse(ridges)


def _side_snaps(box, x0, x1, y0, edge):
    """(grooves for the base, slits and ridges for the cover) near the opening, in both sides."""
    p = box.p
    wall, slit, tail = sleeve(p), 2 * p.nozzle, tail_beyond(p)
    depth = groove_depth(p, p.engagement, "these snaps")
    length = tab_length(wall, p.engagement, 0.5 * (edge - y0))
    note_bending(box.result, wall, p.engagement, length)
    ridge = edge - tail - depth
    root = ridge - length
    teeth, notch = ridge_and_groove(p, depth, ridge, ridge + min(p.clearance, 0.1))
    beyond = p.clearance + wall + 1
    slot = [(0.01, root), (beyond, root), (beyond, edge + 1), (0.01, edge + 1)]
    low, high = tab_height(p)
    grooves, slits, ridges = [], [], []
    for sign, face in ((-1, x0), (1, x1)):
        flat = lambda profile, z0, z1: z_prism([(face + sign * out, y) for out, y in profile], z0, z1)
        # The groove goes up to the rim, so that it has no roof.
        grooves.append(flat(notch, low - slit / 2, p.total_height + 1))
        ridges.append(flat(teeth, low, high))
        slits += [flat(slot, z, z + slit) for z in (low - slit, high)]
    return grooves, slits, ridges
