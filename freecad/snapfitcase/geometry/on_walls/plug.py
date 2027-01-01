# SPDX-License-Identifier: MIT
"""A soft plug around a slot, for a board or flat cable that goes through it: build() in a side wall, build_flat() in the bottom or top.

A long slot would need a long bridge, so the wall gets a notch instead, open at the rim where the
base and lid meet.  The plug fills it: its middle is level with the outside, and a flange inside slides
into a channel from the rim.  The closed case keeps it there.  It prints on the flange, with the slot upright.

The bottom and top print flat, so there the slot can have any shape.  The plug is pushed in from the inside, and its flange
clicks into a ring there.

Everything is made in a frame on the wall: Z = 0 is the outside and grows into the case.  In a side wall X is level, and Y goes to the rim.
"""

import math
from dataclasses import dataclass

import Part

from ..basics.solids import UP, V, block, face_prism, finished, need, prism, round_up, shifted, x_prism, y_prism, z_prism
from .walls import EPS, grown, is_solid, root_of

FLANGE = 2.0  # how far it reaches beyond the notch
FLANGE_PLAY = 0.1  # more clearance for the flange than for the middle: its first layer spreads on the bed
CHANNEL = 0.2  # how much wider the channel is than the flange, on each side without other clearance, and how much deeper
BEVEL = 0.4  # of the edges on the bed, for the same reason
TAPER = math.tan(math.radians(3))  # of the notch's sides, so that it is easy to put in and centred at the end
SLIT = 0.2
LONG = 4  # a slot that is this many times as long as it is thick is for a board, and seals along its long sides
SNUG = 0.05  # most clearance there
PRESS = 0.15  # how far a ridge on each of them presses into the board, if that were hard
LEAD_IN = 0.5  # of the channel
CATCH = 0.7  # how far the ridge in the ring reaches over the channel


@dataclass
class Plugged:
    holder: Part.Shape  # what to add to the wall
    cuts: list  # what to take from it after that
    plug: Part.Shape
    flange: Part.Shape
    notch: Part.Face  # as far as the rim, on the outside


def build(body, slot, way, wall, nozzle, layer, play, slit=False):
    """body: with the wall, which is this thick; slot: a Face at Z = 0; way: the same with clearance, to cut from the plug;
    play: how much smaller the plug is than its place, on each side.  The case does not depend on it, so that only the plug has to be
    printed again after a change; slit: from the slot to the rim, to put the plug around something"""
    box = slot.BoundBox
    around, over, thick, rail = _sizes(nozzle, layer)
    rim = _rim(body, box, around, wall)
    short = box.YMax + play + over - rim
    more = round_up(max(short, 0), 10)
    need(short < 1e-6, f"The slot is too close to the rim for its plug, or crosses it. Move it {more:.1f} mm away, or change the split height.")

    low, middle, half = box.YMin - around, (box.XMin + box.XMax) / 2, box.XLength / 2 + around
    wide = half + (rim - low) * TAPER  # half the notch, at the rim
    outline = lambda more: _outline(middle, half + more, wide + more, low, rim, 1.5 * around - 0.15)
    pillar = lambda more, z0, z1: face_prism(outline(more), z0, z1)
    above = lambda z0, z1: block(middle - wide, middle + wide, rim - EPS, rim + 5, z0, z1)

    # The flange also carries the piece of a lip on the rim that the notch takes away.
    lip = body.common(above(EPS, wall))
    high = lip.BoundBox.YMax if lip.Volume > EPS else rim
    raised = high > rim + 0.1
    reach, bottom = wide + FLANGE, low - FLANGE
    side, back = reach + CHANNEL, wall + thick
    room = back + CHANNEL
    half_flange = side - play - FLANGE_PLAY
    flange = block(middle - half_flange, middle + half_flange, bottom, high, wall, back)

    pocket = block(middle - side, middle + side, bottom, rim + 5, wall, room)
    _need_room(body, pocket, box)
    out, edge = room + rail, side + rail
    ledge, root = bottom - rail, root_of(wall)
    holder = x_prism([(ledge - (out - root), root), (ledge, out), (rim, out), (rim, root)], middle - edge, middle + edge)
    groove = holder.common(block(middle - edge, middle + edge, ledge, rim, 0, wall)).cut(body)  # in the wall, for a lip on the other part
    lead_in = x_prism([(rim - LEAD_IN, room - EPS), (rim + 1, room - EPS), (rim + 1, room + LEAD_IN + 1), (rim, room + LEAD_IN)],
                      middle - side, middle + side)
    cuts = [pocket, lead_in, pillar(0, -EPS, out + EPS), above(-EPS, wall)]
    if groove.Volume > EPS:
        holder = holder.cut([groove, shifted(groove, 0, 0, CHANNEL)])

    neck = body.common(pillar(-play, 0, wall)).cut(block(middle - wide, middle + wide, low - 1, low + play, -1, wall))  # it stands on the flange
    recess = pillar(0, EPS, wall).common(block(middle - wide, middle + wide, low, rim, wall / 2, wall)).cut(body)
    if recess.Volume > EPS:  # for a lip on the other part: without a slope, the plug's edge would hang over it
        at = recess.BoundBox
        depth = at.ZMin
        slope = [(at.YMin, wall), (at.YMin, depth), (rim, depth - (rim - at.YMin)), (rim + 1, depth - (rim - at.YMin)), (rim + 1, wall)]
        neck = neck.cut(x_prism(slope, middle - wide - 1, middle + wide + 1))
    plug = flange.fuse([neck, lip] if raised else [neck])
    plug = _pierced(plug, box, way, back, layer)
    if slit:
        need(box.XLength > 4, "The slot is too short for a slit.")
        plug = finished(plug.cut(_slit(way.BoundBox, high, around, back)), "plug")
    return Plugged(holder, cuts, plug, flange, outline(0))


