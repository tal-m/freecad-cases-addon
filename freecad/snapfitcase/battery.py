# SPDX-License-Identifier: MIT
"""Pure geometry for battery cases: numbers in, solids out.

The batteries lie side by side along X, on a floor at z = 0, and the lid is on top.  Contact
plates stand in slots at both ends.  Everything inside is laid out in that frame.  The closures
are built in a frame turned so that the hinge is always at the back (+Y), and turned back at the
end.  Lids, gasket, hooks and latches share the code of the outline case.
"""

import math
from dataclasses import dataclass, field, replace

import numpy as np

import FreeCAD as App
import Part

from .geometry import (
    BEVEL,
    MAX_STRAIN,
    TARGET_STRAIN,
    Tab,
    CaseError,
    Outline,
    Params,
    Result,
    _extrude,
    _finish,
    _gasket,
    _hinge_motion,
    _hook_shapes,
    _hooks_and_latches,
    _latch_reach,
    _latch_sizes,
    _nut,
    _place_hooks,
    _placed,
    _swing,
    _tongue,
)

V = App.Vector

# Largest diameter and length (mm) of common cylindrical batteries; lithium ones without a
# protection circuit, which makes them up to 5 mm longer.
BATTERIES = {
    "AAAA": (8.3, 42.5),
    "AAA": (10.5, 44.5),
    "AA": (14.5, 50.5),
    "A": (17.0, 50.5),
    "C": (26.2, 50.0),
    "D": (34.2, 61.5),
    "N": (12.0, 30.2),
    "A23": (10.3, 28.5),
    "A27": (8.0, 28.2),
    "CR2": (15.6, 27.0),
    "CR123A": (17.0, 34.5),
    "10440": (10.5, 44.5),
    "14250": (14.5, 25.5),
    "14500": (14.5, 50.5),
    "16340": (17.0, 35.0),
    "18350": (18.6, 35.5),
    "18500": (18.6, 50.0),
    "18650": (18.6, 65.5),
    "20700": (20.7, 70.5),
    "21700": (21.6, 70.5),
    "26650": (26.7, 66.0),
    "32650": (32.7, 66.0),
}

SCREWS = "Screws"
SLIDE_SNAP = "Sliding lid, snap"
SLIDE_SCREW = "Sliding lid, screw"
HINGE_SCREW = "Hinged lid, screws"
HINGE_IN = "Hinged lid, inside snap"
HINGE_OUT = "Hinged lid, outside snap"
HINGE_LATCH = "Hinged lid, latch"
HINGE_SPRING = "Hinged lid, spring catch"
COVER = "Cover over the box"
OPEN = "No lid"
CURVED = "No lid, curved sides"
CLOSURES = [SCREWS, SLIDE_SNAP, SLIDE_SCREW, HINGE_SCREW, HINGE_IN, HINGE_OUT, HINGE_SPRING, HINGE_LATCH, COVER, OPEN, CURVED]
LIDLESS = (OPEN, CURVED)
SLIDING = (SLIDE_SNAP, SLIDE_SCREW)
SCREWED = (SCREWS, SLIDE_SCREW, HINGE_SCREW)
HINGED = (HINGE_SCREW, HINGE_IN, HINGE_OUT, HINGE_SPRING, HINGE_LATCH)
SNAPPED = (SLIDE_SNAP, HINGE_IN, HINGE_OUT, HINGE_SPRING, COVER)
EDGES = {"Back": 90, "Front": 270, "Left end": 180, "Right end": 0}  # where the hinge is
BARE = ["Bottom", *EDGES]  # the side of the box that a cover leaves bare

ROOM = 0.5  # play of a battery in its bay, on the diameter
PLAY = 0.25  # of a contact plate in its slot, on the thickness
OVERLAP = 0.8  # of the rails over a plate's edges

# Nominal diameter: head diameter and height, ISO 4762; head diameter, ISO 7046
SOCKET = {2.0: (3.8, 2.0), 2.5: (4.5, 2.5), 3.0: (5.5, 3.0), 4.0: (7.0, 4.0), 5.0: (8.5, 5.0)}
FLAT = {2.0: 3.8, 2.5: 4.7, 3.0: 5.5, 4.0: 8.4, 5.0: 9.3}
# Nominal diameter: hole for a heat-set insert, and a common length of the insert
INSERTS = {2.0: (3.2, 4.0), 2.5: (3.7, 5.0), 3.0: (4.0, 5.0), 4.0: (5.3, 7.0), 5.0: (6.4, 8.0)}


def drawer(p):
    """Whether the box pulls out of its cover sideways."""
    return p.closure == COVER and p.bare != "Bottom"


def sealed(p):
    """Whether this closure can have a gasket."""
    return p.closure not in SLIDING + LIDLESS and not drawer(p)


def _table(table, d):
    """Interpolate between the listed screw sizes."""
    sizes = sorted(table)
    rows = [np.atleast_1d(table[k]) for k in sizes]
    return tuple(float(np.interp(d, sizes, [r[i] for r in rows])) for i in range(len(rows[0])))


def insert_defaults(d):
    return tuple(round(v, 1) for v in _table(INSERTS, d))


# How far the plus nub stands out at least, IEC 60086.  Rechargeable lithium ones may be flat.
NUBS = {"AAAA": 0.7, "AAA": 0.8, "AA": 1.0, "A": 1.0, "C": 1.5, "D": 1.5, "N": 0.5, "A23": 0.5, "A27": 0.5, "CR2": 0.6, "CR123A": 0.6}


def contact_defaults(d):
    """Contacts for a battery of this diameter: measured ones for AAA and AA, scaled for others."""
    half = lambda v: round(2 * v) / 2
    big, small = max(0.0, d - 14.5), min(1.0, d / 10.5)
    # AAA 8 x 9 mm and 21 x 9 mm, AA 10 x 9 mm and 24 x 9 mm
    width = half(float(np.interp(d, (10.5, 14.5), (8, 10))) * small + 0.4 * big)
    height = half(9 * small + 0.4 * big)
    double = d + 1.3 + width + float(np.interp(d, (10.5, 14.5), (1.2, -1.8)))
    free = round(8.5 + 0.2 * big, 1)
    return dict(
        width=width,
        height=height,
        double=half(double),
        thickness=1.0,
        metal=0.3,
        dimple=round(1.6 + 0.025 * (d - 10.5), 1),
        dimple_base=round(5 + 0.25 * (d - 10.5), 1),
        dimple_top=round(2.5 + 0.25 * (d - 10.5), 1),
        spring_width=round(5.2 * small + 0.35 * big, 1),
        spring=free,
        solid=round(free * 2.25 / 8.5, 2),
        tab=2.66,
        # Longer for thick batteries, to come out below the floor
        tab_length=max(7.0, float(math.ceil((d - height) / 2 + 4.2))) if d > 14.5 else 7.0,
    )


@dataclass
class BatteryParams:
    diameter: float
    length: float
    count: int = 1
    parallel: bool = False
    divider: float = 5.0  # height of the walls between the batteries
    nub: float = 1.0  # how far the plus nub stands out
    # Contacts
    pitch: float = 15.8  # from spring to dimple on a double plate, and between batteries
    plate_width: float = 10.0
    double_width: float = 24.0
    plate_height: float = 9.0
    plate_thickness: float = 1.0  # of the slot it needs, with the folded edges
    metal: float = 0.3
    dimple: float = 1.7  # its top above the back of the plate
    dimple_base: float = 6.0
    dimple_top: float = 3.5
    spring_width: float = 5.2
    spring: float = 8.5
    solid: float = 2.25  # length of the spring when fully compressed
    fitted: float = 4.75  # the spring's length with a battery in place
    tab: float = 2.66  # width of the solder tab
    tab_length: float = 7.0  # zero for no holes for the tabs
    channels: bool = False  # wires inside the box, instead of tabs through its floor
    wire: float = 1.6
    wire_hole: float = 3.6
    # Smallest outside dimensions; zero for as small as possible
    length_total: float = 0.0  # along the batteries
    width_total: float = 0.0
    height_total: float = 0.0
    # Case
    side: float = 2.0
    bottom: float = 1.2
    top: float = 1.6
    gasket: float = 0.0
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15
    floor: float = 0.0  # set by build(): the bottom thickness before raising the floor
    # Closure
    closure: str = SCREWS
    edge: str = "Back"  # with the hinge
    bare: str = "Bottom"  # side of the box that the cover leaves bare, and leaves by
    slots: bool = False  # tongues on the lid in slots in the wall, instead of hooks outside
    engagement: float = 0.4
    tab_width: float = 12.0
    tab_spacing: float = 40.0
    screw: float = 3.0
    screw_length: float = 8.0
    socket_head: bool = False
    nuts: bool = False
    insert_hole: float = 4.0
    insert_length: float = 5.0
    nut_clearance: float = 0.15
    latch_count: int = 1
    flat_latch: bool = False
    latch_screw_length: float = 16.0


@dataclass
class BatteryResult(Result):
    contents: Part.Shape = None  # batteries and contacts, to look at
    contacts: str = ""
    plates: list = field(default_factory=list)
    layout: object = None
    size: tuple = ()  # outside: length, width, height
    turn: object = field(default_factory=App.Placement)  # from the closure's frame


@dataclass
class Plate:
    end: int  # -1 or 1, along X
    y0: float
    y1: float
    cells: tuple
    terminal: bool  # a wire leaves from it


# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------


def _need(ok, text):
    if not ok:
        raise CaseError(text)


def _up(value):
    return math.ceil(20 * value - 1e-6) / 20


