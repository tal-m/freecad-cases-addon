# SPDX-License-Identifier: MIT
import FreeCAD as App
import FreeCADGui as Gui

from . import arranger, commands, preference_page, views


class CaseWorkbench(Gui.Workbench):
    MenuText = "Case Workbench"
    ToolTip = "Parametric cases for 3D printing, around an outline, a circuit board or batteries; and rain covers"
    Icon = views.icon("SnapFitCase")

    def Initialize(self):
        self.appendToolbar("Cases", list(commands.COMMANDS))
        self.appendMenu("Cases", list(commands.COMMANDS))

    def GetClassName(self):
        return "Gui::PythonWorkbench"


App.addDocumentObserver(arranger.Arranger())
for name, command in commands.COMMANDS.items():
    Gui.addCommand(name, command())
Gui.addIconPath(views.ICONS)
Gui.addPreferencePage(preference_page.PreferencePage, preference_page.TITLE)  # its icon: preferences-case_workbench
Gui.addWorkbench(CaseWorkbench())
