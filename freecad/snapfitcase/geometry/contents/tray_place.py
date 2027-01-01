# SPDX-License-Identifier: MIT
"""Where the battery tray goes above the board, and what holds it at the walls."""

import math
from dataclasses import dataclass, replace

import numpy as np

from ..basics.notes import LARGER, Note
from ..basics.outline import Rect
from ..basics.snaps import length_for, strain
from ..basics.solids import CaseError, thin_wall
from ..closures import enclosure, hinges, rim_slots
from . import unit
from .board_parts import beside_board
from .boards import Holder, Spot, Wall

STEP = 0.25  # of the search
LEAST_SPRING = 12.0  # length of a rib that bends
RIB_WIDTHS = 8.0, 6.0, 4.0, 3.0  # the first that fits


class Sizes:
    """What the ribs and spring fingers need at the edge of the case."""

    pair = ""  # the walls that hold the tray, "x" for left and right or "y" for front and back; empty to choose
    channel = 0.0  # depth of the channels in which the tray's edges run there, instead of ribs below it

    def __init__(self, p):
        n, c, e = p.shell.nozzle, p.shell.clearance, p.shell.engagement or p.shell.nozzle  # zero if nothing snaps
        self.clear = c
        self.rib = max(1.6, 4 * n)  # how far the ribs stand out from the wall
        self.thick = thin_wall(n)  # of a finger
        self.inset = e + 0.1  # of a finger, so that it and the floor pass the ridge
        self.zone = c + self.inset + self.thick + e + 0.1  # from the wall to where a finger may bend
        self.height = length_for(self.thick, e)  # of its tooth above the floor
        self.strain = strain(self.thick, e, self.height)
        self.beside = self.rib  # from the wall to where the board may start
        self.holder = Holder(p) if p.holder else None
        self._note_split(p)
        self.free = self.split < self.usual  # what is at the walls then stands free of the lid, above the base's rim
        self.hooked = self.free and p.in_one and not self.holder  # the ribs have hooks for the tray, instead of its fingers
        # What there is at the walls besides the ribs, or "" for nothing
        self.held_by = "holding screw" if self.holder else "friction ridge" if p.squeeze else "" if self.hooked or p.ribs_only else "snap"
        if self.free:
            self.rib = max(2.4, self.rib)
        if not p.in_one:
            self.zone, self.beside = c, 0.0
        elif self.holder:
            self.zone = self.holder.off + self.holder.pocket + 0.1
            self.beside = max(self.rib, self.holder.off + self.holder.half)
        elif p.ribs_only:
            self.zone = c
        elif self.hooked:
            self._bend_ribs(p, e)

        # Between which heights there is something at the walls
        self.rib_heights = -1.0, (self.hook + c + e if self.hooked else p.under)
        if self.holder:
            self.held_heights = 0.0 if self.free else p.under - 15, p.under
        else:
            self.held_heights = p.under - (1.0 if p.ribs_only else 0.0), self.ridge + 1  # a friction ridge starts below the tray

        self.across = max(self.zone, self.beside)  # from the wall to behind what holds the tray
        self.held_widths = [2 * self.holder.half] if self.holder else [min(p.shell.tab_width, 12.0) if p.shell.tabbed else 12.0, 8.0, 6.0, 5.0]  # the first that fits

    def beside_screw(self, f):
        """Radius of what a rib must be beside at one of the board's screws: the spacer, and for hooks also what is around the screw in the tray."""
        return max(f.outer, f.boss) if self.hooked else f.outer

    def _note_split(self, p):
        """The wanted height of the base, and what limits it."""
        c, e, plate = self.clear, p.shell.engagement, p.under + p.floor
        self.tooth = plate + self.height  # of a finger
        self.ridge = self.tooth + 0.3 + e + 0.1  # that it snaps below, on the base
        self.usual = self.ridge + c + e + 0.2 if p.in_one and not self.holder else plate + 0.2
        if p.ribs_only:
            self.ridge = self.usual = plate + 0.3 + unit.LEAD * (c + p.squeeze)
        self.least = self.usual if p.ribs_only else min(self.usual, max(p.below + p.thickness, 2.0))
        chosen = p.split and not p.shell.full_height
        self.split = max(self.least, p.split) if chosen else math.inf

    def _bend_ribs(self, p, e):
        """Ribs that are springs: they let the edge of the tray pass, and hook over it."""
        c = self.clear
        self.hook = p.under + p.floor + 0.05 + e  # height of its edge
        self.root = max(0.0, min(self.split, self.hook - LEAST_SPRING))  # from there up they are free of the wall
        long = self.hook - self.root
        self.behind = c + e + 0.2  # room to bend
        # A cantilever of PETG, E = 2 GPa, takes F = E w (t / l)^3 e / 4 to bend by e.  With F = 8 N and w = 8 mm that is (t / l)^3 = 0.002 / e.
        thick = long * (0.002 / e) ** (1 / 3)
        self.edge = self.behind + min(4.5, max(1.8, 3 * p.shell.nozzle, thick))  # their inner side
        self.rib = self.beside = self.edge + c + 1.6
        self.zone = self.edge + 2 * c + e
        self.strain = strain(self.edge - self.behind, e, long)

    def to_turn(self, p, depth, high):
        """Room that something of this height needs in front and behind, for a hinged lid to turn past it."""
        above = high - self.split - p.shell.gasket
        if not self.free or not p.shell.hinged or above <= 0:
            return self.clear
        return max(self.clear, *(room + 0.2 for room in hinges.rooms_to_turn(hinge_axis(p.shell), depth, above)))


