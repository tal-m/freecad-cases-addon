# SPDX-License-Identifier: MIT
"""Pure geometry for a case around a circuit board with a battery tray above it.

From the bottom up: the floor of the base, the board, loose spacers, the tray with the batteries,
and the lid.  One screw per mounting hole clamps them, along one of the ROUTES.  With the routes in
IN_ONE, board and tray are one unit, which stands on ribs in the base and is held down by spring
fingers on the tray or by screws at the walls.  With the others, the board stands on posts in the
base, and the same screws hold everything in the case.

The frame is that of the board's outline, with z = 0 on the floor inside the base.
"""

import copy
import math
from collections import Counter
from dataclasses import dataclass, field, replace

import numpy as np

import FreeCAD as App
import Part

from . import battery, geometry
from .battery import _block, _need, _nut, _prism, _table, _up
from .geometry import CaseError, Result, _finish

V = App.Vector
SCREWS = (2.0, 2.5, 3.0, 4.0, 5.0)
LENGTHS = (4, 5, 6, 8, 10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60)  # that are easy to buy
UNIT = "From the board into the tray"
POSTS = "From the tray into the case"
THROUGH = "From below the case into the tray"
NUT_BELOW = "From the tray, nut under the board"
ROUTES = [UNIT, POSTS, THROUGH, NUT_BELOW]
IN_ONE = (UNIT, NUT_BELOW)
ROOF = 1.2  # least plastic between the board and a nut or screw head in a post below it
STEP = 0.25  # of the search for the tray's place
SIDES = {"Left": V(-1, 0, 0), "Right": V(1, 0, 0), "Front": V(0, -1, 0), "Back": V(0, 1, 0)}


@dataclass
class Hole:
    name: str
    x: float
    y: float
    diameter: float


@dataclass
class BoardParams:
    cells: battery.BatteryParams  # the tray is a battery case without lid
    shell: geometry.Params  # base and lid; the heights are filled in here
    thickness: float = 1.6  # of the board
    below: float = 8.0  # from the board to the floor
    above: float = 13.0  # from the board to the tray
    floor: float = 1.2  # of the tray
    route: str = UNIT  # of the board's screws
    nuts: bool = False  # instead of heat-set inserts
    holder: float = 0.0  # diameter of screws that hold the unit in the case; zero for snaps
    insert_hole: float = 0.0  # zero for the usual ones for the screw
    insert_length: float = 0.0
    screw_length: float = 0.0  # zero to choose one
    spacer: float = 0.0  # outside diameter, zero to choose one
    split: float = 0.0  # height of the base's rim above the floor, zero to choose one
    length_total: float = 0.0  # smallest outside dimensions, without hinges and the like
    width_total: float = 0.0
    rotation: int = None  # of the tray, in degrees; None to choose rotation and position
    x: float = 0.0  # the tray's centre from the board's, if the rotation is given
    y: float = 0.0


@dataclass
class BoardResult(Result):
    tray: Part.Shape = None
    spacers: Part.Shape = None
    contents: Part.Shape = None  # board, screws, batteries and contacts, to look at
    contacts: str = ""
    size: tuple = ()
    rotation: int = 0
    offset: tuple = (0.0, 0.0)
    raised: float = 0.0  # by how much the batteries are, to make room for nuts or inserts
    inside: tuple = ()  # x0, x1, y0, y1 of the hollow
    fixings: list = field(default_factory=list)
    levels: dict = field(default_factory=dict)
    fingers: list = field(default_factory=list)  # (side, position along it, width)
    ribs: list = field(default_factory=list)
    holders: list = field(default_factory=list)
    turn: object = None  # from the batteries' frame
    layout: object = None
    cells: battery.BatteryParams = None  # as used
    shell: geometry.Params = None  # as used
    ring: object = None  # the hollow's outline: front, right, back, left
    faces: dict = field(default_factory=dict)  # {name: (placement, [(line's name, geometry)])}


class _Screw:
    """An upright screw that holds the tray, and what the tray has for it: a head, nut or insert.

    Heights are from the tray's underside, but those called ..._at are from the floor of the case."""

    def __init__(self, hole, d, p):
        self.hole, self.d = hole, d
        self.head, self.head_height = _table(battery.SOCKET, d)
        self.bore = d / 2 + p.shell.clearance + 0.05
        self.seat = max(p.floor, 1.2, 3 * p.shell.layer)  # floor below the head, nut or insert
        hole_d, length = battery.insert_defaults(d)
        self.insert_hole, self.insert_length = p.insert_hole or hole_d, p.insert_length or length
        flats, self.nut = _nut(d)
        self.nut_across = flats / 2 + p.shell.nut_clearance
        self.nut_pocket = 2 * self.nut_across / math.sqrt(3)
        self.around_insert = self.insert_hole / 2 + max(1.6, 2 * p.shell.nozzle)  # radius of a post

    def _in_tray(self, held, p):
        """held: "screw head", "nut" or "insert" """
        n = p.shell.nozzle
        self.held = held
        if held == "screw head":
            self.across, self.pocket = self.head / 2, self.head / 2 + 0.2
            self.boss, self.collar = self.pocket + 2 * n, self.seat
            self.top = self.reach = self.seat + self.head_height
        elif held == "nut":
            self.across, self.pocket = self.nut_across, self.nut_pocket
            self.boss = self.pocket + 2 * n
            self.top = self.collar = self.seat + self.nut + 0.2
            self.least = self.seat + self.nut + 0.5  # where the screw must end at least
        else:
            _need(self.insert_hole > self.d, "The insert hole must be wider than the screw.")
            self.across = self.pocket = self.insert_hole / 2
            self.boss = self.around_insert
            self.top = self.collar = self.seat + self.insert_length
            self.least = self.seat + 0.75 * self.insert_length
        self.room = self.pocket + 2 * n  # radius that has to stay clear of the batteries

    def _choose_length(self, wanted, shortest, longest=math.inf):
        self.shortest = shortest
        common = [v for v in LENGTHS if shortest - 1e-6 <= v <= longest + 1e-6]
        self.length = wanted or (common[0] if common else math.ceil(shortest) if longest == math.inf else _up(shortest))
        self.odd = not wanted and not common  # no such screw to buy

    def insert_part(self):
        return f"heat-set insert{{s}} M{self.d:g} x {self.insert_length:g} mm"


