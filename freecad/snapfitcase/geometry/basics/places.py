# SPDX-License-Identifier: MIT
"""Places along the edge of a face that are flat enough for tabs, hooks and latches."""

import math
from dataclasses import dataclass

import numpy as np

import FreeCAD as App

from .solids import UP, V


@dataclass
class Tab:
    """A place on a wall."""

    placement: App.Placement  # X along the wall, Y into it, Z up; origin on the wall
    width: float
    sag: float  # how far the wall falls away behind the origin
    flip: bool = False  # latch mounts mirrored along X, with the nuts at the other end


def outward(tangent):
    """To the right of the direction of travel, which is counter-clockwise."""
    return np.array((tangent[1], -tangent[0]))


class Sampled:
    """Evenly spaced points on an outline, to look for places flat enough for a tab."""

    def __init__(self, face):
        wire = face.OuterWire
        self.length = wire.Length
        self.count = int(min(2000, max(400, self.length / 0.4)))
        points = np.array([(p.x, p.y) for p in wire.discretize(Number=self.count + 1)][:-1])
        following = np.roll(points, -1, axis=0)
        if np.sum(points[:, 0] * following[:, 1] - following[:, 0] * points[:, 1]) < 0:
            points = points[::-1].copy()  # counter-clockwise
        self.points = points
        self.step = self.length / self.count

    def _reach(self, window):
        """Samples to each side of the middle of a window."""
        return max(1, int(round(window / 2 / self.step)))

    def frame(self, i, window):
        """(origin, tangent, sag) of the stretch of wall centred on sample i."""
        reach = self._reach(window)
        points = self.points[np.arange(i - reach, i + reach + 1) % self.count]
        chord = points[-1] - points[0]
        size = np.hypot(*chord)
        if size < 1e-6:
            return None
        tangent = chord / size
        out = outward(tangent)
        middle = (points[0] + points[-1]) / 2
        offsets = (points - middle) @ out
        return middle + out * offsets.max(), tangent, float(offsets.max() - offsets.min())

    def sags(self, window):
        """The sag of frame() for every sample at once."""
        reach = self._reach(window)
        around = (np.arange(self.count)[:, None] + np.arange(-reach, reach + 1)) % self.count
        points = self.points[around]
        chord = points[:, -1] - points[:, 0]
        size = np.maximum(np.hypot(chord[:, 0], chord[:, 1]), 1e-9)
        out = np.stack((chord[:, 1], -chord[:, 0]), axis=1) / size[:, None]
        offsets = np.einsum("ijk,ik->ij", points - points[:, :1], out)
        return offsets.max(axis=1) - offsets.min(axis=1)

    def blocked(self, origin, tangent, x0, x1, reach):
        """Does other wall stand in the way of x0..x1 along, 0..reach outward?"""
        relative = self.points - origin
        x, y = relative @ tangent, relative @ outward(tangent)
        return bool(np.any((x > x0) & (x < x1) & (y > 0.05) & (y < reach)))

    def encloses(self, points):
        """Which points are inside the outline."""
        a = self.points
        b = np.roll(a, -1, axis=0)
        inside = np.zeros(len(points), bool)
        for (x0, y0), (x1, y1) in zip(a, b):
            if y0 != y1:
                crosses = (points[:, 1] < y0) != (points[:, 1] < y1)
                inside ^= crosses & (points[:, 0] < x0 + (points[:, 1] - y0) * (x1 - x0) / (y1 - y0))
        return inside

    def clear_of(self, middles, angle, size):
        """For which of these places of its middle a turned Rect of this size does not touch the outline."""
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        turn = np.array(((cos, -sin), (sin, cos)))  # to the frame of the Rect, for rows
        edge, seen = self.points @ turn, middles @ turn
        good = np.ones(len(middles), bool)
        for k in range(0, len(middles), 4000):
            some = seen[k : k + 4000]
            near = (np.abs(some[:, None, 0] - edge[None, :, 0]) < size.wide / 2) & (np.abs(some[:, None, 1] - edge[None, :, 1]) < size.high / 2)
            good[k : k + 4000] = ~near.any(axis=1)
        return good

    def farthest(self, normal):
        """How far the outline reaches in this direction."""
        return (self.points @ normal).max()

    def tab(self, i, window, width):
        origin, tangent, sag = self.frame(i, window)
        turn = App.Rotation(UP, math.degrees(math.atan2(tangent[1], tangent[0])))
        return Tab(App.Placement(V(origin[0], origin[1], 0), turn), width, sag)

    def spread(self, good, count, width, pitch):
        """Up to count sample indices, evenly spread over the usable ones, at least pitch apart."""
        good = np.asarray(good)
        if not len(good):
            return []
        # Start after the largest gap, so that a stretch across the seam stays in one piece.
        gaps = np.diff(np.append(good, good[0] + self.count))
        first = (int(np.argmax(gaps)) + 1) % len(good)
        order = np.concatenate((good[first:], good[:first] + self.count))
        start, end = order[0] * self.step, order[-1] * self.step
        usable = end - start + width

        def far_enough(picks):
            following = picks[1:] + [picks[0] + self.count]
            return len(picks) == 1 or all((b - a) * self.step >= pitch for a, b in zip(picks, following))

        for k in range(count, 0, -1):
            even = [start - width / 2 + usable * (j + 0.5) / k for j in range(k)]
            # If evenly spread ones are too close together, move them out to the ends.
            apart = [start + (end - start) * j / (k - 1) for j in range(k)] if k > 1 else even
            for wanted in (even, apart):
                picks = [int(order[np.argmin(np.abs(order * self.step - x))]) for x in wanted]
                if far_enough(picks):
                    return [i % self.count for i in picks]
        return []


