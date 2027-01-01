# SPDX-License-Identifier: MIT
"""Drives the real command and panel.  Run with: freecad tests/test_gui.py"""

import faulthandler
import math
import os
import tempfile
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

from freecad.snapfitcase.geometry.closures import kinds

OUT = os.environ.get("SHOTS", "/tmp")
log = open(os.path.join(OUT, "gui.log"), "w")


START = time.time()


def say(text):
    log.write(f"{time.time() - START:5.1f}s {text}\n")
    log.flush()


def expect(ok, text):
    say(("ok   " if ok else "FAIL ") + text)


def wait(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def settle():
    """Wait for the panel's delayed recompute to run."""
    panel_timers = [t for t in Gui.getMainWindow().findChildren(QtCore.QTimer) if t.objectName() == "Recompute"]
    wait(50)
    while any(t.isActive() for t in panel_timers):
        wait(50)
    wait(50)


def field(name):
    """Look a field up afresh each time. Keeping a reference after its panel closes can make
    PySide mistake a new field at the same address for the dead one."""
    return Gui.getMainWindow().findChild(QtWidgets.QWidget, name)


def button(which):
    for box in Gui.getMainWindow().findChildren(QtWidgets.QDialogButtonBox):
        b = box.button(which)
        if b and b.isVisible():
            b.click()
            wait(300)
            return True
    return False


def shot(name, view=None):
    if view:
        getattr(Gui.ActiveDocument.ActiveView, view)()
        Gui.SendMsgToActiveView("ViewFit")
    wait(300)
    Gui.getMainWindow().grab().save(os.path.join(OUT, name + ".png"))


def select_and_run(sk):
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    Gui.runCommand("SketchCase_Create")
    wait(500)


def run():
    Gui.getMainWindow().resize(1300, 900)
    expect("CaseWorkbench" in Gui.listWorkbenches(), "workbench registered")
    Gui.activateWorkbench("CaseWorkbench")
    doc = App.newDocument("GuiTest")
    doc.UndoMode = 1
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    p = [App.Vector(*q) for q in ((0, 0), (80, 0), (80, 50), (0, 50))]
    sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
    doc.recompute()
    before = len(doc.Objects)

    select_and_run(sk)
    expect(bool(Gui.Control.activeDialog()), "command opens the panel")
    button(QtWidgets.QDialogButtonBox.Cancel)
    expect(len(doc.Objects) == before, f"cancel leaves nothing behind ({len(doc.Objects)} vs {before})")

    select_and_run(sk)
    case = doc.SketchCase
    field("InsideHeight").setProperty("value", App.Units.Quantity("40 mm"))
    settle()
    expect(abs(doc.Lid.Shape.BoundBox.ZMax - 41.2) < 1e-4, "typing a value updates the model live")
    expect(field("LipHeight").isVisible() and field("LipHeight").isEnabled(), "there is a lip without a gasket")
    case.setExpression("SplitHeight", "InsideHeight / 2")
    field("GasketThickness").setProperty("value", App.Units.Quantity("1.6 mm"))
    settle()
    expect(abs(case.SplitHeight.Value - 20) < 1e-6, "formula evaluates")
    expect(not field("LipHeight").isEnabled() and not field("LipWidth").isEnabled(), "but not with one")
    expect(abs(field("SplitHeight").property("value").Value - 20) < 1e-6, "panel shows the formula's value")
    field("InsideHeight").setProperty("value", App.Units.Quantity("36 mm"))
    settle()
    expect(abs(case.SplitHeight.Value - 18) < 1e-6 and len(case.ExpressionEngine) == 7, "formula survives other edits")
    expect(abs(field("SplitHeight").property("value").Value - 18) < 1e-6, "panel refreshes formula results")
    expect(doc.Gasket.ViewObject.Visibility and doc.Clip.ViewObject.Visibility and doc.Clip.Label == "Latch", "gasket and latch shown")
    shot("panel", "viewIsometric")
    field("InsideHeight").setProperty("value", App.Units.Quantity("5 mm"))
    settle()
    expect(case.isValid() and case.ActualInsideHeight.Value > 5 and field("ActualInsideHeight").isVisible(), "a height that is too low is raised, and shown")
    field("NozzleDiameter").setProperty("value", App.Units.Quantity("0 mm"))
    settle()
    shot("error")
    expect(not case.isValid() and not field("ActualInsideHeight").isVisible(), "bad value reported in the panel")
    field("NozzleDiameter").setProperty("value", App.Units.Quantity("0.4 mm"))
    field("InsideHeight").setProperty("value", App.Units.Quantity("36 mm"))
    settle()
    button(QtWidgets.QDialogButtonBox.Ok)
    expect(not Gui.Control.activeDialog() and case.isValid(), "OK closes the panel")

    case.ViewObject.Proxy.doubleClicked(case.ViewObject)
    wait(300)
    field("Closure").setCurrentText("Separate clips")
    settle()
    expect(doc.Clip.ViewObject.Visibility and sum(o.TypeId == "App::Link" for o in doc.Objects) == case.TabCount - 1, "clips shown")
    shot("clips", "viewIsometric")
    field("Closure").setCurrentText(kinds.LATCHES)
    field("FastenerCount").setProperty("value", 2)
    settle()
    expect(case.FastenerCount == 2 and doc.Clip.Label == "Latch" and case.isValid(), "latches from the panel")
    shot("latches", "viewIsometric")
    field("LatchStyle").setCurrentText("Flat")
    settle()
    expect(case.LatchStyle == "Flat" and case.isValid(), "flat latch from the panel")
    before_volume = doc.Lid.Shape.Volume
    field("TeardropHoles").setChecked(False)
    settle()
    expect(not case.TeardropHoles and doc.Lid.Shape.Volume > before_volume, "teardrop holes from the panel")
    shot("flat", "viewIsometric")
    field("Closure").setCurrentText("Hinge and spring catch")
    field("HingeStyle").setCurrentText("Slots")
    settle()
    expect(case.isValid() and not doc.Clip.ViewObject.Visibility and field("HingeSide").isVisible() and not field("ScrewDiameter").isVisible(), "spring catches from the panel")
    shot("spring", "viewIsometric")
    button(QtWidgets.QDialogButtonBox.Cancel)
    expect(case.Closure == kinds.LATCHES and case.HingeStyle == kinds.SLOTS, "cancel restores the previous closure")
    doc.undo()
    expect(len(doc.Objects) == before, "one undo removes the whole case")


def battery_cases():
    Gui.getMainWindow().resize(1300, 1150)
    Gui.activateWorkbench("CaseWorkbench")
    expect(App.ActiveDocument is None, "starts without a document")
    Gui.runCommand("BatteryCase_Create")
    wait(500)
    doc = App.ActiveDocument
    case = doc.BatteryCase
    expect(bool(Gui.Control.activeDialog()) and case.isValid(), "command makes a document and opens the panel")
    expect(field("LidInsertHole").isVisible() and field("FastenerCount").isVisible() and not field("NutClearance").isVisible(), "only fields for this closure are shown")
    shot("battery", "viewIsometric")
    field("BatteryType").setCurrentText("AAA")
    expect(abs(field("BatteryLength").property("value").Value - 44.5) < 1e-6 and abs(field("DoubleContactWidth").property("value").Value - 21) < 1e-6, "choosing a type fills in the fields")
    settle()
    expect(abs(field("BatterySpacing").property("value").Value - 11.8) < 1e-6, "and formulas follow")
    field("ContactWidth").setProperty("value", App.Units.Quantity("9 mm"))
    settle()
    expect(abs(case.ContactWidth.Value - 9) < 1e-6 and case.isValid(), "a contact size can be typed")
    field("BatteryCount").setProperty("value", 4)
    field("LidScrewInto").setCurrentText("Nuts")
    settle()
    expect(case.BatteryCount == 4 and case.isValid() and "nuts" in case.Hardware, f"count and nuts: {case.Hardware}")
    expect(not field("WireHole").isVisible() and field("ContactTabLength").isVisible(), "fields for the solder tabs")
    field("Connections").setCurrentText("Wire channels")
    field("CaseLength").setProperty("value", App.Units.Quantity("90 mm"))
    settle()
    expect(field("WireHole").isVisible() and case.Size.startswith("90.0 x ") and case.isValid(), f"wires and total length: {case.Size}")
    expect(field("NutClearance").isVisible() and not field("LidInsertHole").isVisible(), "nut field replaces the insert fields")
    button(QtWidgets.QDialogButtonBox.Ok)
    expect(not Gui.Control.activeDialog() and case.isValid(), "OK closes the panel")
    doc.Contents.ViewObject.Proxy.doubleClicked(doc.Contents.ViewObject)
    wait(300)
    field("BatteryType").setCurrentText("D")
    settle()
    button(QtWidgets.QDialogButtonBox.Cancel)
    expect(case.BatteryType == "AAA" and abs(case.ContactWidth.Value - 9) < 1e-6, "cancel restores the typed sizes")


def battery_closures():

    Gui.runCommand("BatteryCase_Create")
    wait(500)
    doc = App.ActiveDocument
    case = doc.BatteryCase
    for closure in kinds.CLOSURES:
        field("Closure").setCurrentText(closure)
        settle()
        expect(case.isValid() and case.Closure == closure, closure)
    expect(not doc.Clip.ViewObject.Visibility and not doc.Lid.ViewObject.Visibility, "no latch and lid with curved sides")
    expect(not field("HingeSide").isVisible() and not field("TopThickness").isVisible() and field("SnapEngagement").isVisible(), "nor their fields")
    shot("battery_curved", "viewIsometric")
    field("Closure").setCurrentText(kinds.COVER)
    field("BareSide").setCurrentText(kinds.SIDE)
    settle()
    expect(case.isValid() and field("ExitSide").isVisible() and not field("GasketThickness").isEnabled() and "solder tabs" in case.Notes, "a cover that opens at a side")
    shot("battery_drawer", "viewIsometric")
    field("Closure").setCurrentText(kinds.INSIDE_SPRING)
    field("HingeStyle").setCurrentText("Slots inside")
    field("HingeSide").setProperty("value", 2)
    settle()
    expect(doc.Lid.ViewObject.Visibility, "the lid is back")
    expect(case.isValid() and case.HingeSide == 2 and field("HingeSide").isVisible(), "slot hinge at the left end")
    shot("battery_spring", "viewIsometric")
    field("Closure").setCurrentText(kinds.LATCHES)
    settle()
    expect(doc.Clip.ViewObject.Visibility and field("ScrewLength").isVisible() and not field("LidScrewLength").isVisible(), "latch shown")
    shot("battery_latch", "viewIsometric")


def outline_closures():
    """All closures around an outline, and those greyed out where the outline has no sides for them."""

    Gui.activateWorkbench("CaseWorkbench")
    doc = App.newDocument("GuiOutline")
    doc.UndoMode = 1
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    p = [App.Vector(*q) for q in ((0, 0), (80, 0), (80, 50), (0, 50))]
    sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
    circle = doc.addObject("Sketcher::SketchObject", "Circle")
    circle.addGeometry(Part.Circle(App.Vector(120, 0), App.Vector(0, 0, 1), 25))
    doc.recompute()

    def usable(name):
        box = field(name)
        return {box.itemText(i) for i in range(box.count()) if box.model().item(i).isEnabled()}

    select_and_run(sk)
    case = doc.SketchCase
    settle()
    expect(usable("Closure") == set(kinds.CLOSURES) - {kinds.CURVED}, "everything can be chosen for a rectangle")
    for closure in (c for c in kinds.CLOSURES if c != kinds.CURVED):
        field("Closure").setCurrentText(closure)
        settle()
        expect(case.isValid() and case.Closure == closure, closure)
        shot("outline_" + "".join(c for c in closure if c.isalnum()), "viewIsometric")
    expect(not doc.Lid.ViewObject.Visibility and not field("SplitHeight").isVisible() and not field("TopThickness").isVisible(), "no lid, and no fields for it")
    field("Closure").setCurrentText(kinds.COVER)
    expect(field("BareSide").isVisible() and not field("ExitSide").isVisible() and field("GripLip").isVisible(), "a cover can lift off, and has a lip to hold on to")
    field("BareSide").setCurrentText(kinds.SIDE)
    settle()
    expect(case.isValid() and field("ExitSide").isVisible() and not field("GasketThickness").isEnabled(), "or the box comes out at a side")
    expect(not field("GripLip").isVisible(), "which needs no such lip")
    field("Closure").setCurrentText(kinds.INSIDE_SPRING)
    field("HingeStyle").setCurrentText(kinds.SLOTS_INSIDE)
    settle()
    expect(case.isValid() and field("FastenerCount").isVisible() and field("SplitHeight").isVisible(), "an inside spring catch with slots inside")
    button(QtWidgets.QDialogButtonBox.Ok)

    select_and_run(circle)
    settle()
    case = next(o for o in doc.Objects if o.Name.startswith("SketchCase") and o.Outline[0] == circle)
    left = usable("Closure")
    expect(case.isValid() and not set(kinds.IN_WALLS) & left and {kinds.SNAP, kinds.COVER, kinds.OPEN} <= left, f"for a circle only {sorted(left)}")
    shot("outline_circle", "viewIsometric")
    button(QtWidgets.QDialogButtonBox.Ok)


def sketches():
    """The outline and the board, together or alone, and the sections of the panel."""
    Gui.activateWorkbench("CaseWorkbench")
    Gui.getMainWindow().resize(1300, 1150)
    doc = App.newDocument("GuiSketches")
    doc.UndoMode = 1
    made = {}
    for name, x0, y0, wide, high, holes in (("Outline", 0, 0, 120, 90, 0), ("Board", 20, 15, 60, 40, 3.5), ("Far", 200, 0, 60, 40, 3.5)):
        sk = made[name] = doc.addObject("Sketcher::SketchObject", name)
        p = [App.Vector(x0 + x, y0 + y) for x, y in ((0, 0), (wide, 0), (wide, high), (0, high))]
        sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
        for x, y in ((holes, holes), (wide - holes, holes), (wide - holes, high - holes), (holes, high - holes)) if holes else ():
            sk.addGeometry(Part.Circle(App.Vector(x0 + x, y0 + y), App.Vector(0, 0, 1), 1.6))
    doc.recompute()

    def pick(name, sketch):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(made[sketch])
        field("Use" + name).click()
        settle()

    select_and_run(made["Outline"])
    settle()
    case = doc.SketchCase
    expect(case.isValid() and case.Outline[0] == made["Outline"] and not case.Board and case.Layout == "No batteries", "without circles it is an empty case")
    expect(field("Outline").text() == "Outline" and field("Board").text() == "none", f"the panel names them: {field('Outline').text()}, {field('Board').text()}")
    expect(not field("SectionBoard").isVisible() and not field("SectionBatteries").isVisible() and not field("SectionTray").isVisible(), "no sections that it does not need")
    expect(field("InsideHeight").isVisible() and field("CaseLength").isVisible() and not field("CaseLength").isEnabled() and not field("CaseWidth").isEnabled(), "its size follows the outline")
    shot("sketch_empty", "viewIsometric")
    field("Layout").setCurrentText("Stacked")
    settle()
    expect(case.isValid() and doc.Tray.Tip.InUse and field("SectionTray").isVisible() and not field("SectionBoard").isVisible(), f"a tray without a board {case.getStatusString()}")
    shot("sketch_tray", "viewIsometric")
    pick("Board", "Board")
    expect(case.isValid() and field("SectionBoard").isVisible() and not field("InsideHeight").isVisible(), f"a board in it {case.getStatusString()}")
    expect(case.WallsSize.startswith("124.0 x 94.0"), f"with the same size: {case.WallsSize}")
    choices = field("Layout")
    usable = {choices.itemText(i) for i in range(choices.count()) if choices.model().item(i).isEnabled()}
    expect(usable == {"Stacked", "Side by side, one lid", "No batteries"}, f"layouts: {usable}")
    choices.setCurrentText("Side by side, one lid")
    settle()
    expect(case.isValid() and case.WallsSize.startswith("124.0 x 94.0"), f"batteries beside it {case.getStatusString()} {case.TrayAt}")
    shot("sketch_beside", "viewIsometric")
    pick("Board", "Far")
    expect(not case.isValid() and "inside the outline" in case.getStatusString(), f"not one elsewhere: {case.getStatusString()}")
    field("ClearOutline").click()
    settle()
    expect(case.isValid() and field("Outline").text() == "automatic" and field("CaseLength").isEnabled(), "unless the outline is automatic")
    pick("Outline", "Far")
    choices.setCurrentText("No batteries")
    settle()
    expect(case.isValid() and case.Outline == case.Board and case.WallsSize.startswith("64.0 x 44.0") and not case.Size.startswith("64.0 x 44.0"), f"the same sketch for both {case.getStatusString()} {case.Size}")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.TopOutline)
    field("UseBoard").click()
    expect("first" in field("Board").text() and case.Board[0] == made["Far"], "not a sketch of the case itself")

    section = field("SectionCase")
    section.button.click()
    wait(50)
    expect(not field("CaseLength").isVisible() and section.button.isVisible(), "a section folds away")
    button(QtWidgets.QDialogButtonBox.Ok)
    panels_edit(case)
    expect(not field("CaseLength").isVisible(), "and stays so")
    field("SectionCase").button.click()
    wait(50)
    expect(field("CaseLength").isVisible(), "until it is opened again")
    button(QtWidgets.QDialogButtonBox.Ok)
    select_and_run(made["Board"])
    settle()
    board = doc.SketchCase001
    expect(board.isValid() and board.Board and not board.Outline and board.Layout == "Stacked", "with circles it is a board, with batteries")
    button(QtWidgets.QDialogButtonBox.Cancel)


