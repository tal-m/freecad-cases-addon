# SPDX-License-Identifier: MIT
"""Triangles of a shape, to measure it without cutting solids: so it also works for imported models that are not quite sound."""

import numpy as np

FINE, COARSE = 0.05, 0.3  # largest distance of the triangles from the surface
MANY = 200_000  # triangles


def triangles(shape):
    """An array of [triangle][corner][x, y, z]."""
    points, facets = shape.tessellate(FINE)
    if len(facets) > MANY:
        points, facets = shape.copy().tessellate(COARSE)
    return np.array([tuple(q) for q in points])[np.array(facets)] if facets else np.zeros((0, 3, 3))


def crossings(shape, k, value):
    """(starts, ends) of the lines in which triangles meet a plane, where coordinate k has this value."""
    over = shape[:, :, k] > value
    shape = shape[over.any(axis=1) & ~over.all(axis=1)]
    if not len(shape):
        return np.zeros((0, 3)), np.zeros((0, 3))
    over = shape[:, :, k] > value
    alone = np.where(over.sum(axis=1) == 1, over.argmax(axis=1), (~over).argmax(axis=1))  # the corner on its own side
    row = np.arange(len(shape))
    a, b, c = shape[row, alone], shape[row, (alone + 1) % 3], shape[row, (alone + 2) % 3]
    meet = lambda p, q: p + (q - p) * ((value - p[:, k]) / (q[:, k] - p[:, k]))[:, None]
    return meet(a, b), meet(a, c)
