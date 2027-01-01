# SPDX-License-Identifier: MIT
"""Where the batteries, contacts and wires are inside their box.

The batteries lie side by side along X, on a floor at z = 0.  Contact plates stand in slots at both
ends.  Ends are numbered -1 and 1, as the sign of their x.
"""

import math
from dataclasses import dataclass

import Part

from ..basics.notes import PARALLEL, STIFF, Note
from ..basics.outline import Rect
from ..basics.snaps import MAX_STRAIN, percent, strain
from ..basics.solids import V, need, need_not_negative, need_positive, round_up, shifted, solid_on

ROOM = 0.5  # play of a battery in its bay, on the diameter
PLAY = 0.25  # of a contact plate in its slot, on the thickness
OVERLAP = 0.8  # of the rails over a plate's edges
ENDS = (-1, 1)


@dataclass
class Plate:
    end: int
    y0: float
    y1: float
    cells: tuple
    terminal: bool  # a wire leaves from it


def _check(p):
    need_positive(
        Battery_diameter=p.diameter, Battery_length=p.length, Contact_width=p.plate_width, Double_contact_width=p.double_width,
        Contact_height=p.plate_height, Contact_thickness=p.plate_thickness, Dimple_height=p.dimple, Metal_thickness=p.metal,
        Contact_tab_width=p.tab, Spring_diameter=p.spring_width, Dimple_base_diameter=p.dimple_base, Fitted_spring_length=p.fitted,
        Nozzle_diameter=p.nozzle, Layer_height=p.layer,
    )
    if p.curved:
        need_positive(Snap_engagement=p.engagement)
    need_not_negative(
        Divider_height=p.divider, Wire_diameter=p.wire, Wire_hole=p.wire_hole, Nub_height=p.nub, Contact_tab_length=p.tab_length,
    )
    need(1 <= p.count <= 6, "A battery case holds 1 to 6 batteries.")
    need(p.plate_width > 3 * OVERLAP + 1, "The contacts are too narrow to hold.")
    need(p.metal <= p.plate_thickness, "Contact thickness includes the metal, so it cannot be less.")
    need(p.dimple > p.metal, "Dimple height is measured from the back of the contact, so it must exceed the metal.")


