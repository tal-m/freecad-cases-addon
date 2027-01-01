# SPDX-License-Identifier: MIT
"""A case in which the board and the batteries stand upright: one unit, that slides into a deep base from above.

The unit is that of a stacked case, and is laid out in the same frame: the board's, with z from the front wall to the back.
The tray's two upright edges run in channels on the side walls.  It stands on the bottom, and the lid keeps it down.

The case is a rectangle, or follows an outline that is perpendicular to the board and shows where the board stands in it.

The case has a frame of its own: X along the front wall, Y from the board to the batteries, and Z up, from the floor inside the base.
Its X = 0 and Y = 0 are at the drawing's origin, on the side of the board that faces the front wall.
"""

import math
from dataclasses import replace

import FreeCAD as App
import Part

from ..basics.notes import LARGER, Note
from ..basics.outline import Outline, Rect, rect_around
from ..basics.solids import FAR, UP, V, CaseError, block, finished, fused, need, round_up, turned, without, x_prism
from ..closures import enclosure, hinges, kinds
from ..closures.hinges import touches_as_it_opens
from . import battery_inside, tray, tray_place, unit
from .board_parts import contents, hardware
from .board_shape import filled, nearest_place
from .boards import SIDES, BoardResult, Spot, Wall
from .heights import base_and_lid

STANDS_OUT = 15.0  # of the base, to take hold of the unit
LESS = 10.0, 5.0, 0.0  # in an outline, if the lid cannot turn past that
HARD_TO_HOLD = 5.0
WORTH_A_NOTE = 4.0  # of room for a hinged lid
LEAST_BASE = 10.0  # height of one that still guides the unit
FLARE = 1.5  # of the channels at their upper end
GRIPS = 2.0, 6.0  # from the ends of the channels to a friction ridge, and its length
LOOSE_BEHIND = 3.0  # from the batteries to the wall, before they need ribs there to stay in the tray
RIB = 2.0  # width of those
INTO_WALL = -0.2
PAD = 8.0, 1.0  # width of what the lid keeps the tray down with, and how far it is wider than the tray's floor


class _Sizes(tray_place.Sizes):
    """Channels for two edges of the tray, instead of ribs below it.  So nothing that the others derive from a split or the height of ribs is used."""

    def __init__(self, p, pair):
        super().__init__(p)
        self.pair, self.channel = pair, self.rib
        self.beside = self.zone = self.across = self.rib + self.clear
        self.thick_rib = max(2.0, 3 * p.shell.nozzle)


def build(drawing, p, result):
    up, hollow = way_up(drawing, p.up), hollow_around(drawing, p.up, p.shell.rounding)
    if hollow:  # it tells how far the front wall is from the board
        p = replace(p, below=-hollow.bounds.y0)
        result.sides = [(name, turned(edge, _seen_from_above(drawing, up))) for name, edge in drawing.outline_edges]
        result.shape, result.inside = hollow, hollow.bounds
    p = unit.prepare(drawing, p, result)
    stack = _Stack(drawing, p, up, result)
    p = _below_end(p, stack.top, result)
    splits = _splits(p, stack.top)
    if hollow:
        shell, channels = p.shell, _between_walls(p, stack, hollow, result)
    else:
        shell, channels = _in_rectangle(p, stack, splits[0], result)
        splits = splits[:1]
    stack.build_tray(channels)
    for_lid, touches = _base_and_lid(p, shell, stack, splits, result)
    stack.inner.tray = turned(result.tray, stack.to_case.inverse())
    guides = [_channel(p, stack.sizes, wall, stack.plate, result) for wall in channels] + list(_behind_batteries(p, stack.behind, result))
    result.base = finished(fused(result.base, guides), "base")
    unit.advise(p, drawing.board, stack.place, stack.inner)
    _note_holding(p, stack.top, splits, touches, result)
    result.hardware = hardware(result.fixings, for_lid)
    return p


