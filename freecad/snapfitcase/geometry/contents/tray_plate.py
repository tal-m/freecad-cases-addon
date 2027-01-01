# SPDX-License-Identifier: MIT
"""The plate of the battery tray: as large as the hollow, or only around the batteries and screws.

A small one has arms to what holds it at the walls, and to walls that keep it from sliding."""

import math

import numpy as np

from ..basics.outline import Outline
from ..basics.places import Sampled
from ..basics.solids import UP, V, fused, shifted, z_prism

CUT = 0.6  # of the corners, as those of the base may be a little round
AROUND = 1.5  # an arm, beside what is on it
DEEP = 2.5  # from the wall, for what is on an arm
INTO = 3.0  # an arm goes into the rest of the plate
BUMPER = 8.0  # width of an arm that only touches the wall
TOUCHES = 0.3  # more than the clearance


def limits(p, sizes, result):
    """prism(low, high) of all that the tray may take."""
    whole = _hollow(p, result)
    way = result.lid_motion.Rotation.multVec(UP).cross(UP)  # to the hinge, or away from it
    points = [v.Point.dot(way) for v in (result.shape.face if result.shape else result.inside.wire()).Vertexes] if p.shell.hinged else [0.0]
    more = sizes.to_turn(p, max(points) - min(points), p.under + p.floor) - sizes.clear if p.shell.hinged else 0.0
    if more <= 0:
        return whole

    def clear_of_lid(low, high):
        solid = whole(low, high)
        return solid.common(shifted(solid, *(way * more)[:2])).common(shifted(solid, *(way * -more)[:2]))

    return clear_of_lid


def _hollow(p, result):
    c = p.shell.clearance
    if result.shape:
        inner = Outline(result.shape.at(-c - CUT).OuterWire)
        return lambda low, high: inner.prism(CUT, low, high)
    r, m = result.inside.around(-c), CUT
    edge = [
        (r.x0 + m, r.y0), (r.x1 - m, r.y0), (r.x1, r.y0 + m), (r.x1, r.y1 - m),
        (r.x1 - m, r.y1), (r.x0 + m, r.y1), (r.x0, r.y1 - m), (r.x0, r.y0 + m),
    ]
    return lambda low, high: z_prism(edge, low, high)


def build(p, sizes, lay, screws, result, whole, low, high):
    """The plate between two heights.  whole: limits()"""
    if not p.least_tray:
        return whole(low, high)
    middle = core(p, lay, [f for f in screws if f not in result.holders], result.turn)
    arms = []
    if p.in_one:
        held = [(spot, max(DEEP, sizes.rib + 0.5 if sizes.hooked else 0.0)) for spot in result.ribs]
        held += [(spot, max(DEEP, sizes.zone)) for spot in result.fingers]
        held += [(spot, DEEP) for spot in result.grips]
        held += [(h.spot, h.off + h.half) for h in result.holders]
        arms = [_arm(middle, *_patch(spot, deep)) for spot, deep in held]
        blocked = [q for q in p.blocked if q.overlaps(low, high)]
        arms += _bumpers(p, result, middle, blocked, [spot for spot, _deep in held])
    plate = fused(z_prism(middle.tolist(), low, high), [z_prism(arm.tolist(), low, high) for arm in arms])
    return plate.common(whole(low, high))


def core(p, lay, screws, turn):
    """The smallest convex polygon around the batteries and the board's screws."""
    r = lay.inside.around(p.cells.side)
    points = [turn.multVec(V(x, y)) for x in (r.x0, r.x1) for y in (r.y0, r.y1)]
    points = [(q.x, q.y) for q in points]
    for f in screws:
        radius = max(f.boss, f.outer) / math.cos(math.pi / 24)
        points += [(f.hole.x + radius * math.cos(k * math.pi / 12), f.hole.y + radius * math.sin(k * math.pi / 12)) for k in range(24)]
    return _hull(points)


