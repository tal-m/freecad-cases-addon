# SPDX-License-Identifier: MIT
"""The wall that openings are made in, with what is asked for and what has come of it so far.

Everything is worked out in the frame of the sketch, turned so that z = 0 is the outside of the
wall and z grows into the case.
"""

from dataclasses import dataclass, field

import FreeCAD as App
import Part

from ..basics.screws import fastener
from ..basics.solids import DOWN, UP, V, is_upright, lifted, need, turned
from . import antenna_jig, antenna_tuning, grill, holders
from .walls import find_wall, outside, solid_between, thinnest

OPEN, BEVELLED, WINDOW, SKIN, GRILL, PLUG = STYLES = ["Open", "Bevelled", "Window", "Thin skin", "Grill", "Slot with a soft plug"]
CUT, POSTS, HOLD, LOOPS, RELIEF, ANTENNA = CIRCLES = [
    "Openings", "Mounting posts", "Posts and a hold-down bracket", "Loops for wires", "Strain relief for a cable", "Antenna jig",
]
SCREWED, SNAPPED = JIG_HOLDS = ["Screws from outside", "Snaps, put in from inside"]
FOLLOW, ACROSS, UPWARD = WAYS = ["From circle to circle", "Sideways", "Up and down"]
SHORTEST = 1.0  # posts, unless another height is set
POST = "A mounting post"
HALF_TURN = App.Placement(V(), App.Rotation(V(1, 0, 0), 180))


@dataclass
class Params:
    style: str = OPEN
    circles: str = CUT  # what they become
    bevel: float = 0.0
    pane: float = 1.0
    ledge: float = 2.0
    skin: float = 0.0
    pattern: str = grill.HEXAGONS
    gap: float = 3.0
    bar: float = 0.0  # between the gaps, zero for the usual width
    slit: bool = False  # in a plug
    play: float = 0.15  # around a plug, and in it around what goes through
    height: float = 0.0  # of the posts, zero for the least that holds the screws, together with the wall
    longest: float = 0.0  # that posts may be, the wall is thicker below higher ones; zero for no limit
    held: float = 3.0  # thickness of what the bracket holds down
    wire: float = 0.0  # diameter of a wire or cable, zero for that of its circle
    way: str = FOLLOW  # of the wires
    coil: antenna_jig.Coil = field(default_factory=antenna_jig.Coil)
    antenna: antenna_tuning.Antenna = None  # what the coil is wound for; None for the coil as it is
    board: Part.Shape = None  # that the antenna is connected to
    lead: float = 0.0  # straight wire inside, zero for the shortest to the board
    turn: float = 0.0  # of the antenna's flange, in degrees, to the left as seen from outside
    inserts: bool = True
    screw: float = 0.0  # diameter, zero for the smallest that holds
    insert_hole: float = 0.0
    insert_length: float = 0.0
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15

    @property
    def posts(self):
        return self.circles in (POSTS, HOLD)


@dataclass
class Result:
    shape: Part.Shape = None
    hardware: str = ""
    warnings: list = field(default_factory=list)
    chosen: dict = field(default_factory=dict)  # {field of the Params, or of an Antenna: size} for those that are zero there
    coil: str = ""  # about the antenna's
    axis: list = field(default_factory=list)  # of that, from its start to its end
    added: Part.Shape = None  # posts and frames
    wall: float = 0.0  # its thickness
    spots: list = field(default_factory=list)  # (index of a wire, placement, low corner, high corner) of what it became, small ones first
    top: float = None  # height of the posts in those frames
    bracket: Part.Shape = None  # a part to screw on, or a plug, where it goes
    seal: Part.Shape = None  # a soft one below that
    bed: V = field(default_factory=lambda: V(DOWN))  # the direction of the side that it is printed on


def is_circle(wire):
    return len(wire.Edges) == 1 and wire.Edges[0].Curve.TypeId == "Part::GeomCircle"


