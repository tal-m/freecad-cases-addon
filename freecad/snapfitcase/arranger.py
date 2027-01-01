# SPDX-License-Identifier: MIT
"""Watches documents, to finish changes that were made outside the panels."""

from PySide import QtCore

import FreeCAD as App

from .arrange import arrange_all
from .case import Case, all_of


class Arranger:
    """Adds and removes clips and brackets after a change made outside the panel, such as in a spreadsheet."""

    STEP = "Update clips and latches"  # what the user sees in the list of steps to undo

    def __init__(self):
        self.waiting = set()

    # These steps belong to the change before them, so both are undone or redone together.

    def slotUndoDocument(self, doc):
        if self.is_halfway(doc):
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.again(name, "undo"))

    def slotRedoDocument(self, doc):
        if self.is_halfway(doc):
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.again(name, "redo"))

    def is_halfway(self, doc):
        """Whether only one of the two is undone or redone yet.  Arranging now would bring back what was undone."""
        return bool(doc.RedoNames) and doc.RedoNames[0] == self.STEP

    def again(self, name, step):
        doc = App.listDocuments().get(name)
        if doc and self.is_halfway(doc):
            getattr(doc, step)()

    def slotRecomputedDocument(self, doc):
        # Objects cannot be added while the recompute is still finishing.
        if doc.Name not in self.waiting and doc.findObjects("App::FeaturePython"):
            self.waiting.add(doc.Name)
            QtCore.QTimer.singleShot(0, lambda name=doc.Name: self.run(name))

    def run(self, name):
        self.waiting.discard(name)
        doc = App.listDocuments().get(name)
        if doc is None or doc.Recomputing or not all_of(doc, Case) or self.is_halfway(doc):
            return
        own = not doc.HasPendingTransaction and not App.getActiveTransaction()  # one that is open, but still empty, is not ended here
        if own:
            doc.openTransaction(self.STEP)
        changed = arrange_all(doc)
        if changed:
            doc.recompute()
        if own:
            doc.commitTransaction() if changed else doc.abortTransaction()
