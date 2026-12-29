# SPDX-License-Identifier: MIT
"""The base and lid of a battery case for each kind of closure.

Each function takes a Box and returns (base, lid), without what is inside the box.
"""

import math
from dataclasses import dataclass, replace

import FreeCAD as App
import Part

from . import battery_rim, lid_screws, hinges
from .batteries import CURVED, HINGED, LIDLESS, SCREWED, SLIDING, BatteryParams
from .battery_inside import exit_height
from .battery_layout import Layout
from .battery_plan import (
    DRAWER_GRIP, DRAWER_PLATE, Levels, Plan, cover_edge, grip, groove_depth, ridge_and_groove, sleeve, sliding_rail, spread, tail_beyond,
)
from .outline import Outline, Rect
from .shell import Params, Result
from .snaps import MAX_STRAIN, note_bending, percent, strain, tab_length
from .solids import FAR, UP, V, block, placeholder, shifted, wall_prism, without, x_prism, y_prism, z_prism


@dataclass
class Box:
    """What the closures are built from, in their frame: the hinge, or a drawer's front, is at the back."""

    p: BatteryParams
    shared: Params  # for the code shared with cases from a sketch
    lay: Layout
    levels: Levels
    plan: Plan
    inner: Rect  # the hollow
    head: lid_screws.Head
    cavity: Part.Shape
    dome: Part.Shape  # the hollow in the lid, or None
    result: Result
    hollow: Outline = None  # for a case from a sketch
    outline: Outline = None  # that the outside is one side wall from; the plan's shell is then around it
    front: tuple = ()  # (first, last x) of the straight part of the front
    back: tuple = ()
    straight: float = None  # from here on, a sliding lid is as wide as the shell

    def __post_init__(self):
        s = self.plan.shell
        # The walls around a sliding lid are thicker.
        rounding = replace(self.p.rounding, wall=self.plan.reach[0]) if self.p.rounding and self.p.closure in SLIDING else self.p.rounding
        self.outline = self.outline or s.outline(rounding)
        self.front, self.back = self.front or (s.x0, s.x1), self.back or (s.x0, s.x1)
        if self.straight is None:
            self.straight = (s.x0 + s.x1) / 2


def build(box):
    p = box.p
    if p.closure in LIDLESS:
        return _lidless(box), placeholder()
    if p.closure in SLIDING:
        return _sliding(box)
    if p.closure in HINGED + SCREWED:
        return battery_rim.build(box)
    return _drawer(box) if p.drawer else _cover(box)


# --------------------------------------------------------------------------
# No lid
# --------------------------------------------------------------------------


def _lidless(box):
    """The box alone; beside curved walls it is open, or if it is wide has room for them to bend."""
    p, lay, top = box.p, box.lay, box.levels.top
    side = p.side
    whole = box.plan.total().grown(-side, -side, -side, -side)
    base = whole.outline(p.rounding).prism(side, -p.bottom, top).cut(box.cavity)
    grip = lay.grip
    if p.closure != CURVED:
        return base
    cuts = []
    for sign, outside in ((-1, whole.y0 - side), (1, whole.y1 + side)):
        if sign > 0 and lay.run:
            continue  # there is the way for the wire
        start = sign * (lay.ys[-1] + lay.bay / 2)
        end = start + sign * (grip.thick + grip.behind)
        if (outside - end) * sign < 2 * p.nozzle:
            end = outside + sign
        cuts.append(block(-lay.rail, lay.rail, min(start, end), max(start, end), lay.lift, top + 1))
    thick = grip.thick if p.count == 1 or grip.double else max(grip.thick, lay.wall)
    result = box.result
    result.bend, result.strain = grip.bite, strain(thick, grip.bite, grip.length)
    if result.strain > MAX_STRAIN:
        result.warnings.append(
            f"The curved walls bend {grip.bite:.2f} mm and may crack with frequent use {percent(result.strain)}. "
            "A lower snap engagement helps."
        )
    return without(base, cuts)


# --------------------------------------------------------------------------
# Sliding lid
# --------------------------------------------------------------------------


