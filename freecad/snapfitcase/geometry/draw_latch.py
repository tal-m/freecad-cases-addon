# SPDX-License-Identifier: MIT
"""Draw latches: a lever pulls a ring, whose bar has a V-shaped hook, into a pocket on the other part.

The lever turns on a screw between two ears on the base.  The ears go on past the lid's edge, in
front of its wall, so that the lid cannot slide off its hinge either; above them ears on the lid
continue the line, with the pocket between those.  Lever and ring are printed in one piece, with the
ring turned back.

Everything is described as for a lever on the base.  With the lever on the lid all of it is upside
down, and then the ears that go past the edge are those beside the pocket, which stay on the base.

Heights are from the edge of the part with the pocket, and distances outward from the wall.
"""

import math
from functools import lru_cache

import FreeCAD as App
import Part

from . import pivots
from .hinges import stop_lean
from .rounding import about, same, section, seen, shaving, softened
from .screws import nut_size, socket_head
from .shell import join
from .solids import V, block, finished, fused, need, need_split, need_total, placed, polygon, round_up, shifted, turned, upside_down, wall_prism, without

STRETCH = 0.25  # of the ring when it is closed
# The pocket: a V, with a lip in front that leans outward to lead the hook in
SEAT, TIP, DEEP = 2.9, 0.4, 2.2  # lowest point of the V, half of its flat tip, and room behind the lip
FOOT, LEAN, LEANING = 0.8, 1.1, 24.0  # where the lip starts to lean, by how much, and at which angle
OVER = 4.4  # from the V's upper edge to where the pocket's upper slope meets the wall
UNDER = 0.3  # between the ears of the two parts
SLOPE = 0.75  # of the split between them, which goes down to the front
# The ring
BACK = 0.25  # from the wall
HOOK = 1.9  # front of the hook's tongue, which reaches lower behind the lip
DROP = 1.7  # by this much
RISE, HIGH = 1.8, 1.5  # the bar above the V's upper edge, and its height
LEG = 3.0
PIN, KNUCKLE, GAP = 1.7, 2.85, 0.4  # radius of the pins and of what is around them, and what is between when printed
CAP = 1.8  # thickness of the ends of the pins
OUTER, INNER, END = 4.0, 3.0, 1.4  # radii of corners: outside, inside the ring, and at the ends of the pins
LONG, SHORT = 13.9, 11.0  # of the lever, from its screw to its end: as wanted, and at least
SHOWN, SOFT, TOUCH = 1.0, 0.6, 0.5  # radii of edges


