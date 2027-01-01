# SPDX-License-Identifier: MIT
"""The parameters and results that all cases have in common."""

import math
from dataclasses import dataclass, field, replace

import FreeCAD as App
import Part

from ..basics.edges import Edge
from ..basics.outline import Rounding
from ..basics.places import place_tabs
from ..basics.solids import FAR, TooLow, block, need, need_not_negative, placeholder, turned, wall_prism

OUTSIDE, IN_WALL, INSIDE = PLACES = ["Outside", "Through the wall", "Inside"]  # of the posts for a lid's screws


@dataclass
class Params:
    """A base and a lid around an outline.  The heights are from the inside of the bottom."""

    total_height: float
    split_height: float  # of the base's rim
    nozzle: float
    layer: float
    side: float
    bottom: float
    top: float
    gasket: float
    clearance: float
    engagement: float
    tab_width: float
    tab_spacing: float
    count: int = 0  # of what holds the lid, zero to choose it
    corner: float = 0.0  # radius of the upright edges outside, zero for as round as the wall is thick
    bottom_edge: Edge = None  # around the bottom of the case; None for a sharp one
    top_edge: Edge = None
    lip: float = 0.0  # height of the one on the base's rim, if there is no gasket
    lip_width: float = 0.0  # zero for the usual one
    grip: float = 0.0  # how far the base stands out below a cover that lifts off, if little of it is left bare
    # How it closes.  With none of these, snap tabs all around hold the lid.
    clips: bool = False
    screws: bool = False  # all around
    slide: bool = False  # a lid that slides off, held by a snap
    slide_screw: bool = False  # with slide: held by a screw instead
    cover: bool = False  # the lid goes over all of the base, and lifts off
    drawer: bool = False  # with cover: the base pulls out sideways instead
    lidless: bool = False
    hooks: bool = False  # a hinge along one side, with latches opposite unless one of the next five is chosen
    spring: bool = False  # spring catches outside the wall
    inside_spring: bool = False  # spring catches inside a thicker wall
    inside_snap: bool = False  # snap tabs inside a thicker wall
    outside_snap: bool = False  # snap tabs outside the wall
    hinge_screws: bool = False
    # With a hinge: of which kind.  With none of these, hooks on the lid go under ledges on the base.
    slots: bool = False  # tongues on the lid in slots behind it
    pins: bool = False  # on screws, so that the lid stays on
    slots_inside: bool = False  # with slots: they are in the wall itself, which is thicker for that
    flush_back: bool = False  # with slots inside: the lid is as deep as the base, except at the slots
    curved_tabs: bool = False  # with slots inside: tabs and slots are bent around the line that the lid turns about
    open_slots: bool = False  # with slots inside: they go through the wall, which is thinner for that
    exit_side: int = 0  # by which a sliding lid or a drawer leaves
    exit_angle: float = None  # direction of that side, if already known
    screw: float = 2.0  # diameter of the lid's screws
    lid_screw_length: float = 6.0
    socket_head: bool = False  # instead of countersunk
    nuts: bool = False  # instead of inserts
    insert_hole: float = 2.7
    insert_length: float = 2.0
    clear_side: float = None  # direction in which no posts may stand out
    screw_place: str = OUTSIDE  # inside, the outside of the case goes around the posts, so that they do not stand out
    crowded: bool = False  # what is inside may be in the way of posts, so that the wall is thicker where they would reach in
    contents: list = None  # Rects inside that the posts must leave free; None for all of the hollow
    least_size: tuple = (0.0, 0.0)  # of the outside, if that goes around the posts
    hinge_side: int = 0
    flat_latch: bool = False  # a tail to pull from behind instead of a lip
    draw_latch: bool = False  # a lever that pulls a ring into a pocket, instead of either
    latch_on_base: bool = False  # the latches turn on the base and close over the lid's screws, or pull at a pocket on the lid
    screw_diameter: float = 2.0  # of latches and hinges
    screw_length: float = 12.0
    nut_clearance: float = 0.15  # per side
    teardrop: bool = False  # pointed screw holes, and nut pockets with a corner at the top
    hinge_angle: float = None  # direction of the hinge side, if already known
    latch_drop: float = 0.0  # the latches' own parting plane lies this far below the lid's
    # What is hollow in the base and in the lid, if not all inside the outline
    cavity: Part.Shape = None
    dome: Part.Shape = None

    @property
    def rounding(self):
        """For the Outlines of the case."""
        return Rounding(self.corner, self.side) if self.corner > 0 else None

    @property
    def snaps(self):
        return not (self.hooks or self.clips or self.screws or self.full_height)

    @property
    def sideways(self):
        return self.slide or self.drawer

    @property
    def full_height(self):
        """Whether the base is as high as the inside, so that there is no split height to choose."""
        return self.sideways or self.cover or self.lidless

    @property
    def rim(self):
        """Whether the hinged lid is that of a battery case, see outline_rim."""
        return self.hooks and (self.in_walls or self.outside_snap or self.hinge_screws)

    @property
    def latches(self):
        """Whether latches hold the hinged lid."""
        return self.hooks and not (self.spring or self.inside_snap or self.inside_spring or self.outside_snap or self.hinge_screws)

    @property
    def in_walls(self):
        """Whether the hinge or what holds the lid is inside, in thicker walls."""
        return self.hooks and (self.inside_snap or self.inside_spring or self.slots_inside)

    @property
    def parting(self):
        """The lid's lower edge."""
        return self.split_height + self.gasket

    @property
    def roof(self):
        """The outside of the top."""
        if self.lidless:
            return self.total_height
        return self.total_height + self.top + (self.clearance if self.drawer else 0.0)

    @property
    def bed(self):
        """The outside of the bottom."""
        return -self.bottom

    def hollows(self, outline, to=App.Placement()):
        """What to cut from the base and from the lid.  outline: of the hollow, in the frame that `to` leads into"""
        if self.cavity:
            return turned(self.cavity, to), turned(self.dome, to)
        high = self.roof if self.full_height else self.parting
        return outline.prism(0, 0, high + 1), outline.prism(0, self.parting, max(self.total_height, self.parting + 0.1))


