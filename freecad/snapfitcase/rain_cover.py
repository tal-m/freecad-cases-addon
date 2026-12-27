# SPDX-License-Identifier: MIT
"""The parametric rain cover for a part or an assembly."""

import FreeCAD as App
import Part

from . import assembly, naming, parameters, source
from .assembly import Drawn, PartFeature
from .case import Proxy, size_text
from .geometry import rain_cover
from .geometry.rain_cover import COVERAGES, FITS, FRICTION, FROM_BOTTOM, FROM_TOP, PERCENT, SNAP
from .geometry.screws import counted
from .geometry.solids import UP, V, CaseError, need
from .parameters import HIDDEN, PRINTING, READ_ONLY, WALLS, Parameter

COVER, FIT, HAT, LIP = "Cover", "Fit", "Rain hat", "Rain lip"  # groups
_WALLS = {p.name: p.but(group=COVER) for p in WALLS}
HAT_SIZES = [
    Parameter("HatDisks", HAT, 3, "Number of disks", "Each is smaller than the one below, and slopes at 45 degrees", least=1, most=9),
    Parameter("HatOverhang", HAT, 5.0, "Overhang", "How far the lowest disk sticks out beyond the corners of the cover, and each one beyond the foot of the next"),
    Parameter(
        "HatTopDiameter", HAT, 0.0, "Diameter of the flat top (0 = automatic)",
        "The cover is printed standing on it. A smaller one makes the hat higher", step=1.0,
    ),
    Parameter("HatWall", HAT, 0.8, "Wall thickness", "Of the disks, which are hollow. Twice the nozzle diameter unless you change it"),
]


