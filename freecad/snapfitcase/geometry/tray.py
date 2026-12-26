# SPDX-License-Identifier: MIT
"""The battery tray in a board case: a battery case without lid, on a plate as large as the hollow."""

from dataclasses import replace

import Part

from . import battery_case
from .battery_inside import tab_hole
from .battery_layout import ENDS, ROOM
from .battery_plan import levels
from .boards import NUT, Wall
from .solids import V, block, cylinder, finished, turned, without, z_prism


def build(p, sizes, lay, screws, result):
    """(tray, the battery case it is made from).  screws: all Fixings and Holders."""
    lev, floor = result.levels, p.floor
    under = lev.tray
    # Not from the differences of heights in the case, whose rounding errors would split faces.
    bottom = floor + result.raised
    made = battery_case.build(replace(p.cells, height_total=levels(p.cells, lay).top + bottom))
    cells = replace(p.cells, bottom=bottom)
    put = lambda shape: turned(shape, result.turn)

    edge = _edge(result.inside, p.shell.clearance)
    notches, fingers = _fingers(p, sizes, result)
    plate = without(z_prism(edge, under, under + floor), notches)
    bosses, cuts = [], []
    for screw in screws:
        boss, holes = _seat(screw, floor, under, lev.walls + 1, result.inside)
        bosses += boss
        cuts += holes
    # The bosses give way to the batteries, contacts and edges of the tray.
    space, limits = [put(shape) for shape in _space(cells, lay)], z_prism(edge, under, under + 99)
    bosses = [solid for boss in bosses for solid in boss.common(limits).cut(space + notches).Solids]
    if cells.tabs_below:
        cuts += [put(cut) for contact, y in lay.terminals() for cut in tab_hole(cells, lay, contact, y)]
    solid = put(made.base).fuse([plate, *fingers, *bosses]).cut(cuts)
    return finished(solid, "tray"), made


def _edge(inside, clearance):
    """The plate's outline, with its corners cut off, as those of the base may be a little round."""
    r, m = inside.grown(-clearance, -clearance, -clearance, -clearance), 0.6
    return [
        (r.x0 + m, r.y0), (r.x1 - m, r.y0), (r.x1, r.y0 + m), (r.x1, r.y1 - m),
        (r.x1 - m, r.y1), (r.x0 + m, r.y1), (r.x0, r.y1 - m), (r.x0, r.y0 + m),
    ]


def _fingers(p, sizes, result):
    """(notches in the plate, the spring fingers that stand in them)"""
    c, floor, low, tooth = p.shell.clearance, p.floor, result.levels.tray, result.levels.tooth
    face = c + sizes.inset
    back = face + sizes.thick
    chamfer = p.shell.engagement + 0.3
    notch = [(-1, low - 1), (face, low - 1), (face, low + floor + 1), (-1, low + floor + 1)]
    finger = [
        (face, low), (face, tooth - sizes.inset), (c, tooth), (c, tooth + 0.3),
        (c + chamfer, tooth + 0.3 + chamfer), (back, tooth + 0.3 + chamfer), (back, low),
    ]
    notches, fingers = [], []
    for spot in result.fingers:
        wall, start, end = Wall(spot.side, result.inside), spot.middle - spot.width / 2, spot.middle + spot.width / 2
        notches.append(wall.prism(notch, start - 0.4, end + 0.4))
        fingers.append(wall.prism(finger, start, end))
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


def _space(cells, lay):
    """What the batteries and contacts need."""
    space = [Part.makeCylinder((cells.diameter + ROOM) / 2, 2 * lay.rail, V(-lay.rail, y, lay.axis), V(1, 0, 0)) for y in lay.ys]
    space += [block(-lay.rail, lay.rail, y - lay.bay / 2, y + lay.bay / 2, lay.axis, lay.axis + 99) for y in lay.ys]
    return space + [block(end * lay.rail, end * lay.back, lay.y0, lay.y1, lay.seat, 99) for end in ENDS]
