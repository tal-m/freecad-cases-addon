# SPDX-License-Identifier: MIT
"""The batteries in a case and their contacts: the parameters, and the usual sizes behind them."""

from . import parameters
from .case import Case, is_loading, size_text
from .geometry.contents.batteries import BATTERIES, NUBS, contact_defaults
from .parameters import READ_ONLY, Parameter

CUSTOM = "Custom"
SERIES, PARALLEL = WIRING = ["Series", "Parallel"]
THROUGH_FLOOR, CHANNELS, UNWIRED = CONNECTIONS = ["Tabs through the floor", "Wire channels", "No contact wiring"]

_AA = contact_defaults(BATTERIES["AA"][0], NUBS["AA"])
# Property, field of BatteryParams and contact_defaults(), label, tip
_CONTACT_SIZES = [
    ("ContactWidth", "width", "Contact width", "Width of a single contact"),
    ("DoubleContactWidth", "double", "Double contact width", "Width of a double contact"),
    ("ContactHeight", "height", "Contact height", "Height of the contacts, without the solder tab"),
    (
        "ContactThickness", "thickness", "Contact thickness at the edges",
        "Thickness at the side edges, with their folded tabs: the slot is made for this",
    ),
    ("MetalThickness", "metal", "Metal thickness", "Thickness of the sheet itself"),
    ("ContactTabWidth", "tab", "Solder tab width", "Width of the solder tab"),
    ("ContactTabLength", "tab_length", "Solder tab length", "How far the solder tab extends beyond the contact"),
    ("DimpleHeight", "dimple", "Dimple height", "From the back of the plus contact to the top of its dimple"),
    ("DimpleBase", "dimple_base", "Dimple diameter, base", "Dimple diameter at its base"),
    ("DimpleTop", "dimple_top", "Dimple diameter, top", "Dimple diameter at its top"),
    ("SpringDiameter", "spring_width", "Spring diameter", "Largest diameter of the spring"),
    ("SpringLength", "spring", "Spring length, free", "Length of the free spring from its plate"),
    ("SpringCompressed", "solid", "Spring length, fully compressed", "Length of the spring when it is fully compressed"),
]

# The batteries and their contacts
CELLS = [
    Parameter(
        "BatteryType", "Batteries", [*BATTERIES, CUSTOM], "Battery type",
        "Choosing a type fills in the usual sizes of the battery and its contacts",
    ),
    Parameter("BatteryCount", "Batteries", 1, "Number of batteries", "Number of batteries, 1 to 6", most=6),
    Parameter(
        "Wiring", "Batteries", WIRING, "Wiring",
        "Series: alternating directions, joined by double contacts. Parallel: all the same way, with single contacts for you to join with wires",
    ),
    Parameter("BatteryDiameter", "Batteries", 14.5, "Battery diameter", "Largest diameter"),
    Parameter(
        "BatteryLength", "Batteries", 50.5, "Battery length",
        "Largest length, over the plus nub. Protected lithium batteries are a few mm longer",
    ),
    Parameter("NubHeight", "Batteries", 1.0, "Plus nub height", "How far the plus nub stands out at least; 0 for flat batteries"),
    Parameter(
        "DividerHeight", "Batteries", 5.0, "Divider height",
        "Height of the thin walls between the batteries; low makes them easier to take out",
    ),
    Parameter(
        "Connections", "Contacts", CONNECTIONS, "Connections",
        "Tabs through the floor: the solder tabs of the plus and minus contacts stick out below the batteries, "
        "above the board if there is one. "
        "Wire channels: wires run inside to one hole; the case or tray is a little longer. "
        "To a board beside the batteries, wires go through the wall. "
        "No contact wiring: slots for the contacts, but no holes or channels",
    ),
    *(
        Parameter(name, "Contacts", _AA[key], label, f"Filled in for the battery type; measure yours. {tip}")
        for name, key, label, tip in _CONTACT_SIZES
    ),
    Parameter(
        "SpringFitted", "Contacts", 4.75, "Spring length, with battery",
        "Length of the spring when a battery presses on it, between the two lengths above",
    ),
    Parameter(
        "BatterySpacing", "Contacts", 15.8, "Spring to dimple distance",
        "Distance from the spring to the dimple on a double contact. It also spaces the batteries",
    ),
]
WIRES = [
    Parameter("WireDiameter", "Contacts", 1.6, "Wire diameter", "Outside diameter of the wires"),
    Parameter("WireHole", "Contacts", 3.6, "Wire hole (0 = none)", "Diameter of the hole for the wires in the case's wall; zero for none"),
]
FORMULAS = {
    "DividerHeight": "BatteryDiameter * 0.35",
    "BatterySpacing": "BatteryDiameter + 1.3 mm",
    "SpringFitted": "SpringCompressed + (SpringLength - SpringCompressed) * 0.4",
    "WireHole": "WireDiameter * 2 + 0.4 mm",
    "SnapEngagement": "NozzleDiameter",
    "NutClearance": "FitClearance",
}


