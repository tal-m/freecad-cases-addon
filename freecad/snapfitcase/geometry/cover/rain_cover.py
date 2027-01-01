# SPDX-License-Identifier: MIT
"""A cover that is slid over something from above, to keep rain off.

It is described the way it is used, with Z against the direction in which it is slid on, and is printed
standing on its top.
"""

import math
from dataclasses import dataclass, field

import numpy as np

import FreeCAD as App
import Part

from ..basics.places import Tab
from ..basics.snaps import length_for, note_bending, tooth
from ..basics.solids import V, block, finished, need, need_not_negative, need_positive, placed, polygon, shifted, swept, wall_prism
from .hull import Hull, Mesh, around, direction, enclosing_circle, polyhedron, ray_hits
from .hull import sides as sides_of

LOOSE, FRICTION, SNAP = FITS = ["Loose", "Friction", "Snap"]
PERCENT, FROM_TOP, FROM_BOTTOM = COVERAGES = ["Percentage", "Distance from top", "Distance from bottom"]

SLIT = 1.0  # beside a snap
EDGE = 0.4  # below a snap
RIM = 1.0  # height of the edge of a disk
DEEPEST = 3.0  # how far behind the shell a snap may reach for a surface
LEAST_TAB = 5.0
LEAST_HAT = 5.0  # radius of its top
BRIDGE = 8.0  # the widest roof below a hat
HOOD_LIP = 1.2  # width
HOOD_DROP = 3.0  # how far it reaches down over the slits
FLARE = 0.4  # slope of the upper half of the lip; the lower one is at 45 degrees


@dataclass(frozen=True)
class Params:
    coverage: str = PERCENT
    percent: float = 100.0
    distance: float = 0.0  # from the top or bottom
    clearance: float = 1.0
    ribs: bool = True
    rib_spacing: float = 40.0
    fit: str = LOOSE
    grip: float = 0.1  # how much too narrow the ribs are, on each side
    snaps: int = 2
    snap_width: float = 10.0
    engagement: float = 0.8
    cut: bool = True  # slots for the snaps, if the cover does not reach the bottom
    hat: bool = False
    disks: int = 3
    overhang: float = 5.0
    hat_top: float = 0.0  # diameter; 0 for automatic
    hat_wall: float = 0.8
    lip: float = 0.0  # width
    hoods: bool = False  # over the slits beside the snaps
    side: float = 1.6
    top: float = 1.2
    nozzle: float = 0.4
    layer: float = 0.2
    play: float = 0.15  # between parts that touch

    @property
    def snapped(self):
        return self.fit == SNAP

    @property
    def lip_height(self):
        return 2 * self.lip / (1 + FLARE)


@dataclass
class Snap:
    tab: Tab  # on the shell, at height 0
    z: float  # of the point of the tooth
    tip: float  # how far it reaches in from the shell
    angle: float

    @property
    def spot(self):
        return np.array(self.tab.placement.Base)[:2]


@dataclass
class Result:
    cover: Part.Shape = None
    hat_top: float = 0.0  # diameter
    cut: Part.Shape = None  # copies of the solids that got slots for the snaps, or None
    hull: Hull = None
    edge: float = 0.0  # height of the lower edge
    snaps: list = field(default_factory=list)
    ribs: list = field(default_factory=list)  # Tabs
    strain: float = 0.0
    bend: float = 0.0
    warnings: list = field(default_factory=list)


def is_partial(p, height):
    """Whether part of something this high stays uncovered."""
    return covered(p, height) < height - 1e-3


def covered(p, height):
    """How much of the height is wanted under the cover."""
    amount = {PERCENT: height * p.percent / 100, FROM_TOP: p.distance, FROM_BOTTOM: height - p.distance}[p.coverage]
    return min(amount, height)


