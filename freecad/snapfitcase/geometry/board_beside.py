# SPDX-License-Identifier: MIT
"""A case with the batteries beside the circuit board.

The board is screwed onto posts in the base.  With one lid, the batteries are in a bay on the same
floor, and bars on the lid keep them there.  With separate lids, a complete battery case stands
next to the board's case, and a web joins the bases.  Wires go through the wall in between.

The batteries have their own frame, in which their wires leave at the left.  They run along the
board, with their front to it, or toward it, with their left end to it.

In a given outline the batteries go where there is room for them on that side of the board.
"""

import math
from dataclasses import dataclass, replace

import numpy as np

import FreeCAD as App
import Part

from . import battery_case, battery_inside, enclosure
from .batteries import OPEN
from .battery_layout import Layout
from .battery_plan import levels as battery_levels
from .board_parts import (
    BESIDE_BOARD, base_and_lid, beneath_note, contents, edge_notes, hardware, length_notes, post, post_holes, space_for_posts,
)
from .board_shape import filled, room_around
from .boards import ONE_LID, POSTS, SIDES, Fixing
from .outline import Rect, Sampled, rect_around
from .solids import UP, V, CaseError, block, finished, need_split, round_up, turned

ORDER = ("Right", "Left", "Back", "Front")  # among equally small cases
NEARLY = 6.0  # do away with a smaller difference in width
STEP = 0.5  # of the search in a given outline, or more in a large one
SLACK = 0.05  # there between the batteries' space and the walls


@dataclass
class Spot:
    """A place for the batteries.  `along` and `across` are directions as seen from the board."""

    side: str  # of the board
    toward: bool

    @property
    def rotation(self):
        out = SIDES[self.side]
        facing = 180 if self.toward else 270  # what looks at the board, in the batteries' frame
        return round(math.degrees(math.atan2(-out.y, -out.x)) - facing) % 360

    def turn(self, x=0.0, y=0.0):
        return App.Placement(V(x, y), App.Rotation(UP, self.rotation))

    def beyond(self, rect, batteries, gap, z=0.0):
        """Placement for a Rect in the batteries' frame, this far beyond another and in the middle of it."""
        out, own = SIDES[self.side], batteries.turned(self.turn())
        x, y = (rect.x0 + rect.x1 - own.x0 - own.x1) / 2, (rect.y0 + rect.y1 - own.y0 - own.y1) / 2
        if out.x:
            x = rect.x1 + gap - own.x0 if out.x > 0 else rect.x0 - gap - own.x1
        else:
            y = rect.y1 + gap - own.y0 if out.y > 0 else rect.y0 - gap - own.y1
        placement = self.turn(x, y)
        placement.Base.z = z
        return placement

    def width(self, rect):
        """Of a Rect, along the wall between batteries and board."""
        return rect.high if SIDES[self.side].x else rect.wide

    def widened(self, rect, wanted):
        """At least this wide, with the same middle."""
        more = max(0.0, wanted - self.width(rect)) / 2
        return rect.grown(front=more, back=more) if SIDES[self.side].x else rect.grown(more, more)

    def stretched(self, rect, by):
        """Away from the batteries, or toward them if negative."""
        out = SIDES[self.side] if by > 0 else SIDES[self.side] * -1
        by = abs(by)
        return rect.grown(by * (out.x > 0), by * (out.x < 0), by * (out.y > 0), by * (out.y < 0))


def fits_beside_lid(shell):
    """Whether this closure leaves the side free where the lid for the batteries is."""
    return not (shell.clips or shell.cover or shell.sideways)


