# SPDX-License-Identifier: MIT
"""How the base and lid of a case close: the parameters for that, and what follows from them."""

from dataclasses import replace

from . import parameters
from .case import Case
from .geometry.basics.screws import counted, usual_insert
from .geometry.basics.solids import UP, V
from .geometry.closures import enclosure, rim_lip
from .geometry.closures.shell import OUTSIDE, PLACES, Params
from .geometry.contents.boards import SIDES
from .parameters import FASTENERS, LIP_PARAMETERS, NUTS, READ_ONLY, Parameter, insert_sizes

SNAP, CLIPS, LATCHES, SPRINGS, SCREWS = "Snap tabs", "Separate clips", "Hooks and latches", "Hinge and spring catch", "Screws"
INSIDE = INSIDE_SNAP, INSIDE_SPRING = "Hinge and inside snap", "Hinge and inside spring catch"
OUTSIDE_SNAP, HINGE_SCREWS = "Hinge and outside snap", "Hinge and screws"
SLIDING = SLIDE_SNAP, SLIDE_SCREW = "Sliding lid, snap", "Sliding lid, screw"
COVER = "Cover over the box"
LIDLESS = OPEN, CURVED = "No lid", "No lid, curved sides"
CLOSURES = [SNAP, CLIPS, LATCHES, SPRINGS, *INSIDE, OUTSIDE_SNAP, HINGE_SCREWS, *SLIDING, COVER, SCREWS, *LIDLESS]
UNSPLIT = (COVER, *LIDLESS, *SLIDING)  # the base is as high as the inside
HOOKS, SLOTS, PINS, SLOTS_INSIDE = HINGE_STYLES = ["Hooks", "Slots", "Screws", "Slots inside"]
FLAT, PULL_LIP, DRAW = LATCH_STYLES = ["Flat", "Pull lip", "Draw latch"]
COUNTERSUNK, SOCKET = HEADS = ["Countersunk (Phillips)", "Socket cap (hex)"]
HINGED = (LATCHES, SPRINGS, *INSIDE, OUTSIDE_SNAP, HINGE_SCREWS)
SCREWED = (SCREWS, HINGE_SCREWS, SLIDE_SCREW)
PLACED = (SCREWS, HINGE_SCREWS)  # those whose screws have a choice of places
FASTENED_BY = {
    SNAP: "tab", CLIPS: "clip", LATCHES: "latch", SPRINGS: "spring catch", INSIDE_SNAP: "snap", INSIDE_SPRING: "spring catch", OUTSIDE_SNAP: "snap",
    SCREWS: "screw", HINGE_SCREWS: "screw", COVER: "snap",
}
BOTTOM, SIDE = BARE_SIDES = ["Bottom", "Side"]

