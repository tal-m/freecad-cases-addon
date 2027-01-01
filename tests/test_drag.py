# SPDX-License-Identifier: MIT
"""Drags parts of the assembly with the mouse.

Run with: freecad tests/test_drag.py   (env WHICH=snap, clips, latch, spring, slide, hinge, slots, pins, beside or below; TILT=1; SHOTS=folder)
"""

import faulthandler
import math
import os
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from freecad.snapfitcase import arrange, sketch_case
from freecad.snapfitcase.geometry.closures import kinds
from freecad.snapfitcase.geometry.contents import boards
from PySide import QtCore, QtGui, QtWidgets

V = App.Vector
OUT = os.environ.get("SHOTS", "/tmp")
WHICH = os.environ.get("WHICH", "latch")
KIND = {"snap": kinds.SNAP, "clips": kinds.CLIPS, "latch": kinds.LATCHES, "spring": kinds.SPRINGS}.get(WHICH)
TILT = os.environ.get("TILT", "") == "1"
START = time.time()
log = open(os.path.join(OUT, "gui.log"), "w")


def say(text):
    log.write(f"{time.time() - START:5.1f}s {text}\n")
    log.flush()


def expect(ok, text):
    say(("ok   " if ok else "FAIL ") + text)


def wait(ms):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(ms, loop.quit)
    loop.exec()


