# SPDX-License-Identifier: MIT
"""A case with the batteries on its bottom, and nothing else: as small as they allow, or in a given outline.

What makes it higher than the batteries, such as a closure that needs more room, goes below them, so that
the lid always keeps the contacts down.  In a rectangle what is beside them is solid.
"""

import math
from dataclasses import replace

import FreeCAD as App

from . import battery_inside, enclosure
from .battery_layout import Layout
from .board_parts import adopt, with_lid
from .board_shape import nearest_place, room_around
from .outline_covers import beyond
from .shell import fitted
from .slide_off import sleeve
from .solids import FAR, UP, V, block, finished, need, turned, without

BESIDE_WIRES = 1.5  # room from what holds the lid to the hole for the wires


def build(drawing, p, result):
    """The parts in the result.  In a rectangle the frame is that of the batteries."""
    need(not drawing.board, "With a board, the batteries go above it or beside it; choose another layout.")
    need(not (p.curved and drawing.outline), "Curved sides are only for a case without a given outline.")
    side = max(1.2, 3 * p.shell.nozzle)  # of the walls around the batteries in a given outline
    p = replace(p, cells=p.cells.within(p.shell, side=side, bottom=p.shell.bottom, floor=p.shell.bottom, curved=p.curved))
    if drawing.outline:
        shell, result.shape = p.shell, room_around(drawing, p, 0.0)
        result.inside = result.shape.bounds
        lay = Layout(p.cells, result.warnings)
        result.rotation, x, y = _inside(result.shape, lay.inside.around(side), drawing.middle)
        place = App.Placement(V(x, y), App.Rotation(UP, result.rotation))
        place.Base -= place.Rotation.multVec(lay.inside.around(side).centre)
        result.offset = x - drawing.middle.x, y - drawing.middle.y
    else:
        room, shell = _around(Layout(p.cells, []), p)
        p = replace(p, cells=replace(p.cells, wires_right=_leave_right(shell)))
        lay = Layout(p.cells, result.warnings)
        room, shell = _around(lay, p)
        result.inside, shell = enclosure.sized(room, shell, p.length_total, p.width_total)
        _note_size(p, enclosure.outside(room, shell), result)
        place = App.Placement()
    if not (shell.screws and result.shape):
        shell = replace(shell, contents=[lay.inside.turned(place)])

    case = _Case(p, shell, lay, place, result)
    made, low = fitted(case.enclosed, case.lowest(), case.higher)
    least = enclosure.height(made.shell)
    if 0 < p.height_total < least - 0.005:
        reason = f"for {low.reason}" if low else "with these parameters"
        result.warnings.append(f"The case height cannot be {p.height_total:g} mm; {least:.1f} mm is the least {reason}.")
    result.hardware = adopt(made, result)
    case.finish()
    return case.p


def _inside(hollow, size, middle):
    """(rotation, x, y) of the batteries, near the middle of an outline."""
    found = [(angle, nearest_place(hollow, size.turned(App.Placement(V(), App.Rotation(UP, angle))), middle)) for angle in (0, 90)]
    found = [(place[0], angle, *place[1:]) for angle, place in found if place]
    need(found, "The batteries do not fit inside the outline.")
    return min(found)[1:]


def _around(lay, p):
    """(Rect of the hollow, Params) for the smallest case."""
    room, shell = lay.inside, p.shell
    if lay.grip:  # it is a part of the wall
        more = max(0.0, lay.grip.thick - shell.side)
        room = room.grown(front=more, back=more)
    if shell.hooks:
        angle = enclosure.hinge_angle(room, shell)
        shell = replace(shell, hinge_angle=angle)
        least = enclosure.least_beside(shell)
        room = room.at_least(high=least) if angle % 180 == 0 else room.at_least(wide=least)
    return room, enclosure.pinned(room, shell)


def _leave_right(shell):
    """Whether the wires leave at the right end: where the hinge or the front of a drawer is, but not where a lid slides off."""
    if shell.hooks or shell.drawer:
        return (shell.hinge_angle if shell.hooks else shell.exit_angle) == 0
    return shell.slide and shell.exit_angle == 180


def _note_size(p, least, result):
    for name, wanted, limit in (("length", p.length_total, least.wide), ("width", p.width_total, least.high)):
        if 0 < wanted < limit - 0.005:
            result.warnings.append(f"The case {name} cannot be {wanted:g} mm; {limit:.1f} mm is the least for the batteries, contacts and walls.")


