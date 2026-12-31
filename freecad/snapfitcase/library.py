# SPDX-License-Identifier: MIT
"""The library of components: a sketch for the openings and mounting holes of each.

It is made of ordinary FreeCAD files, the add-on's own and all those in the user's folder.  Each sketch in them is a
component: its label is the name in the list, its origin the component's middle, and x and y are as seen from
outside.  Its properties are the settings of its openings; without them they get the usual ones.
"""

import os
from dataclasses import dataclass, field
from functools import lru_cache

import FreeCAD as App
import Part

from . import parameters
from .geometry.basics.outline import rect_around
from .geometry.basics.solids import need
from .openings import PARAMETERS

BUILT_IN = os.path.join(os.path.dirname(__file__), "components.FCStd")
MINE = "My components.FCStd"  # where new ones go, in the user's folder
SHEET = "Component"  # group of the properties that are not settings

NONE = -2000  # what constraints have in place of a second or third line


@dataclass
class Component:
    name: str
    geometry: list
    construction: list  # whether each of them is only that
    constraints: list
    settings: dict = field(default_factory=dict)  # {name of a parameter of openings: value}
    about: str = ""  # where the sizes are from
    to_board: float = 0.0  # from its middle up to the board that it sits below, on the edge; zero if it does not


def folder():
    """Of the user's own files."""
    return os.path.join(App.getUserAppDataDir(), "SnapFitCase", "Components")


def files():
    mine = folder()
    names = sorted(os.listdir(mine)) if os.path.isdir(mine) else []
    return [BUILT_IN] + [os.path.join(mine, name) for name in names if name.lower().endswith(".fcstd")]


def components():
    """{name: Component}, with the user's own after the others, or in place of one with the same name."""
    found = {}
    for path in files():
        try:
            found.update((c.name, c) for c in _read(path, os.path.getmtime(path)))
        except OSError as exc:
            App.Console.PrintWarning(f"Component library: {path} cannot be read: {exc}\n")
    return found


def find(name):
    found = components().get(name)
    need(found, f"There is no component \"{name}\" in the library.")
    return found


@lru_cache(maxsize=None)
def _read(path, _changed):
    """The Components in a file, until that changes."""
    doc, ours = _open(path)
    try:
        return [_component(o) for o in doc.Objects if o.isDerivedFrom("Sketcher::SketchObject") and o.GeometryCount]
    finally:
        if ours:
            App.closeDocument(doc.Name)


def _open(path):
    """(document, whether it was opened here), which does not become the active one."""
    for doc in App.listDocuments().values():
        if doc.FileName and os.path.realpath(doc.FileName) == os.path.realpath(path):
            return doc, False
    active = App.ActiveDocument
    try:
        doc = App.openDocument(path, hidden=True)
    except Exception as exc:  # FreeCAD has several kinds for this
        raise OSError(str(exc)) from exc
    if active:
        App.setActiveDocument(active.Name)
    return doc, True


def _component(sketch):
    has = set(sketch.PropertiesList)
    return Component(
        sketch.Label, sketch.Geometry, [sketch.getConstruction(i) for i in range(sketch.GeometryCount)], sketch.Constraints,
        {p.name: parameters.number(getattr(sketch, p.name)) for p in PARAMETERS if p.name in has},
        getattr(sketch, "About", ""), parameters.number(getattr(sketch, "ToBoard", 0.0)),
    )


def draw(sketch, component):
    """In place of what is in the sketch."""
    sketch.deleteAllGeometry()
    for geometry, construction in zip(component.geometry, component.construction):
        sketch.addGeometry(geometry, construction)
    sketch.addConstraint(component.constraints)


def store(doc, component):
    """Add a component to a library file, in place of one with the same name."""
    for old in [o for o in doc.Objects if o.Label == component.name]:
        doc.removeObject(old.Name)
    sketch = doc.addObject("Sketcher::SketchObject", "Component")
    sketch.Label = component.name
    sketch.addProperty("App::PropertyString", "About", SHEET, "What the panel tells about it, such as where its sizes are from")
    sketch.addProperty(
        "App::PropertyLength", "ToBoard", SHEET,
        "For a component on the edge of the case's board, on the side that faces the bottom: from its middle up to the board; 0 for others",
    )
    sketch.About, sketch.ToBoard = component.about, component.to_board
    parameters.add(sketch, PARAMETERS)
    for name, value in component.settings.items():
        setattr(sketch, name, value)
    draw(sketch, component)
    return sketch


def save(openings, name):
    """Put a copy of openings and their settings into the user's own file.  Returns its path."""
    name = name.strip()
    need(name, "The component needs a name.")
    known = components().get(getattr(openings.Sketch, "Preset", ""))
    component = _component(openings.Sketch)
    component.name = name
    component.settings = {p.name: parameters.number(getattr(openings, p.name)) for p in PARAMETERS}
    component.about = f"Your own component, from {known.name}." if known and known.name != name else known.about if known else "Your own component."
    component.to_board = known.to_board if known else 0.0
    if not hasattr(openings.Sketch, "Preset"):
        _centre(component)
    path = os.path.join(folder(), MINE)
    os.makedirs(folder(), exist_ok=True)
    active = App.ActiveDocument
    doc, ours = _open(path) if os.path.exists(path) else (App.newDocument("MyComponents", hidden=True, temp=True), True)
    try:
        store(doc, component)
        doc.recompute()
        doc.saveAs(path)
    finally:
        if ours:
            App.closeDocument(doc.Name)
        if active:
            App.setActiveDocument(active.Name)
    _read.cache_clear()  # it may have been changed within the clock's resolution
    return path


def _centre(component):
    """Move what was drawn for one place in a case to the origin, without the constraints that tie it to that place."""
    lines = [g.toShape() for g, only in zip(component.geometry, component.construction) if not only]
    middle = rect_around(Part.makeCompound(lines)).centre
    for geometry in component.geometry:
        geometry.translate(middle * -1)
    component.constraints = [c for c in component.constraints if not any(NONE < i < 0 for i in (c.First, c.Second, c.Third))]
