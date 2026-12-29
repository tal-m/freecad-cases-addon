# SPDX-License-Identifier: MIT
"""A box for batteries that lie side by side: what stands on its floor, holes, and the contents."""

import math

import Part

from .battery_layout import ENDS
from .screws import counted
from .solids import V, block, polygon, x_prism, y_prism

MERGE = 0.2  # overlap with the walls, so that everything becomes one solid


def build(p, lay, split):
    """(solid to add to the empty box, solids to cut from it).  split: height of the walls."""
    y0, y1 = lay.y0 - MERGE, lay.y1 + MERGE
    if lay.run:
        y1 = lay.y1 - lay.duct  # the rest is left open for the wire
    adds = []
    if lay.lift > 1e-6:
        adds.append(block(-lay.rail, lay.rail, y0, y1, -MERGE, lay.lift))
    if lay.grip:
        adds += lay.grip.walls(lay, lay.lift - MERGE)
    elif lay.run:
        adds += _wire_ledge(lay, split)
    for end in ENDS:
        adds += _rails(p, lay, end, y0, y1, split)
    if lay.divider > 0:
        for y in lay.ys[1:]:
            middle = y - p.pitch / 2
            adds.append(
                block(-lay.rail - 0.1, lay.rail + 0.1, middle - lay.wall / 2, middle + lay.wall / 2, -MERGE, min(lay.divider + lay.lift, split))
            )
    solid = adds[0].fuse(adds[1:]) if len(adds) > 1 else adds[0]
    slits = _slits(lay, split)
    if slits:
        solid = solid.cut(slits)
    holes = [cut for q, y in lay.terminals() for cut in tab_hole(p, lay, q, y)] if p.tabs_below else []
    return solid, holes + _signs(p, lay)


def _wire_ledge(lay, split):
    """Keeps the last battery in line, above the wire; its underside is a 45 degree slope."""
    low, over = lay.duct, lay.y1 - lay.half
    if over <= 0.05 or split <= low + over + 1:
        return []
    half, wall = max(1.0, lay.rail - 6), lay.y1 + MERGE
    return [x_prism([(wall, low - MERGE), (lay.half, low + over), (lay.half, split), (wall, split)], -half, half)]


def _rails(p, lay, end, y0, y1, split):
    """The slots for the plates at one end."""
    solids = []
    plates = lay.plates_at(end)
    rear = lay.back + (lay.backing if lay.trench[end] else MERGE)

    def add(x_front, x_rear, a, b, top):
        if b > a + 1e-6:
            solids.append(block(end * x_front, end * x_rear, a, b, -MERGE, top))

    if lay.trench[end]:
        add(lay.back, rear, y0, y1, split)
    # Between the plates, and between them and the side walls; the rails also reach over the plates.
    c = p.clearance
    starts = [y0] + [q.y1 + c for q in plates]
    stops = [q.y0 - c for q in plates] + [y1]
    over = c + lay.overlap
    for i, (a, b) in enumerate(zip(starts, stops)):
        add(lay.front, rear, a, b, split)
        add(lay.rail, lay.front, a - (over if i > 0 else 0), b + (over if i < len(plates) else 0), split)
    if lay.seat > 1e-6:  # what the plates stand on
        add(lay.rail, rear, y0, y1, lay.seat)
    for q in plates:
        if len(q.cells) == 2:  # hold a double plate in the middle as well
            middle = (q.y0 + q.y1) / 2
            add(lay.rail, lay.front, middle - lay.wall / 2, middle + lay.wall / 2, split)
        solids += [_bump(lay, end, lay.ys[i] + at, half) for i in q.cells for at, half in lay.bumps[end]]
    return solids


def _bump(lay, end, y, half):
    """A plate bows over this on its way down and is then held below it."""
    z, high, root = lay.plate_top + 0.1, lay.bump, end * (lay.back + 0.1)
    return y_prism([(root, z - 0.1), (end * (lay.back - high), z + high), (root, z + 2 * high + 0.1)], y - half, y + half)


def _slits(lay, split):
    """Ways for the wires from the terminals to the trenches."""
    half = lay.slit / 2
    return [
        block(q.end * (lay.back - 0.01), q.end * (lay.back + lay.backing + 0.01), y - half, y + half, 0, split + 1)
        for q, y in lay.terminals()
        if lay.trench[q.end]
    ]


def _signs(p, lay):
    """Plus and minus signs to cut into the floor."""
    depth = min(2 * p.layer, p.floor - 2 * p.layer)
    if depth <= 1e-6:
        return []
    arm, half = 0.16 * p.diameter, max(0.8, 0.05 * p.diameter) / 2
    low, top = lay.lift - depth, lay.lift + 0.01
    cuts = []
    for i, y in enumerate(lay.ys):
        plus = lay.plus_end(i, p) * 0.3 * p.length
        cuts += [block(x - half, x + half, y - arm, y + arm, low, top) for x in (plus, -plus)]
        cuts.append(block(plus - arm, plus + arm, y - half, y + half, low, top))
    return cuts


