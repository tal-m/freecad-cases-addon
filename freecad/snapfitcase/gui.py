# SPDX-License-Identifier: MIT
"""Commands, parameter panel and view providers."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import battery_case, board_case, openings, presets
from . import case as model

ICON = os.path.join(model.ICONS, "SnapFitCase.svg")
BATTERY_ICON = os.path.join(model.ICONS, "BatteryCase.svg")
BOARD_ICON = os.path.join(model.ICONS, "BoardCase.svg")
OPENINGS_ICON = os.path.join(model.ICONS, "Openings.svg")
PRESETS_ICON = os.path.join(model.ICONS, "Presets.svg")

LABELS = {
    "TotalHeight": "Total height",
    "SplitHeight": "Split height",
    "SideWallThickness": "Side wall thickness",
    "BottomThickness": "Bottom thickness",
    "TopThickness": "Top thickness",
    "GasketThickness": "Gasket thickness",
    "NozzleDiameter": "Nozzle diameter",
    "LayerHeight": "Layer height",
    "FitClearance": "Fit clearance",
    "Closure": "Type",
    "TabWidth": "Tab, clip or hook width",
    "TabSpacing": "Approximate spacing",
    "SnapEngagement": "Snap engagement",
    "HingeSide": "Hinge side (0 = longest)",
    "LatchCount": "Number of latches or catches",
    "LatchStyle": "Latch style",
    "ScrewDiameter": "Screw diameter",
    "ScrewLength": "Screw length",
    "NutClearance": "Nut clearance",
    "TeardropHoles": "Teardrop holes",
    # Battery case
    "BatteryType": "Battery type",
    "BatteryCount": "Number of batteries",
    "Wiring": "Wiring",
    "BatteryDiameter": "Battery diameter",
    "BatteryLength": "Battery length",
    "DividerHeight": "Divider height",
    "ContactWidth": "Contact width",
    "ContactHeight": "Contact height",
    "ContactThickness": "Contact thickness at the edges",
    "Connections": "Connections",
    "MetalThickness": "Metal thickness",
    "ContactTabWidth": "Solder tab width",
    "ContactTabLength": "Solder tab length",
    "DimpleBase": "Dimple diameter, base",
    "DimpleTop": "Dimple diameter, top",
    "SpringDiameter": "Spring diameter",
    "SpringCompressed": "Spring length, fully compressed",
    "NubHeight": "Plus nub height",
    "CaseLength": "Total length (0 = smallest)",
    "CaseWidth": "Total width (0 = smallest)",
    "CaseHeight": "Total height (0 = smallest)",
    "HingeEdge": "Hinge edge",
    "CoverOpening": "Cover leaves bare",
    "HingeStyle": "Hinge style",
    "DimpleHeight": "Dimple height",
    "SpringLength": "Spring length, free",
    "SpringFitted": "Spring length, with battery",
    "BatterySpacing": "Spring to dimple distance",
    "DoubleContactWidth": "Double contact width",
    "WireDiameter": "Wire diameter",
    "WireHole": "Wire hole (0 = none)",
    "ScrewHead": "Screw head",
    "ScrewInto": "Screw into",
    "InsertHole": "Insert hole diameter",
    "InsertLength": "Insert length",
    "LatchScrewLength": "Latch screw length",
    # Board case
    "BoardThickness": "Board thickness",
    "BoardToBottom": "Board to bottom",
    "BoardToTray": "Board to tray",
    "BoardScrews": "Screws go",
    "FastenWith": "Screw into",
    "BoardScrewLength": "Screw length (0 = automatic)",
    "SpacerDiameter": "Spacer diameter (0 = automatic)",
    "TrayHeldBy": "Held in the case by",
    "HoldingScrewDiameter": "Holding screw diameter",
    "TrayPlacing": "Position",
    "TrayRotation": "Rotation (degrees)",
    "TrayX": "Offset in X",
    "TrayY": "Offset in Y",
    "TrayThickness": "Tray thickness",
    # Openings
    "Style": "Style",
    "BevelWidth": "Bevel width (0 = widest)",
    "PaneThickness": "Pane thickness",
    "PaneLedge": "Pane ledge",
    "SkinThickness": "Skin thickness (0 = thinnest)",
    "CirclesAre": "Circles are",
    "PostHeight": "Post height",
    "PostFastener": "Screw into",
    "PostInsertHole": "Insert hole (0 = usual)",
    "PostInsertLength": "Insert length (0 = usual)",
}
# In the panel of a board case
BOARD_LABELS = {
    "SplitHeight": "Split height (0 = automatic)",
    "InsertHole": "Insert hole (0 = usual)",
    "InsertLength": "Insert length (0 = usual)",
    "ScrewDiameter": "Latch screw diameter",
    "ScrewLength": "Latch screw length",
}


def shown(case):
    """{parameter group or parameter: visible} for this case's closure."""
    if isinstance(case.Proxy, battery_case.BatteryCase):
        return battery_case.shown(case)
    if isinstance(case.Proxy, board_case.BoardCase):
        return board_case.shown(case)
    if isinstance(case.Proxy, openings.Openings):
        return openings.shown(case)
    latch = case.Closure == model.LATCHES
    names = ("LatchStyle", "ScrewDiameter", "ScrewLength", "NutClearance", "TeardropHoles")
    return {"Hinge and latches": case.Closure in model.HINGED, **{name: latch for name in names}}