class Sizes(pivots.Pivot):
    def __init__(self, p):
        super().__init__(p)
        n, c, d = p.nozzle, p.clearance, p.screw_diameter
        flats, _nut = nut_size(d)
        head, high = socket_head(d)
        around = max(1.2, 2 * n)  # least plastic around the screw
        self.play = c
        self.gasket = p.gasket
        self.on_base = p.latch_on_base
        # Along the wall
        self.head, self.head_depth = head / 2 + 0.25, high + 0.1
        self.half = (p.screw_length + high) / 2  # the head is sunk in as well
        self.inner = min(3.0, self.half - max(self.head_depth, self.nut_depth) - max(1.8, 3 * n))  # where the ears start
        least = 2.0
        need(self.inner >= least - 1e-6, f"The screws must be at least {round_up(p.screw_length + 2 * (least - self.inner), 1):.0f} mm long for draw latches.")
        self.start, self.width = c - self.inner, 2 * (self.inner - c)  # of the lever between them
        self.hook = self.inner - 0.3
        self.plate = self.half + 2.15  # half the lever's width
        self.leg = self.plate + GAP, self.plate + GAP + LEG
        self.cap = self.leg[1] + GAP, self.leg[1] + GAP + CAP
        # Outward
        self.eye = self.hole + max(1.25, 2 * n)
        self.out = self.eye + 1.15
        self.ear = self.out + max(self.head, flats / 2 + p.nut_clearance) + around  # front of all ears and the pocket
        self.pin = self.out - 0.45  # nearer to the wall than the screw, so that the pull keeps the lever closed
        self.front = 2 * self.pin - BACK  # of lever and ring; turned back, the ring lies on the printer's bed as well
        # Upward
        self.shoulder = SEAT + self.inner - TIP  # the V's upper edge
        self.top = self.shoulder + OVER
        self.past = 2.5 if self.on_base else 5.0  # how far the ears go past the other part's edge
        if self.on_base:
            self.axis = -self.gasket - 2.0 - self.nut_corner
        else:
            self.axis = self.split(self.out) - UNDER - (self.nut_corner + around) * math.hypot(1, SLOPE)
        self.ring = self.axis - self.eye - KNUCKLE - 0.25  # the pins
        self.under = math.sqrt(2) * (self.nut_corner + 0.87) - (self.ear - self.out)  # the ears' front ends this far below the screw
        self.lift = self.shoulder + RISE + HIGH  # the ring's upper side

    def __eq__(self, other):
        return vars(self) == vars(other)

    def __hash__(self):
        return hash(tuple(vars(self).values()))

    def split(self, out):
        """Height of the split between the ears of the two parts: the end of those that go past the edge."""
        if self.on_base:
            return self.past - SLOPE * (out - BACK)
        return -self.gasket - self.past + SLOPE * (out - BACK)

    def below(self, out):
        """Height of the slope under the lever's ears."""
        return self.axis - self.under - (self.ear - out)

    @property
    def pull(self):
        """(height of the part with the pocket, that of the part with the lever), at least, from their edges"""
        return self.lift + 0.5, SHORT + 0.2 - self.axis - self.gasket

    @property
    def strain(self):
        """Of the bar, bent up in the middle."""
        return 6.9 * (RISE + HIGH) * STRETCH / sum(self.leg) ** 2


def room(p):
    """How long a straight wall each needs."""
    return 2 * Sizes(p).cap[1] + 1


def least_height(p, ceiling):
    """Height inside the lid that has room for its part of the latches."""
    pocket, lever = Sizes(p).pull
    return max(ceiling, p.parting + (pocket if p.latch_on_base else lever) - p.top)


def build(outline, p, result, blanks, side, hinge):
    """Mounts on the base and lid, and the latch with its ring."""
    z = Sizes(p)
    pivots.check(p, z, result, "latches")
    level = p.parting if z.on_base else p.split_height  # the edge of the part with the pocket
    below, above = p.split_height - p.bed, p.roof - p.parting
    pocket, lever = z.pull
    why = "a draw latch"
    need_split((lever if z.on_base else pocket) - below, p.split_height, why)
    need_total((pocket if z.on_base else lever) - above, p.total_height, why)
    reach = min(LONG, z.axis + z.gasket + (below if z.on_base else above) - 0.2)

    far = z.cap[1]
    free = -max(far, z.half + p.screw_length + 2), far, z.ear + 6
    result.tabs = latches = side.opposite(p, result, 2 * far, 2 * z.half, free, "draw latches", "shorter screws")
    axis = result.lid_motion.Base
    along = lambda at: at.x * side.normal[0] + at.y * side.normal[1]
    away = max(5.0, min(abs(along(t.placement.Base) - along(axis)) for t in latches))
    sag, lean = max(t.sag for t in latches), stop_lean(z.past, axis.z - p.parting, away)
    parts = _Mounts(z, sag + 0.4, lean, sag > 0.05)

    way = (lambda q: q) if z.on_base else upside_down
    everywhere = lambda shapes: [placed(way(q), t, level) for t in latches for q in shapes]
    holds, holds_cuts = everywhere(parts.lever_ears()), everywhere(z.cuts(z.axis) + [z.bore(z.head, -z.half - 1, z.head_depth - z.half, z.axis)])
    catches = everywhere([parts.pocket()])
    base, lid = (holds, catches) if z.on_base else (catches, holds)
    if parts.curved:  # room for the lid's wall, and how that swings out
        high = math.ceil(z.past + SLOPE * (BACK + sag + 0.4))
        steps = [outline.prism(p.side + p.clearance + lean * (k + 1), p.parting + k, p.parting + k + 1) for k in range(high)]
        base = [q.cut([outline.prism(p.side + p.clearance, p.split_height, p.parting + 0.01), *steps]) for q in base]
    base_cuts, lid_cuts = (holds_cuts, []) if z.on_base else ([], holds_cuts)
    join(
        outline, p, result, blanks, z.ear + 15,
        base=base + hinge.base, base_cuts=base_cuts + hinge.cuts, lid=lid + hinge.lid, lid_cuts=lid_cuts,
    )

    result.clip, result.latch_print = (shape.copy() for shape in _latch(z, reach))
    stand = App.Placement(V(0, 0, level), App.Rotation(V(0, 1, 0), 0 if z.on_base else 180))
    result.clip_placements = [t.placement * stand for t in latches]
    result.clip_motion = App.Placement(V(0, -z.out, z.axis), App.Rotation(V(0, 1, 0), -90))
    result.strain = z.strain
    result.hardware = pivots.hardware(p, len(latches) + (len(result.hooks) if p.pins else 0))