def hinge_axis(shell):
    """As hinges.axis_beyond()."""
    return hinges.axis_beyond(shell, rim_slots.raised_wall(shell)[0] if shell.slots_inside else 0.0)


@dataclass
class Place:
    rotation: int
    wide: float  # of the hollow
    high: float
    x: float = 0.0  # the tray's centre from the board's
    y: float = 0.0
    needed: float = math.inf  # how far the batteries have to be raised
    culprit: object = None  # the Fixing that they are raised for
    inside: Rect = None
    shell: object = None  # the parameters of base and lid, pinned to this size of the case
    # Only in a rectangle
    pair: str = ""  # the walls with ribs and fingers: "x" for left and right, "y" for front and back
    slack: tuple = ()  # how far the tray's centre can be from the board's, in x and y
    tray: tuple = ()  # size of the tray with what it needs around it

    @property
    def area(self):
        return round(self.wide * self.high, 1)

    @property
    def rank(self):
        """The lowest batteries first; for that the most central tray."""
        return self.needed, round(math.hypot(self.x, self.y), 3), self.rotation, self.pair


def choose(p, sizes, lay, fixings, outline, result):
    """(Place, ribs, what else holds the tray) with the smallest footprint and then the best rank.

    outline: BoundBox of the board; the ribs and so on are Spots."""
    return _Search(p, sizes, lay, fixings, outline, result).run()


