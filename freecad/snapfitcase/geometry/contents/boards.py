# SPDX-License-Identifier: MIT
"""The parameters of a case from a sketch: what is drawn, a circuit board, and the screws in it."""

import copy
import math
from dataclasses import dataclass, field

import FreeCAD as App
import Part

from ..basics.outline import Outline, rect_around
from ..basics.screws import (
    BEYOND, GRIP, LENGTHS, SHELF, around_insert, chosen_insert, clearance_radius, corner_radius, hexagon, holds, nut_size, nut_slot, smallest_holding,
    socket_head,
)
from ..basics.solids import UP, V, need, placeholder, prism, round_down, round_up, thin_wall, z_prism
from ..closures.shell import Params, Result
from .batteries import BatteryParams

UNIT = "From the board into the tray"
POSTS = "From the tray into the case"
THROUGH = "From below the case into the tray"
NUT_BELOW = "From the tray, nut under the board"
ROUTES = [UNIT, POSTS, THROUGH, NUT_BELOW]
IN_ONE = (UNIT, NUT_BELOW)  # those that join board and tray to one unit
ROOF = 1.2  # least plastic between the board and a nut or screw head in a post below it
STACKED, UPRIGHT, ONE_LID, TWO_LIDS, ALONE, LYING = LAYOUTS = [
    "Stacked", "Stacked, upright", "Side by side, one lid", "Side by side, separate battery lid", "No batteries", "Batteries on the bottom"
]
SIDES = {"Left": V(-1, 0, 0), "Right": V(1, 0, 0), "Front": V(0, -1, 0), "Back": V(0, 1, 0)}


@dataclass
class Hole:
    name: str
    x: float
    y: float
    diameter: float

    def __str__(self):
        return f"({self.x:.1f}, {self.y:.1f})"


@dataclass
class Drawing:
    """What a case is built around, in the XY plane: an outline, a board, or a board inside an outline.  Or nothing, around batteries.

    An outline that is perpendicular to the board is in a plane of its own."""

    outline: Part.Wire = None  # of the hollow; None for one that follows from the contents
    board: Part.Wire = None  # its edge, with the free space beside it
    holes: list = field(default_factory=list)  # in the board
    outline_edges: list = field(default_factory=list)  # [(name, edge)], for names and the lines to refer to
    board_edges: list = field(default_factory=list)
    plan: App.Placement = None  # where the outline's plane is, if it is perpendicular to the board

    @property
    def shape(self):
        """The wire that the case follows."""
        return self.outline or self.board

    @property
    def edges(self):
        return self.outline_edges if self.outline else self.board_edges

    @property
    def middle(self):
        """Which the places of batteries are measured from."""
        shape = self.board if self.plan else self.shape
        return rect_around(shape).centre if shape else V()


