# SPDX-License-Identifier: MIT
"""What holds a hinged lid at its front wall: snap tabs outside or inside it, or spring catches in pockets behind it."""

from dataclasses import replace

from ..basics.snaps import (
    CANTILEVER, MAX_STRAIN, groove_depth, length_for, note_bending, ridge_and_groove, spread, strain, tab_length, tail_beyond, tooth,
)
from ..basics.solids import block, need_split, shifted, wall_prism, x_prism
from . import hinges
from .kinds import SLOTS_INSIDE

STOP = 3.0  # width of the stops beside a tab
STOP_HIGH = 2.5  # how far those outside go up
BESIDE = 4.6  # room beside a tab for the stops
LIP = 2.5  # how far the lip of an inside snap stands out


def spring_gap(p):
    """Between the legs of a spring catch, where they are widest; a slot hinge needs more travel."""
    return 3.0 if p.slots_inside else 2.0


def pocket_depth(p):
    """Depth of the pockets for tabs or catches behind the front wall."""
    n, c = p.nozzle, p.clearance
    if p.inside_snap:
        return 3 * n + 2 * c + p.engagement + 0.2
    if p.inside_spring:
        return c + 4 * n + spring_gap(p) + 0.6
    if p.outside_snap and p.slots_inside:
        return 3 * n + 2 * c + 0.5 * p.gasket
    return 0.0


def _note(rim, xs, what):
    rim.result.held_by = len(xs)
    rim.result.note_count(len(xs), rim.p.count, what)


def _stops(rim, x, half, axis, forward):
    """Small ribs on the lid, at both sides of a tab, that keep it from shifting off its hinge.

    They stand in the tab's pocket against its rear wall or, if forward, against the front one.
    """
    p, front = rim.p, rim.shell.y0
    c, t, g, parting = p.clearance, 3 * p.nozzle, p.gasket, p.parting
    if forward:
        # The front of the lid swings out a little as it rises, so the ribs lean back.
        lean = min(0.5, (axis[1] - parting + (g + t) / 2) / (axis[0] - front))
        y, thick = front + c, t + 0.5 * g
        profile = [(y, 0.2), (y, 0), (y + lean * (g + t), -g - t), (y + thick, -g - t), (y + thick, 0.2)]
    else:
        y = front + pocket_depth(p) - c
        profile = [(y, 0.2), (y, -g), (y - t, -g - t), (y - t, 0.2)]
    profile = [(y, parting + z) for y, z in profile]
    return [x_prism(profile, start, start + STOP) for start in (x - half - 1 - STOP, x + half + 1)]


def stopped_outside(p):
    """Whether snaps outside need stops in front of the lid, because its tongues could slide out of their slots."""
    return p.outside_snap and p.slots


def _places(rim):
    """(width, middles) of the tabs along the front wall"""
    p = rim.p
    beside = BESIDE if pocket_depth(p) > 0 or stopped_outside(p) else 0.0
    return spread(p, rim.front[0] + 0.5, rim.front[1] - 0.5, beside)


def outer_stops(rim):
    """On the base, beside the tabs: they go up in front of the lid's wall and keep it from being pulled forward."""
    p, motion, surface = rim.p, rim.result.lid_motion.Base, rim.shell.y0 - rim.p.side
    c, high = p.clearance, min(STOP_HIGH, p.roof - p.parting)
    out = c + high * hinges.stop_lean(high, motion.z - p.parting, motion.y - surface)
    front, low = out + 3 * p.nozzle, -p.gasket - 1.0
    profile = [(-0.4, -p.gasket), (c, -p.gasket), (c, 0), (out, high), (front, high), (front, low), (-0.4, low - front - 0.4)]
    width, xs = _places(rim)
    return [
        shifted(wall_prism(profile, start, start + STOP), x, surface, p.parting) for x in xs for start in (-width / 2 - 1 - STOP, width / 2 + 1)
    ]


def _pocket(rim, x, half, low):
    """Room for a tab and its stops, behind the front wall."""
    front = rim.shell.y0
    return block(x - half - BESIDE, x + half + BESIDE, front, front + pocket_depth(rim.p), low, rim.p.roof + 1)


