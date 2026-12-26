# SPDX-License-Identifier: MIT
"""A case around a circuit board with a battery tray above it.

From the bottom up: the floor of the base, the board, loose spacers, the tray with the batteries,
and the lid.  One screw per mounting hole clamps them, along one of the ROUTES.  Either board and
tray are one unit, which stands on ribs in the base and is held down by spring fingers on the tray
or by screws at the walls.  Or the board stands on posts in the base, and the same screws hold
everything in the case.

The frame is that of the board's outline, with z = 0 on the floor inside the base.
"""

from collections import Counter
from dataclasses import dataclass, replace

import FreeCAD as App
import Part

from . import board_faces, clips, latches, outline_case, tray, tray_place
from .batteries import OPEN
from .battery_layout import Layout
from .battery_plan import levels as battery_levels
from .boards import NUT_BELOW, POSTS, THROUGH, BoardResult, Fixing, Wall
from .screws import LENGTHS, bridged_hole, counted
from .snaps import tooth
from .solids import UP, V, cylinder, finished, fused, need, need_not_negative, need_positive, round_up, shifted, solid_on, without


@dataclass
class Levels:
    """Heights above the floor of the case."""

    tray: float  # its underside
    floor: float  # below the batteries
    walls: float  # top of the tray's walls
    tooth: float  # of the spring fingers
    ridge: float  # that they snap below, on the base


def build(outline, holes, p, named=()):
    """Build all parts.  outline: the board's edge in the XY plane, with the free space beside it.
    named: [(name, edge)] of it, for the lines to refer to."""
    result = BoardResult()
    _check(p, holes, result)
    n, shell = p.shell.nozzle, p.shell
    p = replace(
        p,
        cells=replace(
            p.cells, closure=OPEN, side=max(1.2, 3 * n), bottom=p.floor, floor=p.floor, channels=False, nozzle=n, layer=shell.layer,
            clearance=shell.clearance, engagement=shell.engagement, height_total=0.0, length_total=0.0, width_total=0.0,
        ),
    )
    lay = Layout(p.cells, [])  # its notes come with the tray below
    fixings = [Fixing(hole, p) for hole in holes]
    result.cells, result.layout, result.fixings = p.cells, lay, fixings

    sizes = tray_place.Sizes(p)
    place, result.ribs, held = tray_place.choose(p, sizes, lay, fixings, outline.BoundBox, result)
    if sizes.holder:
        result.holders = [sizes.holder.at(spot, place.inside) for spot in held]
    else:
        result.fingers = held
    _note_position(p, place, result)
    result.rotation, result.offset, result.raised, result.inside = place.rotation, (place.x, place.y), place.needed, place.inside
    centre = outline.BoundBox.Center
    result.shell = _heights(p, sizes, lay, result)
    result.turn = App.Placement(V(centre.x + place.x, centre.y + place.y, result.levels.floor), App.Rotation(UP, place.rotation))

    result.ring = place.inside.wire()
    hardware = _add_shell(outline_case.build(result.ring, result.shell), result)
    adds, cuts = _in_base(p, sizes, result)
    result.base = finished(without(fused(result.base, adds), cuts), "base")
    screws = fixings + result.holders
    result.tray, batteries = tray.build(p, sizes, lay, screws, result)
    result.contacts = batteries.contacts
    result.warnings += batteries.warnings
    _advise(p, outline, place, result)

    result.spacers = Part.makeCompound([_spacer(p, f) for f in fixings])
    result.contents = _contents(p, outline, batteries, screws, result)
    side = shell.side
    result.size = place.wide + 2 * side, place.high + 2 * side, result.shell.roof - result.shell.bed
    result.hardware = _hardware(screws, hardware)
    result.faces = board_faces.faces(outline, named, holes, p, result)
    return result


def _check(p, holes, result):
    need_positive(Board_thickness=p.thickness, Board_to_bottom=p.below, Board_to_tray=p.above, Side_wall_thickness=p.shell.side)
    need_not_negative(
        Insert_hole=p.insert_hole, Insert_length=p.insert_length, Screw_length=p.screw_length, Spacer_diameter=p.spacer,
        Split_height=p.split, Case_length=p.length_total, Case_width=p.width_total, Holding_screw_diameter=p.holder,
        Nut_clearance=p.shell.nut_clearance,
    )
    need(p.floor >= 2 * p.shell.layer - 1e-6, "Tray thickness must be at least two layers.")
    need(holes, "The board sketch needs a circle for each mounting hole.")
    if len(holes) < 3:
        result.warnings.append(f"The board has only {counted(len(holes), 'mounting hole')}, so it may tilt.")


