# SPDX-License-Identifier: MIT
"""The parametric battery case: its parameters, and the usual sizes behind them."""

import FreeCAD as App

from . import battery, naming
from . import case as model

CUSTOM = "Custom"
TYPES = list(battery.BATTERIES) + [CUSTOM]
WIRING = ["Series", "Parallel"]
HEADS = ["Countersunk (Phillips)", "Socket cap (hex)"]
FASTENERS = ["Heat-set inserts", "Nuts"]
CONNECTIONS = ["Tabs through the floor", "Wire channels", "No contact wiring"]
HINGES = ["Hooks outside", "Slots inside"]

_AA = battery.contact_defaults(battery.BATTERIES["AA"][0])
_USUAL = "Filled in for the battery type; measure yours. "

# name, type, group, default, description
PARAMETERS = [
    ("BatteryType", "App::PropertyEnumeration", "Batteries", TYPES,
     "Choosing a type fills in the usual sizes of the battery and its contacts"),
    ("BatteryCount", "App::PropertyInteger", "Batteries", 1, "Number of batteries, 1 to 6"),
    ("Wiring", "App::PropertyEnumeration", "Batteries", WIRING,
     "Series: alternating directions, joined by double contacts. Parallel: all the same way, "
     "with single contacts for you to join with wires"),
    ("BatteryDiameter", "App::PropertyLength", "Batteries", 14.5, "Largest diameter"),
    ("BatteryLength", "App::PropertyLength", "Batteries", 50.5,
     "Largest length, over the plus nub. Protected lithium batteries are a few mm longer"),
    ("NubHeight", "App::PropertyLength", "Batteries", 1.0,
     "How far the plus nub stands out at least; 0 for flat batteries"),
    ("DividerHeight", "App::PropertyLength", "Batteries", 5.0,
     "Height of the thin walls between the batteries; low makes them easier to take out"),
    ("Connections", "App::PropertyEnumeration", "Contacts", CONNECTIONS,
     "Tabs through the floor: the solder tabs of the plus and minus contacts stick out below the case. "
     "Wire channels: wires run inside to one hole; the case is a little longer. "
     "No contact wiring: slots for the contacts, but no holes or channels"),
    ("ContactWidth", "App::PropertyLength", "Contacts", _AA["width"], _USUAL + "Width of a single contact"),
    ("DoubleContactWidth", "App::PropertyLength", "Contacts", _AA["double"], _USUAL + "Width of a double contact"),
    ("ContactHeight", "App::PropertyLength", "Contacts", _AA["height"],
     _USUAL + "Height of the contacts, without the solder tab"),
    ("ContactThickness", "App::PropertyLength", "Contacts", _AA["thickness"],
     _USUAL + "Thickness at the side edges, with their folded tabs: the slot is made for this"),
    ("MetalThickness", "App::PropertyLength", "Contacts", _AA["metal"], _USUAL + "Thickness of the sheet itself"),
    ("ContactTabWidth", "App::PropertyLength", "Contacts", _AA["tab"], _USUAL + "Width of the solder tab"),
    ("ContactTabLength", "App::PropertyLength", "Contacts", _AA["tab_length"],
     _USUAL + "How far the solder tab extends beyond the contact"),
    ("DimpleHeight", "App::PropertyLength", "Contacts", _AA["dimple"],
     _USUAL + "From the back of the plus contact to the top of its dimple"),
    ("DimpleBase", "App::PropertyLength", "Contacts", _AA["dimple_base"], _USUAL + "Dimple diameter at its base"),
    ("DimpleTop", "App::PropertyLength", "Contacts", _AA["dimple_top"], _USUAL + "Dimple diameter at its top"),
    ("SpringDiameter", "App::PropertyLength", "Contacts", _AA["spring_width"], _USUAL + "Largest diameter of the spring"),
    ("SpringLength", "App::PropertyLength", "Contacts", _AA["spring"],
     _USUAL + "Length of the free spring from its plate"),
    ("SpringCompressed", "App::PropertyLength", "Contacts", _AA["solid"],
     _USUAL + "Length of the spring when it is fully compressed"),
    ("SpringFitted", "App::PropertyLength", "Contacts", 4.75,
     "Length of the spring when a battery presses on it, between the two lengths above"),
    ("BatterySpacing", "App::PropertyLength", "Contacts", 15.8,
     "Distance from the spring to the dimple on a double contact. It also spaces the batteries"),
    ("WireDiameter", "App::PropertyLength", "Contacts", 1.6,
     "Outside diameter of the wires"),
    ("WireHole", "App::PropertyLength", "Contacts", 3.6,
     "Diameter of the hole for the wires in the end wall; zero for none"),
    ("CaseLength", "App::PropertyLength", "Case", 0.0,
     "Outside length along the batteries, with latches and everything else; 0 for as short as possible"),
    ("CaseWidth", "App::PropertyLength", "Case", 0.0,
     "Outside width across the batteries, with latches and everything else; 0 for as narrow as possible"),
    ("CaseHeight", "App::PropertyLength", "Case", 0.0,
     "Outside height, without contact tabs below or batteries above; 0 for as low as possible. Extra height goes below the batteries"),
    ("SideWallThickness", "App::PropertyLength", "Case", 2.0, "Side wall thickness"),
    ("BottomThickness", "App::PropertyLength", "Case", 1.2, "Bottom thickness"),
    ("TopThickness", "App::PropertyLength", "Case", 1.6, "Lid thickness; sunk screw heads may need more"),
    ("GasketThickness", "App::PropertyLength", "Case", 0.0,
     "Thickness of the closed gasket; zero for no gasket. Not for sliding lids"),
    ("Closure", "App::PropertyEnumeration", "Closure", battery.CLOSURES,
     "How the lid closes. Without a lid, the sides can be thin walls that curve over the batteries to hold them"),
    ("HingeEdge", "App::PropertyEnumeration", "Closure", list(battery.EDGES),
     "Edge of the lid with the hinge. Back and Front run along the batteries"),
    ("HingeStyle", "App::PropertyEnumeration", "Closure", HINGES,
     "Hooks outside: on the lid, under ledges on the outside. Slots inside: tabs on the lid go into slots "
     "in the wall, and nothing sticks out"),
    ("ScrewDiameter", "App::PropertyLength", "Closure", 3.0,
     "Nominal screw diameter, e.g. 2 for M2 or 3 for M3. It fills in the usual insert size"),
    ("ScrewLength", "App::PropertyLength", "Closure", 8.0,
     "Screw length: without the head for a socket cap, with it for a countersunk screw"),
    ("ScrewHead", "App::PropertyEnumeration", "Closure", HEADS,
     "Countersunk heads need a thinner lid; socket caps are sunk into a round recess"),
    ("ScrewInto", "App::PropertyEnumeration", "Closure", FASTENERS, "What the screws hold on to in the base"),
    ("InsertHole", "App::PropertyLength", "Closure", 4.0, "Hole for a heat-set insert; see its data sheet"),
    ("InsertLength", "App::PropertyLength", "Closure", 5.0, "Length of the heat-set inserts"),
    ("LatchCount", "App::PropertyInteger", "Closure", 1, "Number of latches opposite the hooks"),
    ("LatchStyle", "App::PropertyEnumeration", "Closure", model.LATCH_STYLES,
     "Pull lip: a lip that sticks out. Flat: level with its mounts, opened with a finger behind its lower end"),
    ("LatchScrewLength", "App::PropertyLength", "Closure", 16.0,
     "Length of the latch screws without the head. It sets the width of the latches"),
    ("NutClearance", "App::PropertyLength", "Closure", 0.15,
     "Gap per side around the nuts. Raise it if they are hard to push in, lower it if they fall out"),
    ("SnapEngagement", "App::PropertyLength", "Closure", 0.4,
     "How far the snap or latch must flex to close, or how far curved sides reach over the batteries. More holds harder"),
    ("TabWidth", "App::PropertyLength", "Closure", 12.0, "Width of each tab or hook"),
    ("TabSpacing", "App::PropertyLength", "Closure", 40.0, "Approximate distance between tabs or hooks"),
    ("NozzleDiameter", "App::PropertyLength", "Printing", 0.4, "Nozzle diameter"),
    ("LayerHeight", "App::PropertyLength", "Printing", 0.2, "Layer height"),
    ("FitClearance", "App::PropertyLength", "Printing", 0.15,
     "Gap per side between mating parts. Raise it if parts bind, lower it if they are loose"),
]
# Formulas by default: change or clear them like any other.
FORMULAS = {
    "DividerHeight": "BatteryDiameter * 0.35",
    "BatterySpacing": "BatteryDiameter + 1.3 mm",
    "SpringFitted": "SpringCompressed + (SpringLength - SpringCompressed) * 0.4",
    "WireHole": "WireDiameter * 2 + 0.4 mm",
    "SnapEngagement": "NozzleDiameter",
    "NutClearance": "FitClearance",
}


