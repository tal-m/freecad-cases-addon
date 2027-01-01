# SPDX-License-Identifier: MIT
"""Holds a component on the inside of a wall: snaps or a bracket over its back, and stops around it.

The holder's frame is on the wall, with the component in its middle: z = 0 is the outside of the wall, z grows into the
case, and in a side wall Y is up when printed.  Snaps on a side wall are left and right of the component, as those above
or below it could not bend with the slope that they need there.
"""

import math
from collections import Counter
from dataclasses import dataclass, field

import FreeCAD as App
import Part

from ..basics.mesh import triangles
from ..basics.screws import counted, fastener
from ..basics.snaps import GENTLE, length_for, percent, risk, strain
from ..basics.solids import DOWN, FAR, UP, V, CaseError, block, cylinder, is_upright, lifted, need, round_up, shifted, turned, without, x_prism
from . import holders
from .profile import Side
from .walls import (
    BITE, EPS, PLAY, WIDTH, arm_thickness, find_wall, grown, is_solid, outside, root_of, snap_arm, solid_between, standing_post, thinnest, tooth_end,
    touch, with_slope,
)

SNAPS, HOOK, BRACKET = HOLDS = ["Snaps", "A hook and a snap", "Screwed bracket"]
REACHES, WINDOW, CLOSED = OPENINGS = ["For what reaches into the wall", "Window at the selected face", "None"]
LIGHT, LEAST = 0.45, 0.3  # bite of two snaps at least, and of the one across from a hook
HOOKED = 1.0  # how far a hook reaches over the component
STOP = 5.0  # width of stops, if the component is that large
AROUND = 15.0  # how far around the component its holder may reach
TALL = 40.0  # a component that needs longer snaps is better held by a bracket
LONG = 60.0  # a side that gets two snaps
NO_ROOM = "There is no room on this wall for {} beside the component. Move or turn it, or hold it in another way."


@dataclass
class Params:
    held: str = SNAPS
    count: int = 0  # of snaps on each side, zero to go by the size
    shift: float = 0.0  # of the snaps or the bracket along the component
    gap: float = 0.0  # between the selected face and the wall
    opening: str = REACHES
    margin: float = 1.0  # of a window, inside the selected face
    inserts: bool = True
    screw: float = 0.0
    insert_hole: float = 0.0
    insert_length: float = 0.0
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15


@dataclass
class Result:
    shape: Part.Shape = None
    component: Part.Shape = None  # in its place
    bracket: Part.Shape = None
    bed: V = field(default_factory=lambda: V(DOWN))  # direction of the bracket's side that it is printed on
    added: Part.Shape = None
    chosen: dict = field(default_factory=dict)  # {field of the Params: size} for those that are zero there
    how: str = ""  # it is held
    hardware: str = ""
    strain: float = 0.0
    warnings: list = field(default_factory=list)
    spots: list = field(default_factory=list)  # (name, placement, low corner, high corner)


# --------------------------------------------------------------------------
# Where it goes
# --------------------------------------------------------------------------


@dataclass
class Place:
    inward: App.Placement  # the holder's frame
    shape: Part.Shape  # the component there, but with its selected face at z = 0
    face: Part.Face  # that is selected
    clear: list  # further faces


def _across(vector, normal):
    """What of a vector is at right angles to a normal."""
    return (vector - normal * vector.dot(normal)).normalize()


def _frame(at, z, y):
    y = _across(y, z)
    return App.Placement(at, App.Rotation(y.cross(z), y, z, "ZXY"))


def flat_normal(face):
    """The outward normal of a flat face."""
    need(face.Surface.TypeId == "Part::GeomPlane", "The selected face of the component is not flat.")
    return face.normalAt(0, 0)


def _askew(face):
    """By how many degrees the longest straight edge of a face is off X or Y."""
    lines = [e for e in face.Edges if e.Curve.TypeId == "Part::GeomLine" and e.Length > 3]
    if not lines:
        return 0.0
    along = max(lines, key=lambda e: round(e.Length, 3)).tangentAt(0)
    return (math.degrees(math.atan2(along.y, along.x)) + 45) % 90 - 45


