# SPDX-License-Identifier: MIT
"""Where the battery tray goes in a case that follows an outline, and what holds it at the walls.

Both can be anywhere along the outline that is straight, or nearly so."""

import itertools
import math
from functools import cached_property

import numpy as np

import FreeCAD as App

from . import tray_plate
from .boards import SIDES, Spot, Wall
from .outline import Outline, Sampled, outward
from .solids import UP, V, CaseError, round_up
from .tray_place import Place, needed_at

STEP = 0.5  # of the search, or more in a large case
SLACK = 0.05  # between the batteries' walls and those of the case, more than the clearance
MAX_SAG = 0.4  # of a curved wall behind a rib or finger
KINK = 5.0  # degrees between points of the outline, at a corner
TRIES = 5  # places for each direction of the batteries
APART = 6.0  # between those
OPPOSITE = -0.5  # the most for the dot product of the directions of two fingers
SLANTED = 2.0  # how much lower the batteries have to get to be parallel only to a slanted side
FLIPS = np.array(((-1, 1), (1, -1), (-1, -1)))  # across, along, and both, which is half a turn
MIRRORED = 3.0  # how far from its mirror image something may be if the outline is not quite symmetric
NEAR_WALL = 15.0  # an opening whose outside is this close to the inside of a wall is in it
ORDERS = 6  # ways to place the ribs that are tried with the fingers


def choose(p, sizes, lay, fixings, hollow, middle, warnings, board=None):
    """(Place, ribs, fingers or holding screws), or a CaseError if the batteries do not fit in the Outline of the hollow.

    middle: which places are measured from; board: its edge, if that may be too close to the walls for what holds the tray.
    If so, the tray is held as far as there is room, with a warning."""
    return _Search(p, sizes, lay, fixings, hollow, middle, warnings, board).run()