def _sliding(box):
    """A lid that slides along X in 45 degree grooves; it leaves at the end without wires."""
    p, s, split, head, result = box.p, box.plan.shell, box.levels.split, box.head, box.result
    side = box.plan.reach[0]
    thick, rail = sliding_rail(p, head)
    top = split + thick
    end = s.x1 + side
    middle, half = (s.y0 + s.y1) / 2, s.high / 2
    outer = box.outline.prism(side, -p.bottom, top)

    def slab(gap, above):
        """The lid, or the room for it: wider by a gap, and open above."""
        gap += 0.05  # keeps the corners of the sloping edges from ending in a point
        a, b, high = s.y0 - gap, s.y1 + gap, top + above
        across = [(a - rail, split), (b + rail, split), (b, split + rail), (b, high), (a, high), (a, split + rail)]
        # A bevel cannot take all of the height, so it starts deeper.
        deeper = box.outline.beveled(gap + rail, split - 1, split + rail, rail, top=True)
        parts = [deeper.cut(box.outline.prism(gap + rail + 1, split - 2, split))]
        if high > split + rail + 1e-6:  # upright above the sloping edges
            parts.append(box.outline.prism(gap, split + rail, high))
        else:
            across = across[:2] + across[3:5]
        return x_prism(across, box.straight, end + 2).fuse(parts)

    result.rim_beside_lid = side - p.clearance * math.sqrt(2) - 0.05
    base = outer.cut([box.cavity, slab(p.clearance * math.sqrt(2), 1.0)])  # clearance across the sloping faces
    lid = slab(0.0, 0.0).common(outer)
    result.lid_motion = App.Placement(V(), hinges.ALONG_X)
    if head:
        radius = lid_screws.end_radius(p, head)
        at = end - radius, s.y1 - head.radius if box.plan.beside else middle
        base_cuts, lid_cuts = lid_screws.cuts(p, head, [at], split, top, result, nut_turn=math.pi / 2)
        base, lid = base.cut(base_cuts), lid.cut(lid_cuts)
        grip = end - 2 * radius - 6
    else:
        base, lid, root = _end_snap(box, base, lid, thick, top, end - side / 2, middle, min(12.0, 1.2 * half) / 2)
        grip = root - 4
    # Grooves for a fingertip
    deep = min(0.5, thick / 3)
    grooves = [[(x - deep - 0.1, top + 0.1), (x, top - deep), (x + deep + 0.1, top + 0.1)] for x in (grip, grip - 2.0, grip - 4.0)]
    return base, lid.cut([y_prism(q, middle - 0.6 * half, middle + 0.6 * half) for q in grooves])


def _end_snap(box, base, lid, thick, top, x, middle, half):
    """(base, lid, where the tab starts): a tongue between two slits lifts over the end wall, at x,
    and its ridge drops into a groove there."""
    p, s, split = box.p, box.plan.shell, box.levels.split
    e, slit = p.engagement, 2 * p.nozzle
    end = s.x1 + box.plan.reach[0]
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
# Covers
# --------------------------------------------------------------------------


def _drawer(box):
    """The box pulls out of a sleeve toward +Y.  The sleeve prints standing on its closed end."""
    p, s, split, top = box.p, box.plan.shell, box.levels.split, box.levels.top
    c, side = p.clearance, p.side
    wall = sleeve(p)
    around = c + wall
    outside = s.grown(side, side, side, side)
    x0, x1, y0, edge = outside.x0, outside.x1, outside.y0, outside.y1
    # The front plate ends level with the floor, which lies on the printer's bed.
    base = box.outline.prism(side, -p.bottom, split).fuse(
        [
            block(x0, x1, edge - side - 0.1, edge, -p.bottom, split),
            block(x0 - around - DRAWER_GRIP, x1 + around + DRAWER_GRIP, edge, edge + DRAWER_PLATE, -p.bottom, top),
        ]
    )
    a, b, front, corner = x0 - around, x1 + around, y0 - around, 0.8 * wall  # its corners on the bed are cut at 45 degrees
    footprint = [(a + corner, front), (b - corner, front), (b, front + corner), (b, edge), (a, edge), (a, front + corner)]
    lid = z_prism(footprint, -p.bottom - box.levels.under, top)
    lid = lid.cut(block(x0 - c, x1 + c, y0 - c, edge + 1, -p.bottom - c, split + c))
    grooves, slits, ridges = _side_snaps(box, x0, x1, y0, edge)
    box.result.lid_motion = App.Placement(V(), App.Rotation(UP, V(0, -1, 0)))
    return base.cut([box.cavity] + grooves), lid.cut(slits).fuse(ridges)


