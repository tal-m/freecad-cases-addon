# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, posts to screw things to, and what holds wires and cables.

Everything is worked out in the frame of the sketch, turned so that z = 0 is the outside of the
wall and z grows into the case.
"""

import math
from collections import Counter
from dataclasses import dataclass, field, replace

import FreeCAD as App
import Part

from . import antenna, antenna_snap, coils, holders, plug
from .screws import counted, holds, smallest_holding
from .solids import FAR, UP, V, CaseError, block, cylinder, lifted, need, prism, round_up, shifted, turned, without

OPEN, BEVELLED, WINDOW, SKIN, GRILL, PLUG = STYLES = ["Open", "Bevelled", "Window", "Thin skin", "Grill", "Slot with a soft plug"]
HEXAGONS, GRID, BARS = PATTERNS = ["Hexagons", "Grid", "Bars"]
CUT, POSTS, HOLD, LOOPS, RELIEF, ANTENNA = CIRCLES = [
    "Openings", "Mounting posts", "Posts and a hold-down bracket", "Loops for wires", "Strain relief for a cable", "Antenna jig",
]
SCREWED, SNAPPED = JIG_HOLDS = ["Screws from outside", "Snaps, put in from inside"]
FOLLOW, ACROSS, UPWARD = WAYS = ["From circle to circle", "Sideways", "Up and down"]
EPS = 0.01
SHORTEST = 1.0  # posts, unless another height is set
NEAR = 2.0  # how far behind and in front of an opening to look for obstacles
STANDING = {CUT: "A window frame", POSTS: "A post or window frame", HOLD: "A post", LOOPS: "A loop", RELIEF: "The strain relief", ANTENNA: "What holds the antenna jig"}
POST = "A mounting post"
USUAL_LEAD = 5.0  # straight wire of an antenna inside a case without a board
HALF_TURN = App.Placement(V(), App.Rotation(V(1, 0, 0), 180))


@dataclass
class Params:
    style: str = OPEN
    circles: str = CUT  # what they become
    bevel: float = 0.0
    pane: float = 1.0
    ledge: float = 2.0
    skin: float = 0.0
    pattern: str = HEXAGONS
    gap: float = 3.0
    bar: float = 0.0  # between the gaps, zero for the usual width
    slit: bool = False  # in a plug
    play: float = 0.15  # around a plug, and in it around what goes through
    height: float = 0.0  # of the posts, zero for the least that holds the screws, together with the wall
    longest: float = 0.0  # that posts may be, the wall is thicker below higher ones; zero for no limit
    held: float = 3.0  # thickness of what the bracket holds down
    wire: float = 0.0  # diameter of a wire or cable, zero for that of its circle
    way: str = FOLLOW  # of the wires
    coil: antenna.Coil = field(default_factory=antenna.Coil)
    antenna: coils.Antenna = None  # what the coil is wound for; None for the coil as it is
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

    @property
    def stands(self):
        """Height of the posts."""
        return max(self.height, self.held) if self.circles == HOLD else self.height


@dataclass
class Result:
    shape: Part.Shape = None
    hardware: str = ""
    warnings: list = field(default_factory=list)
    coil: str = ""  # about the antenna's
    axis: list = field(default_factory=list)  # of that, from its start to its end
    added: Part.Shape = None  # posts and frames
    wall: float = 0.0  # its thickness
    spots: list = field(default_factory=list)  # (index of a wire, placement, low corner, high corner) of what it became, small ones first
    top: float = None  # height of the posts in those frames
    bracket: Part.Shape = None  # a part to screw on, or a plug, where it goes
    seal: Part.Shape = None  # a soft one below that
    bed: V = field(default_factory=lambda: V(0, 0, -1))  # the direction of the side that it is printed on


def is_circle(wire):
    return len(wire.Edges) == 1 and wire.Edges[0].Curve.TypeId == "Part::GeomCircle"


def build(shape, wires, frame, up, p, others=()):
    """Cut openings for closed wires, all in the part's frame.

    frame: the sketch's placement, with z out of the case; up: the part's direction when printed;
    others: (name, shape) of the parts around it"""
    return Cutter(shape, wires, frame, up, p, others).run()


class Cutter:
    """Does the work of build().  All shapes but the first and the last are in the wall's frame."""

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
        start, self.wall = _find_wall(self.local(shape), spots)
        self.wires = local
        self.inward = self.inward * App.Placement(V(0, 0, start), App.Rotation())  # if it was on the inside of the wall
        self.body = self.local(shape)
        self.board = self.local(p.board) if p.board else None
        self.others = [(name, self.local(other)) for name, other in others]
        self.rising = self.inward.Rotation.inverted().multVec(up)
        self.upright = abs(self.rising.z) < 0.5  # a side wall, where the upper edge of a pocket needs a slope
        # The least that may be left of a wall, or in front of a pane
        self.thinnest = max(2 * p.nozzle, 0.8) if self.upright else max(3 * p.layer, 0.6)
        self.adds, self.cuts, self.panes, self.paths, self.screws, self.coils = [], [], [], [], [], []
        self.coil = None  # of an antenna
        self.free = []  # (what it is, solid) of what nothing else may be in the way of
        self.thick = self.wall  # of the wall where the posts stand
        self.length = p.stands  # of the posts from there on
        self.slim = False  # posts, as the wall holds most of the screws
        self.gaps = self.faces  # what else must be free in front and behind
        self.margins = {}  # {(x, y) of a circle: how far what it became reaches}
        self.stand = holders.Wall(self.wall, self.root(), self.upright, p.nozzle, p.layer)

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

    def rooms(self):
        """[(outer corner, inner corner, way out)] of the boxes that openings in a side wall need for themselves, in the part's frame."""
        if not self.upright:
            return []
        p, there = self.p, self.inward * self.levelled
        shapes = [self.flat(wire) for wire in self.wires]
        if p.style == PLUG and self.faces:
            rim = self.flat(self.body).YMax
            boxes = [plug.room(self.flat(face), rim, self.wall, p.nozzle, p.layer) for face in self.faces]
            shapes = [self.flat(circle.toShape()) for circle in self.holes]
        else:
            boxes = []
        if p.circles == ANTENNA and len(self.holes) == 1:  # as large as its flange
            coil, f, frame = self.antenna_parts()
            flange = self.snap(coil, f).footprint(0, 1) if coil.snaps else antenna.footprint(coil, f, 0, 1)
            shapes = [self.flat(face) for face in self.faces] + [self.flat(turned(flange, frame))]
        if p.circles in (HOLD, RELIEF) and shapes:  # with something between them
            for other in shapes[1:]:
                shapes[0].add(other)
            shapes = shapes[:1]
        more = 1.0 + {WINDOW: p.ledge + p.pane + 1, BEVELLED: self.wall}.get(p.style, 0) + (0 if p.circles == CUT or not self.holes else 4)
        boxes += [(V(box.XMin - more, box.YMin - more, 0), V(box.XMax + more, box.YMax + more, 0)) for box in shapes]
        out = there.Rotation.multVec(UP * -1)
        return [(there.multVec(a), there.multVec(b), out) for a, b in boxes]

    def run(self):
        p, result = self.p, self.result
        opening = {OPEN: self.open, BEVELLED: self.bevelled, SKIN: self.skin, WINDOW: self.window, GRILL: self.grill, PLUG: self.plug}[p.style]
        if p.style == PLUG:
            need(p.circles not in (HOLD, RELIEF), "A plug cannot share its sketch with a bracket or a strain relief. Use a separate sketch for each.")
            need(len(self.faces) == 1, "A soft plug needs exactly one slot in the sketch. Use a separate sketch for each.")
        behind = self.thicken() if self.holes and p.posts else []
        for i, face in enumerate(self.faces):
            opening(face, self.thick if i in behind else self.wall)
        if self.holes:
            {POSTS: self.posts, HOLD: self.hold, LOOPS: self.loops, RELIEF: self.relief, ANTENNA: self.antenna}[p.circles]()
        self.look_around()
        result.wall, result.top = self.wall, self.thick + self.length if p.posts else None
        result.spots = [self.spot(i, wire) for i, wire in sorted(enumerate(self.wires), key=lambda q: q[1].BoundBox.DiagonalLength)]
        result.hardware = ", ".join(self.hardware())
        shape = self.shape
        if self.adds:
            result.added = self.back(Part.makeCompound(self.adds))
            shape = shape.fuse([self.back(a) for a in self.adds])
        shape = without(shape, [self.back(c) for c in self.cuts])
        need(shape.isValid() and shape.Solids, "These openings could not be cut. Move them away from edges a little.")
        if len(shape.Solids) > 1:
            pieces = sorted(shape.Solids, key=lambda solid: solid.Volume)[:-1]
            loose = p.posts and result.added and any(_touch(piece, result.added) for piece in pieces)
            need(not loose, "The way for the pane cuts a mounting post off. Use a smaller ledge or window, or higher posts.")
            self.warn("An opening cuts this part into several pieces.")
        result.shape = shape
        return result

    # The styles

    def open(self, face, wall):
        self.cuts.append(_solid(face, -EPS, wall + EPS))

    def bevelled(self, face, wall):
        p = self.p
        most = wall - max(p.nozzle, 2 * p.layer)
        need(most > 0, "The wall is too thin for a bevel.")
        bevel = min(p.bevel or self.beside_screws(face, most), most)
        if p.bevel > most + 1e-6:
            self.warn(f"The bevel is limited to {most:.2f} mm by the wall.")
        self.cuts += [_solid(face, -EPS, bevel, bevel + EPS, 0), _solid(face, bevel - EPS, wall + EPS)]

    def skin(self, face, wall):
        p = self.p
        skin = p.skin or (p.nozzle if self.upright else 2 * p.layer)
        need(skin < wall - 1e-6, f"The wall is only {wall:.2f} mm thick, so a skin of {skin:.2f} mm changes nothing.")
        self.cuts.append(self.pocket(face, skin, wall + EPS))

    def grill(self, face, wall):
        p = self.p
        need(p.gap > 0, "The gaps of a grill must be more than zero.")
        bar = p.bar or max(1.2, 3 * p.nozzle)
        if bar < 2 * p.nozzle - 1e-6:
            self.warn(f"Bars of {bar:g} mm are weak; {2 * p.nozzle:g} mm or more would be better.")
        # Bars in a side wall stand upright, to print well, and elsewhere they run the short way.
        box = face.BoundBox
        up = V(self.rising.x, self.rising.y) if self.upright else V(0, 1) if box.XLength >= box.YLength else V(1, 0)
        turn = App.Placement(V(), App.Rotation(V(0, 1), up))
        self.cuts += [_solid(hole, -EPS, wall + EPS) for hole in _grill(face, turn, p.pattern, p.gap, bar)]

    def window(self, face, wall):
        p, lip = self.p, self.thinnest
        need(p.pane > 0 and p.ledge > 0, "The pane and its ledge must be more than zero.")
        deep, around = lip + p.pane, p.ledge + p.clearance
        if deep > wall + 0.01:  # a frame inside, on a slope of 45 degrees
            out = around + (p.pane if self.upright else 0.0) + max(1.2, 3 * p.nozzle)
            low = max(0.1, wall - 0.2)
            self.adds.append(_solid(face, low, deep, out + deep - low, out))
        else:
            deep = wall
        pocket = self.pocket(face, lip, deep + EPS, around)
        self.cuts += [_solid(face, -EPS, deep + EPS), pocket]
        if self.holes:  # the pane has to get past the posts
            self.paths.append(_solid(face, deep, max(deep, self.thick + self.length) + 1, around, around))
            self.cuts.append(self.paths[-1])
        pane = _solid(face, lip, lip + p.pane, p.ledge, p.ledge)
        if pane.common(pocket).Volume < pane.Volume - 0.01:
            self.warn("The pane does not fit so close to the edge of the case.")
        box = face.BoundBox
        self.panes.append(f"{box.XLength + 2 * p.ledge:.1f} x {box.YLength + 2 * p.ledge:.1f} x {p.pane:g} mm")

    def plug(self, face, wall):
        p = self.p
        make, there = (plug.build, self.levelled) if self.upright else (plug.build_flat, App.Placement())
        back = there.inverse()
        need(p.play >= 0, "The clearance of a plug cannot be negative.")
        slot, way = (turned(Part.Face(_grow(face, by)), back) for by in (0, p.play))
        made = make(turned(self.body, back), slot, way, wall, p.nozzle, p.layer, p.play, p.slit)
        self.adds.append(turned(made.holder, there))
        self.cuts += [turned(cut, there) for cut in made.cuts]
        self.gaps = [turned(made.notch, there)]
        self.free.append(("The plug", turned(made.flange, there)))
        self.result.bracket = turned(made.plug, self.inward * there)
        self.result.bed = self.inward.Rotation.multVec(UP)

    def pocket(self, face, start, end, wider=0.0):
        """From this deep in the wall to its inside, with a slope if its upper edge needs one, and
        kept from breaking through a wall beside it."""
        tool = _solid(face, start, end, wider, wider + (end - start if self.upright else 0))
        return tool.common(self.local(_outside(self.shape, self.up, 0.9 * start)))

    # Posts

    def root(self):
        """Where what stands on the wall starts, a little inside it."""
        return max(0.1, self.wall - 0.2)

    def fastener(self, d):
        p = self.p
        return holders.fastener(d, p.inserts, p.insert_hole, p.insert_length, p.nozzle)

    def posts(self):
        for circle in self.holes:
            self.post(circle.Center, 2 * circle.Radius)
        if len(self.holes) > 2:  # what is on them is at least as large as this
            points = [circle.Center for circle in self.holes]
            more, top = max(circle.Radius for circle in self.holes) + 1.0, self.thick + self.length
            x, y = ([q[i] for q in points] for i in (0, 1))
            self.free.append(("What is screwed to the posts", block(min(x) - more, max(x) + more, min(y) - more, max(y) + more, top + 0.1, top + 1)))

    def screw_for(self, diameter):
        """The Fastener for a mounting hole."""
        p = self.p
        d = p.screw or smallest_holding(diameter)
        need(d, f"A mounting hole of {diameter:.2f} mm is too small; the smallest screw is M2.")
        if p.circles == POSTS:
            need(d <= diameter + 1e-6, f"M{d:g} screws do not go through a mounting hole of {diameter:.2f} mm.")
            if not holds(d, diameter):
                self.warn(f"The head of an M{d:g} screw may slip through a hole of {diameter:g} mm; use a washer or larger screws.")
        f = self.fastener(d)
        return f.below(self.bracket_thick) if p.circles == HOLD else f

    @property
    def bracket_thick(self):
        need(len(self.holes) == 2, "A hold-down bracket needs exactly two circles in the sketch, one for each of its posts.")
        a, b = (circle.Center for circle in self.holes)
        return holders.bracket_thickness((b - a).Length)

    def core(self, f):
        """Radius of what a post needs at least around its screw."""
        return f.radius + max(0.8, 2 * self.p.nozzle)

    def ring(self, f):
        """Radius of a post."""
        return min(f.around, f.radius + max(1.2, 2 * self.p.nozzle)) if self.slim else f.around

    def least(self, posts):
        """Height of posts whose holes are deep enough, when these go into the wall as far as they can."""
        return max(f.deep for _centre, f in posts) + self.thinnest - self.wall

    def thicken(self):
        """Choose the size of the posts, and make the wall thicker where they would be too long, too short for their screws,
        or in the way of an opening.

        Returns the indices of the openings that go through that part."""
        posts = [(circle.Center, self.screw_for(2 * circle.Radius)) for circle in self.holes]
        need(self.p.height >= 0, "The height of the posts cannot be negative.")
        if not self.p.height:
            self.p = replace(self.p, height=self.p.longest if self.p.circles == POSTS and self.p.longest else round_up(max(SHORTEST, self.least(posts))))
        p = self.p
        self.length = p.stands
        for centre, f in posts:
            for face in self.faces:
                need(self.apart(face, centre) >= self.core(f), "A mounting post is too close to an opening: nothing would be left around its screw.")
        if p.circles == HOLD:  # what they hold lies on the wall between them, so that cannot be thicker
            clear = self.longest_clear(posts) >= p.stands - 1e-6
            need(clear, "A post, or the slope below it, is in the way of an opening. Move the circles, or put them side by side.")
            return []
        wanted = min(p.height, p.longest or p.height)
        # Without a limit, the note about screws that are too long for the posts is enough
        height = max(p.height, self.least(posts)) if p.longest else p.height
        for self.slim in (True, False):
            self.length = min(wanted, self.longest_clear(posts))
            if all(self.length <= f.length / 2 for _centre, f in posts):
                break  # the wall holds at least half of each
        thicker = height - self.length
        if thicker < 0.01:
            return []
        self.thick = self.wall + thicker
        return self.plate(posts, thicker)

    @property
    def levelled(self):
        """The placement of a frame whose X is level when printed, and whose Y goes up along a side wall."""
        return App.Placement(V(), App.Rotation(self.level, UP.cross(self.level), UP, "ZXY"))

    def flat(self, shape):
        """The BoundBox in that frame."""
        return turned(shape, self.levelled.inverse()).BoundBox

    @staticmethod
    def apart(face, centre):
        return face.distToShape(Part.Vertex(centre.x, centre.y, 0))[0]

    def longest_clear(self, posts):
        """How long posts can be with neither them nor the slope below them in front of an opening; zero if that leaves hardly anything."""
        clear = float("inf")
        for centre, f in posts:
            radius = self.ring(f)
            if any(self.apart(face, centre) < radius for face in self.faces):
                return 0.0
            if self.upright:
                down = UP.cross(self.level) * -1
                corners = [V(centre.x, centre.y) + self.level * x + down * y for x, y in ((-radius, 0), (radius, 0), (radius, FAR), (-radius, FAR))]
                below = Part.Face(Part.makePolygon(corners + corners[:1]))
                for face in self.faces:
                    part = self.flat(face.common(below)) if face.BoundBox.intersect(below.BoundBox) else None
                    if part and part.isValid():
                        clear = min(clear, self.flat(Part.Vertex(centre.x, centre.y, 0)).YMax - part.YMax - radius)
        return clear if clear >= SHORTEST else 0.0

    def plate(self, posts, thicker):
        """The thicker part of the wall, around the posts and the openings between them.  Returns the indices of those."""
        flat, box = self.flat, App.BoundBox()
        for centre, f in posts:
            box.add(flat(cylinder(centre.x, centre.y, 0, 1, f.around)))
        inside = []
        for i, face in enumerate(self.faces):
            around = flat(face)
            if around.intersect(box):
                inside.append(i)
        for i in inside:
            around = flat(self.faces[i])
            around.enlarge(thicker + max(1.2, 3 * self.p.nozzle))
            box.add(around)
        low, below = self.wall - 0.2, thicker + 0.2 if self.upright else 0.0
        side = [V(box.XMin, box.YMin - below, low), V(box.XMin, box.YMax, low), V(box.XMin, box.YMax, self.thick), V(box.XMin, box.YMin, self.thick)]
        # Only where the wall is: not above its upper edge, for example
        wall = [shifted(Part.Face(w), 0, 0, -self.wall).extrude(V(0, 0, 2 * self.thick)) for w in self.body.slice(UP, self.wall / 2)]
        wall = [solid for solid in wall if any(solid.isInside(V(c.x, c.y, self.wall / 2), 1e-6, True) for c, _f in posts)]
        need(wall, "A mounting post does not fit on this wall.")
        self.adds.append(turned(prism(side, V(box.XLength, 0, 0)), self.levelled).common(max(wall, key=lambda solid: solid.Volume)))
        return inside

    def beside_screws(self, face, bevel):
        """The widest bevel, up to this one, that leaves enough around the screws of the posts."""
        if not self.p.posts:
            return bevel
        for circle in self.holes:
            f = self.screw_for(2 * circle.Radius)
            low = self.thick + self.length - self.depth(f)[1]
            bevel = min(bevel, max(low, self.apart(face, circle.Center) - self.core(f) + low))
        return bevel

    def depth(self, f):
        """(the most that a hole in a post can have, what it gets)"""
        most = self.thick + self.length - self.thinnest
        return most, min(most, f.deep)

    def standing(self, centre, around, start, length):
        """A post on a wall that is this thick, with a slope below it in a side wall, however short it is."""
        low, top = max(0.1, start - 0.2), start + length
        post = cylinder(centre.x, centre.y, low, top, around)
        return post.fuse(self.slope_below(centre, around, low, top)) if self.upright else post

    def post(self, centre, diameter):
        """(its Fastener, depth of the hole)"""
        p, f = self.p, self.screw_for(diameter)
        most, deep = self.depth(f)
        if most < f.length - 1e-6:
            kind = "inserts" if p.inserts else "screws"
            self.warn(f"The posts are too short for M{f.d:g} {kind}; {round_up(p.stands + f.length - most):.1f} mm or more would do.")
        low, top = max(0.1, self.thick - 0.2), self.thick + self.length
        foot = cylinder(centre.x, centre.y, 0.3 * self.wall, 0.7 * self.wall, f.around)
        fits = self.body.common(foot).Volume > 0.98 * foot.Volume
        need(fits, "A mounting post does not fit on this wall. Move it away from the edge or the opening there.")
        if self.length > 0.01:
            self.adds.append(self.standing(centre, self.ring(f), self.thick, self.length))
        self.free.append((POST, cylinder(centre.x, centre.y, self.wall + 0.05, top, self.ring(f))))
        self.margins[centre.x, centre.y] = 4 + p.stands
        core = cylinder(centre.x, centre.y, low, top, self.core(f))
        if any(_touch(core, path) for path in self.paths):
            self.warn("A post is weakened to let the pane past it. A smaller ledge or window would help.")
        self.cuts.append(cylinder(centre.x, centre.y, top - deep, top + EPS, f.radius))
        if p.circles == POSTS:
            into = f"{self.length:.3g} mm post" if self.length > 0.01 else "hole"
            self.screws.append((f"M{f.d:g}", f", {f.grip:.3g} to {deep:.3g} mm into the {into}", f.insert))
        return f, deep

    # What holds loose parts, wires and cables

    def loose(self, shape, flat, f=None, length=0):
        """A part of its own.  flat: direction of its flat side, in the wall's frame; f, length: of its two screws, if it has any"""
        self.result.bed = self.inward.Rotation.multVec(flat)
        placement, still = self.inward * shape.Placement, shape.copy()
        still.Placement = App.Placement()
        self.result.bracket = turned(still, placement)
        if f:
            self.screws += [(f"M{f.d:g} x {length:g} mm", "", f.insert)] * 2

    def hold(self):
        a, b = (circle.Center for circle in self.holes)
        (f, deep), _other = [self.post(circle.Center, 2 * circle.Radius) for circle in self.holes]
        along, p = b - a, self.p
        if self.upright and abs(along.normalize().dot(self.rising)) > 0.5:
            self.warn("The slope below the upper post takes some of the room between the posts. Put the circles side by side to avoid that.")
        need((b - a).Length > 1e-3, "The two circles are at the same place.")
        bar = holders.bracket(self.stand, (b - a).Length, p.stands, p.held, f, p.clearance)
        middle = (a + b) / 2
        bar.Placement = holders.standing(middle.x, middle.y, along)
        self.free.append(("The bracket", bar))
        self.loose(bar, UP, f, f.screw_through(self.bracket_thick, deep))

    @property
    def level(self):
        """The direction along the wall that is level when printed, or the sketch's X."""
        return V(self.rising.x, self.rising.y).normalize().cross(UP) if self.upright else V(1, 0)

    def loops(self):
        p, middles = self.p, [circle.Center for circle in self.holes]
        level = self.level
        for circle in self.holes:
            at, along = circle.Center, V(level)
            others = sorted((q for q in middles if not q.isEqual(at, 1e-3)), key=lambda q: (q - at).Length)
            if p.way == UPWARD:
                along = UP.cross(level)
            elif p.way == FOLLOW and others:
                along = (others[0] - at).normalize()
            upward = self.upright and abs(along.dot(level)) < 0.707
            if self.upright:  # those that slant would not print well
                along = level
            wire = p.wire or 2 * circle.Radius
            solid, hole = holders.loop(self.stand, wire, upward)
            frame = holders.standing(at.x, at.y, along)
            wide = holders.LOOP_WIDTH / 2 + 2
            near = block(-wide, wide, -wire, wire, 0, FAR) if not upward else block(-wire, wire, -wide, wide, 0, FAR)
            way = hole.common(near)
            for shape in (solid, hole, way):
                shape.Placement = frame * shape.Placement
            self.adds.append(solid.cut(hole))
            self.free.append(("A loop's wire", shifted(way, 0, 0, 0.05)))
            self.margins[at.x, at.y] = 3 * wire + 8

    def relief(self):
        need(len(self.holes) == 1, "Strain relief needs exactly one circle in the sketch, where the cable comes out.")
        p, circle = self.p, self.holes[0]
        at, cable = circle.Center, p.wire or 2 * circle.Radius
        need(cable >= 1.5, "The cable is too thin for a strain relief; 1.5 mm is the least.")
        f = self.fastener(p.screw or 2.0)
        made = holders.relief(self.stand, cable, f, p.clearance)
        # In a level wall the block is on the side of the sketch's lower edge.
        frame = holders.standing(at.x, at.y, self.level if self.upright else V(-1, 0))
        for shape in (made.block, made.clamp, made.path, *made.cuts):
            shape.Placement = frame * shape.Placement
        self.adds.append(made.block.cut(made.cuts))
        self.cuts.append(cylinder(at.x, at.y, -EPS, self.wall + EPS, max(circle.Radius, cable / 2 + p.clearance + 0.1)))
        self.free.append(("The cable", made.path))
        self.margins[at.x, at.y] = made.size + 1
        self.free.append(("The clamp", made.clamp))
        self.loose(made.clamp, frame.Rotation.multVec(V(0, 1, 0)), f, made.screw)

    def antenna_parts(self):
        """(the Coil, the Fastener of its screws, the frame of the jig, which looks out of the case)"""
        need(len(self.holes) == 1, "An antenna jig needs exactly one circle in the sketch, in its middle.")
        p, circle = self.p, self.holes[0]
        level = self.level * (-1 if self.level.x < 0 else 1)  # to the right in the sketch
        if p.turn and p.coil.snaps and self.upright:
            self.warn("In a side wall the snaps of an antenna jig stay side by side, so that they print without supports.")
            p = replace(p, turn=0.0)
        along = App.Rotation(UP, -p.turn).multVec(level)
        if p.antenna and not self.coil:  # not twice, as rooms() needs it too
            self.coil = self.wound(p.coil, circle.Center)
        coil = self.coil if p.antenna else p.coil
        return coil, self.fastener(p.screw or 2.0), holders.standing(circle.Center.x, circle.Center.y, along) * HALF_TURN

    def wound(self, coil, centre):
        """The Coil for what the antenna is for."""
        p = self.p
        a, inside = p.antenna, p.lead
        if self.board:
            box = p.board.BoundBox
            along, across = box.XLength, box.YLength
            out = self.inward.Rotation.multVec(UP)
            a = replace(a, edge=self.upright, board=(across, along) if abs(out.x) > abs(out.y) else (along, across))
            inside = inside or self.board.distToShape(Part.Vertex(centre.x, centre.y, self.wall))[0]
        inside = inside or USUAL_LEAD
        lead = inside + self.wall + antenna.lead(replace(coil, wire=a.wire or coils.USUAL_WIRE), p.layer)
        found = coils.wind(a, lead, p.layer)
        for doubt in coils.doubts(a, found):
            self.warn(doubt)
        covered = f", inside a cover {a.cover.distance:.0f} mm away" if a.cover.share else ", without a cover"
        self.result.coil = (
            f"{found.turns:.1f} turns for {a.frequency:g} MHz, {found.inside:g} mm wide inside, {found.pitch:g} mm from turn to turn, "
            f"{found.turns * found.pitch:.0f} mm high{covered}. The wire is {found.length:.0f} mm long from the board on, {lead:.0f} mm of it straight"
            + ("" if a.length else f", with {100 * (coils.TRIM - 1):.0f} % to trim")
        )
        self.coils.append(f"{found.length:.0f} mm of wire, {found.wire:g} mm thick ({found.copper:g} mm copper)")
        return replace(coil, inside=found.inside, wire=found.wire, pitch=found.pitch, turns=found.turns)

    def antenna(self):
        """Outside: a rod to wind the antenna on."""
        coil, f, frame = self.antenna_parts()
        outside, seal = (self.snapped if coil.snaps else self.screwed)(coil, f, frame)
        if any(_touch(other, outside) for _name, other in [("", self.body), *self.others]):
            self.warn("The antenna jig runs into something. Move the circle.")
        if seal:
            self.result.seal = turned(seal, self.inward * frame)
        start = antenna.lead(coil, self.p.layer)
        self.result.axis = [self.inward.multVec(frame.multVec(V(0, 0, z))) for z in (start, start + coil.turns * coil.pitch)]
        if coil.threaded and f.insert:
            self.coils.append(f"{'an' if coil.snaps else 'another'} insert for the top end" + (f" ({f.insert})" if coil.snaps else ""))

    def snap(self, coil, f):
        return antenna_snap.Snap(coil, f, self.wall, self.p.nozzle, self.p.layer, self.p.clearance)

    def snapped(self, coil, f, frame):
        """(what of the jig is outside, its seal in the jig's frame) for one that goes in from inside, with snaps on the wall that hold its flange"""
        sizes = self.snap(coil, f)
        up = round(frame.Rotation.inverted().multVec(self.rising).y) if self.upright else 0
        flat = turned(sizes.footprint(-0.7 * self.wall, -0.3 * self.wall), frame)
        need(self.body.common(flat).Volume > 0.98 * flat.Volume, "The antenna jig's flange and its snaps do not fit on this wall. Move the circle, or use screws.")
        self.adds += [turned(snap, frame) for snap in sizes.snaps(up)]
        self.cuts.append(turned(sizes.opening(up), frame))
        jig = antenna_snap.build(sizes)
        solid = jig.solid.copy()
        solid.Placement = frame
        self.free.append(("The antenna jig's flange", turned(sizes.footprint(-sizes.tooth[2], -self.wall - 0.05), frame)))
        long = solid.BoundBox.ZLength
        if _touch(self.body, turned(block(-sizes.half, sizes.half, -sizes.half, sizes.half, -self.wall - long, -sizes.bed), frame)):
            self.warn(f"The antenna jig goes in from inside, and needs {long:.0f} mm behind the wall for that. There is less, so screw it on from outside instead.")
        centre = self.holes[0].Center
        self.margins[centre.x, centre.y] = sizes.outer + (sizes.tooth[2] if up else 0) + 1
        self.loose(solid, UP)
        return turned(cylinder(0, 0, 0.05, long - sizes.bed, sizes.collar), frame), jig.seal

    def screwed(self, coil, f, frame):
        """(what of the jig is outside, its seal in the jig's frame) for one that is screwed into the wall.  Its wire comes out through a hole below it."""
        p = self.p
        jig = antenna.build(coil, f, p.nozzle, p.layer, p.clearance)
        f = f.below(jig.thick)
        distance, more = antenna.screw_distance(coil, f), f.deep + self.thinnest - self.wall
        flange = turned(antenna.footprint(coil, f, -0.7 * self.wall, -0.02), frame)
        if self.body.common(flange).Volume < 0.98 * flange.Volume:
            self.warn("The antenna jig's flange is not all on a flat, closed wall. Move the circle, or turn the jig.")
        for x in (-distance, distance):
            at = frame.multVec(V(x, 0, 0))
            if more > 0.01:
                self.adds.append(self.standing(at, f.around, self.wall, more))
            self.cuts.append(cylinder(at.x, at.y, -EPS, f.deep, f.radius))
        at = frame.multVec(V(coil.radius, 0, 0))
        self.cuts.append(cylinder(at.x, at.y, -EPS, self.wall + max(more, 0) + 1, antenna.wire_hole(coil)))
        way = Part.makeCircle(antenna.wire_hole(coil), V(at.x, at.y))
        self.gaps = [*self.gaps, Part.Face(Part.Wire(way))]
        solid = jig.solid.copy()
        solid.Placement = frame * App.Placement(V(0, 0, jig.gap), App.Rotation())
        self.loose(solid, UP, f, f.screw_through(jig.thick, f.deep))
        centre = self.holes[0].Center
        self.margins[centre.x, centre.y] = distance + 2 * f.around + max(more, 0) + 1
        return solid, jig.seal and turned(jig.seal, lifted(4 * p.layer))

    def slope_below(self, centre, radius, low, top):
        """Carries a post on a side wall, at 45 degrees."""
        down = V(-self.rising.x, -self.rising.y, 0).normalize()
        side = UP.cross(down)
        at = V(centre.x, centre.y, 0) - side * radius
        points = [at + UP * low, at + UP * top, at + UP * top + down * radius, at + UP * low + down * (radius + top - low)]
        return prism(points, side * (2 * radius))

    # Notes, and what is around

    def look_around(self):
        """At the wall itself, and other parts."""
        for face in self.faces:
            slab = _solid(face, 0.3 * self.wall, 0.7 * self.wall)
            if self.body.common(slab).Volume < 0.98 * slab.Volume:
                self.warn("Part of an opening is not on a flat, closed wall, or overlaps another opening.")
                break
        near = [("rest of this part", self.body)] + [(name, other) for name, other in self.others if not name.startswith("board")]
        for where, a, b in (("right behind", self.wall + 0.05, self.wall + NEAR), ("in front of", -NEAR, -0.05)):
            slabs = [_solid(face, a, b) for face in self.gaps]
            hit = [name for name, other in near if any(_touch(other, slab) for slab in slabs)]
            if hit:
                self.warn(f"The {' and the '.join(hit)} {'is' if len(hit) == 1 else 'are'} {where} an opening.")
        if self.adds:
            room = self.local(_outside(self.shape, self.up))
            self.adds = [a.common(room) for a in self.adds]
            hit = [name for name, other in self.others if any(_touch(other, a) for a in self.adds)]
            text = f" runs into the {' and the '.join(hit)}."
            need(not (hit and self.holes and self.p.posts), f"{POST}, or the wall made thicker for it,{text} Move the circles, or make room there.")
            if hit:
                self.warn(("The plug's holder" if self.p.style == PLUG else STANDING[self.p.circles]) + text)
            for what, shape in self.free:
                if _touch(self.body, shape) or shape.cut(room).Volume > 0.02:
                    text = f"{what} runs into a wall or something else of this part. Move the circles away from it."
                    need(what != POST, text)
                    self.warn(text)
        for what, shape in self.free:
            hit = [name for name, other in self.others if _touch(other, shape)]
            if hit and what != POST:  # which is one of the adds
                self.warn(f"{what} runs into the {' and the '.join(hit)}.")

    def spot(self, i, wire):
        """The box around an opening or post, to name its faces after it."""
        p, box = self.p, wire.BoundBox
        margin = 0.1 + {WINDOW: 2 * p.ledge + 2 * p.pane + 3, SKIN: self.wall, BEVELLED: self.wall, PLUG: 12}.get(p.style, 0)
        if p.circles != CUT and is_circle(wire):
            centre = wire.Edges[0].Curve.Center
            margin = self.margins[centre.x, centre.y]
        return i, self.inward, (box.XMin - margin, box.YMin - margin, -0.1), (box.XMax + margin, box.YMax + margin, 100)

    def hardware(self):
        for size, count in Counter(self.panes).items():
            yield counted(count, "pane", size)
        for (size, note, insert), count in Counter(self.screws).items():
            yield counted(count, "screw", size) + note + ("s" if note and count > 1 else "")
            if insert:
                yield counted(count, "heat-set insert", insert)
        yield from self.coils