def build(drawing, p, result):
    n, shell = p.shell.nozzle, p.shell
    cells = replace(
        p.cells, side=shell.side, bottom=shell.bottom, floor=shell.bottom, top=shell.top, gasket=0.0, tab_length=0.0, wire_hole=0.0,
        nozzle=n, layer=shell.layer, clearance=shell.clearance, engagement=shell.engagement, tab_width=shell.tab_width,
        tab_spacing=shell.tab_spacing, slots=shell.slots or shell.slots_inside, pins=shell.pins,
        corner=shell.corner, lip=shell.lip, lip_width=shell.lip_width,
        curved_tabs=shell.curved_tabs, open_slots=shell.open_slots, latch_screw_length=shell.screw_length,
        nut_clearance=shell.nut_clearance,
    )
    p = replace(p, route=POSTS, holder=0.0, cells=replace(cells, closure=OPEN, side=max(1.2, 3 * n)) if p.layout == ONE_LID else cells)
    result.fixings = [Fixing(hole, p) for hole in drawing.holes]
    layout = _InOutline if drawing.outline else _OneLid if p.layout == ONE_LID else _TwoLids
    spots = [Spot(side, toward) for toward in (False, True) for side in ORDER if p.battery_side in ("", side) and p.toward in (None, toward)]
    made = _smallest(layout, p, drawing, spots, result.fixings)
    spot = made.spot
    result.battery_side, result.toward, result.rotation = spot.side, spot.toward, spot.rotation
    needs = made.build(result)
    result.turn, result.layout, result.cells = made.turn, made.lay, made.cells

    middle, own = drawing.middle, result.turn.Base
    result.offset = own.x - middle.x, own.y - middle.y
    result.contacts = battery_case.contacts(p.cells, made.lay)
    result.contents = contents(p, drawing.board, battery_inside.contents(made.cells, made.lay), result.fixings, result)
    result.hardware = hardware(result.fixings, *needs)
    notes = [*length_notes(p, result.fixings), beneath_note(p, result.fixings), *edge_notes(p, drawing.board, result.fixings, made.compartment)]
    result.warnings += [note for note in notes if note]
    return p


def _smallest(layout, p, drawing, spots, fixings):
    """The first of the smallest of a layout, and in a given outline the one with the batteries closest to the board."""
    made, boxes, problem = [], {}, None
    for spot in spots:
        try:
            made.append(layout(p, spot, drawing, fixings, boxes))
        except CaseError as exc:
            problem = exc
    if not made:
        raise problem
    return min(made, key=lambda q: (round(q.whole.wide * q.whole.high, 1), q.apart))