class _Search:
    def __init__(self, p, sizes, lay, fixings, hollow, middle, warnings, board):
        self.p, self.sizes, self.lay, self.fixings, self.hollow = p, sizes, lay, fixings, hollow
        self.middle = np.array((middle.x, middle.y))
        self.edge = Sampled(hollow.face)
        self.board = Sampled(Outline(board).face) if board else None
        self.main = _directions(board)[:1] if board else []  # those of the board, if they are not upright
        box = Outline(board).bounds if board else None
        self.centres = np.array(([(box.centre.x, box.centre.y)] if board else []) + [self.middle])  # that the batteries should be near
        self.warnings, self.known = warnings, {}  # known: Places by what they are for
        self.axes = (self.edge.points.min(axis=0) + self.edge.points.max(axis=0)) / 2
        self.problem = "The batteries do not fit inside the outline."
        ways = np.roll(self.edge.points, -1, axis=0) - self.edge.points
        before = np.roll(ways, 1, axis=0)
        turns = np.arctan2(before[:, 0] * ways[:, 1] - before[:, 1] * ways[:, 0], (before * ways).sum(axis=1))
        self.corner = np.abs(np.degrees(turns)) > KINK
        self.pack = lay.inside.around(p.cells.side)

    def run(self):
        given = self.p.rotation is not None
        for angles in ([float(self.p.rotation)],) if given else (self._parallel(), [15.0 * k for k in range(24)]):
            places = sorted((place for angle in angles for place in self._places(angle)), key=self._rank)
            for place in places:
                try:
                    return (place, *self._held(place))
                except NoRoom as exc:
                    self.problem = str(exc)
            if places and self.board and not self.p.blocked:  # turning the batteries would not make the outline larger
                return self._loose(places[0])
        raise CaseError(self.problem)

    def _rank(self, place):
        """As that of the Place, but preferably parallel to the case or board as a whole."""
        slanted = place.rotation % 90 > 0.01 and place.rotation % 90 not in self.main
        off = np.hypot(*(self.middle + (place.x, place.y) - self.centres).T)
        return place.needed + SLANTED * slanted, round(float(off.min()), 3), round(float(off[0]), 3), place.rotation

    def _loose(self, place):
        """With what there is room for, and a warning about the rest."""
        sizes = self.sizes
        try:
            ribs = next(self._ribs(place))
        except NoRoom:
            ribs = []
        what = "snaps" if not sizes.holder else "holding screws"
        beside_board = (self.post if ribs else sizes.rib) + sizes.clear
        beside_batteries = max(sizes.zone, sizes.beside)
        self.warnings.append(
            f"There is not enough room around the board for the {what} of the tray, so "
            f"{'it only rests on its ribs' if ribs else 'nothing holds it in the case'}. "
            f"They need about {round_up(beside_board, 10):.1f} mm between the board and the walls, and {round_up(beside_batteries, 10):.1f} mm "
            "between the batteries and the walls. Use a larger outline, or screws from the tray into the case."
        )
        return place, ribs, []

    def _parallel(self):
        """Directions along the whole case or board, or one of the longest straight sides."""
        return [angle + 90 * k for angle in dict.fromkeys([0.0, *self.main, *_directions(self.hollow.face.OuterWire)[:4]]) for k in range(4)]

    # Places

    def _places(self, angle):
        """The best few with the batteries in this direction."""
        spots = self._grid(angle)
        spots = spots[self._fits(spots, angle)] if len(spots) else spots
        if not len(spots):
            return []
        cos, sin, own = math.cos(math.radians(angle)), math.sin(math.radians(angle)), self.lay.inside.centre
        holes = np.array([(f.hole.x, f.hole.y) for f in self.fixings]).reshape(-1, 2)
        u, v = (holes[:, None, k] - spots[None, :, k] for k in (0, 1))
        each = needed_at(self.p, self.lay, self.fixings, u * cos + v * sin + own.x, v * cos - u * sin + own.y)
        needed, layer = each.max(axis=0, initial=0.0), self.p.shell.layer
        layers = np.where(np.isfinite(needed), np.ceil(np.maximum(0, needed / layer - 1e-6)), np.inf)
        off = np.min([np.hypot(*(spots - centre).T) for centre in self.centres], axis=0)
        found, left = [], np.isfinite(layers)
        box = self.hollow.bounds
        while left.any() and len(found) < TRIES:
            order = np.lexsort((np.round(off, 3), np.where(left, layers, np.inf)))
            best = next(i for i in order if left[i])
            x, y = (spots[best] - self.middle).tolist()
            place = Place(angle, "", box.wide, box.high, [], [], x=x, y=y, needed=round(float(layers[best]) * layer, 6), inside=box)
            place.culprit = self.fixings[int(each[:, best].argmax())] if self.fixings else None
            found.append(place)
            left &= np.hypot(*(spots - spots[best]).T) > APART
        return found

    def _grid(self, angle):
        """Middles of the batteries to try, inside the outline."""
        p, box = self.p, self.hollow.bounds
        if p.rotation is not None:
            spots = np.array([self.middle + (p.x, p.y)])
        else:
            step = max(STEP, max(box.wide, box.high) / 160)
            count = lambda size: math.ceil(size / 2 / step)
            xs = self.middle[0] + step * np.arange(-count(box.wide), count(box.wide) + 1)
            ys = self.middle[1] + step * np.arange(-count(box.high), count(box.high) + 1)
            spots = np.concatenate((self.centres, np.stack([a.ravel() for a in np.meshgrid(xs, ys, indexing="ij")], axis=1)))
        return spots[self.edge.encloses(spots)]

    def _fits(self, spots, angle):
        """Where no point of the outline is within the batteries' walls, nor a plug."""
        size = self.pack.around(self.sizes.clear + SLACK)
        good = self.edge.clear_of(spots, angle, size)
        for blocked in self.p.blocked:
            if blocked.deep > 0 and blocked.overlaps(self.p.under, math.inf):
                points = np.array([(q.x, q.y) for q in blocked.grid()])
                good &= ~_in_rect(points[None], spots[:, None], angle, size).any(axis=1)
        return good

    # At the walls

    def _held(self, place):
        """(ribs, fingers or holding screws)"""
        if not self.p.in_one:
            return [], []
        for ribs in self._ribs(place):
            if self.sizes.hooked:
                return ribs, []
            fingers = self._fingers(place, ribs)
            if fingers:
                return ribs, fingers
        raise NoRoom(f"There is no room for {'holding screws' if self.sizes.holder else 'snaps'} of the tray.")

    def _ribs(self, place):
        """The best few ways to have four, with the batteries between them: if possible, as mirror images of each other."""
        sizes, found = self.sizes, 0
        radius = lambda f: max(f.outer, f.boss) if sizes.hooked else f.outer
        ways, widths = (_both_mirrors, _one_mirror, _half_turn, _far_apart), (8.0, 6.0, 4.0, 3.0)
        order = sorted(itertools.product(range(4), repeat=2), key=sum)  # the most symmetric and widest first
        for straight, (k, level) in itertools.product((True, False) if self.p.least_tray else (False,), order):
            width = widths[level]
            places = self._places_at_walls(width, sizes.rib + 0.3, radius, sizes.rib + sizes.clear, sizes.rib_heights)
            if sizes.hooked:
                places = places.only(self._beside(places, place, sizes.zone))
            if straight:
                places = places.only(self._askew(places, place)[0] < 0.01)
            if len(places.walls) < 4:
                continue
            centre = self.middle + (place.x, place.y)
            for four in ways[k](places, self._images(places, place), self._skew(places, place), width + 2):
                if _surround(places.at[four], centre):
                    yield [_spot(places.walls[i]) for i in four]
                    found += 1
                    break
            if found >= ORDERS:
                return
        if not found:
            raise NoRoom("There is no room at the walls for ribs under the tray. They can be left out if the board's screws go from the tray into the case.")

    def _fingers(self, place, ribs):
        """Two on opposite sides, or two holding screws.  None if there is no room."""
        sizes = self.sizes
        across = max(sizes.zone, sizes.beside)
        widths = [2 * sizes.holder.half] if sizes.holder else (min(self.p.shell.tab_width, 12.0), 8.0, 6.0, 5.0)
        for width in widths:
            places = self._places_at_walls(width, across, lambda f: f.boss, self.post + sizes.clear, sizes.held_heights)
            good = self._beside(places, place, across)
            for rib in ribs:
                good &= np.hypot(*(places.at - _middle(rib.wall)).T) > (width + rib.width) / 2 + 1
            places = places.only(good)
            if len(places.walls) < 2:
                continue
            at, out = places.at, places.out
            far = np.hypot(at[:, None, 0] - at[None, :, 0], at[:, None, 1] - at[None, :, 1])
            facing = out @ out.T
            # The line between the two should also go near the batteries.
            off = np.hypot(*((at[:, None] + at[None, :]) / 2 - self.middle - (place.x, place.y)).transpose(2, 0, 1))
            worth = far - 20 * facing - 2 * off + 30 * _symmetries(self._images(places, place), len(at))
            alone = self._skew(places, place)
            if self.p.least_tray:  # then no other arms are needed at these sides
                alone = alone - 15 * ((out @ np.array([(r.wall.out.x, r.wall.out.y) for r in ribs]).T).max(axis=1) < 0.5)
            worth = np.where((facing < OPPOSITE) & (far > width + 2), worth - alone[:, None] - alone[None, :], -np.inf)
            if np.isfinite(worth).any():
                pair = np.unravel_index(int(np.argmax(np.round(worth, 3))), worth.shape)
                return [_spot(places.walls[i]) for i in sorted(pair)]
        return None

    @property
    def post(self):
        """What the board has to pass where the tray is held: a post, or a ridge."""
        holder = self.sizes.holder
        return holder.off + holder.half if holder else self.p.shell.engagement

    def _beside(self, places, place, deep):
        """At which of them the batteries leave this much room."""
        return ~_in_rect(places.patches(deep), self.middle + (place.x, place.y), place.rotation, self.pack).any(axis=1)

    def _skew(self, places, place):
        """What speaks against each of them in the smallest tray: an arm that is long, or not straight."""
        if not self.p.least_tray:
            return np.zeros(len(places.walls))
        aside, long = self._askew(places, place)
        return 3 * aside + 0.5 * long

    def _askew(self, places, place):
        """(how far beside the middle of the smallest tray each of them is, how far from it)"""
        turn = App.Rotation(UP, place.rotation)
        centre = V(*(self.middle + (place.x, place.y)), 0)
        core = tray_plate.core(self.p, self.lay, self.fixings, App.Placement(centre - turn.multVec(self.lay.inside.centre), turn))
        across, here = places.along @ core.T, (places.along * places.at).sum(axis=1)
        half = places.width / 2 + tray_plate.AROUND
        aside = np.maximum(0, np.maximum(across.min(axis=1) + half - here, here - across.max(axis=1) + half))
        long = np.maximum(0, (places.out * places.at).sum(axis=1) - (places.out @ core.T).max(axis=1))
        return aside, long

    # Places at the walls

    def _places_at_walls(self, width, deep, radius, beside_board, heights):
        """The Places clear of the screws, with a radius each, the board and the openings, for something this deep and wide."""
        key = width, deep, beside_board, heights, tuple(radius(f) for f in self.fixings)
        if key not in self.known:
            places = self._straight(width)
            inside = lambda edge, deep: edge.encloses(places.patches(deep).reshape(-1, 2)).reshape(-1, 35)
            good = inside(self.edge, deep).all(axis=1)
            if self.board:
                good &= ~inside(self.board, beside_board).any(axis=1)
            for f in self.fixings:
                s, off = places.seen((f.hole.x, f.hole.y))
                good &= ~((off < deep + radius(f)) & (s > -radius(f) - 0.5) & (s < width + radius(f) + 0.5))
            for blocked in self.p.blocked:
                taken = [blocked.along(w, *heights, reach=NEAR_WALL) for w in places.walls]
                good &= np.array([all(end < 0 or start > width for start, end in q) for q in taken], bool)
            self.known[key] = places.only(good)
        return self.known[key]

    def _straight(self, width):
        """The Places all along the outline that are flat enough for something of this width."""
        if width not in self.known:
            self.known[width] = Places(width, list(self._flat_walls(width)))
        return self.known[width]

    def _flat_walls(self, width):
        edge = self.edge
        steps = np.linspace(-width / 2, width / 2, 2 * math.ceil(width / 2 / edge.step) + 1)
        corners = np.flatnonzero(self.corner) * edge.step
        for t in self._stations:
            away = (corners - t + edge.length / 2) % edge.length - edge.length / 2
            if (np.abs(away) < width / 2 - edge.step).any():
                continue
            points = self._along(t + steps)
            chord = points[-1] - points[0]
            size = float(np.hypot(*chord))
            if size < width - 0.5:
                continue
            along = chord / size
            out = outward(along)
            offsets = (points - points[0]) @ out
            sag = float(offsets.max() - offsets.min())
            if sag <= MAX_SAG:
                start = (points[0] + points[-1]) / 2 + out * offsets.min() - along * width / 2
                sag = 0.0 if sag < 1e-4 else sag
                yield Wall(_side(out), V(*out), width, V(*start), V(*along), sag)

    def _along(self, t):
        """Points this far along the outline."""
        edge = self.edge
        index, share = np.divmod(np.asarray(t) / edge.step, 1)
        index = index.astype(int) % edge.count
        return edge.points[index] + share[:, None] * (edge.points[(index + 1) % edge.count] - edge.points[index])

    @cached_property
    def _stations(self):
        """How far along the outline to look: about every mm, where it crosses its axes, and at the mirror images of these."""
        edge = self.edge
        found = list(np.arange(0, edge.length, 1.0))
        for k in (0, 1):
            side = edge.points[:, k] - self.axes[k]
            after = np.roll(side, -1)
            found += [(i + side[i] / (side[i] - after[i])) * edge.step for i in np.flatnonzero(side * after < 0)]
        points = self._along(found)
        for flip in FLIPS:
            images = self.axes + (points - self.axes) * flip
            nearest = [_nearest(edge, q) for q in images]
            if max(off for _t, off in nearest) < 0.3:
                found += [t for t, _off in nearest]
        return sorted({round(float(t), 3) % edge.length for t in found})

    def _images(self, places, place):
        """For each of the FLIPS, in the direction of the batteries, the number of the mirror image of each place, or -1."""
        angle = math.radians(place.rotation % 90)
        turn = np.array(((math.cos(angle), -math.sin(angle)), (math.sin(angle), math.cos(angle))))  # to the batteries' frame, for rows
        seen = self.edge.points @ turn
        middle = (seen.min(axis=0) + seen.max(axis=0)) / 2
        at, out = places.at @ turn - middle, places.out @ turn
        found = []
        for flip in FLIPS:
            off = np.hypot(*((at * flip)[:, None] - at[None]).transpose(2, 0, 1)) + 10 * (1 - (out * flip) @ out.T)
            best = off.argmin(axis=1)
            found.append(np.where(off[np.arange(len(at)), best] < MIRRORED, best, -1))
        return found


