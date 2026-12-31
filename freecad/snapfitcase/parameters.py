# SPDX-License-Identifier: MIT
"""Parameters: normal FreeCAD properties, with what the panel needs to know of each.

Those that several kinds of case have are defined here, once.
"""

from dataclasses import dataclass, replace

import FreeCAD as App

from . import preferences
from .geometry.edges import CHAMFER, FILLET, Edge

DISTANCE = "App::PropertyDistance"  # a length that may be negative
ANGLE = "App::PropertyAngle"  # in degrees
NUMBER = "App::PropertyFloat"  # without a unit
READ_ONLY, HIDDEN = 1, 4


@dataclass(frozen=True)
class Parameter:
    name: str
    group: str
    default: object  # a list for a choice
    label: str
    tip: str
    kind: str = ""  # of property; empty to go by the default value
    least: int = None  # for a whole number; empty if it is the default
    most: int = 99
    step: float = 0.0  # of the arrows in the panel; zero to go by the default value
    setting: str = ""  # which of the user's own defaults it takes; empty for the one with its name

    @property
    def type(self):
        if self.kind:
            return self.kind
        kinds = {list: "App::PropertyEnumeration", bool: "App::PropertyBool", int: "App::PropertyInteger", float: "App::PropertyLength"}
        return kinds[type(self.default)]

    def but(self, **changes):
        return replace(self, **changes)


def changed(parameters, **changes):
    """The same parameters, with some of them changed: name=dict(tip="...")"""
    return [p.but(**changes.get(p.name, {})) for p in parameters]


def add(obj, parameters):
    for p in parameters:
        obj.addProperty(p.type, p.name, p.group, p.tip)
        if isinstance(p.default, list):
            setattr(obj, p.name, p.default)  # the choices
        setattr(obj, p.name, preferences.default(p))


def number(value):
    """Without its unit, if it has one."""
    return getattr(value, "Value", value)


def values(obj, **names):
    """{field: value} for the properties of these names."""
    return {field: number(getattr(obj, name)) for field, name in names.items()}


def has_formula(obj, name):
    return any(path.lstrip(".") == name for path, _formula in obj.ExpressionEngine)


def put(obj, name, value):
    """Set a property only if it changes, so that nothing is recomputed needlessly."""
    old = getattr(obj, name)
    if isinstance(value, App.Placement):
        same = old.isSame(value, 1e-9)
    elif isinstance(value, float):
        same = abs(number(old) - value) < 1e-9
    else:
        same = old == value
    if not same:
        setattr(obj, name, value)


# --------------------------------------------------------------------------
# Shared by several kinds of case
# --------------------------------------------------------------------------

HOOKS, SLOTS, PINS = "Hooks", "Slots", "Screws"
FLAT, PULL_LIP, DRAW = LATCH_STYLES = ["Flat", "Pull lip", "Draw latch"]

SHARP = "Sharp"
EDGES = [SHARP, FILLET, CHAMFER]

WALLS = [
    Parameter("SideWallThickness", "Case", 2.0, "Side wall thickness", "Side wall thickness"),
    Parameter(
        "CornerRadius", "Case", 0.0, "Corner radius (0 = usual)",
        "Of the upright outside edges; 0 for as round as the side wall is thick, 0.1 for nearly sharp ones. At most about twice the side wall. "
        "Corners that are already round in the outline stay so",
    ),
    Parameter(
        "BaseEdge", "Case", EDGES, "Base edge",
        "Of the outside edge around the bottom. It ends where a hinge, a latch or a post stands out there. A chamfer prints a little cleaner",
    ),
    Parameter("BaseEdgeSize", "Case", 1.0, "Base edge size", "Radius of the fillet, or width and height of the chamfer. Limited by the walls' thickness"),
    Parameter("LidEdge", "Case", EDGES, "Lid edge", "The same for the edge around the top"),
    Parameter("LidEdgeSize", "Case", 1.0, "Lid edge size", "Radius of the fillet, or width and height of the chamfer. Limited by the walls' thickness"),
    Parameter("BottomThickness", "Case", 1.2, "Bottom thickness", "Bottom thickness"),
    Parameter("TopThickness", "Case", 1.2, "Top thickness", "Top thickness"),
    Parameter("GasketThickness", "Case", 0.0, "Gasket thickness", "Thickness of the closed gasket; zero for no gasket"),
    Parameter(
        "LipHeight", "Case", 1.2, "Lip height",
        "Without a gasket: height of a lip on the inner edge of the base's rim, which goes into a recess in the lid; 0 for none. "
        "In a thin lid it is lower",
    ),
    Parameter("LipWidth", "Case", 0.0, "Lip width (0 = usual)", "Thickness of that lip; 0 for two lines, or less in a thin side wall"),
]