@lru_cache(maxsize=8)
def _latch(z, long):
    """(the latch when it is closed, the same as printed: lying on its front, with the ring turned back)

    Kept, because it takes seconds and depends on few parameters.  long: of the lever"""
    parts = _Latch(z)
    lever, ring = parts.lever(long), parts.ring()
    folded = about(shifted(ring, 0, 0, -GAP), z.pin, z.ring, 180)
    flat = App.Placement(V(0, 0, z.front), App.Rotation()) * App.Placement(V(), App.Rotation(V(1, 0, 0), 90))
    return Part.makeCompound([lever, _stretched(ring, z.ring + KNUCKLE + 2)]), turned(Part.makeCompound([lever, folded]), flat)


def _stretched(ring, at):
    """As it is when closed: its legs longer.  at: a height where there are only legs"""
    box = lambda low, high: block(-99, 99, -99, 99, low, high)
    lower = ring.common(box(at - 99, at))
    ends = [f for f in lower.Faces if same(f.BoundBox.ZMin, at) and same(f.BoundBox.ZMax, at)]
    more = [f.extrude(V(0, 0, STRETCH)) for f in ends]
    return finished(lower.fuse([*more, shifted(ring.common(box(at, at + 99)), 0, 0, STRETCH)]), "latch's ring")


def _leaning(points):
    """A prism along the wall in front of it, for a shape that is seen from the front: (x, z) points."""
    return lambda back, front: Part.Face(polygon([V(x, -back, h) for x, h in points])).extrude(V(0, back - front, 0))


def _vee(z, half, top):
    """Everything above a V with its tip at this height."""
    side = half - TIP
    return _leaning([(-TIP, z), (TIP, z), (half, z + side), (half, top), (-half, top), (-half, z + side)])


def _rounded_corner(solid, x, z, up, radius):
    """Round the corners at both x and -x, seen from the front.  up: 1 for upper ones, -1 for lower ones"""
    cuts = []
    for m in (1, -1):
        corner = block(m * (x - radius), m * (x + 1), -30, 30, z - up * radius, z + up)
        cuts.append(corner.cut(Part.makeCylinder(radius, 62, V(m * (x - radius), -31, z - up * radius), V(0, 1, 0))))
    return solid.cut(cuts).Solids[0]


def _both(shapes):
    """These and their mirror images."""
    return [*shapes, *(q.mirror(V(), V(1, 0, 0)) for q in shapes)]