class _Beside:
    """What both layouts have in common."""

    apart = 0.0  # how far the batteries are from the board, if that varies

    def __init__(self, p, spot, drawing, fixings):
        self.p, self.spot, self.drawing, self.fixings, self.shell = p, spot, drawing, fixings, p.shell
        self.board = self.room = rect_around(drawing.board).around(p.shell.clearance + BESIDE_BOARD)

    def _leave_free(self, *more):
        """Tell the posts of the lid what is inside, besides the board."""
        p = self.p
        self.shell = replace(self.shell, contents=[*(self.shell.contents or [self.room]), *more], least_size=(p.length_total, p.width_total))

    def _outside(self, hollow):
        """Of the walls around this, without what stands out for the closure."""
        return enclosure.outside(hollow, self.shell)

    def _with_posts(self, base, result, adds=(), cuts=(), passage=None):
        """The base with the posts, which must not reach into the bay of the batteries, or stand in the wires' way."""
        cuts = [*cuts, passage] if passage else cuts
        carries = lambda side, bracket: side != self.spot.side or (
            self._wall_beside(bracket) and not (passage and bracket.common(passage).Volume > 0.01)
        )
        p = self.p
        limits = space_for_posts(self.compartment, p.shell, result.shell.parting, min(p.shell.side, p.cells.side) / 3)
        posts = [post(p, f, self.compartment, carries).common(limits) for f in result.fixings]
        holes = [cut for f in result.fixings for cut in post_holes(p, f, self.compartment)]
        return finished(base.fuse([*adds, *posts]).cut([*cuts, *holes]), "base")

    def _wall_beside(self, bracket):
        """Whether the wall toward the batteries is there for all of a bracket."""
        return True

    def _passage(self, far, aside=0.0, open_top=None):
        """The way for the wires to the board, from the trench at the left end.  It ends in a point, or is open at the top.

        far: how long it is; aside: how much it slants along the wall"""
        lay = self.lay
        half, low = lay.duct / 2 * math.hypot(1, aside / far), 0.4
        x, far = self._trench, far + lay.duct
        aside *= far / (far - lay.duct)
        if open_top:
            across = [(-half, open_top - self.depth), (half, open_top - self.depth), (half, open_top + 1), (-half, open_top + 1)]
        else:
            high = low + 2 * lay.duct
            across = [(-half, low), (half, low), (half, high), (0, high + lay.duct / 2), (-half, high)]
        if self.spot.toward:
            points, along = [V(lay.x0 + 0.01, s, z) for s, z in across], V(-far, aside, 0)
        else:
            points, along = [V(x + s, lay.y0 + 0.01, z) for s, z in across], V(aside, -far, 0)
        solid = Part.Face(Part.makePolygon(points + points[:1])).extrude(along)
        return turned(solid, self.turn)

    @property
    def _trench(self):
        """x of the middle of the trench."""
        return -(self.lay.back + self.lay.backing + self.lay.duct / 2)

    def _past_posts(self, far, result):
        """How much a passage must slant, so that no post is in front of it; None if that is too much."""
        lay = self.lay
        steps = [sign * k / 4 for k in range(int(4 * far) + 1) for sign in (1, -1)]  # up to 45 degrees
        for aside in steps:
            ends = []
            for more in (0.0, 1.0, 2.0, 3.0):
                along = aside * (1 + more / far)
                ends.append(V(lay.x0 - far - more, along) if self.spot.toward else V(self._trench + along, lay.y0 - far - more))
            ends = [self.turn.multVec(q) for q in ends]
            r = self.compartment.grown(*(-lay.duct,) * 4)
            inside = r.x0 <= ends[-1].x <= r.x1 and r.y0 <= ends[-1].y <= r.y1
            if inside and all(math.hypot(f.hole.x - q.x, f.hole.y - q.y) > f.post + lay.duct / 2 for f in result.fixings for q in ends):
                return aside
        return None

    def _behind_posts(self, fixings):
        """How much further from the batteries' wall the posts must be for a wire to pass behind them."""
        out, r = SIDES[self.spot.side], self.compartment
        wall = max(V(x, y).dot(out) for x in (r.x0, r.x1) for y in (r.y0, r.y1))
        nearest = max(V(f.hole.x, f.hole.y).dot(out) + f.post for f in fixings)
        return max(0.0, self.lay.duct + 0.1 - (wall - nearest))

    def _around_posts(self, far, result):
        """How much a passage slants to miss the posts.  If it cannot, there is now room for the wires behind them."""
        aside = self._past_posts(far, result)
        if aside is None:
            self.board = self.spot.stretched(self.board, -self._behind_posts(result.fixings))
            self._arrange()
        return aside or 0.0

    @property
    def depth(self):
        """Of an open passage: room for two wires, one above the other."""
        return 2 * self.lay.duct + 0.5

    @property
    def passage_top(self):
        """Of a closed passage, with some plastic above it."""
        return 0.4 + 2.5 * self.lay.duct + 0.8 if self.lay.channels else 0.0


# --------------------------------------------------------------------------
# One lid
# --------------------------------------------------------------------------