def build(shape, p):
    _check(p)
    mesh, result = Mesh(shape), Result()
    height = mesh.high - mesh.low
    depth = covered(p, height)
    need(depth >= 5, f"The cover would only be {max(depth, 0):.1f} mm deep; it needs at least 5 mm.")
    partial = is_partial(p, height)
    result.edge = mesh.high - depth
    # A cover to the bottom goes a little further for snaps.
    result.hull = hull = Hull(mesh.above(result.edge if partial else mesh.low - 1))
    if p.snapped:
        result.snaps = _place_snaps(mesh, hull, result, p, partial)
        if not partial:
            result.edge = min(s.z - (p.clearance + s.tip) - EDGE for s in result.snaps)
    result.ribs = _place_ribs(hull, result, p)
    if p.fit == FRICTION:
        _check_grip(mesh, result, p)
    result.cover = _cover(hull, mesh, result, p)
    if p.snapped and partial and p.cut:
        result.cut = _with_slots(shape, mesh, result, p)
    return result


def _check(p):
    need_positive(Side_wall_thickness=p.side, Top_thickness=p.top, Nozzle_diameter=p.nozzle, Rib_spacing=p.rib_spacing)
    need_not_negative(Clearance=p.clearance, Grip=p.grip, Fit_clearance=p.play, Lip_width=p.lip, Hat_overhang=p.overhang, Hat_top_diameter=p.hat_top)
    need(not p.hat or p.hat_wall >= p.nozzle - 1e-6, "Hat wall thickness must be at least one nozzle width.")
    need(p.side >= 2 * p.nozzle - 1e-6, "Side wall thickness must be at least two nozzle widths.")
    need(p.top >= 2 * p.layer - 1e-6, "Top thickness must be at least two layers.")
    if p.snapped:
        need_positive(Snap_depth=p.engagement)
        need(p.snap_width >= LEAST_TAB, f"Snap width must be at least {LEAST_TAB:.0f} mm.")


# --------------------------------------------------------------------------
# The cover itself
# --------------------------------------------------------------------------


def _cover(hull, mesh, result, p):
    low = result.edge
    outside = hull.outside(p.clearance, p.side, low)
    solids = [polyhedron(outside, low, hull.top + p.top)]
    hollow = hull.solid(p.clearance, low - 1)
    cuts = []
    if result.ribs:
        # What is hollow up to the ribs, and all of it between them.
        reach = p.clearance + 5
        ribs = [placed(_rib(tab.width, reach, low, hull.top + 1), tab) for tab in result.ribs]
        cuts = [hull.solid(_inside_ribs(p), low - 1), hollow.cut(ribs)]
    else:
        cuts = [hollow]
    if p.lip:
        need(low + p.lip_height < hull.top, "The cover is too low for this rain lip.")
        section = around([(a, offset - slope * low) for a, slope, offset in outside])
        # It ends half way in the wall; next to a wall that slopes as well, it goes on to the top.
        slope, end = FLARE, low + p.lip_height + p.side / 2 / FLARE
        high = min(end, hull.top)
        if any(hull.recess(a, high) > 0.01 for a in hull.angles):
            slope, high = 1.0, hull.top
        solids += _flared(section, slope, low, high if high == end else hull.top + p.top, p)
        if not p.snapped:  # snaps need the wall behind them
            cuts += _flared(hull.section(p.clearance, low), slope, low, high, p)
    if p.hat:
        column, opening, hat = _hat(hull, mesh, outside, result, p)
        solids.append(column)
        cuts += opening
    cover = solids[0].fuse(solids[1:]) if solids[1:] else solids[0]
    cover = cover.cut(cuts)
    if p.hat:
        cover = _joined(cover, hat)
    if result.snaps:
        cover = _with_snaps(cover, hull, result, p)
    return finished(cover, "cover")


def _inside_ribs(p):
    """How far the inside of the ribs is from the shell."""
    return -p.grip if p.fit == FRICTION else p.play


def _rib(width, reach, low, high):
    """Its lower end is sloped, so that it does not catch."""
    return wall_prism([(reach, low), (reach, high), (-reach, high), (-reach, low + 2 * reach)], -width / 2, width / 2)


