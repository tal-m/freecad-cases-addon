# SPDX-License-Identifier: MIT
"""The parametric case around an outline."""

from . import assembly, naming, parameters, source
from .case import Case
from .geometry import outline_case
from .geometry.outline import Outline
from .geometry.screws import counted
from .geometry.shell import Params
from .parameters import (
    FLAT, HIDDEN, HOOKS, LATCH_COUNT, LATCH_STYLE, NUT_CLEARANCE, PINS, PRINTING, READ_ONLY, SCREW_DIAMETER, SLOTS, SNAP_ENGAGEMENT, TABS, WALLS, Parameter,
)

SNAP, CLIPS, LATCHES, SPRINGS = CLOSURES = ["Snap tabs", "Separate clips", "Hooks and latches", "Hinge and spring catch"]
HINGED = (LATCHES, SPRINGS)
FASTENED_BY = {SNAP: "tab", CLIPS: "clip", LATCHES: "latch", SPRINGS: "spring catch"}

HINGE = "Hinge and latches"  # group
SPLIT_HEIGHT = Parameter("SplitHeight", "Case", 15.0, "Split height", "Distance from the source plane at which the case splits")
CLOSING = [
    Parameter(
        "Closure", "Closure", CLOSURES, "Type",
        "Snap tabs on the lid, separate slide-on clips, or a hinge on one side with latches or spring catches opposite",
    ),
    *TABS,
    SNAP_ENGAGEMENT,
    Parameter(
        "HingeSide", HINGE, 0, "Hinge side (0 = longest)", "Side with the hinge: 0 is the longest suitable side, 1 the next, and so on"
    ),
    Parameter(
        "HingeStyle", HINGE, [HOOKS, SLOTS, PINS], "Hinge style",
        "Hooks: on the lid, under ledges on the base. Slots: tabs on the lid go into slots behind it; "
        "they stick out less, but the lid's back wall tips up to 2 mm into the case as it opens. "
        "Screws: the lid stays on, and turns on a screw and nut in each hinge",
    ),
    LATCH_COUNT.but(group=HINGE),
    LATCH_STYLE.but(group=HINGE),
    SCREW_DIAMETER.but(group=HINGE, tip=SCREW_DIAMETER.tip + " Each latch takes two screws and nuts, and each hinge on screws one"),
    Parameter("ScrewLength", HINGE, 12.0, "Screw length", "Screw length without the head. It sets the width of the latches and hinges"),
    NUT_CLEARANCE.but(group=HINGE),
    Parameter(
        "TeardropHoles", HINGE, True, "Teardrop holes",
        "Point the screw holes, and a corner of the nut pockets, in each part's printing direction, "
        "instead of ending them in a short bridge",
    ),
]
# Only for latches, or a hinge on screws
PIVOT_PARAMETERS = ("ScrewDiameter", "ScrewLength", "NutClearance", "TeardropHoles")


def shell(obj, **heights):
    """The parameters of a base and lid, from any case with these WALLS, PRINTING and CLOSING."""
    return Params(
        **heights,
        **parameters.values(
            obj, nozzle="NozzleDiameter", layer="LayerHeight", clearance="FitClearance", side="SideWallThickness", bottom="BottomThickness",
            top="TopThickness", gasket="GasketThickness", engagement="SnapEngagement", tab_width="TabWidth", tab_spacing="TabSpacing",
            hinge_side="HingeSide", latch_count="LatchCount", screw_diameter="ScrewDiameter", screw_length="ScrewLength",
            nut_clearance="NutClearance", teardrop="TeardropHoles",
        ),
        clips=obj.Closure == CLIPS,
        hooks=obj.Closure in HINGED,
        spring=obj.Closure == SPRINGS,
        slots=obj.HingeStyle == SLOTS,
        pins=obj.HingeStyle == PINS,
        flat_latch=obj.LatchStyle == FLAT,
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
        return {HINGE: hinged, "LatchStyle": latch, **dict.fromkeys(PIVOT_PARAMETERS, pivots)}

    def enabled(self, obj):
        return {"SnapEngagement": obj.Closure != CLIPS}


class OutlineCase(ShellCase):
    TITLE = "Snap-fit case"
    REVERSED = "Case", "Build on the other side of the plane"  # group and label in the panel
    PARAMETERS = [
        Parameter("TotalHeight", "Case", 30.0, "Total height", "Height of the enclosed volume, measured from the source plane"),
        SPLIT_HEIGHT,
        *WALLS,
        *PRINTING,
        *CLOSING,
    ]

    def add_properties(self, obj):
        add = obj.addProperty
        add("App::PropertyLinkSubGlobal", "Source", "Case", "Sketch, face or closed edges giving the inner outline")
        add("App::PropertyBool", "Reversed", "Case", "Build on the other side of the source plane")
        super().add_properties(obj)
        add("App::PropertyInteger", "TabCount", "Result", "Number of tabs, clips, latches or spring catches", READ_ONLY)
        add("App::PropertyPlacement", "Frame", "Internal", "", HIDDEN)

    def execute(self, obj):
        found = source.read(obj.Source, obj.Reversed)
        if found.inner:
            found.warnings.append("Holes inside the outline are ignored.")
        params = shell(obj, **parameters.values(obj, total_height="TotalHeight", split_height="SplitHeight"))
        result = outline_case.build(found.outer, params)
        obj.Frame = found.frame
        obj.TabCount = len(result.tabs)
        self.store(obj, result, found.warnings, naming.for_outline(result, params, Outline(found.outer), found.edges))

    def summary(self, obj):
        kind = FASTENED_BY[obj.Closure]
        count = f"{obj.TabCount} {kind}es" if kind.endswith("ch") and obj.TabCount != 1 else counted(obj.TabCount, kind)
        return f"{count}.{f' Needs {obj.Hardware}.' if obj.Hardware else ''} {obj.Notes}"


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
