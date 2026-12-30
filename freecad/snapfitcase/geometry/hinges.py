# SPDX-License-Identifier: MIT
"""Hinges along one side of a case.

Hooks on the lid turn under ledges on the base, or tongues on the lid turn in slots behind it; both
come apart when the lid is open.  Or the lid turns on screws between ears on the base.
Profiles are lists of (out, z) from the wall and the parting plane.
"""

import math
from dataclasses import dataclass, field, replace

import numpy as np

import FreeCAD as App
import Part

from . import pivots
from .outline import Sampled, outward
from .shell import gasket_room
from .solids import UP, V, need, need_split, placed, upside_down, wall_prism

BEVEL = 1.5  # of the wall at a slot hinge
ARC_STEPS = 6  # straight pieces of a curved tongue
ALONG_X = App.Rotation(V(0, 1, 0), 90)  # turns the axis of a motion, Z, along the wall


@dataclass
class Hinge:
    """What a hinge adds to the base and lid and cuts from the base, in place."""

    base: list
    lid: list
    cuts: list = field(default_factory=list)


@dataclass
class Side:
    """The side of an outline with the hinge."""

    hooks: list  # Tabs
    normal: np.ndarray  # outward
    sampled: Sampled

    def facing_away(self, tangent):
        """1 for a wall right opposite the hinge, 0 for one at a right angle to it."""
        return -(outward(tangent) @ self.normal)

    def opposite(self, p, result, length, width, free, kind, advice):
        """Tabs for latches opposite the hinge, or as nearly opposite as the outline allows.

        length: of the wall that each needs; free: what must be clear of other walls, from and to
        along the wall, and outward; kind, advice: for messages.
        """
        window, count = length + 2, max(1, p.count)
        sags = self.sampled.sags(window)
        picks = []
        # Prefer flat places facing away from the hooks.  On a curved wall the mounts reach back.
        for max_sag in (1.0, 6.0):
            facing = {}
            for i in np.flatnonzero(sags <= max_sag):
                origin, tangent, _sag = self.sampled.frame(i, window)
                toward = self.facing_away(tangent)
                if toward > 0.3 and not self.sampled.blocked(origin, tangent, *free):
                    facing[int(i)] = toward
            for limit in (0.97, 0.3):
                good = sorted(i for i, toward in facing.items() if toward >= limit)
                found = self.sampled.spread(good, count, length, 2 * length + 5)
                if len(found) > len(picks):
                    picks = found
                if len(picks) == count:
                    break
            if picks:
                break
        need(picks, f"There is no flat enough place for {kind} opposite the hinge; choose another hinge side or {advice}.")
        result.note_count(len(picks), count, kind)
        return [self.sampled.tab(i, window, width) for i in picks]


# --------------------------------------------------------------------------
# Where
# --------------------------------------------------------------------------


def straight_sides(face, sampled, width):
    """Outward directions, in degrees, of the straight sides that can carry hooks, longest first."""
    sides = {}
    for edge in face.OuterWire.Edges:
        if edge.Curve.TypeId != "Part::GeomLine" or edge.Length < width:
            continue
        a, b = (np.array((v.X, v.Y)) for v in edge.Vertexes)
        tangent = (b - a) / np.hypot(*(b - a))
        for normal in (outward(tangent), -outward(tangent)):
            # Nothing may lie beyond the hooks, or the lid could not swing.
            if sampled.farthest(normal) <= a @ normal + 0.05:
                angle = math.degrees(math.atan2(normal[1], normal[0])) % 360
                angle = next((known for known in sides if abs((known - angle + 180) % 360 - 180) < 0.05), angle)
                sides[angle] = sides.get(angle, 0) + edge.Length
    # The back (+Y) wins among equals, and the order does not depend on the edge order.
    return sorted(sides, key=lambda angle: (-round(sides[angle], 2), round(abs((angle - 90 + 180) % 360 - 180), 2), angle))


