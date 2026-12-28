# SPDX-License-Identifier: MIT
"""The parametric case around an outline."""

from dataclasses import replace

from . import assembly, naming, parameters, source
from .case import Case
from .geometry import outline_case
from .geometry.batteries import COVER, OPEN, SLIDE_SCREW, SLIDE_SNAP
from .geometry.outline import Outline
from .geometry.screws import counted, usual_insert
from .geometry.shell import Params
from .parameters import (
    FASTENERS, FLAT, GRIP, HIDDEN, HOOKS, INSERT, LATCH_COUNT, LATCH_STYLE, LIP_PARAMETERS, NUT_CLEARANCE, NUTS, PINS, PRINTING, READ_ONLY, SCREW_DIAMETER,
    SCREW_HEAD, SCREW_LENGTH, SLOTS, SLOTTED, SNAP_ENGAGEMENT, SOCKET, TABS, USUAL_INSERT, WALLS, Parameter,
)

SNAP, CLIPS, LATCHES, SPRINGS, SCREWS = CLOSURES = ["Snap tabs", "Separate clips", "Hooks and latches", "Hinge and spring catch", "Screws"]
INSIDE = INSIDE_SNAP, INSIDE_SPRING = "Hinge and inside snap", "Hinge and inside spring catch"
OUTSIDE_SNAP, HINGE_SCREWS = "Hinge and outside snap", "Hinge and screws"
SLIDING = (SLIDE_SNAP, SLIDE_SCREW)
OUTLINE_CLOSURES = [*CLOSURES[:-1], *INSIDE, OUTSIDE_SNAP, HINGE_SCREWS, *SLIDING, COVER, SCREWS, OPEN]  # not all for a board case
SLOTS_INSIDE = "Slots inside"
HINGE_STYLES = [HOOKS, SLOTS, PINS, SLOTS_INSIDE]
HINGED = (LATCHES, SPRINGS, *INSIDE, OUTSIDE_SNAP, HINGE_SCREWS)
SCREWED = (SCREWS, HINGE_SCREWS, SLIDE_SCREW)
FASTENED_BY = {SNAP: "tab", CLIPS: "clip", LATCHES: "latch", SPRINGS: "spring catch", SCREWS: "screw", HINGE_SCREWS: "screw", COVER: "snap"}
BOTTOM, SIDE = BARE_SIDES = ["Bottom", "Side"]

