# SPDX-License-Identifier: MIT
import FreeCADGui as Gui

from . import gui


class SnapFitCaseWorkbench(Gui.Workbench):
    MenuText = "Snap-fit Case"
    ToolTip = "Parametric snap-fit cases for 3D printing"
    Icon = gui.ICON

    def Initialize(self):
        self.appendToolbar("Snap-fit Case", ["SnapFitCase_Create"])
        self.appendMenu("Snap-fit Case", ["SnapFitCase_Create"])

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addCommand("SnapFitCase_Create", gui.CreateCase())
Gui.addWorkbench(SnapFitCaseWorkbench())