class Fixing(_Screw):
    """The screw at a mounting hole of the board."""

    def __init__(self, hole, p):
        fits = [d for d in SCREWS if d <= hole.diameter + 1e-6]
        _need(fits, f"The mounting hole at {_at(hole)} is {hole.diameter:.2f} mm wide; the smallest screw is M2.")
        super().__init__(hole, fits[-1], p)
        n, d = p.shell.nozzle, self.d
        self.down = p.route in (POSTS, NUT_BELOW)
        self._in_tray("screw head" if self.down else "nut" if p.nuts else "insert", p)
        self.part = f"nut{{s}} M{d:g}" if p.nuts or p.route == NUT_BELOW else self.insert_part()
        self.inner = d / 2 + 0.2
        self.outer = max(p.spacer or max(self.head, d + 0.4 + 2 * max(1.2, 3 * n)), d + 0.4 + 2 * n) / 2
        self.post = 0.0  # radius of the post in the base
        self.beneath = 0.0  # what sticks out below the board
        self.longest = math.inf
        under = p.below + p.thickness + p.above
        if p.route == UNIT:
            self.head_at, self.beneath = p.below, self.head_height
            self._choose_length(p.screw_length, under - p.below + self.least)
        elif p.route == NUT_BELOW:
            self.head_at = under + self.seat
            shortest = self.head_at - p.below + self.nut + 0.5
            self._choose_length(p.screw_length, shortest, max(shortest, self.head_at - 0.3))
            self.beneath = max(self.nut, self.length - self.head_at + p.below)
        elif p.route == THROUGH:
            self._from_below(p, under)
        else:
            self._into_post(p, under)
        end = self.head_at + self.length * (-1 if self.down else 1)
        self.tip_at = end
        if not self.down:
            self.tip = end - under
            self.reach = self.tip + 0.2

    def _from_below(self, p, under):
        """Its head is sunk into the bottom as deep as the length of the screw asks for."""
        lowest = -p.shell.bottom + self.head_height + 0.2
        highest = p.below - ROOF
        _need(lowest <= highest + 1e-6, f"Board to bottom must be at least {_up(lowest + ROOF):.1f} mm for the M{self.d:g} screw heads in the bottom.")
        self.post = self.head / 2 + 0.2 + 2 * p.shell.nozzle
        ideal = under + self.least
        self._choose_length(p.screw_length, ideal - highest)
        self.head_at = max(lowest, min(highest, ideal - self.length))

    def _into_post(self, p, under):
        """It ends in an insert in the top of the post, or in a nut put into the bottom of the case."""
        self.head_at = under + self.seat
        if p.nuts:
            self.post = self.nut_pocket + 2 * p.shell.nozzle
            lowest, highest = -p.shell.bottom, p.below - ROOF - self.nut - 0.5
            missing = lowest - highest
        else:
            _need(self.insert_hole > self.d, "The insert hole must be wider than the screw.")
            self.post = self.around_insert
            self.blind = -p.shell.bottom + max(0.8, 2 * p.shell.layer)  # the hole must not go lower
            lowest, highest = self.blind + 0.5, p.below - 0.75 * self.insert_length
            missing = max(lowest - highest, self.blind + self.insert_length + 0.5 - p.below)
        _need(missing <= 1e-6, f"Board to bottom must be at least {_up(p.below + missing):.1f} mm for the {'nuts' if p.nuts else 'inserts'} below the board.")
        self.longest = self.head_at - lowest
        self._choose_length(p.screw_length, self.head_at - highest, self.longest)
        _need(self.length <= self.longest + 1e-6, f"The board's screws can be at most {math.floor(10 * self.longest + 1e-6) / 10:.1f} mm long for this case.")
        if p.nuts:
            self.nut_at = min(self.head_at - self.length + self.nut + 0.5, p.below - ROOF)


class Holder(_Screw):
    """A screw beside the board that holds the tray in the case, in a post at the wall."""

    def __init__(self, p):
        super().__init__(None, p.holder, p)
        _need(self.d >= 2, "The smallest holding screw is M2.")
        self._in_tray("screw head", p)
        self.part = self.insert_part()
        self.off = self.pocket + 0.1  # of its axis from the wall
        self.half = self.around_insert  # of the post's width
        self._choose_length(0, self.seat + 0.75 * self.insert_length)
        self.deep = max(self.insert_length + 1, self.length - self.seat + 0.5)
        self.head_at = p.below + p.thickness + p.above + self.seat
        self.down = True

    def at(self, side, s, inside):
        q = copy.copy(self)
        q.side, q.s = side, s
        spot = _Wall(side, inside).point(s, self.off, 0)
        q.hole = Hole(f"{side}Holder", spot.x, spot.y, self.d)
        return q


def _at(hole):
    return f"({hole.x:.1f}, {hole.y:.1f})"


# --------------------------------------------------------------------------
# Where the tray goes
# --------------------------------------------------------------------------