class _Stack:
    """Board, spacers, tray and batteries: laid out as if they were in a flat case, and then stood up in this one.  Heights and places are those in the case."""

    def __init__(self, drawing, p, up, result):
        self.up, self.right, self.result = up, UP.cross(up), result
        lay, fixings = result.layout, result.fixings
        # The closure and the wanted sizes are those of the upright case, so they must not change the flat one.
        plain = replace(p.shell, closure=kinds.SNAP)
        self.flat = flat = replace(p, shell=plain, least_tray=False, blocked=(), split=0.0, length_total=0.0, width_total=0.0, height_total=0.0)
        self.sizes = _Sizes(flat, "y" if up.x else "x")
        self.place = place = self._choose_place(drawing)
        floor = p.under + p.floor + place.needed
        turn, centre = App.Rotation(UP, place.rotation), drawing.middle
        self.inner = BoardResult(
            inside=place.inside, warnings=result.warnings, layout=lay, cells=p.cells, fixings=fixings, rotation=place.rotation, raised=place.needed,
            levels=unit.Levels(p.under, floor, floor + lay.walls),
            turn=App.Placement(V(centre.x + place.x, centre.y + place.y, floor) - turn.multVec(lay.inside.centre), turn),
        )

        self.lowest = -place.inside.reach(up * -1) + self.sizes.clear
        self.top = place.inside.reach(up) - self.sizes.clear - self.lowest
        self.ends = -place.inside.reach(self.right * -1), place.inside.reach(self.right)  # least x0 and x1 of the hollow for it, with the channels
        self.plate = p.under - p.below  # y of the tray's lower side
        highest = floor + max(lay.walls, lay.axis + p.cells.diameter / 2)
        self.behind = max(floor + lay.ceiling, highest) + self.sizes.clear - p.below  # y of the back wall that keeps the batteries in
        self.spare = self.behind + p.below - highest  # from there to the batteries

        result.stand = App.Placement(up * self.lowest, _standing(up))
        self.to_case = (App.Placement(V(0, 0, p.below), App.Rotation()) * result.stand).inverse()
        result.upper_end = next(side for side, way in SIDES.items() if way.dot(up) > 0.5)
        result.turn, result.levels, result.unit = self.to_case * self.inner.turn, self.inner.levels, self.inner
        result.rotation, result.offset, result.raised = place.rotation, (place.x, place.y), place.needed
        result.spacers = turned(Part.makeCompound(unit.spacers(p, fixings)), self.to_case)
        result.contents = turned(contents(flat, drawing.board, battery_inside.contents(p.cells, lay), fixings, self.inner), self.to_case)
        result.contacts = battery_inside.needed(p.cells, lay)

    def _choose_place(self, drawing):
        """The tray's Place on the board."""
        known, result = len(self.result.warnings), self.result
        place, _ribs, _held = tray_place.choose(self.flat, self.sizes, result.layout, result.fixings, drawing.board.BoundBox, result)
        if drawing.plan:  # no tray makes an outline larger
            result.warnings[known:] = [note for note in result.warnings[known:] if getattr(note, "kind", None) != LARGER]
        return place

    def build_tray(self, channels):
        """As wide as the case has become."""
        clear = self.sizes.clear
        across = [self.right * wall.corner.x for wall in channels]
        along = [self.up * (self.lowest - clear), self.up * (self.lowest + self.top + clear)]
        low, high = (sorted(q.dot(V(1, 1, 0)) for q in ends) for ends in (across, along))
        self.inner.inside = Rect(*high, *low) if self.up.x else Rect(*low, *high)
        self.whole_tray = turned(tray.build(self.flat, self.sizes, self.result.layout, self.result.fixings, self.inner), self.to_case)

    def tray_for(self, rim):
        """The tray, above the channels only as wide as it has to be, so that the lid has as much room there as it can have."""
        cuts, (left, right) = [], self.ends
        if rim <= self.top - 1:
            cuts = [block(x0, x1, -FAR, FAR, rim, FAR) for x0, x1 in ((-FAR, left + self.sizes.across), (right - self.sizes.across, FAR))]
        return without(self.whole_tray, cuts)


