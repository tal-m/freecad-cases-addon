# SPDX-License-Identifier: MIT
"""Document objects: the parametric Case and the Bodies derived from it.

The Case object holds every parameter as a normal FreeCAD property, so formulas
and automatic recompute come from FreeCAD itself.  It computes all shapes once;
one PartDesign feature per Body then picks up its own part.
"""

import os

import FreeCAD as App
import Part

from . import geometry, naming

V = App.Vector
ICONS = os.path.join(os.path.dirname(__file__), "icons")
CLOSURES = ["Snap tabs", "Separate clips", "Hooks and latches", "Hinge and spring catch"]
SNAP, CLIPS, LATCHES, SPRINGS = CLOSURES
HINGED = (LATCHES, SPRINGS)
HINGES = ["Hooks", "Slots"]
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
     "Snap tabs on the lid, separate slide-on clips, or a hinge on one side with latches or spring "
     "catches opposite"),
    ("TabWidth", "App::PropertyLength", "Closure", 12.0, "Width of each tab, clip or hook"),
    ("TabSpacing", "App::PropertyLength", "Closure", 40.0,
     "Approximate distance between tabs, clips or hooks"),
    ("SnapEngagement", "App::PropertyLength", "Closure", 0.4,
     "How far the snap or latch must flex to close. More holds harder"),
    ("HingeSide", "App::PropertyInteger", "Latches", 0,
     "Side with the hinge: 0 is the longest suitable side, 1 the next, and so on"),
    ("HingeStyle", "App::PropertyEnumeration", "Latches", HINGES,
     "Hooks: on the lid, under ledges on the base. Slots: tabs on the lid go into slots behind it; "
     "they stick out less, but the lid's back wall tips up to 2 mm into the case as it opens"),
    ("LatchCount", "App::PropertyInteger", "Latches", 1,
     "Number of latches or spring catches opposite the hinge"),
    ("LatchStyle", "App::PropertyEnumeration", "Latches", LATCH_STYLES,
     "Pull lip: a lip that sticks out. Flat: level with its mounts, opened with a finger behind "
     "its lower end"),
    ("ScrewDiameter", "App::PropertyLength", "Latches", 3.0,
     "Nominal screw diameter, e.g. 2 for M2 or 3 for M3. Each latch takes two screws and nuts"),
    ("ScrewLength", "App::PropertyLength", "Latches", 16.0,
     "Screw length without the head. It sets the width of the latches"),
    ("NutClearance", "App::PropertyLength", "Latches", 0.15,
     "Gap per side around the nuts. Raise it if they are hard to push in, lower it if they fall out"),
    ("TeardropHoles", "App::PropertyBool", "Latches", True,
     "Point the screw holes, and a corner of the nut pockets, in each part's printing direction, "
     "instead of ending them in a short bridge"),
]
# What a case saved before the parameter existed gets, so that it does not change.
FOR_OLD_FILES = {"TeardropHoles": False}
SHAPES = ("BaseShape", "LidShape", "GasketShape", "ClipShape")


# --------------------------------------------------------------------------
# Reading the source
# --------------------------------------------------------------------------


def _plane_frame(position, normal):
    """A frame on the plane that does not wander when the outline changes."""
    n = V(normal).normalize()
    return App.Placement(n * position.dot(n), App.Rotation(V(0, 0, 1), n))


def read_source(source, reverse):
    """Return (frame, closed wire in that frame, its named edges, warnings)."""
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
    return frame, local, naming.edge_names(shape, frame.inverse()), warnings


# --------------------------------------------------------------------------
# Proxies
# --------------------------------------------------------------------------