class Places:
    """Short Walls of one width, and where they are as arrays."""

    def __init__(self, width, walls):
        self.width, self.walls = width, walls
        self.at = np.array([_middle(w) for w in walls]).reshape(-1, 2)
        self.out = np.array([(w.out.x, w.out.y) for w in walls]).reshape(-1, 2)
        self.along = np.stack((-self.out[:, 1], self.out[:, 0]), axis=1)

    def only(self, good):
        return Places(self.width, [w for w, ok in zip(self.walls, good) if ok])

    def seen(self, point):
        """(how far along each, how far from it) this point is"""
        away = np.array(point) - self.at
        return (away * self.along).sum(axis=1) + self.width / 2, -(away * self.out).sum(axis=1)

    def patches(self, deep):
        """Points all over the place in front of each wall, this deep."""
        s, off = (a.ravel() for a in np.meshgrid(np.linspace(-0.5, self.width + 0.5, 7) - self.width / 2, np.linspace(0.3, deep, 5)))
        return self.at[:, None] + self.along[:, None] * s[None, :, None] - self.out[:, None] * off[None, :, None]


# --------------------------------------------------------------------------
# Four ribs
# --------------------------------------------------------------------------
# Each gives lists of four numbers of Places, the best first.  images: Search._images(); against: what speaks against each place