def enabled(case):
    if isinstance(case.Proxy, openings.Openings):
        return {}
    if isinstance(case.Proxy, battery_case.BatteryCase):
        return {"GasketThickness": battery_case.gasket_fits(case)}
    return {"SnapEngagement": case.Closure != model.CLIPS}


class CasePanel:
    """Edits a case live.  OK keeps the changes, Cancel undoes all of them."""

    def __init__(self, case):
        self.case = case
        self.doc = case.Document
        self.inputs = {}
        self.form = QtWidgets.QWidget()
        battery = isinstance(case.Proxy, battery_case.BatteryCase)
        board = isinstance(case.Proxy, board_case.BoardCase)
        self.form.setWindowTitle("Board case" if board else "Battery case" if battery else "Snap-fit case")
        labels = {**LABELS, **BOARD_LABELS} if board else LABELS
        layout = QtWidgets.QVBoxLayout(self.form)
        self.message = QtWidgets.QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        loader = Gui.UiLoader()
        self.groups = groups = {}
        for name, kind, group, default, tip in case.Proxy.PARAMETERS:
            if group not in groups:
                box = QtWidgets.QGroupBox(group)
                groups[group] = QtWidgets.QFormLayout(box)
                layout.addWidget(box)
            if kind == "App::PropertyEnumeration":
                widget = QtWidgets.QComboBox()
                widget.addItems(default)
                widget.setCurrentText(getattr(case, name))
                widget.currentTextChanged.connect(lambda text, n=name: self.set(n, text))
            elif kind == "App::PropertyBool":
                widget = QtWidgets.QCheckBox()
                widget.setChecked(getattr(case, name))
                QtCore.QObject.connect(  # by name, as below
                    widget, QtCore.SIGNAL("toggled(bool)"), lambda on, n=name: self.set(n, on)
                )
            else:
                whole = kind == "App::PropertyInteger"
                widget = loader.createWidget("Gui::IntSpinBox" if whole else "Gui::QuantitySpinBox")
                if not whole:
                    widget.setProperty("unit", "mm")
                if whole:
                    widget.setProperty("minimum", default)
                    widget.setProperty("maximum", 6 if name == "BatteryCount" else 99)
                else:
                    widget.setProperty("minimum", -999.0 if kind == "App::PropertyDistance" else 0.0)
                    widget.setProperty("singleStep", 1.0 if default >= 5 or name.startswith("Case") else 0.1)
                widget.setProperty("value", getattr(case, name))
                binding = Gui.ExpressionBinding(widget)
                binding.bind(case, name)
                binding.setAutoApply(True)
                # Connected by name on purpose.  PySide can mistake this field for a deleted one
                # from an earlier panel, and then widget.valueChanged belongs to the dead one.
                QtCore.QObject.connect(
                    widget,
                    QtCore.SIGNAL("valueChanged(int)" if whole else "valueChanged(double)"),
                    lambda _v, n=name: self.changed(n),
                )
            widget.setToolTip(tip)
            widget.setObjectName(name)
            self.inputs[name] = widget
            groups[group].addRow(labels[name], widget)
        if "Reversed" in case.PropertiesList:
            self.reverse = QtWidgets.QCheckBox("Bottom of the case on the other side of the sketch" if board else "Build on the other side of the plane")
            self.reverse.setChecked(case.Reversed)
            self.reverse.toggled.connect(lambda on: self.set("Reversed", on))
            groups["Board" if board else "Case"].addRow(self.reverse)
        layout.addStretch()
        self.timer = QtCore.QTimer(self.form)
        self.timer.setSingleShot(True)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.recompute)
        self.enable()
        self.report()

    def has_formula(self, name):
        return any(path.lstrip(".") == name for path, _ in self.case.ExpressionEngine)

    def set(self, name, value):
        setattr(self.case, name, value)
        self.show_changes()
        self.enable()
        self.timer.start()

    def changed(self, name):
        if not self.has_formula(name):
            value = self.inputs[name].property("value")
            now = getattr(self.case, name)
            if abs(float(getattr(value, "Value", value)) - float(getattr(now, "Value", now))) > 1e-9:
                setattr(self.case, name, value)
                self.show_changes(name)
        self.timer.start()

    def enable(self):
        for name, on in enabled(self.case).items():
            self.inputs[name].setEnabled(on)
        for name, on in shown(self.case).items():
            if name in self.groups:
                self.groups[name].parentWidget().setVisible(on)
            else:
                widget = self.inputs[name]
                widget.setVisible(on)
                widget.parentWidget().layout().labelForField(widget).setVisible(on)

    def recompute(self):
        self.doc.recompute()
        if model.arrange(self.case):
            self.doc.recompute()
        self.show_changes()
        self.report()

    def show_changes(self, but=None):
        """Show values that changed without being typed: results of formulas, and the usual sizes
        for a newly chosen battery or screw."""
        for name, widget in self.inputs.items():
            if name == but or isinstance(widget, QtWidgets.QComboBox):
                continue
            kind = "checked" if isinstance(widget, QtWidgets.QCheckBox) else "value"
            now, seen = getattr(self.case, name), widget.property(kind)
            if abs(float(getattr(now, "Value", now)) - float(getattr(seen, "Value", seen))) > 1e-9:
                widget.blockSignals(True)
                widget.setProperty(kind, now)
                widget.blockSignals(False)

    def report(self):
        if not self.case.isValid():
            self.message.setText(f"<b>Cannot build:</b> {self.case.getStatusString()}")
            return False
        if isinstance(self.case.Proxy, (battery_case.BatteryCase, board_case.BoardCase)):
            text = [f"Needs {self.case.Contacts}" + (f"; {self.case.Hardware}." if self.case.Hardware else ".")]
            text.insert(0, f"Size {self.case.Size}.")
            self.message.setText(" ".join(text + [self.case.Notes]))
            return True
        kind = {model.SNAP: "tab", model.CLIPS: "clip", model.LATCHES: "latch", model.SPRINGS: "spring catch"}[self.case.Closure]
        count = self.case.TabCount
        if count != 1:
            kind += "es" if kind.endswith("ch") else "s"
        hardware = f" Needs {self.case.Hardware}." if self.case.Hardware else ""
        self.message.setText(f"{count} {kind}.{hardware} {self.case.Notes}")
        return True

    def accept(self):
        self.timer.stop()
        for widget in self.inputs.values():
            widget.clearFocus()  # commits a half-typed value
        self.timer.stop()
        self.recompute()
        if not self.case.isValid():
            return False
        self.doc.commitTransaction()
        Gui.Control.closeDialog()
        return True

    def reject(self):
        self.timer.stop()
        self.doc.abortTransaction()
        Gui.Control.closeDialog()
        self.doc.recompute()
        return True


