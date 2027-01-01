# SPDX-License-Identifier: MIT
"""The buttons."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets

from . import component_holder, openings, panels, presets, printing, rain_cover, sketch_case
from .geometry.basics.solids import CaseError
from .picking import clicked, thing_and_line, whole
from .supports import support
from .views import icon


class _Create:
    """Makes something from the selection, and opens its panel."""

    ICON = MENU = TIP = ""
    WHAT = ""  # for messages

    def GetResources(self):
        return {"Pixmap": icon(self.ICON), "MenuText": self.MENU, "ToolTip": self.TIP}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog() and self.accepts(Gui.Selection.getSelectionEx())

    def Activated(self):
        doc = App.ActiveDocument or App.newDocument()
        picked = Gui.Selection.getSelectionEx()
        doc.openTransaction(f"Create {self.WHAT}")
        try:
            obj = self.create(doc, picked)
        except Exception as exc:
            doc.abortTransaction()
            App.Console.PrintError(f"Could not create the {self.WHAT}: {exc}\n")
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), self.MENU, f"Could not create the {self.WHAT}.\n\n{exc}")
            return
        with panels.busy():
            doc.recompute()
        Gui.Selection.clearSelection()
        panels.show(obj)
        self.look()

    def accepts(self, picked):
        """Whether this selection will do."""
        return len(picked) == 1

    def create(self, doc, picked):
        raise NotImplementedError

    def look(self):
        """Move the camera."""


class CreateCase(_Create):
    ICON, MENU, WHAT = "SnapFitCase", "Case from sketch", "case"
    TIP = (
        "Create a case around the selected closed outline: a sketch, a flat face, or closed edges. With circles in it, it is taken for "
        "a circuit board with its mounting holes, and the case is made around that, with room for batteries"
    )

    def create(self, doc, picked):
        return sketch_case.create(doc, picked[0].Object, picked[0].SubElementNames)

    def look(self):
        Gui.SendMsgToActiveView("ViewFit")


class CreateBatteryCase(CreateCase):
    ICON, MENU, WHAT = "BatteryCase", "Battery case", "battery case"
    TIP = "Create a box for 1 to 6 batteries, with slots for their contacts"

    def IsActive(self):
        return not Gui.Control.activeDialog()

    def create(self, doc, picked):
        return sketch_case.create_for_batteries(doc)

    def look(self):
        Gui.activeDocument().activeView().viewIsometric()
        super().look()


class CreateOpenings(_Create):
    ICON, MENU, WHAT = "Openings", "Openings", "openings"
    TIP = "Cut openings, or add mounting posts, brackets, wire loops, a cable's strain relief or an antenna jig, from a sketch on an outside face of a case's Base or Lid"

    def accepts(self, picked):
        return len(picked) == 1 and openings.shell_under(picked[0].Object) is not None

    def create(self, doc, picked):
        return openings.create(picked[0].Object)


class CreatePreset(_Create):
    ICON, MENU, WHAT = "Presets", "Component from library", "component's opening"
    TIP = (
        "Cut the openings for a connector, light, button, knob or display, with its mounting posts. "
        "Select a flat outside face of a case's Base or Lid, or one of its planes"
    )

    def accepts(self, picked):
        return len(picked) == 1 and len(picked[0].SubElementNames) <= 1 and support(*self.face(picked)) is not None

    def create(self, doc, picked):
        return presets.create(*self.face(picked), clicked=clicked(picked[0]))

    @staticmethod
    def face(picked):
        return picked[0].Object, "".join(picked[0].SubElementNames)


class CreateHolder(_Create):
    ICON, MENU, WHAT = "Holder", "Component holder", "component holder"
    TIP = (
        "Hold a component on the inside of a wall with snaps or a bracket. Select the flat face of the component that goes on the wall, "
        "and with Ctrl a wall of a case's Base or Lid. Further selected faces of the component stay free, such as for a plug"
    )

    def accepts(self, picked):
        return component_holder.sort_out(self.pairs(picked)) is not None

    def create(self, doc, picked):
        return component_holder.create(self.pairs(picked))

    @staticmethod
    def pairs(picked):
        return [(q.Object, list(q.SubElementNames)) for q in picked]


class CreateRainCover(_Create):
    ICON, MENU, WHAT = "RainCover", "Rain cover", "rain cover"
    TIP = (
        "Create a cover that slides over the selected part or assembly; select an assembly in the tree. "
        "It comes from above, or along a straight edge or sketch that is selected as well"
    )

    def accepts(self, picked):
        return thing_and_line(picked) is not None

    def create(self, doc, picked):
        thing, line = thing_and_line(picked)
        return rain_cover.create(doc, whole(thing), line)


class ExportForPrinting:
    TITLE = "Export for printing"
    TIP = (
        "Save the parts of the selected case, or of all, as 3MF files to print: each lying on its right side, as an object of its own. "
        "Soft parts, such as a gasket, go into a second file"
    )

    def GetResources(self):
        return {"Pixmap": icon("ExportPrint"), "MenuText": self.TITLE + "...", "ToolTip": self.TIP}

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog() and bool(printing.printables(App.ActiveDocument))

    def Activated(self):
        doc, title = App.ActiveDocument, self.TITLE
        cases = printing.printables(doc, [q.Object for q in Gui.Selection.getSelectionEx()])
        start = os.path.join(os.path.dirname(doc.FileName) or os.path.expanduser("~"), doc.Label)
        lines = []
        try:
            hard, soft, notes = printing.collect(cases)
            # Each file is asked for, because in a sandbox such as Flatpak only files that were chosen in a dialog may be writable.
            for some, what, ending in ((hard, title, ""), (soft, f"{title}: soft parts (TPU)", "-TPU")):
                path = self.ask(what, start + ending + ".3mf") if some else None
                if path:
                    printing.save(some, path)
                    lines.append(f"Saved {path}\n" + "\n".join(f"  {q.count} x {q.name}" for q in some))
                    start = os.path.splitext(path)[0]
        except (CaseError, OSError) as exc:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), title, "\n\n".join([*lines, str(exc)]))
            return
        if lines:
            none = [] if soft else ["There are no soft parts (gasket, seal or plug)."]
            QtWidgets.QMessageBox.information(Gui.getMainWindow(), title, "\n\n".join([*lines, *none, *notes]))

    @staticmethod
    def ask(title, start):
        """The file to write, or None."""
        window = Gui.getMainWindow()
        path, _kind = QtWidgets.QFileDialog.getSaveFileName(window, title, start, "3MF files (*.3mf)")
        if not path or path.lower().endswith(".3mf"):
            return path or None
        path += ".3mf"  # which the dialog has not asked about
        question = QtWidgets.QMessageBox.question
        if os.path.exists(path) and question(window, title, f"Replace {os.path.basename(path)}?") != QtWidgets.QMessageBox.Yes:
            return None
        return path


COMMANDS = {
    "SketchCase_Create": CreateCase,
    "BatteryCase_Create": CreateBatteryCase,
    "RainCover_Create": CreateRainCover,
    "CaseOpenings_Create": CreateOpenings,
    "CasePreset_Create": CreatePreset,
    "CaseHolder_Create": CreateHolder,
    "CasePrint_Export": ExportForPrinting,
}