def panels_edit(obj):
    obj.ViewObject.Proxy.doubleClicked(obj.ViewObject)
    wait(300)


def board_cases():
    Gui.getMainWindow().resize(1300, 1150)
    doc = App.newDocument("GuiBoard")
    Gui.activateWorkbench("CaseWorkbench")
    sk = doc.addObject("Sketcher::SketchObject", "Board")
    p = [App.Vector(x, y) for x, y in ((0, 0), (70, 0), (70, 50), (0, 50))]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for x, y in ((3.5, 3.5), (66.5, 3.5), (66.5, 46.5), (3.5, 46.5)):
        sk.addGeometry(Part.Circle(App.Vector(x, y), App.Vector(0, 0, 1), 1.6))
    doc.recompute()
    before = len(doc.Objects)
    doc.UndoMode = 1
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    Gui.runCommand("SketchCase_Create")
    wait(500)
    case = doc.SketchCase
    expect(bool(Gui.Control.activeDialog()) and case.isValid(), "command opens the panel")
    expect(not field("TrayX").isVisible() and field("InsertHole").isVisible() and field("LatchStyle").isVisible() and not field("BareSide").isVisible(), "only fields in use are shown")
    shot("board", "viewIsometric")
    now = lambda name: field("Actual" + name).text() if field("Actual" + name).isVisible() else ""
    expect(now("CaseLength") == f"now {case.ActualLength.UserString}" and case.WallsSize.startswith(f"{case.ActualLength.Value:.1f} x {case.ActualWidth.Value:.1f}"), f"actual size beside the field: {now('CaseLength')}, split {now('SplitHeight')}")
    field("CaseLength").setProperty("value", App.Units.Quantity("95 mm"))
    settle()
    expect(case.isValid() and abs(case.ActualLength.Value - 95) < 1e-6 and not now("CaseLength") and now("CaseWidth"), "not where it is what was asked for")
    field("CaseWidth").parentWidget().parentWidget().grab().save(os.path.join(OUT, "board_size.png"))
    field("CaseLength").setProperty("value", App.Units.Quantity("20 mm"))
    settle()
    expect(now("CaseLength") == f"now {case.ActualLength.UserString}" and case.ActualLength.Value > 70, f"but where that is too small: {now('CaseLength')}")
    field("CaseLength").setProperty("value", App.Units.Quantity("0 mm"))
    field("Closure").setCurrentText("Hinge and spring catch")
    field("FastenWith").setCurrentText("Nuts")
    field("GasketThickness").setProperty("value", App.Units.Quantity("1.6 mm"))
    settle()
    expect(case.isValid() and "4 nuts M2.5" in case.Hardware and field("FastenerCount").isVisible() and not field("LatchStyle").isVisible(), f"nuts and spring catch: {case.Hardware}")
    field("BoardScrews").setCurrentText("From the tray into the case")
    settle()
    expect(case.isValid() and "4 nuts M2.5" in case.Hardware and not field("TrayHeldBy").isVisible() and not field("HoldingScrewDiameter").isVisible(), "screws into posts, which need nothing else to hold the tray")
    field("BoardScrews").setCurrentText("From the tray, nut under the board")
    field("TrayHeldBy").setCurrentText("Screws")
    settle()
    expect(case.isValid() and "2 screws M2 x" in case.Hardware and field("HoldingScrewDiameter").isVisible() and not field("FastenWith").isVisible(), f"held by screws: {case.Hardware}")
    field("BoardScrews").setCurrentText("From the board into the tray")
    field("TrayHeldBy").setCurrentText("Ribs, friction")
    settle()
    expect(case.isValid() and field("TraySqueeze").isVisible() and not field("HoldingScrewDiameter").isVisible(), f"held by ribs: {case.Notes}")
    field("TrayHeldBy").setCurrentText("Snaps")
    field("Layout").setCurrentText("Stacked, upright")
    settle()
    choices = [field("TrayHeldBy").itemText(i) for i in range(field("TrayHeldBy").count())]
    expect(case.isValid() and choices == ["Ribs, loose", "Ribs, friction"] == case.getEnumerationsOfProperty("TrayHeldBy") and field("UpperEnd").isVisible() and not field("TraySize").isVisible(), f"upright: {choices} {case.Size}")
    expect(field("TrayHeldBy").currentText() == case.TrayHeldBy, "the panel shows what is chosen now")
    shot("upright", "viewIsometric")
    plan, box, v = doc.addObject("Sketcher::SketchObject", "Plan"), case.Board[0].Shape.BoundBox, App.Vector
    plan.addGeometry(Part.Circle(v(0, 15, 0), v(0, 0, 1), 60))
    plan.Placement = App.Placement(box.Center, App.Rotation(v(0, 1, 0), v(0, 0, 1), v(1, 0, 0), "ZXY"))  # perpendicular to the board
    field("Layout").setCurrentText("Stacked")
    settle()
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(plan)
    field("UseOutline").click()
    settle()
    layouts = field("Layout")
    offered = [layouts.itemText(i) for i in range(layouts.count()) if layouts.model().item(i).isEnabled()]
    expect(case.isValid() and layouts.currentText() == case.Layout == "Stacked, upright" and offered == ["Stacked, upright"], f"upright in a round outline: {offered} {case.Size} {case.getStatusString()}")
    expect(not field("BoardToBottom").isVisible() and not field("CaseLength").isEnabled(), "what the sketches tell is not asked for")
    shot("upright_round", "viewIsometric")
    field("ClearOutline").click()
    settle()
    expect(case.isValid() and case.Layout == "Stacked, upright", f"and without the outline: {case.Size}")
    field("Layout").setCurrentText("Stacked")
    settle()
    expect(field("TrayHeldBy").currentText() == case.TrayHeldBy == "Snaps", f"and back: {case.TrayHeldBy}")
    field("BatteryType").setCurrentText("AAA")
    settle()
    expect(case.isValid() and abs(case.BatteryLength.Value - 44.5) < 1e-6, "battery type fills in its sizes")
    choices = lambda: [field("Connections").itemText(i) for i in range(field("Connections").count())]
    field("Connections").setCurrentText("Wire channels")
    settle()
    expect(case.isValid() and field("WireDiameter").isVisible() and len(choices()) == 3, "wire channels in the tray")
    field("Connections").setCurrentText("Tabs through the floor")
    field("Layout").setCurrentText("Side by side, one lid")
    settle()
    expect(case.isValid() and choices() == ["Wire channels", "No contact wiring"] == case.getEnumerationsOfProperty("Connections"), f"no tabs without a tray: {choices()}")
    expect(field("Connections").currentText() == case.Connections == "Wire channels", "but wires")
    field("Closure").setCurrentText("Screws")
    field("LidScrewPlaces").setCurrentText("Inside")
    settle()
    expect(case.isValid() and field("LidScrewPlaces").isVisible() and "for the lid 4 screws" in case.Hardware, f"lid screws inside: {case.Size}")
    field("Closure").setCurrentText("Hinge and inside spring catch")
    settle()
    expect(case.isValid() and field("FastenerCount").isVisible() and not field("LidScrewPlaces").isVisible(), "inside spring catch")
    shot("board_catch", "viewIsometric")
    field("Layout").setCurrentText("Stacked")
    field("Closure").setCurrentText("Hinge and spring catch")
    settle()
    expect(case.isValid() and len(choices()) == 3, "all the choices again")
    field("TrayPlacing").setCurrentText("Manual")
    field("TrayY").setProperty("value", App.Units.Quantity("-5 mm"))
    settle()
    expect(case.isValid() and "Y -5.00" in case.TrayAt and field("TrayY").isVisible(), f"tray by hand, also with a negative offset: {case.TrayAt}")
    doc.Lid.ViewObject.Visibility = doc.Base.ViewObject.Visibility = False
    shot("board_inside", "viewIsometric")
    doc.Lid.ViewObject.Visibility = doc.Base.ViewObject.Visibility = True
    expect(doc.Tray.ViewObject.Visibility and not doc.BatteryLid.ViewObject.Visibility, "a tray, and no battery lid")
    field("Layout").setCurrentText("Side by side, separate battery lid")
    settle()
    expect(case.isValid() and doc.BatteryLid.ViewObject.Visibility and not doc.Tray.ViewObject.Visibility, "side by side: a battery lid, and no tray")
    expect(field("BatteryLidType").isVisible() and not field("LidScrewHead").isVisible() and not field("TrayThickness").isVisible() and not field("BoardScrews").isVisible(), "with its own fields")
    shot("beside", "viewIsometric")
    field("Closure").setCurrentText("Screws")
    settle()
    expect(case.isValid() and "for the lid 4 screws M2" in case.Hardware and field("LidScrewHead").isVisible() and field("LidInsertHole").isVisible(), f"lid screwed on: {case.Hardware}")
    field("Closure").setCurrentText("Snap tabs")
    field("Layout").setCurrentText("No batteries")
    field("BoardFixedTo").setCurrentText("Lid")
    settle()
    expect(case.isValid() and field("BoardFixedTo").isVisible() and not doc.BatteryLid.ViewObject.Visibility, f"no batteries: {case.Size}")
    expect(not any(field(n).isVisible() for n in ("BatteryType", "Connections", "BatterySide", "TrayPlacing")), "and no fields for them")
    shot("board_alone", "viewIsometric")
    expect(not field("TraySize").isVisible(), "nor for the tray")
    field("Closure").setCurrentText("Hinge and spring catch")
    field("Layout").setCurrentText("Stacked")
    settle()
    expect(case.isValid() and "Y -5.00" in case.TrayAt, "and back")
    doc.Lid.ViewObject.Visibility = doc.Base.ViewObject.Visibility = True
    button(QtWidgets.QDialogButtonBox.Ok)
    expect(not Gui.Control.activeDialog() and case.isValid(), "OK closes the panel")
    outline = doc.RightOutline
    expect(not outline.ViewObject.Visibility and not doc.RightPlane.ViewObject.Visibility, "planes and outlines start hidden")
    outline.ViewObject.Visibility = doc.BottomOutline.ViewObject.Visibility = doc.RightPlane.ViewObject.Visibility = True
    doc.Lid.ViewObject.Visibility = False
    shot("board_outlines", "viewIsometric")
    expect(outline.ViewObject.TypeId.startswith("SketcherGui::") and len(outline.Shape.Edges) == len(outline.LineNames), f"the outline is a sketch: {outline.ViewObject.TypeId}")
    doc.undo()
    wait(300)
    expect(len(doc.Objects) == before, "one undo removes the whole case")


