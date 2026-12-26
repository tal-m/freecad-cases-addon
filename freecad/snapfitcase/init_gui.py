# SPDX-License-Identifier: MIT
import FreeCAD as App
import FreeCADGui as Gui

from . import gui

COMMANDS = ["SnapFitCase_Create", "BatteryCase_Create", "BoardCase_Create", "CaseOpenings_Create", "CasePreset_Create"]


class CaseWorkbench(Gui.Workbench):
    MenuText = "Case Workbench"
    ToolTip = "Parametric cases for 3D printing, around an outline, batteries, or a circuit board with batteries"
    Icon = gui.ICON

    def Initialize(self):
        self.appendToolbar("Cases", COMMANDS)
        self.appendMenu("Cases", COMMANDS)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


App.addDocumentObserver(gui.Arranger())
Gui.addCommand("SnapFitCase_Create", gui.CreateCase())
Gui.addCommand("BatteryCase_Create", gui.CreateBatteryCase())
Gui.addCommand("BoardCase_Create", gui.CreateBoardCase())
Gui.addCommand("CaseOpenings_Create", gui.CreateOpenings())
Gui.addCommand("CasePreset_Create", gui.CreatePreset())
Gui.addWorkbench(CaseWorkbench())
