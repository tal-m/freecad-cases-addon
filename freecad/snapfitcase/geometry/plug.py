# SPDX-License-Identifier: MIT
"""A soft plug around a long slot in a side wall, for a board or flat cable that goes through it.

A long slot would need a long bridge, so the wall gets a notch instead, open at the rim where the
base and lid meet.  The plug fills it: its middle is level with the outside, and a flange inside slides
into a channel from the rim.  The closed case keeps it there.  It prints on the flange, with the slot upright.

Everything is made in a frame on the wall: X is level, Y goes to the rim, and Z = 0 is the outside
and grows into the case.
"""

import math
from dataclasses import dataclass

import Part

from .solids import V, block, finished, need, round_up, shifted, solid_on, x_prism

FLANGE = 2.0  # how far it reaches beyond the notch
SQUEEZE = 0.1  # how much wider than the notch the plug is, on each side
TAPER = math.tan(math.radians(3))  # of the notch's sides, so that it is easy to put in and tight at the end
SLIT = 2 * SQUEEZE  # which closes it
LEAD_IN = 0.5  # of the channel
EPS = 0.01


@dataclass
class Plugged:
    holder: Part.Shape  # what to add to the wall
    cuts: list  # what to take from it after that
    plug: Part.Shape
    flange: Part.Shape
    notch: Part.Face  # as far as the rim, on the outside


def build(body, slot, wall, nozzle, layer, clearance, slit=False):
    """body: with the wall, which is this thick; slot: a Face at Z = 0; slit: from the slot to the rim, to put the plug around something"""
    box = slot.BoundBox
    around = max(2.0, 3 * nozzle)  # of the plug beside and below the slot
    over = max(1.2, 2 * nozzle)  # and above it
    thick = math.ceil(1.5 / layer - 1e-6) * layer  # of the flange
    rail = max(1.2, 2 * nozzle)
    rim = _rim(body, box, around, wall)
    short = box.YMax + over - rim
    more = round_up(max(short, 0), 10)
    need(short < 1e-6, f"The slot is too close to the rim for its plug, or crosses it. Move it {more:.1f} mm away, or change the split height.")

    low, middle, half = box.YMin - around, (box.XMin + box.XMax) / 2, box.XLength / 2 + around
    wide = half + (rim - low) * TAPER  # half the notch, at the rim
    outline = lambda more: _outline(middle, half + more, wide + more, low, rim, 1.5 * around)
    pillar = lambda more, z0, z1: shifted(outline(more), 0, 0, z0).extrude(V(0, 0, z1 - z0))
    above = lambda z0, z1: block(middle - wide, middle + wide, rim - EPS, rim + 5, z0, z1)

    # The flange also carries the piece of a lip on the rim that the notch takes away.
    lip = body.common(above(EPS, wall))
    high = lip.BoundBox.YMax if lip.Volume > EPS else rim
    raised = high > rim + 0.1
    reach, bottom = wide + FLANGE, low - FLANGE
    flange = block(middle - reach, middle + reach, bottom, high, wall, wall + thick)

    play, back = clearance, wall + thick
    pocket = block(middle - reach - play, middle + reach + play, bottom, rim + 5, wall, back)
    _need_room(body, pocket, box)
    out, edge = back + rail, reach + play + rail
    ledge, root = bottom - rail, max(0.1, wall - 0.2)
    holder = x_prism([(ledge - (out - root), root), (ledge, out), (rim, out), (rim, root)], middle - edge, middle + edge)
    groove = holder.common(block(middle - edge, middle + edge, ledge, rim, 0, wall)).cut(body)  # in the wall, for a lip on the other part
    lead_in = x_prism([(rim - LEAD_IN, back - EPS), (rim + 1, back - EPS), (rim + 1, back + LEAD_IN + 1), (rim, back + LEAD_IN)],
                      middle - reach - play, middle + reach + play)
    cuts = [pocket, lead_in, pillar(0, -EPS, out + EPS), above(-EPS, wall)]
    if groove.Volume > EPS:
        holder = holder.cut([groove, shifted(groove, 0, 0, clearance)])

    neck = body.common(pillar(SQUEEZE, 0, wall))
    recess = pillar(0, EPS, wall).common(block(middle - wide, middle + wide, low, rim, wall / 2, wall)).cut(body)
    if recess.Volume > EPS:  # for a lip on the other part: without a slope, the plug's edge would hang over it
        at = recess.BoundBox
        depth = at.ZMin
        slope = [(at.YMin, wall), (at.YMin, depth), (rim, depth - (rim - at.YMin)), (rim + 1, depth - (rim - at.YMin)), (rim + 1, wall)]
        neck = neck.cut(x_prism(slope, middle - wide - 1, middle + wide + 1))
    plug = flange.fuse([neck, lip] if raised else [neck])
    gone = [shifted(slot, 0, 0, -1).extrude(V(0, 0, back + 2))]
    if slit:  # beside one end, so that the plug opens like a gate
        x = box.XMax - 1.0 - SLIT
        need(box.XLength > 4, "The slot is too short for a slit.")
        gone.append(block(x, x + SLIT, (box.YMin + box.YMax) / 2, high + 1, -1, back + 1))
    return Plugged(holder, cuts, finished(plug.cut(gone), "plug"), flange, outline(0))


def _rim(body, box, around, wall):
    """The height of the wall's edge over the slot, which has to be the same everywhere there."""
    found = set()
    for k in range(5):
        x = box.XMin - around + k / 4 * (box.XLength + 2 * around)
        line = Part.makeLine(V(x, box.YMin - around, 0.25 * wall), V(x, box.YMin + 500, 0.25 * wall))
        ends = [[v.Point.y for v in edge.Vertexes] for edge in body.common(line).Edges]
        need(ends, "The wall beside the slot is too narrow for a plug, or not flat.")
        need(len(ends) == 1, "Something else is between the slot and the rim of this part, where the plug has to go.")
        found.add(round(max(ends[0]), 3))
    need(max(found) - min(found) < 0.02, "The rim of this part is not straight over the slot, so a plug does not fit.")
    return min(found)


def _outline(middle, low_half, high_half, low, high, radius):
    """A Face that is a little narrower at the bottom, and round there."""
    points = [V(middle - high_half, high), V(middle - low_half, low), V(middle + low_half, low), V(middle + high_half, high)]
    solid = solid_on(Part.makePolygon(points + points[:1]), V(0, 0, 1))
    corners = [e for e in solid.Edges if e.BoundBox.ZLength > 0.5 and e.BoundBox.YMax < low + EPS]
    solid = solid.makeFillet(min(radius, 0.8 * (high - low)), corners)
    return min(solid.Faces, key=lambda f: f.CenterOfMass.z)


def _need_room(body, pocket, slot):
    """That nothing of this part is where the flange goes."""
    hit = body.common(pocket)
    if hit.Volume < 0.02:
        return
    box = hit.BoundBox
    if box.YMax < slot.YMin and box.XLength > slot.XLength:
        need(False, f"The plug reaches too deep into the case. Move the slot {round_up(box.YMax - pocket.BoundBox.YMin, 10):.1f} mm toward the rim.")
    need(False, "Something of this part is in the way of the plug's flange. Move the slot away from it, or from the end of the wall.")
