# SPDX-License-Identifier: MIT
"""The assembly of a case: a Body for each part to print, and shapes that are only to look at."""

import FreeCAD as App

from . import joints
from .case import CASE_GONE, Proxy, in_words, without_number
from .geometry.basics.solids import need
from .parameters import READ_ONLY

COLOURS = {
    "Base": (0.30, 0.47, 0.66),
    "Lid": (0.55, 0.70, 0.84),
    "BatteryLid": (0.55, 0.70, 0.84),
    "Gasket": (0.20, 0.20, 0.22),
    "Clip": (0.93, 0.55, 0.23),
    "Tray": (0.62, 0.74, 0.55),
    "Spacers": (0.93, 0.55, 0.23),
    "LatchPrint": (0.93, 0.55, 0.23),
    "Contents": (0.80, 0.68, 0.38),
}


class _Part(Proxy):
    """Takes its shape from a case."""

    def __init__(self, obj, case, part):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyString", "Part", "Case", "Which part of the case", READ_ONLY)
        obj.Case, obj.Part = case, part

    def execute(self, obj):
        need(obj.Case, CASE_GONE)
        obj.Shape = getattr(obj.Case, obj.Part + "Shape").copy()


class PartFeature(_Part):
    """First feature of a Body; more PartDesign features can follow it."""

    def __init__(self, obj, case, part):
        super().__init__(obj, case, part)
        obj.addProperty("App::PropertyBool", "InUse", "Case", "Needed with these parameters", READ_ONLY)
        obj.InUse = True

    def execute(self, obj):
        super().execute(obj)
        case, body = obj.Case, obj.getParentGeoFeatureGroup()
        name = case.Proxy.clip_name(case) if obj.Part == "Clip" else None
        # The same body holds clips or latches; keep its name right unless the user renamed it.
        if name and body is not None and without_number(body.Label) in joints.CLIP_NAMES and without_number(body.Label) != name:
            body.Label = name
        follow_use(obj, body, case.Proxy.uses(case, obj.Part))
        joints.close(case, obj.Part)


class Drawn(_Part):
    """Shapes in place in the case that are not Bodies: spacers, and what to look at."""

    def execute(self, obj):
        super().execute(obj)
        obj.Placement = obj.Case.Frame
        there = bool(obj.Shape.Solids)
        if App.GuiUp and obj.ViewObject and obj.ViewObject.ShowInTree != there:
            obj.ViewObject.ShowInTree = there


def follow_use(obj, body, used):
    """Show or hide the Body of an object with InUse, also in the tree, when it starts or stops being used, and only then,
    so that hiding a part by hand is respected."""
    if used != obj.InUse:
        obj.InUse = used
        if App.GuiUp and body is not None and body.ViewObject:
            body.ViewObject.Visibility = body.ViewObject.ShowInTree = used


def dress(obj, provider, colour=None):
    """Give an object one of the view providers in views.py, and the colour of a part."""
    if App.GuiUp:
        from . import views

        if provider:
            getattr(views, provider)(obj.ViewObject)
        if colour:
            obj.ViewObject.ShapeAppearance = App.Material(DiffuseColor=COLOURS[colour])


def new_body(group, name, label, make, provider, colour):
    """A Body in an assembly or group, whose first feature gets its proxy by make(feature)."""
    body = group.Document.addObject("PartDesign::Body", name)
    group.addObject(body)
    feature = body.newObject("PartDesign::FeaturePython", name + "Shell")
    make(feature)
    body.Tip, body.Label = feature, label
    dress(feature, provider, colour)
    dress(body, None, colour)
    return body


def new_case(doc, proxy, name, provider):
    """A case object without its assembly."""
    case = doc.addObject("App::FeaturePython", name)
    proxy(case)
    case.Label = f"{proxy.TITLE} parameters"
    dress(case, provider)
    return case


def assemble(case, name):
    """Put a case in a new assembly with its bodies and joints; returns {part: Body}."""
    doc = case.Document
    assembly = doc.addObject("Assembly::AssemblyObject", name)
    assembly.Type = "Assembly"
    assembly.Label = case.Proxy.TITLE
    group = assembly.newObject("Assembly::JointGroup", "Joints")
    assembly.addObject(case)

    bodies = {
        part: new_body(assembly, part, in_words(part), lambda feature, part=part: PartFeature(feature, case, part), "ViewProviderPart", part)
        for part in case.Proxy.PARTS
    }
    joints.add_ground(group, bodies["Base"])
    for part in ("Gasket", "Tray"):
        if part in bodies:
            joints.add_fixed(group, part, bodies["Base"], bodies[part])
    for part in (*case.Proxy.LIDS, "Clip"):
        joints.add_moving(group, part + "Joint", part, 0, bodies["Base"], bodies[part])
    return bodies


def draw(case, name, part, label, shown=True):
    """Put one of a case's MORE_SHAPES in its assembly."""
    obj = case.Document.addObject("Part::FeaturePython", name)
    Drawn(obj, case, part)
    obj.Label = label
    case.getParentGeoFeatureGroup().addObject(obj)
    dress(obj, "ViewProviderContents" if part == "Contents" else "ViewProviderPart", part)
    if App.GuiUp and not shown:
        obj.ViewObject.Visibility = False