COMPACT, FLUSH = SCREW_PLACES = ["Where the case is smallest", "Inside, nothing sticks out"]
HINGE, LID_SCREWS = "Hinge and latches", "Lid screws"  # groups
SPLIT_HEIGHT = Parameter("SplitHeight", "Case", 15.0, "Split height", "Distance from the source plane at which the case splits")
CLOSING = [
    Parameter(
        "Closure", "Closure", OUTLINE_CLOSURES, "Type",
        "How the lid closes. With the snaps or spring catches inside, nothing sticks out there, but the wall is 3 or 5 mm thicker. "
        "Greyed out: the outline has no sides that suit it",
    ),
    *TABS,
    SNAP_ENGAGEMENT,
    Parameter(
        "HingeSide", HINGE, 0, "Hinge side (0 = longest)", "Side with the hinge: 0 is the longest suitable side, 1 the next, and so on"
    ),
    Parameter(
        "HingeStyle", HINGE, HINGE_STYLES, "Hinge style",
        "Hooks: on the lid, under ledges on the base. Slots: tabs on the lid go into slots behind it; "
        "they stick out less, but the lid's back wall tips up to 2 mm into the case as it opens. "
        "Screws: the lid stays on, and turns on a screw and nut in each hinge. "
        "Slots inside: the slots are in the wall, which is a little thicker for them, and nothing sticks out",
    ),
    Parameter(
        "FlushBack", HINGE, True, "Lid flush with the base at the back",
        "With slots inside: the lid's back is level with that of the base, with a gap at each slot for the lid to turn. "
        "Otherwise the base is higher along the whole back, and the lid stands in front of that",
    ),
    *(p.but(group=HINGE) for p in SLOTTED),
    LATCH_COUNT.but(group=HINGE),
    LATCH_STYLE.but(group=HINGE),
    SCREW_DIAMETER.but(group=HINGE, tip=SCREW_DIAMETER.tip + " Each latch takes two screws and nuts, and each hinge on screws one"),
    Parameter("ScrewLength", HINGE, 12.0, "Screw length", "Screw length without the head. It sets the width of the latches and hinges"),
    Parameter(
        "TeardropHoles", HINGE, True, "Teardrop holes",
        "Point the screw holes, and a corner of the nut pockets, in each part's printing direction, "
        "instead of ending them in a short bridge",
    ),
    Parameter(
        "LidScrewCount", LID_SCREWS, 0, "Number of screws (0 = automatic)",
        "Screws around the lid. They go to the corners first; 0 for four, or more on a large case",
    ),
    Parameter(
        "LidScrewPlaces", LID_SCREWS, SCREW_PLACES, "Places",
        "Where the case is smallest: posts use the space that the contents leave free, and may stick out of the walls. "
        "Inside: the case is larger instead, so that its outside is as smooth as with other lids",
    ),
    SCREW_DIAMETER.but(name="LidScrewDiameter", group=LID_SCREWS),
    SCREW_LENGTH.but(name="LidScrewLength", group=LID_SCREWS, tip=SCREW_LENGTH.tip + ". Heads are sunk into a deep lid; longer screws less"),
    SCREW_HEAD.but(name="LidScrewHead", group=LID_SCREWS),
    Parameter("LidScrewInto", LID_SCREWS, FASTENERS, "Screw into", "Inserts go into the base from above, nuts from below"),
    *(p.but(name="Lid" + p.name, group=LID_SCREWS, **USUAL_INSERT[p.name]) for p in INSERT),
]
# Only around an outline
LEAVING = [
    Parameter(
        "BareSide", "Closure", BARE_SIDES, "Cover leaves bare",
        "Bottom: the cover lifts off. Side: the box pulls out of the cover like a drawer",
    ),
    Parameter(
        "ExitSide", "Closure", 0, "Exit side (0 = narrowest)",
        "Side by which the lid slides off, or the box comes out: 0 is the narrowest suitable side, 1 the next, and so on",
    ),
    GRIP,
]
# Only for latches, or a hinge on screws
PIVOT_PARAMETERS = ("ScrewDiameter", "ScrewLength", "NutClearance", "TeardropHoles")


def kind(closure, style):
    """The fields for a closure and a hinge style."""
    return dict(
        clips=closure == CLIPS,
        hooks=closure in HINGED,
        spring=closure == SPRINGS,
        inside_snap=closure == INSIDE_SNAP,
        inside_spring=closure == INSIDE_SPRING,
        outside_snap=closure == OUTSIDE_SNAP,
        hinge_screws=closure == HINGE_SCREWS,
        slide=closure in SLIDING,
        slide_screw=closure == SLIDE_SCREW,
        cover=closure == COVER,
        lidless=closure == OPEN,
        screws=closure == SCREWS,
        slots=style == SLOTS,
        slots_inside=style == SLOTS_INSIDE,
        pins=style == PINS,
    )


def shell(obj, **more):
    """The parameters of a base and lid, from any case with these WALLS, PRINTING and CLOSING."""
    return Params(
        **more,
        **parameters.values(
            obj, nozzle="NozzleDiameter", layer="LayerHeight", clearance="FitClearance",
            side="SideWallThickness", corner="CornerRadius", bottom="BottomThickness",
            top="TopThickness", gasket="GasketThickness", lip="LipHeight", lip_width="LipWidth",
            engagement="SnapEngagement", tab_width="TabWidth", tab_spacing="TabSpacing",
            hinge_side="HingeSide", screw_count="LidScrewCount", latch_count="LatchCount", screw_diameter="ScrewDiameter", screw_length="ScrewLength",
            nut_clearance="NutClearance", teardrop="TeardropHoles",
        ),
        **kind(obj.Closure, obj.HingeStyle),
        **parameters.edges(obj),
        flush_back=obj.FlushBack,
        **slotted(obj, obj.HingeStyle == SLOTS_INSIDE),
        flat_latch=obj.LatchStyle == FLAT,
        screws_inside=obj.Closure == SCREWS and obj.LidScrewPlaces == FLUSH,
        lid_screw_length=obj.LidScrewLength.Value,
        **lid_screws(obj),
    )