def usual_sizes(kind):
    """{parameter: value} for a battery type."""
    d, length = battery.BATTERIES[kind]
    usual = battery.contact_defaults(d)
    return {
        "BatteryDiameter": d,
        "BatteryLength": length,
        "NubHeight": battery.NUBS.get(kind, 0.0),
        "SpringFitted": round(usual["solid"] + 0.4 * (usual["spring"] - usual["solid"]), 2),
        **{name: usual[key] for name, key in CONTACT_SIZES.items()},
    }


CONTACT_SIZES = {
    "ContactWidth": "width",
    "DoubleContactWidth": "double",
    "ContactHeight": "height",
    "ContactThickness": "thickness",
    "MetalThickness": "metal",
    "ContactTabWidth": "tab",
    "ContactTabLength": "tab_length",
    "DimpleHeight": "dimple",
    "DimpleBase": "dimple_base",
    "DimpleTop": "dimple_top",
    "SpringDiameter": "spring_width",
    "SpringLength": "spring",
    "SpringCompressed": "solid",
}


def shown(case):
    """{parameter: whether this closure uses it}"""
    b, closure = battery, case.Closure
    screwed, latch = closure in b.SCREWED, closure == b.HINGE_LATCH
    snapped = closure in b.SNAPPED
    hinged, wires = closure in b.HINGED, case.Connections == CONNECTIONS[1]
    tabs = case.Connections == CONNECTIONS[0]
    nuts = screwed and case.ScrewInto == FASTENERS[1]
    inserts = screwed and not nuts
    return {
        "HingeEdge": hinged,
        "HingeStyle": hinged,
        "WireDiameter": wires,
        "WireHole": wires,
        "ContactTabLength": tabs,
        "ContactTabWidth": tabs or wires,
        "DividerHeight": case.BatteryCount > 1 and closure != b.CURVED,
        "TopThickness": closure not in b.LIDLESS,
        "GasketThickness": closure not in b.LIDLESS,
        "ScrewDiameter": screwed or latch,
        "ScrewLength": screwed,
        "ScrewHead": screwed,
        "ScrewInto": screwed,
        "InsertHole": inserts,
        "InsertLength": inserts,
        "NutClearance": nuts or latch,
        "LatchCount": latch,
        "LatchStyle": latch,
        "LatchScrewLength": latch,
        "SnapEngagement": snapped or latch or closure == b.CURVED,
        "TabWidth": closure in b.HINGED or closure == b.COVER,
        "TabSpacing": closure in b.HINGED or closure == b.COVER,
        "BatterySpacing": case.BatteryCount > 1,
        "DoubleContactWidth": case.BatteryCount > 1 and case.Wiring == WIRING[0],
    }


