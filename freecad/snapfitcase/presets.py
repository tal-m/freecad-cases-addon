# SPDX-License-Identifier: MIT
"""Openings for components from the library: connectors, lights, buttons, rotary encoders, displays and the user's own.

The sketch in the case is a copy of the library's.  Its origin is the component's middle, which the
sketch's AttachmentOffset puts in its place.
"""

import math
from dataclasses import dataclass

import FreeCAD as App
import Part

from . import library, openings
from .geometry.solids import UP, CaseError
from .wall_features import shell_of

ROTATIONS = ["0", "90", "180", "270"]


def about(sketch):
    """What to tell about a component's sizes."""
    found = library.components().get(sketch.Preset)
    return found.about if found else "This component is not in the library any more; its sketch stays as it is."


def position(sketch):
    at = sketch.AttachmentOffset.Base
    return at.x, at.y


def rotation(sketch):
    turn = sketch.AttachmentOffset.Rotation
    return round(math.degrees(turn.Angle) * (1 if turn.Axis.z > 0 else -1), 6) % 360


def place(sketch, x=None, y=None, degrees=None):
    """Move or turn a component; what is not given stays."""
    old = sketch.AttachmentOffset
    at = App.Vector(old.Base.x if x is None else x, old.Base.y if y is None else y, old.Base.z)
    sketch.AttachmentOffset = App.Placement(at, old.Rotation if degrees is None else App.Rotation(UP, degrees))


def apply(obj, name):
    """Give openings another component, with its settings, at the same place."""
    component = library.find(name)
    library.draw(obj.Sketch, component)
    obj.Sketch.Preset = name
    for key, value in component.settings.items():
        setattr(obj, key, value)


@dataclass
class Support:
    """What a new sketch goes on."""

    body: object
    attachment: tuple  # (object, name of its face)
    middle: object  # of the face


def support(obj, sub=""):
    """The Support at something selected, or None.

    obj: a plane or outline sketch of a case, or a Base or Lid with the name of a flat face."""
    body = obj if obj.TypeId == "PartDesign::Body" else obj.getParentGeoFeatureGroup()
    if shell_of(body) is None:
        return None
    known = planes(body)
    for plane, outline in known:
        if obj in (plane, outline):
            return _on_plane(body, plane, outline)
    if obj is body:
        obj = body.Tip
    sub = sub.split(".")[-1]
    if not sub.startswith("Face") or not hasattr(obj, "Shape") or "Preset" in obj.PropertiesList:
        return None
    face = obj.Shape.getElement(sub)
    if face.Surface.TypeId != "Part::GeomPlane":
        return None
    normal = face.normalAt(0, 0)
    for plane, outline in known:  # better: its origin is where that of the case's sketch is
        to = plane.Placement
        if to.Rotation.multVec(UP).dot(normal) > 1 - 1e-6 and abs(normal.dot(face.CenterOfMass - to.Base)) < 1e-4:
            return _on_plane(body, plane, outline)
    return Support(body, (obj, sub), face.CenterOfMass)


def planes(body):
    """[(plane, outline sketch)] of a case from a sketch."""
    outlines = {o.CaseFace: o for o in body.Group if "CaseFace" in o.PropertiesList}
    bases = {face + "Plane": outline for face, outline in outlines.items()}
    return [(o, bases[_base_name(o)]) for o in body.Group if o.TypeId == "PartDesign::Plane" and _base_name(o) in bases]


def _base_name(obj):
    """Without the number that FreeCAD adds for a second one in the document."""
    return obj.Name.rstrip("0123456789")


def _on_plane(body, plane, outline):
    lines = [shape.toShape() for shape, name in zip(outline.Geometry, outline.LineNames) if name.startswith("Outer")]
    return Support(body, (plane, ""), outline.Placement.multVec(Part.makeCompound(lines).BoundBox.Center))


def create(obj, sub="", name="USB-C socket"):
    """Cut a component's openings into a face.  The document still needs a recompute."""
    found, component = support(obj, sub), library.find(name)
    if not found:
        raise CaseError("Select a plane, an outline or a flat outside face of a case's Base or Lid.")
    sketch = found.body.newObject("Sketcher::SketchObject", "PresetSketch")
    sketch.AttachmentSupport, sketch.MapMode = [found.attachment], "FlatFace"
    sketch.recompute()
    sketch.addProperty("App::PropertyString", "Preset", "Component", "Which component of the library this was copied from")
    at = sketch.Placement.inverse().multVec(found.middle)
    x, y = round(at.x, 2), round(at.y, 2)
    on_plane, upright = found.attachment[1] == "", abs(sketch.Placement.Rotation.multVec(UP).z) < 0.5
    if component.to_board and on_plane and upright:
        y = -component.to_board  # on the side of the board that faces the bottom
    place(sketch, x, y)
    library.draw(sketch, component)
    sketch.recompute()
    result = openings.create(sketch)
    result.Label = name
    apply(result, name)
    return result
