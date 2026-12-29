# SPDX-License-Identifier: MIT
"""The parametric battery case: its parameters, and the usual sizes behind them."""

from . import assembly, naming, parameters
from .case import Case, size_text
from .geometry import battery_case
from .geometry.batteries import (
    BARE, BATTERIES, CLOSURES, COVER, CURVED, EDGES, HINGE_LATCH, HINGED, LIDLESS, NUBS, SCREWED, SCREWS, SNAPPED, BatteryParams,
    contact_defaults, is_sealable,
)
from .geometry.screws import usual_insert
from .parameters import (
    FASTENERS, FLAT, GRIP, INSERT, INSERTS, LATCH_COUNT, LATCH_STYLE, LIP_PARAMETERS, NUT_CLEARANCE, NUTS, PRINTING, READ_ONLY, SCREW_DIAMETER,
    SCREW_HEAD, SCREW_LENGTH, SLOTTED, SNAP_ENGAGEMENT, SOCKET, TABS, WALLS, Parameter,
)

CUSTOM = "Custom"
SERIES, PARALLEL = WIRING = ["Series", "Parallel"]
THROUGH_FLOOR, CHANNELS, UNWIRED = CONNECTIONS = ["Tabs through the floor", "Wire channels", "No contact wiring"]
HOOKS, SLOTS, PINS = HINGES = ["Hooks outside", "Slots inside", "Screws outside"]

_AA = contact_defaults(BATTERIES["AA"][0])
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
        "Tabs through the floor: the solder tabs of the plus and minus contacts stick out below the case. "
        "Wire channels: wires run inside to one hole; the case is a little longer. "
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
    Parameter("WireHole", "Contacts", 3.6, "Wire hole (0 = none)", "Diameter of the hole for the wires in the end wall; zero for none"),
]
CASE_LENGTH = Parameter(
    "CaseLength", "Case", 0.0, "Total length (0 = smallest)",
    "Outside length along the batteries, with latches and everything else; 0 for as short as possible", step=1.0,
)
CASE_WIDTH = Parameter(
    "CaseWidth", "Case", 0.0, "Total width (0 = smallest)",
    "Outside width across the batteries, with latches and everything else; 0 for as narrow as possible", step=1.0,
)
CLOSING = [
    Parameter(
        "Closure", "Closure", CLOSURES, "Type",
        "How the lid closes. Without a lid, the sides can be thin walls that curve over the batteries to hold them",
    ),
    Parameter(
        "CoverOpening", "Closure", BARE, "Cover leaves bare",
        "Side of the box that the cover leaves bare. Bottom: the cover lifts off. Any other: the box pulls out like a drawer",
    ),
    GRIP,
    Parameter("HingeEdge", "Closure", list(EDGES), "Hinge edge", "Edge of the lid with the hinge. Back and Front run along the batteries"),
    Parameter(
        "HingeStyle", "Closure", HINGES, "Hinge style",
        "Hooks outside: on the lid, under ledges on the outside. Slots inside: tabs on the lid go into slots "
        "in the wall, and nothing sticks out. Screws outside: the lid stays on, and turns on a screw and nut in each hinge",
    ),
    *SLOTTED,
    SCREW_DIAMETER.but(tip=SCREW_DIAMETER.tip + " It fills in the usual insert size"),
    SCREW_LENGTH.but(setting="LidScrewLength"),
    SCREW_HEAD.but(setting="LidScrewHead"),
    Parameter("ScrewInto", "Closure", FASTENERS, "Screw into", "What the screws hold on to in the base", setting="LidScrewInto"),
    *INSERT,
    LATCH_COUNT.but(tip="Number of latches opposite the hooks"),
    LATCH_STYLE,
    Parameter(
        "LatchScrewLength", "Closure", 12.0, "Latch and hinge screw length",
        "Length of the screws of latches and hinges, without the head. It sets their width", setting="ScrewLength",
    ),
    NUT_CLEARANCE,
    SNAP_ENGAGEMENT.but(
        tip="How far the snap or latch must flex to close, or how far curved sides reach over the batteries. More holds harder"
    ),
    *parameters.changed(
        TABS, TabWidth=dict(tip="Width of each tab or hook"), TabSpacing=dict(tip="Approximate distance between tabs or hooks")
    ),
]
CELL_FORMULAS = {
    "DividerHeight": "BatteryDiameter * 0.35",
    "BatterySpacing": "BatteryDiameter + 1.3 mm",
    "SpringFitted": "SpringCompressed + (SpringLength - SpringCompressed) * 0.4",
    **parameters.FORMULAS,
}


