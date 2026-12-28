# SPDX-License-Identifier: MIT
"""A lid that is screwed onto the base, with posts for the screws at the wall.

The posts hang on the wall: they are only as high as the screws need, with a 45 degree slope to the
wall, below in the base and above in the lid, so they print without support.

They take the space inside that the contents leave free.  The rest of them stands out from the wall,
where that enlarges the case least, or the wall is thicker there, so that nothing stands out.
"""

import math
from dataclasses import dataclass, replace

import numpy as np

import FreeCAD as App
import Part

from . import lid_screws
from .outline import Outline, Rect, Tab
from .solids import UP, V, block, cylinder, fused, need, need_total, placed, upside_down, wall_prism, without, z_prism

SPACING = 120.0  # of the screws, if their number is not given
REACH = 3.0  # a post inside may be this far from the wall
OVERHANG = 45.0  # how far a screw may be from its corner, if that makes the case smaller
WORTH = 0.02  # by at least this much for each mm
STEP = 0.5  # of the search


def head(p):
    return lid_screws.head(_named(p))


def _named(p):
    """The parameters as lid_screws knows them: `screw_length` is that of the latches here."""
    return replace(p, screw_length=p.lid_screw_length)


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


def arrange(outline, p):
    """(Posts, the Outline or Rect that is one side wall inside the outside of the case)"""
    p = _named(p)
    seat = head(p)
    around, radius = _distance(p, seat), seat.radius
    hollow = outline.rect
    plain = Outline(None, outline.face)  # places at rounder corners would be too close to the hollow
    centres = _places(plain, p, around, radius)
    if hollow:
        centres = _least_outside(centres, hollow, p, around - radius, radius)
        walls = Outline(None, hollow.outline(p.rounding).at(p.side))
        posts = [_at_rect(x, y, hollow, radius, p.side, walls) for x, y in centres]
        if not p.screws_inside:
            return posts, hollow
        r, side = hollow, radius - p.side
        r = Rect(
            min([r.x0] + [q.x - side for q in posts]), max([r.x1] + [q.x + side for q in posts]),
            min([r.y0] + [q.y - side for q in posts]), max([r.y1] + [q.y + side for q in posts]),
        )
        r = r.around(_for_round_corners(posts, r, p))
        more = [max(0.0, (wanted - size) / 2 - p.side) for wanted, size in zip(p.least_size, (r.wide, r.high))]
        return posts, r.grown(more[0], more[0], more[1], more[1])
    posts = []
    for x, y in centres:
        nearest = Part.Vertex(x, y, 0).distToShape(outline.face.OuterWire)[1][0][1]
        out = (V(x, y) - nearest).normalize()
        posts.append(Post(x, y, radius, out, around, [(out * -1, around - min(0.3, p.side / 2))]))
    return posts, Outline(plain.at(around + radius - p.side).OuterWire) if p.screws_inside else outline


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
    return max(least, p.side + 0.3 + 2 * p.nozzle + hole)


def _least_outside(targets, hollow, p, gap, radius):
    """Move the screws from these places to nearby ones that enlarge the outside of the case least."""
    outer = hollow.around(p.side)
    # A gasket goes around everything inside, so there the screws stay outside it.
    if p.contents is None or p.gasket > 0:
        taken = [hollow]
    else:
        taken, gap = p.contents, p.clearance + 0.1
    options = [_shifted(targets, hollow, outer, taken, gap, radius, p, weights) for weights in ((1000, 1), (1, 1000), (outer.high, outer.wide))]

    def area(places):
        x, y = np.array(places).T
        wide = max(outer.x1, x.max() + radius) - min(outer.x0, x.min() - radius)
        return round(wide * (max(outer.y1, y.max() + radius) - min(outer.y0, y.min() - radius)), 1)

    return min(options, key=area)