HINGE, LID_SCREWS = "Hinge and latches", "Lid screws"  # groups
SCREW_SIZE = "Nominal screw diameter, e.g. 2 for M2 or 3 for M3."
CLOSING = [
    Parameter(
        "Closure", "Closure", CLOSURES, "Closure",
        "How the lid closes. With the snaps or spring catches inside, nothing sticks out there, but the wall is 3 or 5 mm thicker. "
        "Greyed out: not possible with this outline or these contents",
    ),
    Parameter(
        "BareSide", "Closure", BARE_SIDES, "Cover leaves bare",
        "Bottom: the cover lifts off. Side: the box pulls out of the cover like a drawer",
    ),
    Parameter(
        "ExitSide", "Closure", 0, "Exit side (0 = narrowest)",
        "Side by which the lid slides off, or the box comes out: 0 is the narrowest suitable side, 1 the next, and so on",
    ),
    Parameter(
        "GripLip", "Closure", 2.5, "Grip lip (0 = none)",
        "How far the base sticks out below a cover that lifts off, to hold on to while opening it. Only if less than 5 mm of the base is left bare",
    ),
    Parameter(
        "FastenerCount", "Closure", 0, "Number of fasteners (0 = automatic)",
        "Of the tabs, snaps, clips, latches, spring catches or screws that hold the lid; not of the hinges. "
        "Automatic: one latch or spring catch, two screws opposite a hinge, at least four around a lid, and snaps by their spacing",
    ),
    Parameter("TabWidth", "Closure", 12.0, "Tab, clip or hook width", "Width of each tab, clip or hook"),
    Parameter("TabSpacing", "Closure", 40.0, "Approximate spacing", "Approximate distance between tabs, clips or hooks"),
    Parameter("SnapEngagement", "Closure", 0.4, "Snap engagement", "How far the snap or latch must flex to close. More holds harder"),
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
    Parameter(
        "CurvedTabs", HINGE, False, "Curved hinge tabs",
        "The tabs and the slots' floors are bent around the line that the lid turns about, to lead the lid along it. "
        "The curve is slight: one layer high with a 0.6 mm nozzle and 0.3 mm layers",
    ),
    Parameter(
        "OpenSlots", HINGE, False, "Slots go through the wall",
        "The back wall is about as much thinner as three or four lines are wide, and small openings show at the back. "
        "Each tab is split into narrow ones, so that the bridges over the slots are at most 5 mm long",
    ),
    Parameter(
        "LatchStyle", HINGE, LATCH_STYLES, "Latch style",
        "Flat: level with its mounts, opened with a finger behind its end. Pull lip: a lip that sticks out. "
        "Draw latch: a lever pulls a ring into a pocket on the lid, which presses a gasket harder and stays shut until the lever is lifted. "
        "It takes one screw, and about 30 mm of the wall. Lever and ring are printed in one piece",
    ),
    Parameter(
        "FlipLatches", HINGE, False, "Turn latches over",
        "Latches are opened at their lower end; turned over, at their upper end. A draw latch then has its lever on the lid, "
        "which must be about 19 mm high for that",
    ),
    Parameter(
        "ScrewDiameter", HINGE, 2.0, "Latch and hinge screw diameter",
        SCREW_SIZE + " Each latch takes two screws and nuts, a draw latch only one, as does each hinge on screws",
    ),
    Parameter("ScrewLength", HINGE, 12.0, "Latch and hinge screw length", "Screw length without the head. It sets the width of the latches and hinges"),
    Parameter(
        "TeardropHoles", HINGE, True, "Teardrop holes",
        "Point the screw holes, and a corner of the nut pockets, in each part's printing direction, "
        "instead of ending them in a short bridge",
    ),
    Parameter(
        "LidScrewPlaces", LID_SCREWS, PLACES, "Position",
        "Outside: the case is smallest. Posts use the space that the contents leave free, and stick out of the walls. "
        "Through the wall: the wall is thicker around each screw, partly inside and partly outside, so that less sticks out. "
        "With a gasket this is the same as outside. "
        "Inside: nothing sticks out, and the case is larger instead",
    ),
    Parameter("LidScrewDiameter", LID_SCREWS, 2.0, "Screw diameter", SCREW_SIZE),
    Parameter(
        "LidScrewLength", LID_SCREWS, 6.0, "Screw length",
        "Screw length: without the head for a socket cap, with it for a countersunk screw. Heads are sunk into a deep lid; longer screws less",
    ),
    Parameter("LidScrewHead", LID_SCREWS, HEADS, "Screw head", "Countersunk heads need a thinner lid; socket caps are sunk into a round recess"),
    Parameter("LidScrewInto", LID_SCREWS, FASTENERS, "Screw into", "Inserts go into the base from above, nuts from the side, or from below under a sliding lid"),
    *insert_sizes(LID_SCREWS, "Lid"),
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
        lidless=closure in LIDLESS,
        screws=closure == SCREWS,
        slots=style == SLOTS,
        slots_inside=style == SLOTS_INSIDE,
        pins=style == PINS,
    )