@dataclass
class BoardParams:
    cells: BatteryParams
    shell: Params  # base and lid; the heights are filled in by build()
    thickness: float = 1.6  # of the board
    below: float = 8.0  # from the board to the floor
    above: float = 13.0  # from the board to the tray; without a board, the free height below a tray or lid
    floor: float = 1.2  # of the tray
    least_tray: bool = False  # it is only around the batteries and screws, instead of filling the case
    route: str = UNIT  # of the board's screws
    nuts: bool = False  # instead of heat-set inserts
    holder: float = 0.0  # diameter of screws that hold the unit in the case; zero for something else
    squeeze: float = None  # if only ribs hold it: by how much they press on each side, zero for a loose fit; None for snaps or screws
    insert_hole: float = 0.0  # zero for the usual ones for the screw
    insert_length: float = 0.0
    screw: float = 0.0  # diameter, zero for the smallest that holds
    screw_length: float = 0.0  # zero to choose one
    spacer: float = 0.0  # outside diameter, zero to choose one
    split: float = 0.0  # height of the base's rim above the floor, zero to choose one
    length_total: float = 0.0  # smallest outside dimensions, without hinges and the like
    width_total: float = 0.0
    height_total: float = 0.0  # of the case, or of the board's half if the battery lid is separate
    rotation: int = None  # of the tray, in degrees; None to choose rotation and position
    x: float = 0.0  # the tray's centre from the board's, if the rotation is given
    y: float = 0.0
    layout: str = STACKED
    up: str = ""  # which of the board's SIDES is at the top if it stands upright; empty to choose one
    # Side by side
    battery_side: str = ""  # of the board, one of SIDES; empty to choose one
    toward: bool = None  # whether the batteries point at the board; None to choose

    battery_shell: Params = None  # base and lid of the batteries' half, if they have a lid of their own

    # With only batteries
    curved: bool = False  # the sides curve over the batteries to hold them

    # Without batteries
    on_lid: bool = False  # the board is fixed to the lid instead of the base

    blocked: tuple = ()  # Blocked places at the walls, where the openings are

    @property
    def beside(self):
        """Whether the batteries are beside the board instead of above it."""
        return self.layout in (ONE_LID, TWO_LIDS)

    @property
    def trayless(self):
        """Whether there is no battery tray."""
        return self.layout not in (STACKED, UPRIGHT)

    @property
    def foot(self):
        """What the posts of the board stand on."""
        return "lid" if self.layout == ALONE and self.on_lid else "bottom"

    @property
    def in_one(self):
        """Whether board and tray are one unit, instead of being screwed to the base together."""
        return self.route in IN_ONE

    @property
    def ribs_only(self):
        """Whether the unit has neither snaps nor screws, so that the lid has to keep it down."""
        return self.in_one and self.squeeze is not None

    @property
    def under(self):
        """Height of the tray's underside above the floor."""
        return self.below + self.thickness + self.above


@dataclass
class BoardResult(Result):
    tray: Part.Shape = None
    spacers: Part.Shape = None
    contents: Part.Shape = None  # board, screws, batteries and contacts, to look at
    contacts: str = ""
    size: tuple = ()  # of the walls, without what stands out for the closure
    whole: tuple = ()  # with all that stands out
    below: float = 0.0  # from the board to the floor
    stand: object = None  # Placement of the case in the drawing's frame
    upper_end: str = ""  # the one of the board's SIDES that is at the top then
    unit: object = None  # if that stands upright: the BoardResult of board and tray, as they would lie
    battery_lid: Part.Shape = field(default_factory=placeholder)  # and how it moves, as for the lid
    battery_lid_motion: object = field(default_factory=App.Placement)
    battery_lid_angle: float = 0.0
    battery_box: Result = None  # the battery case that was joined to the board's, in its own frame
    battery_side: str = ""
    toward: bool = False
    rotation: int = 0
    offset: tuple = (0.0, 0.0)
    raised: float = 0.0  # by how much the batteries are, to make room for nuts or inserts
    shape: object = None  # Outline of the hollow, if that is given, or follows a board that is not a rectangle
    sides: list = ()  # [(name, edge)] of the wire that the case follows
    inside: object = None  # Rect around the hollow, or of the part under the main lid
    outer: object = None  # Rect of the walls, without hinges, covers and the like
    fixings: list = field(default_factory=list)
    levels: object = None
    fingers: list = field(default_factory=list)  # Spots
    grips: list = field(default_factory=list)  # Spots of ridges that squeeze the tray
    ribs: list = field(default_factory=list)  # Spots
    holders: list = field(default_factory=list)
    turn: object = field(default_factory=App.Placement)  # from the batteries' frame
    layout: object = None
    cells: BatteryParams = None  # as used
    faces: dict = field(default_factory=dict)  # {name: (placement, [(line's name, geometry)])}

    @property
    def room(self):
        """The hollow: an Outline or a Rect."""
        return self.shape or self.inside

    @property
    def depth(self):
        """Of the hollow, from the hinge to the wall opposite."""
        room = self.room.bounds if isinstance(self.room, Outline) else self.room
        return room.high if abs(self.lid_motion.Rotation.multVec(UP).x) > 0.7 else room.wide

    @property
    def main(self):
        """The Rect that the walls around the main lid are one side wall from; the hollow itself unless something is in the walls."""
        return self.skin.bounds


