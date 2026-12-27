# SPDX-License-Identifier: MIT
import FreeCAD as App
import FreeCADGui as Gui

from . import commands, preference_page, views


class CaseWorkbench(Gui.Workbench):
    MenuText = "Case Workbench"
    ToolTip = "Parametric cases for 3D printing, around an outline, batteries, or a circuit board with batteries; and rain covers"
    Icon = views.icon("SnapFitCase")

    def Initialize(self):
        self.appendToolbar("Cases", list(commands.COMMANDS))
        self.appendMenu("Cases", list(commands.COMMANDS))

    def GetClassName(self):
        return "Gui::PythonWorkbench"


App.addDocumentObserver(views.Arranger())
for name, command in commands.COMMANDS.items():
    Gui.addCommand(name, command())
Gui.addIconPath(views.ICONS)
Gui.addPreferencePage(preference_page.PreferencePage, preference_page.TITLE)  # its icon: preferences-case_workbench
Gui.addWorkbench(CaseWorkbench())