class _Case:
    def __init__(self, p, shell, lay, place, result):
        """place: of the batteries' frame, on the bottom"""
        self.p, self.shell, self.lay, self.place, self.result = p, shell, lay, place, result
        above = shell.gasket if shell.cover and not shell.drawer else 0.0  # the rim is that much below the lid
        self.ceiling = lay.walls if shell.lidless else max(lay.ceiling, lay.walls + above)

    # Heights are (by how much the batteries are raised, extra room under the lid).

    def _with_lid(self, heights):
        raised, extra = heights
        return with_lid(self.shell, raised + self.lay.walls, raised + self.ceiling + extra)

    def lowest(self):
        """The heights for the wanted height of the case, without looking at the closure's parts."""
        raised = 0.0
        for _ in range(12):  # the height of the lid may depend on that of the base
            missing = self.p.height_total - enclosure.height(self._with_lid((raised, 0.0)))
            if missing < 1e-7:
                break
            raised += missing
        return raised, 0.0

    def higher(self, heights, split, total):
        raised, extra = heights
        if split or self.shell.full_height:
            return raised + max(split, total), extra
        return raised, extra + total

    def enclosed(self, heights):
        """The base and lid, hollow where the batteries are."""
        shell, inside = self._with_lid(heights), self.lay.inside
        self.raised = heights[0]
        self.turn = App.Placement(self.place.Base + V(0, 0, self.raised), self.place.Rotation)
        cavity = turned(block(inside.x0, inside.x1, inside.y0, inside.y1, 0, shell.roof + 2 - self.raised), self.turn)
        dome = turned(self._dome(shell), self.turn)
        if self.result.shape:  # the rest of that is hollow as well
            base, lid = shell.hollows(self.result.shape)
            r = inside.around(self.p.cells.side)
            around = lambda low, high: turned(block(r.x0, r.x1, r.y0, r.y1, low, high), self.place)
            cavity = base.cut(around(-1, self.raised + self.lay.walls)).fuse(cavity)
            dome = lid.cut(around(shell.parting - 1, shell.roof)).fuse(dome)
        return enclosure.build(self.result.room, replace(shell, cavity=cavity, dome=dome))

    def _dome(self, shell):
        """The hollow in the lid, only above the batteries: over the contacts it is solid, to keep them down."""
        p, lay = self.p.cells, self.lay
        low = shell.parting - self.raised
        up = max(0.0, low - lay.axis)
        reach = min(p.diameter / 2, math.sqrt(max(0.0, (p.diameter / 2) ** 2 - up**2)) + 0.6)
        ends = [x for i in range(p.count) for x in lay.ends(i, p)]
        return block(
            max(-lay.rail, min(ends) - 0.5), min(lay.rail, max(ends) + 0.5),
            max(lay.y0, lay.ys[0] - reach), min(lay.y1, lay.ys[-1] + reach), low, max(low + 0.1, shell.total_height - self.raised),
        )

    # The parts inside, and the holes

    def finish(self):
        p, lay, result, shell = self.p, self.lay, self.result, self.result.shell
        cells = replace(p.cells, bottom=shell.bottom + self.raised)
        self.p = replace(p, cells=cells)
        # Around an outline the walls beside the batteries need not be as high as the case.
        self.top = lay.walls if result.shape else shell.split_height - self.raised
        solid, cuts = battery_inside.build(cells, lay, self.top)
        lid_cuts = []
        if shell.drawer and cells.tabs_below:
            lid_cuts += self._tab_slots()
            result.warnings.append("The solder tabs come out of the covered bottom, so the cover has slots for them, open at the front.")
        if lay.channels and result.shape:
            cuts.append(self._notch())
        elif lay.channels and cells.wire_hole > 0:
            holes, slots = self._wires_out()
            cuts += holes
            lid_cuts += slots
        put = lambda shapes: [turned(shape, self.turn) for shape in shapes]
        base = without(result.base, put(self._beside_grip())) if lay.grip else result.base
        result.base = finished(without(base.fuse(turned(solid, self.turn)), put(cuts)), "base")
        if lid_cuts:
            result.lid = finished(without(result.lid, put(lid_cuts)), "lid")
        result.turn, result.layout, result.cells, result.raised = self.turn, lay, cells, self.raised
        result.contents = turned(battery_inside.contents(cells, lay), self.turn)
        result.contacts = battery_inside.needed(cells, lay)
        if lay.grip:
            lay.grip.note_bending(cells, result)

    def _beside_grip(self):
        """Room for the outer curved walls to bend; without enough of it for a wall outside, they are the case's walls."""
        lay, r = self.lay, self.result.inside
        side = self.result.shell.side
        cuts = []
        for sign, outside in ((-1, r.y0 - side), (1, r.y1 + side)):
            if sign > 0 and lay.run:
                continue  # there is the way for the wire
            start = sign * (lay.ys[-1] + lay.bay / 2)
            end = start + sign * (lay.grip.thick + lay.grip.behind)
            if (outside - end) * sign < 2 * self.p.cells.nozzle:
                end = outside + sign
            cuts.append(block(-lay.rail, lay.rail, min(start, end), max(start, end), lay.lift, self.top + 1))
        return cuts

    def _toward(self, angle):
        """Rotation from X to a direction in the case, in the batteries' frame."""
        return App.Rotation(UP, angle - self.result.rotation)

    def _tab_slots(self):
        """Slots in a drawer's cover, from its opening to the solder tabs, with room for the wires on them."""
        p, lay = self.p.cells, self.lay
        toward = self._toward(self.result.shell.exit_angle)
        along, across = toward.multVec(V(1, 0)), toward.multVec(V(0, 1))
        long, wide = 2.05, p.tab / 2 + 1.0
        reach, half = (abs(way.x) * long + abs(way.y) * wide for way in (along, across))
        cuts = []
        for plate, y in lay.terminals():
            start = V(plate.end * (lay.back - 1.45), y)
            slot = block(start.dot(along) - reach, FAR, start.dot(across) - half, start.dot(across) + half, -p.bottom - 9, -p.bottom)
            cuts.append(turned(slot, App.Placement(V(), toward)))
        return cuts

    def _notch(self):
        """Out of the walls around the batteries into the rest of the case, open at the top."""
        lay, half = self.lay, self.lay.duct / 2
        wall = lay.x0 if lay.out < 0 else lay.x1
        far = wall + lay.out * (self.p.cells.side + 0.1)
        return block(min(wall, far), max(wall, far), -half, half, self.top - 2 * lay.duct - 0.5, self.top + 1)

    def _wires_out(self):
        """(cuts in the base, cuts in the lid) for the hole in the end wall, or in that at the front of a drawer."""
        p, lay, result = self.p.cells, self.lay, self.result
        shell = result.shell
        angle = 0 if lay.out > 0 else 180
        trench = lay.out * (lay.back + lay.backing + lay.duct / 2)
        beside, free = 0.0, (-lay.y1, -lay.y0) if angle else (lay.y0, lay.y1)
        if shell.drawer and shell.exit_angle % 180:
            angle = shell.exit_angle
            beside = -trench if angle == 90 else trench
            free = beside, beside
        at_hinge = shell.hooks and shell.hinge_angle == angle
        toward = self._toward(angle)
        along, across = toward.multVec(V(1, 0)), toward.multVec(V(0, 1))
        r, reach = lay.inside, lambda box: max(V(x, y).dot(along) for x in (box.x0, box.x1) for y in (box.y0, box.y1))
        wall = reach(r)
        low = at_hinge and not shell.slots_inside
        z = battery_inside.exit_height(p, shell.split_height - self.raised, low)
        half = p.wire_hole / 2 + 0.5
        if not low and free[0] < free[1]:
            beside = self._clear_of_fasteners(along, across, wall, (free[0] + half, free[1] - half), half)
        box = result.base.BoundBox
        thick = max(V(x, y).dot(along) for x in (box.XMin, box.XMax) for y in (box.YMin, box.YMax)) - wall
        slots = []
        if shell.snaps or shell.cover and not shell.drawer:  # the lid comes down outside this wall
            thick = reach(enclosure.outside(result.room, shell)) - wall - (beyond(shell) if shell.cover else 0.0)
            outside = wall + thick
            slot = block(outside, outside + shell.clearance + sleeve(shell) + 9, beside - half, beside + half, -p.bottom - 1, z + 1.5 * half)
            slots = [turned(slot, App.Placement(V(), toward))] if self._meets_lid(slot, toward) else []
        if slots:
            result.warnings.append("The wires come out below the lid's edge, so the lid has a slot for them, open at the bottom.")
        holes = battery_inside.wire_exit(p, wall, z, thick, shell.side)
        return [turned(hole, App.Placement(across * beside, toward)) for hole in holes], slots

    def _meets_lid(self, slot, toward):
        return turned(slot, self.turn * App.Placement(V(), toward)).common(self.result.lid).Volume > 0.01

    def _clear_of_fasteners(self, along, across, wall, free, half):
        """Where, along a wall, the hole for the wires is not behind something that holds the lid; as close to the middle as possible."""
        found = [t for t in [*self.result.tabs, *self.result.hooks] if t.placement.Base.dot(along) > wall - 3]
        taken = [(t.placement.Base.dot(across), t.width / 2 + half + BESIDE_WIRES + 2 * self.p.cells.nozzle) for t in found]
        steps = [0.5 * k * sign for k in range(int(2 * max(abs(v) for v in free)) + 1) for sign in (1, -1)]
        places = [y for y in steps if free[0] <= y <= free[1]] or [0.0]
        room = lambda y: min((abs(y - at) - reach for at, reach in taken), default=1.0)
        return max(places, key=lambda y: min(room(y), 0.0))  # the first of those that are clear