def _below_end(p, top, result):
    """The parameters with a split that is not above the upper end of the unit."""
    highest = math.floor(top / p.shell.layer + 1e-6) * p.shell.layer
    if p.shell.full_height or p.split <= highest + 1e-6:
        return p
    result.warnings.append(f"Split height cannot be {p.split:g} mm; {highest:.2f} mm is the most, as the board and batteries end there.")
    return replace(p, split=highest)


def _least_split(top):
    return min(LEAST_BASE, top / 2)


def _splits(p, top):
    """Heights of the base's rim to try, the best one first."""
    wanted = [p.split] if p.split else [round((top - out) / p.shell.layer) * p.shell.layer for out in (STANDS_OUT, *LESS)]
    return list(dict.fromkeys(max(split, _least_split(top)) for split in wanted))


def _in_rectangle(p, stack, split, result):
    """(parameters of the shell, Walls for the channels) for a hollow that is as small as possible, or as wanted."""
    room, shell = _with_hinge(p, Rect(*stack.ends, -p.below, stack.behind), stack, split, result)
    whole, shell = enclosure.sized(room, shell, p.length_total, p.width_total)
    spare = whole.y1 - room.y1
    result.inside = whole.grown(front=spare, back=-spare)  # in front, as the back wall keeps the batteries in the tray
    return shell, [Wall.of(side, result.inside) for side in ("Left", "Right")]


def _base_and_lid(p, shell, stack, splits, result):
    """Build them and the tray with the first of these heights at which the lid can turn past the unit, or else the last.

    Returns (hardware for the lid, whether it touches the unit)."""
    least, known = _least_split(stack.top), len(result.warnings)
    limit = (least, ", to guide the board and batteries") if p.split and p.split < least - 1e-6 else None
    while True:
        for_lid = base_and_lid(result.room, shell, splits[0], stack.top + unit.ABOVE, p, result, limit=limit)
        rim = result.shell.split_height
        result.tray = finished(stack.tray_for(rim), "tray")
        _keep_down(p, stack, result)
        touches = _touches_lid(stack, result.tray, rim, result)
        splits = splits[1:]
        if not touches or not splits:
            return for_lid, touches
        # Each try takes a second, so first see whether this lid would touch the unit if that stood lower.
        while len(splits) > 1 and _touches_lid(stack, stack.tray_for(splits[0]), splits[0], result):
            splits = splits[1:]
        del result.warnings[known:]  # of this try


# --------------------------------------------------------------------------
# In an outline
# --------------------------------------------------------------------------


def way_up(drawing, name):
    """The direction on the board that is up in the case.  name: of the SIDES there, or empty to choose"""
    board = rect_around(drawing.board)
    if not drawing.plan:
        return SIDES[name or ("Right" if board.wide > board.high + 1e-6 else "Back")]
    normal = drawing.plan.Rotation.multVec(UP)
    found = next((side for side, way in SIDES.items() if way.dot(normal) > 1 - 1e-6), None)
    need(found, "The outline must be perpendicular to two sides of the board, too. Turn one of the two sketches.")
    if name:
        need(abs(SIDES[name].dot(normal)) > 0.5, f"Upper end cannot be {name} with this outline, which the board's {found.lower()} side is above or below.")
    return SIDES[name or found]


def hollow_around(drawing, name, rounding):
    """The Outline of the hollow in the case's frame, or None without one that is perpendicular to the board."""
    if not drawing.plan:
        return None
    return Outline(turned(drawing.outline, _seen_from_above(drawing, way_up(drawing, name))), rounding=rounding)


def _standing(up):
    """How the case is turned in the drawing's frame."""
    return App.Rotation(UP.cross(up), UP, up, "ZXY")


def _seen_from_above(drawing, up):
    """The Placement of the outline in the case's frame, where it is at the level of the floor."""
    place = App.Placement(V(), _standing(up)).inverse() * drawing.plan
    place.Base.z = 0
    return place


def _band(p, sizes, plate):
    """(front, back) of the channels"""
    c = sizes.clear + sizes.thick_rib
    return plate - c, plate + p.floor + c


def barred_ends(drawing):
    """Those of the SIDES that cannot be at the top with this outline."""
    if not drawing.plan:
        return []
    normal = drawing.plan.Rotation.multVec(UP)
    return [side for side, way in SIDES.items() if abs(way.dot(normal)) < 0.5]