def place(outline, p):
    """The Side for the hinge."""
    need(p.hinge_side >= 0, "Hinge side cannot be negative.")
    face = outline.at(p.side)
    sampled = Sampled(face)
    angle = p.hinge_angle
    if angle is None:
        sides = straight_sides(face, sampled, min(p.tab_width, 8.0)) or [90.0, 270.0, 0.0, 180.0]
        angle = sides[p.hinge_side % len(sides)]
    angle = math.radians(angle)
    normal = np.array((math.cos(angle), math.sin(angle)))
    far = sampled.farthest(normal)

    most = 4.0 if p.pins else 1.0  # sag; ears can reach back to a curved wall

    def fits(frame):
        origin, tangent, sag = frame
        return outward(tangent) @ normal > 0.9998 and origin @ normal > far - 0.05 and sag <= most

    def in_line(tabs):
        """Near a rounded corner each may be a degree off; the lid turns about one axis."""
        along = App.Rotation(UP, math.degrees(angle) + 90)
        moved = [far - np.array((t.placement.Base.x, t.placement.Base.y)) @ normal for t in tabs]
        return [
            replace(t, placement=App.Placement(t.placement.Base + V(*normal) * by, along), sag=t.sag + max(by, 0.0)) for t, by in zip(tabs, moved)
        ]

    if p.pins:
        return Side(in_line(_places_for_pins(p, sampled, fits)), normal, sampled)
    width = p.tab_width
    while True:
        frames = [sampled.frame(i, width) for i in range(sampled.count)]
        aligned = [i for i, frame in enumerate(frames) if frame and fits(frame)]
        count = max(2, round((len(aligned) * sampled.step + width) / p.tab_spacing))
        picks = sampled.spread(aligned, count, width, 1.5 * width)
        if picks:
            return Side(in_line([sampled.tab(i, width, width) for i in picks]), normal, sampled)
        width *= 0.8
        need(width >= 4, "There is no room for a hook there; choose another hinge side.")


def _places_for_pins(p, sampled, fits):
    """Tabs for hinges on screws."""
    length, room = 2 * pivots.Pivot(p).half, p.screw_diameter + 2.0  # to put the screw in, with its head
    frames = [sampled.frame(i, length) for i in range(sampled.count)]
    aligned = [i for i, frame in enumerate(frames) if frame and fits(frame)]
    count = max(2, round((len(aligned) * sampled.step + length) / p.tab_spacing))
    picks = sampled.spread(aligned, count, length, 2 * length + room) if count > 2 else []
    if len(picks) < 3:  # the heads of two are on the outer sides
        picks = sampled.spread(aligned, 2, length, length + room)
    need(picks, "There is no room for a hinge there; choose another hinge side or shorter screws.")
    tabs = [sampled.tab(i, length, length) for i in picks]
    return [replace(t, flip=i >= len(tabs) / 2) for i, t in enumerate(tabs)]


def build(p, result, hooks):
    """The Hinge at these places; its motion goes into the result."""
    result.hooks = hooks
    if p.pins:
        return pin(p, result, hooks)
    return _slots(p, result, hooks) if p.slots else hang(p, result, hooks)


# --------------------------------------------------------------------------
# Hooks
# --------------------------------------------------------------------------


def _hook_profiles(p, sag):
    """(ledge, hook, block): the lid's hook tucks under a ledge on the base."""
    n, c = p.nozzle, p.clearance
    ledge, reach, thick, edge = 5 * n, 4 * n, 4 * n, 3 * n
    embed = sag + 0.4
    outer = ledge + c + thick
    toe = ledge - reach

    def face(out):
        """The 45 degree face that holds the lid down, with some vertical play."""
        return -(edge + ledge - out) - c / 2

    hook = [
        (ledge + c, 0),
        (outer, 0),
        (outer, face(toe) - 0.5),
        (outer - 0.6, face(toe) - 1.1),
        (toe + 0.5, face(toe) - 1.1),
        (toe, face(toe) - 0.6),
        (toe, face(toe)),
        (ledge + c, face(ledge + c)),
    ]
    return (
        [(-embed, 0), (ledge, 0), (ledge, -edge), (-embed, -edge - ledge - embed)],
        hook,
        # Above the parting plane the hook hangs from a block that flares out from the lid's wall.
        [(-embed, 0), (outer, 0), (outer, -thick), (-embed, -thick - outer - embed)],
    )


