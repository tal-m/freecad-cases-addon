# SPDX-License-Identifier: MIT
"""Parameters: normal FreeCAD properties, with what the panel needs to know of each.

Those that several kinds of case have are defined here, once.
"""

from dataclasses import dataclass, replace

import FreeCAD as App

from . import preferences
from .geometry.basics.edges import CHAMFER, FILLET, Edge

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
        kinds = {list: "App::PropertyEnumeration", bool: "App::PropertyBool", int: "App::PropertyIntegerConstraint", float: "App::PropertyLength"}
        return kinds[type(self.default)]

    @property
    def lowest(self):
        """Of a whole number."""
        return self.default if self.least is None else self.least

    def but(self, **changes):
        return replace(self, **changes)


def add(obj, parameters):
    for p in parameters:
        obj.addProperty(p.type, p.name, p.group, p.tip)
        if isinstance(p.default, list):
            setattr(obj, p.name, p.default)  # the choices
        elif p.type == "App::PropertyIntegerConstraint":
            setattr(obj, p.name, (p.default, p.lowest, p.most, 1))
        setattr(obj, p.name, preferences.default(p))


def number(value):
    """Without its unit, if it has one."""
    return getattr(value, "Value", value)


def values(obj, **names):
    """{field: value} for the properties of these names."""
    return {field: number(getattr(obj, name)) for field, name in names.items()}


def chosen(obj, sizes, unit=" mm"):
    """{property: text} for what a zero became.  sizes: {property: number, several of them, or None}"""
    found = {}
    for name, size in sizes.items():
        several = sorted({round(v, 2) for v in (size if isinstance(size, (list, tuple, set)) else [size]) if v})
        if several and not number(getattr(obj, name)):
            found[name] = " and ".join(f"{v:g}" for v in several) + unit
    return found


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
    Parameter("GasketThickness", "Case", 0.0, "Gasket thickness", "Thickness of the closed gasket; zero for no gasket. Up to 8 mm works with every closure"),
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
    "NutClearance", "Printing", 0.15, "Nut clearance",
    "Gap per side around nuts. Raise it if they are hard to push in, lower it if they fall out",
)
INSERTS, NUTS = FASTENERS = ["Heat-set inserts", "Nuts"]


def insert_sizes(group, prefix=""):
    """The parameters for heat-set inserts, whose names start with this."""
    return [
        Parameter(prefix + "InsertHole", group, 0.0, "Insert hole (0 = usual)", "Hole for a heat-set insert; 0 for the usual one"),
        Parameter(prefix + "InsertLength", group, 0.0, "Insert length (0 = usual)", "Length of the heat-set inserts; 0 for the usual one"),
    ]