class _Search:
    def __init__(self, p, sizes, lay, fixings, outline, result):
        self.p, self.sizes, self.lay, self.fixings, self.result = p, sizes, lay, fixings, result
        self.board = outline.XLength, outline.YLength
        self.centre = outline.Center.x, outline.Center.y
        self.problem = None  # with the first place that did not work
        self.outsides = {}  # results of _outer(), as each size is needed for hundreds of options

    def run(self):
        options = self._options()
        smallest = min(q.area for q in options)
        for area in sorted({q.area for q in options}):
            if area > 1.05 * smallest:
                break  # growing a little in one direction may be better
            found = self._first([self._settle(q) for q in options if q.area == area])
            if found:
                return found
        reason = self.problem.rstrip(".")
        if self.p.rotation is not None:
            raise CaseError(reason + ", with this position of the tray.")
        return self._grown(smallest, reason)

    def _grown(self, smallest, reason):
        """The first that works with a larger hollow."""
        extra = range(0, 41, 2)
        options = [q for a in extra for b in extra if a + b <= 40 for q in self._options((a, b))]
        for q in sorted(options, key=lambda q: (q.area, q.rotation, q.pair)):
            if math.isfinite(self._settle(q, 1.0).needed):
                found = self._first([self._settle(q)])
                if found:
                    percent = 100 * (q.area / smallest - 1)
                    if percent > 0.5:
                        text = f"The case is {percent:.0f}% larger than the board and batteries need. Otherwise: {reason[0].lower() + reason[1:]}."
                        self.result.warnings.append(Note(LARGER, text))
                    return found
        raise CaseError(reason + ", wherever the tray goes.")

    def _first(self, places):
        for q in sorted(places, key=lambda q: q.rank):
            try:
                if not math.isfinite(q.needed):
                    raise CaseError(f"The mounting hole at {q.culprit.hole} is under the battery contacts")
                return (q, *_edges(self.p, self.sizes, q, self.fixings))
            except CaseError as exc:
                self.problem = self.problem or str(exc)
        return None

    def _options(self, extra=(0.0, 0.0)):
        """Every rotation, and pair of walls for the fingers, each with the smallest hollow for it."""
        p, sizes, lay = self.p, self.sizes, self.lay
        own = lay.inside.around(p.cells.side)
        long, short = own.wide, own.high
        found = []
        for rotation in (0, 90, 180, 270) if p.rotation is None else (p.rotation,):
            lying = (long, short) if rotation % 180 == 0 else (short, long)
            for pair in self._pairs(max(self.board[0], lying[0]), max(self.board[1], lying[1])):
                board, tray, size = [], [], []
                for k, axis in enumerate("xy"):
                    if axis == pair:
                        beside, zone = sizes.beside, sizes.zone
                    else:
                        beside, zone = self._to_turn(k, max(self.board[k], lying[k]))
                    for_board, for_batteries = self._for_plugs(k)
                    beside, zone = max(beside, for_board, self._for_spacers(k)), max(zone, for_batteries)
                    board.append(self.board[k] + 2 * beside)
                    tray.append(lying[k] + 2 * zone)
                    size.append(max(board[k], tray[k]))
                outer, shell = self._outer(*size)
                size = [max(s, s + total - o) + e for s, total, o, e in zip(size, (p.length_total, p.width_total), outer, extra)]
                slack = [max(0.0, s - (a + b) / 2) for s, a, b in zip(size, board, tray)]
                found.append(Place(rotation, *size, shell=shell, pair=pair, slack=slack, tray=tray))
        return found

    def _to_turn(self, k, depth):
        """Room in front of and behind the board and the batteries, so that a hinged lid turns past them and the screws."""
        p, room = self.p, lambda high: self.sizes.to_turn(self.p, depth, high)
        beside = 0.0
        for f in self.fixings:
            inside = self._from_edge(f, k)
            parts = [(f.outer, p.under), (max(f.boss, f.pocket + 0.2 + p.shell.nozzle), p.under + max(p.floor, f.top))]
            beside = max(beside, *(room(high) + radius - inside for radius, high in parts)) if self.sizes.free else 0.0
        return beside, room(p.under + p.floor + self.lay.walls)

    def _for_spacers(self, k):
        """Room beside the board along X or Y, also for what is around its screws."""
        channel = self.sizes.channel if "xy"[k] == self.sizes.pair else 0.0
        reach = lambda f: max(f.widest, f.boss) if self.sizes.channel else f.widest
        return channel + beside_board(self.sizes.clear, [reach(f) - self._from_edge(f, k) for f in self.fixings])

    def _from_edge(self, f, k):
        """How far a screw is from the board's edge along X or Y."""
        return self.board[k] / 2 - abs((f.hole.x, f.hole.y)[k] - self.centre[k])

    def _for_plugs(self, k):
        """Room for the plugs of openings beside the board and the batteries, along X or Y."""
        p, beside, zone = self.p, 0.0, 0.0
        for q in p.blocked:
            if q.deep <= 0 or abs((q.out.x, q.out.y)[k]) < 0.7:
                continue
            deep = q.deep - p.shell.side + self.sizes.clear
            if q.overlaps(p.under, math.inf):
                zone = max(zone, deep)
            if q.overlaps(p.below, p.below + p.thickness):
                beside = max(beside, deep)
            ends = sorted((v.x, v.y)[1 - k] for v in (q.outer, q.inner))
            for f in self.fixings:
                along = (f.hole.x, f.hole.y)[1 - k]
                radius = max(f.boss, f.outer) + self.sizes.clear
                if q.overlaps(0.0, p.under + max(p.floor, f.top)) and ends[0] - radius < along < ends[1] + radius:
                    beside = max(beside, deep + radius - self._from_edge(f, k))
        return beside, zone

    def _pairs(self, wide, high):
        """The walls that can have the ribs.  Those that stand free must not be where a hinged lid swings in."""
        if self.sizes.pair:
            return self.sizes.pair
        if not self.p.in_one:
            return "x"
        if self.sizes.free and self.p.shell.hinged:
            return "x" if enclosure.hinge_angle(Rect(0, wide, 0, high), self.p.shell) % 180 else "y"
        return "xy"

    def _outer(self, wide, high):
        """((outside length, width), pinned parameters) for a hollow of this size."""
        if (wide, high) not in self.outsides:
            shell, room = self.p.shell, Rect(0, wide, 0, high)
            shell = replace(shell, contents=None, least_size=(0.0, 0.0))  # nothing is known yet of the space inside
            whole = enclosure.outside(room, shell)
            self.outsides[wide, high] = (whole.wide, whole.high), enclosure.pinned(room, shell)
        return self.outsides[wide, high]

    def _settle(self, place, step=STEP):
        """Find the tray's best position for this rotation and size."""
        p, centre = self.p, self.centre
        if p.rotation is None:
            xs, ys = (np.linspace(-s, s, 2 * math.ceil(s / step) + 1) for s in place.slack)
        else:
            xs, ys = ([max(-s, min(s, v))] for s, v in zip(place.slack, (p.x, p.y)))
        dx, dy = (a.ravel() for a in np.meshgrid(xs, ys, indexing="ij"))
        u = np.array([[f.hole.x - centre[0]] for f in self.fixings]) - dx
        v = np.array([[f.hole.y - centre[1]] for f in self.fixings]) - dy
        layers, each = layers_at(p, self.lay, self.fixings, u, v, place.rotation)
        # The lowest, and then the one nearest to the middle
        best = np.lexsort((np.round(dy, 6), np.round(dx, 6), np.round(np.hypot(dx, dy), 4), layers))[0]
        place.x, place.y = float(dx[best]), float(dy[best])
        place.needed = round(abs(float(layers[best])) * p.shell.layer, 6) if np.isfinite(layers[best]) else math.inf
        place.culprit = self.fixings[int(each[:, best].argmax())]
        place.inside = self._hollow(place)
        return place

    def _hollow(self, place):
        """As central around the board as the tray allows."""
        spans = []
        for middle, moved, size, tray in zip(self.centre, (place.x, place.y), (place.wide, place.high), place.tray):
            slack = (size - tray) / 2
            at = max(middle + moved - slack, min(middle + moved + slack, middle))
            spans += [at - size / 2, at + size / 2]
        return Rect(*spans)


