# SPDX-License-Identifier: MIT
"""A lid that is screwed onto the base, with posts for the screws outside the wall.

The posts hang on the wall: they are only as high as the screws need, with a 45 degree slope to the
wall, below in the base and above in the lid, so they print without support.  Their middles are on a
line at a constant distance around the outline, which puts posts at the corners half inside them.
"""

import math
from dataclasses import replace

import numpy as np

import FreeCAD as App
import Part

from . import lid_screws
from .outline import Tab
from .shell import join
from .solids import UP, V, block, cylinder, need, on_slope, placed, round_up, upside_down, wall_prism

SPACING = 120.0  # of the screws, if their number is not given


def head(p):
    return lid_screws.head(_named(p))


def _named(p):
    """The parameters as lid_screws knows them: `screw_length` is that of the latches here."""
    return replace(p, screw_length=p.lid_screw_length)


def build(outline, p, result, blanks):
    p = _named(p)
    seat = head(p)
    missing = seat.lid - (p.roof - p.parting)
    need(missing <= 1e-6, f"Total height must be at least {round_up(p.total_height + missing):.1f} mm for these screw heads and this split height.")
    around, radius = _distance(p, seat), seat.radius
    centres = _places(outline, p, around, radius)
    result.tabs = [_on_wall(outline, x, y, 2 * radius) for x, y in centres]
    # A post in the frame of its Tab, up to the wall and beyond
    plan = lambda low, high: cylinder(0, 0, low, high, radius).fuse(block(-radius, radius, 0, around, low, high))
    slope = lambda low, high: plan(low - around - radius, high).common(wall_prism(on_slope(-around, radius, low, high), -radius, radius))
    everywhere = lambda shape: [placed(shape, t) for t in result.tabs]

    # The heads are as far above the lid's edge as their inserts ask for, or as low as possible for nuts.
    under = seat.lid - seat.recess
    if not p.nuts:
        under = max(under, p.screw_length - p.insert_length - 1.5)
    under = min(under, p.roof - p.parting - seat.recess)
    top = p.parting + under + seat.recess  # of the posts on the lid
    seat = replace(seat, recess=p.roof - p.parting - under)
    base = everywhere(slope(lid_screws.post_low(p, seat, p.parting, p.roof), p.split_height))
    if p.gasket > 0:
        # Beyond the gasket they are higher and stop the lid, so that it is not squeezed too far.
        rim = outline.prism(p.side + 0.3, p.split_height, p.parting + 1)
        base += [stop.cut(rim) for stop in everywhere(plan(p.split_height - 1, p.parting))]
    outward = [math.degrees(math.atan2(*reversed(tuple(t.placement.Rotation.multVec(V(0, -1, 0)))[:2]))) for t in result.tabs]
    base_cuts, lid_cuts = lid_screws.cuts(p, seat, centres, p.parting, p.roof, result, outward)
    join(
        outline, p, result, blanks, around + radius + 5, base=base, base_cuts=base_cuts,
        lid=everywhere(upside_down(slope(-top, -p.parting))), lid_cuts=lid_cuts,
    )


def _on_wall(outline, x, y, width):
    """The Tab of a post here, which looks away from the nearest point of the outline."""
    nearest = Part.Vertex(x, y, 0).distToShape(outline.face.OuterWire)[1][0][1]
    out = V(x, y) - nearest
    return Tab(App.Placement(V(x, y), App.Rotation(UP, math.degrees(math.atan2(out.x, -out.y)))), width, 0.0)


def _distance(p, seat):
    """From the outline to the screws."""
    least = seat.radius + 0.05  # the posts stay outside the hollow
    if p.gasket <= 0:
        return least
    hole = p.screw / 2 + p.clearance if p.nuts else p.insert_hole / 2
    return max(least, p.side + 0.3 + 2 * p.nozzle + hole)


def _places(outline, p, around, radius):
    """[(x, y)] of the screws, in the corners first and otherwise as far from the others as possible."""
    face = outline.at(around)
    count = p.screw_count or max(4, math.ceil(face.OuterWire.Length / SPACING))
    need(count >= 2, "At least two screws are needed.")
    middle = np.array(tuple(face.CenterOfMass)[:2])
    chosen = []
    for spots in _candidates(face):
        spots = _allowed(np.array(spots).reshape(-1, 2), outline, p, radius)
        while len(chosen) < count and len(spots):
            others = np.array(chosen or [middle])
            room = np.min(np.hypot(*(spots[:, None] - others).transpose(2, 0, 1)), axis=1)
            best = int(np.argmax(np.round(room, 2)))
            if chosen and room[best] < 2 * radius + 1:
                break
            chosen.append(spots[best])
    need(len(chosen) == count, f"There is only room for {len(chosen)} screws.")
    # Counter-clockwise from the front left, so that they keep their numbers
    chosen.sort(key=lambda q: round((math.atan2(*(q - middle)[::-1]) + math.pi) % (2 * math.pi), 4))
    return [(float(x), float(y)) for x, y in chosen]


def _allowed(spots, outline, p, radius):
    """Those where a post does not stand out on the side that must stay clear."""
    if p.clear_side is None:
        return spots
    out = np.array((math.cos(math.radians(p.clear_side)), math.sin(math.radians(p.clear_side))))
    limit = max(v.Point.x * out[0] + v.Point.y * out[1] for v in outline.at(p.side).Vertexes)
    return spots[spots @ out + radius <= limit + 1e-6]


def _candidates(face):
    """(middles of the corners, points everywhere else) on the outline of a face."""
    corners, others = [], []
    for edge in face.OuterWire.Edges:
        first, last = edge.ParameterRange
        if edge.Curve.TypeId == "Part::GeomCircle" and math.pi / 4 < last - first < math.pi - 1e-3:
            q = edge.valueAt((first + last) / 2)
            if not face.isInside(q + (q - edge.Curve.Center) * 1e-3, 1e-6, True):  # not a hollow one
                corners.append((q.x, q.y))
        else:
            others += [(q.x, q.y) for q in edge.discretize(Number=max(3, math.ceil(edge.Length) + 1))]
    return corners, others