def _flared(section, slope, low, high, p):
    """A polygon extruded upwards that gets wider towards its bottom, by this slope and then by 45 degrees.

    Above the lip it goes on inside the wall, so that nothing overhangs if that slopes as well."""
    half = p.lip_height / 2
    sides = sides_of(section)
    upper = polyhedron([(a, slope, s + slope * (low + 2 * half)) for a, s in sides], low + half, high)
    lower = polyhedron([(a, 1.0, s + slope * half + low + half) for a, s in sides], low, low + half)
    return [upper, lower]


def _hat(hull, mesh, outside, result, p):
    """(column on the cover, cuts in both, solids to add after that): thin disks with a slope of 45 degrees, each
    smaller than the one below, and flat at the top.

    A wall goes up from the end of each disk to the next one, and the cover's walls up to the disks.  The hat is
    open below, as a roof there would need support; the entity rests on ribs instead."""
    centre, radius = enclosing_circle(hull.section(p.clearance + p.side, result.edge))
    radius += p.overhang
    most = radius - p.overhang - 1
    top = p.hat_top / 2 or max(LEAST_HAT, 0.7 * radius)
    if top > most:
        if p.hat_top:
            result.warnings.append(f"The top of the hat is only {2 * most:.0f} mm wide, to leave room for its slope.")
        top = most
    result.hat_top = 2 * top
    run = (radius - top + (p.disks - 1) * p.overhang) / p.disks
    wall = p.hat_wall
    drop = wall * math.sqrt(2)  # its thickness, measured upright
    z, inner = hull.top + p.top, 0.0
    shells = []
    core = [(0.0, hull.top), (radius - wall / 2, hull.top)]  # what is inside, up to the middle of the wall
    for i in range(p.disks):
        end, high = radius - run, z + RIM + run
        if i:  # the wall from the disk below
            up = z + RIM + radius - inner - drop / 2
            shells.append([(inner - wall, z - drop), (inner, z - drop), (inner, up), (inner - wall, up + wall)])
        bend = z + RIM - drop + wall  # where the inside of the rim ends
        inside = [(radius - wall, bend), (radius - wall, z)] if bend > z else [(radius - wall + bend - z, z)]
        shells.append([(radius, z), (radius, z + RIM), (end, high), (end, high - drop), *inside])
        start = inner or radius
        core += [(r - wall / 2, z + RIM + radius - r + (wall - drop) / 2) for r in (start, end)]
        z, inner, radius = high, end, end + p.overhang
    plate = max(p.top, drop)
    shells.append([(0, z - plate), (inner + 0.01, z - plate), (inner, z), (0, z)])
    core[-1] = inner - wall / 2, z - plate / 2
    core.append((0.0, z - plate / 2))
    disks, core = _turned_around(shells, centre), _turned_around([core], centre)

    # The walls of the cover go on upwards.
    upright = lambda sides, low: polyhedron([(a, 0.0, s) for a, s in sides], low, z + 1)
    column = upright([(a, offset - slope * hull.top) for a, slope, offset in outside], hull.top).common(core)
    section = hull.section(p.clearance, hull.top)
    sides = sides_of(section)
    if min(np.ptp(section @ direction(a)) for a, _s in sides) < BRIDGE:  # a roof is a short bridge then
        return column, [], [disks]
    opening = upright(sides, hull.top - 0.5)
    if result.ribs:  # they go up with the walls
        columns = [placed(_rib(tab.width, p.clearance + 5, hull.top - 99, z + 2), tab) for tab in result.ribs]
        middle = hull.section(_inside_ribs(p), hull.top)
        opening = opening.cut([q.cut(upright(sides_of(middle), hull.top - 1)) for q in columns])
    into_walls = [(a, s + p.side / 2) for a, s in sides]
    ribs = [upright(into_walls + between, hull.top) for between in _rests(mesh, max(wall, 2 * p.nozzle))]
    return column, [opening], [disks, *(rib.common(core) for rib in ribs)]