def defaults():
    """The page in FreeCAD's preferences"""
    from freecad.snapfitcase import preferences, sketch_case

    group = App.ParamGet(preferences.PATH)

    def in_dialog(action):
        """Open the preferences on the page, do something there, and press OK."""
        def act():
            dialog = QtWidgets.QApplication.activeModalWidget()
            try:
                expect(dialog is not None and dialog.findChild(QtWidgets.QWidget, "DefaultNozzleDiameter") is not None, "the page is in the preferences")
                action(dialog)
                wait(200)
                dialog.grab().save(os.path.join(OUT, "preferences.png"))
            finally:
                dialog.accept()
        QtCore.QTimer.singleShot(1500, act)
        Gui.showPreferences("Case Workbench", 0)
        wait(300)

    def fill(dialog):
        f = lambda name: dialog.findChild(QtWidgets.QWidget, "Default" + name)
        expect(abs(f("NozzleDiameter").property("rawValue") - 0.4) < 1e-9 and f("LatchStyle").currentText() == "Flat", "it shows the built-in defaults")
        f("NozzleDiameter").setProperty("value", App.Units.Quantity("0.6 mm"))
        f("ScrewDiameter").setProperty("value", App.Units.Quantity("3 mm"))
        f("LatchStyle").setCurrentText("Pull lip")
        dialog.findChild(QtWidgets.QCheckBox, "WarnParallel").setChecked(False)

    in_dialog(fill)
    stored = sorted(key for _kind, key, _value in group.GetContents() or ())
    expect(stored == ["LatchStyle", "NozzleDiameter", "ScrewDiameter"], f"only what was changed is stored: {stored}")
    case = sketch_case.create_for_batteries(App.newDocument("GuiDefaults"))
    expect(abs(case.NozzleDiameter.Value - 0.6) < 1e-9 and case.LatchStyle == "Pull lip", "a new case takes them")
    expect(preferences.is_silent("Parallel") and not preferences.is_silent("Tilt"), "one kind of warning is turned off")
    in_dialog(lambda dialog: dialog.findChild(QtWidgets.QPushButton, "BuiltInDefaults").click())
    expect(not preferences.is_silent("Parallel"), "and on again")
    expect(not group.GetContents(), "and the button brings the built-in ones back")