class _Mounts:
    """For one latch, in the frame of its Tab."""

    def __init__(self, z, embed, lean, curved):
        """embed: how far they go into the wall; curved: whether that is, so that room for the other part is cut later"""
        self.z, self.embed, self.lean, self.curved = z, embed, lean, curved

    def _past(self):
        """What the ears that go past the edge have in front of the other part's wall: points from its edge to the split."""
        z = self.z
        if self.curved:
            return [(-self.embed, z.split(-self.embed))]
        out = z.play + self.lean * z.past
        if z.on_base:
            return [(z.play, 0), (out, z.split(out))]
        return [(out, z.split(out)), (z.play, -z.gasket), (z.play, 0)]

    def lever_ears(self):
        z, m, front = self.z, self.embed, self.z.ear
        if z.on_base:
            edge = [] if self.curved else [(-m, -z.gasket), (z.play, -z.gasket)]
            top = [*edge, *self._past(), (front, z.split(front))]
        else:
            top = [(o, z.split(o) - UNDER) for o in (-m, front)]
        ear = wall_prism([*top, (front, z.below(front)), (-m, z.below(-m))], z.inner, z.half)
        at_front = lambda q: any(same(o, front) for _x, o, _h in q)
        level = lambda q: all(same(o, front) for _x, o, _h in q) and same(q[0][2], q[1][2])
        ear = softened(ear, SHOWN, lambda q: at_front(q) and all(same(x, z.half) for x, _o, _h in q) or level(q))
        ear = softened(ear, SOFT, lambda q: max(o for _x, o, _h in q) > front - SHOWN - 0.1 and all(same(x, z.inner) for x, _o, _h in q))
        return _both([ear])

    def pocket(self):
        """For the hook, between two ears that continue those of the lever."""
        z, m, front, low = self.z, self.embed, self.z.ear, 0.5
        gap = 0.0 if z.on_base else UNDER
        roof = [(-m, z.top + m), (front, z.top - front)]
        ends = [(o, z.split(o) + UNDER) for o in (front, -m)] if z.on_base else [(front, z.split(front)), *self._past(), *([] if self.curved else [(-m, 0)])]
        solid = wall_prism(roof + ends, -z.half, z.half)
        on_side = lambda q: all(same(abs(x), z.half) for x, _o, _h in q) and any(same(o, front) for _x, o, _h in q)
        level = lambda q: all(same(o, front) for _x, o, _h in q) and same(q[0][2], q[1][2])
        solid = softened(solid, SHOWN, lambda q: on_side(q) or level(q))
        floor = [(-m, 0.2), (front, low)]
        if z.on_base:  # between the ears it reaches down to the edge, or nearly
            reach = z.inner - 0.25
            solid = solid.cut(wall_prism([(-m - 1, 0.2), *floor, (front + 1, low), (front + 1, -30), (-m - 1, -30)], -reach, reach))
            back = [(o, z.split(o) + UNDER + 0.1) for o in (front, -m)]
            crossing = next(o for o in (front - 0.05 * k for k in range(400)) if z.split(o) + UNDER > low - 0.05)
            solid = solid.fuse(wall_prism([floor[0], (crossing, low - 0.02), (crossing, back[0][1] + SLOPE * (front - crossing)), back[1]], -reach, reach))
        else:
            solid = solid.cut(wall_prism([*floor, (front + 1, low), (front + 1, -30), (-m, -30)], -z.inner, z.inner))
        lean = LEAN / math.tan(math.radians(LEANING))
        room = [(0, -5), (DEEP, -5), (DEEP, FOOT), (DEEP + LEAN, FOOT + lean), (DEEP + LEAN, 30), (0, 30)]
        solid = solid.cut([_vee(SEAT, z.inner, 30)(0, front + 1), wall_prism(room, -z.inner, z.inner)]).removeSplitter()
        need(len(solid.Solids) == 1, "The pocket of the draw latch came out in pieces.")
        above = lambda q: all(abs(x) < z.inner + 0.02 and h > SEAT - 0.1 and (same(o, front) or same(o + h, z.top)) for x, o, h in q)
        rim = lambda q: above(q) and not same(q[0][0], -q[1][0])
        solid = softened(solid.Solids[0], TOUCH, rim)
        return softened(solid, TOUCH, lambda q: level(q) and same(q[0][2], low))