class Layout:
    """Where everything inside the box is."""

    def __init__(self, p, res):
        for name, value in (
            ("Battery diameter", p.diameter),
            ("Battery length", p.length),
            ("Contact width", p.plate_width),
            ("Double contact width", p.double_width),
            ("Contact height", p.plate_height),
            ("Contact thickness", p.plate_thickness),
            ("Dimple height", p.dimple),
            ("Metal thickness", p.metal),
            ("Contact tab width", p.tab),
            ("Spring diameter", p.spring_width),
            ("Dimple base diameter", p.dimple_base),
            ("Fitted spring length", p.fitted),
            ("Nozzle diameter", p.nozzle),
            ("Layer height", p.layer),
            ("Tab width", p.tab_width),
            ("Tab spacing", p.tab_spacing),
            ("Snap engagement", p.engagement),
            ("Side wall thickness", p.side),
        ):
            _need(value > 0, f"{name} must be positive.")
        for name, value in (
            ("Gasket thickness", p.gasket),
            ("Fit clearance", p.clearance),
            ("Divider height", p.divider),
            ("Wire diameter", p.wire),
            ("Wire hole", p.wire_hole),
            ("Nub height", p.nub),
            ("Contact tab length", p.tab_length),
            ("Case length", p.length_total),
            ("Case width", p.width_total),
            ("Case height", p.height_total),
        ):
            _need(value >= 0, f"{name} cannot be negative.")
        _need(1 <= p.count <= 6, "A battery case holds 1 to 6 batteries.")
        _need(p.layer <= 0.8 * p.nozzle + 1e-6, "Layer height should be at most 80% of the nozzle diameter.")
        for name, value in (("Bottom", p.bottom), ("Top", p.top)):
            _need(value >= 2 * p.layer - 1e-6, f"{name} thickness must be at least two layers.")
        _need(p.plate_width > 3 * OVERLAP + 1, "The contacts are too narrow to hold.")
        _need(p.metal <= p.plate_thickness, "Contact thickness includes the metal, so it cannot be less.")
        _need(p.dimple > p.metal, "Dimple height is measured from the back of the contact, so it must exceed the metal.")
        _need(p.edge in EDGES, "Unknown hinge edge.")
        _need(p.bare in BARE, "Unknown side for the cover's opening.")

        n, c = p.nozzle, p.clearance
        if p.side < 2 * n - 1e-6:
            res.warnings.append(
                f"The side wall is {p.side:.2f} mm, less than two nozzle widths, so it may be weak or leak."
            )
        if p.fitted >= p.spring:
            res.warnings.append(
                "The springs are not compressed: the fitted spring length should be below the free one."
            )
        if p.fitted <= p.solid:
            res.warnings.append(
                f"The springs cannot be compressed to {p.fitted:g} mm; their shortest length is {p.solid:g} mm."
            )
        N, d = p.count, p.diameter
        self.bay = d + ROOM
        self.wall = p.pitch - self.bay  # between batteries
        if N > 1:
            _need(
                self.wall >= n - 1e-6,
                f"Battery spacing must be at least {_up(self.bay + n):.2f} mm to leave a wall between "
                "the batteries.",
            )
        self.ys = [(i - (N - 1) / 2) * p.pitch for i in range(N)]
        self.divider = p.divider
        self.grip = _Grip(p, self.bay, self.wall) if p.closure == CURVED else None
        if self.grip:
            self.divider = 0.0  # the curved walls divide them

        # Along X.  The plates are pushed against what is behind them.
        self.back = (p.dimple + p.length + p.fitted + p.metal) / 2  # rear of the plates
        self.front = self.back - p.plate_thickness - PLAY  # the rails' side that touches the plates
        # The rails end before the battery's shoulder, or before its rear end at the spring.
        room = p.dimple + p.nub - p.plate_thickness - PLAY - 0.05
        room = min(room, p.fitted + p.metal - p.plate_thickness - PLAY - 0.5)
        rail = min(max(2 * n, 0.8), room)
        if rail < n - 1e-6:
            rail = n
            res.warnings.append(
                "The dimples are low, so a flat-topped battery may touch the plastic before the contact; "
                f"{_up(n + PLAY + 0.05 + p.plate_thickness - p.nub):.2f} mm or more would clear it."
            )
        self.rail = self.front - rail  # the rails' other side
        free = p.plate_width / 2
        if N > 1 and not p.parallel:
            free = min(free, (p.double_width - p.pitch) / 2)
        wide = max(p.spring_width, p.dimple_base) / 2
        self.overlap = min(OVERLAP, max(0.4, free - wide - 0.1))
        if free - self.overlap < wide:
            res.warnings.append("The springs or dimples are too wide for these contacts, and may touch the plastic.")

        # Heights
        self.axis = max(d, p.plate_height) / 2
        self.lift = self.axis - d / 2  # floor raised to centre the batteries on tall plates
        self.seat = self.axis - p.plate_height / 2
        self.plate_top = self.axis + p.plate_height / 2
        self.bump = PLAY + 0.25
        self.rim = self.plate_top + 0.1 + 2 * self.bump + 0.15  # lowest edge of the base
        self.ceiling = self.axis + d / 2 + 0.3

        # Contacts, and the wires to them.  Wires are laid from above: behind the contacts is a
        # trench that is open at the top, and so is the way past them along the side wall.
        # Where wires leave: if possible where a hinge or the front of a drawer is
        way = p.edge if p.closure in HINGED else p.bare if drawer(p) else ""
        self.out = 1 if way == "Right end" else -1
        self.plates = self._plates(p)
        self.channels = p.channels and p.wire > 0
        self.run = self.channels and (p.parallel or N % 2 == 1)  # a wire from the far end
        self.duct = p.wire + 0.3
        self.backing = 2 * n  # wall between the plates and a trench
        self.slit = max(p.tab + 2 * c + 0.2, p.wire + 0.3)  # in it, for a tab or wire
        self.trench = {
            e: self.channels and any(q.terminal for q in self.plates if q.end == e) for e in (-1, 1)
        }
        deep = {e: self.backing + self.duct if self.trench[e] else 0.0 for e in (-1, 1)}
        self.x0 = -(self.back + deep[-1])
        self.x1 = self.back + deep[1]
        edge = max(q.y1 for q in self.plates) + c
        self.half = max(self.ys[-1] + self.bay / 2, edge)
        self.y0 = self.y1 = self.half
        self.y0 = -self.half
        if self.run:
            R, r = d / 2, p.wire / 2 + 0.05
            beside = 2 * math.sqrt(R * r) - R + r - ROOM / 2  # for a wire below the last battery
            if self.grip:  # the wire runs behind the curved wall, clear of it when it bends
                beside = self.grip.thick + self.grip.bite + self.duct
            self.y1 = max(self.half, edge + 2 * n + self.duct, self.ys[-1] + self.bay / 2 + beside)
        # Bumps that hold the plates down, beside the slit if there is one
        w = p.plate_width / 2
        self.bumps = {}
        for e in (-1, 1):
            if self.trench[e]:
                a, b = self.slit / 2 + 0.3, w - 0.4
                h = min(0.8, (b - a) / 2)
                if h < 0.3:
                    self.bumps[e] = []
                else:
                    self.bumps[e] = [(-(a + h), h), (a + h, h)]
            else:
                self.bumps[e] = [(0.0, min(1.5, 0.13 * p.plate_width))]
        if self.channels and self.slit > p.plate_width - 2:
            raise CaseError("The contact tabs or wires are too wide for these contacts.")
        if not p.channels and p.tab_length > 0:
            short = self.seat + p.floor + 1.5 - p.tab_length
            if short > 1e-6:
                res.warnings.append(
                    f"The contact tabs barely reach through the floor; they should be {_up(short):.1f} mm longer."
                )

    def _plates(self, p):
        N, c = p.count, p.clearance
        plates = []
        for end in (-1, 1):
            if p.parallel:
                groups = [(i,) for i in range(N)]
            else:
                # At the wires' end the first battery is alone; at the other end it has a partner.
                start = 1 if end == self.out else 0
                groups = [(0,)] if start else []
                groups += [tuple(range(i, min(i + 2, N))) for i in range(start, N, 2)]
            for g in groups:
                mid = sum(self.ys[i] for i in g) / len(g)
                w = (p.plate_width if len(g) == 1 else p.double_width) / 2
                plates.append(Plate(end, mid - w, mid + w, g, len(g) == 1))
        for a, b in zip(plates, plates[1:]):
            if a.end == b.end:
                gap = b.y0 - a.y1 - 2 * c
                _need(
                    gap >= p.nozzle - 1e-6,
                    f"Neighbouring contacts would nearly touch; make them {_up(p.nozzle - gap):.2f} mm "
                    "narrower or raise the battery spacing.",
                )
        return plates

    def plus_end(self, i, p):
        """Where battery i has its plus."""
        return self.out if p.parallel or i % 2 == 0 else -self.out

    def ends(self, i, p):
        """x of battery i's plus and minus end."""
        s = self.plus_end(i, p)
        return s * (self.back - p.dimple), -s * (self.back - p.metal - p.fitted)


class _Grip:
    """Thin walls along the batteries that curve over them a little and bend to let them in."""

    def __init__(self, p, bay, wall):
        R, a = p.diameter / 2, bay / 2
        # Beyond the play, or a battery thinner than the largest could fall out.
        self.bite = p.engagement + ROOM / 2
        self.edge = R - self.bite  # half the opening
        _need(self.edge > 0.3 * R, "The snap engagement is too large for these batteries.")
        self.rise = math.sqrt(R * R - self.edge**2) + 0.15  # of the opening above the battery's axis
        # An arc that starts upright beside the battery's axis and ends at the opening
        self.centre = (a * a - self.edge**2 - self.rise**2) / (2 * (a - self.edge))
        self.radius = a - self.centre
        self.a = a
        steep = math.degrees(math.asin(min(1.0, self.rise / self.radius)))
        _need(
            self.edge > self.centre and steep <= 45.5,
            "The curved walls would lean more than 45 degrees; reduce the snap engagement.",
        )
        self.length = R + self.rise
        self.thick = max(2 * p.nozzle, 0.1 * self.length)
        # A wide gap between batteries has room for a wall for each.
        self.double = wall >= 2 * self.thick + 2 * self.bite + 0.4
        self.slit = max(1.0, 2 * p.nozzle)  # at both ends, so that they bend freely
        self.behind = max(self.bite + 0.4, 2 * p.nozzle)  # room to bend

    def _arc(self, y, s, axis, more=0.0):
        """From beside the axis to the opening, for a battery at y and the wall on its side s."""
        r, end = self.radius + more, math.asin(self.rise / self.radius)
        at = lambda t: V(0, y + s * (self.centre + r * math.cos(t)), axis + r * math.sin(t))
        return Part.Arc(at(0), at(end / 2), at(end)).toShape(), at(0), at(end)

    def _solid(self, first, second, low, x):
        """Between two arcs, down to the floor."""
        (one, a0, a1), (two, b0, b1) = first, second
        a, b = V(0, a0.y, low), V(0, b0.y, low)
        edges = [Part.makeLine(a, a0), one, Part.makeLine(a1, b1), two, Part.makeLine(b0, b), Part.makeLine(b, a)]
        solid = Part.Face(Part.Wire(Part.sortEdges(edges)[0])).extrude(V(2 * x, 0, 0))
        solid.translate(V(-x, 0, 0))
        if solid.Volume < 0:
            solid.reverse()
        return solid

    def walls(self, lay, low):
        x = lay.rail - self.slit
        own = lambda y, s: self._solid(self._arc(y, s, lay.axis), self._arc(y, s, lay.axis, self.thick), low, x)
        walls = [own(lay.ys[0], -1), own(lay.ys[-1], 1)]
        for y, z in zip(lay.ys, lay.ys[1:]):
            if self.double:
                walls += [own(y, 1), own(z, -1)]
            else:
                walls.append(self._solid(self._arc(y, 1, lay.axis), self._arc(z, -1, lay.axis), low, x))
        return walls


