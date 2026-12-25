# SPDX-License-Identifier: MIT
"""Document behaviour: recompute, formulas, assembly, save and reload."""

import os
import sys
import tempfile
import traceback

import FreeCAD as App
import Part
import Sketcher
from freecad.snapfitcase import battery, battery_case
from freecad.snapfitcase import case as model

V = App.Vector
failures = 0


def expect(ok, text):
    global failures
    failures += not ok
    print(("ok   " if ok else "FAIL ") + text)
    sys.stdout.flush()


def near(a, b, tol=1e-4):
    return abs(a - b) < tol


def rectangle(doc, a, b):
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    p = [V(0, 0), V(a, 0), V(a, b), V(0, b)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for i in range(4):
        sk.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % 4, 1))
        sk.addConstraint(Sketcher.Constraint("Horizontal" if i % 2 == 0 else "Vertical", i))
    sk.addConstraint(Sketcher.Constraint("Coincident", 0, 1, -1, 1))
    sk.renameConstraint(sk.addConstraint(Sketcher.Constraint("DistanceX", 0, 1, 0, 2, a)), "Length")
    sk.renameConstraint(sk.addConstraint(Sketcher.Constraint("DistanceY", 1, 1, 1, 2, b)), "Width")
    return sk


def copies(doc):
    return [o for o in doc.Objects if o.TypeId == "App::Link"]


def clip_shapes(doc):
    return [Part.getShape(o) for o in [doc.Clip] + copies(doc)]


def turned(axis, angle):
    step = App.Placement(V(), App.Rotation(V(0, 0, 1), angle))
    return axis.multiply(step).multiply(axis.inverse())


def basics():
    doc = App.newDocument("CaseTest")
    sk = rectangle(doc, 60, 40)
    doc.recompute()
    case = model.create(doc, sk)
    doc.recompute()
    asm = doc.SnapFitAssembly
    base, lid, gasket, clip = (doc.getObject(n) for n in ("Base", "Lid", "Gasket", "Clip"))
    expect(all(o.isValid() for o in doc.Objects), "everything recomputes cleanly")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    expect(near(base.Shape.BoundBox.XLength, 64), "base is outline plus walls")
    expect(near(base.Shape.BoundBox.ZMin, -1.2) and near(base.Shape.BoundBox.ZMax, 15), "base heights")
    expect(all(b.TypeId == "PartDesign::Body" and b in asm.Group for b in (base, lid, gasket, clip)), "bodies in assembly")

    sk.setDatum("Length", App.Units.Quantity("90 mm"))
    doc.recompute()
    expect(near(base.Shape.BoundBox.XLength, 94), "editing the sketch updates the base")
    expect(near(lid.Shape.BoundBox.XLength, 90 + 2 * (2 + 0.15 + 1.2)), "and the lid")

    case.setExpression("TotalHeight", "Outline.Constraints.Width / 2 + 15 mm")
    case.setExpression("SplitHeight", "TotalHeight * 0.5")
    doc.recompute()
    expect(near(case.TotalHeight.Value, 35) and near(base.Shape.BoundBox.ZMax, 17.5), "formulas drive heights")
    sk.setDatum("Width", App.Units.Quantity("50 mm"))
    doc.recompute()
    expect(near(base.Shape.BoundBox.ZMax, 20), "formulas follow the sketch")
    case.NozzleDiameter = 0.6
    case.LayerHeight = 0.3
    expect(doc.recompute() and near(case.SnapEngagement.Value, 0.6), "default formula: engagement follows nozzle")
    case.NozzleDiameter = 0.4
    case.LayerHeight = 0.2



