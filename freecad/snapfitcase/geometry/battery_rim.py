# SPDX-License-Identifier: MIT
"""Battery cases with a lid that lies on the rim: held by screws, or hinged.

Box and frame are those of battery_closures.
"""

from dataclasses import replace

import FreeCAD as App
import Part

from . import hinges, latches, lid_screws, screw_posts, springs
from .batteries import HINGE_IN, HINGE_LATCH, HINGE_SCREW, HINGE_SPRING, SCREWS
from .battery_plan import (
    BESIDE, LIP, catch_width, groove_depth, latch_length, pocket_depth, raised_wall, ridge_and_groove, spread, spring_gap, tail_beyond,
)
from .outline import Rect, Sampled, Tab
from .shell import Blanks
from .snaps import CANTILEVER, length_for, note_bending, tab_length, tooth
from .solids import FAR, UP, V, block, fused, need_split, placed, shifted, turned, wall_prism, without, x_prism

STOP = 3.0  # width of the stops beside a tab


def build(box):
    p, lev = box.p, box.levels
    side, s = p.side, box.plan.shell
    outline = box.outline
    whole = s.grown(side, side, side, side)
    place = _hinge_place(box) if p.hinged else None
    hinge = hinges.Hinge([], [])
    if p.hinged and p.slots:
        base, lid, hinge, outline = _slotted(box, place.hooks)
        whole = outline.bounds.around(side)
    else:
        base, lid = outline.prism(side, -p.bottom, lev.split), outline.prism(side, lev.parting, lev.top)
        if p.hinged:
            hinge = hinges.build(box.shared, box.result, place.hooks)
    if p.gasket > 0 and _gasket_inside(box):
        base = fused(base, _squeeze_stop(box, outline))
    if box.shared.hinge_screws:
        return _posts(box, base, lid, hinge)
    if p.closure == HINGE_LATCH:
        return _latched(box, base, lid, whole, box.outline, place, hinge)

    base_cuts, lid_cuts, tabs = _fastening(box, whole)
    below = block(-FAR, FAR, -FAR, FAR, -p.bottom - 60, -p.bottom)
    above = block(-FAR, FAR, -FAR, FAR, lev.top, lev.top + 60)
    base = fused(base, hinge.base).cut([box.cavity, *hinge.cuts, *base_cuts, below])
    lid = fused(lid, hinge.lid).cut(([box.dome] if box.dome else []) + lid_cuts + [above])
    return base, fused(lid, tabs)


def _hinge_place(box):
    """The hinges.Side, on the straight part of the back."""
    s = box.plan.shell
    back = Rect(*box.back, s.y0, s.y1)
    place = hinges.place(back.outline(box.p.rounding), box.shared)
    return place if box.outline.rect else replace(place, sampled=Sampled(box.outline.at(box.p.side)))


def _posts(box, base, lid, hinge):
    """(base, lid) with screws in posts at the wall, opposite the hinge, for a case from a sketch."""
    p, result = box.p, box.result
    screw_posts.build(box.hollow, box.shared, result, Blanks(base, box.cavity, lid, box.dome))
    below = block(-FAR, FAR, -FAR, FAR, -p.bottom - 60, -p.bottom)
    above = block(-FAR, FAR, -FAR, FAR, box.levels.top, box.levels.top + 60)
    base = without(fused(result.base, [q.cut([box.cavity, below]) for q in hinge.base]), hinge.cuts)
    return base, fused(result.lid, [q.cut([box.dome, above]) for q in hinge.lid])


def _latched(box, base, lid, whole, outline, place, hinge):
    """(base, lid) with latches opposite the hinge, or the spring catches of a case from a sketch."""
    latch_places = None
    if box.plan.beside:
        corners, latch_places = _latch_corners(box, whole)
        base, lid = base.cut(corners), lid.cut(corners)
    top = box.levels.top
    nothing = block(0, 1, 0, 1, top + 5, top + 6)
    blanks = Blanks(base, box.cavity, lid, box.dome or nothing)
    if box.shared.spring:
        springs.build(outline, box.shared, box.result, blanks, place, hinge)
    else:
        latches.build(outline, box.shared, box.result, blanks, place, hinge, latch_places)
    return box.result.base, box.result.lid


def _fastening(box, whole):
    """(cuts in the base, cuts in the lid, tabs on the lid) for screws, spring catches or snaps."""
    p, s, lev = box.p, box.plan.shell, box.levels
    motion = box.result.lid_motion.Base
    axis = motion.y, motion.z
    if box.head:
        radius = box.head.radius
        rows = (whole.y0 + radius, whole.y1 - radius) if p.closure == SCREWS else (whole.y0 + radius,)
        centres = [(x, y) for x in (whole.x0 + radius, whole.x1 - radius) for y in rows]
        return *lid_screws.cuts(p, box.head, centres, lev.parting, lev.top, box.result), []
    if p.closure != HINGE_SPRING:
        base_cuts, tabs = _front_snaps(box, axis)
        return base_cuts, [], tabs
    if box.plan.beside:
        width = catch_width(p, True)
        xs = [(s.x0 + box.inner.x0 - p.side) / 2, (s.x1 + box.inner.x1 + p.side) / 2]
    else:
        width, xs = spread(p, box.front[0] + 0.5, box.front[1] - 0.5, BESIDE)
    return _spring_catches(box, xs, width, axis)