def hang(p, result, hooks):
    """A Hinge of hooks."""
    result.hooks = hooks
    half = hooks[0].width / 2
    ledge, hook, block = (wall_prism(q, -half, half) for q in _hook_profiles(p, max(t.sag for t in hooks)))
    block = upside_down(block)
    if p.gasket > 0:
        ledge = ledge.cut(gasket_room(p, half + 1))
    _hook_motion(p, result, hooks[0])
    return Hinge([placed(ledge, t, p.parting) for t in hooks], [placed(q, t, p.parting) for t in hooks for q in (block, hook)])


def _hook_motion(p, result, hook):
    # The lid turns about a line outside and below the hooks' toes: from there the toes leave
    # along the ledge's 45 degree face and nothing on the lid moves down onto the base.
    out, depth = 5 * p.nozzle, axis_depth(p)
    at = hook.placement
    result.lid_motion = App.Placement(at.multVec(V(0, -out, p.parting - depth)), at.Rotation * ALONG_X)
    result.lid_angle = _widest(p, p.parting - depth, 110.0)


def _widest(p, axis, most):
    """The angle to open to: before the lid's top edge would reach the table.  axis: its height"""
    above, table = p.roof - axis, axis - p.bed
    return min(most, math.degrees(math.acos(max(-1.0, -max(table, 0.0) / above))))


def axis_depth(p):
    """How far the axis of the hooks is below the parting plane."""
    return 11 * p.nozzle + p.clearance / 2


# --------------------------------------------------------------------------
# Screws
# --------------------------------------------------------------------------


def pin(p, result, hinges):
    """A Hinge of screws, in ears on the base with a knuckle on the lid between them."""
    result.hooks = hinges
    z = pivots.Pivot(p)
    pivots.check(p, z, result, "hinges")
    axis = min(p.parting, p.roof - z.ear)  # below a thin lid's edge, so that nothing is above the lid
    edge = p.parting - axis
    missing = z.ear + 0.2 - (axis - p.bed)
    need_split(missing, p.split_height, "a hinge with these screws")
    embed = max(t.sag for t in hinges) + 0.4
    ears = _ears(p, z, edge, embed)
    knuckle = _knuckle(p, z, edge, embed)
    flat = lambda q: q.mirror(V(0, 0, 0), V(1, 0, 0))
    everywhere = lambda shapes: [placed(flat(q) if t.flip else q, t, axis) for t in hinges for q in shapes]

    at = hinges[0].placement
    result.lid_motion = App.Placement(at.multVec(V(0, -z.out, axis)), at.Rotation * ALONG_X)
    result.lid_angle = _widest(p, axis, 180.0)
    result.hardware = pivots.hardware(p, len(hinges))
    return Hinge(everywhere(ears), everywhere([knuckle]))


def _around(z, radius, start, end):
    return Part.makeCylinder(radius, end - start, V(start, -z.out, 0), V(1, 0, 0))


def _ears(p, z, edge, embed):
    """Of the base.  Heights are from the screw; edge: that of the lid."""
    rim, low = edge - p.gasket, z.ear / math.sqrt(2)  # low: where the slope to the wall starts
    front = z.out + low
    profile = [(-embed, rim), (p.clearance, rim), (z.out - low, max(low, 0)), (front, -low), (-embed, -low - front - embed)]
    holes = z.cuts(0.0)
    return [wall_prism(profile, a, b).fuse(_around(z, z.ear, a, b)).cut(holes) for a, b in z.ears]


def _knuckle(p, z, edge, embed):
    """Of the lid, which prints upside down."""
    start, end, high = z.start, z.start + z.width, z.eye / math.sqrt(2)
    front = z.out + high
    profile = [(-embed, edge), (p.clearance + 0.3, edge), (z.out - high, -high), (front, high), (-embed, high + front + embed)]
    solid = wall_prism(profile, start, end).fuse(_around(z, z.eye, start, end))
    return solid.cut(upside_down(z.cuts(0.0)[0]))