class OpeningsPanel(CasePanel):
    """The same for the openings of one sketch."""

    def __init__(self, obj):
        super().__init__(obj)
        self.form.setWindowTitle("Openings")
        self.sketch = obj.Sketch
        self.place = {}
        if self.sketch is not None and "Preset" in self.sketch.PropertiesList:
            self.add_preset()
            self.report()

    def add_preset(self):
        """Fields for the ready-made sketch, above the others."""
        box = QtWidgets.QGroupBox("Preset")
        rows = QtWidgets.QFormLayout(box)
        self.form.layout().insertWidget(1, box)
        self.preset = QtWidgets.QComboBox()
        self.preset.setObjectName("Preset")
        self.preset.addItems(list(presets.PRESETS))
        self.preset.setCurrentText(self.sketch.Preset)
        self.preset.setToolTip("Draws the sketch again, so changes made in it are lost")
        self.preset.currentTextChanged.connect(lambda text: self.redraw(name=text))
        rows.addRow("For", self.preset)
        for label, name, value in zip(("Middle, X", "Middle, Y"), "XY", presets.position(self.sketch)):
            widget = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
            widget.setObjectName("Preset" + name)
            widget.setProperty("unit", "mm")
            widget.setProperty("minimum", -9999.0)
            widget.setProperty("singleStep", 0.5)
            widget.setToolTip("Seen from outside. On a board case, 0 is the origin of the board's sketch, on the side of the board that faces the bottom")
            if value is None:
                widget.setEnabled(False)  # placed in another way, in the sketch
            else:
                widget.setProperty("value", App.Units.Quantity(value, App.Units.Length))
            QtCore.QObject.connect(widget, QtCore.SIGNAL("valueChanged(double)"), lambda _v, n=name: self.move(n))
            self.place[name] = widget
            rows.addRow(label, widget)
        self.rotation = QtWidgets.QComboBox()
        self.rotation.setObjectName("PresetRotation")
        self.rotation.addItems(presets.ROTATIONS)
        self.rotation.setCurrentText(self.sketch.PresetRotation)
        self.rotation.currentTextChanged.connect(lambda text: self.redraw(rotation=text))
        rows.addRow("Rotation (degrees)", self.rotation)

    def move(self, name):
        value = self.place[name].property("value")
        self.sketch.setDatum(name, value)
        self.timer.start()

    def redraw(self, name=None, rotation=None):
        old = self.sketch.Preset
        presets.apply(self.case, name, rotation)
        if name and self.case.Label.rstrip("0123456789") == old:  # not renamed by the user
            self.case.Label = name
        for key, widget in self.place.items():
            widget.setEnabled(True)
        for key in ("Style", "CirclesAre", "PostFastener"):
            self.inputs[key].blockSignals(True)
            self.inputs[key].setCurrentText(getattr(self.case, key))
            self.inputs[key].blockSignals(False)
        self.show_changes()
        self.enable()
        self.timer.start()

    def recompute(self):
        self.doc.recompute()
        self.report()

    def report(self):
        if not self.case.isValid():
            return super().report()
        needs = f"Needs {self.case.Hardware}. " if self.case.Hardware else ""
        text = needs + self.case.Notes
        sketch = self.case.Sketch
        if sketch is not None and "Preset" in sketch.PropertiesList:
            text = f"{presets.about(sketch.Preset)} {text}"
        self.message.setText(text)
        self.message.setVisible(bool(text))
        return True