def _shifted(targets, hollow, outer, taken, gap, radius, p, weights):
    """The best place near each, when standing out in x and y counts this much."""
    found = []
    corner, rounding = outer.around(-radius), _corner_radius(hollow, p)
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
        out_x = np.maximum(0, outer.x0 + radius - x) + np.maximum(0, x + radius - outer.x1)
        out_y = np.maximum(0, outer.y0 + radius - y) + np.maximum(0, y + radius - outer.y1)
        away = np.hypot(x - target[0], y - target[1]) + 0.1 / WORTH * _beyond_corners(x, y, radius, outer, rounding)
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
    count = p.screw_count or (2 if p.hinge_screws else 0) or max(4, math.ceil(face.OuterWire.Length / SPACING))
    need(count >= (1 if p.hinge_screws else 2), "At least two screws are needed.")
    middle = np.array(tuple(face.CenterOfMass)[:2])
    chosen = []
    box = outline.at(p.side).BoundBox
    outer = Rect(box.XMin, box.XMax, box.YMin, box.YMax)
    for spots in _candidates(face):
        spots = _allowed(np.array(spots).reshape(-1, 2), outer, p, radius)
        while len(chosen) < count and len(spots):
            others = np.array(chosen or [middle])
            room = np.min(np.hypot(*(spots[:, None] - others).transpose(2, 0, 1)), axis=1)
            best = int(np.argmax(np.round(room, 2)))
            if chosen and room[best] < 2 * radius + 1:
                break
            chosen.append(spots[best])
    need(len(chosen) == count, f"There is only room for {len(chosen)} screws.")
    # Counter-clockwise from the front left, so that they keep their numbers
    chosen.sort(key=lambda q: round((math.atan2(*(q - middle)[::-1]) + math.pi) % (2 * math.pi), 4))
    return [(float(x), float(y)) for x, y in chosen]


def _allowed(spots, outer, p, radius):
    """Those where a post does not stand out on the side that must stay clear, nor is near a hinge.  outer: Rect around the case"""
    if p.hinge_screws:  # with the hinge at the back
        spots = spots[spots[:, 1] < outer.y0 + 0.4 * outer.high]
    if p.clear_side is None:
        return spots
    out = np.array((math.cos(math.radians(p.clear_side)), math.sin(math.radians(p.clear_side))))
    limit = max(x * out[0] + y * out[1] for x in (outer.x0, outer.x1) for y in (outer.y0, outer.y1))
    return spots[spots @ out + radius <= limit + 1e-6]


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


def build(outline, p, result, blanks):
    result.posts, skin = arrange(outline, p)
    p = _named(p)
    seat, posts = head(p), result.posts
    need_total(seat.lid - (p.roof - p.parting), p.total_height, "these screw heads at this split height")
    result.tabs = [post.tab for post in posts]
    result.skin = skin.outline(p.rounding) if isinstance(skin, Rect) else skin

    # The heads are as far above the lid's edge as their inserts ask for, or as low as possible for nuts.
    under = seat.lid - seat.recess
    if not p.nuts:
        under = max(under, p.screw_length - p.insert_length - 1.5)
    under = min(under, p.roof - p.parting - seat.recess)
    top = p.parting + under + seat.recess  # of the posts on the lid, if they are outside
    seat = replace(seat, recess=p.roof - p.parting - under)
    low = lid_screws.post_low(p, seat, p.parting, p.roof)
    base = [post.bracket(low, p.split_height, p.side) for post in posts]
    lid = [upside_down(post.bracket(-(p.roof if post.intrudes else top), -p.parting, p.side)) for post in posts]
    solid = lambda low, high: result.skin.prism(p.side, low, high)
    if p.gasket > 0:
        # Beyond the gasket the base is higher and stops the lid, so that it is not squeezed too far.
        rim = outline.prism(p.side + 0.3, p.split_height, p.parting + 1)
        stops = [post.column(p.split_height - 1, p.parting) for post in posts]
        if p.screws_inside:
            stops.append(solid(p.split_height - 1, p.parting))
        base += [stop.cut(rim) for stop in stops]

    # What the posts must leave free
    if p.contents is None or p.gasket > 0:
        free = [outline.prism(0, p.bed - 99, p.roof + 99)]
    else:
        free = [block(r.x0, r.x1, r.y0, r.y1, p.bed - 99, p.roof + 99) for r in p.contents]
    trimmed = lambda shapes: [without(shape, free) for shape in shapes]
    base_cuts, lid_cuts = lid_screws.cuts(p, seat, [(q.x, q.y) for q in posts], p.parting, p.roof, result, [_nut_way(q, p) for q in posts])
    far = outline.bounds.around(p.side + 50)
    slab = lambda z0, z1: block(far.x0, far.x1, far.y0, far.y1, z0, z1)
    walls = blanks.base if not p.screws_inside else solid(p.bed, p.split_height)
    cover = blanks.lid if not p.screws_inside else solid(p.parting, p.roof)
    result.base = walls.cut(blanks.hollow).fuse(trimmed(base)).cut([slab(p.bed - 99, p.bed), *base_cuts])
    result.lid = cover.cut(blanks.dome).fuse(trimmed(lid)).cut([slab(p.roof, p.roof + 99), *lid_cuts])


def _nut_way(post, p):
    """The direction from which its nut goes in, in degrees: from inside the case if a hole there does no harm."""
    inward = p.gasket <= 0 and (p.screws_inside or post.intrudes)
    way = post.out * (-1 if inward else 1)
    return math.degrees(math.atan2(way.y, way.x))