# --------------------------------------------------------------------------
# Nuts and inserts below the batteries
# --------------------------------------------------------------------------


def layers_at(p, lay, fixings, u, v, rotation):
    """(by how many layers to raise the batteries for the nuts and inserts below them, by how many mm for each of these)

    u, v: how far each screw is from the middle of the batteries, with a row per fixing and a column for each place to try.
    Infinite where a contact is in the way."""
    angle, own = math.radians(rotation), lay.inside.centre  # which is not that of the cells, as wires take space at one end only
    x, y = u * math.cos(angle) + v * math.sin(angle) + own.x, v * math.cos(angle) - u * math.sin(angle) + own.y
    each = np.array([_needed_for(p, lay, f, x[i], y[i]) for i, f in enumerate(fixings)]).reshape(x.shape)
    needed = each.max(axis=0, initial=0.0)
    return np.where(np.isfinite(needed), np.ceil(np.maximum(0, needed / p.shell.layer - 1e-6)), np.inf), each


def _needed_for(p, lay, f, x, y):
    """In mm, for this one at each (x, y) in the batteries' frame."""
    from_middle = np.abs(x)
    radius = p.cells.diameter / 2 + 0.1
    needed = np.zeros(x.shape)
    for r, high in ((f.room, f.top), (p.shell.nozzle + f.d / 2, f.reach)):
        for at in lay.ys:
            aside = np.maximum(0.0, np.abs(y - at) - r)
            low = lay.axis - np.sqrt(np.maximum(0.0, radius**2 - aside**2)) - 0.1  # the battery's underside
            below = (aside < radius) & (from_middle < lay.back + r)
            needed = np.where(below, np.maximum(needed, high - low - p.floor), needed)
    # The contacts, their slots and wires, and the wall behind them are above, so nothing gets in there.
    own = lay.inside.around(p.cells.side + f.room)
    beside, end = (y > own.y0) & (y < own.y1), (from_middle > lay.rail - f.room) & (x > own.x0) & (x < own.x1)
    if lay.run:  # a wire along the side
        end |= (y > lay.y1 - lay.duct - f.room) & (x > own.x0) & (x < own.x1)
    needed = np.where(end & beside, np.inf, needed)
    if p.cells.tab_length > 0:
        # A spacer must not touch a solder tab, or the recess for it in a raised floor.
        for plate, at in lay.terminals():
            dx = np.maximum(0.0, np.abs(x - plate.end * (lay.front + lay.back) / 2) - (lay.back - lay.front) / 2)
            dy = np.maximum(0.0, np.abs(y - at) - p.cells.tab / 2)
            recess = np.where(np.isfinite(needed), needed, 0.0)
            near = np.hypot(dx, dy) < np.maximum(f.outer + 0.5, f.room + 0.5 + recess)
            needed = np.where(near, np.inf, needed)
    return needed