def locate(component, face, clear, body, at, outward, move=(0.0, 0.0), turn=0.0):
    """The Place for a component on a wall, everything in the frame of the case.

    at: a point on the outside of the wall, or its inside.  The component keeps what is up in it, and goes where it is nearest
    to where it was; then it is moved: on a side wall to the right as seen from outside, and up; else along X and Y of the case.
    turn: to the left, as seen from outside."""
    normal, inward = flat_normal(face), outward * -1
    upright, lies = is_upright(outward), abs(normal.z) > 0.7
    top = UP if upright else V(0, 1, 0)
    wall = _frame(at, inward, top)
    # How it is seen from outside
    turned_to = _frame(V(), inward, top) * _frame(V(), normal * -1, V(0, 1, 0) if lies else UP).inverse()
    middle = face.BoundBox.Center
    change = wall.inverse() * turned_to * App.Placement(middle * -1, App.Rotation())
    change.Base = wall.Rotation.inverted().multVec(turned_to.multVec(middle * -1))
    moved = lambda shape: turned(shape.copy(), change)
    angle = -turn if upright else 0.0
    change = App.Placement(V(), App.Rotation(UP, angle - _askew(moved(face)))) * change
    box, local = _exact(moved(component)), wall.inverse()
    whole = box if upright else _exact(turned(moved(component), App.Placement(V(), App.Rotation(UP, -turn))))
    right = -1 if upright else round(wall.Rotation.multVec(V(1, 0, 0)).x)
    room = turned(body, local).optimalBoundingBox(False)
    target = local.multVec(middle) + V(box.Center.x, box.Center.y, 0)
    x = _between(target.x, room.XMin, room.XMax, whole.XLength) + move[0] * right
    y = _between(target.y, room.YMin, room.YMax, whole.YLength) + move[1]
    change = App.Placement(V(-box.Center.x, -box.Center.y, 0), App.Rotation()) * change
    inward = wall * App.Placement(V(x, y, 0), App.Rotation(UP, 0.0 if upright else -turn))
    return Place(inward, moved(component), moved(face), [moved(q) for q in clear])


def _exact(shape):
    return shape.optimalBoundingBox(False)


def _between(value, low, high, size, edge=5.0):
    """The value, but with something of this size, and its holder, not beyond the ends."""
    low, high = low + size / 2 + edge, high - size / 2 - edge
    return min(max(value, low), high) if low < high else (low + high) / 2


# --------------------------------------------------------------------------
# The holder
# --------------------------------------------------------------------------


@dataclass
class Arm:
    """A snap or hook, with what it is made from."""

    side: Side
    t: float  # its middle, along the side
    near: float  # its inner side
    start: float  # depth where the tooth begins
    out: float  # of the tooth
    thick: float
    width: float
    solid: Part.Shape
    wall: float

    @property
    def end(self):
        return tooth_end(self.start, self.out)

    @property
    def length(self):
        return self.start + self.out - self.wall


def build(shape, up, place, p, others=()):
    """shape: the part with the wall; up: its direction when printed; others: (name, shape) of what is around it"""
    return Holder(shape, up, place, p, others).run()