class _Sizes:
    """Dimensions that the ribs and spring fingers need at the edge of the case."""

    def __init__(self, p):
        n, c, e = p.shell.nozzle, p.shell.clearance, p.shell.engagement
        self.clear = c
        self.rib = max(1.6, 4 * n)  # how far the ribs stand out from the wall
        self.thick = max(1.2, 3 * n)  # of a finger
        self.inset = e + 0.1  # of a finger, so that it and the floor pass the ridge
        self.zone = c + self.inset + self.thick + e + 0.1  # from the wall to where a finger may bend
        self.height = math.sqrt(1.5 * self.thick * e / geometry.TARGET_STRAIN)  # of its tooth above the floor
        self.strain = 1.5 * self.thick * e / self.height**2
        self.beside = self.rib  # from the wall to where the board may start
        self.holder = Holder(p) if p.holder else None
        if p.route not in IN_ONE:
            self.zone, self.beside = c, 0.0
        elif self.holder:
            self.zone = self.holder.off + self.holder.pocket + 0.1
            self.beside = max(self.rib, self.holder.off + self.holder.half)


def _needed(p, lay, fixings, x, y):
    """How far to raise the batteries for a nut or insert at each (x, y) in the tray's frame.

    x and y have one row per fixing.  Infinite where a contact is in the way."""
    R = p.cells.diameter / 2 + 0.1
    total = np.zeros(x.shape)
    for i, f in enumerate(fixings):
        X, Y = np.abs(x[i]), y[i]
        need = np.zeros(X.shape)
        for r, high in ((f.room, f.top), (p.shell.nozzle + f.d / 2, f.reach)):
            for at in lay.ys:
                aside = np.maximum(0.0, np.abs(Y - at) - r)
                under = (aside < R) & (X < lay.back + r)
                low = lay.axis - np.sqrt(np.maximum(0.0, R * R - aside**2)) - 0.1
                need = np.where(under, np.maximum(need, high - low - p.floor), need)
        # The contacts, their slots and the wall behind them are above, so nothing gets in there.
        ends = (X > lay.rail - f.room) & (X < lay.back + p.cells.side + f.room)
        need = np.where(ends & (np.abs(Y) < lay.y1 + p.cells.side + f.room), np.inf, need)
        if p.cells.tab_length > 0:
            # A spacer must not touch a solder tab, or the recess for it in a raised floor.
            for q in lay.plates:
                if q.terminal:
                    dx = np.maximum(0.0, np.abs(x[i] - q.end * (lay.front + lay.back) / 2) - (lay.back - lay.front) / 2)
                    dy = np.maximum(0.0, np.abs(Y - lay.ys[q.cells[0]]) - p.cells.tab / 2)
                    grow = np.where(np.isfinite(need), need, 0.0)
                    near = np.hypot(dx, dy) < np.maximum(f.outer + 0.5, f.room + 0.5 + grow)
                    need = np.where(near, np.inf, need)
        total[i] = need
    return total


@dataclass
class _Place:
    rotation: int
    pair: str  # the walls with ribs and fingers: "x" for left and right, "y" for front and back
    wide: float
    high: float
    x: float = 0.0
    y: float = 0.0
    needed: float = math.inf
    culprit: object = None


def _options(p, z, lay, board, extra=(0.0, 0.0)):
    """Every rotation, and pair of walls for the fingers, each with the smallest hollow for it."""
    long, short = 2 * (lay.back + p.cells.side), 2 * (lay.y1 + p.cells.side)
    found = []
    for rotation in (0, 90, 180, 270) if p.rotation is None else (p.rotation,):
        tray = (long, short) if rotation % 180 == 0 else (short, long)
        for pair in "xy" if p.route in IN_ONE else "x":
            least = []
            for k, axis in enumerate("xy"):
                rib, zone = (z.beside, z.zone) if axis == pair else (0.0, z.clear)
                wanted = (p.length_total, p.width_total)[k] - 2 * p.shell.side
                least.append((board[k] + 2 * rib, tray[k] + 2 * zone, wanted))
            size = [max(v) + g for v, g in zip(least, extra)]
            slack = [max(0.0, s - (a + b) / 2) for s, (a, b, _w) in zip(size, least)]
            place = _Place(rotation, pair, *size)
            place.slack = slack  # how far the tray's centre can be from the board's
            place.margins = [(a, b) for a, b, _w in least]
            found.append(place)
    return found


def _settle(p, lay, place, fixings, centre, step=STEP):
    """Find the tray's best position for this rotation and size."""
    if p.rotation is None:
        xs, ys = (np.linspace(-s, s, 2 * math.ceil(s / step) + 1) for s in place.slack)
    else:
        xs, ys = ([max(-s, min(s, v))] for s, v in zip(place.slack, (p.x, p.y)))
    dx, dy = (a.ravel() for a in np.meshgrid(xs, ys, indexing="ij"))
    a = math.radians(place.rotation)
    u = np.array([[f.hole.x - centre[0]] for f in fixings]) - dx
    v = np.array([[f.hole.y - centre[1]] for f in fixings]) - dy
    each = _needed(p, lay, fixings, u * math.cos(a) + v * math.sin(a), v * math.cos(a) - u * math.sin(a))
    need = each.max(axis=0)
    layer = p.shell.layer
    steps = np.where(np.isfinite(need), np.ceil(np.maximum(0, need / layer - 1e-6)), np.inf)
    # The lowest, and then the one nearest to the middle
    best = np.lexsort((np.round(dy, 6), np.round(dx, 6), np.round(np.hypot(dx, dy), 4), steps))[0]
    place.x, place.y = float(dx[best]), float(dy[best])
    place.needed = round(abs(float(steps[best])) * layer, 6) if np.isfinite(steps[best]) else math.inf
    place.culprit = fixings[int(each[:, best].argmax())]
    # The hollow, as central around the board as the tray allows
    spans = []
    for k, size in enumerate((place.wide, place.high)):
        at, slack = centre[k] + (place.x, place.y)[k], (size - place.margins[k][1]) / 2
        middle = max(at - slack, min(at + slack, centre[k]))
        spans += [middle - size / 2, middle + size / 2]
    place.inside = tuple(spans)
    return place