# --------------------------------------------------------------------------
# Solids from faces in the sketch
# --------------------------------------------------------------------------


def _grow(face, by):
    """The outline of a face, by so much wider all around, with sharp corners."""
    if abs(by) < 1e-6:
        return face.OuterWire
    return Part.Face(face.OuterWire).makeOffset2D(by, 2, False, False, False).Faces[0].OuterWire


def _solid(face, z0, z1, by0=0.0, by1=0.0):
    """Between z0 and z1, wider by by0 and by1 there."""
    if abs(by0 - by1) < 1e-6:
        return shifted(Part.Face(_grow(face, by0)), 0, 0, z0).extrude(V(0, 0, z1 - z0))
    outlines = low, middle, high = [_grow(face, by) for by in (by0, (by0 + by1) / 2, by1)]
    a, m, b = (Part.Face(outline).Area for outline in outlines)
    volume = (z1 - z0) / 6 * (a + 4 * m + b)
    low, high = shifted(low, 0, 0, z0), shifted(high, 0, 0, z1)
    body = _facets(low, high) or Part.makeLoft([low, high], True, True)
    if not body.isValid() or abs(abs(body.Volume) - volume) > 0.02 * volume + 0.01:
        raise CaseError("This shape is too intricate to widen at 45 degrees. Use a simpler one, or an open style.")
    if body.Volume < 0:
        body.reverse()
    return body