class Holder:
    """Does the work of build().  All shapes but the first and the last are in the holder's frame."""

    def __init__(self, shape, up, place, p, others):
        self.shape, self.up, self.p, self.result = shape, up, p, Result()
        frame = place.inward
        back = frame.inverse()
        self.rising = frame.Rotation.inverted().multVec(up)
        self.upright = is_upright(self.rising)
        box = _exact(place.shape)
        spot = block(box.XMin - 3, box.XMax + 3, box.YMin - 3, box.YMax + 3, -1, 0).Faces
        spot = next(f for f in spot if f.CenterOfMass.z > -0.001)
        start, self.wall = find_wall(turned(shape, back), [spot], "The component is not next to a flat wall of this part. Move it there.")
        self.inward = frame * lifted(start)  # if the inside of the wall was selected
        if self.upright and self.rising.y < 0:  # in a lid
            half = App.Placement(V(), App.Rotation(UP, 180))
            self.inward, place = self.inward * half, Place(frame, *(turned(q, half) for q in (place.shape, place.face)), [turned(q, half) for q in place.clear])
        back = self.inward.inverse()
        self.base = self.wall + p.gap  # depth of the selected face
        lift = lifted(self.base)
        self.component, self.face = turned(place.shape, lift), turned(place.face, lift)
        self.clear = [self.in_front(turned(face, lift)) for face in place.clear]
        shapes = triangles(self.component)
        need(len(shapes), "The component has no surface.")
        self.sides = {(axis, sign): Side(shapes, axis, sign) for axis in (0, 1) for sign in (1, -1)}
        self.high, self.low = float(shapes[:, :, 2].max()), float(shapes[:, :, 2].min())
        # Only what is near, as cutting whole parts takes long; twice as deep, as the component has to get in
        near = block(
            box.XMin - AROUND, box.XMax + AROUND, box.YMin - AROUND, box.YMax + AROUND, min(0.0, self.low) - 1, self.wall + 2 * (self.high - self.wall) + AROUND,
        )
        self.body = turned(shape, back).common(near)
        self.others = [(name, q) for name, other in others for q in [turned(other, back)] if q.BoundBox.intersect(near.BoundBox) for q in [q.common(near)] if q.Solids]
        self.thin, self.slim = arm_thickness(p.nozzle), max(0.8, 2 * p.nozzle)
        self.adds, self.cuts, self.free = [], [], []  # adds and free: (name, solid)

    # Small helpers

    def warn(self, text):
        if text not in self.result.warnings:
            self.result.warnings.append(text)

    @staticmethod
    def in_front(face, reach=20.0):
        """The box in front of a face, which must stay free, such as for a plug."""
        return face.extrude(flat_normal(face) * reach).BoundBox

    @staticmethod
    def on_side(solid, side):
        """From the coordinates of a Side to those of the holder."""
        if side.axis:
            solid = solid.mirror(V(), V(1, -1, 0).normalize())
        return solid if side.sign > 0 else solid.mirror(V(), V(0, 1, 0) if side.axis else V(1, 0, 0))

    def stands_free(self, foot, solid, strict, apart=None):
        """Whether there is wall below a foot, a block, and nothing around what stands on it, which must not reach into the component.

        strict: also around what is not over its foot, such as a slope; apart: whether to keep clear of other parts, if not the same"""
        tall = solid if strict else solid.common(foot)
        box = foot.BoundBox
        inside = block(box.XMin, box.XMax, box.YMin, box.YMax, 0.3 * self.wall, 0.7 * self.wall)
        if not is_solid(self.body, inside) or any(q.intersect(tall.BoundBox) for q in self.clear):
            return False
        above = tall.common(block(-FAR, FAR, -FAR, FAR, self.wall + 0.05, FAR))
        apart = strict if apart is None else apart
        others = [other for _name, other in self.others] if apart else []
        return not any(touch(other, above) for other in (self.body, *others)) and not self.meets(solid, self.component)

    @staticmethod
    def around(side, target, width):
        """Places along a side, the best first: those next to the target, but not where something sticks out."""
        half, room = width / 2, (side.span - width) / 2
        target = min(max(target, side.middle - room), side.middle + room) if room > 0 else side.middle
        steps = [0.0] if room <= 0 else [d for i in range(int(2 * room) + 1) for d in ((i, -i) if i else (0,)) if abs(target + d - side.middle) <= room + 1e-6]
        found = []
        for d in steps:
            t = target + d
            found.append((any(t - half - 4 < at < t + half + 4 for at in side.steps), abs(d), t))
        return found

    # Snaps and hooks

    def arm(self, side, t, bite, thick, width):
        """An Arm at a place of a side, or None if there is nothing to hold."""
        clearance, low = self.p.clearance, t - width / 2
        for _again in range(3):  # the slope of a longer one reaches further down
            edge = side.edge(low, t + width / 2)
            if edge is None:
                return None
            near, out = edge + clearance, clearance + bite
            points = side.points(t - width / 2, t + width / 2, near - out)
            if not len(points):
                return None
            start = max(float((points[:, 0] + points[:, 2]).max()) - near + PLAY, self.wall + 0.05)
            if not self.upright:
                break
            low = t - width / 2 - (tooth_end(start, out) - self.wall)
        solid = snap_arm(self.wall, start, out, thick, width, self.upright)
        solid.translate(V(near, t, 0))
        return Arm(side, t, near, start, out, thick, width, self.on_side(solid, side), self.wall)

    def width(self, side):
        return min(WIDTH, max(3.0, 0.6 * side.span))

    def fitted(self, side, t, least):
        """The Arm with the largest bite, up to the usual one, that does not bend too much; or with the least.  A long one is thicker, a short one thinner."""
        width = self.width(side)
        for bite in [q / 100 for q in range(round(100 * BITE), round(100 * least) - 1, -5)]:
            for thick in dict.fromkeys((self.thin, self.slim)):
                arm = self.arm(side, t, bite, thick, width)
                if arm and arm.length / 8 > thick:
                    arm = self.arm(side, t, bite, min(arm.length / 8, 3.0), width)
                if arm is None or not self.stiff(arm):
                    return arm
        return arm

    def good(self, arm):
        """Whether the teeth have enough to hold on to."""
        rows = arm.side.rows(arm.t - arm.width / 2, arm.t + arm.width / 2)
        held = [q for q in rows if q is not None and q > arm.near - arm.out + 0.1]
        return len(held) >= max(1, 0.3 * len(rows))

    def has_room(self, arm, strict):
        a, b = arm.near, arm.near + arm.thick + 1
        half = arm.width / 2
        foot = block(a, b, arm.t - half, arm.t + half, 0, arm.end)
        foot = self.on_side(foot, arm.side)
        return self.stands_free(foot, arm.solid, strict)

    def targets(self, side):
        count = 1 if self.p.held == BRACKET else self.p.count or (2 if side.span > LONG else 1)
        self.result.chosen.setdefault("count", set()).add(count)
        return [side.middle + self.p.shift + side.span * ((i + 0.5) / count - 0.5) for i in range(count)]

    def pairs(self, axis, make):
        """[(what make() gives for one side, for the other)] at the best places of two opposite sides, or None.

        make(side, t, strict): something that fits, or None.  Those across from each other are at the same place if possible."""
        one, two = self.sides[axis, -1], self.sides[axis, 1]
        found = [self.pair(one, two, target, make) for target in self.targets(one)]
        return found if all(found) else None

    def pair(self, one, two, target, make):
        """What make() gives for two sides near a target, or None."""
        width = self.width(one)
        places = {side: {round(t, 3): (stepped, away) for stepped, away, t in self.around(side, target, width)} for side in (one, two)}
        both = sorted((max(a[0], b[0]), a[1], t) for t, a in places[one].items() for b in [places[two].get(t)] if b)
        smooth = [t for stepped, _away, t in both if not stepped]
        for strict in (True, False):
            across = self.first(smooth, lambda t: self.together(make, one, two, t, strict))
            if across:
                return across
            apart = [self.first(sorted(places[side], key=lambda t: (places[side][t], t)), lambda t: make(side, t, strict)) for side in (one, two)]
            if all(apart):
                return tuple(apart)
        return None

    @staticmethod
    def first(places, make):
        return next((found for found in map(make, places) if found), None)

    @staticmethod
    def together(make, one, two, t, strict):
        a = make(one, t, strict)
        b = a and make(two, t, strict)
        return (a, b) if b else None

    def best(self, make):
        """The pairs of the two sides that are closest together, which on a side wall are left and right; or None"""
        axes = [0] if self.upright else sorted((0, 1), key=lambda axis: (round(self.sides[1 - axis, 1].span, 1), axis))
        found = [(axis, pairs) for axis in axes for pairs in [self.pairs(axis, make)] if pairs]
        if not found:
            return None, None
        shifted = lambda pairs: max(abs(a.t - b.t) for a, b in pairs) > 0.01
        return min(found, key=lambda q: (shifted(q[1]), axes.index(q[0])))

    def snaps(self):
        """Holds it with arms on two sides; the axis of these."""
        def make(least, hooks=()):
            """For pairs(): the arms at least this far over the back, and fixed ones at the sides with these signs."""
            def one(side, t, strict):
                if side.sign in hooks:
                    arm = self.arm(side, t, HOOKED, 2 * self.thin, self.width(side))
                else:
                    arm = self.fitted(side, t, least)
                return arm if arm and self.good(arm) and self.has_room(arm, strict) else None
            return one

        p, hooked = self.p, self.p.held == HOOK
        axis, pairs = (None, None) if hooked else self.best(make(LIGHT))
        too_stiff = pairs and any(self.stiff(arm) for pair in pairs for arm in pair)
        if hooked or too_stiff:
            axis, pairs = self.best(make(LEAST, hooks=(-1,)))
        need(pairs, NO_ROOM.format("snaps"))
        arms = [arm for pair in pairs for arm in pair]
        self.adds += [(f"Snap{i}", arm.solid) for i, arm in enumerate(arms, 1)]
        bending = [arm for arm in arms if not (hooked or too_stiff) or arm.side.sign > 0]
        worst = max(bending, key=self.bent)
        bite, length = worst.out - p.clearance, worst.length
        self.result.strain = self.bent(worst)
        text = f"{bite:.2g} mm over its back, on arms {length:.1f} mm long that bend by {percent(self.result.strain)[1:-1]}"
        count = len(bending)
        self.result.how = (
            f"A fixed hook on one side and a snap on the other, {text}. Put the component under the hook first" if len(bending) < len(arms)
            else f"{count} snaps reach {text}"
        )
        danger = risk(self.result.strain)
        if danger:
            enough = length_for(worst.thick, bite, GENTLE) - length
            self.warn(
                f"The component is so thin that its snaps are only {length:.1f} mm long, and {danger} {percent(self.result.strain)}. "
                f"A gap to the wall of {round_up(p.gap + enough, 10):.1f} mm would make them long enough, or use a screwed bracket."
            )
        if max(arm.length for arm in arms) > TALL:
            self.warn(f"The snaps are {max(arm.length for arm in arms):.0f} mm long and hold only weakly. A screwed bracket is better for a component this high.")
        ends = max(arm.end for arm in arms)
        self.look_behind(ends)
        return axis

    def bent(self, arm):
        return strain(arm.thick, arm.out - self.p.clearance, arm.length)

    def stiff(self, arm):
        return self.bent(arm) > GENTLE + 1e-9

    def look_behind(self, end):
        """Whether it can get in, over the teeth."""
        box = _exact(self.component)
        deep = self.high - self.low
        way = block(box.XMin + 0.3, box.XMax - 0.3, box.YMin + 0.3, box.YMax - 0.3, self.high + 0.05, max(end, self.high) + (deep if self.upright else 0.5))
        if touch(self.body, way):
            self.warn(f"There is too little room behind the component to put it in: it needs {way.BoundBox.ZMax - self.wall:.0f} mm from the wall.")

    # A bracket

    def bracket(self):
        """Holds it with a bar on two posts; the axis of that."""
        p = self.p
        f = fastener(p.screw or 2.0, p.inserts, p.insert_hole, p.insert_length, p.nozzle)
        self.result.chosen["screw"] = f.d
        if p.inserts:
            self.result.chosen |= {"insert_hole": 2 * f.radius, "insert_length": f.length}
        around, least = f.around, thinnest(self.upright, p.nozzle, p.layer)
        shortest = f.length + least - self.wall

        def make(side, t, strict):
            edge = side.edge(t - around - 0.2, t + around + 0.2)
            if edge is None:
                return None
            at = [0.0, 0.0]
            at[side.axis], at[1 - side.axis] = side.sign * (edge + p.clearance + around), t
            centre, held = V(*at), float(side.points(t - around, t + around)[:, 2].max()) - self.wall
            length = max(held, shortest)
            solid = self.post(centre, around, length)
            foot = block(centre.x - around, centre.x + around, centre.y - around, centre.y + around, 0, self.wall + length)
            return _Post(centre, t, held, solid) if self.stands_free(foot, solid, strict) else None

        axis, pairs = self.best(make)
        need(pairs, NO_ROOM.format("posts"))
        a, b = (post.centre for post in pairs[0])
        distance, held = (b - a).Length, max(post.held for post in pairs[0])
        length = max(held, shortest)
        thick = holders.bracket_thickness(distance)
        f = f.below(thick)
        deep = min(f.deep, self.wall + length - least)
        stand = holders.Wall(self.wall, self.upright, p.nozzle, p.layer)
        middle, along = (a + b) / 2, (b - a).normalize()
        bar = turned(holders.bracket(stand, distance, length, held, f, p.clearance), holders.standing(middle.x, middle.y, along))
        top = self.wall + length
        posts = [self.post(q, around, length) for q in (a, b)]
        self.adds += [(f"Post{i}", post) for i, post in enumerate(posts, 1)]
        step = along * (p.clearance + 0.5)
        if not all(touch(post, shifted(self.component, way * step.x, way * step.y)) for post, way in zip(posts, (-1, 1), strict=True)):
            self.warn("A post is only beside a corner of the component, so it may slide a little to that side.")
        self.cuts += [cylinder(q.x, q.y, top - deep, top + EPS, f.radius) for q in (a, b)]
        self.free.append(("The bracket", bar))
        self.result.bracket = turned(bar, self.inward)
        self.result.bed = self.inward.Rotation.multVec(UP)
        size = f.screw_through(thick, deep)
        pieces = [counted(2, "screw", f"M{f.d:g} x {size:g} mm")] + ([counted(2, "heat-set insert", f.insert)] if f.insert else [])
        self.result.hardware = ", ".join(pieces)
        self.result.how = "A bracket on two posts presses on its back"
        self.look_behind(self.high)
        return axis

    def post(self, centre, radius, length):
        return standing_post(centre, radius, self.wall, length, V(0, 1, 0) if self.upright else None)

    # Around it

    def stops(self, axis):
        """Against sliding along the sides with the snaps."""
        found = Counter()
        for sign in (-1, 1):
            side = self.sides[1 - axis, sign]
            width = min(STOP, max(2.0, 0.3 * side.span))
            targets = [side.middle] if side.span < 5 * width else [side.low + 1.5 * width, side.high - 1.5 * width]
            for target in targets:
                places = [t for _stepped, _away, t in sorted(self.around(side, target, width)) if not _stepped]
                make = lambda t, strict: self.stop(side, t, width, strict)
                solid = self.first(places, lambda t: make(t, True)) or self.first(places, lambda t: make(t, False))
                if solid:
                    found[sign] += 1
                    self.adds.append((f"Stop{sum(found.values())}", solid))
        missing = [sign for sign in (-1, 1) if not found[sign]]
        if missing:
            names = {-1: "lower", 1: "upper"} if self.upright else {-1: "one", 1: "one"}
            where = "either" if len(missing) == 2 else names[missing[0]]
            self.warn(f"There is no room for a stop on {'' if where in ('one', 'either') else 'the '}{where} side of the component, so it may slide that way.")

    def stop(self, side, t, width, strict):
        """A block next to the component, or None if there is no room for it."""
        clearance, root, low, high = self.p.clearance, root_of(self.wall), t - width / 2, t + width / 2
        edge = side.edge(low, high)
        if edge is None:
            return None
        near, far = edge + clearance, edge + clearance + self.thin
        points = side.points(low, high, edge - 1.0)
        top = max(min(float(points[:, 2].max()), float(points[:, 2].min()) + 3.0), self.wall + 1.5)
        foot = None
        if not self.upright:
            solid = block(near, far, low, high, root, top)
            solid = self.on_side(solid, side)
        elif side.sign < 0:  # a shelf
            solid = x_prism([(-near, root), (-near, top), (-far, top), (-far - (top - root), root)], low, high)
            foot = block(low, high, -far, -near, 0, top)  # its slope may run into the floor
        else:  # its lower side is a slope, which the component touches with its edge
            points = side.points(low, high)
            slack = points[:, 0] - points[:, 2]
            touches = points[slack > slack.max() - 0.01][:, 2].min()
            line, top = float(slack.max()) + clearance, max(float(touches), self.wall) + 1.5
            solid = x_prism([(line + root, root), (line + top, top), (line + top + self.thin, top), (line + top + self.thin, root)], low, high)
            foot = block(low, high, line + self.wall, line + top + self.thin, 0, top)
        return solid if self.stands_free(foot or solid, solid, strict, apart=True) else None  # rather none than one that is in the way

    def feet(self, axis):
        """What it rests on if there is a gap to the wall, below its edges on the sides with the snaps."""
        if self.p.gap < 2 * self.p.layer - 1e-6:
            return
        count = 0
        for sign in (-1, 1):
            side = self.sides[axis, sign]
            width = min(4.0, 0.25 * side.span)
            for t in (side.low + width / 2 + 0.5, side.high - width / 2 - 0.5):
                edge = side.edge(t - width / 2, t + width / 2)
                if edge is None:
                    continue
                a, b = edge - min(2.4, 0.2 * self.sides[1 - axis, 1].span), edge - 0.4
                points = side.points(t - width / 2, t + width / 2, a, b)
                if not len(points) or points[:, 2].min() < self.wall + 2 * self.p.layer:
                    continue
                top, root = float(points[:, 2].min()), root_of(self.wall)
                if self.upright:  # the slope goes down from its lower end
                    lower = side.points(t - width / 2 - (top - root), t + width / 2, a, b)
                    top = min(top, float(lower[:, 2].min()))
                    solid = with_slope(block(a, b, t - width / 2 - (top - root), t + width / 2, root, top), -FAR, FAR, t - width / 2, t + width / 2, root, top)
                else:
                    solid = block(a, b, t - width / 2, t + width / 2, root, top)
                count += 1
                self.adds.append((f"Foot{count}", self.on_side(solid, side)))
        if count < 3:
            self.warn("There is too little below the edges of the component to rest it on, so it may tilt in its gap to the wall.")

    # The wall

    def open_wall(self):
        p = self.p
        reaches = self.low < self.wall - 0.02
        if p.opening == WINDOW:
            margin = max(p.margin, 3.0) if p.gap else p.margin
            try:
                outline = grown(self.face, -margin)
            except Exception:  # of several kinds, if nothing is left
                raise CaseError("The selected face is too small for a window with this margin.") from None
            outline.translate(V(0, 0, -self.base))
            self.cuts.append(solid_between(outline, -EPS, self.wall + EPS))
        if reaches and p.opening != CLOSED:
            self.cuts += [solid_between(face, -EPS, self.wall + EPS) for face in self.sections()]
        elif reaches:
            self.warn("Part of the component reaches into the wall. It needs an opening, or a gap to the wall.")

    def sections(self):
        """Faces around everything in the wall, each seen from outside."""
        start, end = max(self.low, 0.0) + 0.05, self.wall - 0.05
        depths = [start + (end - start) * i / 4 for i in range(5)] if end > start else [(self.low + self.wall) / 2]
        faces = []
        for depth in depths:
            for wire in self.component.slice(UP, depth):
                if wire.isClosed():
                    face = Part.Face(wire)
                    face.translate(V(0, 0, -depth))
                    faces.append(grown(face, self.p.clearance + 0.1))
        kept = []
        for face in sorted(faces, key=lambda q: -q.Area):
            if not any(face.common(other).Area > 0.999 * face.Area for other in kept):
                kept.append(face)
        need(kept, "The part of the component that reaches into the wall could not be cut out. Use an opening from a sketch instead.")
        return kept

    # Together

    def rooms(self):
        """[(corner, corner, way out)] of what it needs on a side wall, see cutouts."""
        if not self.upright:
            return []
        box, more = _exact(self.component), 5.0
        out = self.inward.Rotation.multVec(UP * -1)
        return [(self.inward.multVec(V(box.XMin - more, box.YMin - more, 0)), self.inward.multVec(V(box.XMax + more, box.YMax + more, 0)), out)]

    def run(self):
        result = self.result
        axis = self.bracket() if self.p.held == BRACKET else self.snaps()
        self.stops(axis)
        self.feet(axis)
        self.open_wall()
        room = turned(outside(self.shape, self.up), self.inward.inverse())
        self.adds = [(name, solid.common(room)) for name, solid in self.adds]
        added = Part.makeCompound([solid for _name, solid in self.adds])
        self.look_around(added)
        result.added = turned(added, self.inward)
        shape = self.shape.fuse([turned(solid, self.inward) for _name, solid in self.adds])
        shape = without(shape, [turned(cut, self.inward) for cut in self.cuts])
        need(shape.isValid() and shape.Solids, "The holder could not be built. Move the component away from edges a little.")
        if len(shape.Solids) > 1:
            self.warn("The opening cuts this part into several pieces.")
        result.shape, result.component = shape, turned(self.component, self.inward)
        for name, solid in [*self.adds, *((f"Hole{i}", cut) for i, cut in enumerate(self.cuts, 1))]:
            box = solid.BoundBox
            result.spots.append((name, self.inward, (box.XMin - 0.1, box.YMin - 0.1, -0.1), (box.XMax + 0.1, box.YMax + 0.1, box.ZMax + 0.1)))
        return result

    def look_around(self, added):
        """What the component and its holder run into."""
        rest = without(self.body, self.cuts)
        for what, shape in [("The component", self.component), *self.free]:
            hit = [name for name, other in [("rest of this part", rest), *self.others] if self.meets(shape, other)]
            if hit:
                self.warn(f"{what} runs into the {' and the '.join(hit)}. Move it, or make room there.")
        hit = [name for name, other in self.others if touch(other, added)]
        if hit:
            self.warn(f"What holds the component runs into the {' and the '.join(hit)}. Move it, or make room there.")

    def meets(self, shape, other):
        """touch(), but a model that is not sound is no error."""
        try:
            return touch(shape, other)
        except Exception:
            self.warn("The component's model has faults, so it was not checked whether it runs into something.")
            return False


@dataclass
class _Post:
    centre: V
    t: float
    held: float  # height of the component below the bar
    solid: Part.Shape