class _OneLid(_Beside):
    def __init__(self, p, spot, drawing, fixings, _boxes):
        super().__init__(p, spot, drawing, fixings)
        self.cells, self.warnings = p.cells, []
        self.lay = Layout(self.cells, self.warnings)
        self._arrange()

    def _arrange(self):
        self.shell = replace(self.shell, contents=None)
        p, spot = self.p, self.spot
        wall, own = self.cells.side, self.lay.inside
        board = spot.widened(self.board, spot.width(own.turned(spot.turn())))
        least = self._around(board)
        self.shell = enclosure.pinned(least, self.shell)
        least = self._outside(least)
        full = least.at_least(p.length_total, p.width_total)
        more = full.wide - least.wide, full.high - least.high
        along, across = more if SIDES[spot.side].x else more[::-1]
        board = spot.stretched(spot.widened(board, spot.width(board) + across), along)
        self.compartment, self.hollow = board, self._around(board)
        self.turn = spot.beyond(board, own, wall)
        self._leave_free(own.around(wall).turned(self.turn))

    def _leave_free(self, *more):
        super()._leave_free(*more)
        self.whole = self._outside(self.hollow)

    def _around(self, board):
        """The hollow for this room for the board."""
        own = self.lay.inside.turned(self.spot.beyond(board, self.lay.inside, self.cells.side))
        return Rect(min(board.x0, own.x0), max(board.x1, own.x1), min(board.y0, own.y0), max(board.y1, own.y1))

    def build(self, result):
        p, cells, lay = self.p, self.cells, self.lay
        top = battery_levels(cells, lay).split  # of the walls around the batteries
        # The wires leave over the edge of the wall, which posts may be higher than.
        aside = self._around_posts(cells.side, result) if lay.channels and p.below > top - self.depth else 0.0
        passage = self._passage(cells.side, aside, top) if lay.channels else None
        if passage:
            self._leave_free(rect_around(passage))
        self._set_room(result)
        split = p.split or max(top, p.below + p.thickness)
        if split < top - 1e-6:
            result.warnings.append(f"Split height cannot be {split:g} mm; {round_up(top):.2f} mm is the least with these parameters.")
            split = top
        needs = [base_and_lid(self.hollow, self.shell, split, max(lay.ceiling, p.under), p, result)]
        result.warnings += self.warnings
        if cells.parallel and cells.count > 1:
            result.warnings.append(battery_case.PARALLEL)

        solid, marks = battery_inside.build(cells, lay, top)
        walls = self._walls(top)
        cuts = [turned(mark, self.turn) for mark in marks]
        self.bay = walls.BoundBox
        result.base = self._with_posts(result.base, result, [turned(solid, self.turn), walls], cuts, passage)
        bars = self._bars(result.shell)
        if bars and (result.shell.sideways or result.shell.lidless):
            result.warnings.append("With this closure nothing on the lid keeps the batteries down.")
        elif bars:
            result.lid = finished(result.lid.fuse(bars), "lid")
        return needs

    def _set_room(self, result):
        result.inside = self.hollow

    def _wall_beside(self, bracket):
        box, sideways = bracket.BoundBox, SIDES[self.spot.side].x
        ends = (box.YMin, box.YMax, self.bay.YMin, self.bay.YMax) if sideways else (box.XMin, box.XMax, self.bay.XMin, self.bay.XMax)
        return ends[2] <= ends[0] and ends[1] <= ends[3] and box.ZMax <= self.bay.ZMax + 1e-6

    def _walls(self, top):
        """Around the batteries, where the case has none."""
        own, low = self.lay.inside.turned(self.turn), self.p.shell.bed / 2
        # They merge with the case's own walls.
        return filled(self._bay(own), 0, low, top).common(filled(self.hollow, 0.2, low, top)).cut(filled(own, 0, 0, top + 1))

    def _bay(self, own):
        """The batteries' Rect with the walls; a narrow gap beside it is filled."""
        wall = self.cells.side
        gap = (self.spot.width(self.hollow) - self.spot.width(own)) / 2
        beside = gap + 0.2 if gap < NEARLY / 2 else wall
        sides, high = (wall, wall), (beside, beside)
        return own.grown(*(sides + high if SIDES[self.spot.side].x else high + sides))

    def _bars(self, shell):
        """On the lid, across the batteries, to keep them down; they print standing up."""
        cells, lay = self.cells, self.lay
        low, high = lay.ceiling, shell.total_height
        if high - low < 0.5:
            return []
        half = max(3 * cells.nozzle, (high - low) / 8) / 2
        reach = cells.diameter / 2 - 1
        return [
            turned(block(x - half, x + half, lay.ys[0] - reach, lay.ys[-1] + reach, low, high + shell.top / 2), self.turn)
            for x in (-cells.length / 4, cells.length / 4)
        ]


