# SPDX-License-Identifier: MIT
"""Command, parameter panel and view providers."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import case as model

ICON = os.path.join(model.ICONS, "SnapFitCase.svg")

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
    "LatchCount": "Number of latches",
    "LatchStyle": "Latch style",
    "ScrewDiameter": "Screw diameter",
    "ScrewLength": "Screw length",
    "NutClearance": "Nut clearance",
    "TeardropHoles": "Teardrop holes",
}


class CasePanel:
    """Edits a case live.  OK keeps the changes, Cancel undoes all of them."""

    def __init__(self, case):
        self.case = case
        self.doc = case.Document
        self.inputs = {}
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Snap-fit case")
        layout = QtWidgets.QVBoxLayout(self.form)
        self.message = QtWidgets.QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        loader = Gui.UiLoader()
        groups = {}
        for name, kind, group, default, tip in model.PARAMETERS:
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
                    widget.setProperty("maximum", 99)
                else:
                    widget.setProperty("minimum", 0.0)
                    widget.setProperty("singleStep", 1.0 if default >= 5 else 0.1)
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
            groups[group].addRow(LABELS[name], widget)
        self.latch_box = groups["Latches"].parentWidget()
        self.reverse = QtWidgets.QCheckBox("Build on the other side of the plane")
        self.reverse.setChecked(case.Reversed)
        self.reverse.toggled.connect(lambda on: self.set("Reversed", on))
        groups["Case"].addRow(self.reverse)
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
        self.enable()
        self.timer.start()

    def changed(self, name):
        if not self.has_formula(name):
            value = self.inputs[name].property("value")
            now = getattr(self.case, name)
            if abs(float(getattr(value, "Value", value)) - float(getattr(now, "Value", now))) > 1e-9:
                setattr(self.case, name, value)
        self.timer.start()

    def enable(self):
        self.inputs["SnapEngagement"].setEnabled(self.case.Closure != model.CLIPS)
        self.latch_box.setVisible(self.case.Closure == model.LATCHES)

    def recompute(self):
        self.doc.recompute()
        if model.arrange(self.case):
            self.doc.recompute()
        self.show_formula_results()
        self.report()

    def show_formula_results(self):
        """A formula's value can change because of an edit somewhere else."""
        for name, widget in self.inputs.items():
            if self.has_formula(name):
                widget.blockSignals(True)
                kind = "checked" if isinstance(widget, QtWidgets.QCheckBox) else "value"
                widget.setProperty(kind, getattr(self.case, name))
                widget.blockSignals(False)

    def report(self):
        if not self.case.isValid():
            self.message.setText(f"<b>Cannot build:</b> {self.case.getStatusString()}")
            return False
        kind = {model.SNAP: "tab", model.CLIPS: "clip", model.LATCHES: "latch"}[self.case.Closure]
        count = self.case.TabCount
        if count != 1:
            kind += "es" if kind == "latch" else "s"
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


def edit(case):
    if Gui.Control.activeDialog():
        return False
    case.Document.openTransaction("Edit snap-fit case")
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


class ViewProviderPart(ViewProviderCase):
    def doubleClicked(self, vobj):
        return edit(vobj.Object.Case)

    def setupContextMenu(self, vobj, menu):
        menu.addAction("Edit case parameters").triggered.connect(lambda: edit(vobj.Object.Case))


class CreateCase:
    def GetResources(self):
        return {
            "Pixmap": ICON,
            "MenuText": "Snap-fit case",
            "ToolTip": "Create a two-part case around the selected closed outline "
            "(a sketch, a flat face, or closed edges)",
        }

    def IsActive(self):
        return (
            App.ActiveDocument is not None
            and not Gui.Control.activeDialog()
            and len(Gui.Selection.getSelectionEx()) == 1
        )

    def Activated(self):
        picked = Gui.Selection.getSelectionEx()[0]
        doc = picked.Document
        doc.openTransaction("Create snap-fit case")
        try:
            case = model.create(doc, picked.Object, picked.SubElementNames)
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(f"Could not create the case: {exc}\n")
            return
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Control.showDialog(CasePanel(case))
        Gui.SendMsgToActiveView("ViewFit")