# --------------------------------------------------------------------------
# Usual sizes
# --------------------------------------------------------------------------


def usual_sizes(kind):
    """{parameter: value} for a battery type."""
    diameter, length = BATTERIES[kind]
    usual = contact_defaults(diameter)
    return {
        "BatteryDiameter": diameter,
        "BatteryLength": length,
        "NubHeight": NUBS.get(kind, 0.0),
        "SpringFitted": round(usual["solid"] + 0.4 * (usual["spring"] - usual["solid"]), 2),
        **{name: usual[key] for name, key, _label, _tip in _CONTACT_SIZES},
    }


def is_loading(obj):
    """Also during undo and redo, which bring back the other values themselves."""
    doc = obj.Document
    return "Restore" in obj.State or doc.Restoring or doc.Transacting


class CellCase(Case):
    """A case with these CELLS."""

    SIZE = "Outside length, width and height"
    START = {"BatteryType": "AA", "BatteryCount": 2}

    def onChanged(self, obj, name):
        if name == "BatteryType" and obj.BatteryType != CUSTOM:
            self.fill_in(obj, usual_sizes(obj.BatteryType))

    def fill_in(self, obj, sizes):
        """Fill in the usual sizes for something newly chosen."""
        if "ContentsShape" not in obj.PropertiesList:
            return  # still being created
        if is_loading(obj):
            return
        for name, value in sizes.items():
            if not parameters.has_formula(obj, name):
                parameters.put(obj, name, float(value))

    def add_properties(self, obj):
        super().add_properties(obj)
        obj.addProperty("App::PropertyString", "Contacts", "Result", "Battery contacts to buy", READ_ONLY)
        obj.addProperty("App::PropertyString", "Size", "Result", self.SIZE, READ_ONLY)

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
        obj.Contacts, obj.Size = result.contacts, size_text(result.size)
        super().store(obj, result, warnings, names)

    def summary(self, obj):
        needs = "; ".join(filter(None, (obj.Contacts, obj.Hardware)))
        return f"Size {obj.Size}. {self.fastened(obj)}{f'Needs {needs}. ' if needs else ''}{obj.Notes}"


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


# --------------------------------------------------------------------------
# The case
# --------------------------------------------------------------------------