def drag(start, path, measure, name):
    """Press at a point in space, move through others, and return the measure at each."""
    view = Gui.ActiveDocument.ActiveView
    port = view.graphicsView().viewport()
    ratio = port.devicePixelRatio()
    left, none = QtCore.Qt.LeftButton, QtCore.Qt.NoButton

    def pixel(p):
        x, y = view.getPointOnViewport(p)
        return x / ratio, port.height() - y / ratio

    def send(kind, at, button, buttons):
        p = QtCore.QPointF(*at)
        g = QtCore.QPointF(port.mapToGlobal(p.toPoint()))
        event = QtGui.QMouseEvent(kind, p, g, button, buttons, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(port, event)

    Gui.Selection.clearSelection()
    last = pixel(start)
    for d in (6, 3, 0):
        send(QtCore.QEvent.MouseMove, (last[0] + d, last[1]), none, none)
        wait(60)
    send(QtCore.QEvent.MouseButtonPress, last, left, left)
    wait(30)
    result = []
    for target in map(pixel, path):
        for k in range(1, 9):
            at = [a + (b - a) * k / 8 for a, b in zip(last, target)]
            send(QtCore.QEvent.MouseMove, at, none, left)
            wait(8)
        last = target
        result.append(measure())
    wait(100)
    Gui.getMainWindow().grab().save(os.path.join(OUT, name + ".png"))
    send(QtCore.QEvent.MouseButtonRelease, last, left, none)
    wait(60)
    Gui.Selection.clearSelection()
    return [round(r, 1) for r in result]


def run():
    Gui.getMainWindow().resize(1300, 900)
    doc = App.newDocument("DragTest")
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    p = [V(*q) for q in ((0, 0), (90, 0), (90, 50), (0, 50))]
    sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
    if TILT:
        sk.Placement = App.Placement(V(5, 6, 7), App.Rotation(V(1, 0, 0), 90))
    doc.recompute()
    case = sketch_case.create(doc, sk)
    case.HingeStyle = kinds.HOOKS
    case.GasketThickness, case.Closure, case.FastenerCount = 1.6, KIND, 2
    case.LatchStyle = "Pull lip"  # a flat one is pulled in below()
    if KIND == kinds.SPRINGS:
        case.HingeStyle = "Slots"
    doc.recompute()
    wait(500)  # the further clips are added by themselves
    links = [o for o in doc.Objects if o.TypeId == "App::Link"]
    expect(len(links) == (case.TabCount - 1 if KIND in (kinds.CLIPS, kinds.LATCHES) else 0), f"{len(links)} copies")
    expect(all(o.isValid() for o in doc.Objects), "everything is valid")

    def at(x, y, z):
        return case.Frame.multVec(V(x, y, z))

    def look(*rotations):
        turn = case.Frame.Rotation
        for axis, angle in rotations:
            turn = turn * App.Rotation(V(*axis), angle)
        view = Gui.ActiveDocument.ActiveView
        view.setCameraOrientation(turn.Q)
        Gui.SendMsgToActiveView("ViewFit")
        wait(200)
        view.getCameraNode().height.setValue(150)
        wait(100)

    def move(body, start, carrier):
        """The body's motion since the start, relative to its carrier."""
        now = carrier.Placement.inverse().multiply(body.Placement)
        return now.multiply(start.inverse())

    def angle(m):
        a = math.degrees(m.Rotation.Angle)  # opening turns about -X here
        return a if m.Rotation.Axis.x <= 0 else 360 - a

    front = ((1, 0, 0), 70), ((0, 1, 0), -15)
    side = ((0, 0, 1), -60), ((1, 0, 0), 80)
    Gui.ActiveDocument.setEdit(doc.CaseAssembly.Name)
    closed = App.Placement()
    if KIND not in kinds.HINGED:
        look(*front)
        y = doc.SketchCase.LidShape.BoundBox.YMin

        def height():
            m = move(doc.Lid, closed, doc.Base)
            return m.Base.z if abs(m.Base.x) + abs(m.Base.y) + m.Rotation.Angle < 1e-4 else -99

        up, down = drag(at(45, y, 24), [at(45, y, 40), at(45, y, 5)], height, "lid")
        expect(up > 10 and down == 0, f"lid slides up and stops at the bottom: {up}, {down}")
    else:
        look(*side)
        path = [at(45, *q) for q in ((0, 60), (30, 90), (70, 100), (140, 60), (170, -20))]
        got = drag(at(45, -2, 27), path, lambda: angle(move(doc.Lid, closed, doc.Base)), "lid_open")
        expect(got == sorted(got) and got[0] > 20, f"lid turns open: {got}")
        expect(abs(got[-1] - case.LidAngle.Value) < 0.2, f"and stops at {case.LidAngle.Value:.0f}")
    case.touch()
    doc.recompute()
    wait(200)

    if KIND in (kinds.CLIPS, kinds.LATCHES):
        carrier = doc.Lid if KIND == kinds.LATCHES else doc.Base
        home = case.ClipPlacements[0]
        s = doc.Clip.Shape.copy()
        s.Placement = case.Frame.inverse().multiply(doc.Clip.Placement)
        box = s.BoundBox
        if KIND == kinds.CLIPS:
            look(*front)
            x, y, z = box.Center.x, box.YMin, box.ZMin + 5
            off, on = drag(at(x, y, z), [at(x + 20, y, z), at(x - 20, y, z)], lambda: move(doc.Clip, home, carrier).Base.x, "clip")
            expect(off > 15 and on == 0, f"clip slides off and stops when seated: {off}, {on}")
        else:
            look(*side)
            x, y, z = box.XMax, box.YMin + 5.5, box.ZMin + 14
            path = [at(x, y - 15, z + 3), at(x, y - 40, z + 40), at(x, y + 30, z + 30)]
            got = drag(at(x, y, z), path, lambda: angle(move(doc.Clip, home, carrier)), "latch")
            expect(5 < got[0] < got[1] < 90 and abs(got[2] - 100) < 0.2, f"latch turns and stops at 100: {got}")
    Gui.ActiveDocument.resetEdit()


def battery_cases():
    """WHICH=slide, hinge, slots or pins: the lid of a battery case."""
    Gui.getMainWindow().resize(1300, 900)
    doc = App.newDocument("DragTest")
    case = sketch_case.create_for_batteries(doc)
    case.Closure = {"slide": kinds.SLIDE_SNAP, "slots": kinds.INSIDE_SPRING}.get(WHICH, kinds.OUTSIDE_SNAP)
    if WHICH == "slots":
        case.HingeStyle = "Slots inside"
    elif WHICH == "pins":
        case.HingeStyle = "Screws"
    doc.recompute()
    wait(500)
    view = Gui.ActiveDocument.ActiveView
    view.setCameraOrientation((App.Rotation(V(1, 0, 0), 55) if WHICH == "slide" else App.Rotation(V(0, 0, 1), 90) * App.Rotation(V(1, 0, 0), 80)).Q)
    Gui.SendMsgToActiveView("ViewFit")
    wait(200)
    view.getCameraNode().height.setValue(150)
    wait(100)
    Gui.ActiveDocument.setEdit(doc.BatteryAssembly.Name)
    top, front = case.LidShape.BoundBox.ZMax, case.LidShape.BoundBox.YMin
    if WHICH == "slide":
        got = drag(V(0, 0, top), [V(25, 0, top), V(-20, 0, top)], lambda: doc.Lid.Placement.Base.x, "slide")
        expect(got[0] > 20 and got[1] == 0, f"lid slides out and stops when closed: {got}")
    else:
        def angle():
            turn = doc.Lid.Placement.Rotation  # opening turns about -X
            a = math.degrees(turn.Angle)
            return a if turn.Axis.x <= 0 else 360 - a

        path = [V(0, *q) for q in ((front + 5, 25), (front + 20, 45), (20, 45), (50, -10))]
        got = drag(V(case.LidShape.BoundBox.XMax, front + 4, top - 0.8), path, angle, "hinge")
        expect(got == sorted(got) and got[0] > 10 and abs(got[-1] - case.LidAngle.Value) < 0.2, f"lid turns open to its stop: {got}")
    Gui.ActiveDocument.resetEdit()


def new_board():
    doc = App.newDocument("DragTest")
    sk = doc.addObject("Sketcher::SketchObject", "Board")
    p = [V(*q) for q in ((0, 0), (70, 0), (70, 50), (0, 50))]
    sk.addGeometry([Part.LineSegment(p[i], p[(i + 1) % 4]) for i in range(4)])
    for x, y in ((3.5, 3.5), (66.5, 3.5), (66.5, 46.5), (3.5, 46.5)):
        sk.addGeometry(Part.Circle(V(x, y), V(0, 0, 1), 1.6))
    doc.recompute()
    case = sketch_case.create(doc, sk)
    case.Closure, case.HingeStyle = kinds.SNAP, kinds.HOOKS
    return case


def below():
    """WHICH=below: the latch of a board case that stands on its lid turns on the base."""
    Gui.getMainWindow().resize(1300, 900)
    case = new_board()
    doc = case.Document
    case.Closure = kinds.LATCHES
    arrange.update(doc)
    wait(500)
    axis = case.Frame * case.ClipPlacements[0] * case.ClipMotion
    latch, home = doc.Clip.Shape.copy(), doc.Clip.Placement
    box = latch.BoundBox
    local = latch.copy()
    local.Placement = axis.inverse() * latch.Placement
    # The free end is above the screw; look along the screw
    along = axis.Rotation.multVec(V(0, 0, 1))
    side = max(v.Point.z for v in local.Vertexes)
    grip = V(box.Center.x, box.Center.y, box.ZMax - 1.5)
    grip = grip + along * (side - (grip - axis.Base).dot(along))
    expect(box.ZMax - axis.Base.z > axis.Base.z - box.ZMin, "its screw is at the lower end")
    view = Gui.ActiveDocument.ActiveView
    view.setCameraOrientation(App.Rotation(V(0, 0, 1).cross(along), V(0, 0, 1), along, "ZYX").Q)
    Gui.SendMsgToActiveView("ViewFit")
    wait(200)
    view.getCameraNode().height.setValue(150)
    wait(100)
    Gui.ActiveDocument.setEdit(doc.CaseAssembly.Name)
    turned = lambda a: axis.multVec(App.Rotation(V(0, 0, 1), a).multVec(axis.inverse().multVec(grip)))

    def angle():
        turn = (axis.inverse() * doc.Clip.Placement * home.inverse() * axis).Rotation
        return math.degrees(turn.Angle) * (1 if turn.Axis.z > 0 else -1)

    got = drag(grip, [turned(a) for a in (30, 60, 90, 130)], angle, "below")
    expect(20 < got[0] < got[1] < got[2] < 100 and abs(got[3] - 100) < 0.2, f"latch turns down and stops at 100: {got}")
    expect(doc.Base.Placement.isSame(case.Frame, 1e-6) and doc.Lid.Placement.isSame(case.Frame, 1e-6), "the case stays closed")
    Gui.ActiveDocument.resetEdit()


def beside():
    """WHICH=beside: the battery lid of a board case, with the main lid closed."""
    Gui.getMainWindow().resize(1300, 900)
    case = new_board()
    doc = case.Document
    case.Layout, case.BatterySide, case.BatteriesRun = boards.TWO_LIDS, "Back", "Along the board"
    doc.recompute()
    wait(500)
    view = Gui.ActiveDocument.ActiveView
    view.setCameraOrientation(App.Rotation(V(1, 0, 0), 20).Q)
    Gui.SendMsgToActiveView("ViewFit")
    wait(200)
    Gui.ActiveDocument.setEdit(doc.CaseAssembly.Name)
    frame, box = case.Frame, case.BatteryLidShape.BoundBox
    at = lambda x: frame.multVec(V(box.Center.x + x, box.Center.y, box.ZMax))
    moved = lambda: (doc.BatteryLid.Placement.Base - frame.Base).x
    got = drag(at(0), [at(25), at(-20)], moved, "beside")
    expect(got[0] > 20 and abs(got[1]) < 0.1, f"battery lid slides out and stops when closed: {got}")
    expect(doc.Lid.Placement.isSame(frame, 1e-6), "the main lid stays where it is")
    Gui.ActiveDocument.resetEdit()


def main():
    faulthandler.dump_traceback_later(50, file=log)
    try:
        run() if KIND else {"beside": beside, "below": below}.get(WHICH, battery_cases)()
    except Exception:
        say("FAIL crashed\n" + traceback.format_exc())
    faulthandler.cancel_dump_traceback_later()
    say("DONE")
    log.close()
    os._exit(0)


QtCore.QTimer.singleShot(1500, main)