class Layout:
    """Where everything inside the box is."""

    def __init__(self, p, warnings):
        self.cells = p
        _check(p)
        if p.fitted >= p.spring:
            warnings.append("The springs are not compressed: the fitted spring length should be below the free one.")
        if p.fitted <= p.solid:
            warnings.append(f"The springs cannot be compressed to {p.fitted:g} mm; their shortest length is {p.solid:g} mm.")
        self._across(p)
        self._along(p, warnings)
        self._heights(p)
        self._contacts_and_wires(p)
        self._hollow(p)
        self._bumps(p)
        if p.tabs_below:
            short = self.seat + p.floor + 1.5 - p.tab_length
            if short > 1e-6:
                warnings.append(f"The contact tabs barely reach through the floor; they should be {round_up(short):.1f} mm longer.")
        if p.parallel and p.count > 1:
            warnings.append(Note(PARALLEL, "Batteries in parallel must be the same type and equally charged, or one can overheat the other."))

    def _across(self, p):
        """The bays of the batteries."""
        self.bay = p.diameter + ROOM
        self.wall = p.pitch - self.bay  # between batteries
        need(
            p.count == 1 or self.wall >= p.nozzle - 1e-6,
            f"Battery spacing must be at least {round_up(self.bay + p.nozzle):.2f} mm to leave a wall between the batteries.",
        )
        self.ys = [(i - (p.count - 1) / 2) * p.pitch for i in range(p.count)]
        self.grip = Grip(p, self.bay, self.wall) if p.curved else None
        self.divider = 0.0 if self.grip else p.divider  # the curved walls divide them

    def _along(self, p, warnings):
        """The slots for the plates, which are pushed against what is behind them."""
        n, slot = p.nozzle, p.plate_thickness + PLAY
        self.back = (p.dimple + p.length + p.fitted + p.metal) / 2  # rear of the plates
        self.front = self.back - slot  # the rails' side that touches the plates
        # The rails end before the battery's shoulder, or before its rear end at the spring.
        room = min(p.dimple + p.nub - slot - 0.05, p.fitted + p.metal - slot - 0.5)
        rail = min(max(2 * n, 0.8), room)
        if rail < n - 1e-6:
            rail = n
            least = f"a dimple height of {round_up(n + slot + 0.05 - p.nub):.2f} mm"
            if p.nub:
                warnings.append(f"The dimples are low, so a battery with a shorter nub may touch the plastic before the contact; {least} would clear it.")
            else:
                warnings.append(f"The dimples are so low that the batteries touch the plastic before the contact; they need {least}, or a nub.")
        self.rail = self.front - rail  # the rails' other side
        free = p.plate_width / 2
        if p.count > 1 and not p.parallel:
            free = min(free, (p.double_width - p.pitch) / 2)
        wide = max(p.spring_width, p.dimple_base) / 2
        self.overlap = min(OVERLAP, max(0.4, free - wide - 0.1))
        if free - self.overlap < wide:
            warnings.append("The springs or dimples are too wide for these contacts, and may touch the plastic.")

    def _heights(self, p):
        self.axis = max(p.diameter, p.plate_height) / 2
        self.lift = self.axis - p.diameter / 2  # floor raised to centre the batteries on tall plates
        self.seat = self.axis - p.plate_height / 2
        self.plate_top = self.axis + p.plate_height / 2
        self.bump = PLAY + 0.25
        self.rim = self.plate_top + 0.1 + 2 * self.bump + 0.15  # least height of the walls
        self.ceiling = self.axis + p.diameter / 2 + 0.3

    def _contacts_and_wires(self, p):
        """Wires are laid from above: behind the contacts is a trench that is open at the top, and so
        is the way past them along the side wall."""
        self.out = 1 if p.wires_right else -1
        self.plates = self._plates(p)
        self.channels = p.channels and p.wire > 0
        self.run = self.channels and (p.parallel or p.count % 2 == 1)  # a wire from the far end
        self.duct = p.wire + 0.3
        self.backing = 2 * p.nozzle  # wall between the plates and a trench
        self.slit = max(p.tab + 2 * p.clearance + 0.2, p.wire + 0.3)  # in it, for a tab or wire
        self.trench = {end: self.channels and any(q.terminal for q in self.plates_at(end)) for end in ENDS}
        need(not self.channels or self.slit <= p.plate_width - 2, "The contact tabs or wires are too wide for these contacts.")

    def _hollow(self, p):
        """x0, x1, y0 and y1, and half: what the batteries and contacts need to each side."""
        deep = {end: self.backing + self.duct if self.trench[end] else 0.0 for end in ENDS}
        self.x0, self.x1 = -(self.back + deep[-1]), self.back + deep[1]
        edge = max(q.y1 for q in self.plates) + p.clearance
        self.half = max(self.ys[-1] + self.bay / 2, edge)
        self.y0, self.y1 = -self.half, self.half
        if self.run:
            if self.grip:  # the wire runs behind the curved wall, clear of it when it bends
                beside = self.grip.thick + self.grip.bite + self.duct
            else:  # below the last battery
                R, r = p.diameter / 2, p.wire / 2 + 0.05
                beside = 2 * math.sqrt(R * r) - R + r - ROOM / 2
            self.y1 = max(self.half, edge + 2 * p.nozzle + self.duct, self.ys[-1] + self.bay / 2 + beside)

    @property
    def walls(self):
        """Height of the box."""
        return max(self.rim, self.divider + self.lift, self.axis + (self.grip.rise + self.grip.thick if self.grip else 0.0))

    @property
    def inside(self):
        return Rect(self.x0, self.x1, self.y0, self.y1)

    def _bumps(self, p):
        """{end: [(y from the battery's axis, half width)]} of the bumps that hold the plates down."""
        self.bumps = {}
        for end in ENDS:
            if self.trench[end]:  # beside the slit
                start = self.slit / 2 + 0.3
                half = min(0.8, (p.plate_width / 2 - 0.4 - start) / 2)
                self.bumps[end] = [(-(start + half), half), (start + half, half)] if half >= 0.3 else []
            else:
                self.bumps[end] = [(0.0, min(1.5, 0.13 * p.plate_width))]

    def _plates(self, p):
        plates = []
        for end in ENDS:
            if p.parallel:
                groups = [(i,) for i in range(p.count)]
            else:
                # At the wires' end the first battery is alone; at the other end it has a partner.
                start = 1 if end == self.out else 0
                groups = [(0,)] if start else []
                groups += [tuple(range(i, min(i + 2, p.count))) for i in range(start, p.count, 2)]
            for cells in groups:
                middle = sum(self.ys[i] for i in cells) / len(cells)
                half = (p.plate_width if len(cells) == 1 else p.double_width) / 2
                plates.append(Plate(end, middle - half, middle + half, cells, len(cells) == 1))
        for a, b in zip(plates, plates[1:]):
            gap = b.y0 - a.y1 - 2 * p.clearance
            need(
                a.end != b.end or gap >= p.nozzle - 1e-6,
                f"Neighbouring contacts would nearly touch; make them {round_up(p.nozzle - gap):.2f} mm narrower or raise the battery spacing.",
            )
        return plates

    def plates_at(self, end):
        return [q for q in self.plates if q.end == end]

    def terminals(self):
        """[(plate, y of its battery)] of the plates with a wire."""
        return [(q, self.ys[q.cells[0]]) for q in self.plates if q.terminal]

    def plus_end(self, i):
        """The end where battery i has its plus."""
        return self.out if self.cells.parallel or i % 2 == 0 else -self.out

    def ends(self, i):
        """x of battery i's plus and minus end."""
        end, p = self.plus_end(i), self.cells
        return end * (self.back - p.dimple), -end * (self.back - p.metal - p.fitted)

    @property
    def trench_x(self):
        """The middle of the trench at the end where the wires leave."""
        return self.out * (self.back + self.backing + self.duct / 2)

    @property
    def notch(self):
        """Depth of a notch in a wall for two wires, one above the other."""
        return 2 * self.duct + 0.5