class _Latch:
    """Its two parts, in the frame of a Tab."""

    def __init__(self, z):
        self.z = z

    def ring(self):
        """As printed, so a little too short, and pulled up, so that it rests on the lower side of its holes."""
        z, front, hinge = self.z, self.z.front, self.z.ring + GAP
        a, b = z.leg
        shoulder, seat = z.shoulder - STRETCH, SEAT - STRETCH
        low, high = shoulder + RISE, shoulder + RISE + HIGH
        leg = wall_prism([(BACK, high), (front, high), (front, hinge), (BACK, hinge)], a, b)
        eye = Part.makeCylinder(KNUCKLE, LEG, V(a, -z.pin, hinge), V(1, 0, 0)).common(block(-99, 99, -front, -BACK, -99, 99))
        foot = wall_prism([(BACK, hinge - 1.18), (z.pin, hinge - 1.18), (z.pin, hinge + 1), (BACK, hinge + 1)], a, b)
        inside = block(a - INNER, a + 0.2, -front, -BACK, low - INNER, low + 0.2)
        inside = inside.cut(Part.makeCylinder(INNER, 40, V(a - INNER, -30, low - INNER), V(0, 1, 0)))
        solid = wall_prism([(BACK, low), (front, low), (front, high), (BACK, high)], -b, b).fuse(
            [_vee(seat, z.hook, high)(BACK, front), _vee(seat - DROP, z.hook, high)(BACK, HOOK), *_both([leg, eye, foot, inside])]
        )
        clear = OVER + 0.57  # behind the bar are the sloping ears
        end = z.half + 0.4
        slope = [(BACK - 1, shoulder - 9), (clear, shoulder - 9), (clear, shoulder), (clear - 6, shoulder + 6), (BACK - 1, shoulder + 6)]
        cone = lambda x, way: Part.makeCone(PIN + GAP + 0.3, PIN + GAP, 0.3, V(x - 0.1 * way, -z.pin, hinge), V(way, 0, 0))
        edge = lambda x0, x1: wall_prism([(BACK - 0.1, hinge - 4), (BACK + 0.4, hinge - 4), (BACK + 0.4, hinge + 5), (BACK - 0.1, hinge + 5)], x0, x1)
        solid = solid.cut([
            *_both([wall_prism(slope, z.hook, end), cone(a, 1), cone(b, -1), edge(a - 0.01, a + 0.3), edge(b - 0.3, b + 0.01)]),
            Part.makeCylinder(PIN + GAP, 2 * b + 2, V(-b - 1, -z.pin, hinge), V(1, 0, 0)),
            wall_prism(
                [(HOOK - 0.9, seat - DROP - 0.01), (HOOK + 1, seat - DROP - 0.01), (HOOK + 1, seat - 0.7), (HOOK, seat - 0.7)],
                -z.hook - 0.1, z.hook + 0.1,
            ),
            wall_prism([(BACK - 1, high - 0.4), (BACK, high - 0.4), (BACK + 1.4, high + 1), (BACK - 1, high + 1)], -b - 1, b + 1),
        ])
        solid = _rounded_corner(solid.Solids[0], b, high, 1, OUTER).removeSplitter()
        return finished(self._softened_ring(solid, hinge, end), "latch's ring")

    def _softened_ring(self, solid, hinge, end):
        """Rounded in front, and with a chamfer at the back, which it is printed on."""
        z, front = self.z, self.z.front
        faces = section(solid, front - 1)
        whole = faces[0].fuse([*faces[1:], *self._lower_ends(front - 1, hinge)]).removeSplitter().Faces
        if len(whole) != 1:
            return solid
        middle = [block(-end - 0.2, end + 0.2, -9 - front, 1, -30, 40), block(-60, 60, -9 - front, 1, hinge - 30, hinge + 4)]
        back = [q.cut(middle) for q in shaving(whole[0], front, BACK, 0.3, chamfer=True)]
        return without(solid, shaving(whole[0], 1.0, front, SOFT) + back)

    def _lower_ends(self, out, hinge):
        """The legs' outlines go on, so that their round ends are not rounded again."""
        a, b = self.z.leg
        low, high = hinge - 9, hinge + 2
        corners = lambda x0, x1: [V(x0, -out, low), V(x1, -out, low), V(x1, -out, high), V(x0, -out, high)]
        return [Part.Face(polygon(corners(x0, x1))) for x0, x1 in ((a, b), (-b, -a))]

    def lever(self, long):
        """With the pins that go through the ring, and larger ends beyond it."""
        z, front, axis, pin, at = self.z, self.z.front, self.z.axis, self.z.pin, self.z.ring
        end = axis - long
        rod = lambda radius, o, h, x0, x1: Part.makeCylinder(radius, x1 - x0, V(x0, -o, h), V(1, 0, 0))
        x0, x1 = z.start, z.start + z.width
        rear, step = front - 2.95, front - 1.35  # of the plate, below the slopes under the ears
        upper, middle = z.below(step) - 0.36, z.below(rear) - 0.81
        root = z.out - 0.67 * z.eye
        eye = rod(z.eye, z.out, axis, x0, x1).fuse(
            wall_prism([(root, axis), (z.out, axis + 1), (front, axis + 1), (front, upper - 1.45), (step - 0.4, upper - 1.45), (root, axis - z.eye)], x0, x1)
        )
        plate = wall_prism([(front, upper), (step, upper), (rear, middle), (rear, end + 1.2), (front - 1.55, end), (front, end)], -z.plate, z.plate)
        before = block(-99, 99, -front, 0, at - 30, at + 30)
        knuckle = lambda a, b, top: rod(KNUCKLE, pin, at, a, b).common(before).fuse(
            wall_prism([(pin, at - KNUCKLE), (front, at - KNUCKLE), (front, at + top), (pin, at + top)], a, b)
        )
        a, b = z.cap
        flat = block(z.plate - 1, a + 1, -pin - PIN + 0.35, 20, at - 9, at + 9)  # a wide first layer where the pin prints as a bridge
        cone = lambda x, way: Part.makeCone(PIN + GAP, PIN, GAP, V(x, -pin, at), V(way, 0, 0))
        cap = softened(knuckle(a, b, KNUCKLE), SOFT, lambda q: all(same(x, b) for x, _o, _h in q) and not all(same(o, front) for _x, o, _h in q))
        cap = cap.cut(wall_prism([(front - 0.4, at - 4), (front + 0.1, at - 4), (front + 0.1, at + 4), (front - 0.4, at + 4)], a - 0.01, a + 0.3))
        pins = [rod(PIN, pin, at, z.plate - 0.5, a + 0.5).common(flat), cone(z.plate, 1), cone(a, -1), cap]
        solid = fused(eye, [plate, *_both([knuckle(z.half + 0.3, z.plate, 0.95), *pins])]).cut(rod(z.hole + 0.05, z.out, axis, -z.half, z.half)).Solids[0]
        solid = _rounded_corner(solid, z.plate, end, -1, OUTER)
        for up in (1, -1):
            solid = _rounded_corner(solid, b, at + up * KNUCKLE, up, END)
        return finished(self._softened_lever(solid, upper, end), "latch's lever")

    def _softened_lever(self, solid, upper, end):
        """With a chamfer in front, which it is printed on, and round behind the end that is pulled."""
        z, front, at = self.z, self.z.front, self.z.ring
        (a, b), wide = z.cap, z.plate
        x0, x1 = z.start, z.start + z.width
        plate = seen(-wide, wide, end, upper, [(-wide, end), (wide, end)], OUTER).fuse(seen(x0, x1, upper - 1, z.axis + 1)).removeSplitter().Faces
        cap = seen(a - 1.5, b, at - KNUCKLE, at + KNUCKLE, [(b, at - KNUCKLE), (b, at + KNUCKLE)], END)
        grip = seen(-wide, wide, end - 3, end + 12)
        rear = front - 2.95
        cuts = [q for face in plate for q in shaving(face, 1.0, front, 0.4, chamfer=True)]
        cuts += [q for face in _both([cap]) for q in shaving(face, 1.0, front, 0.2, chamfer=True)]  # more would hold less to the bed
        cuts += [q.common(block(-99, 99, -front, 0, end - 1, at - KNUCKLE)) for q in shaving(grip, front, rear, SOFT)]
        return without(solid, cuts)
