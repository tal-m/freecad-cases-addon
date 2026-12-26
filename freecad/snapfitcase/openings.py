# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, and posts to screw things to, from a sketch on an outside face."""

import FreeCAD as App
import Part

from . import assembly, naming, parameters, source
from .case import Proxy, in_words
from .geometry import cutouts
from .geometry.cutouts import BEVELLED, GRILL, PATTERNS, SKIN, STYLES, WINDOW
from .geometry.solids import UP, CaseError, need
from .parameters import INSERT, INSERTS, READ_ONLY, USUAL_INSERT, Parameter

SIDES = ("Base", "Lid")  # that can have openings
CUT, POSTS = CIRCLES = ["Openings", "Mounting posts"]
FASTENERS = [INSERTS, "Self-tapping screws"]
SELF_TAPPING = FASTENERS[1]
PARAMETERS = [
    Parameter(
        "Style", "Opening", STYLES, "Style",
        "Open: straight through. Bevelled: wider at the outside, for plugs. Window: with a ledge inside to glue a clear pane on. "
        "Thin skin: closed outside, but thin enough for a light to shine through. "
        "Grill: many small holes, to let air through for cooling or a sensor",
    ),
    Parameter("GrillPattern", "Opening", PATTERNS, "Pattern", "Shape of the holes in the grill. Bars stand upright in a side wall"),
    Parameter("GrillGap", "Opening", 3.0, "Gap size", "Width of each hole in the grill, between its flat sides"),
    Parameter(
        "GrillBar", "Opening", 0.0, "Bar width (0 = usual)",
        "Of the plastic between the holes; 0 for three lines, at least 1.2 mm. Bars of a grid are a little wider if that fills the opening evenly",
    ),
    Parameter(
        "BevelWidth", "Opening", 0.0, "Bevel width (0 = widest)",
        "How much wider the opening gets on each side, at 45 degrees; 0 for as much as the wall allows",
    ),
    Parameter("PaneThickness", "Opening", 1.0, "Pane thickness", "Thickness of the clear pane"),
    Parameter("PaneLedge", "Opening", 2.0, "Pane ledge", "How far the pane reaches beyond the opening on each side"),
    Parameter(
        "SkinThickness", "Opening", 0.0, "Skin thickness (0 = thinnest)",
        "What is left of the wall; 0 for two layers, or one line in a side wall",
    ),
    Parameter(
        "CirclesAre", "Circles", CIRCLES, "Circles are",
        "What circles in the sketch become. Mounting posts stand inside, for the mounting holes of a display or a small board",
    ),
    Parameter("PostHeight", "Circles", 5.0, "Post height", "Height of the posts above the inside of the wall"),
    Parameter(
        "PostScrewDiameter", "Circles", 0.0, "Screw diameter (0 = smallest)",
        "Nominal diameter of the screws, e.g. 2 for M2; 0 for the smallest whose head does not slip through the mounting holes",
    ),
    Parameter("PostFastener", "Circles", FASTENERS, "Screw into", "What the screws hold on to in the posts", setting="FastenWith"),
    *(p.but(name="Post" + p.name, group="Circles", **USUAL_INSERT[p.name]) for p in INSERT),
]


class Openings(Proxy):
    """A feature in the Body of a base or lid that cuts the shapes of one sketch."""

    TITLE = "Openings"
    PARAMETERS = PARAMETERS

    def __init__(self, obj, case, side, sketch):
        super().__init__(obj)
        add = obj.addProperty
        add("App::PropertyLinkGlobal", "Case", "Opening", "The case this belongs to")
        add("App::PropertyString", "Side", "Opening", "Base or Lid", READ_ONLY)
        add("App::PropertyLink", "Sketch", "Opening", "Closed shapes on an outside face")
        parameters.add(obj, PARAMETERS)
        add("App::PropertyString", "Hardware", "Result", "What to buy or cut to size", READ_ONLY)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", READ_ONLY)
        obj.Case, obj.Side, obj.Sketch = case, side, sketch

    def execute(self, obj):
        shape, wires = obj.BaseFeature.Shape, obj.Sketch.Shape.Wires
        need(wires and all(w.isClosed() for w in wires), "The sketch may only have closed shapes.")
        params = cutouts.Params(
            **parameters.values(
                obj, style="Style", bevel="BevelWidth", pane="PaneThickness", ledge="PaneLedge", skin="SkinThickness", height="PostHeight",
                pattern="GrillPattern", gap="GrillGap", bar="GrillBar",
                screw="PostScrewDiameter",
                insert_hole="PostInsertHole", insert_length="PostInsertLength",
            ),
            **parameters.values(obj.Case, nozzle="NozzleDiameter", layer="LayerHeight", clearance="FitClearance"),
            posts=obj.CirclesAre == POSTS,
            inserts=obj.PostFastener == INSERTS,
        )
        up = UP if obj.Side == "Base" else UP * -1
        result = cutouts.build(shape, wires, _outward(obj, up), up, params, _others(obj))
        names = _wire_names(obj.Sketch, wires)
        spots = [naming.Anchor(f"{obj.Name}_{names[i]}", *place) for i, *place in result.spots]
        result.shape.ElementMap = naming.for_openings(result.shape, shape, spots, result.top)
        obj.Shape = result.shape
        obj.Hardware, obj.Notes = result.hardware, " ".join(result.warnings)
        for text in result.warnings:
            App.Console.PrintWarning(f"{obj.Label}: {text}\n")

    # For the panel

    def shown(self, obj):
        posts = obj.CirclesAre == POSTS
        return {
            "BevelWidth": obj.Style == BEVELLED,
            **dict.fromkeys(("PaneThickness", "PaneLedge"), obj.Style == WINDOW),
            "SkinThickness": obj.Style == SKIN,
            **dict.fromkeys(("GrillPattern", "GrillGap", "GrillBar"), obj.Style == GRILL),
            **dict.fromkeys(("PostHeight", "PostScrewDiameter", "PostFastener"), posts),
            **dict.fromkeys(("PostInsertHole", "PostInsertLength"), posts and obj.PostFastener == INSERTS),
        }

    def enabled(self, obj):
        return {}

    def summary(self, obj):
        needs = f"Needs {obj.Hardware}. " if obj.Hardware else ""
        return needs + obj.Notes