def cut_open():
    from freecad.snapfitcase import sketch_case
    from freecad.snapfitcase.geometry.on_walls import site

    Gui.getMainWindow().resize(1300, 1150)
    doc = App.newDocument("GuiOpenings")
    Gui.activateWorkbench("CaseWorkbench")
    sk = doc.addObject("Sketcher::SketchObject", "Board")
    p = [App.Vector(x, y) for x, y in ((0, 0), (70, 0), (70, 50), (0, 50))]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for x, y in ((3.5, 3.5), (66.5, 3.5), (66.5, 46.5), (3.5, 46.5)):
        sk.addGeometry(Part.Circle(App.Vector(x, y), App.Vector(0, 0, 1), 1.6))
    doc.recompute()
    case = sketch_case.create(doc, sk)
    case.Closure, case.HingeStyle = kinds.SNAP, kinds.HOOKS
    case.BoardToBottom = 16
    doc.recompute()
    wait(600)
    doc.UndoMode = 1
    front = doc.Base.newObject("Sketcher::SketchObject", "Panel")
    front.AttachmentSupport, front.MapMode = [(doc.BottomPlane, "")], "FlatFace"
    for q in ((20, -35, 30, 15),):
        x, y, w, h = q
        p = [App.Vector(x, y), App.Vector(x + w, y), App.Vector(x + w, y + h), App.Vector(x, y + h)]
        for i in range(4):
            front.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for x, y in ((17, -38), (53, -38), (53, -17), (17, -17)):
        front.addGeometry(Part.Circle(App.Vector(x, y), App.Vector(0, 0, 1), 1.6))
    doc.recompute()
    before = len(doc.Objects)
    command = Gui.Command.get("CaseOpenings_Create")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    expect(not command.isActive(), "not for a sketch outside a case")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(front)
    expect(command.isActive(), "for a sketch in the base")
    Gui.runCommand("CaseOpenings_Create")
    wait(500)
    obj = doc.Openings
    expect(bool(Gui.Control.activeDialog()) and obj.isValid(), "command opens the panel")
    expect(not field("PaneLedge").isVisible() and not field("PostHeight").isVisible() and field("Style").isVisible(), "only fields in use are shown")
    field("CirclesAre").setCurrentText("Antenna jig")
    settle()
    expect(field("AntennaFrequency").isVisible() and field("CoilWire").isVisible() and not field("CoilPitch").isVisible() and field("JigAngle").isVisible() and not field("PostHeight").isVisible(), "fields of an antenna jig")
    expect(abs(field("AntennaFrequency").property("value") - App.Units.Quantity(433.92)).Value < 1e-6, f"the usual frequency: {field('AntennaFrequency').property('value')}")
    field("AntennaFrequency").setProperty("value", App.Units.Quantity(868.3))
    field("JigHeldBy").setCurrentText("Snaps, put in from inside")
    settle()
    expect(not field("PostFastener").isVisible() and field("JigSeal").isVisible(), "snaps need no screws")
    field("JigHeldBy").setCurrentText("Screws from outside")
    settle()
    expect(field("PostFastener").isVisible(), "screws do")
    field("JigAngle").setProperty("value", App.Units.Quantity("-30 deg"))
    settle()
    expect(abs(obj.JigAngle.Value + 30) < 1e-6 and abs(obj.AntennaFrequency - 868.3) < 1e-6 and "exactly one circle" in obj.getStatusString(), f"the angle, and too many circles: {obj.JigAngle}, {obj.AntennaFrequency} MHz, {obj.getStatusString()}")
    field("CirclesAre").setCurrentText("Openings")
    settle()
    field("Style").setCurrentText("Grill")
    field("GrillPattern").setCurrentText("Bars")
    field("GrillGap").setProperty("value", App.Units.Quantity("2 mm"))
    settle()
    expect(obj.isValid() and field("GrillBar").isVisible() and abs(obj.GrillGap.Value - 2) < 1e-9 and len(obj.Shape.Faces) > len(obj.BaseFeature.Shape.Faces) + 30, "a grill")
    field("Style").setCurrentText("Open")
    expect(obj.ViewObject.Visibility and not doc.BaseShell.ViewObject.Visibility and not front.ViewObject.Visibility, "the cut part replaces the shell")
    field("Style").setCurrentText("Window")
    field("CirclesAre").setCurrentText("Mounting posts")
    field("PostHeight").setProperty("value", App.Units.Quantity("6 mm"))
    settle()
    expect(obj.isValid() and field("PaneLedge").isVisible() and field("PostInsertHole").isVisible() and "4 heat-set inserts" in obj.Hardware, f"window and posts: {obj.Hardware}")
    for name in ("Lid", "Tray", "Contents", "Spacers", "Gasket"):
        doc.getObject(name).ViewObject.Visibility = False
    shot("openings_inside", "viewIsometric")
    shot("openings_below", "viewBottom")
    button(QtWidgets.QDialogButtonBox.Ok)
    expect(not Gui.Control.activeDialog() and obj.isValid(), "OK closes the panel")
    obj.ViewObject.Proxy.doubleClicked(obj.ViewObject)
    wait(300)
    field("Style").setCurrentText("Open")
    settle()
    button(QtWidgets.QDialogButtonBox.Cancel)
    wait(300)
    expect(obj.Style == "Window" and obj.isValid(), "cancel restores the style")

    # With a part of its own
    held = doc.Base.newObject("Sketcher::SketchObject", "Pair")
    held.AttachmentSupport, held.MapMode = [(doc.FrontPlane, "")], "FlatFace"
    for x in (20, 50):
        held.addGeometry(Part.Circle(App.Vector(x, -10), App.Vector(0, 0, 1), 1.1))
    doc.recompute()
    count = len(doc.Objects)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(held)
    Gui.runCommand("CaseOpenings_Create")
    wait(500)
    pair = doc.Openings001
    field("CirclesAre").setCurrentText(site.HOLD)
    settle()
    bracket = doc.getObject("Bracket")
    expect(pair.isValid() and bracket and bracket.isValid() and bracket.ViewObject.Visibility, f"a bracket of its own {pair.getStatusString()}")
    expect(field("HeldThickness").isVisible() and field("PostHeight").isVisible() and not field("WireDiameter").isVisible(), "with its fields")
    shot("openings_bracket", "viewRear")
    field("CirclesAre").setCurrentText(site.LOOPS)
    settle()
    expect(pair.isValid() and not bracket.ViewObject.Visibility and field("WireWay").isVisible() and not field("PostHeight").isVisible(), "loops need no bracket")
    field("CirclesAre").setCurrentText(site.HOLD)
    settle()
    expect(bracket.ViewObject.Visibility and bracket.Shape.Volume > 50, "it comes back")
    expect(not field("PlugSlit").isVisible(), "a slit is only for a plug")
    field("Style").setCurrentText(site.PLUG)
    settle()
    expect(field("PlugSlit").isVisible() and "cannot share" in pair.getStatusString(), f"a plug needs its own sketch {pair.getStatusString()}")
    field("Style").setCurrentText(site.OPEN)
    settle()
    expect(pair.isValid(), "and it works again without")
    button(QtWidgets.QDialogButtonBox.Ok)
    bracket.Tip.ViewObject.Proxy.doubleClicked(bracket.Tip.ViewObject)
    wait(300)
    expect(field("CirclesAre").currentText() == site.HOLD, "a double click on the bracket opens the same panel")
    button(QtWidgets.QDialogButtonBox.Cancel)
    wait(300)
    doc.undo()
    wait(300)
    expect(len(doc.Objects) == count and doc.getObject("Bracket") is None, f"undo removes the bracket too {len(doc.Objects)} {count}")
    doc.undo()
    wait(300)
    expect(doc.getObject("Openings") is None and len(doc.Objects) == before + 1, f"undo removes the openings {[o.Name for o in doc.Objects][-4:]}")  # the pair stays
    expect(doc.Base.Tip == doc.BaseShell and doc.BaseShell.ViewObject.Visibility, "and the shell is shown again")


