# SPDX-License-Identifier: MIT
"""A lid that is screwed onto the base, with posts for the screws at the wall.

The posts hang on the wall: they are only as high as the screws need, with a 45 degree slope to the
wall, below in the base and above in the lid, so they print without support.

Outside, they take the space inside that the contents leave free, and the rest of them stands out from the
wall, where that enlarges the case least.  Through the wall, the screws are in the middle of it.  Inside, the
wall is so thick that nothing stands out.
"""

import math
from dataclasses import dataclass, replace

import numpy as np

import FreeCAD as App
import Part

from ..basics.outline import Outline, Rect, rect_around
from ..basics.places import Tab
from ..basics.solids import UP, V, cylinder, fused, need, need_total, placed, upside_down, wall_prism, without, z_prism
from . import lid_screws
from .lid_screws import head
from .kinds import SCREWS_IN_WALL, SCREWS_INSIDE, SCREWS_OUTSIDE
from .shell import BESIDE_GASKET, below_bed

SPACING = 120.0  # of the screws, if their number is not given
REACH = 3.0  # a post inside may be this far from the wall
OVERHANG = 45.0  # how far a screw may be from its corner, if that makes the case smaller
WORTH = 0.02  # by at least this much for each mm
STEP = 0.5  # of the search


@dataclass
class Post:
    x: float
    y: float
    radius: float
    out: App.Vector  # from the nearest wall
    beyond: float  # how far its middle is outside the hollow, or if negative inside
    ways: list  # [(direction, how far)] to the walls that it is joined to
    walls: Outline = None  # the outside of the case, which what joins it to the walls beside it stays within

    @property
    def intrudes(self):
        return self.beyond < self.radius

    @property
    def tab(self):
        """Its place, looking away from the inside."""
        turn = App.Rotation(UP, math.degrees(math.atan2(self.out.x, -self.out.y)))
        return Tab(App.Placement(V(self.x, self.y), turn), 2 * self.radius, 0.0)

    def turned(self, to):
        at, turn = to.multVec(V(self.x, self.y)), to.Rotation.multVec
        return replace(self, x=at.x, y=at.y, out=turn(self.out), ways=[(turn(way), far) for way, far in self.ways], walls=self.walls and self.walls.turned(to))

    def column(self, low, high, more=0.0):
        """All of it from above, or by `more` larger, for the room that it needs."""
        r = self.radius + more
        joined = []
        for way, far in self.ways:
            across, start = UP.cross(way) * r, V(self.x, self.y)
            end = start + way * (far + more)
            bar = z_prism([(q.x, q.y) for q in (start - across, end - across, end + across, start + across)], low, high)
            if self.walls and way.dot(self.out) > -0.999:
                bar = bar.common(self.walls.prism(more, low, high))  # not beyond a round corner
            joined.append(bar)
        return fused(cylinder(self.x, self.y, low, high, r), joined)

    def bracket(self, low, high, side):
        """The same with its lower side, at `low`, sloping down to the wall from where it stands out."""
        r = self.radius
        root = -self.beyond if self.beyond > 0 else side / 2 - self.beyond  # where it meets the wall
        profile = [(root, high)]
        if root > -r:
            profile += [(-r, high), (-r, low), (root, low - root - r)]
        if root < r:
            profile += [(root, low - r + root), (r, low), (r, high)]
        else:
            profile += [(root + 1, low - root - r), (root + 1, high)]
        slope = placed(wall_prism(profile, -r - REACH - 1, r + REACH + 1), self.tab)
        return self.column(low - 2 * r - self.beyond - side - REACH, high).common(slope)


# --------------------------------------------------------------------------
# Places
# --------------------------------------------------------------------------


def placed_as(p):
    """Where the posts are.  A gasket goes around the inside, so that no screw can be in the wall there."""
    return SCREWS_OUTSIDE if p.gasket > 0 and p.screw_place == SCREWS_IN_WALL else p.screw_place


def _to_outside(p, radius):
    """From the middle of a post to the outside of the case."""
    return {SCREWS_INSIDE: radius, SCREWS_IN_WALL: p.side / 2}[placed_as(p)]