def slotted(obj, inside):
    """The fields for slots inside a wall."""
    return dict(curved_tabs=inside and obj.CurvedTabs, open_slots=inside and obj.OpenSlots)


def lid_screws(obj):
    """The fields for screws in a lid that do not depend on the kind of case, except their length."""
    d = obj.LidScrewDiameter.Value
    hole, length = usual_insert(d)
    return dict(
        screw=d, socket_head=obj.LidScrewHead == SOCKET, nuts=obj.LidScrewInto == NUTS,
        insert_hole=obj.LidInsertHole.Value or hole, insert_length=obj.LidInsertLength.Value or length,
    )


class ShellCase(Case):
    """A case with these CLOSING parameters."""

    FORMULAS = parameters.FORMULAS

    def clip_name(self, obj):
        return {CLIPS: "Clip", LATCHES: "Latch"}.get(obj.Closure)

    def hinged(self, obj, lid="Lid"):
        return obj.Closure in HINGED

    def shown(self, obj):
        hinged, latch = self.hinged(obj), obj.Closure == LATCHES
        pivots = latch or hinged and obj.HingeStyle == PINS
        nuts = obj.LidScrewInto == NUTS
        return {
            **parameters.edge_sizes(obj),
            HINGE: hinged, **dict.fromkeys(("FlushBack", "CurvedTabs", "OpenSlots"), obj.HingeStyle == SLOTS_INSIDE),
            "LatchCount": obj.Closure in (LATCHES, SPRINGS), "LatchStyle": latch, **dict.fromkeys(PIVOT_PARAMETERS, pivots),
            "NutClearance": pivots or self.screwed(obj) and nuts,
            LID_SCREWS: self.screwed(obj), **dict.fromkeys(("LidInsertHole", "LidInsertLength"), not nuts),
            **dict.fromkeys(("TabWidth", "TabSpacing", "SnapEngagement"), obj.Closure != SCREWS),
            "LidScrewPlaces": obj.Closure == SCREWS,
        }

    def screwed(self, obj):
        """Whether a lid is screwed on."""
        return obj.Closure in SCREWED

    def enabled(self, obj):
        return {"SnapEngagement": obj.Closure != CLIPS, **dict.fromkeys(LIP_PARAMETERS, obj.GasketThickness.Value <= 0)}


