# SPDX-License-Identifier: MIT
"""Ready-made sketches for the openings of common connectors, lights, buttons, rotary encoders and displays.

A preset is an ordinary sketch, fully constrained around one point, so it can be edited like any
other.  Sizes are those of the parts, seen from outside with y up; `gap` is added on each side.
"""

import math
from dataclasses import dataclass

import Part
from Sketcher import Constraint

from . import openings
from .geometry.cutouts import BEVELLED, CUT, GRILL, OPEN, POSTS, SKIN
from .geometry.solids import UP, V, CaseError

ROTATIONS = ["0", "90", "180", "270"]


@dataclass
class Preset:
    width: float  # of the opening's part, or its diameter
    height: float = 0.0  # zero for a round one
    gap: float = 0.2
    slot: bool = False  # with half circles at the ends
    style: str = OPEN
    holes: tuple = ()  # for mounting: (spacing in x, in y, diameter, their middle from the opening's in x, in y)
    post: float = 0.0  # height of the posts
    lug: tuple = ()  # hole below it for a lug that keeps the part from turning: (diameter, distance)
    board: bool = False  # a part that sits on the edge of the board
    source: str = ""  # drawing the sizes are from; empty if they are not from one


PRESETS = {
    "USB-C socket": Preset(8.94, 3.16, slot=True, style=BEVELLED, board=True, source="GCT USB4215"),
    "USB-C, whole plug": Preset(12.35, 6.5, 0.4, board=True),
    "Micro USB socket": Preset(7.8, 2.7, 0.3, style=BEVELLED, board=True, source="GCT USB3075"),
    "Micro USB, whole plug": Preset(10.6, 8.5, 0.4, board=True),
    "Mini USB socket": Preset(7.7, 4.0, 0.3, style=BEVELLED, board=True, source="GCT USB2066"),
    "USB-A socket": Preset(14.5, 7.12, 0.3, board=True, source="GCT USB1046"),
    "LED 3 mm": Preset(3.0, gap=0.1, source="Kingbright WP710A10ID"),
    "LED 5 mm": Preset(5.0, gap=0.1, source="Kingbright WP7113ID"),
    "LED 5 x 2 mm": Preset(5.0, 2.0, 0.15, source="Kingbright WP113IDT"),
    "Light behind a thin skin, round": Preset(5.0, gap=0.0, style=SKIN),
    "Light behind a thin skin, rectangular": Preset(5.0, 2.0, 0.0, style=SKIN),
    "Button on the board (6 x 6 mm type)": Preset(3.5, gap=0.4, source="Omron B3F"),
    "Button or switch with 12 mm thread": Preset(12.0, gap=0.15),
    "Button or switch with 16 mm thread": Preset(16.0, gap=0.15),
    "Rotary encoder, 7 mm bushing (EC11 type)": Preset(7.0, gap=0.15, source="Bourns PEC11R"),
    "Rotary encoder, 9 mm bushing and lug": Preset(9.0, gap=0.2, lug=(3.4, 9.0), source="Bourns PEC16"),
    "Rotary encoder on the board, 6 mm shaft": Preset(6.0, gap=0.5, source="Bourns PEC11R"),
    'OLED 0.91" 128 x 32 (Adafruit)': Preset(22.4, 5.6, 1.0, style=BEVELLED, holes=(27.94, 16.51, 2.5, 2.49, -0.82), post=4.5, source="Adafruit's board files"),
    'OLED 0.96" 128 x 64 (4 pins, GME12864)': Preset(21.74, 10.86, 1.0, style=BEVELLED, holes=(23.5, 23.8, 2.0, 0, -2.1), post=3.5, source="GoldenMorning GME12864-11"),
    'OLED 0.96" 128 x 64 (Adafruit)': Preset(21.74, 10.86, 1.0, style=BEVELLED, holes=(24.13, 26.67, 2.5, 0, -3.53), post=4.5, source="Adafruit's board files"),
    'OLED 1.3" 128 x 64 (Adafruit)': Preset(29.4, 14.7, 1.0, style=BEVELLED, holes=(30.48, 27.94, 2.5, 0, -2.11), post=4.5, source="Adafruit's board files"),
    'TFT 1.3" 240 x 240 (Adafruit)': Preset(23.4, 23.4, 1.0, style=BEVELLED, holes=(30.48, 33.02, 2.5, 0.85, 0.06), post=4.5, source="Adafruit's board files"),
    'TFT 2.8" 240 x 320 (Adafruit)': Preset(43.2, 57.6, 1.0, style=BEVELLED, holes=(57.15, 76.2, 3.0, 0, -2.96), post=5.5, source="Adafruit's board files"),
    "LCD 16 x 2 characters": Preset(71.2, 25.2, 0.4, holes=(75.0, 31.0, 2.5, -0.55, 0.3), post=6.5, source="DisplayModule DM-LCD1602-410"),
    "LCD 20 x 4 characters": Preset(98.0, 42.0, 0.4, holes=(93.0, 55.0, 2.5, 0, 0), post=6.5, source="Powertip PC2004-A"),
    "Vent, round": Preset(20.0, gap=0.0, style=GRILL),
    "Vent, rectangular": Preset(30.0, 15.0, 0.0, style=GRILL),
    "Other, round": Preset(10.0, gap=0.0),
    "Other, rectangular": Preset(20.0, 10.0, 0.0),
}


