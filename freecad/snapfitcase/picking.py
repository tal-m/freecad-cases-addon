# SPDX-License-Identifier: MIT
"""What was selected in the 3D view or the tree."""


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


def picked_line(selection):
    """(object, [edge]) for the first straight edge or whole sketch in a selection, or None."""
    for item in selection:
        for name, sub in zip(item.SubElementNames, item.SubObjects):
            if sub.ShapeType == "Edge" and sub.Curve.TypeId == "Part::GeomLine":
                return item.Object, [name]
        if not item.SubElementNames and item.Object.isDerivedFrom("Sketcher::SketchObject"):
            return item.Object, [""]
    return None