class OutlineCase(ShellCase):
    TITLE = "Snap-fit case"
    REVERSED = "Case", "Build on the other side of the plane"  # group and label in the panel
    PARAMETERS = [
        Parameter("TotalHeight", "Case", 30.0, "Total height", "Height of the enclosed volume, measured from the source plane"),
        SPLIT_HEIGHT,
        *WALLS,
        *PRINTING,
        *CLOSING[:1],
        *LEAVING,
        *CLOSING[1:],
        NUT_CLEARANCE.but(group="Printing"),
    ]

    ACTUAL = {"TotalHeight": "ActualTotalHeight", "SplitHeight": "ActualSplitHeight"}

    def actual(self, result):
        return result.shell.total_height, result.shell.split_height

    def add_properties(self, obj):
        add = obj.addProperty
        add("App::PropertyLinkSubGlobal", "Source", "Case", "Sketch, face or closed edges giving the inner outline")
        add("App::PropertyBool", "Reversed", "Case", "Build on the other side of the source plane")
        super().add_properties(obj)
        add("App::PropertyInteger", "TabCount", "Result", "Number of tabs, clips, latches, spring catches or screws", READ_ONLY)
        add("App::PropertyPlacement", "Frame", "Internal", "", HIDDEN)
        add("App::PropertyStringList", "Unsuitable", "Internal", "Choices that the outline has no sides for", HIDDEN)

    def execute(self, obj):
        found = source.read(obj.Source, obj.Reversed)
        if found.inner:
            found.warnings.append("Holes inside the outline are ignored.")
        params = shell(obj, **parameters.values(obj, total_height="TotalHeight", split_height="SplitHeight"))
        params = replace(params, drawer=params.cover and obj.BareSide == SIDE, exit_side=obj.ExitSide)
        outline = Outline(found.outer, rounding=params.rounding)
        obj.Unsuitable = unsuitable(outline, params, obj.Closure)
        result = outline_case.build_high_enough(found.outer, params)
        obj.Frame = found.frame
        obj.TabCount = len(result.tabs)
        self.store(obj, result, found.warnings, naming.for_outline(result, result.shell, outline, found.edges, skin=result.skin))

    def uses(self, obj, part):
        if part == "Lid":
            return obj.Closure != OPEN
        return super().uses(obj, part) and (part != "Gasket" or self.sealable(obj))

    def sideways(self, obj):
        """Whether a lid slides off, or the box comes out."""
        return obj.Closure in SLIDING or obj.Closure == COVER and obj.BareSide == SIDE

    def sealable(self, obj):
        return obj.Closure != OPEN and not self.sideways(obj)

    def shown(self, obj):
        closure, shown = obj.Closure, super().shown(obj)
        tabs = closure not in (SCREWS, OPEN, *SLIDING)
        return {
            **shown,
            "SplitHeight": closure not in (COVER, OPEN, *SLIDING),
            **dict.fromkeys(("TopThickness", "GasketThickness", "LidEdge"), closure != OPEN),
            "LidEdgeSize": shown["LidEdgeSize"] and closure != OPEN,
            **dict.fromkeys(LIP_PARAMETERS, closure not in (COVER, OPEN, *SLIDING)),
            "BareSide": closure == COVER,
            "ExitSide": self.sideways(obj),
            "GripLip": closure == COVER and not self.sideways(obj),
            "TabWidth": tabs,
            "TabSpacing": tabs and not self.sideways(obj),
            "SnapEngagement": closure not in (*SCREWED, OPEN),
            "LidScrewCount": closure != SLIDE_SCREW,
        }

    def enabled(self, obj):
        return {**super().enabled(obj), "GasketThickness": self.sealable(obj)}

    def unsuitable(self, obj):
        return obj.Unsuitable

    def summary(self, obj):
        kind, count = FASTENED_BY.get(obj.Closure), ""
        if kind and obj.TabCount:
            count = f"{obj.TabCount} {kind}es. " if kind.endswith("ch") and obj.TabCount != 1 else f"{counted(obj.TabCount, kind)}. "
        return f"{count}{f'Needs {obj.Hardware}. ' if obj.Hardware else ''}{obj.Notes}"


def unsuitable(outline, p, closure):
    """The closures, hinge styles and bare sides that this outline has no sides for.

    A closure is suitable if it is with any hinge style, which can be chosen after it."""
    suits = lambda q: outline_case.suits(outline, q)
    found = [c for c in OUTLINE_CLOSURES if not any(suits(replace(p, drawer=False, **kind(c, s))) for s in (HINGE_STYLES if c in HINGED else [HOOKS]))]
    if closure in HINGED:
        found += [style for style in HINGE_STYLES if not suits(replace(p, **kind(closure, style)))]
    if closure == COVER and not suits(replace(p, drawer=True)):
        found.append(SIDE)
    return found


def create(doc, obj, subs=()):
    """Create a case from a source object and optional sub-element names.

    Returns the case.  The document still needs a recompute, or joints.update() to also add the
    further clips or latches.
    """
    case = assembly.new_case(doc, OutlineCase, "SnapFitCase", "ViewProviderCase")
    case.Label = "Case parameters"
    case.Source = (obj, list(subs) or [""])
    assembly.assemble(case, "SnapFitAssembly")
    return case