class _InOutline(_OneLid):
    """The same inside a given outline."""

    def _arrange(self):
        self.hollow = self.compartment = room_around(self.drawing, self.p, 0.0)
        self.turn = self._place()
        self.whole = self._outside(self.hollow)

    def _place(self):
        """Where the batteries are closest to the board."""
        spot, wall, box = self.spot, self.cells.side, self.hollow.bounds
        own, out, edge = self.lay.inside.turned(spot.turn()), SIDES[spot.side], Sampled(self.hollow.face)
        step = max(STEP, max(box.wide, box.high) / 160)
        spots = np.stack([a.ravel() for a in np.meshgrid(np.arange(box.x0, box.x1, step), np.arange(box.y0, box.y1, step), indexing="ij")], axis=1)
        half = np.array((own.wide, own.high)) / 2
        board = self.board.centre
        # Beyond the board on its side, and clear of the posts, with the wires that may come out between
        ahead = (spots - (board.x, board.y)) @ (out.x, out.y) - abs(half @ (out.x, out.y)) - abs(self.board.wide * out.x + self.board.high * out.y) / 2
        good = ahead >= wall - 1e-6
        for f in self.fixings:
            beside = np.maximum(0, np.abs(spots - (f.hole.x, f.hole.y)) - half)
            good &= np.hypot(*beside.T) >= wall + f.post + self.lay.duct
        spots = spots[good]
        spots = spots[edge.encloses(spots)] if len(spots) else spots
        spots = spots[edge.clear_of(spots, 0.0, own.around(SLACK))] if len(spots) else spots
        if not len(spots):
            raise CaseError("There is no room for the batteries beside the board inside the outline.")
        far = np.round(np.hypot(*(spots - (board.x, board.y)).T), 3)
        best = int(np.argmin(far))
        self.apart = float(far[best])
        x, y = spots[best].tolist()
        return spot.turn(x - own.centre.x, y - own.centre.y)

    def _leave_free(self, *more):
        """Posts for the lid stay outside a given outline."""

    def _around_posts(self, far, result):
        return 0.0  # they are clear of the batteries

    def _set_room(self, result):
        result.shape, result.inside = self.hollow, self.hollow.bounds

    def _bay(self, own):
        return own.around(self.cells.side)


# --------------------------------------------------------------------------
# Separate lids
# --------------------------------------------------------------------------