def _between_walls(p, stack, hollow, result):
    """Walls for the channels, where an outline leaves room for the edges of the tray; or an error if the unit is not inside it."""
    sizes, plate, tray_ends = stack.sizes, stack.plate, stack.ends
    band = _band(p, sizes, plate)
    board, *others = [rect_around(solid) for solid in result.contents.Solids]
    cells = result.layout.inside.around(p.cells.side)
    corners = [result.turn.multVec(V(x, y)).x for x in (cells.x0, cells.x1) for y in (cells.y0, cells.y1)]
    needed = [board, *(r.around(sizes.clear) for r in others), Rect(*tray_ends, *band), Rect(min(corners), max(corners), plate, stack.behind)]
    if any(Part.Face(r.wire()).cut(hollow.face).Area > 0.01 for r in needed):
        _refuse(hollow, needed, stack)
    strip = Part.Face(Rect(hollow.bounds.x0 - 1, hollow.bounds.x1 + 1, *band).wire())
    edge = [q.x for e in hollow.face.OuterWire.common(strip).Edges for q in e.discretize(30)]
    middle = sum(tray_ends) / 2
    left, right = [x for x in edge if x < middle], [x for x in edge if x > middle]
    between = Rect(max(left), min(right), *band)
    walls = [Wall.of(side, between) for side in ("Left", "Right")]
    walls[0].sag, walls[1].sag = max(left) - min(left), max(right) - min(right)
    return walls


def _refuse(hollow, needed, stack):
    """Tell how the board could be moved so that these Rects are inside, or how much room they need."""
    whole = Rect(min(r.x0 for r in needed), max(r.x1 for r in needed), min(r.y0 for r in needed), max(r.y1 for r in needed))
    found, text = nearest_place(hollow, whole, whole.centre), "The board, tray and batteries do not fit where the board stands in the outline. "
    if not found:
        size = f"{round_up(whole.wide, 10):.1f} mm along the board and {round_up(whole.high, 10):.1f} mm across it"
        other = Rect(0, stack.top + 2 * stack.sizes.across, 0, whole.high)  # if another side of the board is up
        turn = ""
        if nearest_place(hollow, other, other.centre):
            sides = "back or front" if stack.up.x else "left or right"
            turn = f" There may be room if the outline's sketch faces the {sides} side of the board instead."
        raise CaseError(f"{text}They need up to {size}, so make the outline larger.{turn}")
    ways = (found[1] - whole.centre.x, "right", "left"), (found[2] - whole.centre.y, "back", "front")
    moves = " and ".join(f"{abs(by):.1f} mm to the {one if by > 0 else other}" for by, one, other in ways if abs(by) > 0.05)
    raise CaseError(f"{text}Move the board {moves}, as seen with the board in front of the batteries, or move the outline the other way.")


def _with_hinge(p, room, stack, split, result):
    """(the Rect of the hollow, parameters of the shell) with room for the lid to turn past what stands out of the base."""
    shell = p.shell
    if not shell.hinged:
        return room, shell
    angle = enclosure.hinge_angle(room, shell)
    shell = replace(shell, hinge_angle=angle)
    sideways, least = angle % 180 == 0, enclosure.least_beside(shell)
    room = room.at_least(high=least) if sideways else room.at_least(wide=least)
    axis, before = tray_place.hinge_axis(shell), p.below - max((f.beneath for f in result.fixings), default=0.0)

    def grown(split):
        above = stack.top - split - shell.gasket
        near, far = (need + 0.2 for need in hinges.rooms_to_turn(axis, room.wide if sideways else room.high, above))
        if sideways:  # equal on both sides, as the channels are
            more = max(0.0, near - stack.sizes.across, far - stack.sizes.across)
            return room.grown(left=more, right=more)
        front, back = (far, near) if angle == 90 else (near, far)
        return room.grown(front=max(0.0, front - before), back=max(0.0, back - stack.spare))

    growth = lambda found: found.wide + found.high - room.wide - room.high
    found = grown(split)
    larger = growth(found)
    if larger > WORTH_A_NOTE:
        low, high = round(split / shell.layer), math.ceil(stack.top / shell.layer)
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if growth(grown(middle * shell.layer)) > WORTH_A_NOTE else (low, middle)
        text = f"The case is {larger:.1f} mm larger, so that the lid can turn past what stands out of the base."
        text += f" With a split height of {high * shell.layer:.1f} mm or more it hardly is."
        if larger > min(room.wide, room.high):
            text += " A lid without a hinge needs no such room."
        result.warnings.append(Note(LARGER, text))
    return found, shell