# --------------------------------------------------------------------------
# Inside the box
# --------------------------------------------------------------------------


def _block(x0, x1, y0, y1, z0, z1):
    x0, x1 = min(x0, x1), max(x0, x1)
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def _prism(points, along):
    """Solid from a polygon of 3D points."""
    face = Part.Face(Part.makePolygon(points + points[:1]))
    solid = face.extrude(along)
    if solid.Volume < 0:
        solid.reverse()
    return solid


def _y_prism(xz, y0, y1):
    return _prism([V(x, y0, z) for x, z in xz], V(0, y1 - y0, 0))


def _x_prism(yz, x0, x1):
    return _prism([V(x0, y, z) for y, z in yz], V(x1 - x0, 0, 0))


def _insides(p, lay, split):
    """(solids to add to the empty base, solids to cut from it)"""
    c, e = p.clearance, 0.2  # e: overlap with the walls, so that everything merges
    y0, y1 = lay.y0 - e, lay.y1 + e
    if lay.run:
        y1 = lay.y1 - lay.duct  # the rest is left open for the wire
    adds, cuts, slits = [], [], []
    if lay.lift > 1e-6:
        adds.append(_block(-lay.rail, lay.rail, y0, y1, -e, lay.lift))
    if lay.grip:
        adds += lay.grip.walls(lay, lay.lift - e)
    elif lay.run and lay.y1 > lay.half + 0.05:
        # Keeps the last battery in line, above the wire; its underside is a 45 degree slope.
        z, over = lay.duct, lay.y1 - lay.half
        if split > z + over + 1:
            x = max(1.0, lay.rail - 6)
            adds.append(_x_prism([(lay.y1 + e, z - e), (lay.half, z + over), (lay.half, split), (lay.y1 + e, split)], -x, x))
    for end in (-1, 1):
        back, front, rail = lay.back, lay.front, lay.rail
        rear = back + (lay.backing if lay.trench[end] else e)
        plates = [q for q in lay.plates if q.end == end]
        if lay.trench[end]:
            adds.append(_block(end * back, end * rear, y0, y1, -e, split))
            for q in plates:
                if q.terminal:
                    y, h = lay.ys[q.cells[0]], lay.slit / 2
                    slits.append(_block(end * (back - 0.01), end * (rear + 0.01), y - h, y + h, 0, split + 1))
        # Between the plates, and between them and the side walls
        edges = [(y0, None)] + [(q.y1 + c, q) for q in plates]
        nexts = [(q.y0 - c, q) for q in plates] + [(y1, None)]
        for (a, qa), (b, qb) in zip(edges, nexts):
            if b > a + 1e-6:
                adds.append(_block(end * front, end * rear, a, b, -e, split))
            a, b = a - (c + lay.overlap if qa else 0), b + (c + lay.overlap if qb else 0)
            if b > a + 1e-6:
                adds.append(_block(end * rail, end * front, a, b, -e, split))
        if lay.seat > 1e-6:  # what the plates stand on
            adds.append(_block(end * rail, end * rear, y0, y1, -e, lay.seat))
        for q in plates:
            if len(q.cells) == 2:  # hold a double plate in the middle as well
                mid = (q.y0 + q.y1) / 2
                adds.append(_block(end * rail, end * front, mid - lay.wall / 2, mid + lay.wall / 2, -e, split))
            for i in q.cells:
                # A plate bows over this bump on its way down and is then held below it.
                z, h = lay.plate_top + 0.1, lay.bump
                for at, half in lay.bumps[end]:
                    y = lay.ys[i] + at
                    adds.append(
                        _y_prism(
                            [
                                (end * (back + 0.1), z - 0.1),
                                (end * (back - h), z + h),
                                (end * (back + 0.1), z + 2 * h + 0.1),
                            ],
                            y - half,
                            y + half,
                        )
                    )
            if q.terminal and not p.channels and p.tab_length > 0:
                cuts += _tab_hole(p, lay, q)
    for y in lay.ys[1:]:
        mid = y - p.pitch / 2
        if lay.divider > 0:
            adds.append(
                _block(-lay.rail - 0.1, lay.rail + 0.1, mid - lay.wall / 2, mid + lay.wall / 2, -e, min(lay.divider + lay.lift, split))
            )
    solid = adds[0].fuse(adds[1:]) if len(adds) > 1 else adds[0]
    if slits:
        solid = solid.cut(slits)

    # Plus and minus signs in the floor
    depth = min(2 * p.layer, p.floor - 2 * p.layer)
    if depth > 1e-6:
        a, w = 0.16 * p.diameter, max(0.8, 0.05 * p.diameter) / 2
        z = lay.lift - depth
        for i, y in enumerate(lay.ys):
            for sign, end in ((1, lay.plus_end(i, p)), (-1, -lay.plus_end(i, p))):
                x = end * 0.3 * p.length
                cuts.append(_block(x - w, x + w, y - a, y + a, z, lay.lift + 0.01))
                if sign > 0:
                    cuts.append(_block(x - a, x + a, y - w, y + w, z, lay.lift + 0.01))
    return solid, cuts


def _tab_hole(p, lay, q):
    """A hole in the floor for a contact's tab, and below a raised floor a pocket to reach it."""
    y, h = lay.ys[q.cells[0]], p.tab / 2 + p.clearance + 0.1
    cuts = [_block(q.end * lay.front, q.end * lay.back, y - h, y + h, -p.floor - 0.01, lay.seat + 0.01)]
    deep = p.bottom - p.floor
    if deep > 1e-6:
        grow = min(6.0, deep)

        def ring(g, z):
            a, b = q.end * (lay.front - g), q.end * lay.back
            points = [V(a, y - h - g, z), V(b, y - h - g, z), V(b, y + h + g, z), V(a, y + h + g, z)]
            return Part.makePolygon(points + points[:1])

        low = -p.floor - grow
        cone = Part.makeLoft([ring(0, -p.floor), ring(grow, low)], True, True)
        cuts.append(cone)
        cuts.append(_block(q.end * (lay.front - grow), q.end * lay.back, y - h - grow, y + h + grow, -p.bottom - 1, low))
    return cuts


def _exit_height(p, split, low):
    """Height of the wire hole: near the top, where a wire is easy to feed, if nothing is there."""
    r = p.wire_hole / 2
    return r + 0.2 if low else max(r + 0.2, split - 0.8 - math.sqrt(2) * r)


def _wire_exit(p, lay, y, z, thick):
    """The hole for the wires, pointed so that it prints without a bridge.

    Only the innermost wall is a closed hole.  What is outside it gets a groove that is open
    below, so that a wire never has to go through a long bore.
    """
    r, s = p.wire_hole / 2, lay.out
    x = lay.x0 if s < 0 else lay.x1
    k = r / math.sqrt(2)

    def bore(a, b):
        hole = Part.makeCylinder(r, abs(b - a), V(min(a, b), y, z), V(1, 0, 0))
        return hole.fuse(_x_prism([(y - k, z + k), (y, z + 2 * k), (y + k, z + k), (y, z)], a, b))

    cuts = [bore(x - s * 0.01, x + s * (thick + 1))]
    if thick > p.side + 1.5:
        a, b, w = x + s * p.side, x + s * 300, r + 0.3
        cuts.append(_x_prism([(y - w, -p.bottom - 1), (y + w, -p.bottom - 1), (y + w, z + k - 0.3), (y, z + k - 0.3 + w), (y - w, z + k - 0.3)], a, b))
    return cuts


def _contents(p, lay):
    """The batteries and contacts, drawn in place."""
    shapes = []
    for i, y in enumerate(lay.ys):
        s = lay.plus_end(i, p)
        plus, minus = lay.ends(i, p)
        out = V(s, 0, 0)
        nub = max(p.nub, 0.01)
        body = Part.makeCylinder(p.diameter / 2, p.length - nub, V(minus, y, lay.axis), out)
        shapes.append(body.fuse(Part.makeCylinder(0.19 * p.diameter, nub, V(plus - s * nub, y, lay.axis), out)))
        r = p.spring_width / 2
        shapes.append(Part.makeCone(r, 0.8 * r, p.fitted, V(-s * (lay.back - p.metal), y, lay.axis), out))
        a, b = p.dimple_base / 2, max(0.1, p.dimple_top / 2)
        at, high = V(s * (lay.back - p.metal), y, lay.axis), p.dimple - p.metal
        shapes.append(Part.makeCylinder(a, high, at, out * -1) if abs(a - b) < 1e-6 else Part.makeCone(a, b, high, at, out * -1))
    for q in lay.plates:
        shapes.append(plate_shape(p, lay, q))
    return Part.makeCompound(shapes)


def plate_shape(p, lay, q):
    """A sheet with a small fold at each side that fills the slot, and the tab if it is used."""
    s, back = q.end, lay.back
    parts = [_block(s * (back - p.metal), s * back, q.y0, q.y1, lay.seat, lay.plate_top)]
    if p.plate_thickness > p.metal + 0.05:
        for a, b in ((q.y0, q.y0 + p.metal), (q.y1 - p.metal, q.y1)):
            parts.append(_block(s * (back - p.plate_thickness), s * back, a, b, lay.axis - 1, lay.axis + 1))
    if q.terminal and not p.channels and p.tab_length > p.tab / 2:
        y, r = lay.ys[q.cells[0]], p.tab / 2
        x, z = min(s * (back - p.metal), s * back), lay.seat - p.tab_length + r
        parts.append(_block(x, x + p.metal, y - r, y + r, z, lay.seat + 0.1))
        parts.append(Part.makeCylinder(r, p.metal, V(x, y, z), V(1, 0, 0)))
        solid = parts[0].fuse(parts[1:])
        return solid.cut(Part.makeCylinder(min(0.5, r / 2), p.metal + 2, V(x - 1, y, z), V(1, 0, 0)))
    return parts[0].fuse(parts[1:]) if len(parts) > 1 else parts[0]