def ready_made():
    from freecad.snapfitcase import sketch_case

    Gui.getMainWindow().resize(1300, 1150)
    doc = App.newDocument("GuiPresets")
    Gui.activateWorkbench("CaseWorkbench")
    sk = doc.addObject("Sketcher::SketchObject", "Board")
    p = [App.Vector(x, y) for x, y in ((0, 0), (70, 0), (70, 50), (0, 50))]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for x, y in ((3.5, 3.5), (66.5, 3.5), (66.5, 46.5), (3.5, 46.5)):
        sk.addGeometry(Part.Circle(App.Vector(x, y), App.Vector(0, 0, 1), 1.6))
    doc.recompute()
    case = sketch_case.create(doc, sk)
    case.Closure, case.HingeStyle = kinds.SNAP, kinds.HOOKS
    case.BoardToBottom = 16
    doc.recompute()
    wait(600)
    doc.UndoMode = 1
    before = len(doc.Objects)
    command = Gui.Command.get("CasePreset_Create")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sk)
    expect(not command.isActive(), "not for other sketches")
    Gui.Selection.clearSelection()
    faces = [i for i, f in enumerate(doc.Base.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).x > 0.99]
    side = max(faces, key=lambda i: doc.Base.Shape.Faces[i - 1].Area * (doc.Base.Shape.Faces[i - 1].CenterOfMass.x > 60))
    # As a click in the 3D view does it: a face, by its path through the assembly
    Gui.Selection.addSelection(doc.Name, "CaseAssembly", f"Base.BaseShell.Face{side}")
    expect(command.isActive(), "for a face picked in the assembly")
    Gui.runCommand("CasePreset_Create")
    wait(500)
    port = doc.Openings
    expect(bool(Gui.Control.activeDialog()) and port.isValid() and port.Sketch.AttachmentSupport[0][0] == doc.RightPlane, "it opens the panel, on the wall's plane")
    field("PresetX").setProperty("value", App.Units.Quantity("20 mm"))
    settle()
    expect(port.isValid() and abs(port.Sketch.AttachmentOffset.Base.x - 20) < 1e-6, "it can be moved")
    button(QtWidgets.QDialogButtonBox.Ok)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.BottomPlane)
    Gui.runCommand("CasePreset_Create")
    wait(500)
    screen = doc.Openings001
    shown = [field(n).property("value").Value for n in ("PresetX", "PresetY")]
    expect(abs(shown[0] - 35) < 0.01 and abs(shown[1] + 25) < 0.01, f"it starts in the middle: {shown}")
    field("Preset").setCurrentText('OLED 1.3" 128 x 64 (Adafruit)')
    settle()
    expect(screen.isValid() and field("PostHeight").isVisible() and field("Style").currentText() == "Bevelled" and "OLED" in screen.Label, f"display with posts: {screen.Label}, {screen.Hardware}")
    field("PresetRotation").setCurrentText("90")
    field("PresetY").setProperty("value", App.Units.Quantity("-22 mm"))
    settle()
    expect(screen.isValid() and abs(screen.Sketch.AttachmentOffset.Rotation.Angle - math.pi / 2) < 1e-6 and abs(screen.Sketch.AttachmentOffset.Base.y + 22) < 1e-6, "turned and moved")
    for name in ("Lid", "Tray", "Contents", "Spacers", "Gasket"):
        doc.getObject(name).ViewObject.Visibility = False
    shot("presets", "viewIsometric")
    from freecad.snapfitcase import library

    library.folder = lambda: "/tmp/components"
    QtWidgets.QInputDialog.getText = staticmethod(lambda *args, **kwargs: ("My display", True))
    field("SaveComponent").click()
    settle()
    expect("My display" in library.components() and field("Preset").findText("My display") >= 0 and App.ActiveDocument == doc, "saved to the library")
    button(QtWidgets.QDialogButtonBox.Ok)
    screen.ViewObject.Proxy.doubleClicked(screen.ViewObject)
    wait(300)
    field("Preset").setCurrentText("LED 5 mm")
    settle()
    expect(screen.CirclesAre == "Openings" and screen.Style == "Open", "a light is a hole again")
    button(QtWidgets.QDialogButtonBox.Cancel)
    wait(300)
    expect("OLED" in screen.Sketch.Preset and screen.isValid() and screen.CirclesAre == "Mounting posts", "cancel brings the display back")
    doc.undo()
    doc.undo()
    wait(300)
    expect(len(doc.Objects) == before, f"undo removes both {len(doc.Objects)} {before}")