def _choose(p, z, lay, fixings, board, centre, res):
    """The smallest footprint; for that the lowest batteries; for that the most central tray.

    Returns the place, its ribs and its fingers."""
    area = lambda q: round(q.wide * q.high, 1)
    central = lambda q: (q.needed, round(math.hypot(q.x, q.y), 3), q.rotation, q.pair)
    options = _options(p, z, lay, board)
    smallest = min(map(area, options))
    problem = None

    def first(places):
        nonlocal problem
        for q in sorted(places, key=central):
            if not math.isfinite(q.needed):
                problem = problem or f"The mounting hole at {_at(q.culprit.hole)} is under the battery contacts"
                continue
            try:
                return (q, *_edges(p, z, q, fixings))
            except CaseError as exc:
                problem = problem or str(exc)
        return None

    for size in sorted({area(q) for q in options}):
        if size > 1.05 * smallest:
            break  # growing a little in one direction may be better
        found = first([_settle(p, lay, q, fixings, centre) for q in options if area(q) == size])
        if found:
            return found
    reason = problem.rstrip(".")
    if p.rotation is not None:
        raise CaseError(reason + ", with this position of the tray.")
    grown = [q for a in range(0, 41, 2) for b in range(0, 41, 2) if a + b <= 40 for q in _options(p, z, lay, board, (a, b))]
    for q in sorted(grown, key=lambda q: (area(q), q.rotation, q.pair)):
        if math.isfinite(_settle(p, lay, q, fixings, centre, 1.0).needed):
            found = first([_settle(p, lay, q, fixings, centre)])
            if found:
                percent = 100 * (area(q) / smallest - 1)
                if percent > 0.5:
                    res.warnings.append(f"The case is {percent:.0f}% larger than the board and batteries need. Otherwise: {reason[0].lower() + reason[1:]}.")
                return found
    raise CaseError(reason + ", wherever the tray goes.")


def _edges(p, z, place, fixings):
    """(ribs, fingers or holding screws), both as (side, middle, width along the wall)"""
    ribs, fingers = [], []
    if p.route not in IN_ONE:
        return ribs, fingers
    widths = [2 * z.holder.half] if z.holder else (min(p.shell.tab_width, 12.0), 8.0, 6.0, 5.0)
    across = max(z.zone, z.beside)
    for side in ("Left", "Right") if place.pair == "x" else ("Front", "Back"):
        wall = _Wall(side, place.inside)
        spots = [(f, *wall.spot(f.hole.x, f.hole.y)) for f in fixings]
        beside = [(s - f.outer - 0.5, s + f.outer + 0.5) for f, s, off in spots if off < z.rib + f.outer + 0.3]
        taken = []
        for flip in (False, True):  # a rib near each end
            for size in (8.0, 6.0, 4.0, 3.0):
                starts = [k for k in np.arange(0, wall.length / 2 - size - 1, 0.5) if all(b <= k or a >= k + size for a, b in _flipped(beside, wall.length, flip))]
                if starts:
                    a = float(starts[0])
                    a = wall.length - a - size if flip else a
                    ribs.append((side, a + size / 2, size))
                    taken.append((a - 1, a + size + 1))
                    break
            else:
                raise CaseError(f"There is no room for a rib under the tray at the {side.lower()} wall.")
        taken += [(s - f.boss - 0.5, s + f.boss + 0.5) for f, s, off in spots if off < across + f.boss]
        for width in widths:
            found = _free(wall.length, taken, width, 2 if wall.length > 40 and not z.holder else 1)
            if found:
                break
        else:
            raise CaseError(f"There is no room for a {'holding screw' if z.holder else 'snap'} of the tray at the {side.lower()} wall.")
        fingers += [(side, s, width) for s in found]
    return ribs, fingers


def _flipped(ranges, length, flip):
    return [(length - b, length - a) for a, b in ranges] if flip else ranges


def _free(length, taken, width, count):
    """Up to count places of this width along 0..length, spread out, that avoid the taken ranges."""
    steps = np.arange(width / 2, length - width / 2 + 1e-6, 0.25)
    good = [s for s in steps if all(s + width / 2 <= a or s - width / 2 >= b for a, b in taken)]
    if not good:
        return []
    if count == 1:
        return [float(min(good, key=lambda s: abs(s - length / 2)))]
    first = min(good, key=lambda s: abs(s - 0.27 * length))
    others = [s for s in good if abs(s - first) >= width + 2]
    if not others:
        return _free(length, taken, width, 1)
    return sorted(map(float, (first, min(others, key=lambda s: abs(s - (length - first))))))


# --------------------------------------------------------------------------
# Building
# --------------------------------------------------------------------------