class Case:
    """A case around an outline.  BatteryCase shares everything but the parameters."""

    PARAMETERS = PARAMETERS

    @staticmethod
    def extra_part(obj):
        """What the Clip body holds: "Clip", "Latch", or None if it is not used."""
        return EXTRA_PART.get(obj.Closure)

    @staticmethod
    def hinged(obj):
        return obj.Closure in HINGED

    @staticmethod
    def uses(obj, part):
        """Whether the Lid or the Gasket is needed."""
        return part == "Lid" or obj.GasketThickness.Value > 0

    def __init__(self, obj):
        obj.Proxy = self
        self._add_properties(obj)
        # Formulas by default: change or clear them like any other.
        obj.setExpression("SnapEngagement", "NozzleDiameter")

    def _add_properties(self, obj, restored=False):
        def add(kind, name, group, text, mode=0):
            if name in obj.PropertiesList:
                return False
            obj.addProperty(kind, name, group, text, mode)
            return True

        read_only = 1
        add("App::PropertyLinkSubGlobal", "Source", "Case",
            "Sketch, face or closed edges giving the inner outline")
        add("App::PropertyBool", "Reversed", "Case", "Build on the other side of the source plane")
        for name, kind, group, default, text in PARAMETERS:
            if add(kind, name, group, text):
                setattr(obj, name, FOR_OLD_FILES.get(name, default) if restored else default)
                if name == "NutClearance":
                    obj.setExpression(name, "FitClearance")
        add("App::PropertyInteger", "TabCount", "Result", "Number of tabs, clips, latches or spring catches", read_only)
        self._add_results(add)

    @staticmethod
    def _add_results(add):
        read_only, hidden = 1, 4
        add("App::PropertyString", "Hardware", "Result", "Screws and nuts to buy", read_only)
        add("App::PropertyFloat", "TabStrainPercent", "Result",
            "Estimated peak strain in a tab when it snaps", read_only)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", read_only)
        for name in SHAPES:
            add("Part::PropertyPartShape", name, "Internal", "", hidden)
        add("App::PropertyPlacement", "Frame", "Internal", "", hidden)
        add("App::PropertyPlacement", "ClipPlacement", "Internal", "", hidden)
        add("App::PropertyPlacementList", "ClipPlacements", "Internal", "", hidden)
        add("App::PropertyPlacement", "LidMotion", "Internal", "", hidden)
        add("App::PropertyAngle", "LidAngle", "Internal", "", hidden)
        add("App::PropertyPlacement", "ClipMotion", "Internal", "", hidden)

    def onDocumentRestored(self, obj):
        self._add_properties(obj, restored=True)
        if obj.getEnumerationsOfProperty("Closure") != CLOSURES:  # saved by an older version
            current = obj.Closure
            obj.Closure = CLOSURES
            obj.Closure = current

    def execute(self, obj):
        frame, wire, sources, warnings = read_source(obj.Source, obj.Reversed)
        params = geometry.Params(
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
            hooks=obj.Closure in HINGED,
            slots=obj.HingeStyle == HINGES[1],
            spring=obj.Closure == SPRINGS,
            hinge_side=obj.HingeSide,
            latch_count=obj.LatchCount,
            flat_latch=obj.LatchStyle == LATCH_STYLES[1],
            screw_diameter=obj.ScrewDiameter.Value,
            screw_length=obj.ScrewLength.Value,
            nut_clearance=obj.NutClearance.Value,
            teardrop=obj.TeardropHoles,
        )
        result = geometry.build(wire, params)
        obj.Frame = frame
        obj.TabCount = len(result.tabs)
        self._store(obj, result, warnings, naming.for_outline(result, params, geometry.Outline(wire), sources))

    @staticmethod
    def _store(obj, result, warnings, names):
        for name in SHAPES:
            part = name.removesuffix("Shape").lower()
            shape = getattr(result, part)
            shape.ElementMap = names[part]  # so that sketches stay on their faces
            setattr(obj, name, shape)
        obj.ClipPlacements = result.clip_placements
        obj.ClipPlacement = result.clip_placements[0]
        obj.LidMotion = result.lid_motion
        obj.LidAngle = result.lid_angle
        obj.ClipMotion = result.clip_motion
        obj.Hardware = result.hardware
        obj.TabStrainPercent = round(100 * result.strain, 2)
        notes = " ".join(warnings + result.warnings)
        if notes and notes != obj.Notes:
            App.Console.PrintWarning(f"{obj.Label}: {notes}\n")
        obj.Notes = notes

    def dumps(self):
        return None

    def loads(self, state):
        return None


def in_use(case, part):
    if part in ("Lid", "Gasket"):
        return case.Proxy.uses(case, part)
    if part == "Clip":
        return case.Proxy.extra_part(case) is not None
    return True


def _follow_use(obj, target):
    """Show or hide a part when it starts or stops being used, and only then,
    so that hiding a part by hand is respected."""
    used = in_use(obj.Case, obj.Part)
    if obj.Part == "Clip" and used and target is not None:
        # The same body holds clips or latches; keep its name right unless the user renamed it.
        name = obj.Case.Proxy.extra_part(obj.Case)
        if target.Label in EXTRA_PART.values() and target.Label != name:
            target.Label = name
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
        _close(obj.Case, obj.Part)

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ClipCopies:
    """The further clips in files saved before version 0.4; arrange() replaces it."""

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
# Moving parts
# --------------------------------------------------------------------------

LATCH_ANGLE = 100.0  # how far a latch turns before it meets the lid
FIXED, REVOLUTE, SLIDER = "Fixed", "Revolute", "Slider"


