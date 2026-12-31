# SPDX-License-Identifier: MIT
"""How the objects look and behave in the tree."""

import os

from PySide import QtCore

import FreeCAD as App

from . import arrange, panels
from .case import Case, all_of

ICONS = os.path.join(os.path.dirname(__file__), "icons")


def icon(name):
    return os.path.join(ICONS, name + ".svg")


class ViewProviderCase:
    ICON = "SnapFitCase"
    EDIT = "Edit case parameters"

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


class ViewProviderBattery(ViewProviderCase):
    ICON = "BatteryCase"


class ViewProviderCover(ViewProviderCase):
    ICON = "RainCover"
    EDIT = "Edit rain cover"


class ViewProviderPart(ViewProviderCase):
    def edit(self, vobj):
        return panels.edit(vobj.Object.Case)


class ViewProviderContents(ViewProviderPart):
    ICON = "BatteryCase"


class ViewProviderOpenings(ViewProviderCase):
    ICON = "Openings"
    EDIT = "Edit openings"

    def claimChildren(self):
        return [self.sketch] if getattr(self, "sketch", None) else []

    def attach(self, vobj):
        self.sketch = getattr(vobj.Object, "Sketch", None)

    def updateData(self, obj, name):
        if name == "Sketch":
            self.sketch = obj.Sketch


class ViewProviderHolder(ViewProviderCase):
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