def _gasket_inside(box):
    return gasket_ring(box.p, box.plan, box.inner) is not box.plan.shell


def gasket_ring(p, plan, inner):
    """The Rect that the gasket goes around: the batteries only, if there is more in the case."""
    return inner if p.closure in (SCREWS, HINGE_SCREW, HINGE_SPRING) or plan.beside else plan.shell


def _squeeze_stop(box, outline):
    """Beyond the gasket the base is higher and stops the lid, so that it cannot be squeezed too far."""
    p, s, inner, lev = box.p, box.plan.shell, box.inner, box.levels
    side = p.side
    room = lambda extra: side + 0.3 if extra > 0.3 + 2 * p.nozzle else extra + side + 99
    free = inner.grown(room(inner.x0 - s.x0), room(s.x1 - inner.x1), room(inner.y0 - s.y0), room(s.y1 - inner.y1))
    between = lambda r: block(r.x0, r.x1, r.y0, r.y1, lev.split - 2, lev.parting + 1)
    plate = outline.prism(side, lev.split - 1, lev.parting)
    return plate.cut(between(free)).Solids


def _slotted(box, hooks):
    """(base, lid, Hinge, Outline of the outside) with a raised wall behind the lid, and slots in it.

    The lid's tongues have a sloping top, along which they leave the slots when the front of the
    lid is lifted.  The raised wall is low enough to stay clear of the lid's back wall as that turns
    over it.  With flush_back it is only raised at the slots, and elsewhere the lid is as deep as the base.
    """
    p, s, lev, result = box.p, box.plan.shell, box.levels, box.result
    c, side, z, top = p.clearance, p.side, lev.parting, lev.top
    rim, wall = raised_wall(p)
    edge = s.y1 + rim  # the raised wall's inner side
    tongue = hinges.Tongue(p)
    half = hooks[0].width / 2
    # Exactly along the wall: hooks near a rounded corner may be a degree off, which is too much here.
    along = App.Rotation(UP, 180)
    space = c + 0.1  # beside a tab in its slot
    everywhere = lambda profile, more: [
        placed(wall_prism(profile, a - more, b + more), replace(t, placement=App.Placement(V(t.placement.Base.x, edge), along)), z)
        for t in hooks for a, b in tongue.pieces(half, space)
    ]
    whole_length = lambda profile: turned(wall_prism(profile, -FAR, FAR), App.Placement(V(0, edge, z), along))
    crest, height = tongue.crest, top - z
    low = min(height, tongue.most)
    wall_bevel = whole_length([(-1, crest - 1), (low - crest, low), (50, low), (50, height + 9), (-1, height + 9)])

    axis_y, axis_z = tongue.axis(edge)
    result.hooks = hooks
    result.lid_motion = App.Placement(V(hooks[0].placement.Base.x, axis_y, z + axis_z), along * hinges.ALONG_X)
    result.lid_angle = tongue.opening(height, low, c)

    outline = box.outline.stretched(back=rim + wall - side)
    whole = outline.bounds.around(side)
    beyond = lambda y: block(whole.x0 - 1, whole.x1 + 1, y, whole.y1 + 1, lev.split - 2, top + 1)
    raised, room = beyond(edge), [beyond(edge - c)]
    if box.shared.flush_back:
        wide = half + space + 2 * p.nozzle
        at_slots = lambda reach, y, high: [
            block(t.placement.Base.x - reach, t.placement.Base.x + reach, y, whole.y1 + 1, lev.split - 2, high) for t in hooks
        ]
        raised = Part.makeCompound(at_slots(wide, edge, top + 1))
        room = [*at_slots(wide + c + 0.3, edge - c, z + tongue.above(wall) + c), whole_length(tongue.heel(wall))]
    base = outline.prism(side, -p.bottom, lev.split).fuse(outline.prism(side, lev.split - 0.2, top).common(raised))
    lid = outline.prism(side, z, top).cut(room)
    slots = everywhere(tongue.slot(0), space) + [wall_bevel]
    return base, lid, hinges.Hinge([], everywhere(tongue.profile(0, c + 0.6), 0.0), slots), outline


def _latch_corners(box, whole):
    """(corners to cut off the case, Tabs for a latch in each)"""
    p = box.p
    sizes = latches.Sizes(box.shared)
    step, length = whole.y0 + sizes.reach, latch_length(p)
    ends = (whole.x0 - 1, whole.x0 + length), (whole.x1 - length, whole.x1 + 1)
    corners = [block(a, b, whole.y0 - 1, step, -p.bottom - 1, box.levels.top + 1) for a, b in ends]
    half = p.latch_screw_length / 2
    places = [
        Tab(App.Placement(V(x, step), App.Rotation()), sizes.width, 0.0, flip)
        for x, flip in ((whole.x0 + half, False), (whole.x1 - half, True))
    ]
    return corners, places


