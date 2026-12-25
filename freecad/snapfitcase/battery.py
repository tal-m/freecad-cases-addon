# SPDX-License-Identifier: MIT
"""Pure geometry for battery cases: numbers in, solids out.

The batteries lie side by side along X, on a floor at z = 0, and the lid is on top.  Contact
plates stand in slots at both ends.  Lids, gasket, hooks and latches share the code of the
outline case; what is outside the inner rectangle comes from there.
"""

import math
from dataclasses import dataclass, field

import numpy as np

import FreeCAD as App
import Part

from .geometry import (
    MAX_STRAIN,
    TARGET_STRAIN,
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
    _latch_sizes,
    _nut,
    _place_hooks,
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
COVER = "Cover over the box"
CLOSURES = [SCREWS, SLIDE_SNAP, SLIDE_SCREW, HINGE_SCREW, HINGE_IN, HINGE_OUT, HINGE_LATCH, COVER]
SLIDING = (SLIDE_SNAP, SLIDE_SCREW)
SCREWED = (SCREWS, SLIDE_SCREW, HINGE_SCREW)
HINGED = (HINGE_SCREW, HINGE_IN, HINGE_OUT, HINGE_LATCH)
SNAPPED = (SLIDE_SNAP, HINGE_IN, HINGE_OUT, COVER)

ROOM = 0.5  # play of a battery in its bay, on the diameter
PLAY = 0.25  # of a contact plate in its slot, on the thickness
OVERLAP = 0.8  # of the rails over a plate's edges
MEMBRANE_NOTE = "pierce the one-layer skin in the screw holes"

# Nominal diameter: head diameter and height, ISO 4762; head diameter, ISO 7046
SOCKET = {2.0: (3.8, 2.0), 2.5: (4.5, 2.5), 3.0: (5.5, 3.0), 4.0: (7.0, 4.0), 5.0: (8.5, 5.0)}
FLAT = {2.0: 3.8, 2.5: 4.7, 3.0: 5.5, 4.0: 8.4, 5.0: 9.3}
# Nominal diameter: hole for a heat-set insert, and a common length of the insert
INSERTS = {2.0: (3.2, 4.0), 2.5: (3.7, 5.0), 3.0: (4.0, 5.0), 4.0: (5.3, 7.0), 5.0: (6.4, 8.0)}


def _table(table, d):
    """Interpolate between the listed screw sizes."""
    sizes = sorted(table)
    rows = [np.atleast_1d(table[k]) for k in sizes]
    return tuple(float(np.interp(d, sizes, [r[i] for r in rows])) for i in range(len(rows[0])))


def insert_defaults(d):
    return tuple(round(v, 1) for v in _table(INSERTS, d))


def contact_defaults(d):
    """Typical contact plate for a battery of this diameter; real ones vary a lot."""
    half = lambda v: round(2 * v) / 2
    size = half(0.8 * d)
    free = max(6.0, half(0.5 * d))
    return dict(
        width=size,
        height=size,
        thickness=0.4 if d < 16 else 0.5,
        dimple=1.2 if d < 16 else 1.5,
        spring=free,
        fitted=half(free / 2),
    )


@dataclass
class BatteryParams:
    diameter: float
    length: float
    count: int = 1
    parallel: bool = False
    divider: float = 5.0  # height of the walls between the batteries
    # Contacts
    pitch: float = 15.8  # from spring to dimple on a double plate, and between batteries
    plate_width: float = 11.5
    double_width: float = 27.3
    plate_height: float = 11.5
    plate_thickness: float = 0.4
    dimple: float = 1.2
    spring: float = 7.5
    fitted: float = 4.0  # the spring's length with a battery in place
    wire: float = 1.6
    wire_hole: float = 3.6
    # Case
    side: float = 2.0
    bottom: float = 1.2
    top: float = 1.6
    gasket: float = 0.0
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15
    # Closure
    closure: str = SCREWS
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
    bend: float = 0.0  # how far the snap tabs flex
    plates: list = field(default_factory=list)
    layout: object = None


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
        ):
            _need(value >= 0, f"{name} cannot be negative.")
        _need(1 <= p.count <= 6, "A battery case holds 1 to 6 batteries.")
        _need(p.layer <= 0.8 * p.nozzle + 1e-6, "Layer height should be at most 80% of the nozzle diameter.")
        for name, value in (("Bottom", p.bottom), ("Top", p.top)):
            _need(value >= 2 * p.layer - 1e-6, f"{name} thickness must be at least two layers.")
        _need(p.plate_width > 3 * OVERLAP + 1, "The contacts are too narrow to hold.")

        n, c = p.nozzle, p.clearance
        if p.side < 2 * n - 1e-6:
            res.warnings.append(
                f"The side wall is {p.side:.2f} mm, less than two nozzle widths, so it may be weak or leak."
            )
        if p.fitted >= p.spring:
            res.warnings.append(
                "The springs are not compressed: the fitted spring length should be below the free one."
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

        # Along X.  The plates are pushed against what is behind them.
        self.span = p.dimple + p.length + p.fitted
        self.back = self.span / 2 + p.plate_thickness  # rear of the plates
        self.front = self.span / 2 - PLAY  # the rails' side that touches the plates
        room = p.dimple - PLAY - 0.1  # or a battery would meet the rails before the dimple
        rail = min(max(2 * n, 0.8), room)
        if rail < n:
            rail = n
            res.warnings.append(
                f"The dimples are low, so a flat-topped battery may touch the plastic before the contact; "
                f"{_up(n + PLAY + 0.1):.2f} mm or more would clear it."
            )
        self.rail = self.front - rail  # the rails' other side

        # Heights
        self.axis = max(d, p.plate_height) / 2
        self.lift = self.axis - d / 2  # floor raised to centre the batteries on tall plates
        self.seat = self.axis - p.plate_height / 2
        self.plate_top = self.axis + p.plate_height / 2
        self.bump = PLAY + 0.25
        self.rim = self.plate_top + 0.1 + 2 * self.bump + 0.15  # lowest edge of the base
        self.ceiling = self.axis + d / 2 + 0.3

        # Contacts and the wires to them
        self.plates = self._plates(p)
        self.run = p.parallel or N % 2 == 1  # a wire from the far end to the hole
        self.duct = p.wire + 0.3
        self.ducts = {
            e: self.duct if p.wire > 0 and any(q.terminal for q in self.plates if q.end == e) else 0.0
            for e in (-1, 1)
        }
        if p.wire > 0 and self.run and p.wire > 0.1716 * d + 0.25:
            res.warnings.append(
                f"The wire is too thick to run beside these batteries; up to {0.1716 * d + 0.25:.1f} mm fits."
            )
        self.x0 = -(self.back + self.ducts[-1])
        self.x1 = self.back + self.ducts[1]
        self.half = max(self.ys[-1] + self.bay / 2, max(q.y1 for q in self.plates) + c)
        self.guard = 0.0  # room in front of the batteries for tabs inside the wall
        self.y0, self.y1 = -self.half, self.half

    def _plates(self, p):
        N, c = p.count, p.clearance
        plates = []
        for end in (-1, 1):
            if p.parallel:
                groups = [(i,) for i in range(N)]
            else:
                # At the wires' end the first battery is alone; at the other end it has a partner.
                start = 1 if end < 0 else 0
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
        return -1 if p.parallel or i % 2 == 0 else 1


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


def _groove_span(p):
    """Where the wire soldered to the back of a plate slides down, from the battery's axis."""
    bump = min(1.5, 0.13 * p.plate_width)
    return bump, bump + 0.3, p.plate_width / 2 - 0.9


def _insides(p, lay, split, res):
    """(solids to add to the empty base, solids to cut from it)"""
    c, e = p.clearance, 0.2  # e: overlap with the walls, so that everything merges
    y0, y1 = lay.y0 - e, lay.y1 + e
    adds, cuts, notches = [], [], []
    if lay.lift > 1e-6:
        adds.append(_block(-lay.rail, lay.rail, y0, y1, -e, lay.lift))
    bump, g0, g1 = _groove_span(p)
    if p.wire > 0 and g1 - g0 < p.wire:
        res.warnings.append(
            f"The wire is thicker than the {g1 - g0:.1f} mm groove behind the contacts."
        )
    for end in (-1, 1):
        duct = lay.ducts[end]
        back, front, rail = lay.back, lay.front, lay.rail
        plates = [q for q in lay.plates if q.end == end]
        if duct:
            adds.append(_block(end * back, end * (back + duct + e), y0, y1, -e, split))
            h = lay.duct
            notches.append(
                _y_prism(
                    [
                        (end * (back + duct), 0),
                        (end * (back + duct), h),
                        (end * back, h + duct),
                        (end * (back - 0.01), h + duct + 0.01),
                        (end * (back - 0.01), 0),
                    ],
                    lay.y0,
                    lay.y1,
                )
            )
            for q in plates:
                if q.terminal:
                    y = lay.ys[q.cells[0]]
                    notches.append(_block(end * (back - 0.01), end * (back + duct), y + g0, y + g1, 0, split + 1))
            if end < 0 and p.wire_hole > 0:
                h, r = p.wire_hole + 0.2, p.wire_hole / 2
                notches.append(
                    _y_prism(
                        [
                            (-back - duct, 0),
                            (-back - duct, h),
                            (-back, h + duct),
                            (-back + 0.01, h + duct + 0.01),
                            (-back + 0.01, 0),
                        ],
                        -r,
                        r,
                    )
                )
        # Between the plates, and between them and the side walls
        edges = [(y0, None)] + [(q.y1 + c, q) for q in plates]
        nexts = [(q.y0 - c, q) for q in plates] + [(y1, None)]
        for (a, qa), (b, qb) in zip(edges, nexts):
            if b > a + 1e-6:
                adds.append(_block(end * front, end * (back + e), a, b, -e, split))
            a, b = a - (c + OVERLAP if qa else 0), b + (c + OVERLAP if qb else 0)
            if b > a + 1e-6:
                adds.append(_block(end * rail, end * front, a, b, -e, split))
        if lay.seat > 1e-6:  # what the plates stand on
            adds.append(_block(end * rail, end * (back + e), y0, y1, -e, lay.seat))
        for q in plates:
            if len(q.cells) == 2:  # hold a double plate in the middle as well
                mid = (q.y0 + q.y1) / 2
                adds.append(_block(end * rail, end * front, mid - lay.wall / 2, mid + lay.wall / 2, -e, split))
            for i in q.cells:
                # A plate bows over this bump on its way down and is then held below it.
                z, h = lay.plate_top + 0.1, lay.bump
                y = lay.ys[i]
                adds.append(
                    _y_prism(
                        [
                            (end * (back + 0.1), z - 0.1),
                            (end * (back - h), z + h),
                            (end * (back + 0.1), z + 2 * h + 0.1),
                        ],
                        y - bump,
                        y + bump,
                    )
                )
    if p.wire > 0 and lay.run:
        # The far end's wire passes the contacts in the corner of the floor.
        a, y = lay.duct, lay.y1
        for end in (-1, 1):
            notches.append(
                _x_prism([(y, 0), (y, a), (y - a, 2 * a), (y - a, 0)], end * (lay.rail - 0.01), end * (lay.back + 0.01))
            )
        if lay.lift > 1e-6:
            notches.append(_block(-lay.rail, lay.rail, y - a, y, 0, lay.lift + 0.01))
    for y in lay.ys[1:]:
        mid = y - p.pitch / 2
        if lay.divider > 0:
            adds.append(
                _block(-lay.rail - 0.1, lay.rail + 0.1, mid - lay.wall / 2, mid + lay.wall / 2, -e, min(lay.divider + lay.lift, split))
            )
    solid = adds[0].fuse(adds[1:]) if len(adds) > 1 else adds[0]
    if notches:
        solid = solid.cut(notches)

    # Plus and minus signs in the floor
    depth = min(2 * p.layer, p.bottom - 2 * p.layer)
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


def _wire_exit(p, lay, x_outer):
    """The hole for the wires, pointed so that it prints without a bridge."""
    r = p.wire_hole / 2
    z, k = r + 0.2, r / math.sqrt(2)
    hole = Part.makeCylinder(r, -lay.x0 + 0.01 - x_outer + 1 + 2 * lay.x0, V(x_outer - 1, 0, z), V(1, 0, 0))
    roof = _x_prism([(-k, z + k), (0, z + 2 * k), (k, z + k), (0, z)], x_outer - 1, lay.x0 + 0.01)
    return hole.fuse(roof)


def _contents(p, lay):
    """The batteries and contacts, drawn in place."""
    shapes = []
    for i, y in enumerate(lay.ys):
        s = lay.plus_end(i, p)
        plus, minus = s * (lay.span / 2 - p.dimple), -s * (lay.span / 2 - p.fitted)
        out = V(s, 0, 0)
        nub = 1.0
        body = Part.makeCylinder(p.diameter / 2, p.length - nub, V(minus, y, lay.axis), out)
        shapes.append(body.fuse(Part.makeCylinder(0.19 * p.diameter, nub, V(plus - s * nub, y, lay.axis), out)))
        reach = min(0.38 * p.diameter, p.plate_width / 2 - OVERLAP - p.clearance - 0.2)
        shapes.append(Part.makeCone(reach, 0.6 * reach, p.fitted, V(-s * lay.span / 2, y, lay.axis), out))
        shapes.append(Part.makeCone(0.12 * p.diameter + 0.5, 0.12 * p.diameter, p.dimple, V(s * lay.span / 2, y, lay.axis), out * -1))
    for q in lay.plates:
        shapes.append(plate_shape(p, lay, q))
    return Part.makeCompound(shapes)


def plate_shape(p, lay, q):
    return _block(q.end * lay.span / 2, q.end * lay.back, q.y0, q.y1, lay.seat, lay.plate_top)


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
            base.append(_prism(corners, V(0, 0, seat + p.bottom + 1)))
            # One layer is left closed over the pocket, so that its roof prints as a plain bridge.
            z = seat + p.layer
            base.append(Part.makeCylinder(r, parting + 1 - z, V(x, y, z)))
        else:
            base.append(Part.makeCylinder(p.insert_hole / 2, p.insert_length + 2.0, V(x, y, parting - p.insert_length - 1.0)))
            base.append(Part.makeCylinder(r, parting - end, V(x, y, end)))
        if p.socket_head:
            dk, _k = _table(SOCKET, d)
            z = top - head.recess
            lid.append(Part.makeCylinder(dk / 2 + 0.2, head.recess + 1, V(x, y, z)))
            lid.append(Part.makeCylinder(r, z - p.layer - parting + 1, V(x, y, parting - 1)))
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
    if p.nuts or p.socket_head:
        res.warnings.append(f"Before assembly, {MEMBRANE_NOTE}.")
    return base, lid


def _snap_length(p, thickness, room, least=2.0):
    """Length of a tab that bends by the engagement, at most the room there is."""
    _need(room >= least, "The case is too low for snap tabs with this engagement and gasket.")
    return max(least, min(room, math.sqrt(1.5 * thickness * p.engagement / TARGET_STRAIN)))


def _snap_strain(thickness, bend, length, res):
    res.bend = bend
    res.strain = 1.5 * thickness * bend / length**2
    if res.strain > MAX_STRAIN:
        risk = "are likely to break" if res.strain > 2 * MAX_STRAIN else "may wear or crack with frequent opening"
        res.warnings.append(
            f"The snap tabs are {length:.1f} mm long, bend {bend:.1f} mm and {risk} "
            f"({100 * res.strain:.1f}% strain). A lower snap engagement or another closure helps."
        )


def _spots(p, lo, hi):
    """(tab width, tab centres) spread over a straight stretch."""
    width = min(p.tab_width, 0.7 * (hi - lo))
    count = max(1, min(round((hi - lo) / p.tab_spacing), int((hi - lo) // (1.5 * width))))
    return width, [lo + (hi - lo) * (j + 0.5) / count for j in range(count)]


def _shift(shape, x, y, z=0.0):
    s = shape.copy()
    s.translate(V(x, y, z))
    return s


def _front_snaps(p, lay, inside, parting, top, res):
    """(base cuts, base adds, lid adds) for tabs along the front, in frames whose out is -Y."""
    n, c, e = p.nozzle, p.clearance, p.engagement
    skirt, depth, tail = 3 * n, e + c, max(2 * p.layer, n)
    width, xs = _spots(p, -lay.rail + 1, lay.rail - 1)
    half = width / 2
    room = parting - depth - tail - (0.5 if inside else 2.0 - p.bottom)
    least = p.gasket + depth + p.layer
    length = _snap_length(p, skirt, room, max(2.0, least))
    ridge = parting - length
    # The lid turns about a line below its edge, so the tabs do not leave straight up: at first
    # they swing outward a little, and later back in.
    arm = 11 * n + c / 2
    away = lay.y1 - lay.y0 + 2 * p.side + 5 * n
    low = length + depth
    swing = max(0.0, low - arm) ** 2 if inside else arm**2 - max(0.0, arm - low) ** 2
    _snap_strain(skirt, e + max(0.0, swing / (2 * away) - c / 2), length, res)
    groove = ridge - c
    if inside:
        y = lay.y0
        sheet = [(-c - skirt, ridge - depth - tail), (-c, ridge - depth - tail), (-c, parting), (0.2, parting), (0.2, top), (-c - skirt, top)]
        wedge = [(-c - 0.3, ridge - depth - 0.3), (e, ridge), (-c - 0.3, ridge + depth + 0.3)]
        notch = [(-0.2, groove - depth - 0.2), (depth, groove), (-0.2, groove + depth + 0.2)]
        # A lip to lift the lid by
        grip = 7.0
        lip = _extrude([(p.side - 0.2, parting), (p.side + 2.5, parting), (p.side + 2.5, top), (p.side - 0.2, top)], -grip, grip)
        lids = [_shift(lip, (lay.x0 + lay.x1) / 2, y)]
        _need(p.side - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for these snaps.")
    else:
        y = lay.y0 - p.side
        sheet = [(c, ridge - depth - tail), (c + skirt, ridge - depth - tail), (c + skirt, top), (-0.2, top), (-0.2, parting), (c, parting)]
        wedge = [(c + 0.3, ridge - depth - 0.3), (-e, ridge), (c + 0.3, ridge + depth + 0.3)]
        notch = [(0.2, groove - depth - 0.2), (-depth, groove), (0.2, groove + depth + 0.2)]
        lids = []
        _need(p.side - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for these snaps.")
    cuts = [_shift(_extrude(notch, -half - n, half + n), x, y) for x in xs]
    lids += [_shift(_extrude(q, -half, half), x, y) for x in xs for q in (sheet, wedge)]
    return cuts, lids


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


def build(p):
    """Build all parts of a battery case."""
    res = BatteryResult()
    lay = Layout(p, res)
    res.layout, res.plates = lay, lay.plates
    _need(p.closure in CLOSURES, "Unknown closure.")
    n, c = p.nozzle, p.clearance
    gasket, side = p.gasket, p.side
    if p.closure in SLIDING and gasket > 0:
        gasket = 0.0
        res.warnings.append("A sliding lid would drag the gasket along, so there is none.")
    if p.closure == HINGE_IN:
        # The tabs hang between the front wall and a low wall that keeps the batteries off them.
        lay.guard = 3 * n + 2 * c + p.engagement + 0.2
        lay.y0 -= lay.guard + 2 * n
    head = _head(p) if p.closure in SCREWED else None

    split = max(lay.rim, lay.divider + lay.lift)
    parting = split + gasket
    ceiling = max(lay.ceiling, parting)
    if head and p.closure != SLIDE_SCREW:
        ceiling = max(ceiling, parting + head.lid - p.top)
    if p.closure in SLIDING:
        split = parting = ceiling

    q = Params(
        total_height=ceiling, split_height=split, nozzle=n, layer=p.layer, side=side, bottom=p.bottom,
        top=p.top, gasket=gasket, clearance=c, engagement=p.engagement, tab_width=p.tab_width,
        tab_spacing=p.tab_spacing, hooks=True, latch_count=p.latch_count, flat_latch=p.flat_latch,
        screw_diameter=p.screw, screw_length=p.latch_screw_length, nut_clearance=p.nut_clearance,
        teardrop=True, hinge_angle=90.0,
    )
    if p.closure == HINGE_LATCH:
        ceiling, q.latch_drop = _latch_level(p, q, parting, ceiling, res)
        q.total_height = ceiling
    top = ceiling + p.top

    inner = _rectangle(lay.x0, lay.x1, lay.y0, lay.y1)
    cavity = inner.prism(0, 0, top + 1)
    solid, marks = _insides(p, lay, split, res)
    if lay.guard:
        solid = solid.fuse(
            _block(-lay.rail - 0.1, lay.rail + 0.1, lay.y0 + lay.guard, lay.y0 + lay.guard + 2 * n, -0.2, min(max(lay.divider, 2.0) + lay.lift, split))
        )
    # The lid is hollow only above the batteries: over the contacts it is solid, to keep them down.
    dome = None
    if ceiling > parting + 0.05:
        dome = _block(-lay.rail, lay.rail, lay.y0, lay.y1, parting - 1, ceiling)
    x_outer = lay.x0 - side
    res.lid_motion = App.Placement()

    if p.closure in SLIDING:
        base, lid, x_outer = _sliding(p, lay, head, split, cavity, res)
        top = lid.BoundBox.ZMax
    elif p.closure == COVER:
        base, lid = _cover(p, lay, inner, cavity, dome, split, parting, top, res)
        x_outer = lay.x0 - side - c - max(3 * n, 1.2)
    elif p.closure in (SCREWS, HINGE_SCREW):
        R = head.radius
        zone = 2 * R
        # Wide enough for two screws beside the wire hole
        wide = max(-lay.y0 + side, p.wire_hole / 2 + 0.8 + zone, zone + n)
        high = max(lay.y1 + side, p.wire_hole / 2 + 0.8 + zone, zone + n)
        shell = _rectangle(lay.x0 - zone, lay.x1 + zone, -wide + side, high - side)
        x_outer = lay.x0 - zone - side
        base = shell.prism(side, -p.bottom, split)
        lid = shell.prism(side, parting, top)
        if gasket > 0:
            # The ends stop the lid, so that the screws cannot squeeze the gasket too far.
            stop = shell.prism(side, split - 1, parting)
            middle = _block(lay.x0 - side - 0.3, lay.x1 + side + 0.3, -wide - 1, high + 1, split - 2, parting + 1)
            base = base.fuse(stop.cut(middle).Solids)
        xs = (x_outer + R, lay.x1 + zone + side - R)
        rows = (-wide + R, high - R) if p.closure == SCREWS else (-wide + R,)
        base_cuts, lid_cuts = _screw_cuts(p, head, [(x, y) for x in xs for y in rows], parting, top, res)
        base = base.cut([cavity] + base_cuts)
        if dome:
            lid_cuts.append(dome)
        if p.closure == HINGE_SCREW:
            hooks, _normal, _s = _place_hooks(shell, q)
            ledges, hangers = _hook_shapes(q, hooks)
            base = base.fuse(ledges).cut([_block(-500, 500, -500, 500, -p.bottom - 60, -p.bottom)] + base_cuts)
            lid = lid.fuse(hangers).cut(_block(-500, 500, -500, 500, top, top + 60))
            _hinge_motion(q, res, hooks)
        lid = lid.cut(lid_cuts)
    else:
        outer = inner.prism(side, -p.bottom, split)
        lid_outer = inner.prism(side, parting, top)
        hollow = dome or _block(0, 1, 0, 1, top + 5, top + 6)
        if p.closure == HINGE_LATCH:
            base, lid = _hooks_and_latches(inner, q, res, outer, cavity, lid_outer, hollow)
        else:
            hooks, _normal, _s = _place_hooks(inner, q)
            ledges, hangers = _hook_shapes(q, hooks)
            cuts, tabs = _front_snaps(p, lay, p.closure == HINGE_IN, parting, top, res)
            below = _block(-500, 500, -500, 500, -p.bottom - 60, -p.bottom)
            above = _block(-500, 500, -500, 500, top, top + 60)
            base = outer.fuse(ledges).cut([cavity, below] + cuts)
            lid = lid_outer.fuse(hangers).cut([hollow, above]).fuse(tabs)
            _hinge_motion(q, res, hooks)

    base = base.fuse(solid).cut(marks) if marks else base.fuse(solid)
    if p.wire_hole > 0:
        base = base.cut(_wire_exit(p, lay, x_outer))
    # An unused gasket still needs a valid shape, because a Body cannot be empty.
    res.gasket, retainer = _gasket(inner, q, res, gasket or 4 * p.layer)
    if gasket > 0 and retainer:
        base = base.fuse(retainer)
    if res.clip is None:
        res.clip = Part.makeBox(1, 1, 1)
        res.clip_placements = [App.Placement()]
    res.base = _finish(base, "base")
    res.lid = _finish(lid, "lid")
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


def _sliding(p, lay, head, split, cavity, res):
    """A lid that slides along X in 45 degree grooves; it leaves at the end without wires."""
    n, c, e = p.nozzle, p.clearance, p.engagement
    gap = c * math.sqrt(2)  # sideways, for the clearance across the sloping faces
    thick = max(p.top, head.lid if head else 0)
    rail = min(thick, max(1.2, 3 * n))
    side = max(p.side, rail + gap + 2 * n)
    zone = 2 * head.radius if head else 0.0
    top = split + thick
    shell = _rectangle(lay.x0, lay.x1 + zone, lay.y0, lay.y1)
    x_end = lay.x1 + zone + side
    outer = shell.prism(side, -p.bottom, top)
    b = lay.half

    def slab(g, above):
        across = _x_prism(
            [(-b - rail - g, split), (b + rail + g, split), (b + g, split + rail), (b + g, top + above), (-b - g, top + above), (-b - g, split + rail)]
            if thick > rail + 1e-6 or above
            else [(-b - rail - g, split), (b + rail + g, split), (b + g, top), (-b - g, top)],
            lay.x0 - side - 1,
            x_end + 1,
        )
        a = lay.x0
        profile = [(a - rail - g, split), (x_end + 2, split), (x_end + 2, top + above), (a - g, top + above)]
        if thick > rail + 1e-6 or above:
            profile.append((a - g, split + rail))
        return across.common(_y_prism(profile, -b - side - 1, b + side + 1))

    base = outer.cut([cavity, slab(gap, 1.0)])
    lid = slab(0.0, 0.0).common(outer)
    res.lid_motion = App.Placement(V(), App.Rotation(V(0, 1, 0), 90))
    grip = x_end - side - 6
    if head:
        base_cuts, lid_cuts = _screw_cuts(p, head, [(x_end - head.radius, 0.0)], split, top, res)
        base, lid = base.cut(base_cuts), lid.cut(lid_cuts)
        grip -= zone
    else:
        # A tongue between two slits lifts over the end wall; its ridge drops into a groove.
        depth, slot = e + c, 2 * n
        x = lay.x1 + side / 2
        width = min(12.0, 1.2 * b)
        length = _snap_length(p, thick, 0.5 * (x_end - lay.x0))
        _snap_strain(thick, e, length, res)
        root = x - length
        lid = lid.cut(
            [_block(root, x_end + 1, y, y + slot, split - 1, top + 1) for y in (-width / 2 - slot, width / 2)]
        ).fuse(_y_prism([(x - e - 0.2, split + 0.2), (x, split - e), (x + e + 0.2, split + 0.2)], -width / 2, width / 2))
        half = depth + 0.2
        base = base.cut(_y_prism([(x - half, split + 0.2), (x, split - depth), (x + half, split + 0.2)], -width / 2 - slot, width / 2 + slot))
        grip = root - 4
    ridge = min(0.5, thick / 3)
    lid = lid.cut(
        [
            _y_prism([(x - ridge - 0.1, top + 0.1), (x, top - ridge), (x + ridge + 0.1, top + 0.1)], -0.6 * b, 0.6 * b)
            for x in (grip, grip - 2.0, grip - 4.0)
        ]
    )
    return base, lid, lay.x0 - side


def _cover(p, lay, inner, cavity, dome, split, parting, top, res):
    """A lid over the whole box, down to a flange, with snaps in its long sides."""
    n, c, e, w = p.nozzle, p.clearance, p.engagement, p.side
    wall = max(3 * n, 1.2)
    flange = max(1.0, 3 * p.layer)
    depth, tail, slot = e + c, max(2 * p.layer, n), 2 * n
    _need(w - depth >= n, f"Side wall thickness must be at least {_up(depth + n):.2f} mm for these snaps.")
    ridge = flange + tail + depth
    length = _snap_length(p, wall, parting - 1.0 - ridge)
    _snap_strain(wall, e, length, res)
    base = inner.prism(w + c + wall, -p.bottom, flange).fuse(inner.prism(w, -p.bottom, split))
    lid = inner.prism(w + c + wall, flange, top).cut(inner.prism(w + c, flange - 1, parting))
    if dome:
        lid = lid.cut(dome)
    width, xs = _spots(p, lay.x0, lay.x1)
    half = width / 2
    groove = ridge - min(c, 0.1)
    notches, slots, ridges = [], [], []
    for turn in (0, 180):
        for x in xs:
            def put(shape):
                s = _shift(shape, x, lay.y0 - w)
                if turn:
                    s.rotate(V(), V(0, 0, 1), 180)
                return s

            notches.append(put(_extrude([(0.2, groove - depth - 0.2), (-depth, groove), (0.2, groove + depth + 0.2)], -half - slot / 2, half + slot / 2)))
            ridges.append(put(_extrude([(c + 0.3, ridge - depth - 0.3), (-e, ridge), (c + 0.3, ridge + depth + 0.3)], -half, half)))
            slots += [
                put(_extrude([(-0.01, flange - 1), (c + wall + 1, flange - 1), (c + wall + 1, ridge + length), (-0.01, ridge + length)], a, a + slot))
                for a in (-half - slot, half)
            ]
    lid = lid.cut(slots).fuse(ridges)
    if p.wire_hole > 0:
        r = p.wire_hole / 2 + 0.5
        lid = lid.cut(_block(lay.x0 - w - c - wall - 1, lay.x0 - w, -r, r, flange - 1, p.wire_hole + 0.9))
    return base.cut([cavity] + notches), lid
