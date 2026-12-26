# SPDX-License-Identifier: MIT
"""Latches that turn on a screw in the lid and snap under a screw in the base, opposite a hinge."""

import math

import FreeCAD as App
import Part

from .hinges import axis_depth
from .screws import corner_radius, nut_size
from .shell import gasket_room, join
from .snaps import MAX_STRAIN, TARGET_STRAIN, percent
from .solids import V, finished, need, placed, round_up, turned, upside_down, wall_prism


class Sizes:
    """Distances outward from the wall, and heights from the screws."""

    def __init__(self, p):
        n, c, d = p.nozzle, p.clearance, p.screw_diameter
        flats, nut = nut_size(d)
        self.engagement = p.engagement
        self.radius = d / 2
        self.nut_corner = corner_radius(flats + 2 * p.nut_clearance)
        self.nut_depth = nut + 0.6
        self.ear = self.nut_corner + 2 * n  # ear radius around the screw
        self.ear_head = max(4 * n, 0.6 * d)  # thickness of the ears
        self.ear_nut = self.nut_depth + 3 * n
        self.width = p.screw_length - self.ear_head - self.ear_nut - 2 * c
        self.eye = d / 2 + c + max(3 * n, 0.5 * d)
        self.out = self.ear + 0.5  # screw's distance from the wall
        self.spring = max(d, 4 * n)  # thickness of the C-shaped spring
        gap = 0.5 if p.flat_latch else 1.8
        self.offset = d / 2 + c + gap + self.spring / 2  # of the spring from the line of pull
        self.inner = self.out + self.offset - self.spring / 2  # the spring's sides
        self.outer = self.inner + self.spring
        self.front = self.out + self.ear  # of the ears
        if p.flat_latch:
            self.front = max(self.front, self.outer)
        self.reach = max(self.front, self.outer + (0.0 if p.flat_latch else 4.0))  # of everything
        self.jaw = self.spring + 0.2
        self.preload = 0.35 * p.engagement
        # Room around the screws
        self.hanging = self.radius - self.preload + self.jaw  # the latch below the base's screw
        self.below = max(self.ear, self.hanging)
        self.above = max(self.ear, self.eye)

    def strain(self, rise):
        """rise: distance of each screw from the parting plane."""
        spring = 2 * rise - self.eye + self.radius - self.preload
        return self.engagement * self.spring / (2 * self.offset * spring)

    def gentle_rise(self):
        """Where strain() is as wanted."""
        spring = self.engagement * self.spring / (2 * self.offset * TARGET_STRAIN)
        return (spring + self.eye - self.radius + self.preload) / 2


def hang_beside(p, ceiling):
    """(ceiling, drop): raise the lid as far as the latches need, and hang them on its side."""
    z = Sizes(p)
    below = z.below + (3.0 if p.flat_latch else 0.0)
    least = z.ear + 0.25
    top = max(ceiling + p.top, z.above + below + 2 * least - p.bottom)
    level = max((top - z.above + below - p.bottom) / 2, top - z.above - max(least, z.gentle_rise()))
    level = min(level, top - z.above - least)
    drop = p.parting - level
    if drop <= 0:
        return top - p.top, 0.0
    if drop < p.gasket + 0.6:  # clear of the gasket and the edge of the base
        drop = p.gasket + 0.6
        if p.parting - drop + p.bottom - below < least:
            drop = 0.0
            top = max(top, p.parting + z.above + least)
    return top - p.top, drop