class BatteryCase(model.Case):
    PARAMETERS = PARAMETERS

    @staticmethod
    def extra_part(obj):
        return "Latch" if obj.Closure == battery.HINGE_LATCH else None

    @staticmethod
    def hinged(obj):
        return obj.Closure in battery.HINGED

    @staticmethod
    def uses(obj, part):
        if part == "Lid":
            return obj.Closure not in battery.LIDLESS
        return obj.GasketThickness.Value > 0 and obj.Closure in battery.SEALED

    def __init__(self, obj):
        obj.Proxy = self
        self._add_properties(obj)
        obj.BatteryType = "AA"
        obj.BatteryCount = 2
        for name, formula in FORMULAS.items():
            obj.setExpression(name, formula)

    def _add_properties(self, obj, restored=False):
        def add(kind, name, group, text, mode=0):
            if name in obj.PropertiesList:
                return False
            obj.addProperty(kind, name, group, text, mode)
            return True

        for name, kind, group, default, text in PARAMETERS:
            if add(kind, name, group, text):
                setattr(obj, name, default)
        add("App::PropertyPlacement", "Frame", "Case", "Where the case stands")
        add("App::PropertyString", "Contacts", "Result", "Battery contacts to buy", 1)
        add("App::PropertyString", "Size", "Result", "Outside length, width and height", 1)
        self._add_results(add)
        add("Part::PropertyPartShape", "ContentsShape", "Internal", "", 4)

    def onDocumentRestored(self, obj):
        old = "MetalThickness" not in obj.PropertiesList  # from version 0.7.0
        self._add_properties(obj, restored=True)
        if old:
            self._from_0_7_0(obj)
        for name, options in (("BatteryType", TYPES), ("Closure", battery.CLOSURES), ("Connections", CONNECTIONS)):
            if obj.getEnumerationsOfProperty(name) != options:  # saved by an older version
                current = getattr(obj, name)
                setattr(obj, name, options)
                setattr(obj, name, current)

    @staticmethod
    def _from_0_7_0(obj):
        """Keep the sizes and the wire channels.  Dimples used to be measured from the plate's front."""
        obj.Connections = CONNECTIONS[1]
        for path, formula in obj.ExpressionEngine:
            # A default formula then, a size of its own now
            if path.lstrip(".") == "DoubleContactWidth" and formula.replace(" ", "") == "BatterySpacing+ContactWidth":
                obj.setExpression("DoubleContactWidth", None)
        thickness = obj.ContactThickness.Value
        obj.MetalThickness = thickness
        dimple = next((e for path, e in obj.ExpressionEngine if path.lstrip(".") == "DimpleHeight"), None)
        if dimple:
            obj.setExpression("DimpleHeight", f"({dimple}) + ContactThickness")
        else:
            obj.DimpleHeight = obj.DimpleHeight.Value + thickness
        usual = battery.contact_defaults(obj.BatteryDiameter.Value)
        for name in ("ContactTabWidth", "ContactTabLength", "DimpleBase", "DimpleTop", "SpringDiameter", "SpringCompressed"):
            setattr(obj, name, usual[CONTACT_SIZES[name]])
        obj.SpringCompressed = min(obj.SpringCompressed.Value, 0.6 * obj.SpringFitted.Value)
        obj.NubHeight = battery.NUBS.get(obj.BatteryType, 0.0)

    def onChanged(self, obj, name):
        """Fill in the usual sizes for a newly chosen battery or screw."""
        if name not in ("BatteryType", "ScrewDiameter") or "ContentsShape" not in obj.PropertiesList:
            return  # still being created
        doc = obj.Document
        if "Restore" in obj.State or doc.Restoring or doc.Transacting:
            return  # loading, or undo and redo, which bring back the other values themselves
        if name == "ScrewDiameter":
            hole, length = battery.insert_defaults(obj.ScrewDiameter.Value)
            sizes = {"InsertHole": hole, "InsertLength": length}
        elif obj.BatteryType == CUSTOM:
            return
        else:
            sizes = usual_sizes(obj.BatteryType)
        for key, value in sizes.items():
            if not model._has_formula(obj, key):
                model._put(obj, key, float(value))

    def execute(self, obj):
        params = battery.BatteryParams(
            diameter=obj.BatteryDiameter.Value,
            length=obj.BatteryLength.Value,
            count=obj.BatteryCount,
            parallel=obj.Wiring == WIRING[1],
            divider=obj.DividerHeight.Value,
            nub=obj.NubHeight.Value,
            pitch=obj.BatterySpacing.Value,
            plate_width=obj.ContactWidth.Value,
            double_width=obj.DoubleContactWidth.Value,
            plate_height=obj.ContactHeight.Value,
            plate_thickness=obj.ContactThickness.Value,
            metal=obj.MetalThickness.Value,
            dimple=obj.DimpleHeight.Value,
            dimple_base=obj.DimpleBase.Value,
            dimple_top=obj.DimpleTop.Value,
            spring_width=obj.SpringDiameter.Value,
            solid=obj.SpringCompressed.Value,
            tab=obj.ContactTabWidth.Value,
            tab_length=obj.ContactTabLength.Value if obj.Connections == CONNECTIONS[0] else 0.0,
            channels=obj.Connections == CONNECTIONS[1],
            length_total=obj.CaseLength.Value,
            width_total=obj.CaseWidth.Value,
            height_total=obj.CaseHeight.Value,
            spring=obj.SpringLength.Value,
            fitted=obj.SpringFitted.Value,
            wire=obj.WireDiameter.Value,
            wire_hole=obj.WireHole.Value,
            side=obj.SideWallThickness.Value,
            bottom=obj.BottomThickness.Value,
            top=obj.TopThickness.Value,
            gasket=obj.GasketThickness.Value,
            nozzle=obj.NozzleDiameter.Value,
            layer=obj.LayerHeight.Value,
            clearance=obj.FitClearance.Value,
            closure=obj.Closure,
            edge=obj.HingeEdge,
            slots=obj.HingeStyle == HINGES[1],
            engagement=obj.SnapEngagement.Value,
            tab_width=obj.TabWidth.Value,
            tab_spacing=obj.TabSpacing.Value,
            screw=obj.ScrewDiameter.Value,
            screw_length=obj.ScrewLength.Value,
            socket_head=obj.ScrewHead == HEADS[1],
            nuts=obj.ScrewInto == FASTENERS[1],
            insert_hole=obj.InsertHole.Value,
            insert_length=obj.InsertLength.Value,
            nut_clearance=obj.NutClearance.Value,
            latch_count=obj.LatchCount,
            flat_latch=obj.LatchStyle == model.LATCH_STYLES[1],
            latch_screw_length=obj.LatchScrewLength.Value,
        )
        result = battery.build(params)
        obj.Contacts = result.contacts
        obj.Size = " x ".join(f"{v:.1f}" for v in result.size) + " mm"
        obj.ContentsShape = result.contents
        self._store(obj, result, [], naming.for_batteries(result, params))


class Contents:
    """The batteries and contacts, drawn in place; nothing to print."""

    def __init__(self, obj, case):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.Case = case

    def execute(self, obj):
        obj.Shape = obj.Case.ContentsShape.copy()
        obj.Placement = obj.Case.Frame

    def dumps(self):
        return None

    def loads(self, state):
        return None


def create(doc):
    """Create a battery case.  The document still needs case.update(doc) or a recompute."""
    case = doc.addObject("App::FeaturePython", "BatteryCase")
    BatteryCase(case)
    case.Label = "Battery case parameters"
    asm = model.assemble(case, "BatteryAssembly", "Battery case")
    contents = doc.addObject("Part::FeaturePython", "Batteries")
    Contents(contents, case)
    contents.Label = "Batteries and contacts (not to print)"
    asm.addObject(contents)
    if App.GuiUp:
        from . import gui

        gui.ViewProviderBattery(case.ViewObject)
        gui.ViewProviderContents(contents.ViewObject)
        contents.ViewObject.ShapeAppearance = App.Material(DiffuseColor=(0.80, 0.68, 0.38))
    return case