def _joined(solid, others):
    """All of them together, which should overlap.  FreeCAD sometimes loses some of them without a word, mostly if it gets them all at once."""
    result = solid.fuse(others)
    if _holds(result, solid, others):
        return result
    for other in others:
        both = solid.fuse(other)
        need(_holds(both, solid, [other]), "FreeCAD could not join the hat and the cover. Change the overhang or the top diameter of the hat a little.")
        solid = both
    return solid


def _holds(result, solid, others):
    """Whether it is one solid with all of these in it: the middles of the longest edges of each are tried."""
    least = max(solid.Volume, sum(q.Volume for q in others) * 0.5)
    if len(result.Solids) != 1 or result.Volume <= least or not result.isValid():
        return False
    longest = [e for q in others for e in sorted(q.Edges, key=lambda e: -e.Length)[:4]]
    return all(result.isInside(e.valueAt((e.FirstParameter + e.LastParameter) / 2), 1e-3, True) for e in longest)


def _rests(mesh, thick):
    """[(angle, offset)] of the two sides of each of two parallel ribs, which the top of the entity touches."""
    lines = mesh.slice(mesh.high - 0.05)
    points = lines.reshape(-1, 2)
    across = max((direction(a) for a in range(0, 180, 15)), key=lambda q: round(np.ptp(points @ q), 2))
    angle = math.degrees(math.atan2(across[1], across[0]))
    at = lines @ across  # of both ends of each line
    low, high = at.min(), at.max()
    result = []
    for share in (0.2, 0.8):
        x = low + share * (high - low)
        if not ((at.min(1) <= x) & (at.max(1) >= x)).any():
            x = at.flat[np.abs(at - x).argmin()]
        result.append([(angle, x + thick / 2), (angle + 180, thick / 2 - x)])
    return result


def _turned_around(profiles, centre):
    """All of these together revolved about an upright axis through this place.  They are joined first, because that takes longer as solids."""
    first, *more = [Part.Face(polygon([V(r, 0, z) for r, z in profile])) for profile in profiles]
    joined = first.fuse(more).removeSplitter() if more else first
    need(len(joined.Faces) == 1, "The disks of the hat came out in pieces; try a thicker hat wall.")
    return shifted(swept(joined.Faces[0], None), *centre)


# --------------------------------------------------------------------------
# Places along the walls
# --------------------------------------------------------------------------


def _tab(spot, angle, width):
    """Origin on the shell; X along the wall, Y into it."""
    out = direction(angle)
    rotation = App.Rotation(V(-out[1], out[0], 0), V(-out[0], -out[1], 0), V(0, 0, 1), "ZXY")
    return Tab(App.Placement(V(*spot, 0), rotation), width, 0.0)


def _sides(hull, z):
    """[(angle, first corner, second corner)] of the shell at a level."""
    polygon = hull.section(0.0, z)
    result = []
    for angle in hull.angles:
        reach = polygon @ direction(angle)
        found = polygon[reach > reach.max() - 1e-3]
        along = found @ direction(angle + 90)
        if len(found) > 1 and along.max() - along.min() > 0.01:
            result.append((angle, found[along.argmin()], found[along.argmax()]))
    return result


def _place_ribs(hull, result, p):
    """Evenly along long sides, and every so often where the shell is round."""
    if not p.ribs and p.fit != FRICTION or p.fit != FRICTION and p.clearance <= p.play + 0.05:
        return []
    width, ribs, waiting = 3 * p.nozzle, [], 0.0
    sides = _sides(hull, result.edge)
    spacing = min(p.rib_spacing, sum(np.linalg.norm(b - a) for _angle, a, b in sides) / 4)
    for angle, a, b in sides:
        length = np.linalg.norm(b - a)
        if length >= min(12.0, spacing / 2):
            count = max(1 if length < 15 else 2, math.ceil(length / spacing))
            shares, waiting = [(i + 0.5) / count for i in range(count)], 0.0
        else:
            waiting += length
            if waiting < spacing / 2 or length < width / 2:
                continue
            shares, waiting = [0.5], 0.0
        ribs += [_tab(a + (b - a) * share, angle, width) for share in shares]

    def free(rib):
        """Not on a snap's tab or slits."""
        at = np.array(rib.placement.Base)[:2]
        return all(np.linalg.norm(at - s.spot) > s.tab.width / 2 + SLIT + width for s in result.snaps)

    return [rib for rib in ribs if free(rib)]


