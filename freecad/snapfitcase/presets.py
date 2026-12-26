# SPDX-License-Identifier: MIT
"""Ready-made sketches for the openings of common connectors, lights, buttons and displays.

A preset is an ordinary sketch, fully constrained around one point, so it can be edited like any
other.  Sizes are those of the parts, seen from outside with y up; `gap` is added on each side.
"""

from dataclasses import dataclass

import FreeCAD as App
import Part
import Sketcher

from . import case as model
from . import openings
from .geometry import CaseError

V = App.Vector
ROTATIONS = ["0", "90", "180", "270"]


@dataclass
class Preset:
    width: float  # of the opening's part, or its diameter
    height: float = 0.0  # zero for a round one
    gap: float = 0.2
    slot: bool = False  # with half circles at the ends
    style: str = openings.OPEN
    holes: tuple = ()  # for mounting: (spacing in x, in y, diameter, their middle from the opening's in x, in y)
    post: float = 0.0  # height of the posts
    board: bool = False  # a part that sits on the edge of the board
    source: str = ""  # drawing the sizes are from; empty if they are not from one


B, SK = openings.BEVELLED, openings.SKIN
PRESETS = {
    "USB-C socket": Preset(8.94, 3.16, slot=True, style=B, board=True, source="GCT USB4215"),
    "USB-C, whole plug": Preset(12.35, 6.5, 0.4, board=True),
    "Micro USB socket": Preset(7.8, 2.7, 0.3, style=B, board=True, source="GCT USB3075"),
    "Micro USB, whole plug": Preset(10.6, 8.5, 0.4, board=True),
    "Mini USB socket": Preset(7.7, 4.0, 0.3, style=B, board=True, source="GCT USB2066"),
    "USB-A socket": Preset(14.5, 7.12, 0.3, board=True, source="GCT USB1046"),
    "LED 3 mm": Preset(3.0, gap=0.1, source="Kingbright WP710A10ID"),
    "LED 5 mm": Preset(5.0, gap=0.1, source="Kingbright WP7113ID"),
    "LED 5 x 2 mm": Preset(5.0, 2.0, 0.15, source="Kingbright WP113IDT"),
    "Light behind a thin skin, round": Preset(5.0, gap=0.0, style=SK),
    "Light behind a thin skin, rectangular": Preset(5.0, 2.0, 0.0, style=SK),
    "Button on the board (6 x 6 mm type)": Preset(3.5, gap=0.4, source="Omron B3F"),
    "Button or switch with 12 mm thread": Preset(12.0, gap=0.15),
    "Button or switch with 16 mm thread": Preset(16.0, gap=0.15),
    'OLED 0.91" 128 x 32 (Adafruit)': Preset(22.4, 5.6, 1.0, style=B, holes=(27.94, 16.51, 2.5, 2.49, -0.82), post=4.5, source="Adafruit's board files"),
    'OLED 0.96" 128 x 64 (4 pins, GME12864)': Preset(21.74, 10.86, 1.0, style=B, holes=(23.5, 23.8, 2.0, 0, -2.1), post=3.5, source="GoldenMorning GME12864-11"),
    'OLED 0.96" 128 x 64 (Adafruit)': Preset(21.74, 10.86, 1.0, style=B, holes=(24.13, 26.67, 2.5, 0, -3.53), post=4.5, source="Adafruit's board files"),
    'OLED 1.3" 128 x 64 (Adafruit)': Preset(29.4, 14.7, 1.0, style=B, holes=(30.48, 27.94, 2.5, 0, -2.11), post=4.5, source="Adafruit's board files"),
    'TFT 1.3" 240 x 240 (Adafruit)': Preset(23.4, 23.4, 1.0, style=B, holes=(30.48, 33.02, 2.5, 0.85, 0.06), post=4.5, source="Adafruit's board files"),
    'TFT 2.8" 240 x 320 (Adafruit)': Preset(43.2, 57.6, 1.0, style=B, holes=(57.15, 76.2, 3.0, 0, -2.96), post=5.5, source="Adafruit's board files"),
    "LCD 16 x 2 characters": Preset(71.2, 25.2, 0.4, holes=(75.0, 31.0, 2.5, -0.55, 0.3), post=6.5, source="DisplayModule DM-LCD1602-410"),
    "LCD 20 x 4 characters": Preset(98.0, 42.0, 0.4, holes=(93.0, 55.0, 2.5, 0, 0), post=6.5, source="Powertip PC2004-A"),
    "Other, round": Preset(10.0, gap=0.0),
    "Other, rectangular": Preset(20.0, 10.0, 0.0),
}