# --------------------------------------------------------------------------
# Closures
# --------------------------------------------------------------------------


def _rectangle(x0, x1, y0, y1):
    points = [V(x0, y0), V(x1, y0), V(x1, y1), V(x0, y1)]
    return Outline(Part.makePolygon(points + points[:1]))


@dataclass
class _Head:
    """How a screw sits in the lid and what it holds on to."""

    radius: float  # of the plastic around it
    recess: float  # from the top of the lid to the screw head's lower side
    lid: float  # thickness of lid it needs


def _head(p):
    _need(1.5 <= p.screw <= 6, "Screw diameter must be between 1.5 and 6 mm.")
    n = p.nozzle
    if p.socket_head:
        dk, k = _table(SOCKET, p.screw)
        recess, lid = k + 0.3, k + 0.3 + max(1.6, 4 * p.layer)
    else:
        (dk,) = _table(FLAT, p.screw)
        recess = 0.2
        lid = 0.2 + (dk - p.screw) / 2 + 1.0
    wall = 2 * n
    if p.nuts:
        flats, _depth = _nut(p.screw)
        grip = (flats + 2 * p.nut_clearance) / math.sqrt(3) + wall
    else:
        _need(p.insert_hole > p.screw, "The insert hole must be wider than the screw.")
        _need(p.insert_length > 0, "Insert length must be positive.")
        grip = p.insert_hole / 2 + max(1.6, wall)
    return _Head(max(grip, dk / 2 + 0.2 + wall), recess, lid)


def _bridges(pocket, r, x, y, z, layer):
    """Cuts that let a pocket's roof at z, with a hole of radius r in it, print without support.

    The first layer (a negative height if the part prints upside down) leaves a slot as wide as the
    hole, so it is made of plain bridges from wall to wall.  The second closes the slot to a square,
    with bridges resting on the first, and the round hole follows on that.  This is the "overhanging
    counterbore trick" of Rahix's Design for 3D-Printing guide and FusedFilamentDesign add-on.
    """
    a = r + 0.02  # not quite touching the round hole, which makes for sound solids
    far = pocket.BoundBox.DiagonalLength
    z1, z2 = z + layer, z + 2 * layer
    slot = _block(x - a, x + a, y - far, y + far, min(z, z1), max(z, z1))
    outline = pocket.copy()
    outline.translate(V(0, 0, z1 - z))
    return [slot.common(outline), _block(x - a, x + a, y - a, y + a, min(z, z2), max(z, z2))]


def _screw_cuts(p, head, centres, parting, top, res):
    """(cuts in the base, cuts in the lid)"""
    d, c = p.screw, p.clearance
    r = d / 2 + c + 0.05
    base, lid = [], []
    tip = top - head.recess - p.screw_length
    lowest = -p.bottom
    if p.nuts:
        flats, nut = _nut(d)
        seat = tip + nut + 0.5  # the screw ends half a millimetre beyond the nut
        longest = p.screw_length + tip + 0.5 - lowest
        _need(tip + 0.5 >= lowest - 1e-6, f"The screws can be at most {math.floor(10 * longest + 1e-6) / 10:.1f} mm long for this case.")
        shortest = p.screw_length + seat + 2.0 - parting
        _need(seat + 2.0 <= parting + 1e-6, f"The screws must be at least {math.ceil(10 * shortest - 1e-6) / 10:.1f} mm long to reach the nuts.")
    else:
        lowest += max(0.8, 2 * p.layer)
        end = min(tip - 0.5, parting - p.insert_length - 1.0)
        longest = p.screw_length + tip - 0.5 - lowest
        _need(tip - 0.5 >= lowest - 1e-6, f"The screws can be at most {math.floor(10 * longest + 1e-6) / 10:.1f} mm long for this case.")
        _need(parting - p.insert_length - 1.0 >= lowest - 1e-6, "The inserts are too long for this case.")
        grip = parting - tip
        _need(grip > 0.5, f"The screws must be at least {math.ceil(10 * (p.screw_length - grip + 1.0)) / 10:.1f} mm long to reach the inserts.")
        if grip < 0.75 * p.insert_length:
            res.warnings.append(
                f"The screws reach only {grip:.1f} mm into the {p.insert_length:g} mm inserts; use longer ones."
            )
    for x, y in centres:
        if p.nuts:
            size = (flats + 2 * p.nut_clearance) / math.sqrt(3)
            corners = [V(x + size * math.cos(a), y + size * math.sin(a), -p.bottom - 1) for a in (i * math.pi / 3 for i in range(6))]
            pocket = _prism(corners, V(0, 0, seat + p.bottom + 1))
            base += [pocket, *_bridges(pocket, r, x, y, seat, p.layer)]
            base.append(Part.makeCylinder(r, parting + 1 - seat, V(x, y, seat)))
        else:
            base.append(Part.makeCylinder(p.insert_hole / 2, p.insert_length + 2.0, V(x, y, parting - p.insert_length - 1.0)))
            base.append(Part.makeCylinder(r, parting - end, V(x, y, end)))
        if p.socket_head:
            dk, _k = _table(SOCKET, d)
            z = top - head.recess
            pocket = Part.makeCylinder(dk / 2 + 0.2, head.recess + 1, V(x, y, z))
            lid += [pocket, *_bridges(pocket, r, x, y, z, -p.layer)]
            lid.append(Part.makeCylinder(r, z - parting + 1, V(x, y, parting - 1)))
        else:
            (dk,) = _table(FLAT, d)
            big = dk / 2 + 0.1
            lid.append(Part.makeCylinder(big, 0.2 + 1, V(x, y, top - 0.2)))
            lid.append(Part.makeCone(r, big, big - r, V(x, y, top - 0.2 - (big - r))))
            lid.append(Part.makeCylinder(r, top + 1 - parting, V(x, y, parting - 1)))
    kind = "socket head" if p.socket_head else "countersunk (Phillips)"
    count = len(centres)
    s = "s" if count > 1 else ""
    res.hardware = f"{count} screw{s} M{d:g} x {p.screw_length:g} mm, {kind}, and {count} " + (
        f"nut{s}" if p.nuts else f"heat-set insert{s} M{d:g} x {p.insert_length:g} mm"
    )
    return base, lid


def _snap_length(p, thickness, room, least=2.0):
    """Length of a tab that bends by the engagement, at most the room there is."""
    _need(room >= least, "The case is too low for snap tabs with this engagement and gasket.")
    return max(least, min(room, math.sqrt(1.5 * thickness * p.engagement / TARGET_STRAIN)))


def _snap_strain(thickness, bend, length, res, factor=1.5, advice="A lower snap engagement or another closure helps."):
    res.bend = bend
    res.strain = factor * thickness * bend / length**2
    if res.strain > MAX_STRAIN:
        risk = "are likely to break" if res.strain > 2 * MAX_STRAIN else "may wear or crack with frequent opening"
        res.warnings.append(
            f"The snap tabs are {length:.1f} mm long, bend {bend:.1f} mm and {risk} "
            f"({100 * res.strain:.1f}% strain). {advice}"
        )