def _check_grip(mesh, result, p):
    """Friction needs ribs that touch, on opposite sides."""
    levels = np.linspace(result.edge, mesh.high, 9)[1:-1]
    slices = [mesh.slice(z) for z in levels]
    pushes = []
    for rib in result.ribs:
        at, inward = np.array(rib.placement.Base)[:2], np.array(rib.placement.Rotation.multVec(V(0, 1, 0)))[:2]
        near = [d for s in slices for d in ray_hits(s, at + inward * -1.0, inward)[:1]]
        if near and min(near) - 1.0 < p.grip:
            pushes.append(inward)
    if not any(a @ b < -0.5 for a in pushes for b in pushes):
        result.warnings.append("Few of the ribs touch the entity, so friction will hardly hold the cover. Try snaps.")


# --------------------------------------------------------------------------
# Snaps
# --------------------------------------------------------------------------


def _surface(mesh, spot, angle, width, levels):
    """How far behind the shell the surface is at some levels: the least and most across a width."""
    along, inward = direction(angle + 90), -direction(angle)
    result = []
    for z in levels:
        lines = mesh.slice(z)
        hits = [ray_hits(lines, spot + along * x - inward, inward)[:1] for x in np.linspace(-0.45, 0.45, 5) * width]
        depths = [h[0] - 1.0 if len(h) else math.inf for h in hits]
        result.append((min(depths), max(depths)))
    return result


def _snap_at(mesh, hull, spot, angle, p, low, partial):
    """A Snap at this place on the shell, or None if there is no surface to hold on to."""
    width = p.snap_width
    while _sag(hull, spot, angle, width, low) > 0.4:
        width -= 0.5
        if width < LEAST_TAB:
            return None
    levels = lambda *heights: _surface(mesh, spot, angle, width, heights)
    if partial:
        found = (_in_new_slot if p.cut else _in_own_groove)(levels, low, p)
    else:
        found = _below_bottom(mesh, levels, p)
    return found and Snap(_tab(spot, angle, width), *found, angle)


def _even(least, most):
    """Whether a surface is close enough for a snap, and flat enough."""
    return most <= DEEPEST and most - least <= 0.5


def _below_bottom(mesh, levels, p):
    """(z, tip) of a tooth under the bottom edge, which may be rounded or chamfered; or None"""
    heights = [mesh.low + h for h in (0.01, *np.arange(0.25, 8, 0.25)) if h < (mesh.high - mesh.low) / 2]
    surface = levels(*heights)
    close = [least for least, most in surface if _even(least, most)]
    if not close:
        return None
    tip = max(0.0, min(close)) + p.engagement
    # The upper side of the tooth, at 45 degrees, meets the edge.
    return min(z + least for (least, _most), z in zip(surface, heights)) - tip - 0.1, tip


def _in_new_slot(levels, low, p):
    """The same for a tooth in a slot that will be cut."""
    for depth in np.arange(0, DEEPEST, 0.5):  # the deeper the surface, the higher the tooth
        z = low + EDGE + p.clearance + p.engagement + depth + 0.5
        found = levels(z - p.engagement, z, z + p.engagement)
        least, most = min(a for a, _b in found), max(b for _a, b in found)
        if _even(least, most) and least <= depth + 0.5:
            return z, float(max(least, 0.0)) + p.engagement
    return None