class Grip:
    """Thin walls along the batteries that curve over them a little and bend to let them in."""

    def __init__(self, p, bay, wall):
        radius, start = p.diameter / 2, bay / 2
        self.start = start  # from the battery's axis
        # Beyond the play, or a battery thinner than the largest could fall out.
        self.bite = p.engagement + ROOM / 2
        edge = radius - self.bite  # half the opening
        need(edge > 0.3 * radius, "The snap engagement is too large for these batteries.")
        self.rise = math.sqrt(radius**2 - edge**2) + 0.15  # of the opening above the battery's axis
        # An arc that starts upright beside the battery's axis and ends at the opening
        self.centre = (start**2 - edge**2 - self.rise**2) / (2 * (start - edge))
        self.radius = start - self.centre
        self.angle = math.asin(min(1.0, self.rise / self.radius))
        need(
            edge > self.centre and math.degrees(self.angle) <= 45.5,
            "The curved walls would lean more than 45 degrees; reduce the snap engagement.",
        )
        self.length = radius + self.rise
        self.thick = max(2 * p.nozzle, 0.1 * self.length)
        # A wide gap between batteries has room for a wall for each.
        self.double = wall >= 2 * self.thick + 2 * self.bite + 0.4
        self.slit = max(1.0, 2 * p.nozzle)  # at both ends, so that they bend freely
        self.behind = max(self.bite + 0.4, 2 * p.nozzle)  # room to bend

    def _arc(self, y, side, axis, more=0.0):
        """(edge, start, end) from beside the axis to the opening, for a battery at y and the wall on this side."""
        radius = self.radius + more
        at = lambda t: V(0, y + side * (self.centre + radius * math.cos(t)), axis + radius * math.sin(t))
        points = [at(share * self.angle) for share in (0, 0.5, 1)]
        return Part.Arc(*points).toShape(), points[0], points[-1]

    @staticmethod
    def _between(first, second, low, half):
        """The solid between two arcs, down to the floor."""
        (one, a0, a1), (two, b0, b1) = first, second
        a, b = V(0, a0.y, low), V(0, b0.y, low)
        edges = [Part.makeLine(a, a0), one, Part.makeLine(a1, b1), two, Part.makeLine(b0, b), Part.makeLine(b, a)]
        return shifted(solid_on(Part.Wire(Part.sortEdges(edges)[0]), V(2 * half, 0, 0)), -half, 0)

    def note_bending(self, p, result):
        """How far the walls bend, into the result."""
        thick = self.thick if p.count == 1 or self.double else max(self.thick, p.pitch - 2 * self.start)
        result.bend, result.strain = self.bite, strain(thick, self.bite, self.length)
        if result.strain > MAX_STRAIN:
            text = f"The curved walls bend {self.bite:.2f} mm and may crack with frequent use {percent(result.strain)}. A lower snap engagement helps."
            result.warnings.append(Note(STIFF, text))

    def walls(self, lay, low):
        half = lay.rail - self.slit
        between = lambda first, second: self._between(first, second, low, half)
        single = lambda y, side: between(self._arc(y, side, lay.axis), self._arc(y, side, lay.axis, self.thick))
        walls = [single(lay.ys[0], -1), single(lay.ys[-1], 1)]
        for y, following in zip(lay.ys, lay.ys[1:]):
            if self.double:
                walls += [single(y, 1), single(following, -1)]
            else:
                walls.append(between(self._arc(y, 1, lay.axis), self._arc(following, -1, lay.axis)))
        return walls