LONGEST = 25.0  # bars without another one across them
MOST_HOLES = 1000


def _grill(face, turn, pattern, gap, bar):
    """The holes of a grill in a face.  turn: of its upright direction, from y"""
    straight = face.copy()
    straight.Placement = turn.inverse() * straight.Placement
    box = straight.optimalBoundingBox(False)
    centre = box.Center
    columns = _shared(box.XLength, gap, bar)
    if pattern == HEXAGONS:
        radius, across, along = gap / math.sqrt(3), gap + bar, (gap + bar) * math.sqrt(3) / 2
        many = math.ceil(box.XLength / across / 2) + 1, math.ceil(box.YLength / along / 2) + 1
        need(4 * many[0] * many[1] <= 2 * MOST_HOLES, "This grill has too many holes. Make the gaps larger, or the opening smaller.")
        corners = [(radius * math.sin(k * math.pi / 3), radius * math.cos(k * math.pi / 3)) for k in range(6)]
        middles = [((i + j % 2 / 2) * across, j * along) for i in range(-many[0], many[0] + 1) for j in range(-many[1], many[1] + 1)]
    else:
        high = box.YLength + bar
        rows = _shared(box.YLength, gap if pattern == GRID else high / math.ceil(high / LONGEST) - bar, bar)
        need(len(columns[1]) * len(rows[1]) <= MOST_HOLES, "This grill has too many holes. Make the gaps larger, or the opening smaller.")
        x, y = columns[0] / 2, rows[0] / 2
        corners = [(-x, -y), (x, -y), (x, y), (-x, y)]
        middles = [(a, b) for a in columns[1] for b in rows[1]]
    holes = []
    for x, y in middles:
        ring = [V(centre.x + x + a, centre.y + y + b) for a, b in corners]
        holes.append(Part.Face(Part.makePolygon(ring + ring[:1])))
    whole = holes[0].Area
    found = [f for f in straight.common(Part.makeCompound(holes)).Faces if f.Area > 0.15 * whole or len(holes) == 1]
    need(found, "The opening is too small for a grill with these gaps.")
    for hole in found:
        hole.Placement = turn * hole.Placement
    return found


