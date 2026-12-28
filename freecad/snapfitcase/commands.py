# SPDX-License-Identifier: MIT
"""The buttons."""

import FreeCAD as App
import FreeCADGui as Gui

from . import battery_case, board_case, openings, outline_case, panels, presets, rain_cover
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
            return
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
    ICON, MENU, WHAT = "SnapFitCase", "Case from outline", "case"
    TIP = "Create a two-part case around the selected closed outline (a sketch, a flat face, or closed edges)"

    def create(self, doc, picked):
        return outline_case.create(doc, picked[0].Object, picked[0].SubElementNames)

    def look(self):
        Gui.SendMsgToActiveView("ViewFit")


class CreateBoardCase(CreateCase):
    ICON, MENU, WHAT = "BoardCase", "Board case", "board case"
    TIP = (
        "Create a case for a circuit board with batteries above or beside it, or without. Select a sketch "
        "with the board's outline and a circle for each mounting hole"
    )

    def create(self, doc, picked):
        return board_case.create(doc, picked[0].Object, picked[0].SubElementNames)


class CreateBatteryCase(CreateCase):
    ICON, MENU, WHAT = "BatteryCase", "Battery case", "battery case"
    TIP = "Create a box for 1 to 6 batteries, with slots for their contacts"

    def IsActive(self):
        return not Gui.Control.activeDialog()

    def create(self, doc, picked):
        return battery_case.create(doc)

    def look(self):
        Gui.activeDocument().activeView().viewIsometric()
        super().look()


class CreateOpenings(_Create):
    ICON, MENU, WHAT = "Openings", "Openings", "openings"
    TIP = "Cut openings, or add mounting posts, brackets, wire loops or a cable's strain relief, from a sketch on an outside face of a case's Base or Lid"

    def accepts(self, picked):
        return len(picked) == 1 and openings.shell_under(picked[0].Object) is not None

    def create(self, doc, picked):
        return openings.create(picked[0].Object)


class CreatePreset(_Create):
    ICON, MENU, WHAT = "Presets", "Connector, light, button, knob or display", "preset opening"
    TIP = "Cut a ready-made opening, with posts for a display. Select a flat outside face of a case's Base or Lid, or one of its planes"

    def accepts(self, picked):
        return len(picked) == 1 and len(picked[0].SubElementNames) <= 1 and presets.support(*self.face(picked)) is not None

    def create(self, doc, picked):
        return presets.create(*self.face(picked))

    @staticmethod
    def face(picked):
        return picked[0].Object, "".join(picked[0].SubElementNames)


class CreateRainCover(_Create):
    ICON, MENU, WHAT = "RainCover", "Rain cover", "rain cover"
    TIP = (
        "Create a cover that slides over the selected part or assembly; select an assembly in the tree. "
        "It comes from above, or along a straight edge or sketch that is selected as well"
    )

    def accepts(self, picked):
        return 1 <= len(picked) <= 2 and rain_cover.can_cover(picked[0].Object)

    def create(self, doc, picked):
        # One edge alone may just be where the part was clicked.
        alone = len(picked) == 1 and len(picked[0].SubElementNames) < 2
        return rain_cover.create(doc, rain_cover.whole(picked[0].Object), None if alone else rain_cover.picked_line(picked[::-1]))


COMMANDS = {
    "SnapFitCase_Create": CreateCase,
    "BatteryCase_Create": CreateBatteryCase,
    "BoardCase_Create": CreateBoardCase,
    "RainCover_Create": CreateRainCover,
    "CaseOpenings_Create": CreateOpenings,
    "CasePreset_Create": CreatePreset,
}