def closures():
    doc = App.newDocument("CaseTest")
    sk = rectangle(doc, 60, 50)
    case = model.create(doc, sk)
    asm = doc.SnapFitAssembly
    base, lid, gasket, clip = (doc.getObject(n) for n in ("Base", "Lid", "Gasket", "Clip"))
    case.GasketThickness = 1.6
    case.Closure = "Separate clips"
    model.update(doc)
    expect(gasket.Tip.InUse and clip.Tip.InUse, "gasket and clips become active")
    expect(case.TabCount == 1 + len(copies(doc)) > 2, "one clip per position")
    shapes = clip_shapes(doc)
    expect(all(s.common(base.Shape).Volume < 0.02 for s in shapes), "clips sit in place in the assembly")

    # Extra features on a generated body survive a change.
    s2 = base.newObject("Sketcher::SketchObject", "Port")
    s2.addGeometry(Part.Circle(V(45, 25, 0), V(0, 0, 1), 4))
    pocket = base.newObject("PartDesign::Pocket", "PortHole")
    pocket.Profile, pocket.Type, pocket.Midplane = s2, 1, True
    doc.recompute()
    hole = base.Shape.isInside(V(45, 25, -0.6), 1e-3, False)
    case.BottomThickness = 2
    doc.recompute()
    expect(pocket.isValid() and not hole and not base.Shape.isInside(V(45, 25, -1), 1e-3, False), "added pocket survives")

    # Placement: tilt the sketch.
    sk.Placement = App.Placement(V(5, 6, 7), App.Rotation(V(1, 0, 0), 90))
    doc.recompute()
    c = lid.getGlobalPlacement().multVec(V(0, 0, 1)) - lid.getGlobalPlacement().Base
    expect((c - V(0, -1, 0)).Length < 1e-6, "case follows a moved, tilted sketch")

    # The solver must put a displaced lid back.
    lid.Placement = case.Frame.multiply(App.Placement(V(3, 4, 5), App.Rotation(10, 20, 30)))
    code = asm.solve()
    local = case.Frame.inverse().multiply(lid.Placement)
    expect(code == 0 and abs(local.Base.x) + abs(local.Base.y) + local.Rotation.Angle < 1e-5, f"the lid can only slide ({code}, {local})")
    # An open lid stays open until the case changes.
    lid.Placement = case.Frame.multiply(App.Placement(V(0, 0, 12), App.Rotation()))
    doc.recompute()
    local = case.Frame.inverse().multiply(lid.Placement)
    expect(near(local.Base.z, 12), "an open lid stays open")
    case.TotalHeight = 33
    model.update(doc)
    expect(lid.Placement.isSame(case.Frame, 1e-6), "a change closes the case")
    joints = [j for j in doc.Joints.Group if getattr(j, "CasePart", "") == "Clip"]
    expect(len(joints) == case.TabCount and all(j.JointType == "Slider" and j.Reference1[0] == base for j in joints), "every clip slides on the base")
    case.Closure = "Snap tabs"
    model.update(doc)
    expect(not copies(doc) and len(doc.Joints.Group) == 4, "clips and their joints are removed")



