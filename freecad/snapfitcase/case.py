# SPDX-License-Identifier: MIT
"""What all kinds of case have in common in a document.

A case object holds every parameter as a normal FreeCAD property, so formulas and automatic
recompute come from FreeCAD itself.  It computes all shapes once; one PartDesign feature per Body
then picks up its own part, see assembly.py.
"""

import re

import FreeCAD as App

from . import parameters, preferences
from .geometry.basics.solids import DOWN, UP
from .parameters import HIDDEN, READ_ONLY


CASE_GONE = "The case that this belongs to is gone. Undo that, or delete the whole assembly."


def add_chosen(obj):
    obj.addProperty("App::PropertyMap", "Chosen", "Internal", "{parameter: what it became, if that is not what its field says}", HIDDEN)


def is_a(obj, kind):
    """Whether an object is one of ours, with a Proxy of this class."""
    return isinstance(getattr(obj, "Proxy", None), kind)


def all_of(doc, kind):
    return [o for o in doc.Objects if is_a(o, kind)]


def is_loading(obj):
    """Also during undo and redo, which bring back the other values themselves."""
    doc = obj.Document
    return "Restore" in obj.State or doc.Restoring or doc.Transacting


class _Newer:
    """An object from a file, for add_properties(): only what the file did not have yet is added and set, as that is from an older version."""

    def __init__(self, obj):
        self.__dict__.update(obj=obj, known=set(obj.PropertiesList), added=[])

    def __getattr__(self, name):
        return getattr(self.obj, name)

    def __setattr__(self, name, value):
        obj = self.obj
        if name not in self.known:
            setattr(obj, name, value)
        elif isinstance(value, list) and value != (obj.getEnumerationsOfProperty(name) or value):  # other choices
            chosen = getattr(obj, name)
            setattr(obj, name, value)
            if chosen in value:
                setattr(obj, name, chosen)

    def addProperty(self, kind, name, *more):
        if name not in self.known:
            self.obj.addProperty(kind, name, *more)
            self.added.append(name)

    def setEditorMode(self, *_mode):
        pass


class Proxy:
    """The Python side of a document object.  It has no state of its own to save.

    Those with PARAMETERS can be edited in a panel, which asks them the rest."""

    TITLE = ""
    PARAMETERS = []
    FORMULAS = {}  # {parameter: its formula at first}
    SKETCHES = {}  # {property with something picked: (label, text while it is not set, tip)}
    ACTUAL = {}  # {parameter for a size: property with what it became}

    def __init__(self, obj):
        obj.Proxy = self
        self.add_properties(obj)

    def add_properties(self, obj):
        """All that it has.  Values that depend on what it is made for are set after this."""

    def onDocumentRestored(self, obj):
        newer = _Newer(obj)
        self.add_properties(newer)
        for name in set(self.FORMULAS) & set(newer.added):
            if not preferences.is_set(name):
                obj.setExpression(name, self.FORMULAS[name])

    def dumps(self):
        return None

    def loads(self, state):
        return None

    # For the panel

    def shown(self, obj):
        """{parameter or group: whether it is used}; those not listed are."""
        return {}

    def enabled(self, obj):
        """{parameter: whether it has an effect}, for those that stay visible without one."""
        return {}

    def unsuitable(self, obj):
        """Items of any choice that cannot be chosen now."""
        return ()

    def beside(self, obj, name):
        """What to show beside the field of a parameter: what a zero became, or the size that there is instead of the wanted one."""
        if name in self.ACTUAL:
            now = getattr(obj, self.ACTUAL[name])
            return f"now {now.UserString}" if abs(now.Value - getattr(obj, name).Value) > 0.005 else ""
        text = obj.Chosen.get(name)
        return f"now {text}" if text else ""

    def summary(self, obj):
        """What to tell about a valid object, besides its Notes."""
        return ""


class Printable(Proxy):
    """What has parts to print, see printing.py."""

    PARTS = ()  # each has a Body, and a property with its shape. "Clip" is for whatever is hung on a base or lid: clips, latches or draw latches
    LIDS = ()  # the parts among them that open by themselves
    LOOSE = {}  # {further shape to print, that has no Body: name for each of its solids}

    def uses(self, obj, part):
        """Whether a part is needed."""
        return True

    def board(self, obj):
        """The circuit board in it, or None."""
        return None

    def above(self, obj):
        """The direction from a board's lower side to its upper side, in the case's own frame."""
        return UP

    def bed_side(self, obj, part):
        """The direction, in the part's own frame, of the side that is on the printer's bed."""
        return UP if part in self.LIDS else DOWN

    def printed_instead(self, obj, part):
        """The shape to print in place of a part that is drawn in another state, or None."""
        return None

    def printing_notes(self, obj):
        return []


