# SPDX-License-Identifier: MIT
"""The parametric battery case: its parameters, and the usual sizes behind them."""

import FreeCAD as App

from . import battery
from . import case as model

CUSTOM = "Custom"
TYPES = list(battery.BATTERIES) + [CUSTOM]
WIRING = ["Series", "Parallel"]
HEADS = ["Countersunk (Phillips)", "Socket cap (hex)"]
FASTENERS = ["Heat-set inserts", "Nuts"]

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
    ("DividerHeight", "App::PropertyLength", "Batteries", 5.0,
     "Height of the thin walls between the batteries; low makes them easier to take out"),
    ("ContactWidth", "App::PropertyLength", "Contacts", _AA["width"], _USUAL + "Width of a single contact"),
    ("ContactHeight", "App::PropertyLength", "Contacts", _AA["height"], _USUAL + "Height of the contacts"),
    ("ContactThickness", "App::PropertyLength", "Contacts", _AA["thickness"], _USUAL + "Plate thickness"),
    ("DimpleHeight", "App::PropertyLength", "Contacts", _AA["dimple"],
     _USUAL + "How far the plus contact stands out from its plate"),
    ("SpringLength", "App::PropertyLength", "Contacts", _AA["spring"],
     _USUAL + "Length of the free spring from its plate"),
    ("SpringFitted", "App::PropertyLength", "Contacts", _AA["fitted"],
     _USUAL + "Length of the spring when a battery presses on it; about half the free length"),
    ("BatterySpacing", "App::PropertyLength", "Contacts", 15.8,
     "Distance from the spring to the dimple on a double contact. It also spaces the batteries"),
    ("DoubleContactWidth", "App::PropertyLength", "Contacts", 27.3, "Width of a double contact"),
    ("WireDiameter", "App::PropertyLength", "Contacts", 1.6,
     "Outside diameter of the wires; zero for no wire channels"),
    ("WireHole", "App::PropertyLength", "Contacts", 3.6,
     "Diameter of the hole for the wires in the end wall; zero for none"),
    ("SideWallThickness", "App::PropertyLength", "Case", 2.0, "Side wall thickness"),
    ("BottomThickness", "App::PropertyLength", "Case", 1.2, "Bottom thickness"),
    ("TopThickness", "App::PropertyLength", "Case", 1.6, "Lid thickness; sunk screw heads may need more"),
    ("GasketThickness", "App::PropertyLength", "Case", 0.0,
     "Thickness of the closed gasket; zero for no gasket. Not for sliding lids"),
    ("Closure", "App::PropertyEnumeration", "Closure", battery.CLOSURES, "How the lid closes"),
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
     "How far the snap or latch must flex to close. More holds harder"),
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
    "DoubleContactWidth": "BatterySpacing + ContactWidth",
    "WireHole": "WireDiameter * 2 + 0.4 mm",
    "SnapEngagement": "NozzleDiameter",
    "NutClearance": "FitClearance",
}


def shown(case):
    """{parameter: whether this closure uses it}"""
    b, closure = battery, case.Closure
    screwed, latch = closure in b.SCREWED, closure == b.HINGE_LATCH
    snapped = closure in b.SNAPPED
    nuts = screwed and case.ScrewInto == FASTENERS[1]
    inserts = screwed and not nuts
    return {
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
        "SnapEngagement": snapped or latch,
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
        self._add_results(add)
        add("Part::PropertyPartShape", "ContentsShape", "Internal", "", 4)

    def onDocumentRestored(self, obj):
        self._add_properties(obj, restored=True)
        for name, options in (("BatteryType", TYPES), ("Closure", battery.CLOSURES)):
            if obj.getEnumerationsOfProperty(name) != options:  # saved by an older version
                current = getattr(obj, name)
                setattr(obj, name, options)
                setattr(obj, name, current)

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
            d, length = battery.BATTERIES[obj.BatteryType]
            usual = battery.contact_defaults(d)
            sizes = {
                "BatteryDiameter": d,
                "BatteryLength": length,
                "ContactWidth": usual["width"],
                "ContactHeight": usual["height"],
                "ContactThickness": usual["thickness"],
                "DimpleHeight": usual["dimple"],
                "SpringLength": usual["spring"],
                "SpringFitted": usual["fitted"],
            }
        for key, value in sizes.items():
            if not model._has_formula(obj, key):
                model._put(obj, key, float(value))

    def execute(self, obj):
        result = battery.build(
            battery.BatteryParams(
                diameter=obj.BatteryDiameter.Value,
                length=obj.BatteryLength.Value,
                count=obj.BatteryCount,
                parallel=obj.Wiring == WIRING[1],
                divider=obj.DividerHeight.Value,
                pitch=obj.BatterySpacing.Value,
                plate_width=obj.ContactWidth.Value,
                double_width=obj.DoubleContactWidth.Value,
                plate_height=obj.ContactHeight.Value,
                plate_thickness=obj.ContactThickness.Value,
                dimple=obj.DimpleHeight.Value,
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
        )
        obj.Contacts = result.contacts
        obj.ContentsShape = result.contents
        self._store(obj, result, [])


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