def latches():
    doc = App.newDocument("CaseTest")
    sk = rectangle(doc, 90, 50)
    case = model.create(doc, sk)
    case.Closure = "Hooks and latches"
    case.LatchCount = 2
    model.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and case.TabCount == 2, "hooks and latches build")
    expect("4 screws M3 x 16" in case.Hardware, "hardware: " + case.Hardware)
    expect(doc.Clip.Label == "Latch" and [o.Label for o in copies(doc)] == ["Latch 2"], "bodies are renamed")
    parts = clip_shapes(doc)
    expect(len(parts) == 2 and all(s.common(doc.Base.Shape).Volume + s.common(doc.Lid.Shape).Volume < 0.02 for s in parts), "latches sit in place")
    front = min(s.BoundBox.YMin for s in parts)
    expect(front < -8 and doc.Base.Shape.BoundBox.YMax < 60, "latches in front, hooks at the back")
    joints = {(j.CasePart, j.CaseIndex): j for j in doc.Joints.Group if "CasePart" in j.PropertiesList}
    expect(all(j.JointType == "Revolute" for j in joints.values()) and joints["Clip", 1].Reference1[0] == doc.Lid, "the lid is hinged and carries the latches")
    opened = turned(case.LidMotion, 60)
    for o in [doc.Lid, doc.Clip] + copies(doc):
        o.Placement = opened.multiply(o.Placement)
    code = doc.SnapFitAssembly.solve()
    expect(code == 0 and doc.Lid.Placement.isSame(opened, 1e-5), "the solver accepts the open lid")
    expect(sum(s.common(doc.Base.Shape).Volume for s in [doc.Lid.Shape] + clip_shapes(doc)) < 0.02, "the open lid and latches are clear of the base")
    case.HingeSide = 1
    model.update(doc)
    expect(doc.Clip.Shape.BoundBox.YMax > 55, "hinge side 1 swaps them")
    case.setExpression("LatchCount", "TotalHeight > 20 mm ? 1 : 2")
    case.ScrewDiameter, case.ScrewLength = 2, 12
    model.update(doc)
    expect(case.TabCount == 1 and "2 screws M2 x 12" in case.Hardware, "formula and M2 screws: " + case.Hardware)
    solid = doc.Base.Shape.Volume
    expect(case.TeardropHoles, "a new case has teardrop holes")
    case.FitClearance = 0.2
    model.update(doc)
    expect(near(case.NutClearance.Value, 0.2), "nut clearance follows the fit clearance")
    solid = doc.Base.Shape.Volume
    case.setExpression("NutClearance", None)
    case.NutClearance = 0.4
    model.update(doc)
    expect(case.isValid() and near(case.FitClearance.Value, 0.2) and abs(doc.Base.Shape.Volume - solid) > 0.1, "and can be set on its own")
    solid = doc.Base.Shape.Volume
    case.TeardropHoles = False
    model.update(doc)
    expect(case.isValid() and doc.Base.Shape.Volume > solid, "round holes remove less")
    lip = doc.Base.Shape.BoundBox.united(doc.Clip.Shape.BoundBox).YLength
    case.LatchStyle = "Flat"
    model.update(doc)
    flat = doc.Base.Shape.BoundBox.united(doc.Clip.Shape.BoundBox).YLength
    expect(case.isValid() and flat < lip - 4, f"flat latch is slimmer: {lip:.1f} -> {flat:.1f}")
    case.Closure = "Separate clips"
    model.update(doc)
    expect(doc.Clip.Label == "Clip" and case.Hardware == "", "back to clips")