# --------------------------------------------------------------------------
# Slots
# --------------------------------------------------------------------------


LONGEST_BRIDGE = 5.0  # over a slot that is open at the back


@dataclass
class Tongue:
    """Its sloping top is what it leaves the slot along when the front of the lid is raised.

    If curved, its underside and the slot's floor are arcs around the axis.  Both face up when printed.
    """

    long: float
    thin: float  # at its end
    play: float  # room above it

    def __init__(self, p):
        self.long, self.thin, self.play = 3 * p.nozzle, 2 * p.layer, math.sqrt(2) * p.clearance
        self.curved, self.open, self.gap, self.nozzle = p.curved_tabs, p.open_slots, p.clearance, p.nozzle

    @property
    def crest(self):
        """Where the bevel above the slot starts, from the parting plane."""
        return self.lip + 0.6

    @property
    def lip(self):
        """The slot's upper edge."""
        return self.long + self.thin + self.play

    def axis(self, start):
        """(out, z) of the line it turns about; start: where the tongue leaves the slot's wall."""
        return start + 0.8 * self.long, self.thin + self.long + 1.3

    @property
    def most(self):
        """How high the wall with the slots may be, so that the lid's back wall can turn over it."""
        most = sum(self.axis(0))
        return min(most, self.crest + self.wall - 2 * self.nozzle) if self.open else most  # a thin wall's edge would be sharp

    def above(self, wall):
        """What is higher than this turns past a wall of that thickness, and most high."""
        out, z = self.axis(0)
        return z + math.hypot(wall - out, self.most - z)

    def opening(self, height, wall_top, clearance):
        """How far a lid turns, in degrees: beyond 90 its upper back edge comes down on the bevelled wall."""
        out, z = self.axis(0)
        behind, above = out + clearance, height - z
        for angle in (110.0, 105.0, 100.0, 95.0) if above < 1.5 else ():
            cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            edge_out, edge_z = out + above * sin - behind * cos, z + behind * sin + above * cos
            if edge_z >= min(wall_top, self.crest + edge_out):
                return angle
        return 90.0

    def heel(self, wall):
        """A cut below the back of a lid that reaches over this wall: behind the axis it would dig into the base."""
        out, z = self.axis(0)
        high = z - math.sqrt((z - 0.05) ** 2 - (wall - out) ** 2)
        return [(out - 0.3, 0), (wall, high), (wall + 50, high), (wall + 50, -1), (out - 0.3, -1)]

    def _arc(self, start, below, first, last):
        """Points from first to last (out from the slot's wall), this far below the way of the tongue's underside."""
        out, z = self.axis(0)
        steps = [first + (last - first) * i / ARC_STEPS for i in range(ARC_STEPS + 1)]
        return [(start + x, z - math.sqrt((z + below) ** 2 - (x - out) ** 2)) for x in steps]

    def profile(self, start, embed):
        long, thin = self.long, self.thin
        if self.curved:
            arc = self._arc(start, 0.0, -self.gap, long)
            return [(-embed, arc[0][1]), *arc, (start + long, thin), (-embed, thin + long + start + embed)]
        return [(-embed, 0), (start, 0), (start + long, 0.2), (start + long, thin), (-embed, thin + long + start + embed)]

    def slot(self, start):
        end, roof = start + self.long + 0.3, self.thin + self.play - 0.3
        far = end + 1 if self.open else end
        floor = self._arc(start, self.gap, -0.01, far - start) if self.curved else [(start - 0.01, -0.3), (far, -0.3)]
        # What is above an opening starts with a bridge one line wide, rather than with an edge in the air.
        line = self.nozzle
        above = [(far, roof + line), (end - line, roof + line)] if self.open else [(end, roof)]
        return [*floor, *above, (start - 0.01, self.lip + 0.01)]

    def pieces(self, half, gap):
        """[(start, end)] of the tabs along the wall; gap: beside each in its slot.

        The bridge over an open slot must be short, so there are several narrow ones instead of a wide one."""
        if not self.open:
            return [(-half, half)]
        rib, whole = 2 * self.nozzle, 2 * (half + gap)
        count = max(1, round((whole + rib) / (LONGEST_BRIDGE + rib)))
        wide = min(LONGEST_BRIDGE, (whole - (count - 1) * rib) / count)
        pitch, reach = (whole - wide) / max(1, count - 1), wide / 2 - gap
        middles = [(i - (count - 1) / 2) * pitch for i in range(count)]
        return [(middle - reach, middle + reach) for middle in middles]

    @property
    def wall(self):
        """Thickness of a wall with the slots in it."""
        return self.long + 0.3 if self.open else max(self.long + 0.3, BEVEL) + 2 * self.nozzle