class RainCover(Proxy):
    TITLE = "Rain cover"
    REVERSED = COVER, "Slide on from the other side"
    PARTS = ("Cover",)
    PARAMETERS = [
        Parameter("Coverage", COVER, COVERAGES, "Coverage", "How far down the cover reaches, along the direction it is slid on"),
        Parameter("CoveragePercent", COVER, 100, "Covered (%)", "Share of the height that is under the cover", least=1, most=100),
        Parameter("CoveredHeight", COVER, 20.0, "Covered height", "From the top to the lower edge of the cover"),
        Parameter("OpenHeight", COVER, 10.0, "Uncovered height", "From the bottom to the lower edge of the cover"),
        Parameter(
            "Clearance", COVER, 1.0, "Least clearance",
            "How close the cover's walls may come to the entity. The ribs come closer, and the top rests on it",
        ),
        _WALLS["SideWallThickness"].but(default=1.6),
        _WALLS["TopThickness"],
        Parameter(
            "FitStyle", FIT, FITS, "Fit",
            "Loose: rests on top of the entity. Friction: its ribs are a little too narrow and hold on to the entity. "
            "Snap: teeth on springy tabs go under the bottom, or into slots",
        ),
        Parameter("Ribs", FIT, True, "Ribs that keep the clearance", "Thin upright ribs inside, which almost touch the entity and centre the cover"),
        Parameter("RibSpacing", FIT, 40.0, "Largest rib spacing", "Largest distance between ribs"),
        Parameter("Grip", FIT, 0.1, "Grip", "How much the ribs are too narrow, on each side. More holds harder", step=0.05),
        Parameter("SnapCount", FIT, 2, "Number of snaps", "They are placed in opposite pairs, on the longest sides first", least=1),
        Parameter("SnapWidth", FIT, 10.0, "Snap width", "Largest width of each snap; those on a round side may be narrower"),
        Parameter("SnapDepth", FIT, 0.8, "Snap depth", "How far the snaps reach under or into the entity. More holds harder"),
        Parameter(
            "CutSlots", FIT, True, "Cut slots for the snaps",
            "Make a copy of the parts that the snaps reach, with slots in them, to print instead of the originals. "
            "Without it, the snaps need a groove or an edge that is there already",
        ),
        Parameter("RainHat", HAT, False, "Add a hat", "Round disks on top, like the roofs of a pagoda, that lead water away from the walls"),
        *HAT_SIZES,
        Parameter("RainLip", LIP, False, "Add a lip", "The lower edge curves outwards, so that water drips off away from the entity"),
        Parameter("LipWidth", LIP, 4.0, "Lip width", "How far the lip sticks out", step=0.5),
        Parameter(
            "SnapHoods", LIP, True, "Cover the gaps beside the snaps",
            "A small roof with its own lip over each snap, so that no rain gets in through the gaps beside it",
        ),
        *PRINTING,
    ]
    FORMULAS = {"HatWall": "NozzleDiameter * 2"}

    def __init__(self, obj):
        super().__init__(obj)
        add = obj.addProperty
        add("App::PropertyLinkGlobal", "Entity", COVER, "The part or assembly to cover. What is hidden in it is left out")
        add("App::PropertyLinkSubGlobal", "Direction", COVER, "A straight edge or sketch line to slide the cover along; empty for vertical")
        add("App::PropertyBool", "Reversed", COVER, "Slide it on from the other end of the direction")
        parameters.add(obj, self.PARAMETERS)
        for name, formula in self.FORMULAS.items():
            obj.setExpression(name, formula)
        add("App::PropertyString", "Size", "Result", "Outside length, width and height of the cover", READ_ONLY)
        add("App::PropertyLength", "EntityHeight", "Result", "Of the entity, along the direction", READ_ONLY)
        add("App::PropertyInteger", "Snaps", "Result", "Number of snaps", READ_ONLY)
        add("App::PropertyFloat", "TabStrainPercent", "Result", "Estimated peak strain in a snap", READ_ONLY)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", READ_ONLY)
        add("App::PropertyPlacement", "Frame", "Internal", "", HIDDEN)
        for part in ("Cover", "Cut"):
            add("Part::PropertyPartShape", part + "Shape", "Internal", "", HIDDEN)

    def execute(self, obj):
        need(obj.Entity, "No part or assembly is set.")
        frame = App.Placement(V(), App.Rotation(UP, direction(obj)))
        shape = source.in_place(obj.Entity)
        need(not shape.isNull() and shape.Faces, f"{obj.Entity.Label} has no visible solid parts.")
        shape.Placement = frame.inverse() * shape.Placement
        obj.EntityHeight = shape.BoundBox.ZLength
        params = rain_cover.Params(
            **parameters.values(
                obj, coverage="Coverage", percent="CoveragePercent", clearance="Clearance", side="SideWallThickness", top="TopThickness",
                fit="FitStyle", ribs="Ribs", rib_spacing="RibSpacing", grip="Grip", snaps="SnapCount", snap_width="SnapWidth",
                engagement="SnapDepth", cut="CutSlots", hat="RainHat", disks="HatDisks", overhang="HatOverhang", hat_top="HatTopDiameter", hat_wall="HatWall",
                nozzle="NozzleDiameter", layer="LayerHeight", play="FitClearance",
            ),
            distance=(obj.CoveredHeight if obj.Coverage == FROM_TOP else obj.OpenHeight).Value,
            hoods=obj.RainLip and obj.SnapHoods,
            lip=obj.LipWidth.Value if obj.RainLip else 0.0,
        )
        result = rain_cover.build(shape, params)
        result.cover.ElementMap = naming.for_cover(result, params)
        obj.Frame = frame
        obj.CoverShape, obj.CutShape = result.cover, result.cut or Part.makeCompound([])
        box = result.cover.BoundBox
        obj.Size = size_text((box.XLength, box.YLength, box.ZLength))
        obj.Snaps, obj.TabStrainPercent = len(result.snaps), round(100 * result.strain, 2)
        obj.Notes = " ".join(result.warnings)
        for text in result.warnings:
            App.Console.PrintWarning(f"{obj.Label}: {text}\n")

    def uses(self, obj, part):
        return True

    # For the panel

    def shown(self, obj):
        fit = obj.FitStyle
        partial = {
            PERCENT: obj.CoveragePercent < 100, FROM_TOP: obj.CoveredHeight < obj.EntityHeight, FROM_BOTTOM: obj.OpenHeight.Value > 0,
        }[obj.Coverage]
        return {
            "CoveragePercent": obj.Coverage == PERCENT,
            "CoveredHeight": obj.Coverage == FROM_TOP,
            "OpenHeight": obj.Coverage == FROM_BOTTOM,
            "Ribs": fit != FRICTION,
            "RibSpacing": obj.Ribs or fit == FRICTION,
            "Grip": fit == FRICTION,
            **dict.fromkeys(("SnapCount", "SnapWidth", "SnapDepth"), fit == SNAP),
            "CutSlots": fit == SNAP and partial,
            **dict.fromkeys((p.name for p in HAT_SIZES), obj.RainHat),
            "LipWidth": obj.RainLip,
            "SnapHoods": obj.RainLip and fit == SNAP,
        }

    def enabled(self, obj):
        return {}

    def summary(self, obj):
        snaps = f", {counted(obj.Snaps, 'snap')}" if obj.Snaps else ""
        slots = "Print the hidden \"Parts with slots for the snaps\" instead of the originals. " if obj.CutShape.Solids else ""
        return f"Size {obj.Size}{snaps}. {slots}{obj.Notes}"