def _shared(size, gap, bar):
    """(width of the gaps, their middles) across an opening, with bars that are at least this wide between them"""
    count = int((size + bar) / (gap + bar) + 1e-6)
    if count < 2:
        return min(size, gap) if count else size, [0.0]
    pitch = (size - gap) / (count - 1)
    return gap, [(i - (count - 1) / 2) * pitch for i in range(count)]


def _facets(low, high):
    """A solid between two outlines, with real planes and cones, which a loft does not make; None if they have other curves."""
    kinds = {e.Curve.TypeId for e in low.Edges + high.Edges}
    if kinds == {"Part::GeomCircle"} and len(low.Edges) == len(high.Edges) == 1:
        a, b = low.Edges[0].Curve, high.Edges[0].Curve
        return Part.makeCone(a.Radius, b.Radius, b.Center.z - a.Center.z, a.Center)
    if kinds != {"Part::GeomLine"} or len(low.Edges) != len(high.Edges):
        return None
    ends = [v.Point for v in high.Vertexes]
    over = lambda q: min(ends, key=lambda e: (e.x - q.x) ** 2 + (e.y - q.y) ** 2)
    ring = [v.Point for v in low.OrderedVertexes]
    top = [over(q) for q in ring]
    if len({(round(q.x, 5), round(q.y, 5)) for q in top}) < len(ring):
        return None
    sides = []
    for i in range(len(ring)):
        a, b, c, d = ring[i - 1], ring[i], top[i], top[i - 1]
        if (b - a).cross(c - d).Length > 1e-5 or (b - a).dot(c - d) <= 0:
            return None  # not the same side
        sides.append([a, b, c, d])
    return Part.makeSolid(Part.makeShell([Part.Face(Part.makePolygon(q + q[:1])) for q in (*sides, ring, top)]))