class BatteryCase(CellCase):
    TITLE = "Battery case"
    MORE_SHAPES = ("Contents",)
    PARAMETERS = [
        *CELLS,
        *WIRES,
        CASE_LENGTH,
        CASE_WIDTH,
        Parameter(
            "CaseHeight", "Case", 0.0, "Total height (0 = smallest)",
            "Outside height, without contact tabs below or batteries above; 0 for as low as possible. Extra height goes below the batteries",
            step=1.0,
        ),
        *parameters.changed(
            WALLS, TopThickness=dict(default=1.6, tip="Lid thickness; sunk screw heads may need more"),
            GasketThickness=dict(tip="Thickness of the closed gasket; zero for no gasket. Not for sliding lids and drawers"),
        ),
        *CLOSING,
        *PRINTING,
    ]
    FORMULAS = {**CELL_FORMULAS, "WireHole": "WireDiameter * 2 + 0.4 mm"}
    ACTUAL = {"CaseLength": "ActualLength", "CaseWidth": "ActualWidth", "CaseHeight": "ActualHeight"}

    def actual(self, result):
        return result.size

    def add_properties(self, obj):
        super().add_properties(obj)
        obj.addProperty("App::PropertyPlacement", "Frame", "Case", "Where the case stands")
        self.onChanged(obj, "ScrewDiameter")  # the user's own default may need another insert

    def onChanged(self, obj, name):
        super().onChanged(obj, name)
        if name == "ScrewDiameter":
            self.fill_in(obj, dict(zip(("InsertHole", "InsertLength"), usual_insert(obj.ScrewDiameter.Value))))

    def clip_name(self, obj):
        return "Latch" if obj.Closure == HINGE_LATCH else None

    def hinged(self, obj, lid="Lid"):
        return obj.Closure in HINGED

    def uses(self, obj, part):
        if part == "Lid":
            return obj.Closure not in LIDLESS
        return super().uses(obj, part) and (part != "Gasket" or is_sealable(obj.Closure, obj.CoverOpening))

    def enabled(self, obj):
        return {
            "GasketThickness": is_sealable(obj.Closure, obj.CoverOpening),
            **dict.fromkeys(LIP_PARAMETERS, obj.GasketThickness.Value <= 0),
        }

    def shown(self, obj):
        closure = obj.Closure
        screwed, hinged, latch, cover = closure in SCREWED, closure in HINGED, closure == HINGE_LATCH, closure == COVER
        lid, wires = closure not in LIDLESS, obj.Connections == CHANNELS
        pivots = latch or hinged and obj.HingeStyle == PINS
        cell = super().shown(obj)
        return {
            **cell,
            "ContactTabWidth": cell["ContactTabWidth"] or wires,
            "DividerHeight": cell["DividerHeight"] and closure != CURVED,
            **dict.fromkeys(("WireDiameter", "WireHole"), wires),
            **parameters.edge_sizes(obj),
            **dict.fromkeys(("TopThickness", "GasketThickness", "LidEdge"), lid),
            "LidEdgeSize": lid and obj.LidEdge != parameters.SHARP,
            **dict.fromkeys(LIP_PARAMETERS, hinged or closure == SCREWS),
            "CoverOpening": cover,
            "GripLip": cover and obj.CoverOpening == BARE[0],
            **dict.fromkeys(("HingeEdge", "HingeStyle"), hinged),
            **dict.fromkeys(("CurvedTabs", "OpenSlots"), hinged and obj.HingeStyle == SLOTS),
            "ScrewDiameter": screwed or pivots,
            **dict.fromkeys(("ScrewLength", "ScrewHead", "ScrewInto"), screwed),
            **dict.fromkeys(("InsertHole", "InsertLength"), screwed and obj.ScrewInto == INSERTS),
            "NutClearance": pivots or screwed and obj.ScrewInto == NUTS,
            **dict.fromkeys(("LatchCount", "LatchStyle"), latch),
            "LatchScrewLength": pivots,
            "SnapEngagement": latch or closure in SNAPPED or closure == CURVED,
            "TabWidth": hinged or cover,
            "TabSpacing": hinged or cover and obj.CoverOpening == BARE[0],
        }

    def execute(self, obj):
        params = BatteryParams(
            **cells(obj),
            **parameters.values(
                obj, length_total="CaseLength", width_total="CaseWidth", height_total="CaseHeight", wire="WireDiameter", wire_hole="WireHole",
                side="SideWallThickness", corner="CornerRadius", bottom="BottomThickness", top="TopThickness", gasket="GasketThickness",
                lip="LipHeight", lip_width="LipWidth", grip="GripLip", nozzle="NozzleDiameter",
                layer="LayerHeight", clearance="FitClearance", closure="Closure", edge="HingeEdge", bare="CoverOpening",
                engagement="SnapEngagement", tab_width="TabWidth", tab_spacing="TabSpacing", screw="ScrewDiameter", screw_length="ScrewLength",
                insert_hole="InsertHole", insert_length="InsertLength", nut_clearance="NutClearance", latch_count="LatchCount",
                latch_screw_length="LatchScrewLength",
            ),
            **parameters.edges(obj),
            channels=obj.Connections == CHANNELS,
            slots=obj.HingeStyle == SLOTS,
            curved_tabs=obj.CurvedTabs,
            open_slots=obj.OpenSlots,
            pins=obj.HingeStyle == PINS,
            socket_head=obj.ScrewHead == SOCKET,
            nuts=obj.ScrewInto == NUTS,
            flat_latch=obj.LatchStyle == FLAT,
        )
        result = battery_case.build(params)
        self.store(obj, result, [], naming.for_batteries(result, params))


def create(doc):
    """Create a battery case.  The document still needs joints.update(doc) or a recompute."""
    case = assembly.new_case(doc, BatteryCase, "BatteryCase", "ViewProviderBattery")
    assembly.assemble(case, "BatteryAssembly")
    assembly.draw(case, "Batteries", "Contents", "Batteries and contacts (not to print)")
    return case