# --------------------------------------------------------------------------
# At the walls
# --------------------------------------------------------------------------


def _edges(p, sizes, place, fixings):
    """(ribs, and the places of what else holds the tray), as Spots"""
    ribs, held = [], []
    if p.in_one and not sizes.channel:
        for side in ("Left", "Right") if place.pair == "x" else ("Front", "Back"):
            wall = Wall.of(side, place.inside)
            near = [(f, *wall.spot(f.hole)) for f in fixings]
            here = _ribs(p, sizes, side, wall, near)
            ribs += here
            if sizes.held_by:
                held += _held(p, sizes, side, wall, near, here)
    return ribs, held


def _ribs(p, sizes, side, wall, near):
    """One near each end of the wall, clear of the spacers, and hooks also of what is around the screws in the tray."""
    radius = sizes.beside_screw
    spacers = [(s - radius(f) - 0.5, s + radius(f) + 0.5) for f, s, off in near if off < sizes.rib + radius(f) + 0.3]
    openings = [q for blocked in p.blocked for q in blocked.along(wall, *sizes.rib_heights)]
    spacers += openings
    # Beside an opening only good ones, as there are other walls
    widths = RIB_WIDTHS[:2] if openings else RIB_WIDTHS
    first = sizes.to_turn(p, wall.length, sizes.hook + 1 if sizes.hooked else p.under) + 2 if sizes.free else 0.0
    ribs = []
    for from_end in (False, True):
        taken = [(wall.length - b, wall.length - a) for a, b in spacers] if from_end else spacers
        for size in widths:
            starts = [k for k in np.arange(first, wall.length / 2 - size - 1, 0.5) if all(b <= k or a >= k + size for a, b in taken)]
            if starts:
                middle = float(starts[0]) + size / 2
                ribs.append(Spot(wall, wall.length - middle if from_end else middle, size))
                break
        else:
            raise CaseError(f"There is no room for a rib under the tray at the {side.lower()} wall.")
    return ribs


def _held(p, sizes, side, wall, near, ribs):
    """Snaps, friction ridges or a holding screw, between the ribs and clear of the board's screws."""
    taken = [(r.middle - r.width / 2 - 1, r.middle + r.width / 2 + 1) for r in ribs]
    taken += [(s - f.boss - 0.5, s + f.boss + 0.5) for f, s, off in near if off < sizes.across + f.boss]
    taken += [q for blocked in p.blocked for q in blocked.along(wall, *sizes.held_heights)]
    count = 2 if wall.length > 40 and not sizes.holder else 1
    for width in sizes.held_widths:
        found = _free(wall.length, taken, width, count)
        if found:
            return [Spot(wall, s, width) for s in found]
    raise CaseError(f"There is no room for a {sizes.held_by} of the tray at the {side.lower()} wall.")


def _free(length, taken, width, count):
    """One or two places of this width along 0..length, spread out, that avoid the taken ranges."""
    steps = np.arange(width / 2, length - width / 2 + 1e-6, 0.25)
    good = [float(s) for s in steps if all(s + width / 2 <= a or s - width / 2 >= b for a, b in taken)]
    if not good:
        return []
    nearest = lambda wanted, places: min(places, key=lambda s: abs(s - wanted))
    first = nearest(0.27 * length, good)
    others = [s for s in good if abs(s - first) >= width + 2]
    if count == 1 or not others:
        return [nearest(length / 2, good)]
    return sorted((first, nearest(length - first, others)))