def tab_hole(p, lay, plate, y):
    """A hole in the floor for a contact's tab, and below a raised floor a pocket to reach it."""
    end, half = plate.end, p.tab / 2 + p.clearance + 0.1
    cuts = [block(end * lay.front, end * lay.back, y - half, y + half, -p.floor - 0.01, lay.seat + 0.01)]
    deep = p.bottom - p.floor
    if deep > 1e-6:
        wide = min(6.0, deep)

        def ring(grown, z):
            a, b, h = end * (lay.front - grown), end * lay.back, half + grown
            return polygon([V(a, y - h, z), V(b, y - h, z), V(b, y + h, z), V(a, y + h, z)])

        low = -p.floor - wide
        cuts.append(Part.makeLoft([ring(0, -p.floor), ring(wide, low)], True, True))
        cuts.append(block(end * (lay.front - wide), end * lay.back, y - half - wide, y + half + wide, -p.bottom - 1, low))
    return cuts


def exit_height(p, split, low):
    """Height of the wire hole: near the top, where a wire is easy to feed, if nothing is there."""
    radius = p.wire_hole / 2
    return radius + 0.2 if low else max(radius + 0.2, split - 0.8 - math.sqrt(2) * radius)


def wire_exit(p, wall, z, thick, side):
    """The hole for the wires along X, through what is this thick from a wall's inner side on, pointed so that it prints without a bridge.

    Only the wall itself, `side` thick, has a closed hole.  What is outside it gets a groove that is open
    below, so that a wire never has to go through a long bore.
    """
    radius = p.wire_hole / 2
    half = radius / math.sqrt(2)
    a, b = wall - 0.01, wall + thick + 1
    hole = Part.makeCylinder(radius, b - a, V(a, 0, z), V(1, 0, 0))
    cuts = [hole.fuse(x_prism([(-half, z + half), (0, z + 2 * half), (half, z + half), (0, z)], a, b))]
    if thick > side + 1.5:
        wide, top, low = radius + 0.3, z + half - 0.3, -p.bottom - 1
        cuts.append(x_prism([(-wide, low), (wide, low), (wide, top), (0, top + wide), (-wide, top)], wall + side, wall + 300))
    return cuts


# --------------------------------------------------------------------------
# To look at
# --------------------------------------------------------------------------


def needed(p, lay):
    """The contacts to buy."""
    if p.parallel:
        return f"{p.count} spring and {p.count} dimple contacts"
    doubles = sum(len(plate.cells) == 2 for plate in lay.plates)
    return "1 spring and 1 dimple contact" + (f", {counted(doubles, 'double contact')}" if doubles else "")


def contents(p, lay):
    """The batteries and contacts, drawn in place."""
    shapes = []
    for i, y in enumerate(lay.ys):
        end = lay.plus_end(i, p)
        plus, minus = lay.ends(i, p)
        toward_plus = V(end, 0, 0)
        nub = max(p.nub, 0.01)
        body = Part.makeCylinder(p.diameter / 2, p.length - nub, V(minus, y, lay.axis), toward_plus)
        shapes.append(body.fuse(Part.makeCylinder(0.19 * p.diameter, nub, V(plus - end * nub, y, lay.axis), toward_plus)))
        sheet = end * (lay.back - p.metal)
        wide = p.spring_width / 2
        shapes.append(Part.makeCone(wide, 0.8 * wide, p.fitted, V(-sheet, y, lay.axis), toward_plus))
        base, top = p.dimple_base / 2, max(0.1, p.dimple_top / 2)
        dimple = p.dimple - p.metal, V(sheet, y, lay.axis), toward_plus * -1
        shapes.append(Part.makeCylinder(base, *dimple) if abs(base - top) < 1e-6 else Part.makeCone(base, top, *dimple))
    return Part.makeCompound(shapes + [plate(p, lay, q) for q in lay.plates])


def plate(p, lay, q):
    """A sheet with a small fold at each side that fills the slot, and the tab if it is used."""
    end, back = q.end, lay.back
    parts = [block(end * (back - p.metal), end * back, q.y0, q.y1, lay.seat, lay.plate_top)]
    if p.plate_thickness > p.metal + 0.05:
        for a, b in ((q.y0, q.y0 + p.metal), (q.y1 - p.metal, q.y1)):
            parts.append(block(end * (back - p.plate_thickness), end * back, a, b, lay.axis - 1, lay.axis + 1))
    if q.terminal and p.tabs_below and p.tab_length > p.tab / 2:
        y, radius = lay.ys[q.cells[0]], p.tab / 2
        x, z = min(end * (back - p.metal), end * back), lay.seat - p.tab_length + radius
        parts.append(block(x, x + p.metal, y - radius, y + radius, z, lay.seat + 0.1))
        parts.append(Part.makeCylinder(radius, p.metal, V(x, y, z), V(1, 0, 0)))
        hole = Part.makeCylinder(min(0.5, radius / 2), p.metal + 2, V(x - 1, y, z), V(1, 0, 0))
        return parts[0].fuse(parts[1:]).cut(hole)
    return parts[0].fuse(parts[1:]) if len(parts) > 1 else parts[0]
