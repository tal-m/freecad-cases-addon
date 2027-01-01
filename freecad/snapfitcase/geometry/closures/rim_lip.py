# SPDX-License-Identifier: MIT
"""A lip on the inner edge of the base's rim, in a recess in the lid's wall, for cases without a gasket.

It centres the lid and covers the gap.  Under a hinged lid it ends some way before the hinge, so
that the lid can turn, and there it also keeps the lid from being pulled off the hinge.
"""

import math
from itertools import product

from ..basics.solids import FAR, UP, V, CaseError, block, shifted, without, x_prism

ROOT = 0.2  # how far it goes down into the wall, so that the two really merge
BEFORE_HINGE = 12.0  # from the axis to the end of the lip
OVER = 0.1  # above the lip
HIGHEST = 5.0  # that a hinged lid opens past, and at most a sixth of the way from the hinge to the front
EPS = 0.01


def size(p):
    """((width, height) or None, a note or None)"""
    if p.gasket > 0 or p.full_height or p.lip <= 0:
        return None, None
    room = p.side - p.clearance  # for the lip and what is left of the lid's wall
    most = room - p.nozzle
    if most < p.nozzle - 1e-6:
        return None, f"The side wall is too thin for a lip; {2 * p.nozzle + p.clearance:.2f} mm is the least."
    width, note = min(p.lip_width or min(2 * p.nozzle, room / 2), most), None
    if p.lip_width and width < p.lip_width - 1e-6:
        note = f"The lip is {width:.2f} mm wide instead of {p.lip_width:g} mm, to leave some of the lid's wall."
    elif width < p.nozzle - 1e-6:
        width, note = p.nozzle, f"The lip is {p.nozzle:g} mm wide, because one line is the least."
    above = p.roof - p.parting - OVER - max(3 * p.layer, 0.6)
    height = min(p.lip, above)
    if height < 2 * p.layer - 1e-6:
        return None, "The lid is too thin for a lip on the base."
    return (width, height), note


def _note_height(p, height, result):
    if height < p.lip - 0.005:
        why = "so that the lid can open past it" if result.hooks else "as there is no more room in the lid"
        result.warnings.append(f"The lip is {height:.1f} mm high instead of {p.lip:g} mm, {why}.")


def build(outline, p, result):
    """Change the base and lid of the result, which rest on each other at the parting plane."""
    found, note = size(p)
    if note:
        result.warnings.append(note)
    if not found:
        return
    (width, height), c, z = found, p.clearance, p.parting
    hinge = _Hinge(p, result, z, outline) if result.hooks else None
    if hinge:
        height = hinge.height = min(height, HIGHEST, hinge.far / 6)
    result.lip_height = height
    _note_height(p, height, result)
    ring = lambda inner, outer, low, high: outline.prism(outer, low, high).cut(outline.prism(inner, low - 1, high + 1))
    lip = ring(0, width, z - ROOT, z + height)
    try:
        recess = ring(-c, width + c, z - EPS, z + height + OVER)
    except CaseError:  # too narrow somewhere
        recess = ring(0, width + c, z - EPS, z + height + OVER)
    gaps = ring(0, width, z - ROOT - 0.1, z - ROOT / 2).cut(result.base).Solids  # where the base has no rim to stand on
    gaps = [_tall(q, z, height) for q in gaps if q.Volume > 1e-4]
    if hinge:
        gaps += _at_tabs(result.lid, outline, p, width)
        # While the lid turns, it also moves a little toward the front, or back, and most so near the hinge.  At the front the
        # clearance is usually enough, and there may be snaps that should stay whole.
        aside = lambda by: shifted(recess, *(hinge.out * by)[:2])
        wider = [aside(hinge.shift(hinge.away)).common(hinge.behind(hinge.away - hinge.far + 1.0)).cut(outline.prism(0, z - 1, z + height + 1))]
        least = hinge.shift(hinge.far)
        if abs(least) > c + 0.05:
            wider.append(aside(math.copysign(abs(least) - c, least)))
        recess = recess.fuse(wider)
        lip, recess = lip.cut(hinge.behind(0.0)), recess.cut(hinge.behind(c))
    filled = _around(gaps, c)  # where the lid has no recess, so that there can be no lip either
    lip, recess = without(lip, filled + _around(gaps, 2 * c + 0.1)), without(recess, filled)
    pieces = [q for q in lip.Solids if q.Volume > 2 * p.nozzle * width * height]  # not crumbs
    if pieces:
        result.base, result.lid = result.base.fuse(pieces), result.lid.cut(recess)


def _at_tabs(lid, outline, p, width):
    """Blocks over the snaps of a hinged lid behind its wall: they swing toward the wall as it opens, and would hit a lip."""
    z, more = p.parting, width + 1.0
    try:
        near = outline.prism(0, z - 2, z - 1).cut(outline.prism(-4 * p.nozzle, z - 3, z))
    except CaseError:  # too narrow for that, and so for snaps
        return []
    boxes = [q.BoundBox for q in near.common(lid).Solids]
    return [block(b.XMin - more, b.XMax + more, b.YMin - more, b.YMax + more, z - 2, z + p.lip + 1) for b in boxes]


def _tall(solid, z, height):
    """The slice of a gap, from below the rim to above the lip."""
    low = min(solid.Faces, key=lambda f: f.CenterOfMass.z)
    face = shifted(low, 0, 0, z - 1 - low.CenterOfMass.z)
    return face.extrude(V(0, 0, height + 2))


def _around(gaps, more):
    """What is less than about this far from them."""
    found = []
    for q in gaps:
        b = q.BoundBox
        whole = q.Volume > (1 - 1e-6) * b.XLength * b.YLength * b.ZLength
        if whole or min(b.XLength, b.YLength) < more:  # a block, or so narrow that copies would not touch each other
            found.append(block(b.XMin - more, b.XMax + more, b.YMin - more, b.YMax + more, b.ZMin, b.ZMax))
        else:
            found += [shifted(q, x * more, y * more) for x, y in product((-1, 0, 1), repeat=2)]
    return found


class _Hinge:
    """How the lid turns away from the lip."""

    def __init__(self, p, result, z, outline):
        self.axis = result.lid_motion.Base
        out = UP.cross(result.lid_motion.Rotation.multVec(UP))
        toward = result.hooks[0].placement.Rotation.multVec(V(0, -1, 0))
        self.out = out if out.dot(toward) > 0 else out * -1  # out of the wall with the hinge
        self.z, self.height = z, 0.0  # height: of the lip
        reach = [self.axis.dot(self.out) - v.Point.dot(self.out) for v in outline.face.Vertexes]
        self.far = max(reach)
        self.away = min(BEFORE_HINGE, self.far / 2)

    def shift(self, distance):
        """How far a point of the lip, seen from the lid, has gone toward the hinge when it leaves the recess."""
        return ((self.axis.z - self.z) * self.height - self.height**2 / 2) / distance

    def behind(self, more):
        """Everything nearer to the hinge than the end of the lip, which leans to the front by as much as the lid shifts."""
        slope, low, high = self.shift(self.away) / self.height, -3.0, self.height + 3.0
        start = more - self.away
        profile = [(start - slope * low, low), (FAR, low), (FAR, high), (start - slope * high, high)]
        solid = x_prism(profile, -FAR, FAR)
        turn = math.degrees(math.atan2(self.out.y, self.out.x)) - 90
        solid.rotate(V(), UP, turn)
        at = self.out * self.axis.dot(self.out)
        return shifted(solid, at.x, at.y, self.z)