def _structure(case):
    """(assembly, joint group, {part: Body}, {index: moving clip}, {(part, index): joint})"""
    asm = case.getParentGeoFeatureGroup()
    if asm is None:
        return None
    members = asm.Group
    group = next((o for o in members if o.TypeId == "Assembly::JointGroup"), None)
    if group is None:
        return None
    bodies = {}
    for body in members:
        if body.TypeId == "PartDesign::Body":
            for o in body.Group:
                if "Case" in o.PropertiesList and "Part" in o.PropertiesList and o.Case == case:
                    bodies[o.Part] = body
    if not {"Base", "Lid", "Gasket", "Clip"} <= set(bodies):
        return None
    clips = {
        o.CaseIndex: o
        for o in members
        if o.TypeId == "App::Link" and "CaseIndex" in o.PropertiesList
    }
    clips[0] = bodies["Clip"]
    joints = {
        (o.CasePart, o.CaseIndex): o for o in group.Group if "CaseIndex" in o.PropertiesList
    }
    return asm, group, bodies, clips, joints


def _put(obj, name, value):
    """Set a property only if it changes, so that nothing is recomputed needlessly."""
    old = getattr(obj, name)
    if isinstance(value, App.Placement):
        same = old.isSame(value, 1e-9)
    elif isinstance(value, float):
        same = abs(old.Value - value) < 1e-9
    else:
        same = old == value
    if not same:
        setattr(obj, name, value)
    return not same


def _set_joint(joint, kind, at, motion, angle):
    _put(joint, "JointType", kind)
    _put(joint, "Placement1", at.multiply(motion))
    _put(joint, "Placement2", motion)
    _put(joint, "AngleMax", angle)


def _has_formula(obj, name):
    return any(path.lstrip(".") == name for path, _ in obj.ExpressionEngine)


def _close(case, part):
    """After the case has changed, close it and tell the joints where they are now."""
    found = _structure(case)
    if found is None:
        return
    asm, _group, bodies, clips, joints = found
    if _has_formula(asm, "Placement"):
        return  # from before version 0.4, not arranged yet
    hinged, latches = case.Proxy.hinged(case), case.Proxy.extra_part(case) == "Latch"
    if part != "Clip":
        # The parts carry the sketch's placement, not the assembly: FreeCAD 26.3 cannot drag
        # parts properly in an assembly that is itself rotated.
        _put(bodies[part], "Placement", case.Frame)
        if part == "Lid" and ("Lid", 0) in joints:
            kind = REVOLUTE if hinged else SLIDER
            angle = case.LidAngle.Value if hinged else 0.0
            _set_joint(joints["Lid", 0], kind, App.Placement(), case.LidMotion, angle)
        return
    for i, placement in enumerate(case.ClipPlacements):
        if i in clips:
            _put(clips[i], "Placement", case.Frame.multiply(placement))
        if ("Clip", i) in joints:
            kind = REVOLUTE if latches else SLIDER
            _set_joint(joints["Clip", i], kind, placement, case.ClipMotion, LATCH_ANGLE)


def _new_joint(group, name, part, index, body1, body2):
    import JointObject

    joint = group.newObject("App::FeaturePython", name)
    JointObject.Joint(joint, JointObject.JointTypes.index(SLIDER))
    joint.addProperty("App::PropertyString", "CasePart", "Case", "The part this moves", 4)
    joint.addProperty("App::PropertyInteger", "CaseIndex", "Case", "", 4)
    joint.CasePart, joint.CaseIndex = part, index
    # The connectors are set from the case, not from faces, whose names change.
    joint.Detach1 = joint.Detach2 = True
    # Not via the assembly: that would make it depend on its own content.
    joint.Reference1 = [body1, ["", ""]]
    joint.Reference2 = [body2, ["", ""]]
    # A slider uses the length limit and a hinge the angles.
    joint.LengthMin, joint.EnableLengthMin = 0, True
    joint.AngleMin, joint.EnableAngleMin, joint.EnableAngleMax = 0, True, True
    if App.GuiUp:
        JointObject.ViewProviderJoint(joint.ViewObject)
        joint.ViewObject.Visibility = False
    return joint


