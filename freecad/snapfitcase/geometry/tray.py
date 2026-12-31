# SPDX-License-Identifier: MIT
"""The battery tray in a case from a sketch: a battery case without lid, on the plate that tray_plate makes."""

import math
from dataclasses import replace

import Part

from . import battery_inside, tray_plate
from .battery_inside import tab_hole
from .battery_layout import ENDS, ROOM
from .boards import NUT
from .solids import V, CaseError, block, cylinder, finished, turned, without


RIB = 2.5  # room for the ribs at the walls


def build(p, sizes, lay, screws, result):
    """The tray.  screws: all Fixings and Holders."""
    plugs = [blocked.solid(p.shell.clearance) for blocked in p.blocked if blocked.deep > 0]
    try:
        return _build(p, sizes, lay, screws, result, plugs)
    except CaseError:
        if not plugs:
            raise
        return _build(p, sizes, lay, screws, result, [])  # too much is in the way; the openings tell about that


def _build(p, sizes, lay, screws, result, plugs):
    """plugs: what to leave free for them"""
    lev, floor = result.levels, p.floor
    under = lev.tray
    # Not from the differences of heights in the case, whose rounding errors would split faces.
    bottom = floor + result.raised
    cells = replace(p.cells, bottom=bottom)
    put = lambda shape: turned(shape, result.turn)

    whole = tray_plate.limits(p, sizes, result)
    notches, fingers = _fingers(p, sizes, result)
    notches += [post.column(under - 1, under + 99, p.shell.clearance) for post in result.posts if post.intrudes]
    notches += plugs
    plate = without(tray_plate.build(p, sizes, lay, screws, result, whole, under, under + floor), notches)
    if plugs and len(plate.Solids) > 1:  # two of them can cut a corner off
        plate = max(plate.Solids, key=lambda solid: solid.Volume)
    bosses, cuts = [], []
    for screw in screws:
        boss, holes = _seat(screw, floor, under, lev.walls + 1, result.inside)
        bosses += boss
        cuts += holes
    # The bosses give way to the batteries, contacts and edges of the tray.
    space, limits = [put(shape) for shape in _space(cells, lay)], whole(under, under + 99)
    bosses = [solid for boss in bosses for solid in boss.common(limits).cut(space + notches).Solids]
    if cells.tabs_below:
        cuts += [put(cut) for contact, y in lay.terminals() for cut in tab_hole(cells, lay, contact, y)]
    if lay.channels:
        cuts.append(put(_wire_hole(p, sizes, lay, bottom, screws, result)))
    solid = put(_box(cells, lay)).fuse([plate, *fingers, *bosses]).cut(cuts)
    return finished(solid, "tray")


def _box(cells, lay):
    """For the batteries, open at the top."""
    r = lay.inside
    solid, cuts = battery_inside.build(cells, lay, lay.walls)
    empty = r.outline().prism(cells.side, -cells.bottom, lay.walls).cut(block(r.x0, r.x1, r.y0, r.y1, 0, lay.walls + 1))
    return without(empty.fuse(solid), cuts)


def _fingers(p, sizes, result):
    """(notches in the plate, the spring fingers that stand in them, or none if there are hooks on the base)"""
    c, floor, low, tooth = p.shell.clearance, p.floor, result.levels.tray, result.levels.tooth
    face = c + sizes.inset
    back = face + sizes.thick
    chamfer = p.shell.engagement + 0.3
    finger = [
        (face, low), (face, tooth - sizes.inset), (c, tooth), (c, tooth + 0.3),
        (c + chamfer, tooth + 0.3 + chamfer), (back, tooth + 0.3 + chamfer), (back, low),
    ]
    notches, fingers = [], []
    for spot in result.fingers:
        wall, start, end = spot.wall, spot.middle - spot.width / 2, spot.middle + spot.width / 2
        far = -1 - wall.sag
        notch = [(far, low - 1), (face, low - 1), (face, low + floor + 1), (far, low + floor + 1)]
        notches.append(wall.prism(notch, start - 0.4, end + 0.4))
        fingers.append(wall.prism(finger, start, end))
    for spot in result.ribs if sizes.hooked else ():
        wall, half, edge = spot.wall, spot.width / 2 + 0.1 + c, sizes.edge + c
        notch = [(-1 - wall.sag, low - 1), (edge, low - 1), (edge, low + floor + 9), (-1 - wall.sag, low + floor + 9)]
        notches.append(wall.prism(notch, spot.middle - half, spot.middle + half))
    return notches, fingers


def _seat(screw, floor, under, top, inside):
    """([boss], cuts) for a head, nut or insert, with room to put it in from above."""
    x, y = screw.hole.x, screw.hole.y
    seat, rim = under + screw.seat, under + screw.top
    boss = [cylinder(x, y, under, under + screw.collar, screw.boss)] if screw.collar > floor + 1e-6 else []
    if screw.held == NUT:
        pocket = screw.hexagon(screw.pocket, seat, rim + 0.01, inside)
    else:
        pocket = cylinder(x, y, seat, rim + 0.01, screw.pocket)
    return boss, [cylinder(x, y, under - 0.5, seat + 0.5, screw.bore), pocket, cylinder(x, y, rim, top, screw.pocket + 0.2)]


def _wire_hole(p, sizes, lay, bottom, screws, result):
    """In the floor of the trench, for both wires to the board, where no spacer, rib or screw is below it."""
    x, half = lay.out * (lay.back + lay.backing + lay.duct / 2), lay.duct + 0.2
    walls = [(spot.wall, spot) for spot in result.ribs]

    def is_free(y):
        at = result.turn.multVec(V(x, y))
        clear = all(math.hypot(s.hole.x - at.x, s.hole.y - at.y) > max(s.outer, s.room) + half + 0.3 for s in screws)
        spots = [(abs(wall.spot(at)[0] - rib.middle) - rib.width / 2, wall.spot(at)[1]) for wall, rib in walls]
        return clear and all(along > half or off > max(RIB, sizes.rib) + half for along, off in spots)

    steps = [sign * k / 4 for k in range(int(4 * (lay.half - half)) + 1) for sign in (1, -1)]
    free = [y for y in steps if is_free(y)]
    if not free:
        result.warnings.append("A screw, spacer or rib is below the hole for the wires in the tray; lead them around it.")
    y = (free or [0.0])[0]
    return block(x - lay.duct / 2, x + lay.duct / 2, y - half, y + half, -bottom - 1, 0.01)


def _space(cells, lay):
    """What the batteries and contacts need."""
    space = [Part.makeCylinder((cells.diameter + ROOM) / 2, 2 * lay.rail, V(-lay.rail, y, lay.axis), V(1, 0, 0)) for y in lay.ys]
    r = lay.inside
    space += [block(end * lay.back, r.x0 if end < 0 else r.x1, r.y0, r.y1, 0, 99) for end in ENDS if lay.trench[end]]
    if lay.run:
        space.append(block(r.x0, r.x1, r.y1 - lay.duct, r.y1, 0, 99))
    space += [block(-lay.rail, lay.rail, y - lay.bay / 2, y + lay.bay / 2, lay.axis, lay.axis + 99) for y in lay.ys]
    return space + [block(end * lay.rail, end * lay.back, lay.y0, lay.y1, lay.seat, 99) for end in ENDS]