def about(name):
    """What to tell about a preset's sizes."""
    p = PRESETS[name]
    if name.startswith(("Other", "Light", "Vent")):
        return "Change the size in the sketch."
    if p.source:
        return f"Size from the drawing: {p.source}. Similar parts can differ, so measure yours."
    return "A common size, not checked against a drawing. Measure your part."


def fill(sketch, name, rotation=0, x=0.0, y=0.0):
    """Draw a preset in a sketch, in place of what is there."""
    while sketch.GeometryCount:
        sketch.delGeometry(sketch.GeometryCount - 1)
    preset = PRESETS[name]
    drawing = _Drawing(sketch, rotation, x, y)
    width, height = preset.width + 2 * preset.gap, preset.height + 2 * preset.gap
    if not preset.height:
        drawing.circle(width)
    elif preset.slot:
        drawing.slot(width, height)
    else:
        drawing.rectangle(width, height)
    if preset.holes:
        drawing.holes(*preset.holes)
    if preset.lug:
        drawing.lug(*preset.lug)


class _Drawing:
    """Draws around a point of a sketch, with constraints to it that have names."""

    def __init__(self, sketch, rotation, x, y):
        self.sketch, self.at = sketch, V(x, y, 0)
        self.right = {0: V(1, 0, 0), 90: V(0, 1, 0), 180: V(-1, 0, 0), 270: V(0, -1, 0)}[rotation]
        self.up = UP.cross(self.right)
        self.upended = rotation % 180 != 0  # its width is up or down
        self.middle = sketch.addGeometry(Part.Point(self.at), True)
        self.fix("X", "DistanceX", -1, 1, self.middle, 1, x)
        self.fix("Y", "DistanceY", -1, 1, self.middle, 1, y)

    def fix(self, name, *constraint):
        """Add a constraint, with a name if it is not empty."""
        i = self.sketch.addConstraint(Constraint(*constraint))
        if name:
            self.sketch.renameConstraint(i, name)

    def loop(self, kind, geometry):
        """Edges that join end to start."""
        edges = [self.sketch.addGeometry(g) for g in geometry]
        for edge, following in zip(edges, edges[1:] + edges[:1]):
            self.fix("", kind, edge, 2, following, 1)
        return edges

    def circle(self, diameter):
        circle = self.sketch.addGeometry(Part.Circle(self.at, UP, diameter / 2))
        self.fix("", "Coincident", circle, 3, self.middle, 1)
        self.fix("Diameter", "Diameter", circle, diameter)

    def rectangle(self, width, height):
        names = "Width", "Height"
        if self.upended:
            width, height, names = height, width, names[::-1]
        a, b = width / 2, height / 2
        corners = [self.at + V(*corner) for corner in ((-a, -b), (a, -b), (a, b), (-a, b))]
        sides = self.loop("Coincident", [Part.LineSegment(p, q) for p, q in zip(corners, corners[1:] + corners[:1])])
        for i, side in enumerate(sides):
            self.fix("", "Vertical" if i % 2 else "Horizontal", side)
        self.fix("", "Symmetric", sides[0], 1, sides[2], 1, self.middle, 1)
        self.fix(names[0], "DistanceX", sides[0], 1, sides[0], 2, width)
        self.fix(names[1], "DistanceY", sides[1], 1, sides[1], 2, height)

    def slot(self, width, height):
        """With half circles at the ends."""
        radius = height / 2
        out, aside = (V(0, 1, 0), V(-1, 0, 0)) if self.upended else (V(1, 0, 0), V(0, 1, 0))
        first, last = self.at + out * (width / 2 - radius), self.at - out * (width / 2 - radius)
        start = 0.0 if self.upended else -math.pi / 2
        end = lambda centre, angle: Part.ArcOfCircle(Part.Circle(centre, UP, radius), angle, angle + math.pi)
        one, top, two, _low = self.loop(
            "Tangent",
            [
                end(first, start),
                Part.LineSegment(first + aside * radius, last + aside * radius),
                end(last, start + math.pi),
                Part.LineSegment(last - aside * radius, first - aside * radius),
            ],
        )
        self.fix("", "Vertical" if self.upended else "Horizontal", top)
        self.fix("", "Symmetric", one, 3, two, 3, self.middle, 1)
        self.fix("", "Equal", one, two)
        self.fix("EndRadius", "Radius", one, radius)
        self.fix("BetweenEnds", "Distance", one, 3, two, 3, width - height)

    def lug(self, diameter, distance):
        """A hole below the opening."""
        away = self.up * -distance
        hole = self.sketch.addGeometry(Part.Circle(self.at + away, UP, diameter / 2))
        self.fix("LugX", "DistanceX", self.middle, 1, hole, 3, away.x)
        self.fix("LugY", "DistanceY", self.middle, 1, hole, 3, away.y)
        self.fix("LugDiameter", "Diameter", hole, diameter)

    def holes(self, across, upward, diameter, x, y):
        """Four mounting holes, with their middle at x, y."""
        first = None
        for i, (a, b) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1)), 1):
            away = self.right * (x + a * across / 2) + self.up * (y + b * upward / 2)
            hole = self.sketch.addGeometry(Part.Circle(self.at + away, UP, diameter / 2))
            self.fix(f"Hole{i}X", "DistanceX", self.middle, 1, hole, 3, away.x)
            self.fix(f"Hole{i}Y", "DistanceY", self.middle, 1, hole, 3, away.y)
            if first is None:
                first = hole
                self.fix("HoleDiameter", "Diameter", hole, diameter)
            else:
                self.fix("", "Equal", first, hole)