class CoverFeature(PartFeature):
    """First feature of the cover's Body."""

    def execute(self, obj):
        super().execute(obj)
        parameters.put(obj.getParentGeoFeatureGroup(), "Placement", obj.Case.Frame)


def direction(obj):
    """Towards where the cover comes from: up, or along the chosen line, whichever way is more upwards."""
    along = UP
    if obj.Direction and obj.Direction[0]:
        along = _along(obj.Direction[0], [s for s in obj.Direction[1] if s])
    return along * -1 if obj.Reversed else along


def _along(owner, subs):
    """The direction of a line, wherever it is in the document."""
    shape = source.in_place(owner)
    edges = [shape.getElement(subs[0].split(".")[-1])] if subs else shape.Edges
    if not edges or edges[0].ShapeType != "Edge" or edges[0].Curve.TypeId != "Part::GeomLine":
        raise CaseError("The direction must be a straight edge, or a sketch that starts with a line.")
    along = edges[0].tangentAt(edges[0].FirstParameter).normalize()
    main = along.z if abs(along.z) > 1e-6 else max(tuple(along), key=abs)
    return along * -1 if main < 0 else along


def direction_text(obj):
    """What the direction is, for the panel."""
    if not obj.Direction or not obj.Direction[0]:
        return "Vertical"
    owner, subs = obj.Direction
    return " of ".join([*(s.split(".")[-1] for s in subs[:1] if s), owner.Label])


def picked_line(selection):
    """(object, [edge]) for the first straight edge or whole sketch in a selection, or None."""
    for item in selection:
        for name, sub in zip(item.SubElementNames, item.SubObjects):
            if sub.ShapeType == "Edge" and sub.Curve.TypeId == "Part::GeomLine":
                return item.Object, [name]
        if not item.SubElementNames and item.Object.isDerivedFrom("Sketcher::SketchObject"):
            return item.Object, [""]
    return None


def is_own(cover, obj):
    """Whether something is part of the cover, which cannot depend on itself."""
    return obj == cover or cover in obj.OutListRecursive


def whole(obj):
    """The Body, if a feature inside it was picked."""
    group = obj.getParentGeoFeatureGroup()
    return group if group is not None and group.TypeId == "PartDesign::Body" else obj


def can_cover(obj):
    """Whether this may be a part or an assembly."""
    solid = obj.isDerivedFrom("App::GeoFeature") or obj.isDerivedFrom("App::Link")
    return solid and not obj.isDerivedFrom("Sketcher::SketchObject")


def create(doc, entity, line=None):
    """Create a cover for a part or assembly, slid on along line, (object, [edge name]), or from above.

    The document still needs a recompute."""
    group = doc.addObject("App::Part", "RainCover")
    group.Label = RainCover.TITLE
    cover = doc.addObject("App::FeaturePython", "CoverParameters")
    RainCover(cover)
    cover.Label = "Cover parameters"
    cover.Entity = entity
    if line:
        cover.Direction = line
    assembly.dress(cover, "ViewProviderCover")
    group.addObject(cover)
    body = doc.addObject("PartDesign::Body", "Cover")
    group.addObject(body)
    feature = body.newObject("PartDesign::FeaturePython", "CoverShell")
    CoverFeature(feature, cover, "Cover")
    body.Tip = feature
    cut = doc.addObject("Part::FeaturePython", "PartsWithSlots")
    Drawn(cut, cover, "Cut")
    cut.Label = "Parts with slots for the snaps"
    group.addObject(cut)
    for obj, provider, colour in ((feature, "ViewProviderPart", "Lid"), (body, None, "Lid"), (cut, "ViewProviderPart", "Clip")):
        assembly.dress(obj, provider, colour)
    cut.Visibility = False  # it is in the same place as the originals
    return cover