def arrange(case):
    """Match the moving parts and joints to the case.  Returns whether anything changed.

    A recompute cannot add or remove objects, so this is done after it, and another recompute
    is needed if it returns True.  In the GUI both happen by themselves.
    """
    found = _structure(case)
    if found is None or not case.isValid() or not case.ClipPlacements:
        return False
    asm, group, bodies, clips, joints = found
    doc = case.Document
    changed = False

    # Files from before version 0.4
    for o in list(asm.Group):
        if isinstance(getattr(o, "Proxy", None), ClipCopies):
            doc.removeObject(o.Name)
            changed = True
    for o in (asm, bodies["Clip"]):
        if _has_formula(o, "Placement"):
            o.setExpression("Placement", None)
            changed = True
    _put(asm, "Placement", App.Placement())
    if ("Lid", 0) not in joints:
        for o in list(group.Group):
            if getattr(o, "JointType", "") == FIXED and o.Reference2 and o.Reference2[0] == bodies["Lid"]:
                doc.removeObject(o.Name)
        _new_joint(group, "LidJoint", "Lid", 0, bodies["Base"], bodies["Lid"])
        changed = True

    used = in_use(case, "Clip")
    name = case.Proxy.extra_part(case) or "Clip"
    latches = name == "Latch"
    count = len(case.ClipPlacements) if used else 1
    for i in sorted(set(clips) | {i for part, i in joints if part == "Clip"}):
        if i >= count:
            for o in (joints.pop(("Clip", i), None), clips.pop(i, None)):
                if o is not None:
                    doc.removeObject(o.Name)
            changed = True
    for i in range(1, count):
        if i not in clips:
            link = doc.addObject("App::Link", "ClipCopy")
            link.LinkedObject = bodies["Clip"]
            link.addProperty("App::PropertyInteger", "CaseIndex", "Case", "", 4)
            link.CaseIndex = i
            link.Label = f"{name} {i + 1}"
            asm.addObject(link)
            clips[i] = link
            changed = True
        elif clips[i].Label in [f"{n} {i + 1}" for n in EXTRA_PART.values() if n != name]:
            clips[i].Label = f"{name} {i + 1}"
    # Clips slide on the base; latches turn on the lid and go with it.
    carrier = bodies["Lid" if latches else "Base"]
    for i in range(count):
        joint = joints.get(("Clip", i))
        if joint is None:
            joint = _new_joint(group, "ClipJoint", "Clip", i, carrier, clips[i])
            changed = True
        elif joint.Reference1[0] != carrier:
            joint.Reference1 = [carrier, ["", ""]]
            changed = True
    if changed:
        for part in bodies:
            _close(case, part)
    for (part, i), joint in _structure(case)[4].items():
        turns = case.Proxy.hinged(case) if part == "Lid" else latches
        label = f"{'Lid' if part == 'Lid' else name + ' ' + str(i + 1)} {'hinge' if turns else 'slide'}"
        if joint.Label != label:
            joint.Label = label
    return changed


def update(doc):
    """Recompute and arrange every case in the document."""
    doc.recompute()
    cases = [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), Case)]
    if any([arrange(c) for c in cases]):
        doc.recompute()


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

    Returns the Case.  The document still needs a recompute, or update() to also add the
    further clips or latches.
    """
    case = doc.addObject("App::FeaturePython", "SnapFitCase")
    Case(case)
    case.Label = "Case parameters"
    case.Source = (obj, list(subs) or [""])
    assemble(case, "SnapFitAssembly", "Snap-fit case")
    return case


def assemble(case, name, label):
    """Put a case in a new assembly with its bodies and joints."""
    import JointObject

    doc = case.Document
    asm = doc.addObject("Assembly::AssemblyObject", name)
    asm.Type = "Assembly"
    asm.Label = label
    joints = asm.newObject("Assembly::JointGroup", "Joints")
    asm.addObject(case)

    bodies = {}
    for part in ("Base", "Lid", "Gasket", "Clip"):
        body = doc.addObject("PartDesign::Body", part)
        body.Label = part
        asm.addObject(body)
        feature = body.newObject("PartDesign::FeaturePython", part + "Shell")
        PartFeature(feature, case, part)
        body.Tip = feature
        bodies[part] = body

    if App.GuiUp:
        from . import gui

        gui.ViewProviderCase(case.ViewObject)
        for part, body in bodies.items():
            gui.ViewProviderPart(body.Tip.ViewObject)
            body.ViewObject.ShapeAppearance = App.Material(DiffuseColor=COLOURS[part])
            body.Tip.ViewObject.ShapeAppearance = App.Material(DiffuseColor=COLOURS[part])

    ground = joints.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(ground, bodies["Base"])
    gasket = joints.newObject("App::FeaturePython", "GasketFixed")
    JointObject.Joint(gasket, 0)
    gasket.Label = "Gasket fixed"
    # Referring to origins, which never move, instead of faces, which do.
    gasket.Reference1 = [bodies["Base"], ["", ""]]
    gasket.Reference2 = [bodies["Gasket"], ["", ""]]
    if App.GuiUp:
        JointObject.ViewProviderGroundedJoint(ground.ViewObject)
        JointObject.ViewProviderJoint(gasket.ViewObject)
        gasket.ViewObject.Visibility = False
    _new_joint(joints, "LidJoint", "Lid", 0, bodies["Base"], bodies["Lid"])
    _new_joint(joints, "ClipJoint", "Clip", 0, bodies["Base"], bodies["Clip"])
    return asm