def _note_position(p, place, result):
    if p.rotation is not None:
        for name, wanted, got in (("X", p.x, place.x), ("Y", p.y, place.y)):
            if abs(wanted - got) > 1e-6:
                result.warnings.append(f"Tray {name} is limited to {got:.2f} mm, or the tray would not fit; a larger case gives more room.")


def _heights(p, sizes, lay, result):
    """The parameters of base and lid; the Levels go into the result."""
    shell, c, e = p.shell, p.shell.clearance, p.shell.engagement
    under, plate = p.under, p.under + p.floor
    floor = plate + result.raised
    walls = floor + battery_levels(p.cells, lay).top
    tooth_at = plate + sizes.height
    ridge = tooth_at + 0.3 + e + 0.1
    result.levels = Levels(under, floor, walls, tooth_at, ridge)

    least = ridge + c + e + 0.2 if result.fingers else plate + 0.2
    split = max(least, floor + lay.axis)
    if shell.hooks and shell.slots:
        split = max(split, walls + 0.2)  # as it opens, the lid's back tips inward
    if p.split:
        if p.split < least - 1e-6:
            result.warnings.append(f"Split height cannot be {p.split:g} mm; {round_up(least):.2f} mm is the least with these parameters.")
        split = max(least, p.split)
    shell = replace(shell, split_height=split)
    parting = shell.parting
    total = max(floor + lay.ceiling, walls + 0.2, parting + 6 * shell.nozzle + c - shell.top + 0.1, parting + 0.5)
    if shell.hooks and not shell.spring:  # hung lower than the lid's edge if that is far up
        total, drop = latches.hang_beside(shell, total)
        shell = replace(shell, latch_drop=drop)
    elif shell.clips:
        total = max(total, parting + 2 * shell.nozzle - clips.Sizes(shell, shell.tab_width).bottom - shell.top + 0.01)
    return replace(shell, total_height=total)


def _add_shell(made, result):
    """Take over the outline case; returns its hardware."""
    for name, value in vars(made).items():
        if name not in ("warnings", "hardware"):
            setattr(result, name, value)
    result.warnings += made.warnings
    return made.hardware


# --------------------------------------------------------------------------
# In the base
# --------------------------------------------------------------------------


def _in_base(p, sizes, result):
    """(ribs, ridges and posts to add to the base, holes to cut into them)"""
    inside, lev, adds, cuts = result.inside, result.levels, [], []
    for spot in result.ribs:
        half = spot.width / 2 + 0.1
        profile = [(-0.2, -0.2), (sizes.rib, -0.2), (sizes.rib, lev.tray), (-0.2, lev.tray)]
        adds.append(Wall(spot.side, inside).prism(profile, spot.middle - half, spot.middle + half))
    for spot in result.fingers:
        half = spot.width / 2 - 0.3
        profile = tooth(-0.2, p.shell.clearance + p.shell.engagement, lev.ridge)
        adds.append(Wall(spot.side, inside).prism(profile, spot.middle - half, spot.middle + half))
    root = p.shell.bed / 2  # inside the bottom, so that the posts merge with it
    for f in result.fixings:
        if f.post:
            adds.append(cylinder(f.hole.x, f.hole.y, root, p.below, f.post))
            cuts += _post_holes(p, f, inside)
    for h in result.holders:
        front, x, y = h.off + h.half, h.hole.x, h.hole.y
        profile = [(-0.2, root), (front, root), (front, lev.tray), (-0.2, lev.tray)]
        adds.append(Wall(h.spot.side, inside).prism(profile, h.spot.middle - h.half, h.spot.middle + h.half))
        cuts.append(cylinder(x, y, lev.tray - h.insert_length - 1, lev.tray + 1, h.insert_hole / 2))
        cuts.append(cylinder(x, y, lev.tray - h.deep, lev.tray + 1, h.bore))
    return adds, cuts


def _post_holes(p, f, inside):
    """For an insert in the top of the post, or for a nut or screw head from below."""
    x, y, top, low = f.hole.x, f.hole.y, p.below + 1, p.shell.bed - 1
    if p.route == POSTS and not p.nuts:
        under_insert = p.below - f.insert_length
        return [
            cylinder(x, y, under_insert - 0.5, top, f.insert_hole / 2),
            cylinder(x, y, max(f.blind, min(f.tip_at, under_insert) - 0.5), top, f.bore),
        ]
    if p.route == POSTS:
        seat, pocket = f.nut_at, f.hexagon(f.nut_pocket, low, f.nut_at, inside)
    else:
        seat, pocket = f.head_at, cylinder(x, y, low, f.head_at, f.head / 2 + 0.2)
    return bridged_hole(pocket, x, y, seat, top, f.bore, p.shell.layer)


# --------------------------------------------------------------------------
# Spacers, and what to look at
# --------------------------------------------------------------------------


