# SPDX-License-Identifier: MIT
"""Where the battery tray goes above the board, and what holds it at the walls."""

import math
from dataclasses import dataclass, replace

import numpy as np

from . import enclosure
from .boards import Holder, Spot, Wall
from .outline import Rect
from .snaps import length_for, strain
from .solids import CaseError

STEP = 0.25  # of the search


class Sizes:
    """What the ribs and spring fingers need at the edge of the case."""

    def __init__(self, p):
        n, c, e = p.shell.nozzle, p.shell.clearance, p.shell.engagement
        self.clear = c
        self.rib = max(1.6, 4 * n)  # how far the ribs stand out from the wall
        self.thick = max(1.2, 3 * n)  # of a finger
        self.inset = e + 0.1  # of a finger, so that it and the floor pass the ridge
        self.zone = c + self.inset + self.thick + e + 0.1  # from the wall to where a finger may bend
        self.height = length_for(self.thick, e)  # of its tooth above the floor
        self.strain = strain(self.thick, e, self.height)
        self.beside = self.rib  # from the wall to where the board may start
        self.holder = Holder(p) if p.holder else None
        if not p.in_one:
            self.zone, self.beside = c, 0.0
        elif self.holder:
            self.zone = self.holder.off + self.holder.pocket + 0.1
            self.beside = max(self.rib, self.holder.off + self.holder.half)


@dataclass
class Place:
    rotation: int
    pair: str  # the walls with ribs and fingers: "x" for left and right, "y" for front and back
    wide: float  # of the hollow
    high: float
    slack: list  # how far the tray's centre can be from the board's, in x and y
    tray: list  # size of the tray with what it needs around it
    x: float = 0.0  # the tray's centre from the board's
    y: float = 0.0
    needed: float = math.inf  # how far the batteries have to be raised
    culprit: object = None  # the Fixing that they are raised for
    inside: Rect = None
    shell: object = None  # the parameters of base and lid, pinned to this size of the case

    @property
    def area(self):
        return round(self.wide * self.high, 1)

    @property
    def rank(self):
        """The lowest batteries first; for that the most central tray."""
        return self.needed, round(math.hypot(self.x, self.y), 3), self.rotation, self.pair


def choose(p, sizes, lay, fixings, outline, result):
    """(Place, ribs, fingers or holding screws) with the smallest footprint and then the best rank.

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
                        self.result.warnings.append(
                            f"The case is {percent:.0f}% larger than the board and batteries need. Otherwise: {reason[0].lower() + reason[1:]}."
                        )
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
            for pair in "xy" if p.in_one else "x":
                board, tray, size = [], [], []
                for k, axis in enumerate("xy"):
                    beside, zone = (sizes.beside, sizes.zone) if axis == pair else (0.0, sizes.clear)
                    board.append(self.board[k] + 2 * beside)
                    tray.append(lying[k] + 2 * zone)
                    size.append(max(board[k], tray[k]))
                outer, shell = self._outer(*size)
                size = [max(s, s + total - o) + e for s, total, o, e in zip(size, (p.length_total, p.width_total), outer, extra)]
                slack = [max(0.0, s - (a + b) / 2) for s, a, b in zip(size, board, tray)]
                found.append(Place(rotation, pair, *size, slack, tray, shell=shell))
        return found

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
        angle, own = math.radians(place.rotation), self.lay.inside.centre  # wires take space at one end only
        u = np.array([[f.hole.x - centre[0]] for f in self.fixings]) - dx
        v = np.array([[f.hole.y - centre[1]] for f in self.fixings]) - dy
        x, y = u * math.cos(angle) + v * math.sin(angle) + own.x, v * math.cos(angle) - u * math.sin(angle) + own.y
        each = needed_at(p, self.lay, self.fixings, x, y)
        needed, layer = each.max(axis=0), p.shell.layer
        layers = np.where(np.isfinite(needed), np.ceil(np.maximum(0, needed / layer - 1e-6)), np.inf)
        # The lowest, and then the one nearest to the middle
        best = np.lexsort((np.round(dy, 6), np.round(dx, 6), np.round(np.hypot(dx, dy), 4), layers))[0]
        place.x, place.y = float(dx[best]), float(dy[best])
        place.needed = round(abs(float(layers[best])) * layer, 6) if np.isfinite(layers[best]) else math.inf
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


def needed_at(p, lay, fixings, x, y):
    """How far to raise the batteries for a nut or insert at each (x, y) in the tray's frame.

    x and y have one row per fixing.  Infinite where a contact is in the way."""
    return np.array([_needed_for(p, lay, f, x[i], y[i]) for i, f in enumerate(fixings)]).reshape(x.shape)


def _needed_for(p, lay, f, x, y):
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
    """(ribs, fingers or holding screws), as Spots"""
    ribs, held = [], []
    if p.in_one:
        for side in ("Left", "Right") if place.pair == "x" else ("Front", "Back"):
            wall = Wall.of(side, place.inside)
            near = [(f, *wall.spot(f.hole)) for f in fixings]
            here = _ribs(sizes, side, wall, near)
            ribs += here
            held += _held(p, sizes, side, wall, near, here)
    return ribs, held


def _ribs(sizes, side, wall, near):
    """One near each end of the wall, clear of the spacers."""
    spacers = [(s - f.outer - 0.5, s + f.outer + 0.5) for f, s, off in near if off < sizes.rib + f.outer + 0.3]
    ribs = []
    for from_end in (False, True):
        taken = [(wall.length - b, wall.length - a) for a, b in spacers] if from_end else spacers
        for size in (8.0, 6.0, 4.0, 3.0):
            starts = [k for k in np.arange(0, wall.length / 2 - size - 1, 0.5) if all(b <= k or a >= k + size for a, b in taken)]
            if starts:
                middle = float(starts[0]) + size / 2
                ribs.append(Spot(side, wall.length - middle if from_end else middle, size, wall))
                break
        else:
            raise CaseError(f"There is no room for a rib under the tray at the {side.lower()} wall.")
    return ribs


def _held(p, sizes, side, wall, near, ribs):
    """Snaps, or a holding screw, between the ribs and clear of the board's screws."""
    across = max(sizes.zone, sizes.beside)
    taken = [(r.middle - r.width / 2 - 1, r.middle + r.width / 2 + 1) for r in ribs]
    taken += [(s - f.boss - 0.5, s + f.boss + 0.5) for f, s, off in near if off < across + f.boss]
    widths = [2 * sizes.holder.half] if sizes.holder else (min(p.shell.tab_width, 12.0), 8.0, 6.0, 5.0)
    count = 2 if wall.length > 40 and not sizes.holder else 1
    for width in widths:
        found = _free(wall.length, taken, width, count)
        if found:
            return [Spot(side, s, width, wall) for s in found]
    raise CaseError(f"There is no room for a {'holding screw' if sizes.holder else 'snap'} of the tray at the {side.lower()} wall.")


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