def _outside_hollow(p):
    """Whether posts stay out of all of the hollow: with a gasket, the screws are outside it."""
    return p.contents is None or p.gasket > 0 or p.hinge_screws


def arrange(outline, p):
    """(Posts, the Outline or Rect that is one side wall inside the outside of the case)"""
    seat, place = head(p), placed_as(p)
    around, radius = _distance(p, seat), seat.radius
    hollow, reaches_in = outline.rect, place == SCREWS_IN_WALL and not p.crowded
    if reaches_in:
        around = p.side / 2
    plain = Outline(None, outline.face)  # places at rounder corners would be too close to the hollow
    centres = _places(plain, p, around, radius)
    if hollow:
        if reaches_in:
            taken, gap = [hollow.around(around - radius)], 0.0
        elif _outside_hollow(p):
            taken, gap = [hollow], around - radius
        else:
            taken, gap = p.contents, p.clearance + 0.1
            if place == SCREWS_IN_WALL:  # not further inside than that
                taken = [*taken, hollow.around(p.side / 2 - radius - gap)]
        centres = _least_outside(centres, hollow, p, taken, gap, radius)
        walls = Outline(None, hollow.outline(p.rounding).at(p.side))
        posts = [_at_rect(x, y, hollow, radius, p.side, walls) for x, y in centres]
        if place == SCREWS_OUTSIDE:
            return posts, hollow
        r, more = hollow, _to_outside(p, radius) - p.side
        r = Rect(
            min([r.x0] + [q.x - more for q in posts]), max([r.x1] + [q.x + more for q in posts]),
            min([r.y0] + [q.y - more for q in posts]), max([r.y1] + [q.y + more for q in posts]),
        )
        if place == SCREWS_INSIDE:
            r = r.around(_for_round_corners(posts, r, p))
        short = [max(0.0, (wanted - size) / 2 - p.side) for wanted, size in zip(p.least_size, (r.wide, r.high))]
        return posts, r.grown(short[0], short[0], short[1], short[1])
    posts = []
    for x, y in centres:
        nearest = Part.Vertex(x, y, 0).distToShape(outline.face.OuterWire)[1][0][1]
        out = (V(x, y) - nearest).normalize()
        posts.append(Post(x, y, radius, out, around, [(out * -1, around - min(0.3, p.side / 2))]))
    thicker = 0.0 if place == SCREWS_OUTSIDE else around + _to_outside(p, radius) - p.side
    return posts, Outline(plain.at(thicker).OuterWire) if thicker > 1e-6 else outline


def front_room(p):
    """How much thicker the wall opposite a hinge is for its screws."""
    place, seat = placed_as(p), head(p)
    if place == SCREWS_OUTSIDE or place == SCREWS_IN_WALL and not p.crowded:
        return 0.0
    return _distance(p, seat) + _to_outside(p, seat.radius) - p.side