def _in_own_groove(levels, low, p):
    """The same for a tooth in a groove or under an edge that is there already; see _check_hold()."""
    half = p.clearance + p.engagement
    z = low + EDGE + half
    found = [s for s in levels(*(z + half + h for h in (0.2, 1.0, 2.0))) if _even(*s)]
    if not found:
        return None
    depth = max(0.0, found[0][0])
    return z + depth, depth + p.engagement


def _sag(hull, spot, angle, width, z):
    """How far the shell curves away from its middle to the ends of a tab."""
    polygon = hull.section(0.0, z)
    lines = np.stack([polygon, np.roll(polygon, -1, axis=0)], axis=1)
    along, inward = direction(angle + 90), -direction(angle)
    hits = [ray_hits(lines, spot + along * x - inward, inward)[:1] for x in (-width / 2, width / 2)]
    return max(h[0] - 1.0 if len(h) else math.inf for h in hits)


def _place_snaps(mesh, hull, result, p, partial):
    """In opposite pairs, starting at the middles of the longest sides."""
    low = result.edge
    around_it = _sides(hull, low)
    places = []
    for angle, a, b in sorted(around_it, key=lambda s: -round(np.linalg.norm(s[2] - s[1]), 1)):
        length = np.linalg.norm(b - a)
        room = length - p.snap_width - 2 * SLIT
        count = int(max(room, 0) / 2 // 10)
        for x in sorted((i * 10.0 for i in range(-count, count + 1)), key=abs):
            places.append(((a + b) / 2 + direction(angle + 90) * x, angle))
    snaps, tried = [], {}

    def at(i):
        if i not in tried:
            tried[i] = _snap_at(mesh, hull, *places[i], p, low, partial)
        return tried[i]

    def opposite(i):
        """Lower is better; None if it does not face the last snap."""
        spot, angle = places[i]
        last = snaps[-1]
        if direction(angle) @ direction(last.angle) > -0.9:
            return None
        return abs((spot - last.spot) @ direction(last.angle + 90))

    def apart(i):
        spot, _angle = places[i]
        near = min(np.linalg.norm(spot - s.spot) for s in snaps)
        return -near if near > p.snap_width + 2 * SLIT + 4 else None

    while len(snaps) < p.snaps:
        ranks = [opposite, apart] if len(snaps) % 2 else [apart] if snaps else [lambda i: i]
        for rank in ranks:
            order = sorted((r, i) for i in range(len(places)) if (r := rank(i)) is not None)
            snap = next((s for _rank, i in order if (s := at(i))), None)
            if snap:
                break
        if not snap:
            break
        snaps.append(snap)
    need(
        snaps,
        "There is no place for a snap: " + ("near the lower edge of the cover" if partial else "at its bottom")
        + ", the entity has no surface that is wide, even and close enough to the cover. Try another coverage, narrower snaps, or friction.",
    )
    if len(snaps) < p.snaps:
        result.warnings.append(f"There is only room for {len(snaps)} of the {p.snaps} snaps.")
    if partial and not p.cut:
        _check_hold(mesh, snaps, result)
    return snaps


def _check_hold(mesh, snaps, result):
    """Whether snaps go into something that is there."""
    for snap in snaps:
        heights = np.linspace(-snap.tip, snap.tip, 9)
        found = _surface(mesh, snap.spot, snap.angle, snap.tab.width, snap.z + heights)
        if any(snap.tip - abs(h) > least + 0.1 for h, (least, _most) in zip(heights, found)):
            result.warnings.append(
                "The entity has no groove or edge for the snaps at the lower edge of the cover, so they only press on it. "
                "Turn on cutting slots, or change the coverage."
            )
            return


def _with_snaps(cover, hull, result, p):
    """Tabs between two slits, with a tooth inside."""
    wanted = length_for(p.side, p.engagement)
    gap = p.engagement + 0.5  # between a tab and the hood over it
    thick = 2 * p.nozzle
    hood_root = 0.2 + thick * math.sqrt(2)  # its height above the slits
    room = min(hull.shoulder(s.angle) - s.z for s in result.snaps) - (hood_root if p.hoods else 1)
    need(room >= 3, "The cover is too low for snaps.")
    length = min(wanted, room)
    slits, teeth = [], []
    reach = p.clearance + p.side + p.lip + 3
    for snap in result.snaps:
        half, tall = snap.tab.width / 2, p.clearance + snap.tip
        for x in (-half - SLIT, half):
            inward = 2 + hull.recess(snap.angle, snap.z + length)
            slits.append(placed(block(x, x + SLIT, -reach, inward, result.edge - 1, snap.z + length), snap.tab))
        root = p.clearance + 0.5 * p.side  # inside the wall
        profile = [(root, snap.z - tall), (p.clearance, snap.z - tall), (-snap.tip, snap.z), (root, snap.z + tall + 0.5 * p.side)]
        teeth.append(placed(wall_prism(profile, -half, half), snap.tab))
    note_bending(result, p.side, p.engagement, length, advice="A thinner wall, a lower snap depth or a deeper cover helps.")
    cover = cover.cut(slits).fuse(teeth)
    if not p.hoods:
        return cover
    if min(s.z for s in result.snaps) + length - HOOD_DROP < result.edge + p.lip_height + p.engagement:
        result.warnings.append("The snaps are too short, or the lip is too high, for covers over the gaps beside the snaps.")
        return cover
    roof = hull.top + p.top
    box = cover.BoundBox
    beyond = [
        polyhedron(hull.grown(p.clearance), result.edge - 1, roof + 1),
        block(box.XMin - 9, box.XMax + 9, box.YMin - 9, box.YMax + 9, roof, roof + 9),
    ]
    return cover.fuse([_hood(s, s.z + length, p.clearance + p.side, gap, thick, hood_root).cut(beyond) for s in result.snaps])


def _hood(snap, top, face, gap, thick, root):
    """A small roof over a snap and the slits beside it, with a lip and closed ends.

    top: of the slits; face: outside of the wall; gap: room for the tab to bend"""
    out, low, deep = face + gap + thick, top - HOOD_DROP, face - 5
    outer = [
        (deep, top + root + 5), (face, top + root), (out, top + root - gap - thick), (out, low + HOOD_LIP), (out + HOOD_LIP, low), (deep, low),
    ]
    under = top + 0.2
    inner = [(deep - 1, under), (face, under), (face + gap, under - gap), (face + gap, low - 1), (deep - 1, low - 1)]
    half = snap.tab.width / 2 + SLIT + 0.5
    return placed(wall_prism(outer, -half - thick, half + thick).cut(wall_prism(inner, -half, half)), snap.tab)


def _with_slots(shape, mesh, result, p):
    """Copies of the solids that the snaps reach, with slots for them."""
    slots = []
    for snap in result.snaps:
        half = snap.tab.width / 2 + 2 * p.play
        deep = snap.tip + p.play + 0.1
        slots.append(placed(wall_prism(tooth(1.0, -deep, snap.z), -half, half), snap.tab))
        hits = ray_hits(mesh.slice(snap.z), snap.spot + direction(snap.angle), -direction(snap.angle))
        if len(hits) > 1 and hits[1] - 1.0 < deep + 2 * p.nozzle:
            result.warnings.append(f"A slot is {deep - hits[0] + 1:.1f} mm deep in a wall of only {hits[1] - hits[0]:.1f} mm; a lower snap depth helps.")
    cut = []
    for solid in shape.Solids:
        near = [s for s in slots if solid.BoundBox.intersect(s.BoundBox) and solid.common(s).Volume > 1e-3]
        if near:
            cut += solid.cut(near).Solids
    need(cut, "The snaps do not reach a solid part, so no slots can be cut for them. Turn off cutting slots, or choose snaps under the bottom.")
    return Part.makeCompound(cut)