def holders():
    """Hold a component on a wall that is selected in the 3D view"""
    from freecad.snapfitcase import sketch_case
    from freecad.snapfitcase.geometry.contents import boards

    Gui.getMainWindow().resize(1300, 1150)
    doc = App.newDocument("GuiHolder")
    Gui.activateWorkbench("CaseWorkbench")
    sk = doc.addObject("Sketcher::SketchObject", "Board")
    p = [App.Vector(x, y) for x, y in ((0, 0), (90, 0), (90, 60), (0, 60))]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for x, y in ((3.5, 3.5), (86.5, 3.5), (86.5, 56.5), (3.5, 56.5)):
        sk.addGeometry(Part.Circle(App.Vector(x, y), App.Vector(0, 0, 1), 1.6))
    sensor = doc.addObject("Part::Box", "Sensor")
    sensor.Length, sensor.Width, sensor.Height = 15, 25, 8
    sensor.Placement.Base = App.Vector(30, -40, 0)
    doc.recompute()
    case = sketch_case.create(doc, sk)
    case.Closure, case.HingeStyle = kinds.SNAP, kinds.HOOKS
    case.Layout, case.BoardToBottom = boards.ALONE, 40
    doc.recompute()
    wait(600)
    doc.UndoMode = 1
    before = len(doc.Objects)
    command = Gui.Command.get("CaseHolder_Create")
    top = next(f"Face{i}" for i, f in enumerate(sensor.Shape.Faces, 1) if f.normalAt(0, 0).z > 0.9)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sensor, top)
    expect(not command.isActive(), "a component alone is not enough")
    inner = next(f"Face{i}" for i, f in enumerate(doc.Base.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).y > 0.99 and f.CenterOfMass.y < 5 and f.Area > 200)
    Gui.Selection.addSelection(doc.Base, inner)
    expect(command.isActive(), "with a wall it is")
    Gui.runCommand("CaseHolder_Create")
    wait(500)
    obj = doc.ComponentHolder
    expect(bool(Gui.Control.activeDialog()) and obj.isValid() and field("Component").text() == "Sensor", f"command opens the panel {obj.getStatusString()} {obj.Notes}")
    expect(field("SnapsPerSide").isVisible() and not field("HolderFastener").isVisible() and not field("WindowMargin").isVisible() and not field("WithGroup").isVisible(), "only fields in use are shown")
    before_move = doc.ComponentCopy.Shape.BoundBox.XMin
    field("MoveX").setProperty("value", App.Units.Quantity("-7 mm"))
    field("GapToWall").setProperty("value", App.Units.Quantity("1.5 mm"))
    field("WallOpening").setCurrentText("Window at the selected face")
    settle()
    expect(obj.isValid() and abs(doc.ComponentCopy.Shape.BoundBox.XMin - before_move + 7) < 1e-3 and field("WindowMargin").isVisible(), f"moved {obj.Notes}")
    Gui.ActiveDocument.ActiveView.viewRear()
    doc.Lid.Visibility = False
    shot("holder", "viewIsometric")
    field("HeldBy").setCurrentText("Screwed bracket")
    settle()
    wait(500)
    expect(obj.isValid() and field("HolderFastener").isVisible() and hasattr(doc, "Bracket") and "2 screws M2" in obj.Hardware, f"a bracket {obj.Hardware}")
    shot("holder_bracket")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.Base)
    field("UseComponent").click()
    expect("first" in field("Component").text() and obj.Whole == sensor, "not a part of the case")
    side = next(f"Face{i}" for i, f in enumerate(sensor.Shape.Faces, 1) if f.normalAt(0, 0).x > 0.9)
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(sensor, side)
    field("UseComponent").click()
    settle()
    expect(obj.isValid() and obj.Faces[1] == [side] and abs(doc.ComponentCopy.Shape.BoundBox.YLength - 15) < 1e-3, f"on another face {obj.getStatusString()} {doc.ComponentCopy.Shape.BoundBox}")
    button(QtWidgets.QDialogButtonBox.Ok)
    wait(500)
    expect(not Gui.Control.activeDialog() and sensor.Visibility, "Ok closes it, and the original stays")
    panels_edit(doc.ComponentCopy)
    expect(bool(Gui.Control.activeDialog()), "a double click on the copy opens it again")
    button(QtWidgets.QDialogButtonBox.Cancel)
    doc.undo()
    wait(800)
    expect(len(doc.Objects) == before and all(o.isValid() for o in doc.Objects), f"undo removes everything {len(doc.Objects)} {before}")