def place_tabs(face, width, spacing, max_sag, margin, reach, slide, count=0, min_width=5.0):
    """Spread tabs over the straight-enough parts of the outline: (tabs, whether they are all around).

    count: at most this many instead, as evenly as possible; zero to go by the spacing
    margin: free wall wanted either side of a tab.  slide: extra free length on
    the +X side, for clips.  Narrower tabs are tried where the full width does
    not fit; clips all share one width.
    """
    sampled = Sampled(face)
    length = sampled.length
    widths = list(dict.fromkeys(w for w in (max(min_width, width * share) for share in (1, 0.8, 0.6, 0.45)) if w <= width)) or [width]
    chosen = []  # (position, Tab)

    def clear(position, others, distance):
        return all(min((position - o) % length, (o - position) % length) >= distance for o, _tab in others)

    def balanced():
        return _balanced([position for position, _tab in chosen], length)

    for w in widths:
        window = w + 2 * margin
        if window >= length / 2:
            continue
        slide_length = w * 1.05 if slide else 0
        pitch = window + 2 + slide_length
        good = [False] * sampled.count
        for i in np.flatnonzero(sampled.sags(window) <= max_sag):
            frame = sampled.frame(i, window)
            good[i] = frame is not None and not sampled.blocked(*frame[:2], -window / 2, window / 2 + slide_length, reach)
        if count:
            picks = sampled.spread(np.flatnonzero(good), count, w, pitch)
            if len(picks) > len(chosen):
                chosen = [(i * sampled.step, sampled.tab(i, window, w)) for i in picks]
            if len(picks) == count:
                break
            continue
        found = []
        for centre in _centres(good, sampled, w, spacing, pitch):
            # Tabs from an earlier, wider pass already serve their neighbourhood.
            if clear(centre, chosen, max(pitch, 0.6 * spacing)) and clear(centre, found, pitch):
                found.append((centre, sampled.tab(int(round(centre / sampled.step)) % sampled.count, window, w)))
        chosen += found
        if slide:
            if balanced():
                break
            if w != widths[-1]:
                chosen = []
    chosen.sort(key=lambda item: item[0])
    return [tab for _position, tab in chosen], balanced()


def _centres(good, sampled, width, spacing, pitch):
    """Positions for tabs, spread evenly over each stretch of good samples."""
    if all(good):
        count = int(min(max(3, round(sampled.length / spacing)), sampled.length // pitch))
        return [sampled.length * k / count for k in range(count)]
    centres, run = [], []
    start = good.index(False)
    for k in range(start, start + sampled.count + 1):
        if good[k % sampled.count] and k < start + sampled.count:
            run.append(k)
        elif run:
            a, b = run[0] * sampled.step, run[-1] * sampled.step
            usable = b - a + width
            count = max(1, min(round(usable / spacing), int((b - a) // pitch) + 1))
            centres += [min(max(a - width / 2 + usable * (j + 0.5) / count, a), b) for j in range(count)]
            run = []
    return centres


def _balanced(positions, length):
    if len(positions) < 2:
        return False
    positions = sorted(positions)
    gaps = [b - a for a, b in zip(positions, positions[1:])] + [positions[0] + length - positions[-1]]
    return max(gaps) <= 0.62 * length
