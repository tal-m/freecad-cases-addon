# SPDX-License-Identifier: MIT
"""What was selected in the 3D view or the tree."""

import FreeCAD as App


def element(sub):
    """Its own name, without the objects that it is in: Face3"""
    return sub.split(".")[-1]


def whole(obj):
    """The Body, if a feature inside it was picked."""
    group = obj.getParentGeoFeatureGroup()
    return group if group is not None and group.TypeId == "PartDesign::Body" else obj


def is_thing(obj):
    """Whether this may be a part or an assembly."""
    solid = obj.isDerivedFrom("App::GeoFeature") or obj.isDerivedFrom("App::Link")
    return solid and not obj.isDerivedFrom("Sketcher::SketchObject")


def depends_on(obj, case):
    """Whether something is part of a case or cover, which cannot be made from itself."""
    return obj == case or case in obj.OutListRecursive


def face_of(obj, sub):
    """A selected face, or None."""
    return obj.Shape.getElement(element(sub)) if element(sub).startswith("Face") and hasattr(obj, "Shape") else None


def flat_face(obj, sub):
    """The same, or None if it is not flat."""
    face = face_of(obj, sub)
    return face if face is not None and face.Surface.TypeId == "Part::GeomPlane" else None


def clicked(item):
    """Where a face was clicked in the 3D view, for an item of a selection; None if it was chosen in another way."""
    if len(item.SubObjects) != 1 or item.SubObjects[0].ShapeType != "Face" or not item.PickedPoints:
        return None
    return App.Vector(item.PickedPoints[0])


def thing_and_line(selection):
    """(a part or assembly, the line that is selected with it or None) from a selection in any order, or None."""
    if len(selection) == 1 and is_thing(selection[0].Object):
        # One edge alone may just be where the part was clicked.
        return selection[0].Object, picked_line(selection) if len(selection[0].SubElementNames) > 1 else None
    if len(selection) != 2:
        return None
    pairs = [(a.Object, picked_line([b])) for a, b in (selection, selection[::-1]) if is_thing(a.Object)]
    return next((pair for pair in pairs if pair[1]), pairs[0] if pairs else None)


def picked_line(selection):
    """(object, [edge]) for the first straight edge or whole sketch in a selection, or None."""
    for item in selection:
        for name, sub in zip(item.SubElementNames, item.SubObjects):
            if sub.ShapeType == "Edge" and sub.Curve.TypeId == "Part::GeomLine":
                return item.Object, [name]
        if not item.SubElementNames and item.Object.isDerivedFrom("Sketcher::SketchObject"):
            return item.Object, [""]
    return None