class _TwoLids(_Beside):
    def __init__(self, p, spot, drawing, fixings, boxes):
        """boxes: {toward: battery case} for those that were built already"""
        super().__init__(p, spot, drawing, fixings)
        # The main lid has its hinge on a wall beside the batteries' side; there are two of those.
        out = SIDES[spot.side]
        angles = (90.0, 270.0) if out.x else (180.0, 0.0)
        clear = math.degrees(math.atan2(out.y, out.x))
        self.shell = shell = replace(p.shell, hinge_angle=angles[p.shell.hinge_side % 2], clear_side=clear)
        # Hinges are on a side that is not next to the other half.
        self.cells = replace(p.cells, edge="Back" if spot.toward else "Left end", bare="Bottom")
        if spot.toward not in boxes:
            boxes[spot.toward] = battery_case.build(self.cells)
        self.box = boxes[spot.toward]
        # A snap lid has a skirt outside the wall, which bends outward.
        self.gap = 2 * shell.clearance + 0.2 if not shell.snaps else shell.clearance + 3 * shell.nozzle + shell.engagement + 0.3
        self._arrange()

    def _arrange(self):
        self.shell = replace(self.shell, contents=[self.room], least_size=(0.0, 0.0))
        p, spot = self.p, self.spot
        self.extent = self._extent()
        length, across = (p.length_total, p.width_total) if SIDES[spot.side].x else (p.width_total, p.length_total)
        ring = self._as_wide(self.board, across)
        wanted, own = spot.width(self._outside(ring)), spot.width(self.extent.turned(spot.turn()))
        ring = self._as_wide(ring, own)  # also so that the wires come out inside it
        self.wider = wanted if own < wanted - 1e-6 and wanted < own + NEARLY else 0.0  # for the battery case
        whole = self._whole(ring)
        ring = spot.stretched(ring, max(0.0, length - (whole.wide if SIDES[spot.side].x else whole.high)))
        self.compartment = self.hollow = ring
        self._leave_free()
        self.whole, self.lay = self._whole(ring), self.box.layout
        self.turn = spot.beyond(self._outside(ring), self.extent, self.gap)
        self._find_outer()

    def _leave_free(self, *more):
        super()._leave_free(*more)
        self.shell = replace(self.shell, least_size=(0.0, 0.0))  # that of the whole case includes the batteries

    def _as_wide(self, ring, outside):
        """The ring, wide enough for this width of the walls around it.  In a wider one posts may take less space outside."""
        for _ in range(4):
            missing = outside - self.spot.width(self._outside(ring))
            if missing < 1e-6:
                break
            ring = self.spot.widened(ring, self.spot.width(ring) + missing)
        return ring

    def _find_outer(self):
        """The walls: those of the board's half, but on the batteries' side that of theirs."""
        ring, out = self.hollow, SIDES[self.spot.side]
        self.whole = self._whole(ring)
        self.outer = self._outside(ring)
        for edge, on in (("x0", out.x < 0), ("x1", out.x > 0), ("y0", out.y < 0), ("y1", out.y > 0)):
            if on:
                setattr(self.outer, edge, getattr(self.whole, edge))

    def _extent(self):
        """Of the battery case, in its own frame."""
        box = self.box.base.BoundBox
        box.add(self.box.lid.BoundBox)
        return Rect(box.XMin, box.XMax, box.YMin, box.YMax)

    def _whole(self, ring):
        """Both halves, without what stands out from the board's."""
        a = self._outside(ring)
        b = self.extent.turned(self.spot.beyond(a, self.extent, self.gap))
        return Rect(min(a.x0, b.x0), max(a.x1, b.x1), min(a.y0, b.y0), max(a.y1, b.y1))

    def build(self, result):
        p = self.p
        if self.wider:
            # Both sizes, or it might become narrower and longer
            long, wide = self.box.size[:2]
            sizes = (long, self.wider) if self.spot.toward else (self.wider, wide)
            self.cells = replace(self.cells, length_total=sizes[0], width_total=sizes[1])
            self.box = battery_case.build(self.cells)
            self._arrange()
        aside = self._around_posts(self._distance(), result) if self.lay.channels else 0.0
        passage = self._passage(self._distance(), aside) if self.lay.channels else None
        if passage:
            self._leave_free(rect_around(passage))
            self._find_outer()
        result.inside = self.hollow
        top = self.box.rim

        def web_top(made):
            """The halves are joined up to the battery's rim, but not where a snap lid's skirt is."""
            return min(top, made.shell.split_height, made.lid.BoundBox.ZMin - 0.5 if made.shell.snaps else top)

        def build(room, shell):
            made = enclosure.build(room, shell)
            need_split(max(self.passage_top, 2.0) - web_top(made), shell.split_height, "the wires below the lid")
            return made

        needs = [base_and_lid(self.hollow, self.shell, p.split or max(top, p.below + p.thickness), p.under, p, result, build)]
        web = web_top(result)
        roof = max(result.shell.roof, self.box.lid.BoundBox.ZMax)
        result.outer, result.size = self.outer, (self.whole.wide, self.whole.high, roof - p.shell.bed)
        self._note_gaskets(result)

        result.base = self._with_posts(result.base, result, [turned(self.box.base, self.turn), self._web(web)], passage=passage)
        result.battery_box, result.battery_lid = self.box, turned(self.box.lid, self.turn)
        result.battery_lid_motion, result.battery_lid_angle = self.turn * self.box.lid_motion, self.box.lid_angle
        result.warnings += self.box.warnings
        if self.box.hardware:
            needs.append(self.box.hardware)
        return needs

    def _note_gaskets(self, result):
        if self.p.shell.gasket > 0:
            result.warnings.append("The gasket is only for the board's lid; the battery lid has none.")

    def _distance(self):
        """From the batteries' hollow to that for the board."""
        out, own = SIDES[self.spot.side], self.lay.inside.turned(self.turn)
        r = self.hollow
        if out.x:
            return (own.x0 - r.x1 if out.x > 0 else r.x0 - own.x1)
        return (own.y0 - r.y1 if out.y > 0 else r.y0 - own.y1)

    def _web(self, top):
        """The solid between the halves, where both have a flat wall."""
        side, out = self.p.shell.side, SIDES[self.spot.side]
        a, b = self.hollow, self.lay.inside.turned(self.turn)
        r = Rect(max(a.x0, b.x0), min(a.x1, b.x1), max(a.y0, b.y0), min(a.y1, b.y1))
        deep = self.gap + side  # half of each wall
        if out.x:
            r.x0, r.x1 = (a.x1 + side / 2, a.x1 + side / 2 + deep) if out.x > 0 else (a.x0 - side / 2 - deep, a.x0 - side / 2)
        else:
            r.y0, r.y1 = (a.y1 + side / 2, a.y1 + side / 2 + deep) if out.y > 0 else (a.y0 - side / 2 - deep, a.y0 - side / 2)
        return block(r.x0, r.x1, r.y0, r.y1, self.p.shell.bed, top)
