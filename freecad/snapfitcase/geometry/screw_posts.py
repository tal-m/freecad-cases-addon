# SPDX-License-Identifier: MIT
"""A lid that is screwed onto the base, with posts for the screws outside the wall.

Each post is a round column over the whole height, so it prints without support.  Its middle is on a
line at a constant distance around the outline, which puts posts at the corners half inside them.
"""

import math
from dataclasses import replace

import numpy as np

import FreeCAD as App

from . import lid_screws
from .outline import Tab
from .shell import join
from .solids import V, cylinder, need, round_up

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
    result.tabs = [Tab(App.Placement(V(x, y), App.Rotation()), 2 * radius, 0.0) for x, y in centres]
    column = lambda low, high: [cylinder(x, y, low, high, radius) for x, y in centres]
    base = column(p.bed, p.split_height)
    if p.gasket > 0:
        # Beyond the gasket they are higher and stop the lid, so that it is not squeezed too far.
        rim = outline.prism(p.side + 0.3, p.split_height, p.parting + 1)
        base += [stop.cut(rim) for stop in column(p.split_height - 1, p.parting)]
    # The heads are sunk as deep as the screws need to reach their inserts, or to go deep for nuts.
    under = seat.lid - seat.recess
    if not p.nuts:
        under = max(under, p.screw_length - p.insert_length - 1.5)
    seat = replace(seat, recess=max(seat.recess, p.roof - p.parting - under))
    base_cuts, lid_cuts = lid_screws.cuts(p, seat, centres, p.parting, p.roof, result)
    join(outline, p, result, blanks, around + radius + 5, base=base, base_cuts=base_cuts, lid=column(p.parting, p.roof), lid_cuts=lid_cuts)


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