@dataclass
class Result:
    shell: Params = None  # as used, if build() may change the heights
    base: Part.Shape = None
    lid: Part.Shape = None
    gasket: Part.Shape = None
    clip: Part.Shape = None  # in printing orientation, unless there is a latch_print
    latch_print: Part.Shape = field(default_factory=lambda: Part.makeCompound([]))  # a draw latch, with its ring turned back to print it
    clip_placements: list = field(default_factory=list)
    tabs: list = field(default_factory=list)
    held_by: int = 0  # how many snaps or catches there are at the front, which are not among the tabs
    hooks: list = field(default_factory=list)
    posts: list = field(default_factory=list)  # for the screws of a lid
    lip_height: float = 0.0  # of the one on the base's rim, if there is one without a gasket
    lid_wall: float = 0.0  # how far the lid's outside is from the outline, if not a side wall
    rim_beside_lid: float = 0.0  # thickness of the walls beside a sliding lid
    trimmed: dict = field(default_factory=dict)  # {"Bottom", "Top" or "BatteryTop": (from, to which height the edge is shaped)}
    skin: object = None  # Outline that the outside is one side wall from, if it is not the given one
    # How the parts move.  Z is the direction of opening, or the axis it turns about.
    lid_motion: object = field(default_factory=App.Placement)
    lid_angle: float = 0.0  # largest opening angle of a hinged lid
    clip_motion: object = field(default_factory=App.Placement)  # in the clip's own frame
    clip_angle: float = 100.0  # how far a latch turns
    hardware: str = ""
    strain: float = 0.0
    bend: float = 0.0  # how far snap tabs or springs flex
    warnings: list = field(default_factory=list)

    def note_count(self, found, wanted, what):
        """found: how many of the fasteners there are.  wanted: zero for any number"""
        if found < wanted:
            self.warnings.append(f"Only {found} of {wanted} {what} fit.")

    def note_alone(self, wanted, what):
        """What to tell if one was asked for of what holds a lid that lies loose."""
        if wanted == 1:
            self.warnings.append(f"There are two {what}, because one alone would not hold the lid.")

    def note_least(self, what, wanted, least, why):
        """What to tell if a size, zero for any, is less than possible."""
        if 0 < wanted < least - 0.005:
            self.warnings.append(f"{what} cannot be {wanted:g} mm; {least:.1f} mm is the least {why}.")

    def without_clip(self):
        """A Body cannot be empty, so it gets a placeholder."""
        self.clip, self.clip_placements = placeholder(), [App.Placement()]

    def ears(self, slots_inside, turn=App.Placement()):
        """Tabs where something stands out from the walls, turned; slots inside them do not."""
        found = self.tabs if slots_inside else [*self.tabs, *self.hooks]
        return [replace(t, placement=turn * t.placement) for t in found]


