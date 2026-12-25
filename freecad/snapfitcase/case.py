# SPDX-License-Identifier: MIT
"""Document objects: the parametric Case and the Bodies derived from it.

The Case object holds every parameter as a normal FreeCAD property, so formulas
and automatic recompute come from FreeCAD itself.  It computes all shapes once;
one PartDesign feature per Body then picks up its own part.
"""

import os

import FreeCAD as App
import Part

from . import geometry

V = App.Vector
ICONS = os.path.join(os.path.dirname(__file__), "icons")
CLOSURES = ["Snap tabs", "Separate clips", "Hooks and latches"]
SNAP, CLIPS, LATCHES = CLOSURES
LATCH_STYLES = ["Pull lip", "Flat"]
EXTRA_PART = {CLIPS: "Clip", LATCHES: "Latch"}  # what the Clip body holds

# name, type, group, default, description
PARAMETERS = [
    ("TotalHeight", "App::PropertyLength", "Case", 30.0,
     "Height of the enclosed volume, measured from the source plane"),
    ("SplitHeight", "App::PropertyLength", "Case", 15.0,
     "Distance from the source plane at which the case splits"),
    ("SideWallThickness", "App::PropertyLength", "Case", 2.0, "Side wall thickness"),
    ("BottomThickness", "App::PropertyLength", "Case", 1.2, "Bottom thickness"),
    ("TopThickness", "App::PropertyLength", "Case", 1.2, "Top thickness"),
    ("GasketThickness", "App::PropertyLength", "Case", 0.0,
     "Thickness of the closed gasket; zero for no gasket"),
    ("NozzleDiameter", "App::PropertyLength", "Printing", 0.4, "Nozzle diameter"),
    ("LayerHeight", "App::PropertyLength", "Printing", 0.2, "Layer height"),
    ("FitClearance", "App::PropertyLength", "Printing", 0.15,
     "Gap per side between mating parts. Raise it if parts bind, lower it if they are loose"),
    ("Closure", "App::PropertyEnumeration", "Closure", CLOSURES,
     "Snap tabs on the lid, separate slide-on clips, or hooks on one side with latches opposite"),
    ("TabWidth", "App::PropertyLength", "Closure", 12.0, "Width of each tab, clip or hook"),
    ("TabSpacing", "App::PropertyLength", "Closure", 40.0,
     "Approximate distance between tabs, clips or hooks"),
    ("SnapEngagement", "App::PropertyLength", "Closure", 0.4,
     "How far the snap or latch must flex to close. More holds harder"),
    ("HingeSide", "App::PropertyInteger", "Latches", 0,
     "Side with the hooks: 0 is the longest suitable side, 1 the next, and so on"),
    ("LatchCount", "App::PropertyInteger", "Latches", 1, "Number of latches opposite the hooks"),
    ("LatchStyle", "App::PropertyEnumeration", "Latches", LATCH_STYLES,
     "Pull lip: a lip that sticks out. Flat: level with its mounts, opened with a finger behind "
     "its lower end"),
    ("ScrewDiameter", "App::PropertyLength", "Latches", 3.0,
     "Nominal screw diameter, e.g. 2 for M2 or 3 for M3. Each latch takes two screws and nuts"),
    ("ScrewLength", "App::PropertyLength", "Latches", 16.0,
     "Screw length without the head. It sets the width of the latches"),
]
SHAPES = ("BaseShape", "LidShape", "GasketShape", "ClipShape")


# --------------------------------------------------------------------------
# Reading the source
# --------------------------------------------------------------------------


def _plane_frame(position, normal):
    """A frame on the plane that does not wander when the outline changes."""
    n = V(normal).normalize()
    return App.Placement(n * position.dot(n), App.Rotation(V(0, 0, 1), n))