def edit_openings(obj):
    if Gui.Control.activeDialog():
        return False
    obj.Document.openTransaction("Edit openings")
    Gui.Control.showDialog(OpeningsPanel(obj))
    return True


def edit(case):
    if Gui.Control.activeDialog():
        return False
    case.Document.openTransaction("Edit case")
    Gui.Control.showDialog(CasePanel(case))
    return True


class Arranger:
    """Adds and removes clips after a change made outside the panel, such as in a spreadsheet."""

    def __init__(self):
        self.waiting = set()

    def slotRecomputedDocument(self, doc):
        # Objects cannot be added while the recompute is still finishing.
        if doc.Name not in self.waiting and doc.findObjects("App::FeaturePython"):
            self.waiting.add(doc.Name)
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.run(name))

    def run(self, name):
        self.waiting.discard(name)
        doc = App.listDocuments().get(name)
        if doc is None or doc.Recomputing:
            return
        cases = [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), model.Case)]
        if not cases:
            return
        own = not doc.HasPendingTransaction
        if own:
            doc.openTransaction("Update clips and latches")
        changed = any([model.arrange(c) for c in cases])
        if changed:
            doc.recompute()
        if own:
            doc.commitTransaction() if changed else doc.abortTransaction()


class ViewProviderCase:
    def __init__(self, vobj):
        vobj.Proxy = self

    def getIcon(self):
        return ICON

    def doubleClicked(self, vobj):
        return edit(vobj.Object)

    def setupContextMenu(self, vobj, menu):
        menu.addAction("Edit case parameters").triggered.connect(lambda: edit(vobj.Object))

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderBattery(ViewProviderCase):
    def getIcon(self):
        return BATTERY_ICON


class ViewProviderBoard(ViewProviderCase):
    def getIcon(self):
        return BOARD_ICON


class ViewProviderPart(ViewProviderCase):
    def doubleClicked(self, vobj):
        return edit(vobj.Object.Case)

    def setupContextMenu(self, vobj, menu):
        menu.addAction("Edit case parameters").triggered.connect(lambda: edit(vobj.Object.Case))