def _find_wall(shape, faces, reach=40.0):
    """(where the wall's near side is, its thickness) in the shape's frame, where z grows into the case."""
    found = []
    for face in faces:
        box = face.BoundBox
        for i in range(5):
            for j in range(5):
                x, y = box.XMin + (i + 0.5) / 5 * box.XLength, box.YMin + (j + 0.5) / 5 * box.YLength
                if not face.isInside(V(x, y, 0), 1e-6, True):
                    continue
                for edge in shape.common(Part.makeLine(V(x, y, -reach), V(x, y, reach))).Edges:
                    z = sorted(v.Point.z for v in edge.Vertexes)
                    if len(z) == 2 and min(abs(z[0]), abs(z[1])) < 0.02:
                        found.append((round(z[1] - z[0], 4), z[0]))
    need(found, "The sketch is not on a wall of this part. Put it on one of the outside planes or faces.")
    found.sort()  # ribs behind some of the places do not count
    thick, near = found[(len(found) - 1) // 2]
    return near, thick


def _outside(shape, up, inset=EPS):
    """All the room the part may use: the outline of its outer plate, from there on up."""
    box = shape.optimalBoundingBox(False)  # the quick one is too large around cones
    low = box.ZMin if up.z > 0 else box.ZMax
    outlines = [Part.Face(w) for w in shape.slice(UP, low + 0.3 * up.z)]
    need(outlines, "The outside plate of this part was not found.")
    face = max(outlines, key=lambda f: f.Area)
    if inset > EPS:
        face = Part.Face(_grow(face, -inset))
    return shifted(face, 0, 0, (inset - 0.3) * up.z).extrude(up * FAR)


def _touch(a, b):
    return a.BoundBox.intersect(b.BoundBox) and a.common(b).Volume > 0.02