def build(outline, p, result, blanks, side, hinge, latches=None):
    """Mounts on the base and lid, and the latch.  latches: Tabs, if their places are already known."""
    need(1.5 <= p.screw_diameter <= 6, "Screw diameter must be between 1.5 and 6 mm.")
    need(p.latch_count >= 1, "At least one latch is needed.")
    z = Sizes(p)
    _check_width(p, z, result)
    level = p.parting - p.latch_drop
    rise, tail = _rise_and_tail(p, z, level, result)
    length = p.screw_length
    if latches is None:
        # Free space on the head's side to push the screw in.
        free = -1.5 * length - 4, length / 2 + 2, z.outer + z.spring / 2 + 5
        latches = side.opposite(p, result, length, z.width, free, "latches", "shorter screws")
    result.tabs = latches

    gap = _swing_room(p, side, latches)
    parts = _Parts(p, z, rise, max(t.sag for t in latches), gap)
    base_ears, lid_ears = parts.ears(True), [upside_down(q) for q in parts.ears(False)]
    if gap:
        wall = wall_prism([(-9, -9), (gap, -9), (gap, p.latch_drop), (-9, p.latch_drop)], -length, length)
        lid_ears = [ear.cut(wall) for ear in lid_ears]
    elif p.gasket > 0:
        base_ears = [ear.cut(gasket_room(p, length)) for ear in base_ears]
    cuts = parts.screw_cuts()

    def everywhere(shapes):
        flipped = [q.mirror(V(0, 0, 0), V(1, 0, 0)) for q in shapes] if any(t.flip for t in latches) else []
        return [placed(q, t, level) for t in latches for q in (flipped if t.flip else shapes)]

    join(
        outline, p, result, blanks, z.reach + 15,
        base=everywhere(base_ears) + hinge.base, base_cuts=everywhere(cuts) + hinge.cuts,
        lid=everywhere(lid_ears) + hinge.lid, lid_cuts=everywhere([upside_down(q) for q in cuts] + [parts.ridge_groove()]),
    )

    # Printed lying on its side, so that it flexes along the layers.
    x0 = parts.x0
    to_print = App.Placement(V(x0, 0, 0), App.Rotation(V(1, 1, 1), 120))
    result.clip = turned(parts.latch(tail), to_print.inverse())
    result.clip_placements = [
        t.placement * App.Placement(V(-2 * x0 - z.width if t.flip else 0, 0, level), App.Rotation()) * to_print for t in latches
    ]
    pivot = App.Placement(V(0, -z.out, level + rise), App.Rotation(V(0, 1, 0), -90))
    result.clip_motion = result.clip_placements[0].inverse() * latches[0].placement * pivot
    count = 2 * len(latches)
    result.hardware = f"{count} screws M{p.screw_diameter:g} x {length:g} mm and {count} nuts"


def _check_width(p, z, result):
    least = 2 * p.nozzle
    need(z.width >= least - 1e-6, f"The screws must be at least {round_up(p.screw_length + least - z.width, 10):.1f} mm long for this diameter.")
    if z.width < 4.0:
        result.warnings.append(f"The latches are only {z.width:.1f} mm wide; longer screws make them stronger.")


def _rise_and_tail(p, z, level, result):
    """(distance of each screw from the parting plane, how far a flat latch reaches below its jaw)

    The screws are far enough apart for the spring to flex gently, if there is room."""
    room_base, room_lid = level - p.bed - z.below, p.roof - level - z.above
    least = z.ear + 0.2
    need(room_base >= least - 1e-6, f"Split height must be at least {p.split_height + least - room_base:.1f} mm for latches with these screws.")
    need(
        room_lid >= least - 1e-6,
        f"Total height must be at least {p.total_height + least - room_lid:.1f} mm for latches with these screws and this split height.",
    )
    rise = least
    # A flat latch keeps some height for its tail.
    room = min(room_base - (4.0 if p.flat_latch else 0.0), room_lid)
    while z.strain(rise) > TARGET_STRAIN and rise < room - 0.1:
        rise += 0.1
    tail = 0.0
    if p.flat_latch:
        tail = min(6.0, level - p.bed - rise - z.hanging)
        if tail < 3.0:
            result.warnings.append(
                f"The latches reach only {tail:.1f} mm below the catch, which is little to pull on; "
                "raise the split height or use smaller screws."
            )
    result.strain = z.strain(rise)
    if result.strain > MAX_STRAIN:
        result.warnings.append(
            f"The latches are short and stiff {percent(result.strain)} and may wear; use "
            "smaller screws, a lower snap engagement or a taller case."
        )
    return rise, tail


def _swing_room(p, side, latches):
    """Room between the base's wall and lid ears that hang below the lid's edge.

    As the lid opens, they first swing a little toward the wall."""
    if p.latch_drop <= 0:
        return 0.0
    nearest = max(t.placement.Base.x * side.normal[0] + t.placement.Base.y * side.normal[1] for t in latches)
    away = max(1.0, side.sampled.farthest(side.normal) - nearest)
    arm = axis_depth(p)
    return p.clearance + 0.1 + min(p.latch_drop, arm) * arm / away