def build_flat(body, slot, way, wall, nozzle, layer, play, slit=False):
    """Like build(), in the bottom or top."""
    around, _over, thick, rail = _sizes(nozzle, layer)
    back, side = wall + thick, around + FLANGE + CHANNEL
    wider = lambda by, z0, z1: face_prism(grown(slot, by, rounded=True), z0, z1)
    need(is_solid(body, wider(around, 0, wall)), "A plug needs a flat, closed wall all around the slot. Move the slot away from the edge, or from other openings.")
    # The ring, with a ridge that has slopes of 45 degrees on both sides
    top = back + 2 * CATCH + layer
    clear = body.common(wider(side + rail, wall + EPS, top)).Volume < 0.02
    need(clear, "Something of this part is in the way of the plug's flange, or of the ring that holds it. Move the slot away from it.")
    holder = wider(side + rail, root_of(wall), top)
    narrow = side - CATCH
    cuts = [
        wider(side, wall, back), _tapered(slot, side, narrow, back, back + CATCH), wider(narrow, back + CATCH, back + CATCH + layer),
        _tapered(slot, narrow, side, back + CATCH + layer, top), wider(side, top, top + 1), wider(around, -EPS, wall + EPS),
    ]
    flange = wider(side - play - FLANGE_PLAY, wall, back)
    plug = _pierced(flange.fuse(wider(around - play, 0, wall + EPS)), slot.BoundBox, way, back, layer)
    if slit:
        points = way.OuterWire.discretize(200)
        far = max(q.x for q in points)
        ends = [q.y for q in points if q.x > far - 0.01]
        y = (min(ends) + max(ends)) / 2
        plug = finished(plug.cut(block(far - 0.3, far + side + 1, y - SLIT / 2, y + SLIT / 2, -1, back + 1)), "plug")
    return Plugged(holder, cuts, plug, flange, grown(slot, around, rounded=True))


def _tapered(face, by0, by1, z0, z1):
    """Between two heights, wider by by0 and by1 there."""
    ends = [shifted(grown(face, by, rounded=True), 0, 0, z).OuterWire for by, z in ((by0, z0), (by1, z1))]
    return Part.makeLoft(ends, True, True)


def _pierced(plug, slot, way, back, layer):
    """With the slot, and bevelled edges on the bed."""
    plug = finished(plug.cut(_passage(slot, way, back, layer)), "plug")
    return plug.makeChamfer(BEVEL, [e for e in plug.Edges if e.BoundBox.ZMin > back - EPS])