def _both_mirrors(places, images, against, apart):
    across, along, turned = images
    here = np.arange(len(across))
    four = np.stack((here, across, turned, along), axis=1)
    return _best(places, four[(four >= 0).all(axis=1)], against, apart)


def _one_mirror(places, images, against, apart):
    return _best(places, np.concatenate([_two_pairs(image) for image in images[:2]]), against, apart)


def _half_turn(places, images, against, apart):
    return _best(places, _two_pairs(images[2]), against, apart)


def _two_pairs(image):
    """All ways to combine two things and their images."""
    one = [i for i, j in enumerate(image) if j > i]
    one = one[:: max(1, len(one) // 120)]
    return np.array([(i, image[i], j, image[j]) for i, j in itertools.combinations(one, 2)], int).reshape(-1, 4)


def _far_apart(places, _images, against, apart):
    picked = [int(np.argmax(np.round(np.hypot(*(places.at - places.at.mean(axis=0)).T) - against, 3)))]
    while len(picked) < 4:
        near = np.min([np.hypot(*(places.at - places.at[i]).T) for i in picked], axis=0)
        picked.append(int(np.argmax(np.round(near - against, 3))))
    return _best(places, np.array([picked]), against, apart)


def _best(places, fours, against, apart):
    """Those that are far enough from each other, sorted."""
    at = places.at[fours]
    far = np.array([np.hypot(*(at[:, i] - at[:, j]).T) for i, j in itertools.combinations(range(4), 2)])
    worth = far.min(axis=0) + 0.3 * far.mean(axis=0) - against[fours].sum(axis=1) / 2
    order = np.argsort(-np.round(worth, 3), kind="stable")
    return [fours[k].tolist() for k in order if far[:, k].min() > apart][:200]


def _symmetries(images, count):
    """For each two places, how many of the FLIPS leave the pair as it is."""
    here, total = np.arange(count), np.zeros((count, count))
    for image in images:
        swapped = image[:, None] == here[None]
        still = (image == here)
        total += (swapped & swapped.T) | (still[:, None] & still[None])
    return total


# --------------------------------------------------------------------------


class NoRoom(CaseError):
    """At the walls, for what holds the tray."""


def _directions(wire):
    """Of the straight sides over 10 mm, the longest first, in degrees below 90."""
    lines = [e for e in wire.Edges if e.Curve.TypeId in ("Part::GeomLine", "Part::GeomLineSegment") and e.Length > 10]
    found = []
    for edge in sorted(lines, key=lambda e: -e.Length):
        a, b = edge.Vertexes[0].Point, edge.Vertexes[-1].Point
        angle = round(math.degrees(math.atan2(b.y - a.y, b.x - a.x)), 4) % 90
        if min(angle, 90 - angle) > 0.01 and angle not in found:
            found.append(angle)
    return found


def _nearest(edge, point):
    """(how far along the outline, how far from it) the nearest point on it is"""
    a = edge.points
    way = np.roll(a, -1, axis=0) - a
    share = np.clip(((point - a) * way).sum(axis=1) / (way**2).sum(axis=1), 0, 1)
    off = np.hypot(*(a + share[:, None] * way - point).T)
    best = int(off.argmin())
    return (best + share[best]) * edge.step, off[best]


def _in_rect(points, centre, angle, size):
    """Which points are in a turned Rect with this centre."""
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    u, v = np.moveaxis(points - centre, -1, 0)
    return (np.abs(u * cos + v * sin) < size.wide / 2) & (np.abs(v * cos - u * sin) < size.high / 2)


def _side(out):
    """The name of the side that a wall is at, more or less."""
    return max(SIDES, key=lambda name: round(SIDES[name].x * out[0] + SIDES[name].y * out[1], 6))


def _middle(wall):
    at = wall.point(wall.length / 2, 0, 0)
    return np.array((at.x, at.y))


def _spot(wall):
    return Spot(wall.side, wall.length / 2, wall.length, wall)


def _surround(points, centre):
    """Whether these are on all sides of the centre."""
    angles = sorted(math.atan2(y, x) for x, y in points - centre)
    gaps = [b - a for a, b in zip(angles, angles[1:])] + [angles[0] + 2 * math.pi - angles[-1]]
    return max(gaps) < math.pi - 0.05