class _Parts:
    """The parts of one latch, in the frame of its Tab, from the parting plane."""

    def __init__(self, p, z, rise, sag, gap):
        self.p, self.z, self.rise = p, z, rise
        self.embed = sag + 0.4
        self.half = p.screw_length / 2
        self.x0 = -self.half + z.ear_head + p.clearance  # the latch's end at the screws' heads
        self.hole = z.radius + p.clearance
        # A ridge keeps the lid from sliding toward the hooks: where it starts, and its height
        self.ridge = max(p.clearance, gap) + 0.4, 1.2

    def ears(self, ridge):
        """Of the base, or upside down those of the lid."""
        z, embed = self.z, self.embed
        start, high = self.ridge
        top = [(start, 0), (start + high, high), (start + 2 * high, 0)] if ridge else []
        low = -(self.rise + (math.sqrt(2) - 1) * z.ear)
        profile = [(-embed, 0), *top, (z.front, 0), (z.front, low), (-embed, low - z.front - embed)]
        spans = (-self.half, -self.half + z.ear_head), (self.half - z.ear_nut, self.half)
        return [wall_prism(profile, a, b) for a, b in spans]

    def ridge_groove(self):
        return wall_prism(ridge_groove(*self.ridge, self.p.clearance), -self.half - 1, self.half + 1)

    def screw_cuts(self):
        """The hole, with a roof that prints as a short bridge or none, and a hexagonal nut pocket."""
        z, out, level, half = self.z, self.z.out, -self.rise, self.half
        r = self.hole
        side = r / math.sqrt(2)
        if self.p.teardrop:
            roof = [(out - side, side), (out, 2 * side), (out + side, side)]
        else:
            flat = r * (math.sqrt(2) - 1)
            roof = [(out - side, side), (out - flat, r), (out + flat, r), (out + side, side)]
        hole = Part.makeCylinder(r, 2 * half + 2, V(-half - 1, -out, level), V(1, 0, 0))
        hole = hole.fuse(wall_prism([(o, level + h) for o, h in roof], -half - 1, half + 1))
        first = math.pi / 6 if self.p.teardrop else 0.0  # a corner at the top, or a flat
        angles = [first + i * math.pi / 3 for i in range(6)]
        pocket = [(out + z.nut_corner * math.cos(a), level + z.nut_corner * math.sin(a)) for a in angles]
        return [hole, wall_prism(pocket, half - z.nut_depth, half + 1)]

    def latch(self, tail):
        """It hangs from the lid's screw and its jaw closes under the base's screw."""
        z, rise, out, eye = self.z, self.rise, self.z.out, self.z.eye
        inner, outer = z.inner, z.outer
        x0, x1 = self.x0, self.x0 + z.width
        seat = -rise - z.radius + z.preload
        floor = seat - z.jaw
        solid = lambda profile: wall_prism(profile, x0, x1)
        bar = lambda radius, more: Part.makeCylinder(radius, z.width + 2 * more, V(x0 - more, -out, rise), V(1, 0, 0))
        spine = solid([(inner, floor + 0.1), (outer, floor + 0.1), (outer, rise + eye), (inner, rise + eye)])
        body = spine.fuse(
            [
                solid(self._jaw(seat, floor) + (self._tail(seat, floor, tail) if self.p.flat_latch else self._lip(seat, floor))),
                solid([(out, rise - eye), (outer - 0.1, rise - eye), (outer - 0.1, rise + eye), (out, rise + eye)]),
                solid([(inner - 1, rise - eye + 0.1), (inner + 0.1, rise - eye + 0.1), (inner + 0.1, rise - eye - 1)]),  # a fillet
                bar(eye, 0),
            ]
        )
        return finished(body.cut(bar(self.hole, 1)), "latch")

    def _jaw(self, seat, floor):
        z, out = self.z, self.z.out
        crest, tip = 0.67 * z.radius, z.radius + 1.5
        detent = z.engagement - z.preload
        fillet = 0.6 if self.p.flat_latch else 1.0
        return [
            (z.inner + 0.1, seat + fillet),
            (z.inner - fillet, seat),
            (out, seat),
            (out - crest, seat + detent),
            (out - tip, seat + detent - 0.7 * (tip - crest)),
            (out - tip, floor + 1),
            (out - tip + 1, floor),
        ]

    def _tail(self, seat, floor, tail):
        """What a flat latch is pulled by, from behind."""
        inner, outer = self.z.inner, self.z.outer
        end = floor - tail
        taper = min(1.2, 0.4 * tail)
        return [
            (inner - 0.6, floor),
            (inner, floor - 0.6),
            (inner, end + 1.5 * taper),
            (inner + taper, end),  # thinner at the end, to let a fingertip in
            (outer - 0.4, end),
            (outer, end + 0.4),
            (outer, seat + 1),
        ]

    def _lip(self, seat, floor):
        """What other latches are pulled by."""
        outer = self.z.outer
        return [(outer + 4, floor), (outer + 4, floor + 2), (outer + 3, floor + 2.4), (outer - 0.1, floor + 2.4), (outer - 0.1, seat + 1)]


def ridge_groove(start, high, clearance):
    """Profile of the groove in the lid for a ridge on the base's mounts."""
    play = clearance * math.sqrt(2)
    return [(start - play, 0), (start + high, high + play), (start + 2 * high + play, 0), (start + high, -1)]
