# SPDX-License-Identifier: MIT
import FreeCAD as App
import FreeCADGui as Gui

from . import commands, views


class CaseWorkbench(Gui.Workbench):
    MenuText = "Case Workbench"
    ToolTip = "Parametric cases for 3D printing, around an outline, batteries, or a circuit board with batteries"
    Icon = views.icon("SnapFitCase")

    def Initialize(self):
        self.appendToolbar("Cases", list(commands.COMMANDS))
        self.appendMenu("Cases", list(commands.COMMANDS))

    def GetClassName(self):
        return "Gui::PythonWorkbench"


App.addDocumentObserver(views.Arranger())
for name, command in commands.COMMANDS.items():
    Gui.addCommand(name, command())
Gui.addWorkbench(CaseWorkbench())