class _Wall:
    """Coordinates along an inside wall: along it, inward from it, and up."""

    def __init__(self, side, inside):
        x0, x1, y0, y1 = inside
        self.side, out = side, SIDES[side]
        self.length = y1 - y0 if out.x else x1 - x0
        corner = V(x1 if out.x > 0 else x0, y1 if out.y > 0 else y0)
        along = V(0, 1, 0) if out.x else V(1, 0, 0)
        self.point = lambda s, o, z: corner + along * s - out * o + V(0, 0, z)
        self.along = along

    def prism(self, profile, s0, s1):
        """From (inward, z) points."""
        return _prism([self.point(s0, o, z) for o, z in profile], self.along * (s1 - s0))

    def spot(self, x, y):
        """(position along the wall, distance from it)"""
        d = V(x, y) - self.point(0, 0, 0)
        return d.dot(self.along), abs(d.dot(SIDES[self.side]))


def _check(p):
    for name, value in (
        ("Board thickness", p.thickness),
        ("Board to bottom", p.below),
        ("Board to tray", p.above),
        ("Side wall thickness", p.shell.side),
    ):
        _need(value > 0, f"{name} must be positive.")
    for name, value in (
        ("Insert hole", p.insert_hole), ("Insert length", p.insert_length), ("Screw length", p.screw_length),
        ("Spacer diameter", p.spacer), ("Split height", p.split), ("Case length", p.length_total),
        ("Case width", p.width_total), ("Holding screw diameter", p.holder), ("Nut clearance", p.shell.nut_clearance),
    ):
        _need(value >= 0, f"{name} cannot be negative.")
    _need(p.floor >= 2 * p.shell.layer - 1e-6, "Tray thickness must be at least two layers.")


def build(outline, holes, p, named=()):
    """Build all parts.  outline: the board's edge in the XY plane, with the free space beside it.
    named: [(name, edge)] of it, for the lines to refer to."""
    res = BoardResult()
    _check(p)
    _need(holes, "The board sketch needs a circle for each mounting hole.")
    if len(holes) < 3:
        res.warnings.append(f"The board has only {len(holes)} mounting hole{'s' if len(holes) > 1 else ''}, so it may tilt.")
    shell, n, c, e = p.shell, p.shell.nozzle, p.shell.clearance, p.shell.engagement
    cells = replace(
        p.cells, closure=battery.OPEN, side=max(1.2, 3 * n), bottom=p.floor, floor=p.floor, channels=False,
        nozzle=n, layer=shell.layer, clearance=c, engagement=e, height_total=0.0, length_total=0.0, width_total=0.0,
    )
    p = replace(p, cells=cells)
    res.cells = cells
    lay = battery.Layout(cells, Result())  # its notes come with the tray below
    fixings = [Fixing(h, p) for h in holes]
    z = _Sizes(p)
    box = outline.BoundBox
    board, centre = (box.XLength, box.YLength), (box.Center.x, box.Center.y)
    place, res.ribs, held = _choose(p, z, lay, fixings, board, centre, res)
    if z.holder:
        res.holders = [z.holder.at(side, s, place.inside) for side, s, _width in held]
    else:
        res.fingers = held
    if p.rotation is not None:
        for name, wanted, got in (("X", p.x, place.x), ("Y", p.y, place.y)):
            if abs(wanted - got) > 1e-6:
                res.warnings.append(f"Tray {name} is limited to {got:.2f} mm, or the tray would not fit; a larger case gives more room.")
    raised = place.needed
    at = (centre[0] + place.x, centre[1] + place.y)
    inside = x0, x1, y0, y1 = place.inside
    res.rotation, res.offset, res.raised, res.inside = place.rotation, (place.x, place.y), raised, inside

    # Heights
    under = p.below + p.thickness + p.above  # the tray's underside
    bottom = p.floor + raised
    tooth = under + p.floor + z.height
    ridge = tooth + 0.3 + e + 0.1
    least = ridge + c + e + 0.2 if res.fingers else under + p.floor + 0.2
    levels = battery._levels(cells, lay, None, 0.0)
    walls = under + bottom + levels.top
    split = max(least, under + bottom + lay.axis)
    if shell.hooks and shell.slots:
        split = max(split, walls + 0.2)  # as it opens, the lid's back tips inward
    if p.split:
        if p.split < least - 1e-6:
            res.warnings.append(f"Split height cannot be {p.split:g} mm; {_up(least):.2f} mm is the least with these parameters.")
        split = max(least, p.split)
    parting = split + shell.gasket
    total = max(under + bottom + lay.ceiling, walls + 0.2, parting + 6 * n + c - shell.top + 0.1, parting + 0.5)
    if shell.hooks and not shell.spring:  # hung lower than the lid's edge if that is far up
        flat = replace(shell, split_height=split, total_height=total)
        total, drop = battery._latch_level(flat, flat, parting, total, None)
        shell = replace(shell, latch_drop=drop)
    elif shell.clips:
        total = max(total, parting + 2 * n - geometry._clip_sizes(shell, shell.tab_width)["bottom"] - shell.top + 0.01)
    res.levels = dict(board=p.below, tray=under, floor=under + bottom, plate=under + p.floor, split=split, parting=parting, total=total)

    # Base and lid
    corners = [V(x0, y0), V(x1, y0), V(x1, y1), V(x0, y1)]
    res.shell = shell = replace(shell, total_height=total, split_height=split)
    res.ring = Part.makePolygon(corners + corners[:1])
    shells = geometry.build(res.ring, shell)
    for name in ("base", "lid", "gasket", "clip", "clip_placements", "tabs", "hooks", "lid_motion", "lid_angle", "clip_motion", "strain", "bend"):
        setattr(res, name, getattr(shells, name))
    res.warnings += shells.warnings

    ribs, ridges = [], []
    for side, s, width in res.ribs:
        ribs.append(_Wall(side, inside).prism([(-0.2, -0.2), (z.rib, -0.2), (z.rib, under), (-0.2, under)], s - width / 2 - 0.1, s + width / 2 + 0.1))
    out = c + e
    for side, s, width in res.fingers:
        ridges.append(_Wall(side, inside).prism([(-0.2, ridge - out - 0.2), (out, ridge), (-0.2, ridge + out + 0.2)], s - width / 2 + 0.3, s + width / 2 - 0.3))
    posts, cuts = _posts(p, fixings, res, under)
    res.base = _finish(_cut(_fuse(res.base, ribs + ridges + posts), cuts), "base")

    res.tray, tray = _tray(p, z, lay, fixings, res, at, bottom, under, tooth, levels)
    res.layout, res.contacts = lay, tray.contacts
    res.warnings += tray.warnings
    res.fixings = fixings
    _advise(p, lay, outline, fixings, bottom, raised, place, res)

    # Spacers, and what to look at
    spacers, shapes = [], []
    drawn = Part.Face(outline).extrude(V(0, 0, p.thickness))
    if drawn.Volume < 0:
        drawn.reverse()
    drawn.translate(V(0, 0, p.below))
    drills = []
    for f in fixings:
        spot = V(f.hole.x, f.hole.y, p.below + p.thickness)
        spacers.append(Part.makeCylinder(f.outer, p.above, spot).cut(Part.makeCylinder(f.inner, p.above, spot)))
        drills.append(Part.makeCylinder(f.hole.diameter / 2, p.thickness + 2, spot - V(0, 0, p.thickness + 1)))
        low = spot - V(0, 0, p.thickness)
        if p.route == NUT_BELOW:
            nut = _hexagon(f, 2 / math.sqrt(3) * (f.nut_across - p.shell.nut_clearance), p.below - f.nut, p.below, inside)
            shapes.append(nut.cut(Part.makeCylinder(f.d / 2, f.nut, low - V(0, 0, f.nut))))
    shapes += [_drawn(f) for f in fixings + res.holders]
    res.spacers = Part.makeCompound(spacers)
    drawn = drawn.cut(drills)
    held = tray.contents.copy()
    held.Placement = res.turn.multiply(held.Placement)
    res.contents = Part.makeCompound([drawn, *shapes, held])

    side = shell.side
    res.size = (x1 - x0 + 2 * side, y1 - y0 + 2 * side, total + shell.bottom + shell.top)
    counts = Counter((f"screw{{s}} M{f.d:g} x {f.length:g} mm") for f in fixings + res.holders) + Counter(f.part for f in fixings + res.holders)
    items = [f"{k} {text.format(s='s' if k > 1 else '')}" for text, k in counts.items()]
    if shells.hardware:
        items.append(f"for the latches {shells.hardware}")
    res.hardware = ", ".join(items)
    res.faces = _faces(outline, named, holes, p, res, inside, lay, at)
    return res