class Case(Printable):
    """The base class of the case objects."""

    START = {}  # values other than the defaults for a new one
    FORMULAS = {}  # for a new one: change or clear them like any other
    PARTS = ("Base", "Lid", "Gasket", "Clip")
    LIDS = ("Lid",)
    MORE_SHAPES = ()  # shown in the assembly, but no Bodies

    def __init__(self, obj):
        super().__init__(obj)
        for name, value in self.START.items():
            setattr(obj, name, value)
        for name, formula in self.FORMULAS.items():
            if not preferences.is_set(name):
                obj.setExpression(name, formula)

    def add_properties(self, obj):
        add = obj.addProperty
        parameters.add(obj, self.PARAMETERS)
        add("App::PropertyString", "Hardware", "Result", "Screws and nuts to buy", READ_ONLY)
        add("App::PropertyFloat", "TabStrainPercent", "Result", "Estimated peak strain in a tab when it snaps", READ_ONLY)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute, one on each line", READ_ONLY)
        add_chosen(obj)
        for name in self.ACTUAL.values():
            add("App::PropertyLength", name, "Result", "What the case has now", READ_ONLY)
        for kind, names in (
            ("App::PropertyPlacement", ["ClipMotion", *(lid + "Motion" for lid in self.LIDS)]),
            ("App::PropertyPlacementList", ("ClipPlacements",)),
            ("App::PropertyAngle", ["ClipAngle", *(lid + "Angle" for lid in self.LIDS)]),
            ("Part::PropertyPartShape", [part + "Shape" for part in (*self.PARTS, *self.MORE_SHAPES)]),
        ):
            for name in names:
                add(kind, name, "Internal", "", HIDDEN)

    def actual(self, result):
        """The values for the properties in ACTUAL."""
        return ()

    def chosen(self, obj, result):
        """For the property Chosen."""
        return {}

    def store(self, obj, result, warnings, names):
        """Put a result into the properties.  names: an element map for each part."""
        for part in self.PARTS:
            shape = getattr(result, field_of(part))
            shape.ElementMap = names[field_of(part)]  # so that sketches stay on their faces
            setattr(obj, part + "Shape", shape)
        for part in self.MORE_SHAPES:
            setattr(obj, part + "Shape", getattr(result, field_of(part)))
        obj.ClipPlacements = result.clip_placements
        for lid in self.LIDS:
            setattr(obj, lid + "Motion", getattr(result, field_of(lid) + "_motion"))
            setattr(obj, lid + "Angle", getattr(result, field_of(lid) + "_angle"))
        for name, value in zip(self.ACTUAL.values(), self.actual(result), strict=True):
            setattr(obj, name, value)
        obj.Chosen = self.chosen(obj, result)
        obj.ClipMotion, obj.ClipAngle = result.clip_motion, result.clip_angle
        obj.Hardware = result.hardware
        obj.TabStrainPercent = round(100 * result.strain, 2)
        keep_notes(obj, warnings + result.warnings)

    # What depends on the parameters.  These work on the object, because the proxy has no state.

    def clip_name(self, obj):
        """What the Clip body holds: "Clip", "Latch", or None if it is not used."""
        return None

    def clip_carrier(self, obj):
        """The part that the clips slide or turn on."""
        return "Lid" if self.clip_name(obj) == "Latch" else "Base"

    def hinged(self, obj, lid="Lid"):
        return False

    def uses(self, obj, part):
        if part == "Clip":
            return self.clip_name(obj) is not None
        return part != "Gasket" or obj.GasketThickness.Value > 0

    def fastened(self, obj):
        """What holds the lid, in words, if that is worth telling."""
        return ""


def keep_notes(obj, warnings):
    """Put warnings in the Notes, except those that the user does not want, and report the new ones."""
    wanted = [text for text in dict.fromkeys(warnings) if not preferences.is_silent(getattr(text, "kind", None))]
    known = obj.Notes.splitlines()
    for text in wanted:
        if text not in known:
            App.Console.PrintWarning(f"{obj.Label}: {text}\n")
    obj.Notes = "\n".join(wanted)


def in_words(part):
    """BatteryLid: Battery lid"""
    return re.sub(r"(?<=[a-z])[A-Z]", lambda m: " " + m.group().lower(), part)


def field_of(part):
    """The name of a part in the results of geometry: battery_lid"""
    return in_words(part).lower().replace(" ", "_")


def without_number(name):
    """Without the number that FreeCAD adds to a name or label that is already taken."""
    return name.rstrip("0123456789")


def size_text(size):
    """Such as "80.0 x 50.0 x 31.2 mm"."""
    return " x ".join(f"{v:.1f}" for v in size) + " mm"