class ViewProviderContents(ViewProviderPart):
    def getIcon(self):
        return BATTERY_ICON


class ViewProviderOpenings(ViewProviderCase):
    def getIcon(self):
        return OPENINGS_ICON

    def claimChildren(self):
        return [self.sketch] if getattr(self, "sketch", None) else []

    def attach(self, vobj):
        self.sketch = getattr(vobj.Object, "Sketch", None)

    def updateData(self, obj, name):
        if name == "Sketch":
            self.sketch = obj.Sketch

    def doubleClicked(self, vobj):
        return edit_openings(vobj.Object)

    def setupContextMenu(self, vobj, menu):
        menu.addAction("Edit openings").triggered.connect(lambda: edit_openings(vobj.Object))


class CreateOpenings:
    def GetResources(self):
        return {
            "Pixmap": OPENINGS_ICON,
            "MenuText": "Openings",
            "ToolTip": "Cut openings, or add mounting posts, from a sketch on an outside face of a case's Base or Lid",
        }

    def IsActive(self):
        if App.ActiveDocument is None or Gui.Control.activeDialog():
            return False
        picked = Gui.Selection.getSelection()
        return len(picked) == 1 and openings.owner(picked[0]) is not None

    def Activated(self):
        sketch = Gui.Selection.getSelection()[0]
        doc = sketch.Document
        doc.openTransaction("Create openings")
        try:
            obj = openings.create(sketch)
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(f"Could not create the openings: {exc}\n")
            return
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Control.showDialog(OpeningsPanel(obj))


def _picked():
    """The one selected object, and the name of its selected face if any."""
    picked = Gui.Selection.getSelectionEx()
    if len(picked) != 1 or len(picked[0].SubElementNames) > 1:
        return None
    return picked[0].Object, "".join(picked[0].SubElementNames)


class CreatePreset:
    def GetResources(self):
        return {
            "Pixmap": PRESETS_ICON,
            "MenuText": "Connector, light, button or display",
            "ToolTip": "Cut a ready-made opening, with posts for a display. Select a flat outside face of a case's "
            "Base or Lid, or one of its planes",
        }

    def IsActive(self):
        if App.ActiveDocument is None or Gui.Control.activeDialog():
            return False
        picked = _picked()
        return picked is not None and presets.support(*picked) is not None

    def Activated(self):
        obj, sub = _picked()
        doc = obj.Document
        doc.openTransaction("Create preset opening")
        try:
            made = presets.create(obj, sub)
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(f"Could not create the opening: {exc}\n")
            return
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Control.showDialog(OpeningsPanel(made))


class CreateCase:
    def GetResources(self):
        return {
            "Pixmap": ICON,
            "MenuText": "Case from outline",
            "ToolTip": "Create a two-part case around the selected closed outline "
            "(a sketch, a flat face, or closed edges)",
        }

    def IsActive(self):
        return (
            App.ActiveDocument is not None
            and not Gui.Control.activeDialog()
            and len(Gui.Selection.getSelectionEx()) == 1
        )

    create = staticmethod(model.create)

    def Activated(self):
        picked = Gui.Selection.getSelectionEx()[0]
        doc = picked.Document
        doc.openTransaction("Create case")
        try:
            case = self.create(doc, picked.Object, picked.SubElementNames)
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(f"Could not create the case: {exc}\n")
            return
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Control.showDialog(CasePanel(case))
        Gui.SendMsgToActiveView("ViewFit")


class CreateBoardCase(CreateCase):
    create = staticmethod(board_case.create)

    def GetResources(self):
        return {
            "Pixmap": BOARD_ICON,
            "MenuText": "Board case",
            "ToolTip": "Create a case for a circuit board with a battery tray above it. Select a sketch "
            "with the board's outline and a circle for each mounting hole",
        }


class CreateBatteryCase:
    def GetResources(self):
        return {
            "Pixmap": BATTERY_ICON,
            "MenuText": "Battery case",
            "ToolTip": "Create a box for 1 to 6 batteries, with slots for their contacts",
        }

    def IsActive(self):
        return not Gui.Control.activeDialog()

    def Activated(self):
        doc = App.ActiveDocument or App.newDocument()
        doc.openTransaction("Create battery case")
        try:
            case = battery_case.create(doc)
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(f"Could not create the battery case: {exc}\n")
            return
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Control.showDialog(CasePanel(case))
        Gui.activeDocument().activeView().viewIsometric()
        Gui.SendMsgToActiveView("ViewFit")