def shell(obj, **more):
    """The parameters of the base and lid.  Their heights are still unknown."""
    return Params(
        **more,
        total_height=0.0,
        split_height=0.0,
        **parameters.values(
            obj, nozzle="NozzleDiameter", layer="LayerHeight", clearance="FitClearance",
            side="SideWallThickness", corner="CornerRadius", bottom="BottomThickness",
            top="TopThickness", gasket="GasketThickness", lip="LipHeight", lip_width="LipWidth", grip="GripLip",
            engagement="SnapEngagement", tab_width="TabWidth", tab_spacing="TabSpacing", exit_side="ExitSide",
            hinge_side="HingeSide", count="FastenerCount", screw_diameter="ScrewDiameter", screw_length="ScrewLength",
            nut_clearance="NutClearance", teardrop="TeardropHoles",
        ),
        **kind(obj.Closure, obj.HingeStyle),
        **parameters.edges(obj),
        drawer=obj.Closure == COVER and obj.BareSide == SIDE,
        flush_back=obj.FlushBack,
        curved_tabs=obj.HingeStyle == SLOTS_INSIDE and obj.CurvedTabs,
        open_slots=obj.HingeStyle == SLOTS_INSIDE and obj.OpenSlots,
        flat_latch=obj.LatchStyle == FLAT,
        draw_latch=obj.LatchStyle == DRAW,
        screw_place=obj.LidScrewPlaces if obj.Closure in PLACED else OUTSIDE,
        lid_screw_length=obj.LidScrewLength.Value,
        **lid_screws(obj),
    )


def lid_screws(obj):
    """The fields for screws in a lid that do not depend on the kind of case, except their length."""
    d = obj.LidScrewDiameter.Value
    hole, length = usual_insert(d)
    return dict(
        screw=d, socket_head=obj.LidScrewHead == SOCKET, nuts=obj.LidScrewInto == NUTS,
        insert_hole=obj.LidInsertHole.Value or hole, insert_length=obj.LidInsertLength.Value or length,
    )


class ShellCase(Case):
    """A case with these CLOSING parameters, and WALLS."""

    def add_properties(self, obj):
        super().add_properties(obj)
        obj.addProperty("App::PropertyInteger", "TabCount", "Result", "Number of tabs, clips, latches, spring catches or screws", READ_ONLY)

    def store(self, obj, result, warnings, names):
        obj.TabCount = result.held_by or len(result.tabs)
        super().store(obj, result, warnings, names)

    def chosen(self, obj, result):
        p = result.shell
        usual, lip = usual_insert(p.screw), rim_lip.size(p)[0]
        height = result.lip_height
        found = parameters.chosen(obj, {
            "CornerRadius": p.side, "LipWidth": lip and lip[0], "LidInsertHole": usual[0], "LidInsertLength": usual[1],
        }) | parameters.chosen(obj, {"FastenerCount": obj.TabCount}, unit="")
        if height and abs(height - obj.LipHeight.Value) > 0.005:
            found["LipHeight"] = f"{height:.1f} mm"
        if p.hooks and result.hooks:
            found["HingeSide"] = side_name(result.hooks[0].placement.Rotation.multVec(V(0, -1, 0)))
        if p.sideways:
            found["ExitSide"] = side_name(result.lid_motion.Rotation.multVec(UP) * (-1 if p.drawer else 1))
        return found

    def clip_name(self, obj):
        return {CLIPS: "Clip", LATCHES: "Latch"}.get(obj.Closure)

    def on_its_lid(self, obj):
        """Whether the case is used the other way up than it is described."""
        return False

    def clip_carrier(self, obj):
        if obj.Closure != LATCHES:
            return "Base"
        # The usual latch turns on the lid and is pulled at its lower end; the lever of a draw latch is on the base.
        turned_over = obj.FlipLatches != (self.on_its_lid(obj) and obj.LatchStyle != DRAW)
        return "Base" if (obj.LatchStyle == DRAW) != turned_over else "Lid"

    def hinged(self, obj, lid="Lid"):
        return obj.Closure in HINGED

    def screwed(self, obj):
        """Whether a lid is screwed on."""
        return obj.Closure in SCREWED

    def sideways(self, obj):
        """Whether a lid slides off, or the box comes out."""
        return obj.Closure in SLIDING or obj.Closure == COVER and obj.BareSide == SIDE

    def sealable(self, obj):
        return obj.Closure not in LIDLESS and not self.sideways(obj)

    def bed_side(self, obj, part):
        if part == "Lid" and obj.Closure == COVER and obj.BareSide == SIDE:  # stands on its closed end, which leads when it is pulled off
            return obj.LidMotion.Rotation.multVec(UP)
        return super().bed_side(obj, part)

    def printed_instead(self, obj, part):
        return obj.LatchPrintShape if part == "Clip" and obj.LatchPrintShape.Solids else None

    def uses(self, obj, part):
        if part == "Lid":
            return obj.Closure not in LIDLESS
        return super().uses(obj, part) and (part != "Gasket" or self.sealable(obj))

    def shown(self, obj):
        closure = obj.Closure
        hinged, latch, lid = self.hinged(obj), closure == LATCHES, closure not in LIDLESS
        pivots, nuts = latch or hinged and obj.HingeStyle == PINS, obj.LidScrewInto == NUTS
        tabs = closure not in (SCREWS, *LIDLESS, *SLIDING)
        sizes = parameters.edge_sizes(obj)
        return {
            **sizes,
            **dict.fromkeys(("TopThickness", "GasketThickness", "LidEdge"), lid),
            "LidEdgeSize": sizes["LidEdgeSize"] and lid,
            **dict.fromkeys(("SplitHeight", *LIP_PARAMETERS), closure not in UNSPLIT),
            "BareSide": closure == COVER,
            "ExitSide": self.sideways(obj),
            "GripLip": closure == COVER and not self.sideways(obj),
            "FastenerCount": lid and not self.sideways(obj),
            "TabWidth": tabs,
            "TabSpacing": tabs and not self.sideways(obj),
            "SnapEngagement": closure not in (*SCREWED, OPEN),
            HINGE: hinged,
            **dict.fromkeys(("FlushBack", "CurvedTabs", "OpenSlots"), obj.HingeStyle == SLOTS_INSIDE),
            **dict.fromkeys(("LatchStyle", "FlipLatches"), latch),
            **dict.fromkeys(PIVOT_PARAMETERS, pivots),
            "NutClearance": pivots or self.screwed(obj) and nuts,
            LID_SCREWS: self.screwed(obj),
            "LidScrewPlaces": closure in PLACED,
            **dict.fromkeys(("LidInsertHole", "LidInsertLength"), not nuts),
        }

    def enabled(self, obj):
        return {
            "GasketThickness": self.sealable(obj),
            "SnapEngagement": obj.Closure != CLIPS,
            **dict.fromkeys(LIP_PARAMETERS, obj.GasketThickness.Value <= 0),
        }

    def fastened(self, obj):
        """What holds the lid, in words: "4 tabs. " """
        kind = FASTENED_BY.get(obj.Closure)
        if not kind or not obj.TabCount:
            return ""
        text = f"{obj.TabCount} {kind}es. " if kind.endswith("ch") and obj.TabCount != 1 else f"{counted(obj.TabCount, kind)}. "
        if obj.Closure == LATCHES and obj.LatchStyle == DRAW:
            text += 'Print the hidden "Draw latch (to print)", whose ring is turned back, instead of "Latch", as Export for printing does. '
        return text