def read_source(source, reverse):
    """Return (frame, closed wire in that frame, warnings)."""
    if not source or not source[0]:
        raise geometry.CaseError("No source shape is set.")
    obj, subs = source[0], [s for s in source[1] if s]
    shape = Part.getShape(obj).copy()
    placement = getattr(obj, "Placement", App.Placement())
    to_global = obj.getGlobalPlacement().multiply(placement.inverse())
    shape.Placement = to_global.multiply(shape.Placement)
    if shape.isNull():
        raise geometry.CaseError(f"{obj.Label} has no shape.")
    if obj.isDerivedFrom("Sketcher::SketchObject"):
        subs = []  # a sketch is always used whole

    picked = [shape.getElement(s.split(".")[-1]) for s in subs] or [shape]
    faces = [f for s in picked for f in s.Faces]
    warnings = []
    if faces:
        if len(faces) > 1:
            raise geometry.CaseError("Select a single flat face, or a sketch.")
        face = faces[0]
        if face.findPlane() is None:
            raise geometry.CaseError("The selected face is not flat.")
        wires = face.Wires
        u0, u1, v0, v1 = face.ParameterRange
        frame = _plane_frame(face.CenterOfMass, face.normalAt((u0 + u1) / 2, (v0 + v1) / 2))
    else:
        edges = [e for s in picked for e in s.Edges]
        if not edges:
            raise geometry.CaseError("The source has no edges.")
        plane = Part.makeCompound(edges).findPlane()
        if plane is None:
            raise geometry.CaseError("The source outline is not flat.")
        wires = [Part.Wire(group) for group in Part.sortEdges(edges)]
        n = V(plane.Axis)
        if max((n.x, n.y, n.z), key=abs) < 0:
            n = n * -1
        frame = _plane_frame(plane.Position, n)
    if obj.isDerivedFrom("Sketcher::SketchObject"):
        frame = obj.getGlobalPlacement()
    if reverse:
        frame = frame.multiply(App.Placement(V(), App.Rotation(V(1, 0, 0), 180)))

    if any(not w.isClosed() for w in wires):
        raise geometry.CaseError("The source outline is not closed.")
    wires.sort(key=lambda w: Part.Face(w).Area, reverse=True)
    outer = wires[0]
    if len(wires) > 1:
        area = Part.Face(outer)
        for w in wires[1:]:
            inside = area.common(Part.Face(w))
            if inside.Area < 0.999 * Part.Face(w).Area:
                raise geometry.CaseError("The source has several separate outlines; use one.")
        warnings.append("Holes inside the outline are ignored.")
    local = outer.copy()
    local.Placement = frame.inverse().multiply(local.Placement)
    return frame, local, warnings


# --------------------------------------------------------------------------
# Proxies
# --------------------------------------------------------------------------