def _outward(obj, up):
    """The sketch's placement, turned over if it looks into the case, as one on an inside face does."""
    frame = obj.Sketch.Placement
    out = frame.Rotation.multVec(UP)
    if abs(out.z) > 0.7:
        outside = out.z * up.z < 0
    else:
        outside = out.dot(frame.Base - getattr(obj.Case, obj.Side + "Shape").BoundBox.Center) > 0
    return frame if outside else frame * cutouts.HALF_TURN


def _wire_names(sketch, wires):
    """Each wire gets the name of the first of its lines."""
    lines = source.named_edges(sketch.Shape, App.Placement())

    def same(a, b):
        return a.CenterOfMass.isEqual(b.CenterOfMass, 1e-6) and abs(a.Length - b.Length) < 1e-6

    return [
        min((name for name, line in lines if any(same(line, edge) for edge in wire.Edges)), key=lambda name: (len(name), name))
        for wire in wires
    ]


def _others(obj):
    """[(name, shape)] of the other parts of the case."""
    case = obj.Case
    proxy = case.Proxy
    found = [(side.lower(), getattr(case, side + "Shape")) for side in SIDES if side != obj.Side and proxy.uses(case, side)]
    found += [(in_words(part).lower(), getattr(case, part + "Shape")) for part in ("BatteryLid", "Tray") if part in proxy.PARTS and proxy.uses(case, part)]
    if "Tray" in proxy.PARTS:
        found.append(("board, its screws or the batteries", case.ContentsShape))
    if proxy.uses(case, "Clip") and case.ClipPlacements:
        clips = [case.ClipShape.copy() for _placement in case.ClipPlacements]
        for clip, placement in zip(clips, case.ClipPlacements):
            clip.Placement = placement * clip.Placement
        found.append((proxy.clip_name(case).lower(), Part.makeCompound(clips)))
    return [(name, shape) for name, shape in found if not shape.isNull()]


def shell_of(body):
    """The PartFeature of a Base or Lid, or None."""
    for o in getattr(body, "Group", ()):
        if isinstance(getattr(o, "Proxy", None), assembly.PartFeature) and o.Part in SIDES:
            return o
    return None


def shell_under(sketch):
    """The PartFeature of the body that a sketch for openings is in, or None."""
    if not sketch.isDerivedFrom("Sketcher::SketchObject") or "CaseFace" in sketch.PropertiesList:
        return None
    return shell_of(sketch.getParentGeoFeatureGroup())


def create(sketch):
    """Cut a sketch's shapes out of the base or lid it is in.  The document still needs a recompute."""
    shell = shell_under(sketch)
    if not shell:
        raise CaseError("Select a sketch that is inside the Base or Lid body of a case.")
    body = sketch.getParentGeoFeatureGroup()
    before = body.Tip
    obj = body.newObject("PartDesign::FeaturePython", "Openings")
    Openings(obj, shell.Case, shell.Part, sketch)
    if obj.BaseFeature != before:
        obj.BaseFeature = before
    body.Tip = obj
    assembly.dress(obj, "ViewProviderOpenings", shell.Part)
    if App.GuiUp:
        before.ViewObject.Visibility = sketch.ViewObject.Visibility = False
        obj.ViewObject.Visibility = True
    return obj