def rain_covers():
    doc = App.newDocument("Covered")
    box = doc.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = 80, 50, 40
    doc.recompute()
    Gui.Selection.clearSelection()
    expect(not Gui.Command.get("RainCover_Create").isActive(), "needs a selection")
    Gui.Selection.addSelection(box, "Face1")
    Gui.runCommand("RainCover_Create")
    wait(500)
    cover = doc.CoverParameters
    expect(cover.isValid() and field("Direction").text() == "Vertical", f"cover {cover.Size}")
    expect(field("CoveragePercent").isVisible() and not field("CoveredHeight").isVisible() and not field("CutSlots").isVisible(), "only the fields that matter")
    field("FitStyle").setCurrentText("Snap")
    settle()
    expect(cover.Snaps == 2 and not field("CutSlots").isVisible(), "snaps")
    field("CoveragePercent").setProperty("value", 60)
    settle()
    expect(cover.CoveragePercent == 60 and field("CutSlots").isVisible() and cover.CutShape.Solids and "Print" in cover.Proxy.summary(cover), "offers slots when the bottom stays open")
    field("RainHat").setChecked(True)
    field("RainLip").setChecked(True)
    settle()
    expect(field("HatDisks").isVisible() and field("LipWidth").isVisible() and cover.isValid(), f"hat and lip {cover.Size}")
    shot("cover", "viewIsometric")
    Gui.Selection.addSelection(box, "Face1")
    field("UseLine").click()
    settle()
    expect("first" in field("Direction").text() and not cover.Direction, "a face is no direction")
    Gui.Selection.clearSelection()
    edge = next(i for i, e in enumerate(box.Shape.Edges, 1) if abs(e.tangentAt(0).x) > 0.9)
    Gui.Selection.addSelection(box, f"Edge{edge}")
    field("UseLine").click()
    settle()
    expect(field("Direction").text() == f"Edge{edge} of Box" and abs(cover.EntityHeight.Value - 80) < 1e-6 and cover.isValid(), f"along X {cover.Size}")
    shot("cover_x")
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(doc.CoverShell, "Edge1")
    field("UseLine").click()
    expect("first" in field("Direction").text(), "not along itself")
    field("UseVertical").click()
    settle()
    expect(not cover.Direction and abs(cover.EntityHeight.Value - 40) < 1e-6, "vertical again")
    expect(button(QtWidgets.QDialogButtonBox.Ok), "OK")
    expect(all(o.isValid() for o in doc.Objects), "all valid")
    doc.undo()
    expect(not doc.findObjects("App::Part"), "one step to undo")

    # A part and an edge
    Gui.Selection.clearSelection()
    Gui.Selection.addSelection(box, "Face1")
    Gui.Selection.addSelection(box, f"Edge{edge}")
    Gui.runCommand("RainCover_Create")
    wait(500)
    expect(doc.CoverParameters.Direction[0] == box and abs(doc.CoverParameters.EntityHeight.Value - 80) < 1e-6, "along an edge that is selected too")
    button(QtWidgets.QDialogButtonBox.Cancel)
    expect(not doc.findObjects("App::Part"), "Cancel")


def export():
    """The dialog, and what it writes"""
    from freecad.snapfitcase import arrange, sketch_case, views

    folder = tempfile.mkdtemp()
    Gui.activateWorkbench("CaseWorkbench")
    doc = App.newDocument("Export")
    active = lambda: Gui.Command.get("CasePrint_Export").isActive()
    expect(not active(), "nothing to export yet")
    case = sketch_case.create_for_batteries(doc)
    arrange.update(doc)
    wait(300)
    expect(active(), "something to export")
    asked, told = [], []
    files, box = QtWidgets.QFileDialog, QtWidgets.QMessageBox
    kept = files.getSaveFileName, box.information, box.question, box.warning
    answer = [[os.path.join(folder, "box")], box.No]
    files.getSaveFileName = staticmethod(lambda _window, _title, start, _kinds: (asked.append(start), (answer[0][0] if len(answer[0]) == 1 else answer[0].pop(0), ""))[1])
    box.information = staticmethod(lambda _window, _title, text: told.append(text))
    box.warning = staticmethod(lambda _window, _title, text: told.append("no: " + text))
    box.question = staticmethod(lambda _window, _title, text: (told.append(text), answer[1])[1])
    run_it = lambda: Gui.runCommand("CasePrint_Export")
    try:
        run_it()
        path = os.path.join(folder, "box.3mf")
        expect(asked[-1].endswith("Export.3mf") and os.path.getsize(path) > 1000 and "1 x Base" in told[-1] and "1 x Lid" in told[-1] and "no soft parts" in told[-1], f"saved: {told[-1:]}")
        stamp = os.path.getmtime(path)
        run_it()
        expect("Replace box.3mf?" == told[-1] and os.path.getmtime(path) == stamp, "asks before it replaces a file that the dialog did not ask about")
        answer[1] = box.Yes
        run_it()
        expect("1 x Base" in told[-1] and os.path.getmtime(path) > stamp, "and replaces it")
        case.GasketThickness = 2
        arrange.update(doc)
        answer[0], count = [path, os.path.join(folder, "soft.3mf"), ""], len(asked)
        run_it()
        expect(asked[count:][1:] == [os.path.join(folder, "box-TPU.3mf")] and os.path.getsize(os.path.join(folder, "soft.3mf")) > 1000 and "1 x Gasket" in told[-1], f"asks for a file for soft parts {asked[count:]} {told[-1:]}")
        case.SideWallThickness = 0.01
        doc.recompute()
        run_it()
        expect(told[-1].startswith("no: ") and "error" in told[-1], told[-1])
        case.SideWallThickness = 2
        arrange.update(doc)
        count, answer[0] = len(told), [""]
        run_it()
        expect(len(told) == count, "Cancel")
    finally:
        files.getSaveFileName, box.information, box.question, box.warning = kept
    QtGui.QIcon(views.icon("ExportPrint")).pixmap(128, 128).save(os.path.join(os.environ["SHOTS"], "icon.png"))


def undo():
    """A change in the Data tab and the clips and joints that follow it are undone and redone together."""
    Gui.activateWorkbench("CaseWorkbench")
    doc = App.newDocument("Undo")
    doc.UndoMode = 1
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    p = [App.Vector(*q) for q in ((0, 0), (80, 0), (80, 50), (0, 50))]
    sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
    doc.recompute()
    select_and_run(sk)
    settle()
    button(QtWidgets.QDialogButtonBox.Ok)
    case, usual = doc.SketchCase, doc.SketchCase.Closure
    clips = lambda: sum(o.TypeId == "App::Link" for o in doc.Objects)
    steps = len(doc.UndoNames)
    doc.openTransaction("Edit Closure")
    case.Closure = "Separate clips"
    doc.commitTransaction()
    doc.recompute()
    wait(800)
    many = clips()
    expect(many == case.TabCount - 1 and len(doc.UndoNames) == steps + 2, f"the clips follow: {many}, {doc.UndoNames}")
    for round_ in (1, 2):
        Gui.runCommand("Std_Undo")
        wait(1000)
        expect(case.Closure == usual and clips() == 0 and len(doc.UndoNames) == steps, f"undone at once: {case.Closure}, {clips()}, {doc.UndoNames}")
        expect(len(doc.RedoNames) == 2 and all(o.isValid() for o in doc.Objects), f"can be redone: {doc.RedoNames}")
        Gui.runCommand("Std_Redo")
        wait(1000)
        expect(case.Closure == "Separate clips" and clips() == many and not doc.RedoNames, f"redone at once: {case.Closure}, {clips()}, {doc.RedoNames}")


def fits(name):
    """Whether the whole field is inside the part of the task view that is seen."""
    inside, widget = field(name), None
    view = inside.parentWidget()
    while view is not None and not isinstance(view, QtWidgets.QAbstractScrollArea):
        view = view.parentWidget()
    if view is None:
        return False
    widget = view.viewport()
    left, right = (inside.mapTo(widget, QtCore.QPoint(x, 0)).x() for x in (0, inside.width()))
    return left >= 0 and right <= widget.width()


