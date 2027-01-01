# SPDX-License-Identifier: MIT
"""How the objects look and behave in the tree."""

import os

from PySide import QtCore, QtWidgets

import FreeCAD as App
import FreeCADGui as Gui

from . import arrange, panels
from .case import Case, all_of

ICONS = os.path.join(os.path.dirname(__file__), "icons")


def icon(name):
    return os.path.join(ICONS, name + ".svg")


class _Editable:
    """What opens a panel."""

    ICON = EDIT = ""

    def __init__(self, vobj):
        vobj.Proxy = self

    def getIcon(self):
        return icon(self.ICON)

    def edit(self, vobj):
        return panels.edit(vobj.Object)

    def doubleClicked(self, vobj):
        return self.edit(vobj)

    def edit_text(self, vobj):
        return self.EDIT

    def setupContextMenu(self, vobj, menu):
        menu.addAction(self.edit_text(vobj)).triggered.connect(lambda: self.edit(vobj))

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderCase(_Editable):
    ICON = "SnapFitCase"
    EDIT = "Edit case parameters"

    def setupContextMenu(self, vobj, menu):
        super().setupContextMenu(vobj, menu)
        menu.addAction("Delete with all its parts...").triggered.connect(lambda: self.onDelete(vobj))

    def onDelete(self, vobj, _subs=()):
        """Nothing in a case works without its parameters, so all of it goes."""
        case = vobj.Object
        group = case.getParentGeoFeatureGroup()
        if group is None:
            return True
        question = f"Delete all of \"{group.Label}\", with its parts and what you added to them?"
        buttons = QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
        whole = QtWidgets.QMessageBox.question(Gui.getMainWindow(), "Delete", question, buttons) == QtWidgets.QMessageBox.Yes
        QtCore.QTimer.singleShot(0, lambda doc=case.Document.Name, names=(case.Name, group.Name): after_delete(doc, *names, whole))
        return False


def after_delete(doc, case, group, whole):
    """Remove the group of a case with all that is in it, as one step to undo, or keep all of it.

    Later than onDelete(), as FreeCAD is still going through what was selected there.  It also deletes an object that others
    depend on whatever onDelete() returns, so that is undone first."""
    if QtWidgets.QApplication.activeModalWidget():  # FreeCAD still asks something, and deletes only after that
        QtCore.QTimer.singleShot(100, lambda: after_delete(doc, case, group, whole))
        return
    doc = App.listDocuments().get(doc)
    if not doc:
        return
    if not doc.getObject(case) and doc.UndoNames:
        doc.undo()
    group = whole and doc.getObject(group)
    if group:
        doc.openTransaction(f"Delete {group.Label}")
        group.removeObjectsFromDocument()
        doc.removeObject(group.Name)
        doc.commitTransaction()
        doc.recompute()


class ViewProviderBattery(ViewProviderCase):
    ICON = "BatteryCase"


class ViewProviderCover(ViewProviderCase):
    ICON = "RainCover"
    EDIT = "Edit rain cover"


class ViewProviderPart(_Editable):
    ICON = "SnapFitCase"
    EDIT = "Edit case parameters"

    def edit(self, vobj):
        return panels.edit(vobj.Object.Case)


class ViewProviderContents(ViewProviderPart):
    ICON = "BatteryCase"


class ViewProviderOpenings(_Editable):
    ICON = "Openings"
    EDIT = "Edit openings"

    def claimChildren(self):
        return [self.sketch] if getattr(self, "sketch", None) else []

    def attach(self, vobj):
        self.sketch = getattr(vobj.Object, "Sketch", None)

    def updateData(self, obj, name):
        if name == "Sketch":
            self.sketch = obj.Sketch


class ViewProviderHolder(_Editable):
    ICON = "Holder"
    EDIT = "Edit component holder"


class ViewProviderLoose(ViewProviderOpenings):
    def claimChildren(self):
        return []

    def edit_text(self, vobj):
        return vobj.Object.Source.ViewObject.Proxy.EDIT

    def edit(self, vobj):
        return panels.edit(vobj.Object.Source)


class Arranger:
    """Adds and removes clips and brackets after a change made outside the panel, such as in a spreadsheet."""

    STEP = "Update clips and latches"  # what the user sees in the list of steps to undo

    def __init__(self):
        self.waiting = set()

    # These steps belong to the change before them, so both are undone or redone together.

    def slotUndoDocument(self, doc):
        if doc.RedoNames and doc.RedoNames[0] == self.STEP:
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.again(name, "undo"))

    def slotRedoDocument(self, doc):
        if doc.RedoNames and doc.RedoNames[0] == self.STEP:
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.again(name, "redo"))

    @staticmethod
    def again(name, step):
        doc = App.listDocuments().get(name)
        if doc and doc.RedoNames and doc.RedoNames[0] == Arranger.STEP:
            getattr(doc, step)()

    def slotRecomputedDocument(self, doc):
        # Objects cannot be added while the recompute is still finishing.
        if doc.Name not in self.waiting and doc.findObjects("App::FeaturePython"):
            self.waiting.add(doc.Name)
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.run(name))

    def run(self, name):
        self.waiting.discard(name)
        doc = App.listDocuments().get(name)
        if doc is None or doc.Recomputing or not all_of(doc, Case):
            return
        own = not doc.HasPendingTransaction
        if own:
            doc.openTransaction(self.STEP)
        changed = arrange.arrange_all(doc)
        if changed:
            doc.recompute()
        if own:
            doc.commitTransaction() if changed else doc.abortTransaction()