def recovery():
    doc = App.newDocument("CaseTest")
    case = model.create(doc, rectangle(doc, 60, 40))
    case.setExpression("SplitHeight", "TotalHeight * 0.5")
    doc.recompute()
    # Bad values are reported and recoverable.
    good = case.SplitHeight.Value
    case.setExpression("SplitHeight", None)
    case.SplitHeight = 0.2
    doc.recompute()
    expect(not case.isValid() and "Split height" in case.getStatusString(), "impossible value: " + case.getStatusString())
    case.SplitHeight = good
    doc.recompute()
    expect(all(o.isValid() for o in doc.Objects), "recovers after the value is fixed")

    path = os.path.join(tempfile.mkdtemp(), "case.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case = doc.SnapFitCase
    case.FitClearance = 0.2
    doc.recompute()
    expect(all(o.isValid() for o in doc.Objects) and near(doc.Lid.Shape.BoundBox.XLength, 60 + 2 * (2 + 0.2 + 1.2)), "reopens and recomputes")



def sources():
    d2 = App.newDocument("Sources")
    box = d2.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = 60, 40, 10
    box.Placement = App.Placement(V(10, 0, 0), App.Rotation(V(0, 0, 1), 30))
    d2.recompute()
    c2 = model.create(d2, box, ["Face6"])
    d2.recompute()
    expect(c2.isValid() and near(d2.Base.getGlobalPlacement().Base.z, 10), "face of a solid")
    plate = d2.addObject("Part::Feature", "Plate")
    plate.Shape = Part.Face([Part.Wire(Part.makeCircle(30)), Part.Wire(Part.makeCircle(5))])
    c3 = model.create(d2, plate)
    d2.recompute()
    expect(c3.isValid() and "Holes" in c3.Notes, "holes ignored with a note")
    solid = model.create(d2, box)
    d2.recompute()
    expect(not solid.isValid() and "single flat face" in solid.getStatusString(), "whole solid refused")


def batteries():
    doc = App.newDocument("BatteryTest")
    case = battery_case.create(doc)
    model.update(doc)
    asm = doc.BatteryAssembly
    expect(all(o.isValid() for o in doc.Objects), "everything recomputes cleanly")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    bodies = [doc.getObject(n) for n in ("Base", "Lid", "Gasket", "Clip")]
    expect(all(q.TypeId == "PartDesign::Body" and q in asm.Group for q in bodies), "bodies in assembly")
    expect(case.BatteryType == "AA" and "1 double contact" in case.Contacts, f"starts with two AA: {case.Contacts}")
    expect(near(case.BatterySpacing.Value, 15.8) and near(case.SpringFitted.Value, 4.75), "formulas")
    sizes = {n: getattr(case, n).Value for n in ("ContactWidth", "ContactHeight", "DoubleContactWidth", "ContactThickness", "DimpleHeight", "SpringDiameter", "SpringLength", "SpringCompressed")}
    expect(list(sizes.values()) == [8, 9, 24, 1, 1.7, 5.2, 8.5, 2.25], f"measured AA contacts: {sizes}")
    expect(doc.Batteries.Shape.BoundBox.ZMin < doc.Base.Shape.BoundBox.ZMin - 2, "tabs stick out below")
    box = doc.Base.Shape.BoundBox.united(doc.Lid.Shape.BoundBox)
    expect(case.Size == f"{box.XLength:.1f} x {box.YLength:.1f} x {box.ZLength:.1f} mm", f"size: {case.Size}")

    case.ContactWidth = 10
    case.BatteryType = "18650"
    doc.recompute()
    usual = battery.contact_defaults(18.6)
    expect(near(case.BatteryLength.Value, 65.5) and near(case.ContactWidth.Value, usual["width"]), "a new type fills in its sizes")
    expect(near(case.BatterySpacing.Value, 19.9) and near(case.DividerHeight.Value, 6.51), "formulas follow the type")
    case.ContactWidth = 13
    case.BatteryLength = 69
    long = doc.Base.Shape.BoundBox.XLength
    doc.recompute()
    expect(near(doc.Base.Shape.BoundBox.XLength, long + 3.5), "sizes can be overridden")
    case.BatteryType = "Custom"
    expect(near(case.BatteryLength.Value, 69) and near(case.ContactWidth.Value, 13), "Custom keeps the sizes")
    case.ScrewDiameter = 2
    expect(near(case.InsertHole.Value, 3.2) and near(case.InsertLength.Value, 4), "screw size fills in the insert")
    case.setExpression("BatteryLength", "60 mm + BatteryCount * 1 mm")
    case.BatteryType = "AAA"
    doc.recompute()
    expect(near(case.BatteryLength.Value, 62), "a formula is not overwritten by the type")
    case.setExpression("BatteryLength", None)
    case.BatteryType = "AA"
    case.BatteryType = "AAA"
    doc.recompute()
    expect(near(case.BatteryLength.Value, 44.5), "the type applies again once the formula is gone")
    expect(near(case.DoubleContactWidth.Value, 21) and near(case.DimpleHeight.Value, 1.6), "measured AAA contacts")

    kinds = {battery.HINGE_LATCH: "Revolute", battery.HINGE_SCREW: "Revolute", battery.HINGE_IN: "Revolute",
             battery.HINGE_OUT: "Revolute",
             battery.HINGE_SPRING: "Revolute"}
    for closure in battery.CLOSURES:
        case.Closure = closure
        model.update(doc)
        found = model._structure(case)
        joint = found[4]["Lid", 0]
        expect(all(o.isValid() for o in doc.Objects) and joint.JointType == kinds.get(closure, "Slider"), f"{closure}: {joint.Label}")
        expect(doc.Clip.Tip.InUse == (closure == battery.HINGE_LATCH), "latch only where needed")
        expect(asm.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "joints agree with the closed lid")
    # Outside size, hinge edges and styles
    for edge, style, closure in (("Left end", "Slots inside", battery.HINGE_SPRING), ("Front", "Hooks outside", battery.HINGE_IN), ("Right end", "Slots inside", battery.HINGE_OUT)):
        case.Closure, case.HingeEdge, case.HingeStyle = closure, edge, style
        case.CaseLength, case.CaseWidth = 110, 70
        case.setExpression("CaseHeight", "BatteryDiameter * 3")
        model.update(doc)
        box = doc.Base.Shape.BoundBox.united(doc.Lid.Shape.BoundBox)
        expect(near(box.XLength, 110) and near(box.YLength, 70) and near(box.ZLength, 31.5) and case.Size == "110.0 x 70.0 x 31.5 mm", f"{edge}: total size {case.Size}")
        expect(asm.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "joints agree with the closed lid")
        opened = model._structure(case)[4]["Lid", 0].Placement2.Rotation.multVec(V(0, 0, 1))
        expect(abs(opened.x if edge == "Front" else opened.y) > 0.999, "hinge along its edge")
    case.HingeEdge, case.HingeStyle = "Back", "Hooks outside"
    case.setExpression("CaseHeight", None)
    case.CaseLength = case.CaseWidth = case.CaseHeight = 0
    case.Connections = "Wire channels"
    model.update(doc)
    expect(case.isValid() and doc.Batteries.Shape.BoundBox.ZMin > -0.01, "wire channels instead of tabs")

    case.Closure = battery.HINGE_LATCH
    case.BatteryType = "D"
    case.LatchCount = 2
    case.LatchScrewLength = 12
    model.update(doc)
    expect(len(copies(doc)) == 1 and copies(doc)[0].Label == "Latch 2", "second latch added")
    case.Frame = App.Placement(V(10, 20, 30), App.Rotation(V(0, 0, 1), 90))
    model.update(doc)
    moved = [doc.Base, doc.Lid, doc.Batteries]
    expect(all(q.getGlobalPlacement().Base.isEqual(V(10, 20, 30), 1e-6) for q in moved), "the case can be placed")
    expect(sum(s.common(doc.Lid.Shape.copy()).Volume + s.common(doc.Base.Shape.copy()).Volume for s in clip_shapes(doc)) < 0.05, "latches sit in place")

    case.BatteryCount = 9
    doc.recompute()
    expect(not case.isValid() and "1 to 6" in case.getStatusString(), "refuses nine batteries")
    case.BatteryCount = 3
    model.update(doc)
    expect(case.isValid(), "and recovers")

    # Undo brings back every size
    doc.UndoMode = 1
    case.ContactWidth = 25
    doc.recompute()
    doc.openTransaction("type")
    case.BatteryType = "AA"
    doc.commitTransaction()
    doc.recompute()
    doc.undo()
    doc.recompute()
    expect(case.BatteryType == "D" and near(case.ContactWidth.Value, 25), "undo restores the previous sizes")
    doc.redo()
    doc.recompute()
    expect(case.BatteryType == "AA" and near(case.ContactWidth.Value, 8), "redo applies them again")

    case.ContactWidth = 12.5
    model.update(doc)
    path = os.path.join(tempfile.mkdtemp(), "battery.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case = doc.BatteryCase
    expect(near(case.ContactWidth.Value, 12.5) and case.BatteryType == "AA", "own sizes survive saving")
    case.BatteryCount = 1
    model.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and "double" not in case.Contacts, "reopens and recomputes")


try:
    for name in os.environ.get("PART", "basics,closures,latches,recovery,sources,batteries").split(","):
        {"basics": basics, "closures": closures, "latches": latches, "recovery": recovery, "sources": sources, "batteries": batteries}[name]()
except Exception:
    failures += 1
    traceback.print_exc()
print("ALL OK" if not failures else f"{failures} FAILED")
sys.stdout.flush()