def fitted(build, p, grow):
    """(build(p), the last TooLow or None).  The case grows until everything fits.

    grow: p for (p, by how much the split is too low, and the total height)"""
    low = None
    for _ in range(10):
        try:
            return build(p), low
        except TooLow as exc:
            low = exc
            p = grow(p, low.split, low.total)
    raise low


@dataclass
class Blanks:
    """The base and lid before anything is added: solid outsides, and what will be hollow."""

    base: Part.Shape
    hollow: Part.Shape
    lid: Part.Shape
    dome: Part.Shape  # the hollow in the lid


def below_bed(p):
    """(all below the bottom, all above the top), to cut off what would be below the printer's bed under the base or lid"""
    return tuple(block(-FAR, FAR, -FAR, FAR, *z) for z in ((p.bed - 99, p.bed), (p.roof, p.roof + 99)))


def join(p, result, blanks, base=(), lid=(), base_cuts=(), lid_cuts=()):
    """Add mounts outside the walls to the blanks and make the cuts; into the result."""
    bed, roof = below_bed(p)
    result.base = blanks.base.fuse(list(base)).cut([blanks.hollow, bed, *base_cuts])
    result.lid = blanks.lid.fuse(list(lid)).cut([blanks.dome, roof, *lid_cuts])


def tabs_around(outline, p, result, what, advice, max_sag, margin, reach, slide=False):
    """The Tabs of a lid that is held all around by `what`, at the outline's side walls; see place_tabs()."""
    tabs, balanced = place_tabs(outline.at(p.side), p.tab_width, p.tab_spacing, max_sag, margin, reach, slide, max(2, p.count) if p.count else 0)
    need(len(tabs) >= 2, f"Could not find two places {advice}")
    result.note_alone(p.count, what)
    result.note_count(len(tabs), p.count, what)
    if not balanced:
        result.warnings.append(f"The {what} are bunched on one side of the case; try narrower tabs.")
    result.tabs = tabs
    return tabs


def note_rounding(outline, result):
    note = outline.rounding_note()
    if note:
        result.warnings.append(note)


def check_printing(p):
    """What every kind of case needs to be printable."""
    need_not_negative(Gasket_thickness=p.gasket, Fit_clearance=p.clearance, Lip_height=p.lip, Lip_width=p.lip_width, Grip_lip=p.grip, Corner_radius=p.corner)
    need(p.layer <= 0.8 * p.nozzle + 1e-6, "Layer height should be at most 80% of the nozzle diameter.")
    for name, value in (("Bottom", p.bottom), ("Top", p.top)):
        need(value >= 2 * p.layer - 1e-6, f"{name} thickness must be at least two layers.")


BESIDE_GASKET = 0.3  # from a gasket to what stops the lid beyond it


def ridge(p, gap=0.0):
    """(start, height) of the ridge on the base's mounts that keeps the lid from sliding toward the hinge.  gap: of the lid's mounts from the wall"""
    return max(p.clearance, gap) + 0.4, 1.2


def ridge_profile(start, high):
    """Its points above a mount."""
    return [(start, 0), (start + high, high), (start + 2 * high, 0)]


def ridge_groove(start, high, clearance):
    """Profile of the groove in the lid for a ridge on the base's mounts."""
    play = clearance * math.sqrt(2)
    return [(start - play, 0), (start + high, high + play), (start + 2 * high + play, 0), (start + high, -1)]


def gasket_room(p, half):
    """What parts outside the base's wall must leave free over its rim, from the parting plane."""
    return wall_prism([(-9, -p.gasket), (p.clearance, -p.gasket), (p.clearance, 3), (-9, 3)], -half, half)