class Wall:
    """Coordinates along an inside wall: along it, inward from it, and up."""

    def __init__(self, side, out, length, corner, along, sag=0.0):
        """side: one of SIDES, or the one it is nearest to; sag: how far a curved wall falls back behind its line"""
        self.side, self.out, self.length, self.corner, self.along, self.sag = side, out, length, corner, along, sag

    @classmethod
    def of(cls, side, inside):
        """That of a Rect."""
        out = SIDES[side]
        corner = V(inside.x1 if out.x > 0 else inside.x0, inside.y1 if out.y > 0 else inside.y0)
        return cls(side, out, inside.high if out.x else inside.wide, corner, V(0, 1, 0) if out.x else V(1, 0, 0))

    @property
    def root(self):
        """How far inward, so less than zero, something must start to merge with the wall."""
        return -0.2 - self.sag

    def point(self, s, inward, z):
        return self.corner + self.along * s - self.out * inward + UP * z

    def prism(self, profile, s0, s1):
        """From (inward, z) points."""
        return prism([self.point(s0, o, z) for o, z in profile], self.along * (s1 - s0))

    @property
    def inward(self):
        """The direction away from it, in degrees."""
        return math.degrees(math.atan2(-self.out.y, -self.out.x))

    def spot(self, hole):
        """(position along the wall, distance from it)"""
        d = V(hole.x, hole.y) - self.corner
        return d.dot(self.along), abs(d.dot(self.out))


# --------------------------------------------------------------------------
# Screws
# --------------------------------------------------------------------------

HEAD, NUT, INSERT = "screw head", "nut", "insert"


class _Screw:
    """An upright screw that holds the tray, and what the tray has for it: a head, nut or insert.

    Heights are from the tray's underside, but those called ..._at are from the floor of the case."""

    def __init__(self, hole, d, p):
        n = p.shell.nozzle
        self.hole, self.d = hole, d
        # None for what this kind of screw does not have
        self.least = None  # where it must end at least, in a nut or insert
        self.tip = self.reach = None  # where it ends, and how high what is in the tray reaches, for one from below
        self.blind = self.nut_at = self.post_low = None  # in a post: the lowest for its hole, the top of its nut, and where the post starts
        self.head, self.head_height = socket_head(d)
        self.bore = clearance_radius(d, p.shell.clearance)
        self.seat = max(p.floor, 1.2, 3 * p.shell.layer)  # floor below the head, nut or insert
        flats, self.nut = nut_size(d)
        self.nut_radius = corner_radius(flats)
        self.nut_across = flats / 2 + p.shell.nut_clearance
        self.nut_pocket = corner_radius(2 * self.nut_across)
        self.wall = 2 * n

    def _use_insert(self, p):
        self.insert_hole, self.insert_length = chosen_insert(self.d, p.insert_hole, p.insert_length)
        self.around_insert = around_insert(self.insert_hole, p.shell.nozzle)  # radius of a post
        self.part = "heat-set insert", f"M{self.d:g} x {self.insert_length:g} mm"

    def _use_nut(self):
        self.part = "nut", f"M{self.d:g}"

    def _in_tray(self, held):
        """What is in the tray: pocket and boss radius, collar height, top, and where the screw must end at least."""
        self.held = held
        if held == HEAD:
            self.across, self.pocket = self.head / 2, self.head / 2 + 0.2
            self.boss, self.collar = self.pocket + self.wall, self.seat
            self.top = self.reach = self.seat + self.head_height
        elif held == NUT:
            self.across, self.pocket = self.nut_across, self.nut_pocket
            self.boss = self.pocket + self.wall
            self.top = self.collar = self.seat + self.nut + 0.2
            self.least = self.seat + self.nut + 0.5
        else:
            self.across = self.pocket = self.insert_hole / 2
            self.boss = self.around_insert
            self.top = self.collar = self.seat + self.insert_length
            self.least = self.seat + GRIP * self.insert_length
        self.room = self.pocket + self.wall  # radius that has to stay clear of the batteries

    def _choose_length(self, wanted, shortest, longest=math.inf):
        self.shortest = shortest
        common = [v for v in LENGTHS if shortest - 1e-6 <= v <= longest + 1e-6]
        self.length = wanted or (common[0] if common else math.ceil(shortest) if longest == math.inf else round_up(shortest))
        self.odd = not wanted and not common  # no such screw to buy

    def hexagon(self, radius, z0, z1, inside):
        """A nut or its pocket; a flat side, not a corner, faces the nearest wall."""
        x, y = self.hole.x, self.hole.y
        beside = min(x - inside.x0, inside.x1 - x) < min(y - inside.y0, inside.y1 - y)
        return hexagon(x, y, radius, z0, z1, math.pi / 6 if beside else 0.0)

    @property
    def widest(self):
        """Radius of what is around it between the bottom and the tray: a spacer, or the head below the board."""
        return max(self.outer, 0.0 if self.down else self.head / 2)

    def drawn(self):
        """The screw, to look at."""
        up = UP * (-1 if self.down else 1)
        seat = V(self.hole.x, self.hole.y, self.head_at)
        return Part.makeCylinder(self.d / 2, self.length, seat, up).fuse(Part.makeCylinder(self.head / 2, self.head_height, seat, up * -1))