# --------------------------------------------------------------------------
# Usual sizes
# --------------------------------------------------------------------------


def usual_sizes(kind):
    """{parameter: value} for a battery type."""
    diameter, length = BATTERIES[kind]
    nub = NUBS.get(kind, 0.0)
    usual = contact_defaults(diameter, nub)
    return {
        "BatteryDiameter": diameter,
        "BatteryLength": length,
        "NubHeight": nub,
        "SpringFitted": round(usual["solid"] + 0.4 * (usual["spring"] - usual["solid"]), 2),
        **{name: usual[key] for name, key, _label, _tip in _CONTACT_SIZES},
    }


class CellCase(Case):
    """A case with these CELLS."""

    START = {"BatteryType": "AA", "BatteryCount": 2}

    def onChanged(self, obj, name):
        if name == "BatteryType" and obj.BatteryType != CUSTOM:
            self.fill_in(obj, usual_sizes(obj.BatteryType))

    def fill_in(self, obj, sizes):
        """Fill in the usual sizes for something newly chosen."""
        if "ContentsShape" not in obj.PropertiesList or is_loading(obj):  # still being created, or read
            return
        for name, value in sizes.items():
            if not parameters.has_formula(obj, name):
                parameters.put(obj, name, float(value))

    def add_properties(self, obj):
        super().add_properties(obj)
        obj.addProperty("App::PropertyString", "Contacts", "Result", "Battery contacts to buy", READ_ONLY)
        obj.addProperty("App::PropertyString", "Size", "Result", "Outside length, width and height, with everything that stands out", READ_ONLY)
        obj.addProperty("App::PropertyString", "WallsSize", "Result", "The same of the walls, without what stands out for the closure", READ_ONLY)

    def shown(self, obj):
        several, wired = obj.BatteryCount > 1, obj.Connections not in (CHANNELS, UNWIRED)
        return {
            "ContactTabLength": wired,
            "ContactTabWidth": wired,
            "DividerHeight": several,
            "BatterySpacing": several,
            "DoubleContactWidth": several and obj.Wiring == SERIES,
        }

    def store(self, obj, result, warnings, names):
        obj.Contacts, obj.Size = result.contacts, size_text(result.whole)
        obj.WallsSize = size_text(result.size)
        super().store(obj, result, warnings, names)

    def summary(self, obj):
        needs = "; ".join(filter(None, (obj.Contacts, obj.Hardware)))
        walls = f" (walls: {obj.WallsSize})" if obj.WallsSize != obj.Size else ""
        return f"Size {obj.Size}{walls}. {self.fastened(obj)}{f'Needs {needs}. ' if needs else ''}".rstrip()


def cells(obj):
    """The parameters of the batteries and their contacts."""
    return dict(
        **parameters.values(
            obj, diameter="BatteryDiameter", length="BatteryLength", count="BatteryCount", divider="DividerHeight", nub="NubHeight",
            pitch="BatterySpacing", plate_width="ContactWidth", double_width="DoubleContactWidth", plate_height="ContactHeight",
            plate_thickness="ContactThickness", metal="MetalThickness", dimple="DimpleHeight", dimple_base="DimpleBase",
            dimple_top="DimpleTop", spring_width="SpringDiameter", spring="SpringLength", solid="SpringCompressed",
            fitted="SpringFitted", tab="ContactTabWidth",
        ),
        parallel=obj.Wiring == PARALLEL,
        tab_length=0.0 if obj.Connections in (CHANNELS, UNWIRED) else obj.ContactTabLength.Value,
    )
