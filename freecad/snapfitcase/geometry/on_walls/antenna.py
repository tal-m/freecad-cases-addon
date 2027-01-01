# SPDX-License-Identifier: MIT
"""An antenna jig on a wall: a rod outside, to wind the antenna on."""

from dataclasses import replace

import FreeCAD as App
import Part

from ..basics.solids import UP, V, block, cylinder, lifted, need, turned
from . import antenna_jig, antenna_snap, antenna_tuning, holders
from .site import HALF_TURN
from .walls import EPS, is_solid, standing_post, touch

USUAL_LEAD = 5.0  # straight wire of an antenna inside a case without a board


class Jig:
    """For the one circle of a Site."""

    def __init__(self, site):
        need(len(site.holes) == 1, "An antenna jig needs exactly one circle in the sketch, in its middle.")
        p, self.site, self.centre = site.p, site, site.holes[0].Center
        turn = p.turn
        if turn and p.coil.snaps and site.upright:
            site.warn("In a side wall the snaps of an antenna jig stay side by side, so that they print without supports.")
            turn = 0.0
        level = site.level * (-1 if site.level.x < 0 else 1)  # to the right in the sketch
        self.frame = holders.standing(self.centre.x, self.centre.y, App.Rotation(UP, -turn).multVec(level)) * HALF_TURN  # looks out of the case
        self.coil = self._wound() if p.antenna else p.coil
        self.fastener = site.fastener(p.screw or 2.0)
        self.snap = antenna_snap.Snap(self.coil, self.fastener, site.wall, p.nozzle, p.layer, p.clearance) if self.coil.snaps else None

    @property
    def footprint(self):
        """Of its flange, one mm high."""
        return turned(self.snap.footprint(0, 1) if self.snap else antenna_jig.footprint(self.coil, self.fastener, 0, 1), self.frame)

    def _wound(self):
        """The Coil for what the antenna is for."""
        site, p, centre = self.site, self.site.p, self.centre
        a, inside = p.antenna, p.lead
        if site.board:
            box = p.board.BoundBox
            along, across = box.XLength, box.YLength
            out = site.inward.Rotation.multVec(UP)
            a = replace(a, edge=site.upright, board=(across, along) if abs(out.x) > abs(out.y) else (along, across))
            inside = inside or site.board.distToShape(Part.Vertex(centre.x, centre.y, site.wall))[0]
        inside = inside or USUAL_LEAD
        lead = inside + site.wall + antenna_jig.lead(replace(p.coil, wire=a.wire or antenna_tuning.USUAL_WIRE), p.layer)
        found = antenna_tuning.wind(a, lead, p.layer)
        site.result.chosen.update(copper=found.copper, inside=found.inside, pitch=found.pitch, length=found.length, lead=inside)
        for doubt in antenna_tuning.doubts(a, found):
            site.warn(doubt)
        covered = f", inside a cover {a.cover.distance:.0f} mm away" if a.cover.share else ", without a cover"
        site.result.coil = (
            f"{found.turns:.1f} turns for {a.frequency:g} MHz, {found.inside:g} mm wide inside, {found.pitch:g} mm from turn to turn, "
            f"{found.turns * found.pitch:.0f} mm high{covered}. The wire is {found.length:.0f} mm long from the board on, {lead:.0f} mm of it straight"
            + ("" if a.length else f", with {100 * (antenna_tuning.TRIM - 1):.0f} % to trim")
        )
        site.coils.append(f"{found.length:.0f} mm of wire, {found.wire:g} mm thick ({found.copper:g} mm copper)")
        return replace(p.coil, inside=found.inside, wire=found.wire, pitch=found.pitch, turns=found.turns)

    def build(self):
        site = self.site
        coil, f, frame = self.coil, self.fastener, self.frame
        outside, seal = self._snapped(frame) if self.snap else self._screwed(coil, f, frame)
        if site.result.coil:
            site.result.coil += f". The jig stands {-outside.BoundBox.ZMin:.0f} mm out of the wall"
        if any(touch(other, outside) for _name, other in [("", site.body), *site.others]):
            site.warn("The antenna jig runs into something. Move the circle.")
        if seal:
            site.result.seal = turned(seal, site.inward * frame)
        start = antenna_jig.lead(coil, site.p.layer)
        site.result.axis = [site.inward.multVec(frame.multVec(V(0, 0, z))) for z in (start, start + coil.turns * coil.pitch)]
        if coil.threaded and f.insert:
            site.coils.append(f"{'an' if coil.snaps else 'another'} insert for the top end" + (f" ({f.insert})" if coil.snaps else ""))

    def _snapped(self, frame):
        """(what of the jig is outside, its seal in the jig's frame) for one that goes in from inside, with snaps on the wall that hold its flange"""
        site = self.site
        sizes = self.snap
        up = round(frame.Rotation.inverted().multVec(site.rising).y) if site.upright else 0
        flat = turned(sizes.footprint(-0.7 * site.wall, -0.3 * site.wall), frame)
        need(is_solid(site.body, flat, 0.999), "The antenna jig's flange and its snaps do not fit on this wall. Move the circle, or use screws.")
        site.adds += [turned(snap, frame) for snap in sizes.snaps(up)]
        site.cuts.append(turned(sizes.opening(up), frame))
        jig = antenna_snap.build(sizes)
        solid = jig.solid.copy()
        solid.Placement = frame
        site.free.append(("The antenna jig's flange", turned(sizes.footprint(-sizes.tooth[2], -site.wall - 0.05), frame)))
        long = solid.BoundBox.ZLength
        if touch(site.body, turned(block(-sizes.half, sizes.half, -sizes.half, sizes.half, -site.wall - long, -sizes.bed), frame)):
            site.warn(f"The antenna jig goes in from inside, and needs {long:.0f} mm behind the wall for that. There is less, so screw it on from outside instead.")
        site.margins[self.centre.x, self.centre.y] = sizes.outer + (sizes.tooth[2] if up else 0) + 1
        site.loose(solid, UP)
        return turned(cylinder(0, 0, 0.05, long - sizes.bed, sizes.around), frame), sizes.seal(up) if self.coil.seal else None

    def _screwed(self, coil, f, frame):
        """(what of the jig is outside, its seal in the jig's frame) for one that is screwed into the wall.  Its wire comes out through a hole below it."""
        site, p = self.site, self.site.p
        jig = antenna_jig.build(coil, f, p.nozzle, p.layer, p.clearance, site.wall)
        f = f.below(jig.thick)
        distance, more = antenna_jig.screw_distance(coil, f), f.deep + site.thinnest - site.wall
        flange = turned(antenna_jig.footprint(coil, f, -0.7 * site.wall, -0.02), frame)
        if not is_solid(site.body, flange):
            site.warn("The antenna jig's flange is not all on a flat, closed wall. Move the circle, or turn the jig.")
        for x in (-distance, distance):
            at = frame.multVec(V(x, 0, 0))
            if more > 0.01:
                site.adds.append(standing_post(at, f.around, site.wall, more, site.slope))
            site.cuts.append(cylinder(at.x, at.y, -EPS, f.deep, f.radius))
        at = frame.multVec(V(coil.radius, 0, 0))
        site.cuts.append(cylinder(at.x, at.y, -EPS, site.wall + max(more, 0) + 1, antenna_jig.wire_hole(coil)))
        way = Part.makeCircle(antenna_jig.wire_hole(coil), V(at.x, at.y))
        site.gaps = [*site.gaps, Part.Face(Part.Wire(way))]
        solid = jig.solid.copy()
        solid.Placement = frame * lifted(jig.gap)
        site.loose(solid, UP, f, f.screw_through(jig.thick, f.deep))
        site.margins[self.centre.x, self.centre.y] = distance + 2 * f.around + max(more, 0) + 1
        return solid, jig.seal and turned(jig.seal, lifted(4 * p.layer))