def side_name(out):
    """Of the side with about this direction out of the case: front."""
    return max(SIDES, key=lambda side: SIDES[side].dot(out)).lower()


def unsuitable(outline, p, closure):
    """The closures, hinge styles and bare sides that this outline has no sides for.

    A closure is suitable if it is with any hinge style, which can be chosen after it."""
    edges = [(e.Curve.TypeId, e.Length, *e.CenterOfMass, *(x for v in e.Vertexes for x in v.Point)) for e in outline.face.OuterWire.Edges]
    key = repr((p, closure, [[round(x, 6) if isinstance(x, float) else x for x in edge] for edge in edges]))
    if key not in _KNOWN:  # it takes half a second, and most changes of a case do not matter here
        if len(_KNOWN) > 20:
            _KNOWN.clear()
        _KNOWN[key] = _find_unsuitable(outline, p, closure)
    return list(_KNOWN[key])


_KNOWN = {}  # what unsuitable() has found


def _find_unsuitable(outline, p, closure):
    suits = lambda q: enclosure.suits(outline, q)
    found = [c for c in CLOSURES if c != CURVED and not any(suits(replace(p, drawer=False, **kind(c, s))) for s in (HINGE_STYLES if c in HINGED else [HOOKS]))]
    if closure in HINGED:
        found += [style for style in HINGE_STYLES if not suits(replace(p, **kind(closure, style)))]
    if closure == COVER and not suits(replace(p, drawer=True)):
        found.append(SIDE)
    return found