def _patch(spot, deep):
    """(corners, middle, way out) of the place at a wall for something."""
    half = spot.width / 2 + AROUND
    ends = [spot.wall.point(spot.middle + s, off, 0) for s in (-half, half) for off in (-1.0 - spot.wall.sag, deep)]
    middle = spot.wall.point(spot.middle, deep / 2, 0)
    return np.array([(q.x, q.y) for q in ends]), np.array((middle.x, middle.y)), np.array((spot.wall.out.x, spot.wall.out.y))


def _arm(core, patch, middle, out):
    """From a place at the wall to the core: straight away from the wall, or if that misses it to its nearest part."""
    if _inside(core, middle):
        return _hull(patch)
    along = np.array((-out[1], out[0]))
    ends = [_first(core, middle + along * s, -out) for s in ((patch - middle) @ along)[[0, -1]]]
    if None not in ends:
        way = -out * max(ends)
    else:
        way = _nearest(core, middle) - middle
    return _hull(np.concatenate((patch, patch + way + way / np.hypot(*way) * INTO)))


def _first(core, start, way):
    """How far a ray goes until it gets into the core, or None."""
    enters, leaves = 0.0, math.inf
    for a, b in zip(core, np.roll(core, -1, axis=0)):
        inward = np.array((a[1] - b[1], b[0] - a[0]))
        level, speed = (start - a) @ inward, way @ inward
        if abs(speed) < 1e-9:
            if level < 0:
                return None
        elif speed > 0:
            enters = max(enters, -level / speed)
        else:
            leaves = min(leaves, -level / speed)
    return enters if enters < leaves else None


def _bumpers(p, result, core, blocked, spots):
    """Arms toward the sides where nothing else keeps the tray from sliding."""
    edge, found = _boundary(result), []
    for out in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if any(spot.wall.out.x * out[0] + spot.wall.out.y * out[1] > 0.5 for spot in spots):
            continue
        out, along = np.array(out), np.array((-out[1], out[0]))
        far = (core @ out).max()
        side = (core @ along)[core @ out > far - 1.0]
        at = _free_place(side, [np.array([(c.x, c.y) for c in (q.outer, q.inner)]) @ along for q in blocked if q.out.x * out[0] + q.out.y * out[1] > 0.7])
        if at is None:
            continue
        ahead = edge[(np.abs(edge @ along - at) < BUMPER / 2) & (edge @ out > far - 0.5)] @ out
        if not len(ahead) or ahead.min() - far < p.shell.clearance + TOUCHES:
            continue
        wall = ahead.min()
        patch = np.array([along * (at + s) + out * (wall + off) for s in (-BUMPER / 2, BUMPER / 2) for off in (-DEEP, 2.0)])
        found.append(_arm(core, patch, along * at + out * (wall - DEEP / 2), out))
    return found


def _free_place(side, taken):
    """The place for a bumper that is nearest to the middle of a side and clear of these ranges, or None."""
    middle = float(np.mean(side))
    room = lambda at: all(at + BUMPER / 2 < min(q) or at - BUMPER / 2 > max(q) for q in taken)
    places = [middle, *np.arange(side.min() + BUMPER / 2, side.max() - BUMPER / 2, 0.5).tolist()]
    return min(filter(room, places), key=lambda at: abs(at - middle), default=None)


def _boundary(result):
    """Points on the edge of the hollow."""
    return Sampled((result.shape or result.inside.outline()).face).points


# --------------------------------------------------------------------------
# Convex polygons, counter-clockwise
# --------------------------------------------------------------------------


def _hull(points):
    points = sorted({(round(float(x), 6), round(float(y), 6)) for x, y in points})

    def half(ordered):
        chain = []
        for q in ordered:
            while len(chain) > 1 and _turn(chain[-2], chain[-1], q) <= 1e-9:
                chain.pop()
            chain.append(q)
        return chain[:-1]

    return np.array(half(points) + half(points[::-1]))


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _inside(core, point):
    return all(_turn(a, b, point) > 0 for a, b in zip(core, np.roll(core, -1, axis=0)))


def _nearest(core, point):
    """The point on the edge that is nearest to one outside."""
    found = []
    for a, b in zip(core, np.roll(core, -1, axis=0)):
        share = np.clip((point - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
        found.append(a + share * (b - a))
    return min(found, key=lambda q: np.hypot(*(q - point)))