def _channel(p, sizes, wall, plate, result):
    """On a side wall, for the edge of the tray, whose lower side is this far from the board's.  It leaves openings free."""
    c, rim = sizes.clear, result.shell.split_height
    y0, y1 = plate - c, plate + p.floor + c
    start = wall.corner.y
    ends = [y - start for y in _band(p, sizes, plate)]
    rib, taken = _upright_rib(p, wall, ends, sizes.rib, result)
    x = sorted((wall.corner.x, wall.point(0, sizes.rib + 1, 0).x))
    slot = x_prism([(y0, -1), (y1, -1), (y1, rim - FLARE), (y1 + FLARE + 1, rim + 1), (y0 - FLARE - 1, rim + 1), (y0, rim - FLARE)], *x)
    ridges = list(_grips(p, wall, (y0 - start, y1 - start), rim, taken)) if p.squeeze else []
    return fused(Part.makeCompound([part.cut(slot) for part in rib]), ridges)


def _upright_rib(p, wall, ends, face, result):
    """(solids of a rib from the floor to the rim, [(from, to) height where it leaves an opening free])

    ends: along the wall; face: how far inward it reaches"""
    c, rim = p.shell.clearance, result.shell.split_height
    result.ribs.append(Spot(wall, sum(ends) / 2, ends[1] - ends[0]))
    taken = []
    for q in p.blocked:
        start, end = sorted((point - wall.corner).dot(wall.along) for point in (q.outer, q.inner))
        if q.out.dot(wall.out) > 0.3 and start < ends[1] and end > ends[0]:
            low, high = sorted((q.outer.z, q.inner.z))
            taken.append((low - c, high + c))
    taken.sort()
    parts, low = [], -0.2  # from there up
    for a, b in [*taken, (rim, rim)]:
        slope, high = 0.0 if low < 0 else face - wall.root, min(a, rim)  # above an opening it starts at the wall
        if high > low + slope + 1:
            parts.append(wall.prism([(wall.root, low), (face, low + slope), (face, high), (wall.root, high)], *ends))
        low = max(low, b)
    if wall.sag:  # only as far as the wall, and nothing beyond a bend of it
        space = filled(result.room, 0.2, -1, rim + 1)
        front = wall.prism([(face - 0.1, 0), (face, 0), (face, rim), (face - 0.1, rim)], *ends)
        parts = [solid for part in parts for solid in part.common(space).Solids if solid.common(front).Volume > 1e-3]
    return parts, taken


def _behind_batteries(p, behind, result):
    """Ribs on the back wall that keep the batteries in the tray, where it is far from them.  behind: y of where they end"""
    lay, r = result.layout, result.inside
    cells = [[result.turn.multVec(V(x, y)) for x in (lay.inside.x0, lay.inside.x1)] for y in lay.ys]
    ends = [[q.x for q in cell] for cell in cells]
    if abs(ends[0][0] - ends[0][1]) < 1:
        places = [a for a, _b in ends]  # they stand
    else:
        places = [ends[0][0] + (ends[0][1] - ends[0][0]) * share for share in (0.25, 0.75)]
    hollow = result.shape.face if result.shape else Part.Face(r.wire())
    far = [x for x in places if Part.makeLine(V(x, behind), V(x, r.y1 + 1)).common(hollow).Length > LOOSE_BEHIND]
    if far and any((a.z + b.z) / 2 > result.shell.split_height for a, b in cells):
        result.warnings.append(
            "The ribs behind the batteries end at the base's rim, and most of a battery is above that, so it can leave the tray in the closed case. "
            f"A higher split height helps, or {'a back wall that is closer' if result.shape else 'a hinge at the back'}."
        )
    for x in far:
        wall = Wall("Back", SIDES["Back"], r.wide, V(r.x0, behind), V(1, 0, 0), sag=r.y1 - behind)
        yield from _upright_rib(p, wall, (x - r.x0 - RIB / 2, x - r.x0 + RIB / 2), 0.0, result)[0]


