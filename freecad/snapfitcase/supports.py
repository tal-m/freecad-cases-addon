# SPDX-License-Identifier: MIT
"""Where on a wall of a case something goes: a plane of the case, or else a face of its Base or Lid."""

from dataclasses import dataclass

import FreeCAD as App
import Part

from .case import without_number
from .geometry.basics.solids import UP
from .picking import element, flat_face
from .wall_features import shell_of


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
    face = flat_face(obj, sub)
    if face is None or "Preset" in obj.PropertiesList:
        return None
    normal = face.normalAt(0, 0)
    for plane, outline in known:  # better: its origin is where that of the case's sketch is
        to = plane.Placement
        if to.Rotation.multVec(UP).dot(normal) > 1 - 1e-6 and abs(normal.dot(face.CenterOfMass - to.Base)) < 1e-4:
            return _on_plane(body, plane, outline)
    return Support(body, (obj, element(sub)), face.CenterOfMass)


def planes(body):
    """[(plane, outline sketch)] of a case from a sketch."""
    outlines = {o.CaseFace: o for o in body.Group if "CaseFace" in o.PropertiesList}
    bases = {face + "Plane": outline for face, outline in outlines.items()}
    return [(o, bases[without_number(o.Name)]) for o in body.Group if o.TypeId == "PartDesign::Plane" and without_number(o.Name) in bases]


def _on_plane(body, plane, outline):
    lines = [shape.toShape() for shape, name in zip(outline.Geometry, outline.LineNames) if name.startswith("Outer")]
    return Support(body, (plane, ""), outline.Placement.multVec(Part.makeCompound(lines).BoundBox.Center))


def plane_behind(support):
    """The case's plane on the outside of the wall if its inside was selected: planes follow the case better than faces."""
    if not support.attachment[1]:
        return None
    frame = wall_frame((support.attachment[0], [support.attachment[1]]))
    normal, found = frame.Rotation.multVec(UP), []
    for plane, _outline in planes(support.body):
        out = plane.Placement.Rotation.multVec(UP)
        behind = out.dot(plane.Placement.Base - frame.Base)
        if out.dot(normal) < -1 + 1e-6 and 0.1 < behind < 12:
            found.append((behind, plane.Name, plane))
    return (min(found)[2], "") if found else None


def wall_frame(link):
    """A placement on a plane or flat face, with Z along its normal."""
    obj, (sub, *_more) = link
    if not sub:
        return obj.Placement
    face = obj.Shape.getElement(element(sub))
    return App.Placement(face.CenterOfMass, App.Rotation(UP, face.normalAt(0, 0)))