def _sizes(nozzle, layer):
    """How much of the plug there is beside and below the slot, and above it; thickness of the flange, and of what is around that"""
    rail = max(1.2, 2 * nozzle)
    return max(2.0, 3 * nozzle) + 0.1, rail, math.ceil(1.5 / layer - 1e-6) * layer, rail


def room(slot, rim, wall, nozzle, layer):
    """Two corners of the box that a plug and its holder need, for the BoundBox of a slot."""
    around, _over, thick, rail = _sizes(nozzle, layer)
    low, out = slot.YMin - around, wall + thick + CHANNEL + rail
    beside = around + (rim - low) * TAPER + FLANGE + CHANNEL + rail
    return V(slot.XMin - beside, low - FLANGE - rail - thick - CHANNEL - rail - 0.2, 0), V(slot.XMax + beside, rim, out)


def _passage(slot, way, back, layer):
    """What to cut from the plug for the board: `way`, but for a long slot closer to its long sides, and with a ridge along each."""
    passage = face_prism(way, -1, back + 1)
    level = slot.XLength > slot.YLength
    if max(slot.XLength, slot.YLength) < LONG * min(slot.XLength, slot.YLength):
        return passage
    box = way.BoundBox
    if level:
        low, high, most, start, end, along = slot.YMin, slot.YMax, box.YMax, box.XMin - 1, box.XMax + 1, x_prism
    else:
        low, high, most, start, end, along = slot.XMin, slot.XMax, box.XMax, box.YMin - 1, box.YMax + 1, y_prism
    gap, bite = min(SNUG, most - high), min(PRESS, 0.1 * (high - low))
    tip = back - round(back / 2 / layer) * layer  # one whole layer, about halfway through
    ridges = []
    for face, inward in ((low - gap, 1), (high + gap, -1)):
        beyond, top, out = face - inward * 5, face + inward * (gap + bite), gap + bite
        # The walls that are closer, and the ridge on them with slopes of 45 degrees
        ridge = [(face, tip - out), (top, tip), (top, tip + layer), (face, tip + layer + out)]
        ridges.append(along([(beyond, -2), (face, -2), *ridge, (face, back + 2), (beyond, back + 2)], start, end))
    return passage.cut(ridges)


def _slit(box, high, around, back):
    """From near one end of the slot to the edge, so that the plug opens like a gate.

    It slants outward, so that the gasket presses the end of the gate onto the rest."""
    x, y, up = box.XMax - 1.0, (box.YMin + box.YMax) / 2, high - box.YMax
    slope = min(up, around) / up
    wide = SLIT * math.hypot(1, slope)
    end = x + slope * (high + 1 - box.YMax)
    return z_prism([(x - wide, y), (x, y), (x, box.YMax), (end, high + 1), (end - wide, high + 1), (x - wide, box.YMax)], -1, back + 1)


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
    solid = prism(points, UP)
    corners = [e for e in solid.Edges if e.BoundBox.ZLength > 0.5 and e.BoundBox.YMax < low + EPS]
    solid = solid.makeFillet(min(radius, 0.8 * (high - low), 0.95 * low_half), corners)
    return min(solid.Faces, key=lambda f: f.CenterOfMass.z)


def _need_room(body, pocket, slot):
    """That nothing of this part is where the flange goes."""
    hit = body.common(pocket)
    if hit.Volume < 0.02:
        return
    box = hit.BoundBox
    if box.YMax < slot.YMin and box.XLength > slot.XLength:
        need(False, f"The plug reaches too deep into the case. Move the slot {round_up(box.YMax - pocket.BoundBox.YMin, 10):.1f} mm toward the rim.")
    place, middle = pocket.BoundBox, (slot.XMin + slot.XMax) / 2
    text = "Something of this part is in the way of the plug's flange"
    ends = [q.BoundBox for q in hit.Solids]
    before, after = (max(by, default=0) for by in ([q.XMax - place.XMin for q in ends if q.XMax < middle], [place.XMax - q.XMin for q in ends if q.XMin > middle]))
    need(bool(before) == bool(after), f"{text}, beside the slot. Move the slot {round_up(max(before, after), 10):.1f} mm away from it, or from the end of the wall.")
    need(not before, f"{text}, on both sides of the slot. It needs a wall that is {round_up(before + after, 10):.1f} mm longer, or a shorter slot.")
    need(False, f"{text}. Move the slot away from it.")