def about(name):
    """What to tell about a preset's sizes."""
    p = PRESETS[name]
    if name.startswith(("Other", "Light")):
        return "Change the size in the sketch."
    if p.source:
        return f"Size from the drawing: {p.source}. Similar parts can differ, so measure yours."
    return "A common size, not checked against a drawing. Measure your part."


def fill(sketch, name, rotation=0, x=0.0, y=0.0):
    """Draw a preset in a sketch, in place of what is there."""
    p = PRESETS[name]
    while sketch.GeometryCount:
        sketch.delGeometry(sketch.GeometryCount - 1)
    turned = rotation % 180 != 0
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[rotation]
    turn = lambda a, b: (c * a - s * b, s * a + c * b)
    rule = Sketcher.Constraint
    middle = sketch.addGeometry(Part.Point(V(x, y, 0)), True)

    def named(constraint, label):
        i = sketch.addConstraint(constraint)
        sketch.renameConstraint(i, label)

    def place(geometry, position, dx, dy, labels=(None, None)):
        """Fix a point this far from the middle."""
        for kind, d, label in (("DistanceX", dx, labels[0]), ("DistanceY", dy, labels[1])):
            i = sketch.addConstraint(rule(kind, middle, 1, geometry, position, d))
            if label:
                sketch.renameConstraint(i, label)

    named(rule("DistanceX", -1, 1, middle, 1, x), "X")
    named(rule("DistanceY", -1, 1, middle, 1, y), "Y")
    w, h = p.width + 2 * p.gap, p.height + 2 * p.gap
    if not p.height:
        k = sketch.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), w / 2))
        sketch.addConstraint(rule("Coincident", k, 3, middle, 1))
        named(rule("Diameter", k, w), "Diameter")
    elif p.slot:
        _slot(sketch, middle, V(x, y, 0), w, h, turned, named)
    else:
        if turned:
            w, h = h, w
        q = [V(x - w / 2, y - h / 2, 0), V(x + w / 2, y - h / 2, 0), V(x + w / 2, y + h / 2, 0), V(x - w / 2, y + h / 2, 0)]
        k = [sketch.addGeometry(Part.LineSegment(q[i], q[(i + 1) % 4])) for i in range(4)]
        for i in range(4):
            sketch.addConstraint(rule("Coincident", k[i], 2, k[(i + 1) % 4], 1))
            sketch.addConstraint(rule("Vertical" if i % 2 else "Horizontal", k[i]))
        sketch.addConstraint(rule("Symmetric", k[0], 1, k[2], 1, middle, 1))
        named(rule("DistanceX", k[0], 1, k[0], 2, w), "Height" if turned else "Width")
        named(rule("DistanceY", k[1], 1, k[1], 2, h), "Width" if turned else "Height")
    if p.holes:
        across, up, diameter, mx, my = p.holes
        first = None
        for i, (a, b) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
            dx, dy = turn(mx + a * across / 2, my + b * up / 2)
            k = sketch.addGeometry(Part.Circle(V(x + dx, y + dy, 0), V(0, 0, 1), diameter / 2))
            place(k, 3, dx, dy, (f"Hole{i}X", f"Hole{i}Y"))
            if first is None:
                first = k
                named(rule("Diameter", k, diameter), "HoleDiameter")
            else:
                sketch.addConstraint(rule("Equal", first, k))


def _slot(sketch, middle, at, w, h, turned, named):
    import math

    rule = Sketcher.Constraint
    r, a = h / 2, (w - h) / 2
    out = V(0, 1, 0) if turned else V(1, 0, 0)
    aside = V(-out.y, out.x, 0)
    base = math.pi / 2 if turned else 0.0
    circle = lambda sign: Part.Circle(at + out * (sign * a), V(0, 0, 1), r)
    one = sketch.addGeometry(Part.ArcOfCircle(circle(1), base - math.pi / 2, base + math.pi / 2))
    two = sketch.addGeometry(Part.ArcOfCircle(circle(-1), base + math.pi / 2, base + 3 * math.pi / 2))
    top = sketch.addGeometry(Part.LineSegment(at + out * a + aside * r, at - out * a + aside * r))
    low = sketch.addGeometry(Part.LineSegment(at - out * a - aside * r, at + out * a - aside * r))
    for a1, e1, a2, e2 in ((one, 2, top, 1), (top, 2, two, 1), (two, 2, low, 1), (low, 2, one, 1)):
        sketch.addConstraint(rule("Tangent", a1, e1, a2, e2))
    sketch.addConstraint(rule("Vertical" if turned else "Horizontal", top))
    sketch.addConstraint(rule("Symmetric", one, 3, two, 3, middle, 1))
    sketch.addConstraint(rule("Equal", one, two))
    named(rule("Radius", one, r), "EndRadius")
    named(rule("Distance", one, 3, two, 3, w - h), "BetweenEnds")