class Fixing(_Screw):
    """The screw at a mounting hole of the board."""

    def __init__(self, hole, p):
        d = p.screw or smallest_holding(hole.diameter)
        need(d, f"The mounting hole at {hole} is {hole.diameter:.2f} mm wide; the smallest screw is M2.")
        need(d <= hole.diameter + 1e-6, f"M{d:g} screws do not go through the mounting hole at {hole}, which is {hole.diameter:.2f} mm wide.")
        self.loose = not holds(d, hole.diameter)
        super().__init__(hole, d, p)
        self.down = p.route in (POSTS, NUT_BELOW)
        if p.nuts or p.route == NUT_BELOW:
            self._use_nut()
        else:
            self._use_insert(p)
        self._in_tray(HEAD if self.down else NUT if p.nuts else INSERT)
        self.inner = d / 2 + 0.2  # of the spacer
        thinnest = 2 * self.inner + self.wall
        self.outer = max(p.spacer or max(self.head, 2 * self.inner + 2 * thin_wall(p.shell.nozzle)), thinnest) / 2
        if p.trayless:  # no spacer, but the head is on the board
            self.outer = self.head / 2
        self.post = 0.0  # radius of the post in the base
        self.beneath = 0.0  # what sticks out below the board
        self.longest = math.inf
        {UNIT: self._from_board, POSTS: self._into_post, THROUGH: self._from_below, NUT_BELOW: self._through_board}[p.route](p)
        self.tip_at = self.head_at + self.length * (-1 if self.down else 1)
        if not self.down:
            self.tip = self.tip_at - p.under
            self.reach = self.tip + 0.2

    def _from_board(self, p):
        self.head_at, self.beneath = p.below, self.head_height
        self._choose_length(p.screw_length, p.under - p.below + self.least)

    def _through_board(self, p):
        """Down from the tray, into a nut below the board."""
        self.head_at = p.under + self.seat
        shortest = self.head_at - p.below + self.nut + 0.5
        self._choose_length(p.screw_length, shortest, max(shortest, self.head_at - 0.3))
        self.beneath = max(self.nut, self.length - self.head_at + p.below)

    def _from_below(self, p):
        """Its head is sunk into the bottom as deep as the length of the screw asks for."""
        lowest = p.shell.bed + self.head_height + 0.2
        highest = p.below - ROOF
        need(lowest <= highest + 1e-6, f"Board to bottom must be at least {round_up(lowest + ROOF):.1f} mm for the M{self.d:g} screw heads in the bottom.")
        self.post = self.head / 2 + 0.2 + self.wall
        ideal = p.under + self.least
        self._choose_length(p.screw_length, ideal - highest)
        self.head_at = max(lowest, min(highest, ideal - self.length))

    def _into_post(self, p):
        """It ends in an insert in the top of the post, or in a nut that slides into the post from the side."""
        self.head_at = p.below + p.thickness if p.trayless else p.under + self.seat
        self.blind = p.shell.bed + max(0.8, 2 * p.shell.layer)  # the hole must not go lower
        if p.nuts:
            self.post = self.nut_pocket + self.wall
            slot = nut_slot(self.d)
            lowest, highest = max(self.blind + 0.5, slot - self.nut - 0.5), p.below - ROOF - self.nut - 0.5
            missing = lowest - highest
        else:
            self.post = self.around_insert
            lowest, highest = self.blind + 0.5, p.below - GRIP * self.insert_length
            missing = max(lowest - highest, self.blind + self.insert_length + BEYOND - p.below)
        need(missing <= 1e-6, f"Board to {p.foot} must be at least {round_up(p.below + missing):.1f} mm for the {self.part[0].split()[-1]}s below the board.")
        self.longest = self.head_at - lowest
        self._choose_length(p.screw_length, self.head_at - highest, self.longest)
        need(self.length <= self.longest + 1e-6, f"The board's screws can be at most {round_down(self.longest):.1f} mm long for this case.")
        if p.nuts:
            self.nut_at = min(self.head_at - self.length + self.nut + 0.5, p.below - ROOF)
        # The post needs nothing below this
        self.post_low = (self.nut_at - slot if p.nuts else p.below - self.insert_length - BEYOND) - SHELF