class Case:
    def __init__(self, obj):
        obj.Proxy = self
        self._add_properties(obj)
        # A formula by default: change or clear it like any other.
        obj.setExpression("SnapEngagement", "NozzleDiameter")

    def _add_properties(self, obj):
        def add(kind, name, group, text, mode=0):
            if name in obj.PropertiesList:
                return False
            obj.addProperty(kind, name, group, text, mode)
            return True

        read_only, hidden = 1, 4
        add("App::PropertyLinkSubGlobal", "Source", "Case",
            "Sketch, face or closed edges giving the inner outline")
        add("App::PropertyBool", "Reversed", "Case", "Build on the other side of the source plane")
        for name, kind, group, default, text in PARAMETERS:
            if add(kind, name, group, text):
                setattr(obj, name, default)
        add("App::PropertyInteger", "TabCount", "Result", "Number of tabs, clips or latches", read_only)
        add("App::PropertyString", "Hardware", "Result", "Screws and nuts to buy", read_only)
        add("App::PropertyFloat", "TabStrainPercent", "Result",
            "Estimated peak strain in a tab when it snaps", read_only)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", read_only)
        for name in SHAPES:
            add("Part::PropertyPartShape", name, "Internal", "", hidden)
        add("App::PropertyPlacement", "Frame", "Internal", "", hidden)
        add("App::PropertyPlacement", "ClipPlacement", "Internal", "", hidden)
        add("App::PropertyPlacementList", "ClipPlacements", "Internal", "", hidden)

    def onDocumentRestored(self, obj):
        self._add_properties(obj)
        if obj.getEnumerationsOfProperty("Closure") != CLOSURES:  # saved by an older version
            current = obj.Closure
            obj.Closure = CLOSURES
            obj.Closure = current

    def execute(self, obj):
        frame, wire, warnings = read_source(obj.Source, obj.Reversed)
        result = geometry.build(
            wire,
            geometry.Params(
                total_height=obj.TotalHeight.Value,
                split_height=obj.SplitHeight.Value,
                nozzle=obj.NozzleDiameter.Value,
                layer=obj.LayerHeight.Value,
                side=obj.SideWallThickness.Value,
                bottom=obj.BottomThickness.Value,
                top=obj.TopThickness.Value,
                gasket=obj.GasketThickness.Value,
                clearance=obj.FitClearance.Value,
                engagement=obj.SnapEngagement.Value,
                tab_width=obj.TabWidth.Value,
                tab_spacing=obj.TabSpacing.Value,
                clips=obj.Closure == CLIPS,
                hooks=obj.Closure == LATCHES,
                hinge_side=obj.HingeSide,
                latch_count=obj.LatchCount,
                flat_latch=obj.LatchStyle == LATCH_STYLES[1],
                screw_diameter=obj.ScrewDiameter.Value,
                screw_length=obj.ScrewLength.Value,
            ),
        )
        obj.Frame = frame
        obj.BaseShape = result.base
        obj.LidShape = result.lid
        obj.GasketShape = result.gasket
        obj.ClipShape = result.clip
        obj.ClipPlacements = result.clip_placements
        obj.ClipPlacement = result.clip_placements[0]
        obj.TabCount = len(result.tabs)
        obj.Hardware = result.hardware
        obj.TabStrainPercent = round(100 * result.strain, 2)
        warnings += result.warnings
        notes = " ".join(warnings)
        if notes and notes != obj.Notes:
            App.Console.PrintWarning(f"{obj.Label}: {notes}\n")
        obj.Notes = notes

    def dumps(self):
        return None

    def loads(self, state):
        return None


def in_use(case, part):
    if part == "Gasket":
        return case.GasketThickness.Value > 0
    if part == "Clip":
        return case.Closure in EXTRA_PART
    return True


def _follow_use(obj, target):
    """Show or hide a part when it starts or stops being used, and only then,
    so that hiding a part by hand is respected."""
    used = in_use(obj.Case, obj.Part)
    if obj.Part == "Clip" and used and target is not None:
        # The same body holds clips or latches; keep its name right unless the user renamed it.
        name = EXTRA_PART[obj.Case.Closure]
        plural = {"Clip": "clips", "Latch": "latches"}
        labels = {n: n if target is not obj else f"Other {plural[n]} (display only)" for n in plural}
        if target.Label in labels.values() and target.Label != labels[name]:
            target.Label = labels[name]
    if used != obj.InUse:
        obj.InUse = used
        if App.GuiUp and target is not None and target.ViewObject:
            target.ViewObject.Visibility = used


