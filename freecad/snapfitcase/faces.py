# SPDX-License-Identifier: MIT
"""Planes and sketches on the outside faces of a case from a sketch, to put openings on and to measure from."""

import FreeCAD as App

from .case import CASE_GONE, Proxy
from .geometry.basics.solids import V, need

PLACES = {"Bottom": "Base", "Front": "Base", "Back": "Base", "Left": "Base", "Right": "Base", "Top": "Lid"}


class OutlineSketch(Proxy):
    """A sketch with the outlines of the case on one of its faces.

    Each line keeps its identity in the sketch as long as it exists, whatever else changes."""

    def __init__(self, obj, case, face):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyString", "CaseFace", "Case", "The face of the case it is on")
        obj.addProperty("App::PropertyStringList", "LineNames", "Case", "What each line is: the first is Edge1, and so on")
        for name in ("CaseFace", "LineNames"):
            obj.setEditorMode(name, 1)  # a sketch would not let a script change a read-only property
        obj.Case, obj.CaseFace = case, face

    def execute(self, obj):
        need(obj.Case, CASE_GONE)
        wanted = obj.Case.Proxy.lines_on(obj.Case, obj.CaseFace)
        names, shapes = list(obj.LineNames), obj.Geometry
        for i in reversed(range(len(names))):
            if names[i] not in wanted or wanted[names[i]].TypeId != shapes[i].TypeId:
                obj.delGeometry(i)
                names.pop(i)
        for name, line in wanted.items():
            if name not in names:
                obj.addGeometry(line, False)
                names.append(name)
        shapes = obj.Geometry
        for shape, name in zip(shapes, names):
            _reshape(shape, wanted[name])
        obj.Geometry = shapes
        if names != list(obj.LineNames):
            obj.LineNames = names
        return False  # FreeCAD goes on with its own part of the work


def _reshape(shape, like):
    """Move a sketch's line to where another one is, so that it stays the same line."""
    if like.TypeId == "Part::GeomLineSegment":
        shape.StartPoint = like.StartPoint + V(1e5, 1e5, 0)  # the ends may never meet on the way
        shape.EndPoint = like.EndPoint
        shape.StartPoint = like.StartPoint
    elif like.TypeId in ("Part::GeomCircle", "Part::GeomArcOfCircle"):
        shape.Center, shape.Radius = like.Center, like.Radius
        if like.TypeId == "Part::GeomArcOfCircle":
            shape.setParameterRange(like.FirstParameter, like.LastParameter)
    else:
        shape.buildFromPolesMultsKnots(
            like.getPoles(), like.getMultiplicities(), like.getKnots(), like.isPeriodic(), like.Degree, like.getWeights()
        )


def add(case, body, face):
    """A plane and an outline on one of the outside faces, in the Body so that they move with it."""
    tip = body.Tip
    plane = body.newObject("PartDesign::Plane", face + "Plane")
    plane.Label = f"{face} plane"
    sketch = body.newObject("Sketcher::SketchObjectPython", face + "Outline")
    OutlineSketch(sketch, case, face)
    sketch.MakeInternals = False  # its lines cross, and are only there to measure from
    sketch.Label = f"{face} outline"
    for o in (plane, sketch):
        o.setExpression("Placement", f"{case.Name}.{face}Plane")
    body.Tip = tip
    if App.GuiUp:
        sketch.ViewObject.Proxy = 0
        plane.ViewObject.Visibility = sketch.ViewObject.Visibility = False