class Site:
    """All shapes in it but the part itself are in the wall's frame.  The builders of styles, posts, holders and jigs add to it."""

    def __init__(self, shape, wires, frame, up, p, others):
        self.shape, self.up, self.p, self.result = shape, up, p, Result()
        self.inward = frame * HALF_TURN
        local = [self.local(wire) for wire in wires]
        self.holes = [w.Edges[0].Curve for w in local if p.circles != CUT and is_circle(w)]
        self.faces = [Part.makeFace([w], "Part::FaceMakerSimple") for w in local if not (p.circles != CUT and is_circle(w))]
        for i, a in enumerate(self.faces):
            for b in self.faces[:i]:
                need(a.common(b).Area < 1e-4, "Shapes in the sketch overlap or are inside one another. Use a separate sketch for each.")
        spots = self.faces + [Part.Face(Part.Wire(circle.toShape())) for circle in self.holes]
        need(spots, "The sketch needs at least one closed shape.")
        start, self.wall = find_wall(self.local(shape), spots)
        self.wires = local
        self.inward = self.inward * lifted(start)  # if it was on the inside of the wall
        self.body = self.local(shape)
        self.board = self.local(p.board) if p.board else None
        self.others = [(name, self.local(other)) for name, other in others]
        self.rising = self.inward.Rotation.inverted().multVec(up)
        self.upright = is_upright(self.rising)  # a side wall, where the upper edge of a pocket needs a slope
        self.slope = self.rising if self.upright else None
        self.thinnest = thinnest(self.upright, p.nozzle, p.layer)
        self.adds, self.cuts, self.panes, self.paths, self.screws, self.coils = [], [], [], [], [], []
        self.free = []  # (what it is, solid) of what nothing else may be in the way of
        self.thick = self.wall  # of the wall where the posts stand
        self.length = p.height  # of the posts from there on
        self.posts = None  # the builder of those, if there are any
        self.gaps = self.faces  # what else must be free in front and behind
        self.margins = {}  # {(x, y) of a circle: how far what it became reaches}
        self.stand = holders.Wall(self.wall, self.upright, p.nozzle, p.layer)

    def local(self, shape):
        shape = shape.copy()
        shape.Placement = self.inward.inverse() * shape.Placement
        return shape

    def back(self, shape):
        shape.Placement = self.inward * shape.Placement
        return shape

    def warn(self, text):
        if text not in self.result.warnings:
            self.result.warnings.append(text)

    @property
    def level(self):
        """The direction along the wall that is level when printed, or the sketch's X."""
        return V(self.rising.x, self.rising.y).normalize().cross(UP) if self.upright else V(1, 0)

    @property
    def levelled(self):
        """The placement of a frame whose X is level when printed, and whose Y goes up along a side wall."""
        return App.Placement(V(), App.Rotation(self.level, UP.cross(self.level), UP, "ZXY"))

    def flat(self, shape):
        """The BoundBox in that frame."""
        return turned(shape, self.levelled.inverse()).BoundBox

    def pocket(self, face, start, end, wider=0.0):
        """From this deep in the wall to its inside, with a slope if its upper edge needs one, and
        kept from breaking through a wall beside it."""
        tool = solid_between(face, start, end, wider, wider + (end - start if self.upright else 0))
        return tool.common(self.local(outside(self.shape, self.up, 0.9 * start)))

    def fastener(self, d):
        p, found = self.p, self.result.chosen
        f = fastener(d, p.inserts, p.insert_hole, p.insert_length, p.nozzle)
        found.setdefault("screw", set()).add(d)
        if p.inserts:
            found.setdefault("insert_hole", set()).add(2 * f.radius)
            found.setdefault("insert_length", set()).add(f.length)
        return f

    def loose(self, shape, flat, f=None, length=0):
        """A part of its own.  flat: direction of its flat side, in the wall's frame; f, length: of its two screws, if it has any"""
        self.result.bed = self.inward.Rotation.multVec(flat)
        placement, still = self.inward * shape.Placement, shape.copy()
        still.Placement = App.Placement()
        self.result.bracket = turned(still, placement)
        if f:
            self.screws += [(f"M{f.d:g} x {length:g} mm", "", f.insert)] * 2
