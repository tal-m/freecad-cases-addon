# SPDX-License-Identifier: MIT
"""Where the battery tray goes in a case that follows an outline, and what holds it at the walls.

Both can be anywhere along the outline that is straight, or nearly so."""

import math

import numpy as np

from .boards import SIDES, Spot, Wall
from .outline import Outline, Sampled, outward
from .solids import V, CaseError
from .tray_place import Place, needed_at

STEP = 0.5  # of the search, or more in a large case
SLACK = 0.05  # between the batteries' walls and those of the case, more than the clearance
MAX_SAG = 0.4  # of a curved wall behind a rib or finger
KINK = 5.0  # degrees between points of the outline, at a corner
TRIES = 5  # places for each direction of the batteries
APART = 6.0  # between those
OPPOSITE = -0.5  # the most for the dot product of the directions of two fingers


def choose(p, sizes, lay, fixings, hollow, middle, board=None):
    """(Place, ribs, fingers or holding screws), or a CaseError if the batteries do not fit in the Outline of the hollow.

    middle: which places are measured from; board: its edge, if that may be too close to the walls for what holds the tray"""
    return _Search(p, sizes, lay, fixings, hollow, middle, board).run()


class _Search:
    def __init__(self, p, sizes, lay, fixings, hollow, middle, board):
        self.p, self.sizes, self.lay, self.fixings, self.hollow = p, sizes, lay, fixings, hollow
        self.middle = np.array((middle.x, middle.y))
        self.edge = Sampled(hollow.face)
        self.board = Sampled(Outline(board).face) if board else None
        self.problem = "The batteries do not fit inside the outline."
        ways = np.roll(self.edge.points, -1, axis=0) - self.edge.points
        before = np.roll(ways, 1, axis=0)
        turns = np.arctan2(before[:, 0] * ways[:, 1] - before[:, 1] * ways[:, 0], (before * ways).sum(axis=1))
        self.corner = np.abs(np.degrees(turns)) > KINK
        self.pack = lay.inside.around(p.cells.side)

    def run(self):
        straight = [0.0, 90.0, 180.0, 270.0]
        given = self.p.rotation is not None
        for angles in ([float(self.p.rotation)],) if given else (straight + self._along_sides(), [15.0 * k for k in range(24)]):
            places = [place for angle in angles for place in self._places(angle)]
            for place in sorted(places, key=lambda q: q.rank):
                try:
                    return (place, *self._held(place))
                except CaseError as exc:
                    self.problem = str(exc)
        raise CaseError(self.problem)

    def _along_sides(self):
        """The directions of the longest straight sides."""
        lines = [e for e in self.hollow.face.OuterWire.Edges if e.Curve.TypeId == "Part::GeomLine" and e.Length > 10]
        found = []
        for edge in sorted(lines, key=lambda e: -e.Length):
            a, b = edge.Vertexes[0].Point, edge.Vertexes[-1].Point
            angle = round(math.degrees(math.atan2(b.y - a.y, b.x - a.x)), 4) % 90
            if min(angle, 90 - angle) > 0.01 and angle not in found:
                found.append(angle)
        return [angle + 90 * k for angle in found[:4] for k in range(4)]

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
        off = np.hypot(*(spots - self.middle).T)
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
            spots = np.stack([a.ravel() for a in np.meshgrid(xs, ys, indexing="ij")], axis=1)
        return spots[self.edge.encloses(spots)]

    def _fits(self, spots, angle):
        """Where no point of the outline is within the batteries' walls."""
        return self.edge.clear_of(spots, angle, self.pack.around(self.sizes.clear + SLACK))

    # At the walls

    def _held(self, place):
        if not self.p.in_one:
            return [], []
        ribs = self._ribs(place)
        return ribs, [] if self.sizes.hooked else self._fingers(place, ribs)

    def _walls(self, width):
        """A short Wall for a window of this width around every so many points of the outline."""
        edge, found = self.edge, []
        reach = max(1, math.ceil(width / 2 / edge.step))
        for i in range(0, edge.count, max(1, round(1.0 / edge.step))):
            window = np.arange(i - reach, i + reach + 1) % edge.count
            if self.corner[window[1:-1]].any():
                continue
            points = edge.points[window]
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
                found.append(Wall(_side(out), V(*out), width, V(*start), V(*along), sag))
        return found

    def _clear(self, wall, deep, sideways, radius, posts):
        """Whether these screws, with a radius each, leave room for something this deep at a wall."""
        for f in posts:
            s, off = wall.spot(f.hole)
            if off < deep + radius(f) and -radius(f) - sideways < s < wall.length + radius(f) + sideways:
                return False
        return True

    def _ribs(self, place):
        """Four that are far from each other, clear of the spacers, with the batteries between them."""
        for width in (8.0, 6.0, 4.0, 3.0):
            radius = lambda f: max(f.outer, f.boss) if self.sizes.hooked else f.outer
            walls = [w for w in self._walls(width) if self._clear(w, self.sizes.rib + 0.3, 0.5, radius, self.fixings)]
            if self.sizes.hooked:
                walls = [w for w in walls if self._beside(w, place, self.sizes.zone)]
            walls = [w for w in walls if self._beside_board(w, self.sizes.rib + self.sizes.clear)]
            if len(walls) < 4:
                continue
            at = np.array([_middle(w) for w in walls])
            centre = self.middle + (place.x, place.y)
            picked = [int(np.argmax(np.round(np.hypot(*(at - centre).T), 3)))]
            while len(picked) < 4:
                picked.append(int(np.argmax(np.round(np.min([np.hypot(*(at - at[i]).T) for i in picked], axis=0), 3))))
            apart = min(np.hypot(*(at[i] - at[j])) for i in picked for j in picked if i < j)
            if apart > width + 2 and _surround(at[picked], centre):
                return [_spot(walls[i]) for i in picked]
        raise CaseError("There is no room at the walls for ribs under the tray. They can be left out if the board's screws go from the tray into the case.")

    def _fingers(self, place, ribs):
        """Two on opposite sides, or two holding screws."""
        sizes = self.sizes
        across = max(sizes.zone, sizes.beside)
        widths = [2 * sizes.holder.half] if sizes.holder else (min(self.p.shell.tab_width, 12.0), 8.0, 6.0, 5.0)
        post = sizes.clear + (sizes.holder.off + sizes.holder.half if sizes.holder else self.p.shell.engagement)  # or a ridge, that the board passes
        taken = np.array([_middle(r.wall) for r in ribs])
        for width in widths:
            walls = [
                w for w in self._walls(width)
                if self._clear(w, across, 0.5, lambda f: f.boss, self.fixings) and self._beside(w, place, across) and self._beside_board(w, post)
                and all(np.hypot(*(_middle(w) - at)) > (width + r.width) / 2 + 1 for at, r in zip(taken, ribs))
            ]
            if len(walls) < 2:
                continue
            at, out = np.array([_middle(w) for w in walls]), np.array([(w.out.x, w.out.y) for w in walls])
            far = np.hypot(at[:, None, 0] - at[None, :, 0], at[:, None, 1] - at[None, :, 1])
            facing = out @ out.T
            # The line between the two should also go near the batteries.
            centre = self.middle + (place.x, place.y)
            off = np.hypot(*((at[:, None] + at[None, :]) / 2 - centre).transpose(2, 0, 1))
            worth = np.where((facing < OPPOSITE) & (far > width + 2), far - 20 * facing - 2 * off, -np.inf)
            if np.isfinite(worth).any():
                pair = np.unravel_index(int(np.argmax(np.round(worth, 3))), worth.shape)
                return [_spot(walls[i]) for i in sorted(pair)]
        raise CaseError(f"There is no room for {'holding screws' if sizes.holder else 'snaps'} of the tray.")

    def _beside_board(self, wall, deep):
        """Whether the board leaves this much room at a wall."""
        return self.board is None or not self.board.encloses(_patch(wall, deep)).any()

    def _beside(self, wall, place, deep):
        """Whether the batteries leave this much room at a wall, and there is room at all."""
        points = _patch(wall, deep)
        cos, sin = math.cos(math.radians(place.rotation)), math.sin(math.radians(place.rotation))
        u, v = (points - self.middle - (place.x, place.y)).T
        x, y = np.abs(u * cos + v * sin), np.abs(v * cos - u * sin)
        return not ((x < self.pack.wide / 2) & (y < self.pack.high / 2)).any() and bool(self.edge.encloses(points).all())


def _patch(wall, deep):
    """Points all over the place in front of a wall."""
    return np.array([
        (q.x, q.y) for s in np.linspace(-0.5, wall.length + 0.5, 7) for q in (wall.point(s, off, 0) for off in np.linspace(0.3, deep, 5))
    ])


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