def _spacer(p, f):
    low = p.below + p.thickness
    return cylinder(f.hole.x, f.hole.y, low, p.under, f.outer).cut(cylinder(f.hole.x, f.hole.y, low, p.under, f.inner))


def _contents(p, outline, batteries, screws, result):
    """The board, nuts below it, screws, batteries and contacts, in place."""
    board = shifted(solid_on(outline, UP * p.thickness), 0, 0, p.below)
    board = board.cut([cylinder(f.hole.x, f.hole.y, p.below - 1, p.below + p.thickness + 1, f.hole.diameter / 2) for f in result.fixings])
    nuts = []
    if p.route == NUT_BELOW:
        for f in result.fixings:
            low = p.below - f.nut
            nuts.append(f.hexagon(f.nut_radius, low, p.below, result.inside).cut(cylinder(f.hole.x, f.hole.y, low, p.below, f.d / 2)))
    held = batteries.contents.copy()
    held.Placement = result.turn * held.Placement
    return Part.makeCompound([board, *nuts, *(screw.drawn() for screw in screws), held])


def _hardware(screws, for_latches):
    counts = Counter(("screw", f"M{f.d:g} x {f.length:g} mm") for f in screws) + Counter(f.part for f in screws)
    items = [counted(count, *item) for item, count in counts.items()]
    if for_latches:
        items.append(f"for the latches {for_latches}")
    return ", ".join(items)


# --------------------------------------------------------------------------
# Notes about what may not fit
# --------------------------------------------------------------------------


def _advise(p, outline, place, result):
    notes = [
        _raised_note(p, place, result.raised),
        *_length_notes(p, result.fixings),
        _beneath_note(p, result.fixings),
        *_edge_notes(p, outline, result),
        _tab_note(p, result),
    ]
    result.warnings += [note for note in notes if note]


def _raised_note(p, place, raised):
    if raised <= 0:
        return None
    f = place.culprit
    text = f"The batteries are raised {raised:.1f} mm to make room for the {f.held} at {f.hole} below them."
    over = 0.0 if f.down or p.route == THROUGH else f.tip - f.top
    if over > 0.3:
        shorter = [v for v in LENGTHS if v < f.length and v - f.least - p.thickness > 0]
        if shorter:
            above = shorter[-1] - f.least - p.thickness
            text += f" Its screw ends {over:.1f} mm above it; with {above:.1f} mm from board to tray, {shorter[-1]} mm screws would do."
    return text


def _length_notes(p, fixings):
    """About the first screw of each kind of problem."""
    short = next((f for f in fixings if f.length < f.shortest - 1e-6), None)
    if short:
        yield f"The {short.length:g} mm screws are too short; at least {round_up(short.shortest):.1f} mm is needed at {short.hole}."
    for f in fixings:
        longer = [v for v in LENGTHS if v > f.longest]
        if f.odd and longer:
            yield (
                f"There are no common screws of {f.shortest:.1f} to {f.longest:.1f} mm; with "
                f"{round_up(p.above + longer[0] - f.longest):.1f} mm from board to tray, {longer[0]} mm ones would do."
            )
            break


def _beneath_note(p, fixings):
    tallest = max(f.beneath for f in fixings)
    if not tallest or p.below >= tallest + 0.3 - 1e-6:
        return None
    what = f"screws and nuts stick out {tallest:.3g} mm below the board" if p.route == NUT_BELOW else f"screw heads are {tallest:.3g} mm high"
    return f"The {what}, too much for the {p.below:g} mm between the board and the bottom."


def _edge_notes(p, outline, result):
    if p.shell.gasket > 0 and (p.route == THROUGH or p.route == POSTS and p.nuts):
        yield "The screw holes in the bottom are not sealed."
    for f in result.fixings:
        if Part.Vertex(f.hole.x, f.hole.y, 0).distToShape(outline)[0] < max(f.head / 2, f.outer) - 1e-6:
            yield f"The screw head or spacer at {f.hole} reaches beyond the board's outline."
            break
    r = result.inside
    for f in result.fixings:
        near = min(f.hole.x - r.x0, r.x1 - f.hole.x, f.hole.y - r.y0, r.y1 - f.hole.y) - p.shell.clearance
        if near < f.across + (0.0 if f.down else p.shell.nozzle):
            trouble = "the screw head does not fit beside it" if f.down else f"the {f.held} has little plastic around it"
            yield f"The mounting hole at {f.hole} is so close to the wall that {trouble}."
            break


def _tab_note(p, result):
    below = p.cells.tab_length - result.layout.seat - (result.levels.floor - result.levels.tray)
    if p.cells.tab_length > 0 and below + 1.0 > p.above:
        return f"The solder tabs reach {below:.1f} mm below the tray and may touch the board."
    return None