class PartFeature:
    """First feature of a Body; more PartDesign features can follow it."""

    def __init__(self, obj, case, part):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyString", "Part", "Case", "Which part of the case", 1)
        obj.addProperty("App::PropertyBool", "InUse", "Case", "Needed with these parameters", 1)
        obj.Case, obj.Part, obj.InUse = case, part, True

    def execute(self, obj):
        obj.Shape = getattr(obj.Case, obj.Part + "Shape").copy()
        _follow_use(obj, obj.getParentGeoFeatureGroup())

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ClipCopies:
    """Shows the clip Body at the remaining positions. For display, not for printing."""

    def __init__(self, obj, case, body):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyLinkGlobal", "Clip", "Case", "The Body to repeat")
        obj.addProperty("App::PropertyString", "Part", "Case", "", 1)
        obj.addProperty("App::PropertyBool", "InUse", "Case", "", 1)
        obj.Case, obj.Clip, obj.Part, obj.InUse = case, body, "Clip", True

    def execute(self, obj):
        copies = []
        if in_use(obj.Case, "Clip"):
            local = obj.Clip.Tip.Shape
            for placement in obj.Case.ClipPlacements[1:]:
                s = local.copy()
                s.Placement = placement.multiply(s.Placement)
                copies.append(s)
        obj.Shape = Part.makeCompound(copies) if copies else Part.Shape()
        _follow_use(obj, obj)

    def dumps(self):
        return None

    def loads(self, state):
        return None


# --------------------------------------------------------------------------
# Building the document structure
# --------------------------------------------------------------------------

COLOURS = {
    "Base": (0.30, 0.47, 0.66),
    "Lid": (0.55, 0.70, 0.84),
    "Gasket": (0.20, 0.20, 0.22),
    "Clip": (0.93, 0.55, 0.23),
}


def create(doc, obj, subs=()):
    """Create a case from a source object and optional sub-element names.

    Returns the Case.  The document still needs a recompute.
    """
    import JointObject

    asm = doc.addObject("Assembly::AssemblyObject", "SnapFitAssembly")
    asm.Type = "Assembly"
    asm.Label = "Snap-fit case"
    joints = asm.newObject("Assembly::JointGroup", "Joints")

    case = doc.addObject("App::FeaturePython", "SnapFitCase")
    Case(case)
    case.Label = "Case parameters"
    case.Source = (obj, list(subs) or [""])
    asm.addObject(case)
    asm.setExpression("Placement", f"{case.Name}.Frame")

    bodies = {}
    for part in ("Base", "Lid", "Gasket", "Clip"):
        body = doc.addObject("PartDesign::Body", part)
        body.Label = part
        asm.addObject(body)
        feature = body.newObject("PartDesign::FeaturePython", part + "Shell")
        PartFeature(feature, case, part)
        body.Tip = feature
        bodies[part] = body
    bodies["Clip"].setExpression("Placement", f"{case.Name}.ClipPlacement")
    copies = doc.addObject("Part::FeaturePython", "OtherClips")
    copies.Label = "Other clips (display only)"
    ClipCopies(copies, case, bodies["Clip"])
    asm.addObject(copies)

    if App.GuiUp:
        from . import gui

        gui.ViewProviderCase(case.ViewObject)
        for part, body in bodies.items():
            gui.ViewProviderPart(body.Tip.ViewObject)
            body.ViewObject.ShapeAppearance = App.Material(DiffuseColor=COLOURS[part])
            body.Tip.ViewObject.ShapeAppearance = App.Material(DiffuseColor=COLOURS[part])
        copies.ViewObject.Proxy = 0
        copies.ViewObject.ShapeAppearance = App.Material(DiffuseColor=COLOURS["Clip"])

    ground = joints.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(ground, bodies["Base"])
    fixed = []
    for part in ("Lid", "Gasket"):
        joint = joints.newObject("App::FeaturePython", part + "Fixed")
        JointObject.Joint(joint, 0)
        joint.Label = part + " fixed"
        # Referring to origins, which never move, instead of faces, which do.
        # Not via the assembly: that would make it depend on its own content.
        joint.Reference1 = [bodies["Base"], ["", ""]]
        joint.Reference2 = [bodies[part], ["", ""]]
        fixed.append(joint)
    if App.GuiUp:
        JointObject.ViewProviderGroundedJoint(ground.ViewObject)
        for joint in fixed:
            JointObject.ViewProviderJoint(joint.ViewObject)
            joint.ViewObject.Visibility = False
    return case