def _fuse(shape, others):
    return shape.fuse(others) if others else shape


def _cut(shape, others):
    return shape.cut(others) if others else shape


def _hexagon(f, radius, z0, z1, inside):
    """A nut or its pocket around a screw; a flat side, not a corner, faces the nearest wall."""
    x0, x1, y0, y1 = inside
    x, y = f.hole.x, f.hole.y
    first = math.pi / 6 if min(x - x0, x1 - x) < min(y - y0, y1 - y) else 0.0
    points = [V(x + radius * math.cos(t), y + radius * math.sin(t), z0) for t in (first + q * math.pi / 3 for q in range(6))]
    return _prism(points, V(0, 0, z1 - z0))


def _drawn(f):
    """A screw, to look at."""
    up = V(0, 0, -1 if f.down else 1)
    seat = V(f.hole.x, f.hole.y, f.head_at)
    return Part.makeCylinder(f.d / 2, f.length, seat, up).fuse(Part.makeCylinder(f.head / 2, f.head_height, seat, up * -1))


def _posts(p, fixings, res, under):
    """(posts to add to the base, holes to cut into them)"""
    low, layer = -p.shell.bottom, p.shell.layer
    posts, holes = [], []
    cylinder = lambda f, r, z0, z1: Part.makeCylinder(r, z1 - z0, V(f.hole.x, f.hole.y, z0))
    for f in fixings:
        if not f.post:
            continue
        posts.append(cylinder(f, f.post, low / 2, p.below))
        if p.route == POSTS and not p.nuts:
            holes.append(cylinder(f, f.insert_hole / 2, p.below - f.insert_length - 0.5, p.below + 1))
            holes.append(cylinder(f, f.bore, max(f.blind, min(f.tip_at, p.below - f.insert_length) - 0.5), p.below + 1))
            continue
        if p.route == POSTS:
            seat, pocket = f.nut_at, _hexagon(f, f.nut_pocket, low - 1, f.nut_at, res.inside)
        else:
            seat, pocket = f.head_at, cylinder(f, f.head / 2 + 0.2, low - 1, f.head_at)
        holes += [pocket, *battery._bridges(pocket, f.bore, f.hole.x, f.hole.y, seat, layer), cylinder(f, f.bore, seat, p.below + 1)]
    for f in res.holders:
        wall = _Wall(f.side, res.inside)
        front = f.off + f.half
        posts.append(wall.prism([(-0.2, low / 2), (front, low / 2), (front, under), (-0.2, under)], f.s - f.half, f.s + f.half))
        holes.append(cylinder(f, f.insert_hole / 2, under - f.insert_length - 1, under + 1))
        holes.append(cylinder(f, f.bore, under - f.deep, under + 1))
    return posts, holes