# --------------------------------------------------------------------------
# In a document
# --------------------------------------------------------------------------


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
        preset = PRESETS[name]
        sketch.Preset, obj.Style = name, preset.style
        obj.CirclesAre = POSTS if preset.holes else CUT
        obj.PostFastener = openings.SELF_TAPPING  # there is rarely room for inserts beside a display
        if preset.holes:
            obj.PostHeight = preset.post
    if rotation is not None:
        sketch.PresetRotation = str(rotation)
    fill(sketch, sketch.Preset, int(sketch.PresetRotation), x, y)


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
    if openings.shell_of(body) is None:
        return None
    planes = _planes(body)
    for plane, outline in planes:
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
    for plane, outline in planes:  # better: its origin is where that of the case's sketch is
        to = plane.Placement
        if to.Rotation.multVec(UP).dot(normal) > 1 - 1e-6 and abs(normal.dot(face.CenterOfMass - to.Base)) < 1e-4:
            return _on_plane(body, plane, outline)
    return Support(body, (obj, sub), face.CenterOfMass)


def _planes(body):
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
    """Cut a preset into a face.  The document still needs a recompute."""
    found = support(obj, sub)
    if not found:
        raise CaseError("Select a plane, an outline or a flat outside face of a case's Base or Lid.")
    sketch = found.body.newObject("Sketcher::SketchObject", "PresetSketch")
    sketch.AttachmentSupport, sketch.MapMode = [found.attachment], "FlatFace"
    sketch.recompute()
    sketch.addProperty("App::PropertyEnumeration", "Preset", "Preset", "Which one this was drawn as")
    sketch.addProperty("App::PropertyEnumeration", "PresetRotation", "Preset", "In degrees")
    sketch.Preset, sketch.PresetRotation = list(PRESETS), ROTATIONS
    sketch.Preset = name
    at = sketch.Placement.inverse().multVec(found.middle)
    x, y = round(at.x, 2), round(at.y, 2)
    on_plane, upright = found.attachment[1] == "", abs(sketch.Placement.Rotation.multVec(UP).z) < 0.5
    if PRESETS[name].board and on_plane and upright:
        y = -PRESETS[name].height / 2  # on the side of the board that faces the bottom
    fill(sketch, name, 0, x, y)
    sketch.recompute()
    result = openings.create(sketch)
    result.Label = name
    apply(result, name)
    return result