def _datum(sketch, name):
    """The value of a named constraint, or None if it is gone."""
    try:
        return sketch.getDatum(name).Value
    except (NameError, ValueError, RuntimeError):
        return None


def position(sketch):
    return _datum(sketch, "X"), _datum(sketch, "Y")


def apply(obj, name=None, rotation=None):
    """Give openings another preset or rotation, with its usual style, at the same place."""
    sketch = obj.Sketch
    x, y = (v or 0.0 for v in position(sketch))
    if name:
        sketch.Preset = name
        p = PRESETS[name]
        obj.Style = p.style
        obj.CirclesAre = openings.CIRCLES[1 if p.holes else 0]
        obj.PostFastener = openings.FASTENERS[1]  # there is rarely room for inserts beside a display
        if p.holes:
            obj.PostHeight = p.post
    if rotation is not None:
        sketch.PresetRotation = str(rotation)
    fill(sketch, sketch.Preset, int(sketch.PresetRotation), x, y)


def support(obj, sub=""):
    """What a new sketch would go on: (case, Base or Lid, Body, attachment, a point in the middle), or None.

    obj: a plane or outline sketch of a case, or a Base or Lid with the name of a flat face."""
    body = obj if obj.TypeId == "PartDesign::Body" else obj.getParentGeoFeatureGroup()
    if body is None or body.TypeId != "PartDesign::Body":
        return None
    first = next((o for o in body.Group if isinstance(getattr(o, "Proxy", None), model.PartFeature)), None)
    if first is None or first.Part not in ("Base", "Lid"):
        return None
    planes = {}
    for o in body.Group:
        if "CaseFace" in o.PropertiesList and "LineNames" in o.PropertiesList:
            plane = next((q for q in body.Group if q.TypeId == "PartDesign::Plane" and q.Name == o.Name.replace("Outline", "Plane")), None)
            if plane:
                planes[o] = plane
    found = next((o for o, plane in planes.items() if obj in (o, plane)), None)
    if found is None:
        if obj is body:
            obj = body.Tip
        sub = sub.split(".")[-1]
        if not sub.startswith("Face") or not hasattr(obj, "Shape") or "Preset" in obj.PropertiesList:
            return None
        face = obj.Shape.getElement(sub)
        if face.Surface.TypeId != "Part::GeomPlane":
            return None
        normal = face.normalAt(0, 0)
        for o, plane in planes.items():  # better: its origin is where the board's is
            to = plane.Placement
            if to.Rotation.multVec(V(0, 0, 1)).dot(normal) > 1 - 1e-6 and abs(normal.dot(face.CenterOfMass - to.Base)) < 1e-4:
                found = o
                break
        else:
            return first.Case, first.Part, body, (obj, sub), face.CenterOfMass
    outline = found
    box = Part.makeCompound([outline.Geometry[i].toShape() for i, n in enumerate(outline.LineNames) if n.startswith("Outer")]).BoundBox
    return first.Case, first.Part, body, (planes[outline], ""), outline.Placement.multVec(box.Center)


def create(obj, sub="", name="USB-C socket"):
    """Cut a preset into a face.  The document still needs a recompute."""
    found = support(obj, sub)
    if not found:
        raise CaseError("Select a plane, an outline or a flat outside face of a case's Base or Lid.")
    _case, _side, body, attachment, middle = found
    sketch = body.newObject("Sketcher::SketchObject", "PresetSketch")
    sketch.AttachmentSupport, sketch.MapMode = [attachment], "FlatFace"
    sketch.recompute()
    sketch.addProperty("App::PropertyEnumeration", "Preset", "Preset", "Which one this was drawn as")
    sketch.addProperty("App::PropertyEnumeration", "PresetRotation", "Preset", "In degrees")
    sketch.Preset, sketch.PresetRotation = list(PRESETS), ROTATIONS
    sketch.Preset = name
    at = sketch.Placement.inverse().multVec(middle)
    p = PRESETS[name]
    x, y = round(at.x, 2), round(at.y, 2)
    if p.board and attachment[1] == "" and abs(sketch.Placement.Rotation.multVec(V(0, 0, 1)).z) < 0.5:
        y = -p.height / 2  # on the side of the board that faces the bottom
    fill(sketch, name, 0, x, y)
    sketch.recompute()
    result = openings.create(sketch)
    result.Label = name
    apply(result, name)
    return result