def _tray(p, z, lay, fixings, res, at, bottom, under, tooth, levels):
    """(tray, the battery case it is made from)"""
    c = p.shell.clearance
    cells = replace(p.cells, height_total=levels.top + bottom)
    made = battery.build(cells)
    cells = replace(cells, bottom=bottom)
    res.turn = App.Placement(V(at[0], at[1], under + bottom), App.Rotation(V(0, 0, 1), res.rotation))
    put = lambda shape: battery._turned(shape, res.turn)

    x0, x1, y0, y1 = res.inside
    a, b, f, k = x0 + c, x1 - c, y0 + c, y1 - c
    m = 0.6  # corners cut off, as those of the base may be a little round
    edge = [(a + m, f), (b - m, f), (b, f + m), (b, k - m), (b - m, k), (a + m, k), (a, k - m), (a, f + m)]
    plate = _prism([V(x, y, under) for x, y in edge], V(0, 0, p.floor))
    notches, fingers = [], []
    face, back = c + z.inset, c + z.inset + z.thick
    chamfer = p.shell.engagement + 0.3
    for side, s, width in res.fingers:
        wall = _Wall(side, res.inside)
        low, half = under, width / 2
        notches.append(wall.prism([(-1, low - 1), (face, low - 1), (face, low + p.floor + 1), (-1, low + p.floor + 1)], s - half - 0.4, s + half + 0.4))
        profile = [
            (face, low), (face, tooth - z.inset), (c, tooth), (c, tooth + 0.3),
            (c + chamfer, tooth + 0.3 + chamfer), (back, tooth + 0.3 + chamfer), (back, low),
        ]
        fingers.append(wall.prism(profile, s - half, s + half))
    plate = _cut(plate, notches)

    bosses, cuts = [], []
    top = under + bottom + levels.top + 1
    for i in fixings + res.holders:
        spot = V(i.hole.x, i.hole.y, under)
        if i.collar > p.floor + 1e-6:
            bosses.append(Part.makeCylinder(i.boss, i.collar, spot))
        cuts.append(Part.makeCylinder(i.bore, i.seat + 1, spot - V(0, 0, 0.5)))
        base = spot + V(0, 0, i.seat)
        if i.held == "nut":
            cuts.append(_hexagon(i, i.pocket, base.z, base.z + i.top - i.seat + 0.01, res.inside))
        else:
            cuts.append(Part.makeCylinder(i.pocket, i.top - i.seat + 0.01, base))
        # Room to put it in from above, through the walls of the tray if need be
        cuts.append(Part.makeCylinder(i.pocket + 0.2, top - under - i.top, spot + V(0, 0, i.top)))
    # The bosses give way to the batteries, contacts and edges of the tray.
    space = [Part.makeCylinder(cells.diameter / 2 + battery.ROOM / 2, 2 * lay.rail, V(-lay.rail, y, lay.axis), V(1, 0, 0)) for y in lay.ys]
    space += [_block(-lay.rail, lay.rail, y - lay.bay / 2, y + lay.bay / 2, lay.axis, lay.axis + 99) for y in lay.ys]
    space += [_block(q * lay.rail, q * lay.back, lay.y0, lay.y1, lay.seat, 99) for q in (-1, 1)]
    limits = _prism([V(x, y, under) for x, y in edge], V(0, 0, 99))
    bosses = [q for boss in bosses for q in boss.common(limits).cut([put(s) for s in space] + notches).Solids]
    holes = [put(k) for q in lay.plates if q.terminal and cells.tab_length > 0 for k in battery._tab_hole(cells, lay, q)]
    solid = put(made.base).fuse([plate, *fingers, *bosses]).cut(cuts + holes)
    return _finish(solid, "tray"), made


def _advise(p, lay, outline, fixings, bottom, raised, place, res):
    """Notes about what may not fit."""
    if raised > 0:
        f = place.culprit
        text = f"The batteries are raised {raised:.1f} mm to make room for the {f.held} at {_at(f.hole)} below them."
        over = 0.0 if f.down or p.route == THROUGH else f.tip - f.top
        if over > 0.3:
            shorter = [v for v in LENGTHS if v < f.length and v - f.least - p.thickness > 0]
            if shorter:
                text += f" Its screw ends {over:.1f} mm above it; with {shorter[-1] - f.least - p.thickness:.1f} mm from board to tray, {shorter[-1]} mm screws would do."
        res.warnings.append(text)
    for f in fixings:
        if f.length < f.shortest - 1e-6:
            res.warnings.append(f"The {f.length:g} mm screws are too short; at least {_up(f.shortest):.1f} mm is needed at {_at(f.hole)}.")
            break
    for f in fixings:
        longer = [v for v in LENGTHS if v > f.longest]
        if f.odd and longer:
            res.warnings.append(f"There are no common screws of {f.shortest:.1f} to {f.longest:.1f} mm; with {_up(p.above + longer[0] - f.longest):.1f} mm from board to tray, {longer[0]} mm ones would do.")
            break
    tallest = max(f.beneath for f in fixings)
    if tallest and p.below < tallest + 0.3 - 1e-6:
        what = "screws and nuts stick out" if p.route == NUT_BELOW else "screw heads are"
        far = "below the board" if p.route == NUT_BELOW else "high"
        res.warnings.append(f"The {what} {tallest:.3g} mm {far}, too much for the {p.below:g} mm between the board and the bottom.")
    if p.shell.gasket > 0 and (p.route == THROUGH or p.route == POSTS and p.nuts):
        res.warnings.append("The screw holes in the bottom are not sealed.")
    over = [f for f in fixings if Part.Vertex(f.hole.x, f.hole.y, 0).distToShape(outline)[0] < max(f.head / 2, f.outer) - 1e-6]
    if over:
        res.warnings.append(f"The screw head or spacer at {_at(over[0].hole)} reaches beyond the board's outline.")
    x0, x1, y0, y1 = res.inside
    for f in fixings:
        near = min(f.hole.x - x0, x1 - f.hole.x, f.hole.y - y0, y1 - f.hole.y) - p.shell.clearance
        if near < f.across + (0.0 if f.down else p.shell.nozzle):
            if f.down:
                res.warnings.append(f"The mounting hole at {_at(f.hole)} is so close to the wall that the screw head does not fit beside it.")
                break
            res.warnings.append(f"The mounting hole at {_at(f.hole)} is so close to the wall that the {f.held} has little plastic around it.")
            break
    if p.cells.tab_length > 0:
        below = p.cells.tab_length - lay.seat - bottom
        if below + 1.0 > p.above:
            res.warnings.append(f"The solder tabs reach {below:.1f} mm below the tray and may touch the board.")