def tabs(rim, axis):
    """(base cuts, lid cuts, lid adds) for tabs along the front wall, inside or outside it."""
    p, s = rim.p, rim.shell
    parting, top = p.parting, p.roof
    n, c, e = p.nozzle, p.clearance, p.engagement
    inside, pocketed = p.inside_snap, pocket_depth(p) > 0
    skirt, tail = 3 * n, tail_beyond(p)
    width, xs = _places(rim)
    _note(rim, xs, "snaps")
    half = width / 2
    room = parting - (e + c) - tail - (0.5 if inside else 2.0 + p.bed)
    least = max(2.0, p.gasket + e + c + p.layer)
    need_split(least - room, p.split_height, "these snaps")
    length = tab_length(skirt, e, room, least)
    depth = groove_depth(p, e, "these snaps")
    ridge = parting - length
    low = ridge - depth - tail
    # Profiles are from the wall's surface at the tabs, and outward from there.
    lid = []
    if inside:
        surface = s.y0
        sheet = [(-c - skirt, low), (-c, low), (-c, parting), (0.2, parting), (0.2, top), (-c - skirt, top)]
        teeth, notch = tooth(-c - 0.3, e, ridge), tooth(-0.2, depth, ridge - c)
        points = [(surface - e, ridge), (surface + c, low)]
        # A lip to lift the lid by
        grip = min(7.0, (rim.front[1] - rim.front[0]) / 2)
        lip = [(p.side - 0.2, parting), (p.side + LIP, parting), (p.side + LIP, top), (p.side - 0.2, top)]
        lid.append(shifted(wall_prism(lip, -grip, grip), sum(rim.front) / 2, surface))
    else:
        surface = s.y0 - p.side
        sheet = [(c, low), (c + skirt, low), (c + skirt, top), (-0.2, top), (-0.2, parting), (c, parting)]
        teeth, notch = ridge_and_groove(p, depth, ridge, ridge - c)
        points = [(surface + e, ridge), (surface - c, low)]
    # The lid turns, so the tabs do not leave straight up and may bend a little more.
    bend = max(e, hinges.swing(axis, points, surface, parting - p.gasket, inside))
    advice = {}
    if inside and (p.slots or p.slots_inside):
        advice["advice"] = "On slots, the lid swings forward as it opens; with another hinge style or closure the snaps bend less."
    note_bending(rim.result, skirt, bend, length, **advice)
    cuts = []
    for x in xs:
        cuts.append(shifted(wall_prism(notch, -half - n, half + n), x, surface))
        lid += [shifted(wall_prism(q, -half, half), x, surface) for q in (sheet, teeth)]
        if pocketed:
            cuts.append(_pocket(rim, x, half, low - 0.5 if inside else parting - p.gasket - 3 * n - 0.5))
            lid += _stops(rim, x, half, axis, forward=not inside)
    return cuts, [], lid


def breaks_on_slots(p, deep):
    """Whether snaps inside are likely to break as the lid opens on slots inside the wall, which swing it forward.

    deep: from the hinge to the wall opposite.  Even if the case is high enough for tabs that bend gently"""
    p = replace(p, hinge=SLOTS_INSIDE)
    skirt, e, tongue = 3 * p.nozzle, p.engagement, hinges.Tongue(p)
    out, high = tongue.axis(deep + pocket_depth(p) + 2 * p.nozzle + p.clearance)
    length = max(p.gasket + 2 * e, length_for(skirt, e))
    bend = max(e, hinges.swing((out, high), [(-e, -length), (p.clearance, -length - 2 * e)], 0.0, -p.gasket, True))
    return strain(skirt, bend, length) > 2 * MAX_STRAIN


def catches(rim, axis):
    """(base cuts, lid cuts, lid adds) for V-shaped springs that click into the front wall.

    The outer leg carries a tooth and, through a notch in the wall, a pad to push it in with.  It
    starts level with the top of the lid, on the printer's bed, so the V prints without support.
    """
    p, front = rim.p, rim.shell.y0
    parting, top = p.parting, p.roof
    n, c = p.nozzle, p.clearance
    leg, catch = 2 * n, 1.5 * p.engagement
    depth = groove_depth(p, catch, "this catch")
    pad = parting - p.gasket - min(2.0 if p.slots_inside else 3.0, 0.22 * parting)
    sill = pad - 0.3  # the wall's edge below the pad
    edge = sill - max(1.0, 3 * p.layer) - catch  # of the tooth
    # Between the legs the V has to be at least as steep as 45 degrees on both sides.
    steep = max((spring_gap(p) + 1.6 * leg - (parting - edge)) / 1.25, (depth + 0.3 + 1.6 * leg) / 0.75)
    room, least = edge - 0.3, max(depth + 2 * leg, 1.02 * steep)
    need_split(least - room, p.split_height, "a spring catch with this engagement")
    softness = CANTILEVER / 2  # both legs of the V bend
    length = max(least, min(room, 1.2 * length_for(leg, catch, factor=softness)))
    tip = edge - length
    lean = 0.25 * length  # of the outer leg, so that its end clears the wall when the lid turns
    swing = hinges.swing(axis, [(front - catch, edge), (front + c + lean, tip)], front, sill, True)
    note_bending(rim.result, leg, max(catch, swing), length, softness, what="spring catches")

    # Profiles are from the wall's inner surface, so what is behind it is negative.
    outer, inner = -c, -c - leg  # sides of the outer leg
    rear = inner - spring_gap(p)
    bend = edge - depth - 0.3
    spring = [
        (outer, pad + 0.2), (outer, bend), (outer - lean, tip + 0.6 * leg), (outer - lean - 0.6 * leg, tip), (inner - lean - 0.2, tip),
        (rear - leg, parting), (rear - leg, parting + 0.3), (rear, parting + 0.3), (rear, parting),
        (inner - lean, tip + 1.6 * leg), (inner, bend), (inner, pad + 0.2),
    ]
    push = [(inner, pad), (p.side, pad), (p.side, top), (inner, top)]
    teeth, socket = tooth(outer - 0.3, catch, edge), tooth(-0.2, depth, edge - c)
    width, xs = _places(rim)
    _note(rim, xs, "spring catches")
    half, play = width / 2, 0.4
    base, lid, adds = [], [], []
    for x in xs:
        a, b, outside = x - half - play, x + half + play, front - p.side - 1
        base += [
            _pocket(rim, x, half, tip - 0.3),
            block(a, b, outside, front + 0.01, sill, top + 1),
            shifted(wall_prism(socket, -half - play, half + play), x, front),
        ]
        lid.append(block(a, b, outside, front - rear, parting - 1, top + 1))
        adds += [shifted(wall_prism(q, -half, half), x, front) for q in (spring, push, teeth)]
        adds += _stops(rim, x, half, axis, forward=False)
    return base, lid, adds
