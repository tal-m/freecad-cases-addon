# SPDX-License-Identifier: MIT
"""Openings for components from the library: connectors, lights, buttons, rotary encoders, displays and the user's own.

The sketch in the case is a copy of the library's.  Its origin is the component's middle, which the
sketch's AttachmentOffset puts in its place.
"""

import math

import FreeCAD as App

from . import library, openings
from .geometry.basics.solids import UP, V, need
from .supports import support
from .wall_features import shell_of

STEP = 0.5  # of a clicked position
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


def create(obj, sub="", name="USB-C socket", clicked=None):
    """Cut a component's openings into a face.  The document still needs a recompute.

    clicked: a point in the document to put it at, instead of the middle of the face"""
    found, component = support(obj, sub), library.find(name)
    need(found, "Select a plane, an outline or a flat outside face of a case's Base or Lid.")
    sketch = found.body.newObject("Sketcher::SketchObject", "PresetSketch")
    sketch.AttachmentSupport, sketch.MapMode = [found.attachment], "FlatFace"
    sketch.recompute()
    sketch.addProperty("App::PropertyString", "Preset", "Component", "Which component of the library this was copied from")
    middle = found.body.getGlobalPlacement().inverse().multVec(clicked) if clicked else found.middle
    x, y = (round(q / STEP) * STEP if clicked else round(q, 2) for q in tuple(sketch.Placement.inverse().multVec(middle))[:2])
    case, degrees = shell_of(found.body).Case, None
    above = sketch.Placement.Rotation.inverted().multVec(case.Proxy.above(case))
    if component.to_board and not found.attachment[1] and abs(above.z) < 0.5:  # the plane's origin is on the board's lower side
        degrees = round(math.degrees(math.atan2(-above.x, above.y))) % 360
        x, y = tuple(V(x, y) - above * (above.dot(V(x, y)) + component.to_board))[:2]
    place(sketch, x, y, degrees)
    library.draw(sketch, component)
    sketch.recompute()
    result = openings.create(sketch)
    result.Label = name
    apply(result, name)
    return result