def _spots(p, lo, hi, beside=0.0):
    """(tab width, tab centres) spread over a straight stretch, with room beside each."""
    width = min(p.tab_width, 0.7 * (hi - lo), hi - lo - 2 * beside)
    pitch = max(1.5 * width, width + 2 * beside + 1)
    count = max(1, min(round((hi - lo) / p.tab_spacing), int((hi - lo) // pitch)))
    return width, [lo + (hi - lo) * (j + 0.5) / count for j in range(count)]


def _shift(shape, x, y, z=0.0):
    s = shape.copy()
    s.translate(V(x, y, z))
    return s


RIB, BESIDE = 3.0, 4.6  # width of the stops beside a tab, and all the room they need


def _stops(p, x, half, front, deep, axis, parting, forward):
    """Small ribs on the lid, at both sides of a tab, that keep it from shifting off its hinge.

    They stand in the tab's pocket against its rear wall or, if forward, against the front one.
    """
    c, t, g = p.clearance, 3 * p.nozzle, p.gasket
    if forward:
        # The front of the lid swings out a little as it rises, so the ribs lean back.
        lean = min(0.5, (axis[1] - parting + (g + t) / 2) / (axis[0] - front))
        y = front + c
        profile = [(y, 0.2), (y, 0), (y + lean * (g + t), -g - t), (y + t + 0.5 * g, -g - t), (y + t + 0.5 * g, 0.2)]
    else:
        y = front + deep - c
        profile = [(y, 0.2), (y, -g), (y - t, -g - t), (y - t, 0.2)]
    profile = [(y, parting + z) for y, z in profile]
    return [_x_prism(profile, a, a + RIB) for a in (x - half - 1 - RIB, x + half + 1)]


def _pocket_depth(p):
    """Depth of the pockets for tabs or catches in front of the batteries."""
    n, c = p.nozzle, p.clearance
    if p.closure == HINGE_IN:
        return 3 * n + 2 * c + p.engagement + 0.2
    if p.closure == HINGE_SPRING:
        return c + 4 * n + _spring_gap(p) + 0.6
    if p.closure == HINGE_OUT and p.slots:
        return 3 * n + 2 * c + 0.5 * p.gasket
    return 0.0


def _front_snaps(p, lo, hi, front, axis, parting, top, res):
    """(base cuts, lid adds) for tabs along the front wall, whose inner side is at y = front."""
    n, c, e = p.nozzle, p.clearance, p.engagement
    inside, deep = p.closure == HINGE_IN, _pocket_depth(p)
    skirt, depth, tail = 3 * n, e + c, max(2 * p.layer, n)
    width, xs = _spots(p, lo + 0.5, hi - 0.5, BESIDE if deep else 0.0)
    half = width / 2
    room = parting - depth - tail - (0.5 if inside else 2.0 - p.bottom)
    least = p.gasket + depth + p.layer
    length = _snap_length(p, skirt, room, max(2.0, least))
    ridge = parting - length
    groove, low = ridge - c, ridge - depth - tail
    _need(p.side - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for these snaps.")
    cuts = []
    if inside:
        y = front
        sheet = [(-c - skirt, low), (-c, low), (-c, parting), (0.2, parting), (0.2, top), (-c - skirt, top)]
        wedge = [(-c - 0.3, ridge - depth - 0.3), (e, ridge), (-c - 0.3, ridge + depth + 0.3)]
        notch = [(-0.2, groove - depth - 0.2), (depth, groove), (-0.2, groove + depth + 0.2)]
        # A lip to lift the lid by
        grip = min(7.0, (hi - lo) / 2)
        lip = _extrude([(p.side - 0.2, parting), (p.side + LIP, parting), (p.side + LIP, top), (p.side - 0.2, top)], -grip, grip)
        lids = [_shift(lip, (lo + hi) / 2, y)]
        points = [(y - e, ridge), (y + c, low)]
    else:
        y = front - p.side
        sheet = [(c, low), (c + skirt, low), (c + skirt, top), (-0.2, top), (-0.2, parting), (c, parting)]
        wedge = [(c + 0.3, ridge - depth - 0.3), (-e, ridge), (c + 0.3, ridge + depth + 0.3)]
        notch = [(0.2, groove - depth - 0.2), (-depth, groove), (0.2, groove + depth + 0.2)]
        lids = []
        points = [(y + e, ridge), (y - c, low)]
    # The lid turns, so the tabs do not leave straight up and may bend a little more.
    bend = max(e, _swing(axis, points, y, parting - p.gasket, inside))
    advice = "A lower snap engagement or another closure helps."
    if inside and p.slots:
        advice = "With slots inside, the lid swings forward as it opens; a spring catch or an outside snap bends less."
    _snap_strain(skirt, bend, length, res, advice=advice)
    for x in xs:
        cuts.append(_shift(_extrude(notch, -half - n, half + n), x, y))
        lids += [_shift(_extrude(q, -half, half), x, y) for q in (sheet, wedge)]
        if deep:
            bottom = low - 0.5 if inside else parting - p.gasket - 3 * n - 0.5
            cuts.append(_block(x - half - BESIDE, x + half + BESIDE, front, front + deep, bottom, top + 1))
            lids += _stops(p, x, half, front, deep, axis, parting, not inside)
    return cuts, lids


LIP = 2.5  # how far the lip of an inside snap stands out


def _spring_gap(p):
    """Between the legs of a spring catch, where they are widest; a slot hinge needs more travel."""
    return 3.0 if p.slots else 2.0


def _spring_catch(p, xs, width, front, axis, parting, top, res):
    """(base cuts, lid cuts, lid adds) for V-shaped springs that click into the front wall.

    The outer leg carries a tooth and, through a notch in the wall, a pad to push it in with.  It
    starts level with the top of the lid, on the printer's bed, so the V prints without support.
    """
    n, c = p.nozzle, p.clearance
    leg, catch = 2 * n, 1.5 * p.engagement
    depth, deep = catch + c, _pocket_depth(p)
    _need(p.side - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for this catch.")
    pad = parting - p.gasket - min(2.0 if p.slots else 3.0, 0.22 * parting)
    sill = pad - 0.3  # the wall's edge below the pad
    tooth = sill - max(1.0, 3 * p.layer) - catch
    room = tooth - (0.3 - p.bottom + p.floor)
    least = depth + 2 * leg
    _need(room >= least, "The case is too low for a spring catch with this engagement.")
    length = max(least, min(room, 1.2 * math.sqrt(0.75 * leg * catch / TARGET_STRAIN)))
    tip = tooth - length
    inner = c + leg  # the outer leg's rear side
    rear = inner + _spring_gap(p)
    lean = 0.25 * length  # of the outer leg, so that its end clears the wall when the lid turns
    bend = tooth - depth - 0.3
    v = [
        (-c, pad + 0.2), (-c, bend), (-c - lean, tip + 0.6 * leg), (-c - lean - 0.6 * leg, tip), (-inner - lean - 0.2, tip),
        (-rear - leg, parting), (-rear - leg, parting + 0.3), (-rear, parting + 0.3), (-rear, parting),
        (-inner - lean, tip + 1.6 * leg), (-inner, bend), (-inner, pad + 0.2),
    ]
    push = [(-inner, pad), (p.side, pad), (p.side, top), (-inner, top)]
    wedge = [(-c - 0.3, tooth - depth - 0.3), (catch, tooth), (-c - 0.3, tooth + depth + 0.3)]
    socket = [(-0.2, tooth - c - depth - 0.2), (depth, tooth - c), (-0.2, tooth - c + depth + 0.2)]
    half, slot = width / 2, 0.4
    swing = _swing(axis, [(front - catch, tooth), (front + c + lean, tip)], front, sill, True)
    _snap_strain(leg, max(catch, swing), length, res, 0.75)
    base, lid, adds = [], [], []
    for x in xs:
        a, b = x - half - slot, x + half + slot
        base += [
            _block(x - half - BESIDE, x + half + BESIDE, front, front + deep, tip - 0.3, top + 1),
            _block(a, b, front - p.side - 1, front + 0.01, sill, top + 1),
            _shift(_extrude(socket, -half - slot, half + slot), x, front),
        ]
        lid.append(_block(a, b, front - p.side - 1, front + rear, parting - 1, top + 1))
        adds += [_shift(_extrude(q, -half, half), x, front) for q in (v, push, wedge)]
        adds += _stops(p, x, half, front, deep, axis, parting, False)
    return base, lid, adds


def _latch_level(p, q, parting, ceiling, res):
    """(ceiling, drop): raise the lid as far as the latches need, and hang them on its side."""
    z = _latch_sizes(q)
    above = max(z["ear"], z["eye"])
    below = max(z["ear"], z["r"] - z["preload"] + z["jaw"]) + (3.0 if p.flat_latch else 0.0)
    least = z["ear"] + 0.25
    spring = p.engagement * z["spring"] / (2 * z["offset"] * TARGET_STRAIN)
    wanted = max(least, (spring + z["eye"] - z["r"] + z["preload"]) / 2)
    top = max(ceiling + p.top, above + below + 2 * least - p.bottom)
    level = max((top - above + below - p.bottom) / 2, top - above - wanted)
    level = min(level, top - above - least)
    drop = parting - level
    if drop <= 0:
        return top - p.top, 0.0
    if drop < p.gasket + 0.6:  # clear of the gasket and the edge of the base
        drop = p.gasket + 0.6
        if parting - drop + p.bottom - below < least:
            drop = 0.0
            top = max(top, parting + above + least)
    return top - p.top, drop


@dataclass
class _Levels:
    gasket: float
    split: float  # top of the base's rim
    parting: float  # underside of the lid
    ceiling: float  # of the hollow in the lid
    top: float
    drop: float = 0.0  # of the latches
    under: float = 0.0  # of a cover, below the box


def _sleeve(p):
    """Thickness of the walls of a cover."""
    return max(3 * p.nozzle, 1.2)


GRIP, PLATE = 1.5, 1.6  # how far a drawer's front stands out at the sides, and its extra thickness


def _levels(p, lay, head, gasket):
    split = max(lay.rim, lay.divider + lay.lift)
    if p.closure in LIDLESS:
        grip = lay.grip
        split = max(split, lay.axis + (grip.rise + grip.thick if grip else 0.0))
        return _Levels(0.0, split, split, split, split)
    parting = split + gasket
    ceiling = max(lay.ceiling, parting)
    if drawer(p):
        # The box is as high as the batteries, so that the cover slides over them.
        c = p.clearance
        return _Levels(0.0, ceiling, ceiling, ceiling, ceiling + c + p.top, under=c + _sleeve(p))
    if p.closure in SLIDING:
        thick = max(p.top, head.lid if head else 0)
        return _Levels(gasket, ceiling, ceiling, ceiling, ceiling + thick)
    if head:
        # Over low contacts the lid would be deep.  Split higher if the screws would not reach.
        if p.nuts:
            grip = _nut(p.screw)[1] + 2.5
        else:
            grip = 0.8 * p.insert_length
        parting = max(parting, min(ceiling, ceiling + p.top - head.recess - p.screw_length + grip))
        split = parting - gasket
        ceiling = max(ceiling, parting + head.lid - p.top)
    if p.closure in HINGED and p.slots:
        ceiling = max(ceiling, parting + sum(_tongue(p)) + 0.6 - p.top)
    drop = 0.0
    if p.closure == HINGE_LATCH:
        q = _shared(p, gasket)
        ceiling, drop = _latch_level(p, q, parting, ceiling, None)
    return _Levels(gasket, split, parting, ceiling, ceiling + p.top, drop)


def _shared(p, gasket, lev=None):
    """The parameters for the code shared with the outline case."""
    return Params(
        total_height=lev.ceiling if lev else 0, split_height=lev.split if lev else 0, nozzle=p.nozzle,
        layer=p.layer, side=p.side, bottom=p.bottom, top=p.top, gasket=gasket, clearance=p.clearance,
        engagement=p.engagement, tab_width=p.tab_width, tab_spacing=p.tab_spacing, hooks=True,
        latch_count=p.latch_count, flat_latch=p.flat_latch, screw_diameter=p.screw,
        screw_length=p.latch_screw_length, nut_clearance=p.nut_clearance, teardrop=True,
        hinge_angle=90.0, latch_drop=lev.drop if lev else 0.0,
    )


@dataclass
class _Rect:
    x0: float
    x1: float
    y0: float
    y1: float

    def grown(self, left=0.0, right=0.0, front=0.0, back=0.0):
        return _Rect(self.x0 - left, self.x1 + right, self.y0 - front, self.y1 + back)

    def turned(self, m):
        a, b = m.multVec(V(self.x0, self.y0)), m.multVec(V(self.x1, self.y1))
        return _Rect(min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y))

    def outline(self):
        return _rectangle(self.x0, self.x1, self.y0, self.y1)


@dataclass
class _Plan:
    """One way to arrange a closure around the box."""

    shell: _Rect  # the case is this, plus the side walls
    reach: tuple  # outermost parts beyond the shell: left, right, front, back
    beside: bool = False  # screws or latches are where they are not in the preferred place

    def total(self):
        s, (a, b, f, k) = self.shell, self.reach
        return s.grown(a, b, f, k)


def _stretch(lo, hi, want):
    """Extend a range to a wanted size, centred on zero as far as possible."""
    if hi - lo >= want - 1e-9:
        return lo, hi
    lo2 = min(lo, -want / 2)
    if lo2 + want < hi:
        lo2 = hi - want
    return lo2, lo2 + want


def _at_least(rect, wide=0.0, high=0.0):
    x0, x1 = _stretch(rect.x0, rect.x1, wide)
    y0, y1 = _stretch(rect.y0, rect.y1, high)
    return _Rect(x0, x1, y0, y1)


def _raised_wall(p, gasket):
    """(rim below the lid's edge, thickness of the wall with the slots behind it)"""
    return (p.side if gasket > 0 else 2 * p.nozzle), max(_tongue(p)[0] + 0.3 + 2 * p.nozzle, BEVEL + 2 * p.nozzle)


def _plans(p, lay, inner, head, gasket, exit_beside):
    """Possible arrangements, the usual one first.  exit_beside: wires leave at the left or right."""
    n, c, w = p.nozzle, p.clearance, p.side
    kind = p.closure
    if kind in SLIDING:
        thick = max(p.top, head.lid if head else 0)
        rail = min(thick, max(1.2, 3 * n))
        w = max(w, rail + c * math.sqrt(2) + 2 * n)
        zone = 2 * head.radius if head else 0.0
        plans = [_Plan(inner.grown(right=zone), (w,) * 4)]
        if head:
            plans.append(_Plan(inner.grown(front=zone, back=zone), (w,) * 4, True))
        return plans
    if kind == OPEN:
        return [_Plan(inner, (w,) * 4)]
    if kind == CURVED:
        side = max(w, lay.grip.thick)
        return [_Plan(inner, (w, w, side, side))]
    if drawer(p):
        around = w + c + _sleeve(p)
        return [_Plan(inner, (around + GRIP, around + GRIP, around, w + PLATE))]
    if kind == COVER:
        return [_Plan(inner, (w + c + _sleeve(p),) * 4)]
    if kind == SCREWS:
        zone = 2 * head.radius
        hole = p.wire_hole / 2 + 0.8 + zone if lay.channels else 0.0
        half = max(hole, zone + n) - w
        ends = inner.grown(zone, zone)
        ends.y0, ends.y1 = min(ends.y0, -half), max(ends.y1, half)
        return [_Plan(ends, (w,) * 4), _Plan(inner.grown(0, 0, zone, zone), (w,) * 4, True)]

    if p.slots:
        back = sum(_raised_wall(p, gasket))
    else:
        back = w + 9 * n + c
    deep = _pocket_depth(p)
    if kind == HINGE_SCREW:
        zone = 2 * head.radius
        ends = inner.grown(zone, zone)
        if exit_beside and lay.channels:
            ends.y0 = min(ends.y0, w - p.wire_hole / 2 - 0.8 - zone)
        reach = (w, w, w, back)
        plans = [_Plan(ends, reach), _Plan(_at_least(inner.grown(front=zone), 2 * zone + n - 2 * w), reach)]
        return plans if exit_beside else plans[::-1]  # at the ends of the batteries
    if kind == HINGE_IN:
        # Between the pockets and the batteries is a wall.
        return [_Plan(_at_least(inner.grown(front=deep + 2 * n), 2 * BESIDE + 7), (w, w, w + LIP, back))]
    if kind == HINGE_OUT:
        shell = inner.grown(front=deep + 2 * n) if deep else inner
        return [_Plan(_at_least(shell, 2 * BESIDE + 7 if deep else 0), (w, w, w + c + 3 * n, back))]
    if kind == HINGE_SPRING:
        reach = (w, w, w, back)
        wall = w if gasket > 0 else 2 * n
        end = w + _catch_width(p, True) + 2 * BESIDE
        return [
            _Plan(_at_least(inner.grown(front=deep + wall), 2 * BESIDE + 7), reach),
            _Plan(inner.grown(end, end), reach, True),
        ]
    q = _shared(p, gasket)
    out = _latch_reach(q)
    front = _at_least(inner, p.latch_screw_length + 3.5 - 2 * w)
    # Beside the batteries: the corners of the case step back to make room for two latches.
    room = p.latch_screw_length + _nut_room(q)
    corner = inner.grown(room, room)
    behind = p.wire_hole + 1.2 if exit_beside and lay.channels else 4.0 - w
    corner.y0 = min(corner.y0, corner.y1 - behind - out + w)
    return [_Plan(front, (w, w, w + out, back)), _Plan(corner, (w, w, w, back), True)]


def _catch_width(p, beside=False):
    return min(p.tab_width, 8.0) if beside else p.tab_width


def _nut_room(q):
    """Space beside a latch to put its nuts in."""
    return _latch_sizes(q)["nut_depth"] + 1.0


def _choose(plans, wide, high):
    """The arrangement with the smallest footprint of at least this size, stretched to it."""
    best = None
    for plan in plans if wide or high else plans[:1]:
        t = plan.total()
        area = max(wide, t.x1 - t.x0) * max(high, t.y1 - t.y0)
        if best is None or area < best[0] - 0.01:
            best = area, plan, t
    _area, plan, t = best
    least = t.x1 - t.x0, t.y1 - t.y0
    full = _at_least(t, wide, high)
    a, b, f, k = plan.reach
    shell = _Rect(full.x0 + a, full.x1 - b, full.y0 + f, full.y1 - k)
    return replace(plan, shell=shell), full, least


def _turned(shape, m):
    return shape if m.isIdentity() else shape.transformed(m.toMatrix(), True)


def build(p):
    """Build all parts of a battery case."""
    res = BatteryResult()
    _need(p.closure in CLOSURES, "Unknown closure.")
    p = replace(p, floor=p.bottom)
    lay = Layout(p, res)
    res.layout, res.plates = lay, lay.plates
    n, c, side = p.nozzle, p.clearance, p.side
    gasket = p.gasket
    if (p.closure in SLIDING or drawer(p)) and gasket > 0:
        res.warnings.append("A sliding lid or drawer would drag the gasket along, so there is none.")
    if not sealed(p):
        gasket = 0.0
    p = replace(p, gasket=gasket)
    head = _head(p) if p.closure in SCREWED else None
    hinged = p.closure in HINGED

    # Extra height goes below the batteries, where it also makes room for screws and latches.
    lev = _levels(p, lay, head, gasket)
    least_height = lev.top + p.floor + lev.under
    for _ in range(12):
        bottom = max(p.floor, p.height_total - lev.top - lev.under)
        if abs(bottom - p.bottom) < 1e-7:
            break
        p = replace(p, bottom=bottom)
        lev = _levels(p, lay, head, gasket)
    split, parting, ceiling, top = lev.split, lev.parting, lev.ceiling, lev.top
    q = _shared(p, gasket, lev)

    # From here on the hinge, or the front of a drawer, is at the back.
    angle = EDGES[p.edge] if hinged else EDGES[p.bare] if drawer(p) else 90
    to = App.Placement(V(), App.Rotation(V(0, 0, 1), 90 - angle))
    sideways = angle in (0, 180)
    inner = _Rect(lay.x0, lay.x1, lay.y0, lay.y1).turned(to)
    wide, high = p.length_total, p.width_total
    if sideways:
        wide, high = high, wide
    plan, full, least = _choose(_plans(p, lay, inner, head, gasket, not sideways), wide, high)
    s = plan.shell
    size = [full.x1 - full.x0, full.y1 - full.y0]
    if sideways:
        size, least = size[::-1], least[::-1]
    res.size = (*size, top + p.bottom + lev.under)
    for name, wanted, limit in zip(
        ("length", "width", "height"), (p.length_total, p.width_total, p.height_total), (*least, least_height)
    ):
        if 0 < wanted < limit - 0.005:
            res.warnings.append(f"The case {name} cannot be {wanted:g} mm; {limit:.1f} mm is the least with these parameters.")

    cavity = _block(inner.x0, inner.x1, inner.y0, inner.y1, 0, top + 1)
    solid, marks = _insides(p, lay, split)
    solid, marks = _turned(solid, to), [_turned(m, to) for m in marks]
    # The lid is hollow only above the batteries: over the contacts it is solid, to keep them down.
    dome = None
    if ceiling > parting + 0.05:
        R, up = p.diameter / 2, max(0.0, parting - lay.axis)
        reach = min(R, math.sqrt(max(0.0, R * R - up * up)) + 0.6)
        ends = [x for i in range(p.count) for x in lay.ends(i, p)]
        dome = _block(
            max(-lay.rail, min(ends) - 0.5), min(lay.rail, max(ends) + 0.5),
            max(lay.y0, lay.ys[0] - reach), min(lay.y1, lay.ys[-1] + reach), parting - 1, ceiling,
        )
        dome = _turned(dome, to)
    shell = s.outline()
    ring = shell  # what the gasket goes around
    if p.closure in (SCREWS, HINGE_SCREW, HINGE_SPRING) or plan.beside:
        ring = inner.outline()

    if p.closure in SLIDING:
        base, lid = _sliding(p, inner, plan, head, split, cavity, res)
    elif p.closure in LIDLESS:
        base = _lidless(p, lay, plan, cavity, top, res)
        lid = Part.makeBox(1, 1, 1)  # a Body cannot be empty
    elif drawer(p):
        base, lid = _drawer(p, lay, s, cavity, split, top, lev.under, res)
        if not p.channels and p.tab_length > 0:
            lid = lid.cut([_turned(k, to) for k in _tab_slots(p, lay, lev.under)])
            res.warnings.append(f"The solder tabs come out of the covered bottom, so the cover has slots for them, open at the {p.bare.lower()}.")
    elif p.closure == COVER:
        base, lid = _cover(p, s, cavity, dome, split, parting, top, res)
    else:
        base, lid = _boxed(p, q, lay, inner, plan, head, lev, cavity, dome, gasket and ring is not shell, res)

    base = base.fuse(solid)
    if marks:
        base = base.cut(marks)
    if lay.channels and p.wire_hole > 0:
        at_hinge = hinged and sideways  # the wires leave at the end with the hinge
        z = _exit_height(p, split, at_hinge and not p.slots)
        y = 0.0
        if (drawer(p) or plan.beside and p.closure in (HINGE_LATCH, HINGE_SPRING)) and not sideways:
            y = (inner.y1 - p.wire_hole / 2 - 0.4) * (1 if angle == 90 else -1)
        t = full.turned(to.inverse())
        thick = lay.x0 - t.x0 if lay.out < 0 else t.x1 - lay.x1
        if p.closure == COVER and not (drawer(p) and sideways):
            # The wires come out of the left end; let the cover pass them.
            thick -= c + _sleeve(p) + (GRIP if drawer(p) else 0.0)
            r = p.wire_hole / 2 + 0.5
            if drawer(p):
                y0, y1 = (y - r, 500) if y > 0 else (-500, y + r)
                low = z - r
            else:
                y0, y1, low = -r, r, -p.bottom - 1
            slot = _block(t.x0 - 1, lay.x0 - thick, y0, y1, low, z + 1.5 * r)
            lid = lid.cut(_turned(slot, to))
            res.warnings.append(f"The wires come out of the covered left end, so the cover has a slot for them, open at the {p.bare.lower()}.")
        base = base.cut([_turned(k, to) for k in _wire_exit(p, lay, y, z, thick)])
    # An unused gasket still needs a valid shape, because a Body cannot be empty.
    res.gasket, retainer = _gasket(ring, q, res, gasket or 4 * p.layer)
    if gasket > 0 and retainer:
        base = base.fuse(retainer)
    if res.clip is None:
        res.clip = Part.makeBox(1, 1, 1)
        res.clip_placements = [App.Placement()]
    base, lid = _finish(base, "base"), _finish(lid, "lid")

    # Back to the frame of the batteries
    turn = to.inverse()
    res.turn = turn
    res.base, res.lid, res.gasket = (_turned(k, turn) for k in (base, lid, res.gasket))
    if not turn.isIdentity():
        res.clip_placements = [turn.multiply(k) for k in res.clip_placements]
        res.lid_motion = turn.multiply(res.lid_motion)
    res.contents = _contents(p, lay)
    singles = sum(len(k.cells) == 1 for k in lay.plates)
    doubles = len(lay.plates) - singles
    if p.parallel:
        res.contacts = f"{p.count} spring and {p.count} dimple contacts"
    else:
        res.contacts = "1 spring and 1 dimple contact"
        if doubles:
            res.contacts += f", {doubles} double contact{'s' if doubles > 1 else ''}"
    if p.parallel and p.count > 1:
        res.warnings.append(
            "Batteries in parallel must be the same type and equally charged, or one can overheat the other."
        )
    return res


def _lidless(p, lay, plan, cavity, top, res):
    """The box alone; beside curved walls it is open, or if it is wide has room for them to bend."""
    s, (a, b, f, k) = plan.shell, plan.reach
    whole = _Rect(s.x0 - a + p.side, s.x1 + b - p.side, s.y0 - f + p.side, s.y1 + k - p.side)
    base = whole.outline().prism(p.side, -p.bottom, top).cut(cavity)
    grip = lay.grip
    if grip is None:
        return base
    cuts = []
    for sign, out in ((-1, whole.y0 - p.side), (1, whole.y1 + p.side)):
        y = sign * (lay.ys[-1] + lay.bay / 2)
        end = y + sign * (grip.thick + grip.behind)
        if sign > 0 and lay.run:
            continue  # there is the way for the wire
        if (out - end) * sign < 2 * p.nozzle:
            end = out + sign
        cuts.append(_block(-lay.rail, lay.rail, min(y, end), max(y, end), lay.lift, top + 1))
    thick = grip.thick
    if p.count > 1 and not grip.double:
        thick = max(thick, lay.wall)
    res.bend, res.strain = grip.bite, 1.5 * thick * grip.bite / grip.length**2
    if res.strain > MAX_STRAIN:
        res.warnings.append(
            f"The curved walls bend {grip.bite:.2f} mm and may crack with frequent use "
            f"({100 * res.strain:.1f}% strain). A lower snap engagement helps."
        )
    return base.cut(cuts)


def _slot_hinge(p, edge, lev, hooks, res):
    """(solids to cut from the raised wall, tongues for the lid, solid to cut from the lid)

    edge: y of the raised wall's inner side.  The lid's tongues have a sloping top, along which
    they leave the slots when the front of the lid is lifted.  The lower the axis, the less the
    front swings outward; the bevels on the wall and the lid make room for that.
    """
    c = p.clearance
    long, thin, play = _tongue(p)
    z, top = lev.parting, lev.top
    half = hooks[0].width / 2
    axis = edge + 0.8 * long, z + thin + long + 1.3
    tongue = [(-c - 0.6, z), (0, z), (long, z + 0.2), (long, z + thin), (-c - 0.6, z + thin + long + c + 0.6)]
    end, lip = long + 0.3, z + thin + long + play
    slot = [(-0.01, z - 0.3), (end, z - 0.3), (end, z + thin + play - 0.3), (-0.01, lip + 0.01)]
    # Exactly along the wall: hooks near a rounded corner may be a degree off, which is too much here.
    outward = App.Rotation(V(0, 0, 1), 180)
    place = lambda shape, t: _placed(shape, replace(t, placement=App.Placement(V(t.placement.Base.x, edge), outward)), 0)
    everywhere = App.Placement(V(0, edge), outward)
    whole = lambda points: _extrude(points, -500, 500).transformed(everywhere.toMatrix(), True)
    cuts = [place(_extrude(slot, -half - c - 0.1, half + c + 0.1), t) for t in hooks]
    crest = lip + 0.6
    low = min(top, crest + BEVEL)
    cuts.append(whole([(-1, crest - 1), (low - crest, low), (50, low), (50, top + 9), (-1, top + 9)]))
    tongues = [place(_extrude(tongue, -half, half), t) for t in hooks]
    start = crest - 0.3
    bevel = whole([(-c + 1, start - 1), (-c - BEVEL, start + BEVEL), (-c - BEVEL, max(top, start + BEVEL) + 9), (-c + 1, max(top, start + BEVEL) + 9)])
    res.hooks = hooks
    res.lid_motion = App.Placement(V(hooks[0].placement.Base.x, *axis), outward * App.Rotation(V(0, 1, 0), 90))
    res.lid_angle = 110.0 if top - axis[1] < 1.5 else 90.0  # a thick lid would then lie on the wall
    return cuts, tongues, bevel


def _boxed(p, q, lay, inner, plan, head, lev, cavity, dome, stop, res):
    """Base and lid for the closures whose lid lies on the rim: screws, and everything hinged."""
    n, c, side = p.nozzle, p.clearance, p.side
    s, split, parting, top = plan.shell, lev.split, lev.parting, lev.top
    outline = s.outline()
    x0, x1, front = s.x0 - side, s.x1 + side, s.y0 - side
    base_cuts, lid_cuts, lid_adds, hangers = [cavity], [dome] if dome else [], [], None
    hinged = p.closure in HINGED
    hooks = _place_hooks(outline, q)[0] if hinged else []
    back = s.y1 + side
    if hinged and p.slots:
        rim, wall = _raised_wall(p, p.gasket)
        back = s.y1 + rim
        slots, hangers, bevel = _slot_hinge(p, back, lev, hooks, res)
        whole = _rectangle(s.x0, s.x1, s.y0, back + wall - side)
        beyond = lambda y: _block(x0 - 1, x1 + 1, y, back + wall + 1, split - 2, top + 1)
        base = whole.prism(side, -p.bottom, split).fuse(whole.prism(side, split - 0.2, top).common(beyond(back)))
        base_cuts += slots
        lid = whole.prism(side, parting, top).cut([beyond(back - c), bevel])
    else:
        whole = outline
        base = outline.prism(side, -p.bottom, split)
        lid = outline.prism(side, parting, top)
        if hinged:
            ledges, hangers = _hook_shapes(q, hooks)
            _hinge_motion(q, res, hooks)
    if stop:
        # Beyond the gasket the base is higher and stops the lid, so that it cannot be squeezed too far.
        room = lambda extra: side + 0.3 if extra > 0.3 + 2 * n else extra + side + 99
        free = inner.grown(room(inner.x0 - s.x0), room(s.x1 - inner.x1), room(inner.y0 - s.y0), room(s.y1 - inner.y1))
        plate = whole.prism(side, split - 1, parting).common(_block(x0, x1, front, back, split - 2, parting + 1))
        higher = plate.cut(_block(free.x0, free.x1, free.y0, free.y1, split - 2, parting + 1)).Solids
        if higher:
            base = base.fuse(higher)
    motion = res.lid_motion.Base
    axis = motion.y, motion.z

    if p.closure == HINGE_LATCH:
        latches = None
        if plan.beside:
            length, out = p.latch_screw_length, _latch_reach(q)
            step, width = front + out, length + _nut_room(q)
            corners = [_block(a, b, front - 1, step, -p.bottom - 1, top + 1) for a, b in ((x0 - 1, x0 + width), (x1 - width, x1 + 1))]
            base, lid = base.cut(corners), lid.cut(corners)
            z = _latch_sizes(q)
            latches = [
                Tab(App.Placement(V(x, step), App.Rotation()), z["width"], 0.0, flip)
                for x, flip in ((x0 + length / 2, False), (x1 - length / 2, True))
            ]
        nothing = _block(0, 1, 0, 1, top + 5, top + 6)
        base, lid = _hooks_and_latches(
            outline, q, res, base, cavity, lid, dome or nothing, latches, hangers if p.slots else None
        )
        return (base.cut(slots) if p.slots else base), lid

    adds = [] if not hinged or p.slots else ledges
    if hinged:
        lid_adds += hangers
    if head:
        R = head.radius
        xs = (x0 + R, x1 - R)
        rows = (front + R, back - R) if p.closure == SCREWS else (front + R,)
        cuts, more = _screw_cuts(p, head, [(x, y) for x in xs for y in rows], parting, top, res)
        base_cuts += cuts
        lid_cuts += more
        lid = lid.fuse(lid_adds) if lid_adds else lid
        lid_adds = []
    elif p.closure == HINGE_SPRING:
        if plan.beside:
            width = _catch_width(p, True)
            xs = [(s.x0 + inner.x0 - side) / 2, (s.x1 + inner.x1 + side) / 2]
        else:
            width, xs = _spots(p, s.x0 + 0.5, s.x1 - 0.5, BESIDE)
        cuts, more, springs = _spring_catch(p, xs, width, s.y0, axis, parting, top, res)
        base_cuts += cuts
        lid = lid.fuse(lid_adds)
        lid_cuts += more
        lid_adds = springs
    else:
        cuts, tabs = _front_snaps(p, s.x0, s.x1, s.y0, axis, parting, top, res)
        base_cuts += cuts
        lid = lid.fuse(lid_adds)
        lid_adds = tabs
    below = _block(-500, 500, -500, 500, -p.bottom - 60, -p.bottom)
    above = _block(-500, 500, -500, 500, top, top + 60)
    base = (base.fuse(adds) if adds else base).cut(base_cuts + [below])
    lid = lid.cut(lid_cuts + [above])
    if lid_adds:
        lid = lid.fuse(lid_adds)
    return base, lid


def _sliding(p, inner, plan, head, split, cavity, res):
    """A lid that slides along X in 45 degree grooves; it leaves at the end without wires."""
    n, c, e = p.nozzle, p.clearance, p.engagement
    s, side = plan.shell, plan.reach[0]
    gap = c * math.sqrt(2)  # sideways, for the clearance across the sloping faces
    thick = max(p.top, head.lid if head else 0)
    rail = min(thick, max(1.2, 3 * n))
    top = split + thick
    x_end = s.x1 + side
    outer = s.outline().prism(side, -p.bottom, top)
    b0, b1 = s.y0, s.y1
    mid, b = (b0 + b1) / 2, (b1 - b0) / 2

    def slab(g, above):
        across = _x_prism(
            [(b0 - rail - g, split), (b1 + rail + g, split), (b1 + g, split + rail), (b1 + g, top + above), (b0 - g, top + above), (b0 - g, split + rail)]
            if thick > rail + 1e-6 or above
            else [(b0 - rail - g, split), (b1 + rail + g, split), (b1 + g, top), (b0 - g, top)],
            s.x0 - side - 1,
            x_end + 1,
        )
        a = s.x0
        profile = [(a - rail - g, split), (x_end + 2, split), (x_end + 2, top + above), (a - g, top + above)]
        if thick > rail + 1e-6 or above:
            profile.append((a - g, split + rail))
        return across.common(_y_prism(profile, b0 - side - 1, b1 + side + 1))

    base = outer.cut([cavity, slab(gap, 1.0)])
    lid = slab(0.0, 0.0).common(outer)
    res.lid_motion = App.Placement(V(), App.Rotation(V(0, 1, 0), 90))
    grip = x_end - side - 6
    if head:
        R = head.radius
        at = (x_end - R, b1 - R) if plan.beside else (x_end - R, mid)
        base_cuts, lid_cuts = _screw_cuts(p, head, [at], split, top, res)
        base, lid = base.cut(base_cuts), lid.cut(lid_cuts)
        grip -= 2 * R
    else:
        # A tongue between two slits lifts over the end wall; its ridge drops into a groove.
        depth, slot = e + c, 2 * n
        x = x_end - side / 2
        width = min(12.0, 1.2 * b)
        length = _snap_length(p, thick, 0.5 * (x_end - s.x0))
        _snap_strain(thick, e, length, res)
        root = x - length
        lid = lid.cut(
            [_block(root, x_end + 1, y, y + slot, split - 1, top + 1) for y in (mid - width / 2 - slot, mid + width / 2)]
        ).fuse(_y_prism([(x - e - 0.2, split + 0.2), (x, split - e), (x + e + 0.2, split + 0.2)], mid - width / 2, mid + width / 2))
        half = depth + 0.2
        base = base.cut(_y_prism([(x - half, split + 0.2), (x, split - depth), (x + half, split + 0.2)], mid - width / 2 - slot, mid + width / 2 + slot))
        grip = root - 4
    ridge = min(0.5, thick / 3)
    lid = lid.cut(
        [
            _y_prism([(x - ridge - 0.1, top + 0.1), (x, top - ridge), (x + ridge + 0.1, top + 0.1)], mid - 0.6 * b, mid + 0.6 * b)
            for x in (grip, grip - 2.0, grip - 4.0)
        ]
    )
    return base, lid


def _tab_slots(p, lay, under):
    """Slots in a drawer's cover, from its opening to the solder tabs, with room for the wires on them."""
    low, high = -p.bottom - under - 1, -p.bottom
    far = 500 if p.bare in ("Back", "Right end") else -500
    cuts = []
    for q in lay.plates:
        if not q.terminal:
            continue
        y, half = lay.ys[q.cells[0]], p.tab / 2 + 1.0
        if "end" in p.bare:
            x = q.end * lay.back + math.copysign(0.6 if q.end * far < 0 else 3.5, -far)
            cuts.append(_block(x, far, y - half, y + half, low, high))
        else:
            y0, y1 = sorted((y - math.copysign(half, far), far))
            cuts.append(_block(q.end * (lay.back + 0.6), q.end * (lay.back - 3.5), y0, y1, low, high))
    return cuts


def _drawer(p, lay, s, cavity, split, top, under, res):
    """The box pulls out of a sleeve toward +Y.  The sleeve prints standing on its closed end."""
    n, c, e, w = p.nozzle, p.clearance, p.engagement, p.side
    wall, depth, tail, slot = _sleeve(p), e + c, max(2 * p.layer, n), 2 * n
    _need(w - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for these snaps.")
    x0, x1, y0, edge = s.x0 - w, s.x1 + w, s.y0 - w, s.y1 + w
    a = c + wall
    # The front plate ends level with the floor, which lies on the printer's bed.
    base = s.outline().prism(w, -p.bottom, split).fuse(
        [
            _block(x0, x1, edge - w - 0.1, edge, -p.bottom, split),
            _block(x0 - a - GRIP, x1 + a + GRIP, edge, edge + PLATE, -p.bottom, top),
        ]
    )
    k = 0.8 * wall  # its corners on the bed are cut at 45 degrees
    outer = [
        (x0 - a + k, y0 - a), (x1 + a - k, y0 - a), (x1 + a, y0 - a + k), (x1 + a, edge), (x0 - a, edge), (x0 - a, y0 - a + k)
    ]
    low = -p.bottom - under
    lid = _prism([V(x, y, low) for x, y in outer], V(0, 0, top - low))
    lid = lid.cut(_block(x0 - c, x1 + c, y0 - c, edge + 1, -p.bottom - c, split + c))

    # Snaps in both sides, near the opening
    floor, roof = -p.bottom + slot + 1.0, split - slot - 1.0
    wires = 0  # the side with a slot for them, where the snap has to stay below it
    if lay.channels and p.wire_hole > 0 and "end" not in p.bare:
        wires = -1 if p.bare == "Back" else 1
    length = _snap_length(p, wall, 0.5 * (edge - y0))
    ridge = edge - tail - depth
    groove = ridge + min(c, 0.1)
    root = ridge - length
    grooves, slits, ridges = [], [], []
    for side, face in ((-1, x0), (1, x1)):
        high = roof
        if side == wires:
            r = p.wire_hole / 2 + 0.5
            high = _exit_height(p, split, False) - r - slot - 1.0
            if high - floor < 4.0:
                continue  # the other side holds it alone
        width = min(p.tab_width, high - floor)
        z0 = floor + (high - floor - width) / 2 if side != wires else floor
        z1 = z0 + width
        flat = lambda points, lo, hi: _prism([V(face + side * o, y, lo) for o, y in points], V(0, 0, hi - lo))
        # The groove goes up to the rim, so that it has no roof.
        grooves.append(flat([(0.2, groove - depth - 0.2), (-depth, groove), (0.2, groove + depth + 0.2)], z0 - slot / 2, split + 1))
        ridges.append(flat([(c + 0.3, ridge - depth - 0.3), (-e, ridge), (c + 0.3, ridge + depth + 0.3)], z0, z1))
        slits += [
            flat([(0.01, root), (a + 1, root), (a + 1, edge + 1), (0.01, edge + 1)], lo, lo + slot) for lo in (z0 - slot, z1)
        ]
    _snap_strain(wall, e, length, res)
    res.lid_motion = App.Placement(V(), App.Rotation(V(0, 0, 1), V(0, -1, 0)))
    return base.cut([cavity] + grooves), lid.cut(slits).fuse(ridges)


def _cover(p, s, cavity, dome, split, parting, top, res):
    """A lid over the whole box, down to a flange, with snaps in its long sides."""
    n, c, e, w = p.nozzle, p.clearance, p.engagement, p.side
    shell = s.outline()
    wall = _sleeve(p)
    flange = max(1.0, 3 * p.layer) - (p.bottom - p.floor)
    depth, tail, slot = e + c, max(2 * p.layer, n), 2 * n
    _need(w - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for these snaps.")
    ridge = flange + tail + depth
    length = _snap_length(p, wall, parting - 1.0 - ridge)
    _snap_strain(wall, e, length, res)
    base = shell.prism(w + c + wall, -p.bottom, flange).fuse(shell.prism(w, -p.bottom, split))
    lid = shell.prism(w + c + wall, flange, top).cut(shell.prism(w + c, flange - 1, parting))
    if dome:
        lid = lid.cut(dome)
    width, xs = _spots(p, s.x0, s.x1)
    half = width / 2
    groove = ridge - min(c, 0.1)
    notches, slots, ridges = [], [], []
    for turn in (0, 180):
        for x in xs:
            def put(shape):
                k = _shift(shape, x, s.y0 - w)
                if turn:
                    k.rotate(V((s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2), V(0, 0, 1), 180)
                return k

            notches.append(put(_extrude([(0.2, groove - depth - 0.2), (-depth, groove), (0.2, groove + depth + 0.2)], -half - slot / 2, half + slot / 2)))
            ridges.append(put(_extrude([(c + 0.3, ridge - depth - 0.3), (-e, ridge), (c + 0.3, ridge + depth + 0.3)], -half, half)))
            slots += [
                put(_extrude([(-0.01, flange - 1), (c + wall + 1, flange - 1), (c + wall + 1, ridge + length), (-0.01, ridge + length)], a, a + slot))
                for a in (-half - slot, half)
            ]
    lid = lid.cut(slots).fuse(ridges)
    return base.cut([cavity] + notches), lid