def _grips(p, wall, ends, rim, taken):
    """Friction ridges near the lower and upper end of a channel."""
    tip, (away, long) = p.shell.clearance + p.squeeze, GRIPS
    lead = unit.LEAD * tip + FLARE
    long = min(long, rim / 2 - away - lead)
    places = [(away, away + long), (rim - lead - long, rim - lead)]
    for low, high in places:
        if all(b < low or a > high + lead for a, b in taken):
            yield wall.prism(unit.squeezing(INTO_WALL, tip, low, high), *ends)  # also where the channel is filled up to a wall that is farther away


def _keep_down(p, stack, result):
    """Pads in the lid above the tray's upper edge, unless the lid itself is there."""
    if not unit.lid_has_pads(p, result, stack.top):
        return
    (wide, more), (left, right) = PAD, stack.ends
    middles = (left + (right - left) * share for share in (0.3, 0.7))
    y0, y1 = stack.plate - more, stack.plate + p.floor + more
    pads = [block(x - wide / 2, x + wide / 2, y0, y1, stack.top + unit.ABOVE, result.shell.total_height + 0.2) for x in middles]
    result.lid = finished(result.lid.fuse(pads), "lid")


def _touches_lid(stack, made, rim, result):
    """Whether the lid meets the unit as it turns open, if the base ended at this height.  made: the tray for that"""
    if not result.shell.hinged or stack.top <= rim:
        return False
    higher = rim - result.shell.split_height
    still = Part.makeCompound([made, result.spacers, result.contents]).common(block(-FAR, FAR, -FAR, FAR, result.lid.BoundBox.ZMin + higher - 3, FAR))
    return touches_as_it_opens(result, result.lid, turned(still, App.Placement(UP * -higher, App.Rotation())), (3, 8, 15, 25, 40, 60))


def _note_holding(p, top, splits, touches, result):
    """splits: those that were tried, first the one that would be best"""
    rim = result.shell.split_height
    out = top - rim
    if out < HARD_TO_HOLD:
        if p.shell.full_height or not any(abs(rim - split) < 1e-6 for split in splits):
            better = "another closure"
        else:
            better = "a lower split height" if p.split else "another hinge side or a larger outline"
        result.warnings.append(
            f"The board and batteries {f'stand out only {out:.1f} mm from' if out > 0.05 else 'do not stand out from'} the base, so they are hard to pull out; "
            f"{better} helps."
        )
    if touches:
        result.warnings.append("The lid touches the board or the batteries as it opens; a higher split, a larger case or another hinge side helps.")
    if result.shape and any(_meets_unit(post.column(0, FAR), result) for post in result.posts if post.intrudes):
        result.warnings.append("The posts for the screws of the lid are in the way of the board and batteries. Use screws outside the case, or a larger outline.")
    if any(_in_the_way(q, p, result) for q in p.blocked):
        result.warnings.append("An opening or its plug reaches into where the board and batteries slide in. Move it, or make the case larger.")


def _in_the_way(blocked, p, result):
    """Whether something at an opening is where the unit slides in."""
    if blocked.deep <= p.shell.side + 0.05:
        return False
    return _meets_unit(blocked.solid(0.0).common(result.inside.block(0, FAR)), result)


def _meets_unit(solid, result):
    """Whether it is above any part of the unit, or beside it."""
    swept = [result.tray, result.contents, result.spacers]
    boxes = [s.BoundBox for shape in swept for s in shape.Solids if s.BoundBox.ZMin < FAR]
    return any(solid.common(block(b.XMin, b.XMax, b.YMin, b.YMax, 0, FAR)).Volume > 0.05 for b in boxes)