# --------------------------------------------------------------------------
# Planes and lines to refer to
# --------------------------------------------------------------------------


def _flat(edge, to_plane):
    """A sketch's geometry for an edge, seen in a plane parallel to it."""
    q = edge.copy()
    q.Placement = to_plane.multiply(q.Placement)
    down = lambda v: V(v.x, v.y, 0)
    a, b = q.FirstParameter, q.LastParameter
    kind = q.Curve.TypeId
    if kind == "Part::GeomLine":
        return Part.LineSegment(down(q.valueAt(a)), down(q.valueAt(b)))
    if kind == "Part::GeomCircle":
        middle = down(q.Curve.Center)
        if q.isClosed():
            return Part.Circle(middle, V(0, 0, 1), q.Curve.Radius)
        ends = [down(q.valueAt(t)) - middle for t in (a, (a + b) / 2, b)]
        first, mid, last = (math.atan2(v.y, v.x) % (2 * math.pi) for v in ends)
        if (mid - first) % (2 * math.pi) > (last - first) % (2 * math.pi):
            first, last = last, first
        if last < first:
            last += 2 * math.pi
        return Part.ArcOfCircle(Part.Circle(middle, V(0, 0, 1), q.Curve.Radius), first, last)
    curve = q.Curve.toBSpline(a, b)
    for i, pole in enumerate(curve.getPoles(), 1):
        curve.setPole(i, down(pole))
    return curve


def _faces(outline, named, holes, p, res, inside, lay, at):
    """The outside faces, each with the lines worth measuring from.

    The origins are the board sketch's origin, on the side of the board that faces the bottom, so
    that places measured from there do not depend on the thickness of a wall."""
    x0, x1, y0, y1 = inside
    side, top, z = p.shell.side, res.levels["total"], res.levels
    outer = x0 - side, x1 + side, y0 - side, y1 + side
    low, high = -p.shell.bottom, top + p.shell.top
    box = outline.BoundBox
    faces = {}

    def rectangle(prefix, names, u0, u1, v0, v1):
        """names: of the lines at u0, u1, v0 and v1"""
        points = [V(u0, v0), V(u1, v0), V(u1, v1), V(u0, v1)]
        order = names[2], names[1], names[3], names[0]
        return [(prefix + name, Part.LineSegment(points[i], points[(i + 1) % 4])) for i, name in enumerate(order)]

    long, short = lay.back + p.cells.side, lay.y1 + p.cells.side
    if res.rotation % 180:
        long, short = short, long
    tray = at[0] - long, at[0] + long, at[1] - short, at[1] + short
    for name, level, turn in (("Bottom", low, 180), ("Top", high, 0)):
        place = App.Placement(V(0, 0, level), App.Rotation(V(1, 0, 0), turn))
        lines = []
        for prefix, (a, b, f, k) in (("Outer", outer), ("Inner", inside), ("Tray", tray)):
            names = ("Left", "Right", "Front", "Back")
            if turn:  # seen from below
                f, k, names = -k, -f, ("Left", "Right", "Back", "Front")
            lines += rectangle(prefix, names, a, b, f, k)
        back = place.inverse()
        lines += [(f"Board_{key}", _flat(edge, back)) for key, edge in named]
        lines += [(f"Hole_{h.name}", Part.Circle(back.multVec(V(h.x, h.y, level)), V(0, 0, 1), h.diameter / 2)) for h in holes]
        faces[name] = (place, lines)
    for name, out in SIDES.items():
        u = V(0, 0, 1).cross(out)  # to the right, seen from outside
        far = {"Left": -outer[0], "Right": outer[1], "Front": -outer[2], "Back": outer[3]}[name]
        place = App.Placement(out * far + V(0, 0, p.below), App.Rotation(u, V(0, 0, 1), out, "ZXY"))
        k, names = (0, ("Left", "Right")) if out.y else (2, ("Front", "Back"))
        sign = u.x + u.y
        span = lambda values: sorted(sign * v for v in values[k : k + 2])
        ends = names if sign > 0 else names[::-1]
        lines = rectangle("Outer", (*ends, "Bottom", "Top"), *span(outer), low - p.below, high - p.below)
        lines += rectangle("Inner", (*ends, "Bottom", "Top"), *span(inside), -p.below, top - p.below)
        across = lambda values, h: Part.LineSegment(V(span(values)[0], h - p.below), V(span(values)[1], h - p.below))
        board = box.XMin, box.XMax, box.YMin, box.YMax
        lines += [
            ("Rim", across(outer, z["split"])),
            ("BoardLower", across(board, p.below)),
            ("BoardUpper", across(board, p.below + p.thickness)),
            ("TrayUnderside", across(inside, z["tray"])),
        ]
        faces[name] = (place, lines)
    return faces