def edges(obj):
    """The fields for the edges around a case."""
    made = {}
    for field, name in (("bottom_edge", "BaseEdge"), ("top_edge", "LidEdge")):
        kind, size = getattr(obj, name), number(getattr(obj, name + "Size"))
        made[field] = Edge(kind, size) if kind != SHARP and size > 0 else None
    return made


def edge_sizes(obj):
    """Which sizes of edges are used."""
    return {name + "Size": getattr(obj, name) != SHARP for name in ("BaseEdge", "LidEdge")}


GRIP = Parameter(
    "GripLip", "Closure", 2.5, "Grip lip (0 = none)",
    "How far the base sticks out below a cover that lifts off, to hold on to while opening it. Only if less than 5 mm of the base is left bare",
)
LIP_PARAMETERS = "LipHeight", "LipWidth"
PRINTING = [
    Parameter("NozzleDiameter", "Printing", 0.4, "Nozzle diameter", "Nozzle diameter"),
    Parameter("LayerHeight", "Printing", 0.2, "Layer height", "Layer height"),
    Parameter(
        "FitClearance", "Printing", 0.15, "Fit clearance",
        "Gap per side between mating parts. Raise it if parts bind, lower it if they are loose",
    ),
]
NUT_CLEARANCE = Parameter(
    "NutClearance", "Closure", 0.15, "Nut clearance",
    "Gap per side around the nuts. Raise it if they are hard to push in, lower it if they fall out",
)
SNAP_ENGAGEMENT = Parameter(
    "SnapEngagement", "Closure", 0.4, "Snap engagement", "How far the snap or latch must flex to close. More holds harder"
)
SCREW_DIAMETER = Parameter("ScrewDiameter", "Closure", 2.0, "Screw diameter", "Nominal screw diameter, e.g. 2 for M2 or 3 for M3.")
LATCH_STYLE = Parameter(
    "LatchStyle", "Closure", LATCH_STYLES, "Latch style",
    "Flat: level with its mounts, opened with a finger behind its end. Pull lip: a lip that sticks out. "
    "Draw latch: a lever pulls a ring into a pocket on the lid, which presses a gasket harder and stays shut until the lever is lifted. "
    "It takes one screw, and about 30 mm of the wall. Lever and ring are printed in one piece",
)
FLIP_LATCHES = Parameter(
    "FlipLatches", "Closure", False, "Turn latches over",
    "Latches are opened at their lower end; turned over, at their upper end. A draw latch then has its lever on the lid, "
    "which must be about 20 mm high for that",
)
# For hinge slots inside a wall
SLOTTED = [
    Parameter(
        "CurvedTabs", "Closure", False, "Curved hinge tabs",
        "The tabs and the slots' floors are bent around the line that the lid turns about, to lead the lid along it. "
        "The curve is slight: one layer high with a 0.6 mm nozzle and 0.3 mm layers",
    ),
    Parameter(
        "OpenSlots", "Closure", False, "Slots go through the wall",
        "The back wall is about as much thinner as three or four lines are wide, and small openings show at the back. "
        "Each tab is split into narrow ones, so that the bridges over the slots are at most 5 mm long",
    ),
]

TABS = [
    Parameter("TabWidth", "Closure", 12.0, "Tab, clip or hook width", "Width of each tab, clip or hook"),
    Parameter("TabSpacing", "Closure", 40.0, "Approximate spacing", "Approximate distance between tabs, clips or hooks"),
]
INSERT = [
    Parameter("InsertHole", "Closure", 2.7, "Insert hole diameter", "Hole for a heat-set insert; see its data sheet"),
    Parameter("InsertLength", "Closure", 2.0, "Insert length", "Length of the heat-set inserts"),
]
USUAL_INSERT = dict(
    InsertHole=dict(default=0.0, label="Insert hole (0 = usual)", tip="Hole for a heat-set insert; 0 for the usual one"),
    InsertLength=dict(default=0.0, label="Insert length (0 = usual)", tip="Length of the heat-set inserts; 0 for the usual one"),
)
INSERTS, NUTS = FASTENERS = ["Heat-set inserts", "Nuts"]
COUNTERSUNK, SOCKET = HEADS = ["Countersunk (Phillips)", "Socket cap (hex)"]
SCREW_LENGTH = Parameter(
    "ScrewLength", "Closure", 6.0, "Screw length", "Screw length: without the head for a socket cap, with it for a countersunk screw"
)
SCREW_HEAD = Parameter("ScrewHead", "Closure", HEADS, "Screw head", "Countersunk heads need a thinner lid; socket caps are sunk into a round recess")
FORMULAS = {"SnapEngagement": "NozzleDiameter", "NutClearance": "FitClearance"}