class Holder(_Screw):
    """A screw beside the board that holds the tray in the case, in a post at the wall."""

    down = True

    def __init__(self, p):
        super().__init__(None, p.holder, p)
        need(self.d >= 2, "The smallest holding screw is M2.")
        self._use_insert(p)
        self._in_tray(HEAD)
        self.off = self.pocket + 0.1  # of its axis from the wall
        self.half = self.outer = self.around_insert  # of the post's width
        self._choose_length(0, self.seat + GRIP * self.insert_length)
        self.deep = max(self.insert_length + BEYOND, self.length - self.seat + 0.5)
        self.head_at = p.under + self.seat

    def at(self, spot):
        placed = copy.copy(self)
        placed.spot = spot
        point = spot.wall.point(spot.middle, self.off, 0)
        placed.hole = Hole(f"{spot.wall.side}Holder", point.x, point.y, self.d)
        return placed


@dataclass
class Blocked:
    """Where an opening, or the plug in it, leaves no room at a wall: a box between two corners."""

    outer: V  # corner at the outside of the wall
    inner: V  # the opposite one, inside the case if something is there
    out: V  # of the wall

    @property
    def deep(self):
        """From the outside of the wall."""
        return (self.outer - self.inner).dot(self.out)

    def overlaps(self, low, high):
        """Whether it is between these heights."""
        z = sorted((self.outer.z, self.inner.z))
        return z[0] < high and z[1] > low

    def along(self, wall, low, high, reach=None):
        """[(start, end)] along a Wall if it is there between these heights, or [].  reach: how far away it may be, if that matters"""
        there = self.out.dot(wall.out) > 0.7 and self.overlaps(low, high)
        if not there or reach is not None and abs((self.outer - wall.corner).dot(wall.out)) > reach:
            return []
        return [tuple(sorted((q - wall.corner).dot(wall.along) for q in (self.outer, self.inner)))]

    def grid(self):
        """Points all over it, seen from above."""
        level = UP.cross(self.out)
        long = (self.inner - self.outer).dot(level)
        return [self.outer + level * (long * i / 24) - self.out * (self.deep * k / 4) for i in range(25) for k in range(5)]

    def solid(self, more):
        """With this much around it, and also outside."""
        level = UP.cross(self.out)
        s = sorted(q.dot(level) for q in (self.outer, self.inner))
        o = [self.inner.dot(self.out) - more, self.outer.dot(self.out) + 1]
        z = sorted((self.outer.z, self.inner.z))
        corners = [level * a + self.out * b for a, b in ((s[0] - more, o[0]), (s[1] + more, o[0]), (s[1] + more, o[1]), (s[0] - more, o[1]))]
        return z_prism([(q.x, q.y) for q in corners], z[0] - more, z[1] + more)


@dataclass
class Spot:
    """A place for something at an inside wall."""

    wall: Wall
    middle: float  # along the wall
    width: float