def _side_snaps(box, x0, x1, y0, edge):
    """(grooves for the base, slits and ridges for the cover) near the opening, in both sides."""
    p, split = box.p, box.levels.split
    wall, slit, tail = sleeve(p), 2 * p.nozzle, tail_beyond(p)
    depth = groove_depth(p, p.engagement, "these snaps")
    length = tab_length(wall, p.engagement, 0.5 * (edge - y0))
    note_bending(box.result, wall, p.engagement, length)
    ridge = edge - tail - depth
    root = ridge - length
    teeth, notch = ridge_and_groove(p, depth, ridge, ridge + min(p.clearance, 0.1))
    beyond = p.clearance + wall + 1
    slot = [(0.01, root), (beyond, root), (beyond, edge + 1), (0.01, edge + 1)]
    floor, roof = -p.bottom + slit + 1.0, split - slit - 1.0
    wires = 0  # the side with a slot for them, where the snap has to stay below it
    if box.lay and box.lay.channels and p.wire_hole > 0 and "end" not in p.bare:
        wires = -1 if p.bare == "Back" else 1
    grooves, slits, ridges = [], [], []
    for sign, face in ((-1, x0), (1, x1)):
        high = roof
        if sign == wires:
            high = exit_height(p, split, False) - (p.wire_hole / 2 + 0.5) - slit - 1.0
            if high - floor < 4.0:
                continue  # the other side holds it alone
        width = min(p.tab_width, high - floor)
        low = floor if sign == wires else floor + (high - floor - width) / 2
        flat = lambda profile, z0, z1: z_prism([(face + sign * out, y) for out, y in profile], z0, z1)
        # The groove goes up to the rim, so that it has no roof.
        grooves.append(flat(notch, low - slit / 2, split + 1))
        ridges.append(flat(teeth, low, low + width))
        slits += [flat(slot, z, z + slit) for z in (low - slit, low + width)]
    return grooves, slits, ridges


def drawer_tab_slots(box):
    """Slots in a drawer's cover, from its opening to the solder tabs, with room for the wires on
    them; in the frame of the batteries."""
    p, lay = box.p, box.lay
    low, high = -p.bottom - box.levels.under - 1, -p.bottom
    far = FAR if p.bare in ("Back", "Right end") else -FAR
    cuts = []
    for plate, y in lay.terminals():
        half, x = p.tab / 2 + 1.0, plate.end * lay.back
        if "end" in p.bare:
            start = x + math.copysign(0.6 if plate.end * far < 0 else 3.5, -far)
            cuts.append(block(start, far, y - half, y + half, low, high))
        else:
            y0, y1 = sorted((y - math.copysign(half, far), far))
            cuts.append(block(x + plate.end * 0.6, x - plate.end * 3.5, y0, y1, low, high))
    return cuts


def _cover(box):
    """A lid over the whole box, down to a flange, with snaps in its long sides."""
    p, s, parting, top = box.p, box.plan.shell, box.levels.parting, box.levels.top
    c, side, wall, slit = p.clearance, p.side, sleeve(p), 2 * p.nozzle
    outline, outer = box.outline, side + c + wall
    flange = cover_edge(p) - (p.bottom - p.floor)
    depth = groove_depth(p, p.engagement, "these snaps")
    ridge = flange + tail_beyond(p) + depth
    length = tab_length(wall, p.engagement, parting - 1.0 - ridge)
    note_bending(box.result, wall, p.engagement, length)
    base = outline.prism(outer + grip(p, p.floor), -p.bottom, flange).fuse(outline.prism(side, -p.bottom, box.levels.split))
    lid = outline.prism(outer, flange, top).cut(outline.prism(side + c, flange - 1, parting))
    if box.dome:
        lid = lid.cut(box.dome)

    width, xs = spread(p, s.x0, s.x1)
    half, middle = width / 2, V((s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2)
    teeth, notch = ridge_and_groove(p, depth, ridge, ridge - min(c, 0.1))
    slot = [(-0.01, flange - 1), (c + wall + 1, flange - 1), (c + wall + 1, ridge + length), (-0.01, ridge + length)]

    def on_both_sides(profile, a, b):
        front = [shifted(wall_prism(profile, a, b), x, s.y0 - side) for x in xs]
        back = [shape.copy() for shape in front]
        for shape in back:
            shape.rotate(middle, UP, 180)
        return front + back

    notches = on_both_sides(notch, -half - slit / 2, half + slit / 2)
    slits = on_both_sides(slot, -half - slit, -half) + on_both_sides(slot, half, half + slit)
    return base.cut([box.cavity] + notches), lid.cut(slits).fuse(on_both_sides(teeth, -half, half))