def handling():
    """What the panel, the buttons and the tree do besides changing a case."""
    from freecad.snapfitcase import panels, picking, presets, printing, sketch_case

    Gui.getMainWindow().resize(1300, 1150)
    Gui.activateWorkbench("CaseWorkbench")
    doc = App.newDocument("Handling")
    doc.UndoMode = 1
    box, told, answer = QtWidgets.QMessageBox, [], [None]
    kept = box.warning, box.question
    box.warning = staticmethod(lambda _window, _title, text: told.append(text))
    box.question = staticmethod(lambda _window, _title, text, _buttons=None: (told.append(text), answer[0])[1])
    sk, other = (doc.addObject("Sketcher::SketchObject", name) for name in ("ABoardWithAVeryLongNameThatFitsNowhere", "Open"))
    p = [App.Vector(x, y) for x, y in ((0, 0), (70, 0), (70, 50), (0, 50))]
    sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
    sk.addGeometry([Part.Circle(App.Vector(x, y), App.Vector(0, 0, 1), 1.6) for x in (3.5, 66.5) for y in (3.5, 46.5)])
    other.addGeometry(Part.LineSegment(p[0], p[1]))
    doc.recompute()
    try:
        before = len(doc.Objects)
        select_and_run(sk)
        settle()
        case = doc.SketchCase
        order = [w for w in Gui.getMainWindow().findChildren(QtWidgets.QWidget) if w.objectName().startswith("Section") and w.isVisible()]
        order = [w.objectName()[7:] for w in sorted(order, key=lambda w: w.mapToGlobal(QtCore.QPoint(0, 0)).y())]
        expect(order[:3] == ["Sketches", "KindOfCase", "Case"] and field("Closure").isVisible(), f"the choices that decide the others come first: {order}")
        shot("handling", "viewIsometric")
        names = [q.name for q in case.Proxy.PARAMETERS if field(q.name).isVisible()]
        outside = [name for name in names if not fits(name)] + [name for name in ("UseBoard", "ClearBoard") if not fits(name)]
        expect(len(names) > 30 and not outside, f"{len(names)} fields are inside the panel, but for {outside}")
        now = {name: field("Actual" + name).text() for name in ("BoardScrewDiameter", "BoardScrewLength", "SpacerDiameter", "FastenerCount", "LipWidth")}
        expect(all(text.startswith("now ") for text in now.values()), f"what zeros became {now}")
        field("Closure").setCurrentText(kinds.LATCHES)
        settle()
        expect(field("ActualHingeSide").text() == "now back", f"hinge side: {field('ActualHingeSide').text()}")
        field("NozzleDiameter").setProperty("value", App.Units.Quantity("0 mm"))
        settle()
        button(QtWidgets.QDialogButtonBox.Ok)
        expect(bool(Gui.Control.activeDialog()) and "Correct the error" in field("Status").text(), f"OK tells why it does nothing: {field('Status').text()}")
        field("NozzleDiameter").setProperty("value", App.Units.Quantity("0.4 mm"))
        texts, update = [], panels.arrange.update
        panels.arrange.update = lambda doc: (texts.append((field("Status").text(), QtWidgets.QApplication.overrideCursor() is not None)), update(doc))
        settle()
        panels.arrange.update = update
        expect(texts == [("Computing...", True)] and not field("Status").text() and not QtWidgets.QApplication.overrideCursor(), f"it tells that it is busy {texts}")
        button(QtWidgets.QDialogButtonBox.Ok)

        in_tree = {name: doc.getObject(name).ViewObject.ShowInTree for name in ("Base", "Gasket", "Clip", "Tray", "BatteryLid", "Spacers", "LatchPrint")}
        expect([name for name, on in in_tree.items() if on] == ["Base", "Clip", "Tray", "Spacers"], f"the tree has only what is used {in_tree}")
        case.GasketThickness = 1.6
        doc.recompute()
        wait(300)
        expect(doc.Gasket.ViewObject.ShowInTree, "and what is used from then on")

        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(other)
        many = len(doc.Objects)
        Gui.runCommand("SketchCase_Create")
        wait(300)
        expect(told or Gui.Control.activeDialog(), f"an outline that is not closed is told {told}")
        if Gui.Control.activeDialog():
            button(QtWidgets.QDialogButtonBox.Cancel)
        create, count = sketch_case.create, len(told)
        sketch_case.create = lambda *_args: 1 / 0
        Gui.Selection.addSelection(sk)
        Gui.Selection.removeSelection(other)
        Gui.runCommand("SketchCase_Create")
        wait(300)
        sketch_case.create = create
        expect(len(told) == count + 1 and "Could not create the case" in told[-1] and len(doc.Objects) == many, f"a failure is told in a box {told[-1:]}")

        # Where a face was clicked, in a case that is not at the origin
        shape = doc.Base.Shape
        face = max((i for i, f in enumerate(shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).x > 0.99), key=lambda i: shape.Faces[i - 1].BoundBox.XMax)
        middle = shape.Faces[face - 1].CenterOfMass
        at = App.Vector(middle.x, 31.2, middle.z)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(doc.Name, "Base", f"BaseShell.Face{face}", at.x, at.y, at.z)
        expect((picking.clicked(Gui.Selection.getSelectionEx()[0]) - at).Length < 1e-3, "where it was clicked is known")
        Gui.runCommand("CasePreset_Create")
        wait(500)
        port = doc.PresetSketch
        expect(abs(presets.position(port)[0] - 31) < 1e-6, f"the component is there, in steps of half a millimetre {presets.position(port)}")
        button(QtWidgets.QDialogButtonBox.Ok)

        # A thing and a line, in any order
        thing = doc.addObject("Part::Box", "Thing")
        doc.recompute()
        for objects in ((thing, other), (other, thing)):
            Gui.Selection.clearSelection()
            for o in objects:
                Gui.Selection.addSelection(o)
            found = picking.thing_and_line(Gui.Selection.getSelectionEx())
            expect(found == (thing, (other, [""])) and Gui.Command.get("RainCover_Create").isActive(), f"a part and a line {[o.Name for o in objects]}")
        doc.removeObject("Thing")

        # Several cases at once
        second = sketch_case.create_for_batteries(doc)
        doc.recompute()
        wait(500)
        hard, _soft, notes = printing.collect([case, second])
        expect({"Case: Base", "Battery case: Base"} <= {q.name for q in hard} and not notes, f"named after their case {[q.name for q in hard]}")
        second.NozzleDiameter = 0
        doc.recompute()
        hard, _soft, notes = printing.collect([case, second])
        expect(all(q.name.startswith("Case: ") for q in hard) and "Left out" in notes[0], f"one with an error is left out {notes}")

        def agree():
            """To FreeCAD's own warning that others depend on it."""
            asks = QtWidgets.QApplication.activeModalWidget()
            if isinstance(asks, box):
                asks.button(box.Yes).click()

        clicker = QtCore.QTimer()
        clicker.timeout.connect(agree)
        clicker.start(200)
        for answer[0], what in ((box.No, "kept"), (box.Yes, "deleted")):
            Gui.Selection.clearSelection()
            Gui.Selection.addSelection(second)
            Gui.runCommand("Std_Delete")
            wait(500)
            expect(bool(doc.getObject("BatteryCase")) == (what == "kept") and "Battery case" in told[-1], f"a whole case is {what}: {told[-1:]}")
        doc.undo()
        wait(500)
        expect(bool(doc.getObject("BatteryCase")) and doc.getObject("BatteryAssembly"), "and comes back with one undo")
        doc.redo()
        wait(300)
        Gui.Selection.addSelection(case)
        Gui.runCommand("Std_Delete")
        wait(500)
        left = [o.Name for o in doc.Objects]
        expect(len(left) == before, f"only the sketches are left {left}")
    finally:
        box.warning, box.question = kept


def main():
    faulthandler.dump_traceback_later(150, file=log)
    for title in ("Contacts", "Printing"):  # which are folded away at first
        App.ParamGet("User parameter:BaseApp/Preferences/Mod/SnapFitCase/FoldedSections").SetBool(title, False)
    try:
        {"batteries": battery_cases, "closures": battery_closures, "outline": outline_closures, "sketches": sketches, "boards": board_cases, "openings": cut_open, "defaults": defaults, "presets": ready_made, "covers": rain_covers, "holders": holders, "export": export, "undo": undo, "handling": handling}.get(os.environ.get("PART"), run)()
    except Exception:
        say("FAIL crashed\n" + traceback.format_exc())
    faulthandler.cancel_dump_traceback_later()
    say("DONE")
    log.close()
    os._exit(0)


QtCore.QTimer.singleShot(1500, main)