def _in_front(main, p, result):
    """Posts in the straight wall opposite a hinge, which is at the back.  main: the Outline one side wall inside the outside"""
    radius = head(p).radius
    y = main.bounds.y0 - p.side + _to_outside(p, radius)
    x0, x1 = main.flat(back=False)
    beside = radius if main.rect is None else radius - p.side + max(0.0, _corner_radius(main.bounds, p) - radius)
    x0, x1 = x0 + beside, x1 - beside
    wanted = p.count or 2
    count = min(wanted, int(max(0.0, x1 - x0) // (2 * radius + 1)) + 1)
    result.note_count(count, wanted, "screws")
    spots = np.linspace(x0, x1, count) if count > 1 else [(x0 + x1) / 2]
    beyond = main.bounds.y0 - y
    return [Post(float(x), y, radius, V(0, -1), beyond, [(V(0, 1), max(beyond, 0.0))]) for x in spots]


def _at_rect(x, y, r, radius, side, walls):
    """The Post here, joined to every wall that it is close to."""
    beyond = [(V(-1, 0), r.x0 - x), (V(1, 0), x - r.x1), (V(0, -1), r.y0 - y), (V(0, 1), y - r.y1)]
    outside = [(way, far) for way, far in beyond if far > 0]
    if outside:
        out = sum((way * far for way, far in outside), V())
        far = out.Length
        out.normalize()
        ways = [(out * -1, far)]
    else:
        out, far = max(beyond, key=lambda q: q[1])
        ways = []
    ways += [(way, side / 2 - off) for way, off in beyond if off <= 0 and -off < radius + REACH and (not outside or -off < radius)]
    return Post(x, y, radius, out, far, ways, walls)


def _beyond_corners(x, y, radius, outer, corner):
    """How far posts reach out of the round corners of the outside, a Rect."""
    dx = np.maximum(outer.x0 + corner - x, x - outer.x1 + corner)
    dy = np.maximum(outer.y0 + corner - y, y - outer.y1 + corner)
    return np.where((dx > 0) & (dy > 0), np.hypot(dx, dy) + radius - corner, 0.0).clip(0)


def _corner_radius(r, p):
    """Of the outside of the walls around this Rect."""
    return r.outline(p.rounding).corner_arc(V(r.x0, r.y0), p.side)[1]


def _for_round_corners(posts, r, p):
    """By how much a case must be larger all around for its round corners to go around the posts."""
    x, y = np.array([(q.x, q.y) for q in posts]).T
    corner, more = _corner_radius(r, p), 0.0
    while more < corner and _beyond_corners(x, y, posts[0].radius, r.around(p.side + more), corner).max() > 1e-6:
        more += 0.05
    return more


def _distance(p, seat):
    """From the outline to screws that are outside."""
    least = seat.radius + 0.05  # the posts stay outside the hollow
    if p.gasket <= 0:
        return least
    hole = p.screw / 2 + p.clearance if p.nuts else p.insert_hole / 2
    return max(least, p.side + BESIDE_GASKET + 2 * p.nozzle + hole)


def _least_outside(targets, hollow, p, taken, gap, radius):
    """Move the screws from these places to nearby ones that enlarge the outside of the case least.

    taken: Rects that the posts stay this gap away from"""
    outer = hollow.around(p.side)
    reach = _to_outside(p, radius) if placed_as(p) == SCREWS_IN_WALL else radius
    options = [_shifted(targets, hollow, outer, taken, gap, radius, reach, p, weights) for weights in ((1000, 1), (1, 1000), (outer.high, outer.wide))]

    def area(places):
        x, y = np.array(places).T
        wide = max(outer.x1, x.max() + reach) - min(outer.x0, x.min() - reach)
        return round(wide * (max(outer.y1, y.max() + reach) - min(outer.y0, y.min() - reach)), 1)

    return min(options, key=area)


def _shifted(targets, hollow, outer, taken, gap, radius, reach, p, weights):
    """The best place near each, when standing out in x and y counts this much."""
    found = []
    corner, rounding = outer.around(-reach), _corner_radius(hollow, p)
    for target in targets:
        xs = _lines(target[0], [corner.x0, corner.x1, *(v for r in [hollow, *taken] for v in (r.x0 - radius - gap, r.x1 + radius + gap))])
        ys = _lines(target[1], [corner.y0, corner.y1, *(v for r in [hollow, *taken] for v in (r.y0 - radius - gap, r.y1 + radius + gap))])
        x, y = (a.ravel() for a in np.meshgrid(xs, ys))
        good = _apart(x, y, hollow) <= radius + gap + 1e-6
        good &= (np.minimum.reduce([x - hollow.x0, hollow.x1 - x, y - hollow.y0, hollow.y1 - y]) <= radius + REACH)
        for r in taken:
            good &= (_apart(x, y, r) >= radius + gap - 1e-6) & ~_between(x, y, r, hollow, radius, gap)
        for a, b in found:
            good &= np.hypot(x - a, y - b) >= 2 * radius + 1
        spots = np.stack((x, y), axis=1)[good]
        spots = _allowed(spots, outer, p, radius) if len(spots) else spots
        if not len(spots):
            found.append(target)
            continue
        x, y = spots.T
        out_x = np.maximum(0, outer.x0 + reach - x) + np.maximum(0, x + reach - outer.x1)
        out_y = np.maximum(0, outer.y0 + reach - y) + np.maximum(0, y + reach - outer.y1)
        away = np.hypot(x - target[0], y - target[1]) + 0.1 / WORTH * _beyond_corners(x, y, reach, outer, rounding)
        best = np.argmin(np.round(weights[0] * out_x + weights[1] * out_y + WORTH * min(weights) * away, 4))
        found.append((float(x[best]), float(y[best])))
    return found


def _between(x, y, r, hollow, radius, gap):
    """Whether a Rect is in the way of what joins a post to a wall; see _at_rect."""
    beyond = hollow.x0 - x, x - hollow.x1, hollow.y0 - y, y - hollow.y1
    reach = np.where(np.maximum.reduce(beyond) > 0, radius, radius + REACH)
    near = [(off <= 0) & (-off < reach) for off in beyond]
    wide = radius + gap - 1e-6
    level, plumb = (r.y0 < y + wide) & (r.y1 > y - wide), (r.x0 < x + wide) & (r.x1 > x - wide)
    return level & (near[0] & (r.x0 < x) | near[1] & (r.x1 > x)) | plumb & (near[2] & (r.y0 < y) | near[3] & (r.y1 > y))


def _lines(middle, special):
    """Coordinates to try: a grid, and those where a post is level with something."""
    grid = middle + np.arange(-OVERHANG, OVERHANG + STEP / 2, STEP)
    return np.append(grid, [v for v in special if abs(v - middle) <= OVERHANG])


def _apart(x, y, r):
    """Distances from a Rect."""
    return np.hypot(np.maximum(0, np.maximum(r.x0 - x, x - r.x1)), np.maximum(0, np.maximum(r.y0 - y, y - r.y1)))


def _places(outline, p, around, radius):
    """[(x, y)] of the screws, in the corners first and otherwise as far from the others as possible."""
    face = outline.at(around)
    count = max(p.count, 1 if p.hinge_screws else 2) if p.count else (2 if p.hinge_screws else max(4, math.ceil(face.OuterWire.Length / SPACING)))
    middle = np.array(tuple(face.CenterOfMass)[:2])
    chosen = []
    outer = rect_around(outline.at(p.side))
    for spots in _candidates(face):
        spots = _allowed(np.array(spots).reshape(-1, 2), outer, p, radius)
        while len(chosen) < count and len(spots):
            others = np.array(chosen or [middle])
            room = np.min(np.hypot(*(spots[:, None] - others).transpose(2, 0, 1)), axis=1)
            best = int(np.argmax(np.round(room, 2)))
            if chosen and room[best] < 2 * radius + 1:
                break
            chosen.append(spots[best])
    need(chosen, "There is no room for screws there.")
    # Counter-clockwise from the front left, so that they keep their numbers
    chosen.sort(key=lambda q: round((math.atan2(*(q - middle)[::-1]) + math.pi) % (2 * math.pi), 4))
    return [(float(x), float(y)) for x, y in chosen]


def _allowed(spots, outer, p, radius):
    """Those where a post does not stand out on the side that must stay clear, nor is near a hinge.  outer: Rect around the case"""
    if p.hinge_screws:  # with the hinge at the back
        spots = spots[spots[:, 1] < outer.y0 + 0.4 * outer.high]
    if p.clear_side is None:
        return spots
    out = V(math.cos(math.radians(p.clear_side)), math.sin(math.radians(p.clear_side)))
    return spots[spots @ np.array((out.x, out.y)) + radius <= outer.reach(out) + 1e-6]


def _candidates(face):
    """(middles of the corners, points everywhere else) on the outline of a face."""
    corners, others = [], []
    for edge in face.OuterWire.Edges:
        first, last = edge.ParameterRange
        if edge.Curve.TypeId == "Part::GeomCircle" and math.pi / 4 < last - first < math.pi - 1e-3:
            q = edge.valueAt((first + last) / 2)
            if not face.isInside(q + (q - edge.Curve.Center) * 1e-3, 1e-6, True):  # not a hollow one
                corners.append((q.x, q.y))
        else:
            others += [(q.x, q.y) for q in edge.discretize(Number=max(3, math.ceil(edge.Length) + 1))]
    return corners, others


# --------------------------------------------------------------------------
# Solids
# --------------------------------------------------------------------------


def build(outline, p, result, blanks, main=None):
    """The base and lid with the screws.

    outline: of the hollow; main: for a hinged lid, the Outline that the outside is one side wall from"""
    place, seat = placed_as(p), head(p)
    if place != p.screw_place:
        result.warnings.append("The gasket goes around the inside of the wall, so the screws are outside the wall instead of in it.")
    in_front = main and place != SCREWS_OUTSIDE
    if in_front:
        posts, skin = _in_front(main, p, result), main
    else:
        posts, skin = arrange(outline, p)
        result.note_alone(p.count, "screws")
        result.note_count(len(posts), p.count, "screws")
    result.posts = posts
    need_total(seat.lid - (p.roof - p.parting), p.total_height, "these screw heads at this split height")
    result.tabs = [post.tab for post in posts]
    result.skin = skin.outline(p.rounding) if isinstance(skin, Rect) else skin
    thick = place != SCREWS_OUTSIDE and not in_front  # the walls go around the posts, or their middles

    seat, top = _sunk(p, seat)
    low = lid_screws.post_low(p, seat, p.parting, p.roof)
    if p.gasket > 0:
        low = min(low, p.split_height - 1)  # where what stops the lid begins
    standing = [] if in_front and place == SCREWS_INSIDE else posts  # the others are all in the wall
    base = [post.bracket(low, p.split_height, p.side) for post in standing]
    lid = [upside_down(post.bracket(-(p.roof if post.intrudes else top), -p.parting, p.side)) for post in standing]
    solid = lambda low, high: result.skin.prism(p.side, low, high)
    if p.gasket > 0:
        # Beyond the gasket the base is higher and stops the lid, so that it is not squeezed too far.
        rim = outline.prism(p.side + BESIDE_GASKET, p.split_height, p.parting + 1)
        stops = [post.column(p.split_height - 1, p.parting) for post in standing]
        if thick:
            stops.append(solid(p.split_height - 1, p.parting))
        base += [stop.cut(rim) for stop in stops]

    # What the posts must leave free
    if place == SCREWS_IN_WALL and not p.crowded:
        free = []
    elif _outside_hollow(p):
        free = [outline.prism(0, p.bed - 99, p.roof + 99)]
    else:
        free = [r.block(p.bed - 99, p.roof + 99) for r in p.contents]
    trimmed = lambda shapes: [without(shape, free) for shape in shapes] if free else shapes
    base_cuts, lid_cuts = lid_screws.cuts(p, seat, [(q.x, q.y) for q in posts], p.parting, p.roof, result, [_nut_way(q, p) for q in posts])
    below, above = below_bed(p)
    walls = blanks.base if not thick else solid(p.bed, p.split_height)
    cover = blanks.lid if not thick else solid(p.parting, p.roof)
    result.base = walls.cut(blanks.hollow).fuse(trimmed(base)).cut([below, *base_cuts])
    result.lid = cover.cut(blanks.dome).fuse(trimmed(lid)).cut([above, *lid_cuts])


def _sunk(p, seat):
    """(the Head with its recess in this lid, top of the posts on the lid if they are outside)

    The heads are as far above the lid's edge as their inserts ask for, or as low as possible for nuts."""
    under = seat.lid - seat.recess
    if not p.nuts:
        under = max(under, p.lid_screw_length - p.insert_length - 1.5)
    under = min(under, p.roof - p.parting - seat.recess)
    return replace(seat, recess=p.roof - p.parting - under), p.parting + under + seat.recess


def _nut_way(post, p):
    """The direction from which its nut goes in, in degrees: from inside the case if a hole there does no harm."""
    inward = p.gasket <= 0 and (placed_as(p) == SCREWS_INSIDE or post.intrudes)
    way = post.out * (-1 if inward else 1)
    return math.degrees(math.atan2(way.y, way.x))
