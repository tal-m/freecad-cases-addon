# SPDX-License-Identifier: MIT
"""The holes of a grill."""

import math

import Part

from ..basics.solids import V, need, polygon

HEXAGONS, GRID, BARS = PATTERNS = ["Hexagons", "Grid", "Bars"]
LONGEST = 25.0  # bars without another one across them
MOST_HOLES = 1000


def holes(face, turn, pattern, gap, bar):
    """The holes of a grill in a face.  turn: of its upright direction, from y"""
    straight = face.copy()
    straight.Placement = turn.inverse() * straight.Placement
    box = straight.optimalBoundingBox(False)
    centre = box.Center
    columns = _shared(box.XLength, gap, bar)
    if pattern == HEXAGONS:
        radius, across, along = gap / math.sqrt(3), gap + bar, (gap + bar) * math.sqrt(3) / 2
        many = math.ceil(box.XLength / across / 2) + 1, math.ceil(box.YLength / along / 2) + 1
        need(4 * many[0] * many[1] <= 2 * MOST_HOLES, "This grill has too many holes. Make the gaps larger, or the opening smaller.")
        corners = [(radius * math.sin(k * math.pi / 3), radius * math.cos(k * math.pi / 3)) for k in range(6)]
        middles = [((i + j % 2 / 2) * across, j * along) for i in range(-many[0], many[0] + 1) for j in range(-many[1], many[1] + 1)]
    else:
        high = box.YLength + bar
        rows = _shared(box.YLength, gap if pattern == GRID else high / math.ceil(high / LONGEST) - bar, bar)
        need(len(columns[1]) * len(rows[1]) <= MOST_HOLES, "This grill has too many holes. Make the gaps larger, or the opening smaller.")
        x, y = columns[0] / 2, rows[0] / 2
        corners = [(-x, -y), (x, -y), (x, y), (-x, y)]
        middles = [(a, b) for a in columns[1] for b in rows[1]]
    cells = []
    for x, y in middles:
        ring = [V(centre.x + x + a, centre.y + y + b) for a, b in corners]
        cells.append(Part.Face(polygon(ring)))
    whole = cells[0].Area
    found = [f for f in straight.common(Part.makeCompound(cells)).Faces if f.Area > 0.15 * whole or len(cells) == 1]
    need(found, "The opening is too small for a grill with these gaps.")
    for hole in found:
        hole.Placement = turn * hole.Placement
    return found


def _shared(size, gap, bar):
    """(width of the gaps, their middles) across an opening, with bars that are at least this wide between them"""
    count = int((size + bar) / (gap + bar) + 1e-6)
    if count < 2:
        return min(size, gap) if count else size, [0.0]
    pitch = (size - gap) / (count - 1)
    return gap, [(i - (count - 1) / 2) * pitch for i in range(count)]