def _stops(box, x, half, axis, forward):
    """Small ribs on the lid, at both sides of a tab, that keep it from shifting off its hinge.

    They stand in the tab's pocket against its rear wall or, if forward, against the front one.
    """
    p, front = box.p, box.plan.shell.y0
    c, t, g = p.clearance, 3 * p.nozzle, p.gasket
    parting = box.levels.parting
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


def _pocket(box, x, half, low):
    """Room for a tab and its stops, behind the front wall."""
    front = box.plan.shell.y0
    return block(x - half - BESIDE, x + half + BESIDE, front, front + pocket_depth(box.p), low, box.levels.top + 1)


def _front_snaps(box, axis):
    """(base cuts, lid adds) for tabs along the front wall, inside or outside it."""
    p, s, parting, top = box.p, box.plan.shell, box.levels.parting, box.levels.top
    n, c, e = p.nozzle, p.clearance, p.engagement
    inside, pocketed = p.closure == HINGE_IN, pocket_depth(p) > 0
    skirt, tail = 3 * n, tail_beyond(p)
    width, xs = spread(p, box.front[0] + 0.5, box.front[1] - 0.5, BESIDE if pocketed else 0.0)
    half = width / 2
    room = parting - (e + c) - tail - (0.5 if inside else 2.0 - p.bottom)
    least = max(2.0, p.gasket + e + c + p.layer)
    need_split(least - room, box.levels.split, "these snaps")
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
        grip = min(7.0, (box.front[1] - box.front[0]) / 2)
        lip = [(p.side - 0.2, parting), (p.side + LIP, parting), (p.side + LIP, top), (p.side - 0.2, top)]
        lid.append(shifted(wall_prism(lip, -grip, grip), sum(box.front) / 2, surface))
    else:
        surface = s.y0 - p.side
        sheet = [(c, low), (c + skirt, low), (c + skirt, top), (-0.2, top), (-0.2, parting), (c, parting)]
        teeth, notch = ridge_and_groove(p, depth, ridge, ridge - c)
        points = [(surface + e, ridge), (surface - c, low)]
    # The lid turns, so the tabs do not leave straight up and may bend a little more.
    bend = max(e, hinges.swing(axis, points, surface, parting - p.gasket, inside))
    advice = {}
    if inside and (p.slots or box.shared.slots):
        advice["advice"] = "On slots, the lid swings forward as it opens; with another hinge style or closure the snaps bend less."
    note_bending(box.result, skirt, bend, length, **advice)
    cuts = []
    for x in xs:
        cuts.append(shifted(wall_prism(notch, -half - n, half + n), x, surface))
        lid += [shifted(wall_prism(q, -half, half), x, surface) for q in (sheet, teeth)]
        if pocketed:
            cuts.append(_pocket(box, x, half, low - 0.5 if inside else parting - p.gasket - 3 * n - 0.5))
            lid += _stops(box, x, half, axis, forward=not inside)
    return cuts, lid


def _spring_catches(box, xs, width, axis):
    """(base cuts, lid cuts, lid adds) for V-shaped springs that click into the front wall.

    The outer leg carries a tooth and, through a notch in the wall, a pad to push it in with.  It
    starts level with the top of the lid, on the printer's bed, so the V prints without support.
    """
    p, front, parting, top = box.p, box.plan.shell.y0, box.levels.parting, box.levels.top
    n, c = p.nozzle, p.clearance
    leg, catch = 2 * n, 1.5 * p.engagement
    depth = groove_depth(p, catch, "this catch")
    pad = parting - p.gasket - min(2.0 if p.slots else 3.0, 0.22 * parting)
    sill = pad - 0.3  # the wall's edge below the pad
    edge = sill - max(1.0, 3 * p.layer) - catch  # of the tooth
    room, least = edge - (0.3 - p.bottom + p.floor), depth + 2 * leg
    need_split(least - room, box.levels.split, "a spring catch with this engagement")
    softness = CANTILEVER / 2  # both legs of the V bend
    length = max(least, min(room, 1.2 * length_for(leg, catch, factor=softness)))
    tip = edge - length
    lean = 0.25 * length  # of the outer leg, so that its end clears the wall when the lid turns
    swing = hinges.swing(axis, [(front - catch, edge), (front + c + lean, tip)], front, sill, True)
    note_bending(box.result, leg, max(catch, swing), length, softness)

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
    half, play = width / 2, 0.4
    base, lid, adds = [], [], []
    for x in xs:
        a, b, outside = x - half - play, x + half + play, front - p.side - 1
        base += [
            _pocket(box, x, half, tip - 0.3),
            block(a, b, outside, front + 0.01, sill, top + 1),
            shifted(wall_prism(socket, -half - play, half + play), x, front),
        ]
        lid.append(block(a, b, outside, front - rear, parting - 1, top + 1))
        adds += [shifted(wall_prism(q, -half, half), x, front) for q in (spring, push, teeth)]
        adds += _stops(box, x, half, axis, forward=False)
    return base, lid, adds