def _slots(p, result, hooks):
    """A Hinge of tongues on the lid, in slots in blocks on the base that stand behind the lid."""
    n, c, g = p.nozzle, p.clearance, p.gasket
    tongue = Tongue(p)
    half = hooks[0].width / 2
    space = half + c + 0.1
    wide = space + 2 * n
    embed = max(t.sag for t in hooks) * (wide / half) ** 2 + 0.4
    outer = c + tongue.wall
    crest = tongue.crest
    high = max(crest, min(crest + BEVEL, p.roof - p.parting))
    low = -max(0.3, g) - 2 * n
    block = [(-embed, -g), (c, -g), (c, crest), (c + high - crest, high), (outer, high), (outer, low), (-embed, low - outer - embed)]

    out, z = tongue.axis(c)
    at = hooks[0].placement
    result.lid_motion = App.Placement(at.multVec(V(0, -out, p.parting + z)), at.Rotation * ALONG_X)
    result.lid_angle = 90.0  # the lid then lies just above the blocks

    everywhere = lambda profile, reach: [placed(wall_prism(profile, -reach, reach), t, p.parting) for t in hooks]
    return Hinge(everywhere(block, wide), everywhere(tongue.profile(c, embed), half), everywhere(tongue.slot(c), space))


def stop_lean(high, axis, away):
    """How much something this high in front of the lid must lean outward, as the lid swings out a little while its front rises.

    axis: its height above the lid's edge; away: its distance"""
    return max(0.0, (axis - high / 2) / away) + high / (8 * away)


def axis_beyond(p, rim=0.0):
    """(distance of the hinge's axis from the hollow, its height above the lid's edge)

    rim: from the hollow to where slots inside the wall start"""
    if p.slots_inside:
        return Tongue(p).axis(rim)
    if p.pins:
        return p.side + pivots.Pivot(p).out, 0.0
    if p.slots:
        return Tongue(p).axis(p.side + p.clearance)
    return p.side + 5 * p.nozzle, -axis_depth(p)


def room_to_turn(axis, depth, high):
    """How far something this high above the lid's edge must be from the walls in front and at the back, for the lid to turn past it.

    axis: see axis_beyond(); depth: of the hollow"""
    if high <= 0:
        return 0.0
    out, level = axis
    most = 0.0
    for angle in np.radians(np.arange(1, 90)):
        cos, sin = math.cos(angle), math.sin(angle)
        for z in np.arange(0.0, high + 1.0, 0.5) - level:  # on the lid's inner walls, from its edge upward
            for x in (out, out + depth):
                if x * sin + z * cos + level <= high:
                    now = x * cos - z * sin
                    most = max(most, x - now if x > out else now - x)
    return most


def swing(axis, points, face, rim, facing_out):
    """How far the lid's points near the front wall dig into it while the lid turns open.

    axis, points: (y, z); face: y of the wall's surface, or a function of z; rim: the wall's upper
    edge; facing_out: whether the wall is on the points' -Y side.
    """
    axis_y, axis_z = axis
    worst = 0.0
    for angle in np.arange(120) * 0.01:
        cos, sin = math.cos(angle), math.sin(angle)
        for y, z in points:
            y, z = y - axis_y, z - axis_z
            y, z = axis_y + y * cos + z * sin, axis_z - y * sin + z * cos
            if z < rim:
                surface = face(z) if callable(face) else face
                worst = max(worst, surface - y if facing_out else y - surface)
    return worst
