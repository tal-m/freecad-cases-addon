# SPDX-License-Identifier: MIT
"""What a component looks like from one side, measured on its triangles."""

from functools import cached_property

import numpy as np

from ..basics.mesh import crossings

NEAR = 1e-4
STEP = 0.5  # the least


def _clip(a, b, k, low, high):
    """Lines from a to b, cut off where coordinate k is not between two values."""
    at, step = a[:, k], b[:, k] - a[:, k]
    flat = np.abs(step) < 1e-9
    safe = np.where(flat, 1.0, step)
    one, two = (low - at) / safe, (high - at) / safe
    first = np.where(flat, 0.0, np.minimum(one, two))
    last = np.where(flat, 1.0, np.maximum(one, two))
    keep = np.where(flat, (at >= low) & (at <= high), (last >= 0) & (first <= 1))
    first, last = (np.clip(s, 0, 1)[keep, None] for s in (first, last))
    a, b = a[keep], b[keep]
    return a + first * (b - a), a + last * (b - a)


class Side:
    """One side of a component.

    Its coordinates: u outward on this side, t along it, and z away from the wall."""

    def __init__(self, shape, axis, sign):
        """shape: triangles; axis: 0 for a side towards X, 1 for Y; sign: 1 or -1, which of the two"""
        self.axis, self.sign = axis, sign
        self.shape = np.stack([sign * shape[:, :, axis], shape[:, :, 1 - axis], shape[:, :, 2]], axis=2)
        self.low, self.high = float(self.shape[:, :, 1].min()), float(self.shape[:, :, 1].max())

    @property
    def span(self):
        return self.high - self.low

    @property
    def middle(self):
        return (self.low + self.high) / 2

    def points(self, t0, t1, u0=None, u1=None):
        """Corners of the surface between t0 and t1, and between u0 and u1: whatever is linear on it is largest at one of them."""
        t0, t1 = t0 + NEAR, t1 - NEAR
        shape = self.shape
        shape = shape[(shape[:, :, 1].max(axis=1) >= t0) & (shape[:, :, 1].min(axis=1) <= t1)]
        lines = [_clip(shape[:, i], shape[:, (i + 1) % 3], 1, t0, t1) for i in range(3)]
        if u0 is not None:
            lines += [crossings(shape, 1, t) for t in (t0, t1)]
        a, b = (np.concatenate(ends) for ends in zip(*lines))
        if u0 is not None:
            a, b = _clip(a, b, 0, u0, 1e9 if u1 is None else u1)
        return np.concatenate([a, b])

    def edge(self, t0, t1):
        """How far it reaches out there, or None."""
        points = self.points(t0, t1)
        return float(points[:, 0].max()) if len(points) else None

    def rows(self, t0, t1, step=1.0):
        """The same for each millimetre."""
        ends = np.linspace(t0, t1, max(1, round((t1 - t0) / step)) + 1)
        return [self.edge(a, b) for a, b in zip(ends, ends[1:])]

    @cached_property
    def steps(self):
        """Places along it where something sticks out or in at once, unlike where it is round."""
        count = max(8, min(400, round(self.span / 0.25)))
        reach = np.array(self.rows(self.low, self.high, self.span / count), dtype=float)
        size, jumps = self.span / len(reach), np.abs(np.diff(reach))
        around = np.maximum(np.append(jumps[1:], 0), np.insert(jumps[:-1], 0, 0))
        return [self.low + size * (i + 1) for i in np.flatnonzero((jumps > STEP) & (jumps > 3 * around))]
