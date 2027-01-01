# SPDX-License-Identifier: MIT
"""Document behaviour: recompute, formulas, assembly, save and reload."""

import os
import tempfile

import FreeCAD as App
import Part
import Sketcher
from helpers import board_sketch, expect, plain_case, rectangle, run_parts, started

from freecad.snapfitcase import (
    arrange, closures, component_holder, faces, joints, library, openings, preferences, presets, printing, rain_cover, sketch_case, supports, wall_features,
)
from freecad.snapfitcase.geometry.closures import kinds
from freecad.snapfitcase.geometry.contents import batteries, boards
from freecad.snapfitcase.geometry.on_walls import component, site
from freecad.snapfitcase.parameters import has_formula

V = App.Vector


def near(a, b, tol=1e-4):
    return abs(a - b) < tol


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
    case = plain_case(doc, sk)
    doc.recompute()
    asm = doc.CaseAssembly
    base, lid, gasket, clip = (doc.getObject(n) for n in ("Base", "Lid", "Gasket", "Clip"))
    expect(all(o.isValid() for o in doc.Objects), "everything recomputes cleanly")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    expect(near(base.Shape.BoundBox.XLength, 64), "base is outline plus walls")
    expect(near(base.Shape.BoundBox.ZMin, -1.2) and near(base.Shape.BoundBox.ZMax, 15 + 1.2), "base heights, with the lip")
    expect(all(b.TypeId == "PartDesign::Body" and b in asm.Group for b in (base, lid, gasket, clip)), "bodies in assembly")

    sk.setDatum("Length", App.Units.Quantity("90 mm"))
    doc.recompute()
    expect(near(base.Shape.BoundBox.XLength, 94), "editing the sketch updates the base")
    expect(near(lid.Shape.BoundBox.XLength, 90 + 2 * (2 + 0.15 + 1.2)), "and the lid")

    case.setExpression("InsideHeight", "Outline.Constraints.Width / 2 + 15 mm")
    case.setExpression("SplitHeight", "InsideHeight * 0.5")
    doc.recompute()
    expect(near(case.InsideHeight.Value, 35) and near(base.Shape.BoundBox.ZMax, 17.5 + 1.2), "formulas drive heights")
    sk.setDatum("Width", App.Units.Quantity("50 mm"))
    doc.recompute()
    expect(near(base.Shape.BoundBox.ZMax, 20 + 1.2), "formulas follow the sketch")
    case.NozzleDiameter = 0.6
    case.LayerHeight = 0.3
    expect(doc.recompute() and near(case.SnapEngagement.Value, 0.6), "default formula: engagement follows nozzle")
    case.NozzleDiameter = 0.4
    case.LayerHeight = 0.2


def clips_and_screws():
    doc = App.newDocument("CaseTest")
    sk = rectangle(doc, 60, 50)
    case = plain_case(doc, sk)
    asm = doc.CaseAssembly
    base, lid, gasket, clip = (doc.getObject(n) for n in ("Base", "Lid", "Gasket", "Clip"))
    case.GasketThickness = 1.6
    case.Closure = "Separate clips"
    arrange.update(doc)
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
    case.InsideHeight = 33
    arrange.update(doc)
    expect(lid.Placement.isSame(case.Frame, 1e-6), "a change closes the case")
    moving = [j for j in doc.Joints.Group if getattr(j, "CasePart", "") == "Clip"]
    expect(len(moving) == case.TabCount and all(j.JointType == "Slider" and j.Reference1[0] == base for j in moving), "every clip slides on the base")
    case.Closure = "Snap tabs"
    arrange.update(doc)
    expect(not copies(doc) and len(doc.Joints.Group) == 6, "clips and their joints are removed")
    case.Closure = "Screws"
    arrange.update(doc)
    shown = case.Proxy.shown(case)
    expect(case.isValid() and case.TabCount == 4 and case.Hardware.startswith("4 screws M2 x 6 mm") and "4 heat-set inserts M2 x 2" in case.Hardware, case.Hardware)
    expect(shown["Lid screws"] and shown["LidInsertHole"] and not shown["TabWidth"] and not shown["NutClearance"], "settings in use are shown")
    expect(joints.structure(case).joints["Lid", 0].JointType == "Slider" and not doc.Clip.Tip.InUse, "the lid lifts off")
    case.LidScrewInto, case.LidScrewDiameter, case.LidScrewLength, case.FastenerCount = "Nuts", 3, 12, 6
    arrange.update(doc)
    expect(case.isValid() and "6 screws M3 x 12" in case.Hardware and "6 nuts" in case.Hardware and case.Proxy.shown(case)["NutClearance"], case.Hardware)
    own = next(o for o in doc.Base.Group if "Part" in o.PropertiesList)  # the hole that was cut later has other names
    posts = {n.split("_")[0] for n in own.Shape.ElementMap if n.startswith("Screw")}
    expect(posts == {f"Screw{k}" for k in range(1, 7)}, "faces of the posts have names")
    case.LidScrewLength = 60
    arrange.update(doc)
    expect(not case.isValid() and "at most" in case.getStatusString(), f"too long: {case.getStatusString()}")


def latches():
    doc = App.newDocument("CaseTest")
    sk = rectangle(doc, 90, 50)
    case = plain_case(doc, sk)
    case.Closure = kinds.LATCHES
    case.FastenerCount = 2
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and case.TabCount == 2, "hooks and latches build")
    expect("4 screws M2 x 12" in case.Hardware, "hardware: " + case.Hardware)
    expect(doc.Clip.Label == "Latch" and [o.Label for o in copies(doc)] == ["Latch 2"], "bodies are renamed")
    parts = clip_shapes(doc)
    expect(len(parts) == 2 and all(s.common(doc.Base.Shape).Volume + s.common(doc.Lid.Shape).Volume < 0.02 for s in parts), "latches sit in place")
    front = min(s.BoundBox.YMin for s in parts)
    expect(front < -8 and doc.Base.Shape.BoundBox.YMax < 60, "latches in front, hooks at the back")
    moving = {(j.CasePart, j.CaseIndex): j for j in doc.Joints.Group if getattr(j, "CasePart", "") in ("Lid", "Clip")}
    expect(all(j.JointType == "Revolute" for j in moving.values()) and moving["Clip", 1].Reference1[0] == doc.Lid, "the lid is hinged and carries the latches")
    opened = turned(case.LidMotion, 60)
    for o in [doc.Lid, doc.Clip] + copies(doc):
        o.Placement = opened.multiply(o.Placement)
    code = doc.CaseAssembly.solve()
    expect(code == 0 and doc.Lid.Placement.isSame(opened, 1e-5), "the solver accepts the open lid")
    expect(sum(s.common(doc.Base.Shape).Volume for s in [doc.Lid.Shape] + clip_shapes(doc)) < 0.02, "the open lid and latches are clear of the base")
    case.HingeSide = 1
    arrange.update(doc)
    expect(doc.Clip.Shape.BoundBox.YMax > 55, "hinge side 1 swaps them")
    case.setExpression("FastenerCount", "InsideHeight > 20 mm ? 1 : 2")
    case.ScrewDiameter, case.ScrewLength = 3, 16
    arrange.update(doc)
    expect(case.TabCount == 1 and "2 screws M3 x 16" in case.Hardware, "formula and M3 screws: " + case.Hardware)
    case.ScrewDiameter, case.ScrewLength, case.HingeStyle = 2, 12, "Screws"
    arrange.update(doc)
    expect("4 screws M2 x 12 mm and 4 nuts" in case.Hardware and case.LidAngle.Value > 150, f"hinge on screws: {case.Hardware}, {case.LidAngle}")
    opened = turned(case.LidMotion, 120)
    lid = doc.Lid.Shape.copy()
    lid.Placement = opened.multiply(lid.Placement)
    expect(lid.common(doc.Base.Shape).Volume < 0.02, "it opens wide")
    case.Closure = "Hinge and spring catch"
    arrange.update(doc)
    shown = case.Proxy.shown(case)
    expect("2 screws M2" in case.Hardware and shown["ScrewDiameter"] and not shown["LatchStyle"], f"with a spring catch: {case.Hardware}")
    case.Closure, case.HingeStyle = kinds.LATCHES, "Hooks"
    arrange.update(doc)
    solid = doc.Base.Shape.Volume
    expect(case.TeardropHoles, "a new case has teardrop holes")
    case.FitClearance = 0.2
    arrange.update(doc)
    expect(near(case.NutClearance.Value, 0.2), "nut clearance follows the fit clearance")
    solid = doc.Base.Shape.Volume
    case.setExpression("NutClearance", None)
    case.NutClearance = 0.4
    arrange.update(doc)
    expect(case.isValid() and near(case.FitClearance.Value, 0.2) and abs(doc.Base.Shape.Volume - solid) > 0.1, "and can be set on its own")
    solid = doc.Base.Shape.Volume
    case.TeardropHoles = False
    arrange.update(doc)
    expect(case.isValid() and doc.Base.Shape.Volume > solid, "round holes remove less")
    expect(case.LatchStyle == "Flat", "flat latches unless asked for")
    flat = doc.Base.Shape.BoundBox.united(doc.Clip.Shape.BoundBox).YLength
    case.LatchStyle = "Pull lip"
    arrange.update(doc)
    lip = doc.Base.Shape.BoundBox.united(doc.Clip.Shape.BoundBox).YLength
    expect(case.isValid() and flat < lip - 4, f"flat latch is slimmer: {lip:.1f} -> {flat:.1f}")
    carrier = lambda: joints.structure(case).joints["Clip", 0].Reference1[0]
    case.LatchStyle, case.FlipLatches = "Flat", True
    arrange.update(doc)
    expect(case.isValid() and carrier() == doc.Base, "turned over, latches are on the base")
    case.LatchStyle, case.FlipLatches = "Draw latch", False
    arrange.update(doc)
    printed = doc.LatchPrint.Shape
    expect(all(o.isValid() for o in doc.Objects) and carrier() == doc.Base and "1 screw M2 x 12 mm" in case.Hardware, f"a draw latch: {case.Hardware} {case.Notes}")
    expect(len(doc.Clip.Shape.Solids) == 2 and len(printed.Solids) == 2 and printed.BoundBox.ZLength < 12 < doc.Clip.Shape.BoundBox.ZLength, "closed, and as it is printed")
    expect("to print" in case.Proxy.summary(case), "the panel says what to print")
    at = [doc.Clip.Placement, doc.Lid.Placement]
    expect(doc.CaseAssembly.solve() == 0 and at[0].isSame(doc.Clip.Placement, 1e-5) and at[1].isSame(doc.Lid.Placement, 1e-5), "the solver accepts it")
    case.FlipLatches, case.InsideHeight = True, 46
    arrange.update(doc)
    expect(case.isValid() and carrier() == doc.Lid, f"turned over, the lever is on the lid {case.Notes} {case.getStatusString()}")
    case.Closure = "Separate clips"
    arrange.update(doc)
    expect(doc.Clip.Label == "Clip" and case.Hardware == "" and not doc.LatchPrint.Shape.Solids, "back to clips")


def panel_keys():
    """What is shown or enabled is named after a parameter or a group, as a wrong name would only fail in the panel."""
    doc = App.newDocument("Keys")
    board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, doc.Outline)
    arrange.update(doc)
    window = openings.create(drawn(doc.Base, "Right", [(25, 12, 9, 4)]))
    doc.recompute()
    for obj in (case, window):
        names = {*obj.PropertiesList, *(obj.getGroupOfProperty(name) for name in obj.PropertiesList)}
        for closure in kinds.CLOSURES if obj is case else [None]:
            if closure:
                obj.Closure = closure  # without a recompute
            wrong = [name for name in (*obj.Proxy.shown(obj), *obj.Proxy.enabled(obj)) if name not in names]
            expect(not wrong, f"names of what is shown for {closure or 'openings'}: {wrong}")


def notes():
    """Warnings are apart from each other, and some can be turned off."""
    from freecad.snapfitcase import preferences
    from freecad.snapfitcase.geometry.basics.notes import KINDS, TILT

    doc = App.newDocument("Notes")
    sk = board_sketch(doc, 70, 50)
    sk.delGeometries([i for i, g in enumerate(sk.Geometry) if isinstance(g, Part.Circle)][:2])
    doc.recompute()
    case = plain_case(doc, sk)
    case.SplitHeight = 3
    arrange.update(doc)
    both = case.Notes.splitlines()
    expect(case.isValid() and len(both) == 2 and "may tilt" in both[0] and "reaches up to the board" in both[1], f"two warnings: {both}")
    split = float(both[1].split("mm; ")[1].split(" mm")[0])
    expect(near(max(case.SplitHeight.Value, split), split) and doc.Lid.Shape.BoundBox.ZMin < split + 0.01, "the case is split near the board")
    expect(doc.Tray.Shape.BoundBox.ZMin > split + 3 and doc.Tray.Shape.common(doc.Base.Shape).Volume < 0.02, "below the tray")
    try:
        preferences.silence(TILT, True)
        case.touch()
        arrange.update(doc)
        expect(case.Notes.splitlines() == both[1:], f"one is turned off: {case.Notes}")
    finally:
        for kind in KINDS:
            preferences.silence(kind, False)
    case.touch()
    arrange.update(doc)
    expect(case.Notes.splitlines() == both, "and on again")
    case.Closure, case.LatchStyle = kinds.LATCHES, "Draw latch"
    arrange.update(doc)
    limits = [text for text in case.Notes.splitlines() if "Split height" in text]
    expect(case.isValid() and len(limits) == 1 and "least for a draw latch" in limits[0], f"only the limit that counts: {limits}")


def springs():
    """The hinge with spring catches, and both hinge styles."""
    doc = App.newDocument("SpringTest")
    sk = rectangle(doc, 80, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    for closure, style, angle in ((kinds.SPRINGS, "Hooks", 110), (kinds.SPRINGS, "Slots", 90), (kinds.LATCHES, "Slots", 90)):
        case.Closure, case.HingeStyle = closure, style
        arrange.update(doc)
        joint = joints.structure(case).joints["Lid", 0]
        expect(all(o.isValid() for o in doc.Objects) and joint.JointType == "Revolute" and case.LidAngle.Value == angle, f"{closure}, {style}")
        expect(doc.Clip.Tip.InUse == (closure == kinds.LATCHES) and doc.Lid.Tip.InUse, "latch only where needed")
        expect(doc.CaseAssembly.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "joints agree with the closed lid")
    case.Closure, case.FastenerCount = kinds.SPRINGS, 2
    arrange.update(doc)
    expect(case.TabCount == 2 and not copies(doc), "two spring catches, no copies")
    case.SplitHeight = 5
    doc.recompute()
    expect(case.isValid() and "Split height cannot be 5 mm" in case.Notes, f"a base that is too low becomes higher: {case.Notes}")
    least = float(case.Notes.split("Split height cannot be 5 mm; ")[1].split(" mm")[0])
    case.SplitHeight = least
    doc.recompute()
    expect(case.isValid() and "Split height" not in case.Notes, f"and the height it gives needs no note: {least}")
    # With any closure, a very low case becomes as high as it has to be
    case.InsideHeight, case.SplitHeight = 8, 5
    low_enough = kinds.SNAP, kinds.SCREWS, kinds.HINGE_SCREWS, kinds.INSIDE_SNAP, kinds.OUTSIDE_SNAP, *kinds.SLIDING, kinds.COVER, kinds.OPEN
    for closure in (c for c in kinds.CLOSURES if c != kinds.CURVED):
        for style in ("Hooks", "Slots", "Screws") if closure in kinds.HINGED else ("Hooks",):
            case.Closure, case.HingeStyle = closure, style
            arrange.update(doc)
            expect(all(o.isValid() for o in doc.Objects) and ("to make room for" in case.Notes or "is the least for" in case.Notes or closure in low_enough), f"low, {closure}, {style}: {case.getStatusString()} {case.Notes}")


def shared_closures():
    """Those that a case from a sketch has in common with a battery case, and which of them an outline allows."""
    doc = App.newDocument("SharedTest")
    case = plain_case(doc, rectangle(doc, 80, 50))
    arrange.update(doc)
    expect(not case.Unsuitable, f"a rectangle suits everything: {case.Unsuitable}")
    lid = lambda: joints.structure(case).joints["Lid", 0]
    known = set(name.split(";")[0] for name in doc.Base.Shape.ElementMap)
    for closure in (c for c in kinds.CLOSURES if c != kinds.CURVED):  # that is only around batteries
        case.Closure = closure
        arrange.update(doc)
        hinged = closure in kinds.HINGED
        ok = all(o.isValid() for o in doc.Objects) and (lid().JointType == "Revolute") == hinged
        expect(ok and doc.Lid.Tip.InUse == (closure != kinds.OPEN), f"{closure}: {case.Proxy.summary(case)} {case.getStatusString()}")
        expect(doc.CaseAssembly.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "  joints agree with the closed lid")
        names = set(name.split(";")[0] for name in doc.Base.Shape.ElementMap)
        expect({"Bottom", "Floor", "Rim", "Inner_g1", "Outer_g1"} <= names, f"  faces keep their names {known - names if len(known - names) < 9 else ''}")
        missing = {"Top", "Ceiling", "Outer_g1"} - set(name.split(";")[0] for name in doc.Lid.Shape.ElementMap)
        expect(closure == kinds.OPEN or not missing, f"  also on the lid {missing or ''}")
        if closure in kinds.SCREWED:
            expect("screw" in case.Hardware and case.Proxy.shown(case)[closures.LID_SCREWS], "  with screws")
    case.Closure, case.HingeStyle = kinds.INSIDE_SPRING, kinds.SLOTS_INSIDE
    arrange.update(doc)
    behind = lambda part: part.Shape.BoundBox.YMax
    expect(case.isValid() and case.FlushBack and near(behind(doc.Lid), behind(doc.Base)), "with slots inside the lid is flush with the base")
    thick = behind(doc.Base)
    case.CurvedTabs = case.OpenSlots = True
    arrange.update(doc)
    expect(case.isValid() and behind(doc.Base) < thick - 0.7, "slots through the wall make it thinner")
    case.CurvedTabs = case.OpenSlots = False
    case.FlushBack = False
    arrange.update(doc)
    expect(case.isValid() and behind(doc.Lid) < behind(doc.Base) - 1, "unless that is turned off")
    case.HingeStyle = "Hooks"
    case.Closure, case.BareSide = kinds.COVER, kinds.SIDE
    case.GasketThickness = 1.6
    arrange.update(doc)
    expect(case.isValid() and not doc.Gasket.Tip.InUse and "gasket" in case.Notes, f"a drawer has no gasket: {case.Notes}")
    way = case.LidMotion.Rotation.multVec(V(0, 0, 1))
    case.ExitSide = 1
    arrange.update(doc)
    expect(case.isValid() and abs(way.dot(case.LidMotion.Rotation.multVec(V(0, 0, 1)))) < 1.1 and not way.isEqual(case.LidMotion.Rotation.multVec(V(0, 0, 1)), 1e-3), "and comes out on another side")
    case.BareSide = kinds.BOTTOM
    arrange.update(doc)
    expect(case.isValid() and doc.Gasket.Tip.InUse, "a cover that lifts off has one")
    case.GasketThickness, case.InsideHeight, case.SplitHeight = 0, 8, 5
    for closure in (*kinds.SLIDING, kinds.COVER, kinds.INSIDE_SPRING, kinds.OUTSIDE_SNAP, kinds.HINGE_SCREWS):
        case.Closure = closure
        arrange.update(doc)
        expect(all(o.isValid() for o in doc.Objects), f"low, {closure}: {case.getStatusString()} {case.Notes}")
        expect(closure not in (*kinds.SLIDING, kinds.COVER) or "Split" not in case.Notes, "  no word of a split height that it does not have")
    # An outline without straight sides
    circle = doc.addObject("Sketcher::SketchObject", "Circle")
    circle.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 25))
    case.Outline, case.InsideHeight, case.SplitHeight = (circle, [""]), 30, 15
    arrange.update(doc)
    expect(set(kinds.IN_WALLS) <= set(case.Unsuitable) and not {kinds.COVER, kinds.OPEN, kinds.SNAP} & set(case.Unsuitable), f"a circle does not: {case.Unsuitable}")
    case.Closure = kinds.INSIDE_SNAP
    arrange.update(doc)
    expect(not case.isValid() and "straight" in case.getStatusString(), f"and says why: {case.getStatusString()}")


def named(shape, name):
    """The face that carries this name."""
    found = [e for n, e in shape.ElementMap.items() if n.split(";")[0] == name and e.startswith("Face")]
    return found[0] if found else None


def build_on(body, name, size=1.0):
    """A sketch on the named face, with a small pad."""
    tip = body.Tip
    doc = body.Document
    first = next(o for o in body.Group if "Part" in o.PropertiesList)
    sk = body.newObject("Sketcher::SketchObject", name + "Sketch")
    sk.AttachmentSupport = [(first, named(first.Shape, name))]
    sk.MapMode = "FlatFace"
    doc.recompute()
    spot = sk.Placement.inverse().multVec(first.Shape.getElement(named(first.Shape, name)).CenterOfMass)
    sk.addGeometry(Part.Circle(V(spot.x, spot.y, 0), V(0, 0, 1), size))
    pad = body.newObject("PartDesign::Pad", name + "Pad")
    pad.Profile, pad.Length = sk, 2
    body.Tip = pad
    doc.recompute()
    expect(tip != pad and pad.isValid(), f"a pad on {name}")
    sk.Label = f"On {name}#{doc.Name}{len(doc.Objects)}"
    return first, sk, pad


def follow_names(doc, case, built, changes):
    for key, value in changes:
        setattr(case, key, value)
        arrange.update(doc)
        lost = []
        for first, sk, pad in built:
            name = sk.Label.split("#")[0].removeprefix("On ")
            face = first.Shape.getElement(sk.AttachmentSupport[0][1][0]) if "?" not in sk.AttachmentSupport[0][1][0] else None
            on = face is not None and named(first.Shape, name) == sk.AttachmentSupport[0][1][0]
            on = on and abs((sk.Placement.Base - face.CenterOfMass).dot(face.normalAt(0, 0))) < 1e-4
            if not (on and sk.isValid() and pad.isValid()):
                lost.append(name)
        expect(case.isValid() and not lost, f"names after {key} = {value} {lost or ''}")


def names():
    """Sketches on faces stay there when the case changes."""

    doc = App.newDocument("Names")
    sk = rectangle(doc, 80, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    lines = [n for n in doc.Base.Shape.ElementMap if n.startswith("Outer_g")]
    expect(len(lines) >= 4, "walls are named after the sketch's lines")
    built = [build_on(doc.Base, n) for n in ("Outer_g1", "Outer_g2", "Bottom", "Inner_g3", "Floor")]
    built += [build_on(doc.Lid, n) for n in ("Top", "Outer_g1", "Ceiling", "Inner_g4")]
    tip = doc.Base.Tip
    low = [(e.Length, i) for i, e in enumerate(doc.Base.Shape.Edges, 1) if abs(e.BoundBox.ZMax + 1.2) < 1e-3 and e.BoundBox.YMax < -1.99]
    edge = f"Edge{max(low)[1]}"
    chamfer = doc.Base.newObject("PartDesign::Chamfer", "Chamfer")
    chamfer.Base, chamfer.Size = (tip, [edge]), 0.4
    doc.Base.Tip = chamfer
    changes = [
        ("GasketThickness", 1.6), ("Closure", kinds.CLIPS), ("Closure", kinds.LATCHES), ("FastenerCount", 2), ("LatchStyle", "Pull lip"),
        ("Closure", kinds.SPRINGS), ("HingeStyle", "Slots"), ("InsideHeight", 45), ("SplitHeight", 25), ("TabSpacing", 25),
        ("SideWallThickness", 3), ("Closure", kinds.SNAP), ("GasketThickness", 0), ("HingeSide", 1),
    ]
    follow_names(doc, case, built, changes)
    sk.setDatum("Length", 95)
    follow_names(doc, case, built, [("TopThickness", 2)])
    expect(chamfer.isValid(), f"a chamfer keeps its edge: {chamfer.getStatusString()}")


def battery_names():
    """The same for a battery case"""
    doc = App.newDocument("BatteryNames")
    case = sketch_case.create_for_batteries(doc)
    arrange.update(doc)
    built = [build_on(doc.Base, n) for n in ("Outer_Front", "Outer_Right", "Bottom", "Outer_Back")]
    built += [build_on(doc.Lid, n) for n in ("Top", "Outer_Left", "Outer_Front")]
    changes = [("BatteryCount", 3), ("GasketThickness", 1.6), ("Connections", "Wire channels")]
    changes += [("Closure", c) for c in kinds.CLOSURES if c not in kinds.LIDLESS]
    changes += [("Closure", kinds.INSIDE_SPRING), ("HingeStyle", "Slots inside"), ("HingeSide", 2), ("CaseLength", 120), ("CaseWidth", 90), ("CaseHeight", 45),
                ("BatteryType", "18650"), ("BatteryCount", 1), ("Closure", kinds.LATCHES), ("NozzleDiameter", 0.6), ("Closure", kinds.SCREWS)]
    follow_names(doc, case, built, changes)
    follow_names(doc, case, built, [("Closure", kinds.COVER), ("BareSide", "Side"), ("ExitSide", 2), ("Closure", kinds.OPEN), ("Closure", kinds.CURVED), ("Closure", kinds.OUTSIDE_SNAP)])
    path = os.path.join(tempfile.mkdtemp(), "names.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    built = [(o.AttachmentSupport[0][0], o, next(q for q in o.InList if q.TypeId == "PartDesign::Pad")) for o in doc.Objects if o.Label.startswith("On ")]
    follow_names(doc, doc.BatteryCase, built, [("BatteryCount", 4), ("GasketThickness", 0)])


def recovery():
    doc = App.newDocument("CaseTest")
    case = plain_case(doc, rectangle(doc, 60, 40))
    case.setExpression("SplitHeight", "InsideHeight * 0.5")
    doc.recompute()
    # Bad values are reported and recoverable.
    good = case.InsideHeight.Value
    case.InsideHeight = 0
    doc.recompute()
    expect(not case.isValid() and "Free height" in case.getStatusString(), "impossible value: " + case.getStatusString())
    case.InsideHeight = good
    doc.recompute()
    expect(all(o.isValid() for o in doc.Objects), "recovers after the value is fixed")

    path = os.path.join(tempfile.mkdtemp(), "case.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case = doc.SketchCase
    case.FitClearance = 0.2
    doc.recompute()
    expect(all(o.isValid() for o in doc.Objects) and near(doc.Lid.Shape.BoundBox.XLength, 60 + 2 * (2 + 0.2 + 1.2)), "reopens and recomputes")


def older_file():
    """From before some properties and choices existed."""
    doc = App.newDocument("Older")
    case = plain_case(doc, rectangle(doc, 60, 40))
    border = rectangle(doc, 90, 70).Name
    case.InsideHeight = 21
    case.setExpression("SplitHeight", "InsideHeight * 0.5")
    case.HingeStyle = case.getEnumerationsOfProperty("HingeStyle")[1]
    arrange.update(doc)
    style, styles = case.HingeStyle, case.getEnumerationsOfProperty("HingeStyle")
    case.HingeStyle = styles[:2]
    case.HingeStyle = style
    missing = ["KeepClear", "FitClearance", "Closure"]
    for name in missing:
        case.removeProperty(name)
    path = os.path.join(tempfile.mkdtemp(), "older.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case = doc.SketchCase
    expect(set(missing) <= set(case.PropertiesList) and near(case.FitClearance.Value, 0.15), "an older file gets the new properties, with their defaults")
    expect(case.HingeStyle == style and case.getEnumerationsOfProperty("HingeStyle") == styles, "and the new choices, but keeps what was chosen")
    expect(near(case.InsideHeight.Value, 21) and "SplitHeight" in dict(case.ExpressionEngine), "and its values and formulas")
    case.Outline = (doc.getObject(border), [""])
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and doc.Base.Shape.BoundBox.XLength > 90, "and takes another outline")


def usual_closure():
    """What a new case has without any choice, whatever its shape."""
    doc = App.newDocument("Usual")
    rounds = [doc.addObject("Sketcher::SketchObject", "Round") for _ in range(2)]
    for sketch, radius in zip(rounds, (35, 8)):
        sketch.addGeometry(Part.Circle(V(0, 0), V(0, 0, 1), radius))
    sketches = rectangle(doc, 80, 60), board_sketch(doc, 70, 50), *rounds
    doc.recompute()
    for sketch in sketches:
        for gasket in (0, 1.6):
            case = sketch_case.create(doc, sketch)
            case.GasketThickness = gasket
            arrange.update(doc)
            ok = case.isValid() and case.Closure == kinds.LATCHES and case.HingeStyle == kinds.SLOTS
            expect(ok and (not case.Notes or sketch in rounds), f"{sketch.Name}, gasket {gasket}: {case.Closure}, {case.HingeStyle}; {case.Hardware} {case.Notes} {case.getStatusString()}")
    case = sketch_case.create_for_batteries(doc)
    arrange.update(doc)
    expect(case.isValid() and case.Closure == kinds.SCREWS, "a battery case keeps its screws")
    case.Closure = kinds.LATCHES
    arrange.update(doc)
    expect(case.isValid() and case.HingeStyle == kinds.SLOTS, f"and can have slots and latches: {case.Notes}")


def sources():
    d2 = App.newDocument("Sources")
    box = d2.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = 60, 40, 10
    box.Placement = App.Placement(V(10, 0, 0), App.Rotation(V(0, 0, 1), 30))
    d2.recompute()
    c2 = plain_case(d2, box, ["Face6"])
    d2.recompute()
    expect(c2.isValid() and near(d2.Base.getGlobalPlacement().Base.z, 10), "face of a solid")
    plate = d2.addObject("Part::Feature", "Plate")
    plate.Shape = Part.Face([Part.Wire(Part.makeCircle(30)), Part.makePolygon([V(0, 0), V(9, 0), V(0, 9), V(0, 0)])])
    c3 = plain_case(d2, plate)
    d2.recompute()
    expect(c3.isValid() and "Holes" in c3.Notes, "holes ignored with a note")
    washer = d2.addObject("Part::Feature", "Washer")
    washer.Shape = Part.Face([Part.Wire(Part.makeCircle(30)), Part.Wire(Part.makeCircle(2, V(20, 0)))])
    c4 = plain_case(d2, washer)
    expect(c4.Board and not c4.Outline and c3.Outline and not c3.Board, "with a round hole it is a board")
    solid = plain_case(d2, box)
    d2.recompute()
    expect(not solid.isValid() and "single flat face" in solid.getStatusString(), "whole solid refused")


def battery_cases():
    doc = App.newDocument("BatteryTest")
    case = sketch_case.create_for_batteries(doc)
    arrange.update(doc)
    asm = doc.BatteryAssembly
    expect(all(o.isValid() for o in doc.Objects), "everything recomputes cleanly")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    bodies = [doc.getObject(n) for n in ("Base", "Lid", "Gasket", "Clip")]
    expect(all(q.TypeId == "PartDesign::Body" and q in asm.Group for q in bodies), "bodies in assembly")
    expect(case.BatteryType == "AA" and "1 double contact" in case.Contacts, f"starts with two AA: {case.Contacts}")
    expect(near(case.BatterySpacing.Value, 15.8) and near(case.SpringFitted.Value, 4.75), "formulas")
    sizes = {n: getattr(case, n).Value for n in ("ContactWidth", "ContactHeight", "DoubleContactWidth", "ContactThickness", "DimpleHeight", "SpringDiameter", "SpringLength", "SpringCompressed")}
    expect(list(sizes.values()) == [10, 9, 24, 1, 1.7, 5.2, 8.5, 2.25], f"measured AA contacts: {sizes}")
    expect(doc.Contents.Shape.BoundBox.ZMin < doc.Base.Shape.BoundBox.ZMin - 2, "tabs stick out below")
    box = doc.Base.Shape.BoundBox.united(doc.Lid.Shape.BoundBox)
    given = [float(v) for v in case.WallsSize.removesuffix(" mm").split(" x ")]
    expect(all(abs(a - b) < 0.051 for a, b in zip(given, (box.XLength, box.YLength, box.ZLength))), f"size: {case.Size}")

    case.ContactWidth = 11
    case.BatteryType = "18650"
    doc.recompute()
    usual = batteries.contact_defaults(18.6, 0.0)
    expect(near(case.BatteryLength.Value, 65.5) and near(case.ContactWidth.Value, usual["width"]), "a new type fills in its sizes")
    expect(near(case.BatterySpacing.Value, 19.9) and near(case.DividerHeight.Value, 6.51), "formulas follow the type")
    case.ContactWidth = 13
    case.BatteryLength = 69
    long = doc.Base.Shape.BoundBox.XLength
    doc.recompute()
    expect(near(doc.Base.Shape.BoundBox.XLength, long + 3.5), "sizes can be overridden")
    case.BatteryType = "Custom"
    expect(near(case.BatteryLength.Value, 69) and near(case.ContactWidth.Value, 13), "Custom keeps the sizes")
    case.setExpression("BatteryLength", "60 mm + BatteryCount * 1 mm")
    case.BatteryType = "AAA"
    doc.recompute()
    expect(near(case.BatteryLength.Value, 62), "a formula is not overwritten by the type")
    case.setExpression("BatteryLength", None)
    case.BatteryType = "AA"
    case.BatteryType = "AAA"
    doc.recompute()
    expect(near(case.BatteryLength.Value, 44.5), "the type applies again once the formula is gone")
    expect(near(case.ContactWidth.Value, 8) and near(case.DoubleContactWidth.Value, 21) and near(case.DimpleHeight.Value, 1.6), "measured AAA contacts")

    for closure in kinds.CLOSURES:
        case.Closure = closure
        arrange.update(doc)
        found = joints.structure(case)
        joint = found.joints["Lid", 0]
        expect(all(o.isValid() for o in doc.Objects) and joint.JointType == ("Revolute" if closure in kinds.HINGED else "Slider"), f"{closure}: {joint.Label}")
        expect(doc.Clip.Tip.InUse == (closure in (kinds.LATCHES, kinds.CLIPS)), "latches and clips only where needed")
        expect(doc.Lid.Tip.InUse == (closure not in kinds.LIDLESS), "lid only where needed")
        expect(asm.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "joints agree with the closed lid")
    case.Closure = kinds.COVER
    for side, exit_side, along in (("Side", 0, "x"), ("Side", 2, "y"), ("Bottom", 0, "z")):
        case.BareSide, case.ExitSide = side, exit_side
        arrange.update(doc)
        joint = joints.structure(case).joints["Lid", 0]
        off = joint.Placement2.Rotation.multVec(V(0, 0, 1))
        expect(case.isValid() and joint.JointType == "Slider" and abs(abs(getattr(off, along)) - 1) < 1e-6 and ("solder tabs" in case.Notes) == (side != "Bottom"), f"cover open at the {side.lower()} {exit_side}: {off}")
        expect(asm.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "joints agree with the closed cover")
    case.GasketThickness = 1.6
    for closure, used in ((kinds.CURVED, False), (kinds.SLIDE_SNAP, False), (kinds.SCREWS, True)):
        case.Closure = closure
        arrange.update(doc)
        expect(case.isValid() and doc.Gasket.Tip.InUse == used, f"{closure}: gasket {'used' if used else 'not used'}")
    case.GasketThickness = 0
    # Outside size, hinge edges and styles
    for side, style, closure in ((2, "Slots inside", kinds.INSIDE_SPRING), (1, "Hooks", kinds.INSIDE_SNAP), (3, "Slots inside", kinds.OUTSIDE_SNAP)):
        case.Closure, case.HingeSide, case.HingeStyle = closure, side, style
        case.CaseLength, case.CaseWidth = 110, 70
        case.setExpression("CaseHeight", "BatteryDiameter * 3")
        arrange.update(doc)
        box = doc.Lid.Shape.BoundBox if style == "Hooks" else doc.Base.Shape.BoundBox
        high = doc.Base.Shape.BoundBox.united(doc.Lid.Shape.BoundBox).ZLength
        expect(near(high, 31.5) and case.WallsSize == "110.0 x 70.0 x 31.5 mm", f"side {side}: total size {case.WallsSize}")
        expect(box.XLength > 109.9 - 5 and box.YLength > 69.9 - 5, f"  {box.XLength:.1f} x {box.YLength:.1f}")
        expect(asm.solve() == 0 and doc.Lid.Placement.isIdentity(1e-6), "joints agree with the closed lid")
        opened = joints.structure(case).joints["Lid", 0].Placement2.Rotation.multVec(V(0, 0, 1))
        expect(abs(opened.x if side == 1 else opened.y) > 0.999, f"hinge along its side: {opened}")
    case.HingeSide, case.HingeStyle = 0, "Hooks"
    case.setExpression("CaseHeight", None)
    case.CaseLength = case.CaseWidth = case.CaseHeight = 0
    case.Connections = "Wire channels"
    arrange.update(doc)
    expect(case.isValid() and doc.Contents.Shape.BoundBox.ZMin > -0.01, "wire channels instead of tabs")
    case.Connections = "No contact wiring"
    arrange.update(doc)
    floor = [w for q in doc.Base.Shape.Solids for w in q.slice(V(0, 0, 1), -0.6)]
    expect(case.isValid() and doc.Contents.Shape.BoundBox.ZMin > -0.01 and len(floor) == 1, "no contact wiring: no holes")

    case.Closure = kinds.LATCHES
    case.BatteryType = "D"
    case.FastenerCount = 2
    case.ScrewLength = 12
    arrange.update(doc)
    expect(len(copies(doc)) == 1 and copies(doc)[0].Label == "Latch 2", "second latch added")
    case.Frame = App.Placement(V(10, 20, 30), App.Rotation(V(0, 0, 1), 90))
    arrange.update(doc)
    moved = [doc.Base, doc.Lid, doc.Contents]
    expect(all(q.getGlobalPlacement().Base.isEqual(V(10, 20, 30), 1e-6) for q in moved), "the case can be placed")
    expect(sum(s.common(doc.Lid.Shape.copy()).Volume + s.common(doc.Base.Shape.copy()).Volume for s in clip_shapes(doc)) < 0.05, "latches sit in place")

    case.BatteryCount = 9
    doc.recompute()
    expect(case.isValid() and case.BatteryCount == 6, f"at most six batteries: {case.BatteryCount}")
    case.BatteryCount = 3
    arrange.update(doc)
    expect(case.isValid(), "and back to three")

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
    expect(case.BatteryType == "AA" and near(case.ContactWidth.Value, 10), "redo applies them again")

    case.ContactWidth = 12.5
    arrange.update(doc)
    path = os.path.join(tempfile.mkdtemp(), "battery.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case = doc.BatteryCase
    expect(near(case.ContactWidth.Value, 12.5) and case.BatteryType == "AA", "own sizes survive saving")
    case.BatteryCount = 1
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and "double" not in case.Contacts, "reopens and recomputes")


def battery_sketches():
    """An outline or a board that is added to a battery case later"""
    doc = App.newDocument("BatterySketches")
    case = sketch_case.create_for_batteries(doc)
    case.Closure = kinds.SNAP
    outline = rectangle(doc, 100, 70)
    arrange.update(doc)
    small = case.WallsSize
    case.Outline = outline, [""]
    arrange.update(doc)
    expect(case.isValid() and case.Layout == boards.LYING and case.WallsSize == "104.0 x 74.0 x " + small.split(" x ")[2], f"follows the outline: {small}, {case.WallsSize} {case.getStatusString()}")
    case.Outline = None
    arrange.update(doc)
    expect(case.isValid() and case.WallsSize == small, f"and back: {case.WallsSize}")
    case.Board = board_sketch(doc, 70, 50), [""]
    arrange.update(doc)
    expect(case.isValid() and case.Layout == boards.STACKED and doc.Tray.Tip.InUse, f"with a board, in a tray: {case.Size} {case.getStatusString()}")
    case.Layout = boards.LYING
    arrange.update(doc)
    expect(not case.isValid() and "another layout" in case.getStatusString(), case.getStatusString())
    case.Board = None
    case.Closure = kinds.CURVED
    arrange.update(doc)
    expect(case.isValid() and all(o.isValid() for o in doc.Objects), f"without it again, curved sides {case.Size}")


def line(sketch, name):
    """(sub-element, start and end in the body's frame) of a named line"""
    i = sketch.LineNames.index(name)
    q = sketch.Geometry[i]
    return f"Edge{i + 1}", sketch.Placement.multVec(q.StartPoint), sketch.Placement.multVec(q.EndPoint)


def port(body, face, side, low):
    """A pocket 5 mm from one named line and 4 mm from another, sketched on the plane of a face."""
    doc = body.Document
    plane, outline = doc.getObject(face + "Plane"), doc.getObject(face + "Outline")
    sk = body.newObject("Sketcher::SketchObject", face + "Port")
    sk.AttachmentSupport, sk.MapMode = [(plane, "")], "FlatFace"
    doc.recompute()
    for name in (side, low):
        sk.addExternal(outline.Name, line(outline, name)[0])
    at = [sk.Placement.inverse().multVec(line(outline, n)[1]) for n in (side, low)]
    sk.addGeometry(Part.Circle(V(at[0].x, at[1].y, 0) + V(-5 if at[0].x > 0 else 5, 4, 0), V(0, 0, 1), 1.0))
    # Point on object distances to the two lines
    sk.addConstraint(Sketcher.Constraint("Distance", 0, 3, -3, 5.0))
    sk.addConstraint(Sketcher.Constraint("Distance", 0, 3, -4, 4.0))
    sk.addConstraint(Sketcher.Constraint("Radius", 0, 1.0))
    pocket = body.newObject("PartDesign::Pocket", face + "Hole")
    pocket.Profile, pocket.Length = sk, 1.0
    body.Tip = pocket
    doc.recompute()
    expect(pocket.isValid() and pocket.Shape.Volume < pocket.BaseFeature.Shape.Volume - 2.5, f"a pocket on the {face} plane")
    return face, side, low


def board_cases():
    doc = App.newDocument("Board")
    sk = board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    parts = [doc.getObject(n) for n in ("Base", "Lid", "Tray", "Spacers", "Contents")]
    expect(all(o.isValid() for o in doc.Objects), "everything recomputes cleanly")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    expect("4 screws M2.5 x 16" in case.Hardware and not case.Notes and case.TrayAt.startswith("0 degrees"), f"{case.Hardware}; {case.TrayAt}")
    base, lid, tray = parts[:3]
    contents = doc.Contents
    clash = max(a.Shape.common(b.Shape).Volume for a, b in ((base, tray), (lid, tray), (base, contents), (lid, contents), (tray, contents), (base, lid)))
    expect(clash < 0.02, f"parts sit in place in the assembly ({clash:.3f})")
    expect(near(contents.Shape.Solids[0].BoundBox.ZMin, 0), "the sketch is on the board's lower side")
    expect(doc.CaseAssembly.solve() == 0 and tray.Placement.isSame(case.Frame, 1e-6) and lid.Placement.isSame(case.Frame, 1e-6), "joints agree")

    # Planes and outlines
    for face in faces.PLACES:
        plane, outline = doc.getObject(face + "Plane"), doc.getObject(face + "Outline")
        body = doc.getObject(faces.PLACES[face])
        q = named(body.Tip.Shape, {"Bottom": "Bottom", "Top": "Top"}.get(face, "Outer_" + face))
        q = body.Tip.Shape.getElement(q)
        n = plane.Placement.Rotation.multVec(V(0, 0, 1))
        expect(plane in body.Group and abs(n.dot(q.CenterOfMass - plane.Placement.Base)) < 1e-6 and n.dot(q.normalAt(0, 0)) > 0.999, f"{face} plane is on its face")
        expect(outline.Placement.isSame(plane.Placement, 1e-9) and len(outline.LineNames) == len(outline.Geometry) == len(outline.Shape.Edges), f"{face} outline has {len(outline.LineNames)} named lines")
    built = [port(base, "Right", "OuterBack", "BoardLower"), port(base, "Bottom", "OuterLeft", "OuterBack"), port(base, "Front", "InnerLeft", "OuterBottom"), port(lid, "Top", "TrayLeft", "TrayFront")]
    marks = [build_on(tray, n) for n in ("Bottom", "OuterLeft")] + [build_on(base, "Floor"), build_on(lid, "Ceiling")]

    def follow(case, changes):
        doc = case.Document
        for key, value in changes:
            if key in case.PropertiesList:
                setattr(case, key, value)
            else:
                doc.Outline.setDatum(key, value)
            arrange.update(doc)
            lost = [o.Name for o in doc.Objects if not o.isValid()]
            for face, side, low in built:
                port_sk, outline = doc.getObject(face + "Port"), doc.getObject(face + "Outline")
                spot = port_sk.Placement.multVec(port_sk.Geometry[0].Center)
                for name, gap in ((side, 5), (low, 4)):
                    a, b = line(outline, name)[1:]
                    away = (spot - a).cross((b - a).normalize()).Length
                    if abs(away - gap) > 1e-5 or not port_sk.Placement.isSame(doc.getObject(face + "Plane").Placement, 1e-7):
                        lost.append(f"{face}:{name} {away:.2f}")
            for first, sk, pad in marks:
                name = sk.Label.split("#")[0].removeprefix("On ")
                # Batteries at the edge of the tray have one face with it, which FreeCAD lists by its first name
                face = named(first.Shape, name) or named(first.Shape, name.replace("Outer", "Edge"))
                if face != sk.AttachmentSupport[0][1][0]:
                    lost.append("face " + name)
            expect(not lost, f"sketches after {key} = {value} {lost or ''}")

    follow(case, [("BoardToBottom", 12), ("SideWallThickness", 3), ("GasketThickness", 1.6), ("Closure", kinds.SPRINGS), ("Closure", kinds.LATCHES), ("Closure", kinds.CLIPS), ("HingeStyle", "Slots"),
                  ("Closure", kinds.SPRINGS), ("BatteryCount", 3), ("FastenWith", "Nuts"), ("Length", 90), ("CaseWidth", 80), ("BatteryType", "AAA"), ("Reversed", True), ("Reversed", False)])

    # Holes that come and go leave the other lines alone.
    sk.addGeometry(Part.Circle(V(45, 25, 0), V(0, 0, 1), 1.6))
    follow(case, [("BoardToTray", 15)])
    expect(len([n for n in doc.BottomOutline.LineNames if n.startswith("Hole")]) == 5 and "5 " in case.Hardware, "a fifth hole")
    sk.delGeometry(8)
    follow(case, [("BoardToTray", 13)])
    expect(len([n for n in doc.BottomOutline.LineNames if n.startswith("Hole")]) == 4, "and one less")

    # Manual placing
    follow(case, [("TrayPlacing", "Manual"), ("TrayRotation", "180"), ("TrayY", -4.0)])
    expect(case.TrayAt == "180 degrees, X 0.00 mm, Y -4.00 mm", f"tray by hand: {case.TrayAt}")
    follow(case, [("TrayY", 500.0)])
    expect("limited" in case.Notes, "and a note when it would not fit")
    follow(case, [("TrayY", 0.0), ("TrayPlacing", "Automatic")])

    sk.Placement = App.Placement(V(5, 6, 7), App.Rotation(V(1, 0, 0), 90))
    follow(case, [("FastenerCount", 2)])
    c = lid.getGlobalPlacement().multVec(V(0, 0, 1)) - lid.getGlobalPlacement().Base
    expect((c - V(0, -1, 0)).Length < 1e-6, "follows a moved, tilted sketch")

    path = os.path.join(tempfile.mkdtemp(), "board.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case, marks = doc.SketchCase, []
    follow(case, [("BoardToBottom", 9), ("GasketThickness", 0), ("Closure", kinds.SNAP), ("Length", 75)])
    doc.RightOutline.touch()
    doc.recompute()
    expect(doc.RightOutline.isValid(), "an outline alone recomputes")

    # What cannot work says so, and recovers
    doc.Outline.Placement = App.Placement()
    bad = rectangle(doc, 60, 40)
    doc.recompute()
    good, case.Board = case.Board, (bad, [""])
    doc.recompute()
    expect(not case.isValid() and "mounting hole" in case.getStatusString(), f"no holes: {case.getStatusString()}")
    case.Board = good
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects), "and recovers")


def fastened():
    """The ways to screw a board case together."""
    doc = App.newDocument("Fastened")
    board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, doc.Outline)
    arrange.update(doc)
    base, tray = doc.Base, doc.Tray
    marks = [build_on(base, "Floor"), build_on(tray, "OuterLeft")]
    shell = marks[0][0]

    def become(hardware, notes=(), **values):
        for name, value in values.items():
            setattr(case, name, value)
        arrange.update(doc)
        lost = [o.Name for o in doc.Objects if not o.isValid()]
        lost += [sk.Label for first, sk, _pad in marks if named(first.Shape, sk.Label.split("#")[0].removeprefix("On ")) != sk.AttachmentSupport[0][1][0]]
        clash = max(a.Shape.common(b.Shape).Volume for a, b in ((base, tray), (doc.Lid, tray), (base, doc.Contents), (tray, doc.Contents)))
        # The pads that were built on the case may touch the screws
        expect(not lost and clash < 8.1, f"{values}: {lost or ''} {clash:.2f}")
        expect(all(h in case.Hardware for h in hardware) and all(n in case.Notes for n in notes), f"  {case.Hardware}; {case.Notes}")
        return {n.split("_")[1] for n in shell.Shape.ElementMap if n.startswith("Post_")}  # those in the base

    posts, through, below = boards.POSTS, boards.THROUGH, boards.NUT_BELOW
    expect(become(["4 screws M2.5 x 16", "4 heat-set"]) == set(), "no posts in the base")
    expect(become(["4 screws M2.5 x 16", "4 heat-set"], BoardScrews=posts) == {n[5:] for n in doc.BottomOutline.LineNames if n.startswith("Hole_")}, "posts in the base")
    size = case.Size
    become(["4 nuts M2.5"], FastenWith="Nuts")
    become(["4 nuts M2.5"], ["not sealed"], BoardScrews=through, GasketThickness=1.6)
    become(["4 nuts M2.5"], BoardScrews=below)
    become(["2 screws M2 x", "4 nuts M2.5", "2 heat-set inserts M2 x"], TrayHeldBy="Screws")
    become(["2 screws M2.5", "2 heat-set inserts M2.5"], HoldingScrewDiameter=2.5, Closure=kinds.LATCHES)
    turning = lambda: next(j for j in doc.Joints.Group if getattr(j, "CasePart", "") == "Clip").Reference1[0]
    expect(case.StandsOn == sketch_case.ON_LID and turning() == base and case.LatchStyle == "Flat", "standing on its batteries, a flat latch turns on the base")
    become([], StandsOn=sketch_case.ON_BASE)
    expect(turning() == doc.Lid, "and otherwise on the lid")
    expect(become(["4 screws", "2 screws M2.5"], BoardScrews=boards.UNIT, FastenWith="Heat-set inserts") == {"LeftHolder", "RightHolder"}, "posts at the walls")
    hidden = case.Proxy.shown(case)
    expect(hidden["HoldingScrewDiameter"] and hidden["TrayHeldBy"], "settings in use are shown")
    become(["4 heat-set"], BoardScrews=posts, GasketThickness=0, Closure=kinds.SNAP)
    expect(case.Size == size and not case.Proxy.shown(case)["TrayHeldBy"], f"the same case again: {case.Size}")
    become(["4 screws M2.5 x 16"], ["too short"], BoardScrewLength=16, BoardToTray=16)
    case.BoardScrewLength = 40
    arrange.update(doc)
    expect(not case.isValid() and "at most" in case.getStatusString(), f"too long: {case.getStatusString()}")
    case.BoardScrewLength, case.BoardToBottom = 0, 3
    arrange.update(doc)
    expect(not case.isValid() and "Board to bottom must be at least" in case.getStatusString(), f"no room: {case.getStatusString()}")
    become(["4 heat-set"], BoardToBottom=8, BoardToTray=13)
    become(["4 screws"], ["would do"], BoardToTray=14, FastenWith="Nuts", BoardToBottom=5)
    become(["4 screws M3 x", "4 heat-set inserts M3"], BoardScrewDiameter=3, FastenWith="Heat-set inserts", BoardToBottom=8, BoardToTray=13)
    become(["4 screws M2 x"], ["may slip through"], BoardScrewDiameter=2)
    case.BoardScrewDiameter = 4
    arrange.update(doc)
    expect(not case.isValid() and "do not go through" in case.getStatusString(), f"too thick: {case.getStatusString()}")


def inside():
    """Snaps and slots inside the walls of a board case."""
    doc = App.newDocument("Inside")
    board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, doc.Outline)
    arrange.update(doc)
    marks = [build_on(doc.Base, n) for n in ("Outer_Front", "Outer_Back", "Floor", "Inner_Back", "Bottom")] + [build_on(doc.Lid, "Top")]
    small = case.WallsSize
    for closure, style, clips in (
        (kinds.INSIDE_SNAP, "Hooks", False), (kinds.INSIDE_SNAP, "Slots inside", False), (kinds.LATCHES, "Slots inside", True),
        (kinds.SPRINGS, "Slots inside", False), (kinds.INSIDE_SNAP, "Screws", False),
        (kinds.INSIDE_SPRING, "Hooks", False), (kinds.INSIDE_SPRING, "Slots inside", False),
    ):
        case.Closure, case.HingeStyle = closure, style
        arrange.update(doc)
        shown = case.Proxy.shown(case)
        lost = [o.Name for o in doc.Objects if not o.isValid()]
        lost += [sk.Label for first, sk, _pad in marks if named(first.Shape, sk.Label.split("#")[0].removeprefix("On ")) != sk.AttachmentSupport[0][1][0]]
        hinge = joints.structure(case).joints["Lid", 0]
        expect(not lost and hinge.JointType == "Revolute" and doc.Clip.Tip.InUse == clips, f"{closure}, {style}: {case.Size} {lost or ''} {case.Notes}")
        expect(shown["FastenerCount"] and case.WallsSize != small, "  with its own settings, and thicker walls")
        for face in ("Front", "Back", "Top"):
            plane, body = doc.getObject(face + "Plane"), doc.getObject(faces.PLACES[face])
            q = body.Tip.Shape
            n = plane.Placement.Rotation.multVec(V(0, 0, 1))
            expect(any(near(n.dot(f.CenterOfMass - plane.Placement.Base), 0) and n.dot(f.normalAt(0, 0)) > 0.999 and f.Area > 200 for f in q.Faces), f"  {face} plane is on its face")
    case.Closure, sizes = kinds.SCREWS, []
    for place in kinds.SCREW_PLACES:
        case.LidScrewPlaces = place
        arrange.update(doc)
        lost = [o.Name for o in doc.Objects if not o.isValid()]
        lost += [sk.Label for first, sk, _pad in marks if named(first.Shape, sk.Label.split("#")[0].removeprefix("On ")) != sk.AttachmentSupport[0][1][0]]
        box = doc.Base.Tip.BaseFeature.Shape.BoundBox if hasattr(doc.Base.Tip, "BaseFeature") and doc.Base.Tip.BaseFeature else doc.Base.Tip.Shape.BoundBox
        sizes.append(case.WallsSize)
        expect(not lost and case.Proxy.shown(case)["LidScrewPlaces"], f"screws, {place}: {case.Size}, {box.XLength:.1f} x {box.YLength:.1f} {lost or ''} {case.Notes}")
    expect(sizes[0] == small != sizes[1] != sizes[2], f"the case is only larger if the screws are in the wall or inside: {sizes}")
    case.Closure, case.HingeStyle = kinds.SNAP, "Hooks"
    arrange.update(doc)
    expect(case.WallsSize == small and case.isValid(), f"and back: {case.WallsSize}")
    case.Connections = "Wire channels"
    arrange.update(doc)
    shown = case.Proxy.shown(case)
    expect(all(o.isValid() for o in doc.Objects) and shown["WireDiameter"] and not shown["ContactTabLength"] and "hole" not in case.Notes, f"wires inside the tray: {case.Size} {case.Notes}")


def own_defaults():
    """The user's own defaults for new cases"""
    group = App.ParamGet(preferences.PATH)
    expect(not group.GetContents(), "none to begin with")
    for key, value in (("NozzleDiameter", 0.6), ("LayerHeight", 0.3), ("NutClearance", 0.25), ("ScrewDiameter", 3.0), ("ScrewLength", 16.0), ("LidScrewLength", 10.0)):
        group.SetFloat(key, value)
    group.SetString("LatchStyle", "Pull lip")
    group.SetString("LidScrewInto", "Nuts")
    group.SetString("LidScrewHead", "No longer there")
    group.SetString("FastenWith", "Nuts")
    group.SetBool("TeardropHoles", False)
    try:
        doc = App.newDocument("Defaults")
        board_sketch(doc, 70, 50)
        doc.recompute()
        case, cells = plain_case(doc, doc.Outline), sketch_case.create_for_batteries(doc)
        doc.recompute()
        for c in (case, cells):
            same = near(c.NozzleDiameter.Value, 0.6) and near(c.NutClearance.Value, 0.25) and near(c.ScrewDiameter.Value, 3) and c.LatchStyle == "Pull lip"
            expect(same and near(c.SnapEngagement.Value, 0.6) and c.isValid(), f"{c.Label} takes them, and formulas follow: {c.getStatusString()}")
        expect(all(near(c.ScrewLength.Value, 16) and near(c.LidScrewLength.Value, 10) for c in (case, cells)), "each length its own")
        expect(cells.LidScrewInto == case.LidScrewInto == case.FastenWith == "Nuts" and case.LidScrewHead == "Countersunk (Phillips)" and not case.TeardropHoles, "choices too, if they exist")
        expect(near(cells.TopThickness.Value, 1.6) and cells.LidScrewPlaces == kinds.SCREWS_INSIDE and case.LidScrewPlaces != kinds.SCREWS_INSIDE, "others as built in")
    finally:
        group.Clear()
    case = sketch_case.create_for_batteries(App.newDocument("BuiltIn"))
    expect(near(case.NozzleDiameter.Value, 0.4) and has_formula(case, "NutClearance"), "and the built-in ones again")


def beside():
    """The batteries beside the board, under the same lid or their own"""
    doc = App.newDocument("Beside")
    sk = board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    expect(doc.Tray.Tip.InUse and not doc.BatteryLid.Tip.InUse, "stacked: a tray, no battery lid")
    base, marks = doc.Base, []

    def become(hardware=(), notes=(), **values):
        for name, value in values.items():
            setattr(case, name, value)
        arrange.update(doc)
        lost = [o.Name for o in doc.Objects if not o.isValid()]
        lost += [q.Label for first, q, _pad in marks if named(first.Shape, q.Label.split("#")[0].removeprefix("On ")) != q.AttachmentSupport[0][1][0]]
        shapes = [base.Shape.copy(), doc.Lid.Shape.copy(), case.ContentsShape.copy()]
        if doc.BatteryLid.Tip.InUse:
            shapes.append(doc.BatteryLid.Shape.copy())
        for q in shapes:
            q.Placement = App.Placement()
        clash = max(a.common(b).Volume for i, a in enumerate(shapes) for b in shapes[i + 1 :])
        expect(not lost and clash < 8.1, f"{values}: {lost or ''} {clash:.2f} {case.Size} {case.TrayAt}")
        expect(all(h in case.Hardware for h in hardware) and all(n in case.Notes for n in notes), f"  {case.Hardware}; {case.Notes}")
        expect(doc.CaseAssembly.solve() == 0 and all(b.Placement.isSame(case.Frame, 1e-6) for b in (base, doc.Lid, doc.BatteryLid)), "  joints agree")

    one, two = boards.ONE_LID, boards.TWO_LIDS
    become(["4 screws M2.5 x 4", "4 heat-set"], Layout=one)
    expect(not doc.Tray.Tip.InUse and not doc.BatteryLid.Tip.InUse and not case.Notes, f"one lid: no tray, no battery lid {case.Notes}")
    marks += [build_on(base, n) for n in ("Bottom", "Floor")]
    shown = case.Proxy.shown(case)
    expect(shown["WireDiameter"] and shown["BatterySide"] and not shown["Tray"] and not shown["BatteryLidType"], "settings in use are shown")
    become(BatterySide="Left")
    become(BatteriesRun="Toward the board", GasketThickness=1.6)
    expect(case.TrayAt.startswith("Left"), case.TrayAt)

    become([], ["battery lid has none"], Layout=two)
    joint = lambda: joints.structure(case).joints["BatteryLid", 0]
    expect(doc.BatteryLid.Tip.InUse and joint().JointType == "Slider" and joint().Label == "Battery lid slide", f"two lids: {joint().Label}")
    become(GasketThickness=0, BatterySide="Automatic", BatteriesRun="Automatic", BatteryCount=3)
    become(["for the battery lid"], BatteryLidType=kinds.SCREWS)
    expect(case.Proxy.shown(case)[closures.LID_SCREWS] and case.Proxy.shown(case)["LidScrewPlaces"], "screws of the battery lid are shown")
    become(["for the lid 4 screws M2 x 6", "for the battery lid 4 screws M2 x 6", "4 nuts"], Closure=kinds.SCREWS, LidScrewInto="Nuts")
    become(BatterySide="Left", BatteryLidType=kinds.SLIDE_SNAP)
    become(["for the lid 4 screws"], Layout=one)
    become(Layout=two, BatterySide="Automatic", Closure=kinds.SNAP, LidScrewInto="Heat-set inserts")
    become(BatteryLidType=kinds.INSIDE_SPRING, HingeStyle="Slots", BatteryCount=2)
    expect(joint().JointType == "Revolute" and case.BatteryLidAngle.Value > 80 and joint().Label == "Battery lid hinge", f"hinged battery lid {case.BatteryLidAngle}")
    expect(case.Proxy.shown(case)[closures.HINGE] and not case.Proxy.shown(case)["HingeSide"], "with its hinge style")
    become(Closure=kinds.LATCHES)
    become(["for the lid", "for the battery lid 2 screws M2"], HingeStyle="Screws")
    become(HingeStyle="Slots")
    become(BoardToBottom=12, SideWallThickness=3)
    become(Connections="No contact wiring")
    case.Closure = kinds.CLIPS
    arrange.update(doc)
    expect(not case.isValid() and "between the two lids" in case.getStatusString(), f"refused: {case.getStatusString()}")
    become(Closure=kinds.SNAP)

    port = presets.create(doc.FrontPlane, "", "USB-C socket")
    become(BoardToTray=15)
    expect(port.isValid() and base.Tip == port and "lid is in front" in port.Notes, f"an opening for the board, behind the lid's skirt: {port.Notes}")

    path = os.path.join(tempfile.mkdtemp(), "beside.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case, base = doc.SketchCase, doc.Base
    marks = []
    expect(case.getEnumerationsOfProperty("Connections") == ["Wire channels", "No contact wiring"], "without a tray, no tabs through it")
    become(BatteryCount=1, Connections="Wire channels")
    become(Layout=boards.STACKED)
    become(Connections="Tabs through the floor")
    expect(doc.Tray.Tip.InUse and not doc.BatteryLid.Tip.InUse, "and back to a tray")


def alone():
    """A board without batteries, on the base or the lid"""
    doc = App.newDocument("Alone")
    sk = board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    marks = []

    def become(notes=(), **values):
        for name, value in values.items():
            setattr(case, name, value)
        arrange.update(doc)
        lost = [o.Name for o in doc.Objects if not o.isValid()]
        lost += [q.Label for first, q, _pad in marks if named(first.Shape, q.Label.split("#")[0].removeprefix("On ")) != q.AttachmentSupport[0][1][0]]
        shapes = [doc.Base.Shape.copy(), doc.Lid.Shape.copy(), case.ContentsShape.copy()]
        for q in shapes:
            q.Placement = App.Placement()
        clash = max(a.common(b).Volume for i, a in enumerate(shapes) for b in shapes[i + 1 :])
        expect(not lost and clash < 8.1 and all(n in case.Notes for n in notes), f"{values}: {lost or ''} {clash:.2f} {case.Size} {case.Notes}")
        expect(doc.CaseAssembly.solve() == 0 and all(b.Placement.isSame(case.Frame, 1e-6) for b in (doc.Base, doc.Lid)), "  joints agree")
        board = doc.Contents.Shape.Solids[0].BoundBox
        expect(near(board.ZMin, 0) and near(board.ZMax, case.BoardThickness.Value), f"  the board is on the sketch: {board.ZMin:.2f}")

    become(Layout=boards.ALONE)
    expect(not doc.Tray.Tip.InUse and not doc.BatteryLid.Tip.InUse and not case.TrayAt and not case.Contacts, "no tray, and no batteries")
    expect("Needs 4 screws" in case.Proxy.summary(case), case.Proxy.summary(case))
    shown = case.Proxy.shown(case)
    expect(shown["BoardFixedTo"] and not any(shown[n] for n in ("Batteries", "Contacts", "Tray", "BatterySide", "BatteryLidType")), "only its settings are shown")
    marks += [build_on(doc.Base, "Floor"), build_on(doc.Lid, "Ceiling")]
    volumes = lambda: (doc.Base.Shape.Volume, doc.Lid.Shape.Volume)
    before = volumes()
    become(BoardFixedTo="Lid")
    after = volumes()
    expect(after[0] < before[0] - 50 and after[1] > before[1] + 50, "the posts move from the base to the lid")
    become(CaseHeight=40, GasketThickness=1.6)
    become(Closure=kinds.LATCHES)
    become(BoardToBottom=12, BoardToTray=8, CaseHeight=0)
    become(FastenWith="Nuts", Closure=kinds.SCREWS)
    become(BoardFixedTo="Base")
    port = presets.create(doc.FrontPlane, "", "USB-C socket")
    become(BoardFixedTo="Lid", Closure=kinds.SNAP, GasketThickness=0)
    expect(port.isValid(), f"an opening for the board: {port.Notes}")
    case.BoardToTray = 3
    arrange.update(doc)
    expect(not case.isValid() and "Board to lid must be at least" in case.getStatusString(), f"refused: {case.getStatusString()}")
    become(BoardToTray=10)

    path = os.path.join(tempfile.mkdtemp(), "alone.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case, marks = doc.SketchCase, []
    become(BoardThickness=2)
    become(Layout=boards.ONE_LID)
    become(Layout=boards.STACKED)
    expect(doc.Tray.Tip.InUse and case.Contacts and doc.Spacers.Shape.Solids, "and back to a tray")


def upright():
    """Board and batteries that only ribs hold, flat and standing"""
    doc = App.newDocument("Upright")
    sk = board_sketch(doc, 50, 70)
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    marks = []

    def become(**values):
        for name, value in values.items():
            setattr(case, name, value)
        arrange.update(doc)
        lost = [f"{o.Name}: {o.getStatusString()}" for o in doc.Objects if not o.isValid()]
        lost += [q.Label for first, q, _pad in marks if named(first.Shape, q.Label.split("#")[0].removeprefix("On ")) != q.AttachmentSupport[0][1][0]]
        expect(not lost, f"{values}: {lost or ''} {case.Size} {case.Notes}")
        expect(doc.CaseAssembly.solve() == 0 and all(b.Placement.isSame(case.Frame, 1e-6) for b in (doc.Base, doc.Lid, doc.Tray)), "  joints agree")
        board = doc.Contents.Shape.Solids[0].BoundBox
        expect(near(board.ZMin, 0) and near(board.ZMax, 1.6) and near(board.XMin, sk.Shape.BoundBox.XMin), f"  the board is on the sketch: {board}")

    usual = case.TrayHeldBy
    marks.append(build_on(doc.Tray, "Plate"))
    become(TrayHeldBy=sketch_case.LOOSE)
    expect(not case.Proxy.shown(case)["TraySqueeze"], "no squeeze to choose")
    loose = doc.Base.Shape.Volume
    become(TrayHeldBy=sketch_case.FRICTION)
    before = {name: getattr(case, name) for name in ("TrayHeldBy", "Closure", "StandsOn")}
    for held, closure, stands, told in (
        (sketch_case.LOOSE, kinds.LATCHES, sketch_case.ON_LID, True), (sketch_case.FRICTION, kinds.LATCHES, sketch_case.ON_LID, False),
        (sketch_case.LOOSE, kinds.LATCHES, sketch_case.ON_BASE, False), (sketch_case.LOOSE, kinds.SNAP, sketch_case.ON_LID, False),
    ):
        case.TrayHeldBy, case.Closure, case.StandsOn = held, closure, stands
        arrange.update(doc)
        expect(case.isValid() and ("drop out" in case.Notes) == told, f"{held}, {closure}, {stands}: {case.Notes}")
    become(**before)
    expect(case.Proxy.shown(case)["TraySqueeze"] and doc.Base.Shape.Volume > loose + 1 and any(n.startswith("Grip1") for n in doc.Base.Shape.ElementMap), f"ridges, with names: {doc.Base.Shape.Volume - loose:.1f}, {[n for n in doc.Base.Shape.ElementMap if 'Grip' in n][:4]}")
    case.TrayHeldBy, case.BoardScrews = usual, boards.POSTS
    arrange.update(doc)
    become(Layout=boards.UPRIGHT)
    offered = lambda name: case.getEnumerationsOfProperty(name)
    expect(offered("TrayHeldBy") == [sketch_case.LOOSE, sketch_case.FRICTION] and offered("BoardScrews") == [boards.UNIT, boards.NUT_BELOW], "only what can hold it upright")
    shown = case.Proxy.shown(case)
    expect(shown["UpperEnd"] and shown["Tray"] and not shown["TraySize"] and not shown["StandsOn"], "its settings are shown")
    size = [float(v) for v in case.WallsSize.removesuffix(" mm").split(" x ")]
    expect(size[2] > 70 > max(size[:2]), f"it stands: {size}")
    ports = {}
    for side, line_there in (("Front", "Board_g1"), ("Right", "BoardUpper")):
        ports[side] = presets.create(doc.getObject(side + "Plane"), "", "USB-C socket")
        arrange.update(doc)
        seen = doc.getObject(side + "Outline").LineNames
        expect(ports[side].isValid() and not ports[side].Notes and line_there in seen, f"an opening in the {side}: {ports[side].Notes} {seen}")
    box = ports["Right"].Sketch.Shape.BoundBox
    expect(box.YMax < 0.5 and box.ZLength > 2 * box.YLength, f"the socket is turned to the board: {box}")
    for side in ports:
        offset = ports[side].Sketch.AttachmentOffset.Base
        presets.place(ports[side].Sketch, -offset.x if side == "Front" else offset.x, -offset.y)
    become(UpperEnd="Front")
    expect(not any(q.Notes for q in ports.values()), f"the openings moved along {[q.Notes for q in ports.values()]}")
    marks += [build_on(doc.Base, "Inner_Front"), build_on(doc.Lid, "Ceiling")]
    become(TrayHeldBy=sketch_case.FRICTION, Closure=kinds.LATCHES, GasketThickness=2)
    become(BatteryCount=3, NozzleDiameter=0.6, LayerHeight=0.3)
    found, notes = printing.pieces(case)
    tray = next(q for q in found if "ray" in q.name).shape.optimalBoundingBox(False)
    expect(tray.ZLength < min(tray.XLength, tray.YLength) and not notes, f"the tray is printed lying: {tray}")

    path = os.path.join(tempfile.mkdtemp(), "upright.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case, marks = doc.SketchCase, []
    sk = case.Board[0]
    expect(case.getEnumerationsOfProperty("TrayHeldBy") == [sketch_case.LOOSE, sketch_case.FRICTION], "the choices after reopening")
    become(BoardThickness=1.6, BatteryCount=2)
    case.TrayHeldBy = sketch_case.LOOSE
    for name in ("FrontPlane", "RightPlane"):  # the openings would be beside a flat case
        for sketch in [o for o in doc.getObject(name).InList if o.TypeId == "Sketcher::SketchObject"]:
            sketch.AttachmentOffset = App.Placement(V(25, 2), App.Rotation())
    become(Layout=boards.STACKED)
    expect((case.TrayHeldBy, case.BoardScrews) == (usual, boards.POSTS), f"and back to what was chosen: {case.TrayHeldBy}, {case.BoardScrews}")
    case.Layout, case.Outline = boards.UPRIGHT, rectangle(doc, 120, 120)
    arrange.update(doc)
    expect(case.Layout == boards.STACKED and boards.UPRIGHT in case.Proxy.unsuitable(case), "it lies in an outline that is parallel to the board")
    App.closeDocument(doc.Name)


def standing():
    """A board in an outline that is perpendicular to it"""
    doc = App.newDocument("Standing")
    doc.UndoMode = 1
    sk = board_sketch(doc, 50, 70)
    doc.recompute()
    middle = sk.Shape.BoundBox.Center
    plan = doc.addObject("Sketcher::SketchObject", "Plan")
    corners = [V(-36, -50), V(36, -50), V(36, 15), V(-36, 15)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        plan.addGeometry(Part.LineSegment(a, b))
    plan.Placement = App.Placement(V(middle.x, 0, 0), App.Rotation(V(1, 0, 0), 90))  # on the XZ plane, looking to -Y; its Y is the board's Z
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)

    def check(text, up, boards_side):
        """boards_side: 1 if the batteries are at the positive side of the board's sketch"""
        arrange.update(doc)
        lost = [f"{o.Name}: {o.getStatusString()}" for o in doc.Objects if not o.isValid()]
        box, hollow = doc.Contents.Shape.Solids[0].BoundBox, plan.Shape.BoundBox
        ends = [case_part.transformed(case.Frame.toMatrix()).BoundBox for case_part in (case.BaseShape, case.LidShape)]
        there = near(ends[0].XMin, hollow.XMin - case.SideWallThickness.Value) and near(ends[0].XMax, hollow.XMax + case.SideWallThickness.Value)
        opens = (ends[1].Center.y - ends[0].Center.y) * up > 20
        sides = near(box.ZMax if boards_side > 0 else -box.ZMin, 1.6) and near(box.ZMin if boards_side > 0 else box.ZMax, 0)
        expect(not lost and case.Layout == boards.UPRIGHT and there and opens and sides and doc.CaseAssembly.solve() == 0,
               f"{text}: {lost or ''} {case.Layout}, walls {there}, opens {opens}, side {sides} {box} {case.Size} {case.Notes}")

    doc.openTransaction("Outline")
    case.Outline = plan
    doc.commitTransaction()
    expect(case.Layout == boards.UPRIGHT, "the layout follows from the sketches")
    doc.undo()
    expect(not case.Outline and case.Layout == boards.STACKED, f"undone: {case.Layout}")
    doc.redo()
    expect(case.Outline and case.Layout == boards.UPRIGHT, f"redone: {case.Layout}")
    plan_up = -1
    case.Reversed = True
    check("the batteries on the side where the outline has room", plan_up, -1)
    shown, greyed = case.Proxy.shown(case), case.Proxy.unsuitable(case)
    expect(case.Chosen.get("UpperEnd") in ("front", "back"), f"the panel tells the upper end: {case.Chosen}")
    expect({"Left", "Right"} <= greyed and not {"Front", "Back"} & greyed, f"only two ends can be up: {greyed}")
    expect(not shown["BoardToBottom"] and boards.STACKED in greyed and boards.UPRIGHT not in greyed, f"what the panel offers: {greyed}")
    mark = build_on(doc.Base, "Inner_g1")
    case.UpperEnd = "Back"  # of the board seen from the other side: that is at -Y
    check("the same end, by name", plan_up, -1)
    case.UpperEnd = "Front"
    check("the other end", 1, -1)
    case.UpperEnd = "Automatic"
    arrange.update(doc)
    port = presets.create(doc.FrontPlane, "", "USB-C socket")
    arrange.update(doc)
    expect(port.isValid() and {"Board_g1", "InnerLeft"} <= set(doc.FrontOutline.LineNames) and "Inner1" in doc.TopOutline.LineNames, f"an opening: {port.Notes} {port.getStatusString()}")
    case.BatteryCount = 1
    check("fewer batteries", plan_up, -1)
    expect(named(mark[0].Shape, "Inner_g1") == mark[1].AttachmentSupport[0][1][0], "a sketch on a wall stays there")
    path = os.path.join(tempfile.mkdtemp(), "standing.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    case, plan = doc.SketchCase, doc.Plan
    case.BatteryCount = 2
    check("after reopening", plan_up, -1)
    there, flat = App.Placement(plan.Placement), App.Placement(V(middle.x - 17.5, middle.y, 0), App.Rotation(V(0, 0, 1), 90))
    for place, layout in ((flat, boards.STACKED), (there, boards.UPRIGHT)):
        plan.Placement = place
        arrange.update(doc)
        expect(case.Layout == layout and case.isValid(), f"the layout follows a sketch that was turned: {case.Layout} {case.getStatusString()}")
    plan.Placement = App.Placement(plan.Placement.Base, App.Rotation(V(1, 0, 0), 60))
    arrange.update(doc)
    expect(not case.isValid() and "parallel planes" in case.getStatusString(), f"neither: {case.getStatusString()}")
    case.Outline = None
    arrange.update(doc)
    expect(case.isValid() and case.Layout == boards.UPRIGHT, f"and without the outline: {case.Size}")
    App.closeDocument(doc.Name)


def shaped():
    """Boards that are not upright rectangles"""
    doc = App.newDocument("Shaped")
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    sk.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 45))
    for x, y in ((28, 28), (-28, 28), (-28, -28), (28, -28)):
        sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 1.6))
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    marks = []

    def become(notes=(), **values):
        for name, value in values.items():
            setattr(case, name, value)
        arrange.update(doc)
        lost = [o.Name for o in doc.Objects if not o.isValid()]
        lost += [q.Label for first, q, _pad in marks if named(first.Shape, q.Label.split("#")[0].removeprefix("On ")) != q.AttachmentSupport[0][1][0]]
        used = [b for b in (doc.Base, doc.Lid, doc.Tray) if case.Proxy.uses(case, b.Name)]
        shapes = [b.Shape.copy() for b in used] + [case.ContentsShape.copy()]
        for q in shapes:
            q.Placement = App.Placement()
        clash = max(a.common(b).Volume for i, a in enumerate(shapes) for b in shapes[i + 1 :])
        expect(not lost and clash < 8.1 and all(n in case.Notes for n in notes), f"{values}: {lost or ''} {clash:.2f} {case.Size} {case.TrayAt} {case.Notes}")
        expect(doc.CaseAssembly.solve() == 0 and all(b.Placement.isSame(case.Frame, 1e-6) for b in used), "  joints agree")

    become()
    expect(near(case.ActualLength.Value, case.ActualWidth.Value) and doc.Base.Shape.Volume < 0.9 * case.ActualLength.Value**2 * 41, "a round case")
    greyed = case.Proxy.unsuitable(case)
    expect(kinds.INSIDE_SNAP in greyed and kinds.SNAP not in greyed and kinds.CLIPS not in greyed, f"nothing on a round case that needs straight walls: {greyed}")
    marks += [build_on(doc.Base, "Floor"), build_on(doc.Tray, "Bottom")]
    whole = doc.Tray.Shape.Volume
    become(TraySize="As small as possible")
    expect(doc.Tray.Shape.Volume < 0.9 * whole, f"a smaller tray {doc.Tray.Shape.Volume:.0f} of {whole:.0f}")
    become(BoardScrews=boards.POSTS, FastenWith="Nuts")
    become(["do not fit"], BatteryCount=6)
    expect(case.Proxy.unsuitable(case) == {boards.LYING, kinds.CURVED}, "then a rectangle, for which everything is possible")
    become(BatteryCount=1, BoardScrews=boards.UNIT, FastenWith="Heat-set inserts")
    become(TraySize="Fills the case", CaseLength=120)
    expect(case.ActualLength.Value > 119.99, "as long as asked for")
    doc.removeObject(marks[1][2].Name), doc.removeObject(marks[1][1].Name)  # there will be no tray
    marks.pop()
    become(CaseLength=0, Layout=boards.ALONE)
    become(BoardFixedTo="Lid")
    become(Layout=boards.ONE_LID)
    App.closeDocument(doc.Name)

    # A rectangle drawn at an angle has the same case as an upright one
    doc = App.newDocument("Angle")
    sizes = []
    for angle in (0, 25):
        sk = doc.addObject("Sketcher::SketchObject", f"Board{angle}")
        put = lambda x, y: App.Rotation(V(0, 0, 1), angle).multVec(V(x, y))
        ends = [put(*q) for q in ((0, 0), (70, 0), (70, 50), (0, 50))]
        for a, b in zip(ends, ends[1:] + ends[:1]):
            sk.addGeometry(Part.LineSegment(a, b))
        for x, y in ((3.5, 3.5), (66.5, 3.5), (66.5, 46.5), (3.5, 46.5)):
            sk.addGeometry(Part.Circle(put(x, y), V(0, 0, 1), 1.6))
        doc.recompute()
        case = plain_case(doc, sk)
        arrange.update(doc)
        expect(case.isValid(), f"{angle} degrees: {case.Size} {case.TrayAt}")
        sizes.append(case.Size)
    expect(sizes[0] == sizes[1] and near(case.Frame.Rotation.getYawPitchRoll()[0], 25), f"turned with the board: {sizes} {case.Frame}")
    board, drawn_ = case.ContentsShape.Solids[0].copy(), Part.Face(Part.Wire(Part.sortEdges(sk.Shape.Edges[:4])[0]))
    board.Placement = case.Frame * board.Placement
    expect((board.CenterOfMass - drawn_.CenterOfMass - V(0, 0, 0.8)).Length < 0.05, "and the board is where it was drawn")


def drawn(body, face, shapes):
    """A sketch on the plane of a face of a board case, with circles (x, y, radius) and rectangles (x, y, w, h)"""
    sk = body.newObject("Sketcher::SketchObject", face + "Sketch")
    sk.AttachmentSupport, sk.MapMode = [(body.Document.getObject(face + "Plane"), "")], "FlatFace"
    for q in shapes:
        if len(q) == 3:
            sk.addGeometry(Part.Circle(V(*q[:2], 0), V(0, 0, 1), q[2]))
        else:
            x, y, w, h = q
            p = [V(x, y), V(x + w, y), V(x + w, y + h), V(x, y + h)]
            for i in range(4):
                sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    body.Document.recompute()
    return sk


def cut_open():
    """Openings and posts in the document"""
    doc = App.newDocument("Openings")
    sk = board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    case.BoardToBottom = 16
    arrange.update(doc)
    base, lid = doc.Base, doc.Lid
    volume = base.Shape.Volume

    plug = drawn(base, "Right", [(20, -5, 10, 4)])  # below the board, 20 mm from the sketch's origin
    usb = openings.create(plug)
    usb.Style = site.BEVELLED
    screen = drawn(base, "Bottom", [(20, -35, 30, 15), (14, -41, 1.6), (56, -41, 1.6), (56, -14, 1.6), (14, -14, 1.6)])
    display = openings.create(screen)
    display.Style, display.CirclesAre, display.PostHeight = site.WINDOW, "Mounting posts", 5
    light = openings.create(drawn(lid, "Top", [(35, 25, 2.5)]))
    light.Style = site.SKIN
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects), f"all valid {[(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]}")
    expect(base.Tip == display and display.BaseFeature == usb and lid.Tip == light, "they follow each other in the body")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    expect("pane 34.0 x 19.0 x 1 mm" in display.Hardware and "4 heat-set inserts M2" in display.Hardware, display.Hardware)
    expect(not display.Notes and not usb.Notes and not light.Notes, f"no warnings {display.Notes}{usb.Notes}{light.Notes}")
    expect(len(base.Shape.Solids) == 1 and not near(base.Shape.Volume, volume), "one piece")
    # Where they are: measured from the board sketch's origin, whatever the walls are
    x = doc.RightPlane.Placement.Base.x
    hole = lambda y, z: base.Tip.Shape.common(Part.makeLine(V(x - 1.9, y, z), V(x + 1, y, z))).Length
    frame_z = case.BoardToBottom.Value
    expect(hole(25, frame_z - 3) < 1e-6 and hole(35, frame_z - 3) > 1, "20 to 30 mm along the wall")
    named_faces = {e for e in display.Shape.ElementMap.values() if e.startswith("Face")}
    bare = [i for i in range(1, len(display.Shape.Faces) + 1) if f"Face{i}" not in named_faces]
    names = {n.split(";")[0] for n in display.Shape.ElementMap}
    expect({"Floor", "Bottom", "Rim", "Outer_Right"} <= names, "the case's faces keep their names")
    expect(sum(n.startswith(display.Name + "_g") and "_up" in n for n in names if "__" not in n) >= 4, f"and new ones are named after the sketch {sorted(n for n in names if n.startswith(display.Name) and '__' not in n)[:8]}")
    expect(not bare, f"faces have names {len(named_faces)} {[(display.Shape.Faces[i - 1].Surface.TypeId, tuple(round(c, 1) for c in display.Shape.Faces[i - 1].CenterOfMass)) for i in bare]}")

    # A sketch on the cut part itself, not on the untouched shell before it
    tops = [(round(f.CenterOfMass.x, 1), i) for i, f in enumerate(display.Shape.Faces, 1)
            if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).z > 0.99 and abs(f.CenterOfMass.z - 5) < 1e-3]
    expect(len(tops) == 4, f"four posts, 5 mm above the floor: {tops}")
    late = base.newObject("Sketcher::SketchObject", "Late")
    late.AttachmentSupport, late.MapMode = [(display, f"Face{min(tops)[1]}")], "FlatFace"
    doc.recompute()

    def follow(changes):
        for obj, key, value in changes:
            setattr(obj, key, value)
            arrange.update(obj.Document)
            d = obj.Document
            bad = [(o.Name, o.getStatusString()) for o in d.Objects if not o.isValid()]
            at = d.Late.Placement.Base.z
            if abs(at - d.getObject(display_name).PostHeight.Value) > 1e-4 or "?" in str(d.Late.AttachmentSupport):
                bad.append(("Late", round(at, 2), d.Late.AttachmentSupport))
            expect(not bad, f"after {key} = {value} {bad or ''}")

    display_name = display.Name
    follow([(display, "PostHeight", 7), (case, "SideWallThickness", 3), (case, "Closure", kinds.SPRINGS), (case, "GasketThickness", 1.6), (case, "BatteryCount", 3),
            (usb, "Style", site.OPEN), (usb, "Style", site.WINDOW), (usb, "Style", site.SKIN), (case, "BottomThickness", 2.4), (case, "Closure", kinds.LATCHES), (case, "BoardToBottom", 18)])
    display.PostHeight = 19
    arrange.update(doc)
    expect(not display.isValid() and "runs into the board" in display.getStatusString(), f"posts that are too high: {display.getStatusString()}")
    follow([(display, "PostHeight", 5)])
    face = display.Shape.getElement(late.AttachmentSupport[0][1][0]).CenterOfMass
    for i in range(3):
        extra = display.Sketch.addGeometry(Part.Circle(V(35 + 6 * i, -10, 0), V(0, 0, 1), 1))
        display.CirclesAre = "Mounting posts"
        arrange.update(doc)
        now = display.Shape.getElement(late.AttachmentSupport[0][1][0]).CenterOfMass
        expect(late.isValid() and now.isEqual(face, 1e-4), f"a sketch on a post stays on it with {i + 1} more posts {display.getStatusString()}")
    for i in range(3):
        display.Sketch.delGeometry(extra - i)
    arrange.update(doc)

    path = os.path.join(tempfile.mkdtemp(), "openings.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    follow([(doc.SketchCase, "SideWallThickness", 2.4), (doc.getObject(display_name), "PaneThickness", 2)])

    # What cannot work says so, and recovers
    display = doc.getObject(display_name)
    k = display.Sketch.addGeometry(Part.Circle(V(35, -28, 0), V(0, 0, 1), 0.5))
    doc.recompute()
    expect(not display.isValid() and "smallest screw is M2" in display.getStatusString(), f"refuses: {display.getStatusString()}")
    display.Sketch.delGeometry(k)
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects), "and recovers")
    expect(openings.shell_under(doc.BottomOutline) is None and openings.shell_under(doc.Outline) is None, "outlines and loose sketches are not offered")


def own_components():
    """Openings are saved with their settings, and used in another case."""
    library.folder = lambda path=os.path.join(tempfile.mkdtemp(), "Components"): path
    built_in = len(library.components())
    doc = App.newDocument("Mine")
    board_sketch(doc, 120, 100)
    doc.recompute()
    case = plain_case(doc, doc.Outline)
    case.BoardToBottom = 40
    arrange.update(doc)
    sketch = doc.Base.newObject("Sketcher::SketchObject", "Drawn")
    sketch.AttachmentSupport, sketch.MapMode = [(doc.BottomPlane, "")], "FlatFace"
    for x in (30, 50):
        sketch.addGeometry(Part.Circle(V(x, -40, 0), V(0, 0, 1), 1.6))
        sketch.addConstraint(Sketcher.Constraint("Diameter", sketch.GeometryCount - 1, 3.2))
    sketch.addConstraint(Sketcher.Constraint("DistanceX", -1, 1, 0, 3, 30))
    doc.recompute()
    made = openings.create(sketch)
    made.CirclesAre, made.PostHeight, made.MaxPostLength = site.POSTS, 7, 2.5
    arrange.update(doc)
    path = library.save(made, "Sensor")
    found = library.components()
    mine = found["Sensor"]
    expect(len(found) == built_in + 1 and os.path.dirname(path) == library.folder() and App.ActiveDocument == doc, "saved beside the others")
    middles = sorted((round(g.Center.x, 6), round(g.Center.y, 6)) for g in mine.geometry)
    expect(middles == [(-10, 0), (10, 0)] and [c.Type for c in mine.constraints] == ["Diameter"] * 2, f"around its own middle: {middles}")
    used = presets.create(doc.FrontPlane, "", "Sensor")
    arrange.update(doc)
    expect(used.isValid() and near(used.PostHeight.Value, 7) and near(used.MaxPostLength.Value, 2.5) and used.CirclesAre == site.POSTS and used.Label == "Sensor", f"used again: {used.getStatusString()}")
    used.PostHeight = 9
    library.save(used, "Sensor")
    expect(len(library.components()) == built_in + 1 and near(library.find("Sensor").settings["PostHeight"], 9), "saved again in its place")
    # Changed in FreeCAD, while it is open there
    own = App.openDocument(path)
    own.Objects[0].Label = "Probe"
    own.save()
    App.closeDocument(own.Name)
    expect("Probe" in library.components() and "Sensor" not in library.components() and "not in the library" in presets.about(used.Sketch), "a file changed by hand")
    with open(os.path.join(library.folder(), "broken.FCStd"), "w") as f:
        f.write("nothing")
    expect("Probe" in library.components(), "a broken file does not matter")


def held_down():
    """Brackets, wire loops and strain relief, with parts of their own"""
    doc = App.newDocument("Held")
    sk = board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    case.BoardToBottom, case.NozzleDiameter, case.LayerHeight = 25, 0.6, 0.3
    arrange.update(doc)
    base = doc.Base
    count = len(doc.Objects)

    screen = openings.create(drawn(base, "Bottom", [(20, -35, 24, 14), (13, -28, 1.1), (51, -28, 1.1)]))
    screen.CirclesAre, screen.HeldThickness = site.HOLD, 4
    arrange.update(doc)
    body = doc.getObject("Bracket")
    expect(body is not None and all(o.isValid() for o in doc.Objects), f"a bracket {[(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]}")
    expect(body in base.getParentGeoFeatureGroup().Group and body.Placement.isSame(base.Placement, 1e-6), "in the assembly, where it belongs")
    expect(len(body.Shape.Solids) == 1 and body.Shape.common(base.Shape).Volume < 1e-3, "one part, free of the base")
    expect("2 screws M2 x" in screen.Hardware and not screen.Notes, f"{screen.Hardware} {screen.Notes}")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    low = lambda: body.Shape.BoundBox.ZMin
    before = low()
    screen.HeldThickness = 4.5
    arrange.update(doc)
    expect(near(low() - before, 0.5), f"it follows the thickness of the part: {low() - before:.2f}")

    cable = openings.create(drawn(base, "Front", [(35, -12, 2.5)]))
    cable.CirclesAre = site.RELIEF
    wires = openings.create(drawn(base, "Right", [(20, -8, 1.5), (30, -8, 1.5)]))
    wires.CirclesAre = site.LOOPS
    arrange.update(doc)
    clamp = doc.getObject("Clamp")
    expect(clamp is not None and clamp.Shape.common(base.Shape).Volume < 1e-3 and not cable.Notes and not wires.Notes, f"a clamp and loops {cable.Notes} {wires.Notes} {cable.Hardware}")
    expect(all(o.isValid() for o in doc.Objects) and len(base.Shape.Solids) == 1, "all valid")
    for o in (screen, cable, wires):
        named = {e for e in o.Shape.ElementMap.values() if e.startswith("Face")}
        expect(len(named) == len(o.Shape.Faces), f"{o.CirclesAre}: all faces have names")
    now = len(doc.Objects)
    arrange.update(doc)
    expect(len(doc.Objects) == now, "nothing is added twice")

    screen.CirclesAre = site.POSTS
    arrange.update(doc)
    expect(not body.Tip.InUse and all(o.isValid() for o in doc.Objects), "a bracket that is not needed is out of use")
    screen.CirclesAre = site.HOLD
    arrange.update(doc)
    expect(body.Tip.InUse and body.Shape.Volume > 100, "and comes back")
    case.SideWallThickness, case.CornerRadius = 3, 5
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects), "after another wall and corner radius")

    path = os.path.join(tempfile.mkdtemp(), "held.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    doc.SketchCase.BottomThickness = 2
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and len(doc.Objects) == now, "after opening the file again")
    gone = doc.Clamp.Tip.Source
    doc.Base.removeObject(gone)  # as the tree does
    doc.removeObject(gone.Name)
    arrange.update(doc)
    expect(doc.getObject("Clamp") is None and all(o.isValid() for o in doc.Objects), f"the clamp goes with its openings {[(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]}")

    # Sizes of the case
    case = doc.SketchCase
    least = case.ActualHeight.Value
    case.CaseHeight = least + 7
    arrange.update(doc)
    expect(near(case.ActualHeight.Value, least + 7) and case.isValid(), f"the case is as high as asked for: {case.ActualHeight}")
    case.CaseHeight = 10
    arrange.update(doc)
    expect(near(case.ActualHeight.Value, least) and "height cannot be 10 mm" in case.Notes, f"but not lower than possible: {case.Notes}")
    case.CornerRadius = 20
    arrange.update(doc)
    expect(case.isValid() and "corner radius is limited" in case.Notes, case.Notes)


def cut_others():
    """Openings in the other kinds of case, with sketches on their faces"""
    doc = App.newDocument("OtherOpenings")
    sk = rectangle(doc, 80, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    case.InsideHeight, case.SplitHeight = 50, 35
    arrange.update(doc)
    cells = sketch_case.create_for_batteries(doc)
    arrange.update(doc)
    for body, name in ((doc.Base, "Outer_g2"), (doc.Lid, "Top"), (cells.InList[0], None)):
        if name is None:
            body = joints.structure(cells).bodies["Lid"]
            name = "Top"
        first = body.Tip
        sk = body.newObject("Sketcher::SketchObject", "S")
        sk.AttachmentSupport, sk.MapMode = [(first, named(first.Shape, name))], "FlatFace"
        doc.recompute()
        spot = sk.Placement.inverse().multVec(first.Shape.getElement(named(first.Shape, name)).CenterOfMass)
        if name != "Top":  # below the lid's skirt
            spot = sk.Placement.inverse().multVec(V(*first.Shape.getElement(named(first.Shape, name)).CenterOfMass[:2], first.Shape.BoundBox.ZMin + 14))
        sk.addGeometry(Part.Circle(V(spot.x, spot.y, 0), V(0, 0, 1), 3))
        for style in site.STYLES:
            if style == site.STYLES[0]:
                o = openings.create(sk)
            o.Style = style
            arrange.update(doc)
            why = {("Base", "Outer_g2"): "between the slot and the rim", ("Lid", "Top"): "" if o.Case == case else "or the batteries"}[o.Side, name]
            if style == site.PLUG and why:  # the groove for the lid's tabs, or batteries right below the lid
                expect(why in o.getStatusString() + o.Notes, f"{o.Case.Label}, {name}, {style}: says what is in the way")
                continue
            expect(o.isValid() and len(o.Shape.Solids) == 1 and not near(o.Shape.Volume, first.Shape.Volume) and not o.Notes, f"{o.Case.Label}, {name}, {style} {o.getStatusString()} {o.Notes}")


def component_doc(name):
    """(document, case, an opening on its bottom) with a board case that is large enough for every component"""
    doc = App.newDocument(name)
    board_sketch(doc, 120, 100)
    doc.recompute()
    case = plain_case(doc, doc.Outline)
    case.BoardToBottom = 60
    case.TrayPlacing = "Manual"
    arrange.update(doc)
    made = presets.create(doc.BottomPlane)
    arrange.update(doc)
    return doc, case, made


def every_component():
    """All of the library, in three directions; SHARE=0/4 for a part"""
    doc, _case, made = component_doc("Components")
    start, volume = presets.position(made.Sketch), made.BaseFeature.Shape.Volume
    share, of = map(int, os.environ.get("SHARE", "0/1").split("/"))
    for name in list(library.components())[share::of]:
        for turn in (0, 90, 270):
            presets.apply(made, name)
            presets.place(made.Sketch, degrees=turn)
            doc.recompute()
            sk = made.Sketch
            good = made.isValid() and sk.solve() == 0 and sk.FullyConstrained and presets.position(sk) == start and near(presets.rotation(sk), turn)
            good = good and len(made.Shape.Solids) == 1 and not made.Notes and not near(made.Shape.Volume, volume)
            expect(good, f"{name}, {turn}: {made.Hardware} {made.Notes} {made.getStatusString()} constrained {sk.FullyConstrained}")


def plugged():
    """A slot with a soft plug, in the base and in the lid"""
    ways = [(gasket, side, closure) for closure in (kinds.SCREWS, kinds.LATCHES) for gasket in (2.0, 0.0) for side in ("Base", "Lid")]
    for gasket, side, closure in ways[int(os.environ.get("FIRST", 0)) :: int(os.environ.get("EVERY", 1))]:
        doc = App.newDocument("Plugged")
        sk = board_sketch(doc, 90, 60)
        doc.recompute()
        case = plain_case(doc, sk)
        case.Layout, case.NozzleDiameter, case.LayerHeight = boards.ALONE, 0.6, 0.3
        case.BoardToBottom, case.BoardToTray, case.SplitHeight = 8, 28, 24
        case.SideWallThickness, case.GasketThickness, case.Closure = 2.4, gasket, closure
        arrange.update(doc)
        part, other, tag = doc.getObject(side), doc.getObject("Lid" if side == "Base" else "Base"), f"plug in the {side}, gasket {gasket}, {case.Closure}"
        # Latches and hinge are on the long sides
        face, along, out = ("Front", V(1, 0, 0), V(0, -1, 0)) if closure == kinds.SCREWS else ("Right", V(0, 1, 0), V(1, 0, 0))
        frame = case.Frame * doc.getObject(face + "Plane").Placement
        wall = part.Shape.slice(along, 20)
        points = [v.Point for w in wall for v in w.Vertexes]
        front = max(q.dot(out) for q in points)
        heights = [q.z for q in points if q.dot(out) > front - 0.3]
        edge = max(heights) if side == "Base" else min(heights)
        x, y, _z = frame.inverse().multVec(along * 20 + out * front + V(0, 0, edge - 5 if side == "Base" else edge + 5))
        lines = openings.create(drawn(part, face, [(x, y - 0.8, 20, 1.6)]))
        lines.Style = site.PLUG
        arrange.update(doc)
        plug = doc.getObject("Plug")
        expect(plug is not None and all(o.isValid() for o in doc.Objects), f"{tag} {[(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]}")
        if not plug:
            continue
        expect(not lines.Notes, f"{tag}: notes {lines.Notes}")
        expect(len(plug.Shape.Solids) == 1 and len(part.Shape.Solids) == 1 and plug.Shape.common(part.Shape).Volume < 1e-3, f"{tag}: overlap {plug.Shape.common(part.Shape).Volume:.2f}")
        hit = [(o, plug.Shape.common(doc.getObject(o).Shape).Volume) for o in (other.Name, *(["Gasket"] if gasket else []))]
        # The gasket is drawn before its sealing lip is bent
        expect(all(v < (12 if o == "Gasket" and side == "Lid" else 0.02) for o, v in hit), f"{tag}: free of the others {hit}")
        named = {e for e in lines.Shape.ElementMap.values() if e.startswith("Face")}
        expect(len(named) == len(lines.Shape.Faces), f"{tag}: all faces have names")
        if os.environ.get("SAVE"):
            doc.saveAs(f"{os.environ['SAVE']}_{side}_{gasket:g}_{closure[:5]}.FCStd")
        App.closeDocument(doc.Name)


def flat_plugged():
    """Soft plugs in the bottom and the top"""
    doc = App.newDocument("FlatPlugged")
    sk = board_sketch(doc, 90, 60)
    doc.recompute()
    case = plain_case(doc, sk)
    case.Layout, case.BoardToBottom, case.BoardToTray, case.NozzleDiameter, case.LayerHeight = boards.ALONE, 10, 14, 0.6, 0.3
    arrange.update(doc)
    for body, face in ((doc.Base, "Bottom"), (doc.Lid, "Top")):
        x, y, _z = doc.getObject(face + "Plane").Placement.inverse().multVec(V(45, 30, 0))
        lines = openings.create(drawn(body, face, [(x - 10, y - 0.8, 20, 1.6)]))
        lines.Style = site.PLUG
        arrange.update(doc)
        bad = [(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]
        expect(not bad and not lines.Notes, f"plug in the {face}: {bad} {lines.Notes}")
        plug = next(o.getParentGeoFeatureGroup() for o in wall_features.loose_parts(doc) if o.Source == lines)
        hit = [n for n in ("Base", "Lid") if plug.Shape.common(doc.getObject(n).Shape).Volume > 1e-3]
        a, b = plug.Shape.BoundBox, body.Shape.BoundBox
        level = near(a.ZMin, b.ZMin, 1e-3) if face == "Bottom" else near(a.ZMax, b.ZMax, 1e-3)
        expect(not hit and level and len(body.Shape.Solids) == 1, f"plug in the {face}: in its place {hit} {a} {b}")
        named_faces = {e for e in lines.Shape.ElementMap.values() if e.startswith("Face")}
        expect(len(named_faces) == len(lines.Shape.Faces), f"plug in the {face}: all faces have names")
        expect(near(abs(lines.BracketBed.z), 1) and (lines.BracketBed.z > 0) == (face == "Bottom"), f"plug in the {face}: printed on its flange {lines.BracketBed}")


def antenna_jig():
    """A jig for a coil antenna on the lid and on a side wall, with its seal"""
    doc = App.newDocument("Antenna")
    sk = board_sketch(doc, 80, 56)
    doc.recompute()
    case = plain_case(doc, sk)
    case.NozzleDiameter, case.LayerHeight, case.BoardToBottom = 0.6, 0.3, 25
    arrange.update(doc)
    x, y, _z = doc.TopPlane.Placement.inverse().multVec(V(40, 28, 0))
    for body, face, at in ((doc.Lid, "Top", (x, y)), (doc.Base, "Front", (40, -10))):
        cut = openings.create(drawn(body, face, [(*at, 2.5)]))
        cut.CirclesAre = site.ANTENNA
        arrange.update(doc)
        bad = [(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]
        expect(not bad and not cut.Notes, f"{face}: {bad} {cut.Notes} {cut.Hardware}")
        jig, seal = (next(o.getParentGeoFeatureGroup() for o in wall_features.loose_parts(doc) if o.Source == cut and o.Part == part) for part in wall_features.LOOSE_PARTS)
        expect(jig.Label.startswith("Antenna jig") and seal.Label.startswith("Antenna seal"), f"{face}: {jig.Label}, {seal.Label}")
        hit = [n for n in ("Base", "Lid") for (q, most) in ((jig, 1e-3), (seal, 5)) if q.Shape.common(doc.getObject(n).Shape).Volume > most]
        a, b = jig.Shape.BoundBox, body.Shape.BoundBox
        outside = near(a.ZMin, b.ZMax + 0.6, 1e-3) if face == "Top" else near(a.YMax, b.YMin - 0.6, 1e-3)
        expect(not hit and outside and len(body.Shape.Solids) == 1, f"{face}: outside, in its place {hit} {a} {b}")
        for shape in (cut.Shape, jig.Shape, seal.Shape):
            faces = {e for e in shape.ElementMap.values() if "Face" in e}
            expect(len(faces) == len(shape.Faces), f"{face}: all faces have names")
    whole = jig.Shape.BoundBox.YLength
    expect(" turns for 433.92 MHz, 5 mm wide inside, 2.4 mm" in cut.Coil and "without a cover" in cut.Coil, cut.Coil)
    cut.OwnCoil, cut.CoilPitch = True, 3
    arrange.update(doc)
    expect(cut.isValid() and " 3 mm from turn" in cut.Coil and jig.Shape.BoundBox.YLength > whole, f"another pitch: {cut.Coil}")
    cut.OwnCoil = False
    cut.CoilWire = 2.2
    arrange.update(doc)
    expect(cut.isValid() and "2.2 mm thick" in cut.Hardware and "3.1 mm from turn" in cut.Coil, f"a thicker wire: {cut.Coil} {cut.Hardware}")
    cut.CoilWire = 1.5
    arrange.update(doc)
    expect(near(jig.Shape.BoundBox.YLength, whole, 1e-3), "without the own pitch")

    cut.JigHeldBy = site.SNAPPED
    arrange.update(doc)
    a, b = jig.Shape.BoundBox, body.Shape.BoundBox
    inside = a.YMax > b.YMin + 7 and a.YMin < b.YMin - 20 and jig.Shape.common(body.Shape).Volume < 1e-3 and 0.1 < seal.Shape.common(body.Shape).Volume < 12
    expect(cut.isValid() and inside and "screw" not in cut.Hardware and len(body.Shape.Solids) == 1, f"snapped in from inside: {a} {cut.Notes} {cut.Hardware}")
    for shape in (cut.Shape, jig.Shape, seal.Shape):
        faces = {e for e in shape.ElementMap.values() if "Face" in e}
        expect(len(faces) == len(shape.Faces), "all faces have names")
    cut.JigHeldBy = site.SCREWED
    arrange.update(doc)
    expect(near(jig.Shape.BoundBox.YLength, whole, 1e-3) and "screw" in cut.Hardware, "and with screws again")

    turns = lambda: float(cut.Coil.split()[0])
    alone = turns()
    cover = rain_cover.create(doc, doc.CaseAssembly)
    arrange.update(doc)
    inside, count = turns(), len(doc.Objects)
    expect(cover.isValid() and "inside a cover" in cut.Coil and inside < alone - 0.05, f"with a rain cover: {cut.Coil}, {alone} without")
    arrange.update(doc)
    expect(turns() == inside and not arrange.arrange_all(doc), "and it stays so")
    expect(len(doc.TopologicalSortedObjects) == len(doc.Objects), "no dependency cycles")
    group = cover.getParentGeoFeatureGroup()
    group.removeObjectsFromDocument()
    doc.removeObject(group.Name)
    arrange.update(doc)
    expect(turns() == alone, "without it again")
    cut.AntennaFrequency = 868.3
    arrange.update(doc)
    expect(cut.isValid() and not cut.Notes and turns() < alone / 2, f"another frequency: {cut.Coil}")
    cut.JigSeal = False
    arrange.update(doc)
    expect(not seal.Tip.InUse and jig.Tip.InUse and near(jig.Shape.BoundBox.YMax, body.Shape.BoundBox.YMin, 1e-3), "without a seal the jig is on the wall")
    count = len(doc.Objects)
    cut.CirclesAre = site.CUT
    arrange.update(doc)
    expect(not jig.Tip.InUse and cut.isValid(), "a jig that is not needed is out of use")
    cut.CirclesAre, cut.JigSeal = site.ANTENNA, True
    arrange.update(doc)
    expect(seal.Tip.InUse and len(doc.Objects) == count and all(o.isValid() for o in doc.Objects), "back again, with nothing added")
    path = os.path.join(tempfile.mkdtemp(), "antenna.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    doc.SketchCase.TopThickness = 3
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and len(doc.Objects) == count, "after opening the file again")


def crowded():
    """A slot with a plug where the tray was held"""
    ways = [(outline, size, wide) for outline in (False, True) for size in ("Fills the case", "As small as possible") for wide in (20, 34)]
    for outline, size, wide in ways[int(os.environ.get("FIRST", 0)) :: int(os.environ.get("EVERY", 1))]:
        doc = App.newDocument("Crowded")
        sk = board_sketch(doc, 80, 56)
        around = doc.addObject("Sketcher::SketchObject", "Around") if outline else None
        if outline:
            p = [V(-12, -12), V(92, -12), V(92, 68), V(-12, 68)]
            for i in range(4):
                around.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
        doc.recompute()
        case = plain_case(doc, sk)
        if outline:
            case.Outline = around
        case.NozzleDiameter, case.LayerHeight, case.TraySize = 0.6, 0.3, size
        case.SplitHeight, case.Closure = 36, kinds.SCREWS
        arrange.update(doc)
        before, tag = [case.ActualLength.Value, case.ActualWidth.Value], f"{'outline' if outline else 'board'}, {size}, {wide} mm"
        for face, along, out, at in (("Left", V(0, 1, 0), V(-1, 0, 0), 28), ("Front", V(1, 0, 0), V(0, -1, 0), 20)):
            # In the frame of the case, whose floor is at zero
            x, y, _z = doc.getObject(face + "Plane").Placement.inverse().multVec(along * at + V(0, 0, 21))
            lines = openings.create(drawn(doc.Base, face, [(x - wide / 2, y - 0.8, wide, 1.6)]))
            lines.Style = site.PLUG
            arrange.update(doc)
            bad = [(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]
            here = f"{tag}, {face}"
            expect(not bad, f"{here}: {bad}")
            if bad:
                break
            plug = next(o.getParentGeoFeatureGroup() for o in wall_features.loose_parts(doc) if o.Source == lines)
            hit = [n for n in ("Tray", "Base", "Lid") if plug.Shape.common(doc.getObject(n).Shape).Volume > 0.02]
            expect(not hit and "runs into" not in lines.Notes and "behind" not in lines.Notes, f"{here}: free of the rest {hit} {lines.Notes}")
            expect("no other place" not in case.Notes and "not enough room" not in case.Notes, f"{here}: held elsewhere; {case.Notes}")
            expect(doc.Tray.Shape.common(doc.Base.Shape).Volume < 0.02 and len(doc.Tray.Shape.Solids) == 1, f"{here}: the tray fits")
            expect(not arrange.arrange_all(doc), f"{here}: settled")
        expect(len(case.KeepClear) == 6, f"{tag}: the case knows both places")
        print(tag, "size", before, "to", [case.ActualLength.Value, case.ActualWidth.Value], case.TrayAt)
        if os.environ.get("SAVE"):
            doc.saveAs(f"{os.environ['SAVE']}_{int(outline)}_{size[:2]}_{wide}.FCStd")
        for o in [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), openings.Openings)]:
            doc.removeObject(o.Name)
        arrange.update(doc)
        expect(not case.KeepClear and case.isValid(), f"{tag}: back to how it was")
        App.closeDocument(doc.Name)


def ready_made():
    """Components on planes and faces of a case, and moved there"""
    doc, case, made = component_doc("Presets")
    expect(made.isValid() and made.Style == site.BEVELLED, "a preset on a plane")
    # The posts are where the display's holes are, also seen from outside
    presets.place(made.Sketch, degrees=0)
    presets.apply(made, 'OLED 0.96" 128 x 64 (4 pins, GME12864)')
    doc.recompute()
    at = sorted((round(g.Center.x, 2), round(g.Center.y, 2)) for g in made.Sketch.Geometry if g.TypeId == "Part::GeomCircle")
    expect(at == [(-11.75, -14.0), (-11.75, 9.8), (11.75, -14.0), (11.75, 9.8)], f"mounting holes {at}")
    expect(near(made.MaxPostLength.Value, 1.6) and near(made.PostHeight.Value, 1.6), "a display is right behind its opening")

    # On a wall, at the board's edge; the position follows the board
    port = presets.create(doc.RightOutline)
    arrange.update(doc)
    x, y = presets.position(port.Sketch)
    expect(port.isValid() and near(x, 50) and near(y, -1.58), f"a socket under the board's edge: {x}, {y}")
    for key, value in (("BoardToBottom", 50), ("SideWallThickness", 3), ("Closure", kinds.SPRINGS), ("BottomThickness", 2)):
        setattr(case, key, value)
        arrange.update(doc)
        z = case.BoardToBottom.Value - 1.58
        wall = doc.RightPlane.Placement.Base.x
        line = Part.makeLine(V(wall - 1.9, 50, z), V(wall + 1, 50, z))
        expect(all(o.isValid() for o in doc.Objects) and port.Shape.common(line).Length < 1e-6, f"after {key} = {value}")
    presets.place(port.Sketch, x=30)
    arrange.update(doc)
    presets.apply(port, "USB-A socket")
    arrange.update(doc)
    expect(port.isValid() and near(presets.position(port.Sketch)[0], 30), "another preset stays in its place")

    # From faces: on a board case they are taken for the plane there
    face = named(doc.Lid.Tip.Shape, "Top")
    light = presets.create(doc.Lid, face, "LED 5 mm")
    arrange.update(doc)
    expect(light.isValid() and light.Sketch.AttachmentSupport[0][0] == doc.TopPlane, "a face stands for its plane")
    floor = named(doc.Base.Tip.Shape, "Outer_Left")
    again = presets.create(doc.Base, floor, "Button or switch with 12 mm thread")
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and doc.Base.Tip == again and again.BaseFeature == port, "several in a row")
    path = os.path.join(tempfile.mkdtemp(), "presets.FCStd")
    label = made.Name
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    made = doc.getObject(label)
    presets.apply(made, "LCD 16 x 2 characters")
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and "4 screws M2," in made.Hardware, "after reopening")
    expect(supports.support(doc.Tray, "Face1") is None and supports.support(doc.Outline) is None, "not on other things")

    # A case around an outline, which has no planes of its own
    doc = App.newDocument("PresetsOutline")
    sk = rectangle(doc, 90, 60)
    doc.recompute()
    case = plain_case(doc, sk)
    case.InsideHeight, case.SplitHeight = 60, 45
    arrange.update(doc)
    for name in ("Outer_g1", "Outer_g2", "Outer_g3", "Outer_g4", "Bottom"):
        face = named(doc.Base.Tip.Shape, name)
        o = presets.create(doc.Base, face, "LED 5 x 2 mm")
        arrange.update(doc)
        flat = name == "Bottom" or abs(o.Sketch.Placement.Rotation.multVec(V(1, 0, 0)).z) < 1e-6
        expect(o.isValid() and flat and not o.Notes, f"on {name}: level {flat} {o.Notes}")


def rain_covers():
    doc = App.newDocument()
    part = doc.addObject("App::Part", "Thing")
    body = doc.addObject("PartDesign::Body", "Block")
    part.addObject(body)
    box = body.newObject("PartDesign::AdditiveBox", "Box")
    box.Length, box.Width, box.Height = 60, 40, 30
    part.Placement = App.Placement(V(5, 0, 100), App.Rotation(V(1, 0, 0), 90))  # its height is along -Y
    doc.recompute()
    cover = rain_cover.create(doc, part)
    doc.recompute()
    group = cover.getParentGeoFeatureGroup()
    feature = next(o for o in doc.Objects if o.Name == "CoverShell")
    cut = next(o for o in doc.Objects if o.Name == "PartsWithSlots")

    def shape(obj):
        return Part.getShape(obj)

    def size(obj):
        box = shape(obj).BoundBox
        return [round(v, 1) for v in (box.XLength, box.YLength, box.ZLength)]

    expect(cover.isValid() and feature.isValid(), f"cover {cover.Size} {cover.Notes} {cover.getStatusString()}")
    expect(size(group) == [65.2, 35.2, 41.2] and near(shape(group).BoundBox.ZMin, 100, 0.02), f"over a part that is turned {size(group)}")
    expect(shape(group).common(shape(part)).Volume < 1e-3, "around it")
    names = {name.split(";")[0] for name in feature.Shape.ElementMap}
    expect({"Top", "Ceiling", "Bottom", "Outer_0", "Inner_90"} <= names, f"names {sorted(names)[:8]}")
    box.Length = 90
    doc.recompute()
    expect(size(group)[0] == 95.2, f"follows a feature inside the part {size(group)}")
    part.Placement.Base = V(50, 0, 0)
    doc.recompute()
    expect(near(shape(group).BoundBox.XMin, 47.4, 0.02), "follows the part's place")
    cover.setExpression("Clearance", "NozzleDiameter * 5")
    doc.recompute()
    expect(size(group)[0] == 97.2, "formula")

    # Along an edge in the part, that is Y in the document
    edge = next(i for i, e in enumerate(box.Shape.Edges, 1) if abs(e.tangentAt(0).z) > 0.9)
    cover.Direction = (box, [f"Edge{edge}"])
    doc.recompute()
    expect(cover.isValid() and near(cover.EntityHeight.Value, 30) and size(group) == [97.2, 31.2, 47.2], f"along {rain_cover.direction_text(cover)} {size(group)} {cover.getStatusString()}")
    back = shape(group).BoundBox.YMax
    cover.Reversed = True
    doc.recompute()
    expect(near(back - shape(group).BoundBox.YMax, 1.2, 0.02), f"from the other side {back} {shape(group).BoundBox}")
    sketch = doc.addObject("Sketcher::SketchObject", "Way")
    sketch.addGeometry(Part.LineSegment(V(0, 0), V(10, 10)))
    cover.Reversed, cover.Direction = False, (sketch, [""])
    doc.recompute()
    expect(cover.isValid() and cover.Frame.Rotation.multVec(V(0, 0, 1)).isEqual(V(1, 1, 0).normalize(), 1e-6), f"along a sketch line {cover.getStatusString()}")
    cover.Direction = None

    # Slots
    cover.FitStyle, cover.CoveragePercent = "Snap", 60
    doc.recompute()
    expect(cover.isValid() and cover.Snaps == 2 and 0 < shape(body).Volume - shape(cut).Volume < 200, f"slots {shape(body).Volume - shape(cut).Volume:.1f}")
    expect(shape(cut).common(shape(feature)).Volume < 1e-3 and shape(cut).cut(shape(part)).Volume < 1e-3, "in a copy, in place")
    cover.CoveragePercent = 100
    doc.recompute()
    expect(cover.isValid() and not cut.Shape.Solids, "none at the bottom")
    build_on(doc.getObject("Cover"), "Outer_0")
    doc.recompute()
    cover.RainHat = cover.RainLip = True
    box.Width = 50
    doc.recompute()
    expect(all(o.isValid() for o in doc.Objects), f"with a hat, a lip and more features {[o.Name for o in doc.Objects if not o.isValid()]}")

    expect(near(cover.HatWall.Value, 0.8), "hat walls of two nozzle widths")
    thin = shape(group).Volume
    cover.HatWall = 1.6
    cover.setExpression("HatWall", None)
    cover.HatWall = 1.6
    doc.recompute()
    expect(cover.isValid() and shape(group).Volume > thin + 500, "thicker hat walls")
    hooded = shape(group).Volume
    cover.SnapHoods = False
    doc.recompute()
    expect(cover.isValid() and 20 < hooded - shape(group).Volume < 1000 and cover.Proxy.shown(cover)["SnapHoods"], f"covers over the snaps {hooded - shape(group).Volume:.0f}")

    volume = shape(group).Volume
    path = os.path.join(tempfile.mkdtemp(), "cover.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    doc.Box.Length = 80
    doc.recompute()
    doc.Box.Length = 90
    doc.recompute()
    expect(near(Part.getShape(doc.RainCover).Volume, volume, 0.5), "the same after saving")

    # A case with its assembly
    doc = App.newDocument()
    case = sketch_case.create_for_batteries(doc)
    case.Closure = kinds.LATCHES
    arrange.update(doc)
    cover = rain_cover.create(doc, case.getParentGeoFeatureGroup())
    cover.FitStyle, cover.CoveragePercent = "Snap", 70
    arrange.update(doc)
    expect(cover.isValid() and cover.Snaps, f"over a battery case {cover.Size}, {cover.Snaps} snaps {cover.Notes} {cover.getStatusString()}")
    before = cover.CoverShape.BoundBox.XLength
    case.BatteryType = "C"
    arrange.update(doc)
    expect(cover.isValid() and abs(cover.CoverShape.BoundBox.XLength - before) > 1, f"follows its parameters {cover.Size}")


def edged():
    """Fillets and chamfers around the case, and sketches on its faces"""
    doc = App.newDocument("Edges")
    sk = rectangle(doc, 80, 50)
    doc.recompute()
    case = plain_case(doc, sk)
    arrange.update(doc)
    before = doc.Base.Shape.Volume, doc.Lid.Shape.Volume
    expect(not case.Proxy.shown(case)["BaseEdgeSize"] and not case.Proxy.shown(case)["LidEdgeSize"], "no sizes for sharp edges")
    case.BaseEdge, case.LidEdge = "Chamfer", "Fillet"
    case.LidEdgeSize = 2
    arrange.update(doc)
    expect(case.Proxy.shown(case)["BaseEdgeSize"] and case.Proxy.shown(case)["LidEdgeSize"], "sizes for the others")
    lost = [a - b.Shape.Volume for a, b in zip(before, (doc.Base, doc.Lid))]
    expect(near(lost[0], 135, 5) and near(lost[1], 232, 12) and not case.Notes, f"both edges are cut {lost} {case.Notes}")
    known = [n.split(";")[0] for part in (case.BaseShape, case.LidShape) for n in part.ElementMap if "Edge_" in n and "__" not in n]
    expect({"BottomEdge_g1", "TopEdge_g3"} <= set(known), f"they have names {known}")
    built = [(doc.Base.Tip, *build_on(doc.Base, n)[1:], n) for n in ("Outer_g1", "Bottom")]
    arrange.update(doc)
    for key, value in (("GasketThickness", 1.6), ("Closure", kinds.LATCHES), ("SplitHeight", 9), ("BaseEdge", "Fillet"), ("CornerRadius", 3), ("BaseEdgeSize", 1.6),
                       ("Closure", kinds.SCREWS), ("LidEdge", "Sharp"), ("LidScrewPlaces", kinds.SCREWS_INSIDE), ("Closure", kinds.COVER), ("Closure", kinds.SNAP)):
        setattr(case, key, value)
        arrange.update(doc)
        bad = [n for _tip, sketch, pad, n in built if not (sketch.isValid() and pad.isValid()) or "?" in str(sketch.AttachmentSupport)]
        expect(case.isValid() and not bad, f"after {key} = {value} {bad or ''} {case.getStatusString()}")
    case.Closure = kinds.OPEN
    expect(not case.Proxy.shown(case)["LidEdge"] and case.Proxy.shown(case).get("BaseEdge", True), "without a lid only the base has one")
    case.BaseEdgeSize = 0
    arrange.update(doc)
    expect(case.isValid(), "no size, no edge")

    cells = sketch_case.create_for_batteries(doc)
    cells.BaseEdge = cells.LidEdge = "Chamfer"
    arrange.update(doc)
    expect(cells.isValid() and not cells.Notes, f"a battery case {cells.Notes}")
    cells.LidEdgeSize = 9
    arrange.update(doc)
    expect(cells.isValid() and "around the top is limited to" in cells.Notes, f"says so if it is limited: {cells.Notes}")

    sk = board_sketch(doc, 70, 50)
    board = plain_case(doc, sk)
    arrange.update(doc)
    whole = board.BaseShape.Volume, board.LidShape.Volume
    board.BaseEdge = board.LidEdge = "Fillet"
    arrange.update(doc)
    expect(board.isValid() and board.BaseShape.Volume < whole[0] - 30 and board.LidShape.Volume < whole[1] - 30, f"a board case {board.Notes}")


def held_components():
    """Components on the walls: snaps, bracket, following changes, and what may be selected"""
    doc = App.newDocument("Holders")
    sk = board_sketch(doc, 90, 60)
    screen = doc.addObject("Part::Feature", "Screen")
    screen.Shape = Part.makeBox(27, 27, 1.6).fuse(Part.makeBox(26, 19, 3.2, V(0.5, 4, 1.6)))
    screen.Placement = App.Placement(V(30, 15, 60), App.Rotation())
    sensor = doc.addObject("Part::Box", "Sensor")
    sensor.Length, sensor.Width, sensor.Height = 15, 25, 8
    sensor.Placement = App.Placement(V(20, -40, 10), App.Rotation())
    doc.recompute()
    case = plain_case(doc, sk)
    case.Layout = boards.ALONE
    case.NozzleDiameter, case.LayerHeight, case.BoardToBottom, case.BoardToTray = 0.6, 0.3, 40, 25
    arrange.update(doc)
    face = lambda obj, out: next(f"Face{i}" for i, f in enumerate(obj.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).dot(out) > 0.999 and f.CenterOfMass.dot(out) > max(q.CenterOfMass.dot(out) for q in obj.Shape.Faces) - 1e-3)
    good = lambda: [(o.Name, o.getStatusString()) for o in doc.Objects if not o.isValid()]

    on_lid = component_holder.create([(screen, [face(screen, V(0, 0, 1))]), (doc.TopPlane, [""])])
    on_lid.GapToWall, on_lid.WallOpening = 1, component.WINDOW
    arrange.update(doc)
    copy = doc.ComponentCopy
    expect(not good() and not on_lid.Notes and on_lid.Side == "Lid", f"a screen in the lid {good()} {on_lid.Notes} {on_lid.How}")
    a, b = copy.Shape.BoundBox, doc.Lid.Shape.BoundBox
    expect(near(b.ZMax - a.ZMax, case.TopThickness.Value + 1, 1e-3) and copy.Shape.common(doc.Lid.Shape).Volume < 1e-3, f"in its place {a}")
    expect(near(a.XMin, 30, 1e-3) and near(a.YMin, 15, 1e-3), "above where it is in the document")
    expect(len(set(on_lid.Shape.ElementMap.values())) >= len(on_lid.Shape.Faces) and copy in doc.CaseAssembly.Group, "with names for its faces")
    screen.Placement.Base.x += 5
    doc.recompute()
    expect(near(copy.Shape.BoundBox.XMin, 35, 1e-3), "it follows the component")
    sk.setDatum("Length", App.Units.Quantity("110 mm"))
    arrange.update(doc)
    expect(not good() and not on_lid.Notes, f"and the case {good()} {on_lid.Notes}")

    inner = face_at(doc.Base.Tip, V(0, 1, 0), lambda f: f.CenterOfMass.y < 5 and f.Area > 200)
    on_wall = component_holder.create([(doc.Base, [inner]), (sensor, [face(sensor, V(0, 0, 1)), face(sensor, V(0, 1, 0))])])
    expect(on_wall.Wall[0] == doc.FrontPlane, f"the inside of a wall counts as its plane {on_wall.Wall}")
    arrange.update(doc)
    other = doc.ComponentCopy001.Shape
    box = other.BoundBox
    expect(not good() and near(box.YLength, 8, 1e-3) and near(box.ZLength, 25, 1e-3) and other.common(doc.Base.Shape).Volume < 1e-3, f"a sensor on the front {good()} {box} {on_wall.Notes}")
    expect("upper side" in on_wall.Notes and "snaps" in on_wall.How, f"its plug is free: {on_wall.How} {on_wall.Notes}")
    on_wall.Faces, on_wall.MoveY = (sensor, [face(sensor, V(0, 0, 1))]), -4
    arrange.update(doc)
    expect(not good() and not on_wall.Notes and len(on_wall.Room) == 3, f"without that it has all stops {on_wall.Notes}")
    second = component_holder.create([(sensor, [face(sensor, V(0, 0, 1))]), (doc.FrontPlane, [""])])
    second.MoveY = -4
    arrange.update(doc)
    expect("runs into the Sensor" in second.Notes, f"two at the same place: {second.Notes} {second.getStatusString()}")
    second.MoveX = 40
    arrange.update(doc)
    expect(second.isValid() and not second.Notes, f"side by side: {second.Notes} {second.getStatusString()}")
    doc.Base.removeObject(second)  # as deleting it in the tree does
    doc.removeObject(second.Name)
    arrange.update(doc)
    on_wall.setExpression("MoveY", "-Sensor.Width / 10 - 4 mm")
    was = doc.ComponentCopy001.Shape.BoundBox.ZMin
    arrange.update(doc)
    expect(not good() and near(doc.ComponentCopy001.Shape.BoundBox.ZMin, was - 2.5, 1e-3), f"a formula moves it {good()}")

    on_wall.HeldBy = component.BRACKET
    arrange.update(doc)
    bar = next(o for o in wall_features.loose_parts(doc) if o.Source == on_wall)
    body = bar.getParentGeoFeatureGroup()
    clash = [n for n, q in (("base", doc.Base.Shape), ("sensor", doc.ComponentCopy001.Shape)) if body.Shape.common(q).Volume > (1e-3 if n == "base" else 60)]
    expect(not good() and body.Label.startswith("Bracket") and "2 screws M2" in on_wall.Hardware and not clash, f"a bracket {body.Label}: {on_wall.Hardware} {clash}")
    names = [q.name for q in printing.pieces(case)[0]]
    expect(body.Label in names and not any("in the case" in n for n in names), f"to print: {names}")
    on_wall.HeldBy = component.SNAPS
    arrange.update(doc)
    expect(not bar.InUse and not good(), "not needed with snaps")

    sort = component_holder.sort_out
    side = [face(sensor, V(0, 0, 1))]
    expect(sort([(sensor, side), (doc.TopPlane, [])]) and sort([(doc.TopPlane, []), (sensor, side)]), "in any order")
    expect(not sort([(sensor, ["Edge1"]), (doc.TopPlane, [])]) and not sort([(sensor, side), (screen, side)]) and not sort([(sensor, side)]), "other things will not do")
    expect(not sort([(doc.Base, side), (doc.TopPlane, [])]), "nor a part of a case")
    group = doc.addObject("App::Part", "Module")
    pins = doc.addObject("Part::Box", "Pins")
    pins.Length, pins.Width, pins.Height = 10, 2.5, 6
    pins.Placement = App.Placement(V(22, -38, 4), App.Rotation())
    group.addObjects([sensor, pins])
    doc.recompute()
    on_wall.Faces = on_wall.Faces
    arrange.update(doc)
    expect(on_wall.Whole == group and near(doc.ComponentCopy001.Shape.BoundBox.YLength, 14, 1e-3), f"with its group {on_wall.Whole.Name} {doc.ComponentCopy001.Shape.BoundBox}")
    on_wall.WithGroup = False
    arrange.update(doc)
    expect(on_wall.Whole == sensor and not good(), "or without it")

    path = os.path.join(tempfile.mkdtemp(), "holders.FCStd")
    whole = on_lid.Shape.Volume
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    doc.Sensor.Width = 20
    arrange.update(doc)
    expect(all(o.isValid() for o in doc.Objects) and near(doc.ComponentCopy001.Shape.BoundBox.ZLength, 20, 1e-3) and near(doc.ComponentHolder.Shape.Volume, whole, 1), "saved and opened again, it still works")
    for name in ("ComponentHolder001", "ComponentHolder"):
        doc.removeObject(name)
    arrange.update(doc)
    left = [o.Name for o in doc.Objects if o.Name.startswith(("ComponentCopy", "Bracket", "Holder"))]
    expect(not left and all(o.isValid() for o in doc.Objects), f"what belongs to them goes with them {left}")


def notched():
    """Openings and holders on the walls of a notch in the outline, which are outside faces like any other."""
    doc = App.newDocument("NotchTest")
    ell = doc.addObject("Sketcher::SketchObject", "Ell")
    corners = [V(0, 0), V(100, 0), V(100, 40), V(40, 40), V(40, 100), V(0, 100)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        ell.addGeometry(Part.LineSegment(a, b))
    doc.recompute()
    case = plain_case(doc, ell)
    case.InsideHeight, case.SplitHeight, case.Closure = 40, 30, kinds.SCREWS
    arrange.update(doc)
    base, wall = doc.Base, case.SideWallThickness.Value
    walls = {"front": (V(0, -1, 0), -wall, V(60, -wall, 15)), "notch": (V(0, 1, 0), 40 + wall, V(70, 40 + wall, 15)), "inside": (V(0, 1, 0), 0.0, V(60, 0, 15))}
    for name, (out, y, middle) in walls.items():
        sketch = base.newObject("Sketcher::SketchObject", "Holes")
        sketch.AttachmentSupport = [(base.Tip, face_at(base.Tip, out, lambda f: abs(f.CenterOfMass.y - y) < 0.05 and f.Area > 200))]
        sketch.MapMode = "FlatFace"
        doc.recompute()
        at = sketch.Placement.inverse().multVec(middle)
        for x in (-8, 8):
            sketch.addGeometry(Part.Circle(V(at.x + x, at.y, 0), V(0, 0, 1), 1.6))
        obj = openings.create(sketch)
        outer, inward = (middle - out * wall, out) if name == "inside" else (middle, out * -1)
        hole = outer + V(8, 0, 0)

        def material(style):
            """Where it is along the hole's axis, from the outside."""
            obj.CirclesAre, obj.Style = site.CUT, style
            arrange.update(doc)
            line = obj.Shape.common(Part.makeLine(hole - inward, hole + inward * (wall + 1)))
            return sorted(round((v.Point - hole).dot(inward), 2) for v in line.Vertexes)

        skin = material(site.SKIN)
        expect(obj.isValid() and skin == [0.0, 0.4], f"{name}: the skin is outside {skin} {obj.getStatusString()}")
        material(site.BEVELLED)
        edge = [obj.Shape.isInside(hole + V(0, 0, 2.3) + inward * deep, 1e-6, True) for deep in (0.05, wall - 0.05)]
        expect(edge == [False, True], f"{name}: the bevel too {edge}")
        obj.CirclesAre, obj.Style, obj.PostHeight = site.POSTS, site.OPEN, 5
        arrange.update(doc)
        added = obj.Shape.cut(obj.BaseFeature.Shape)
        expect(obj.isValid() and added.Volume > 20 and (added.BoundBox.Center - outer).dot(inward) > wall, f"{name}: posts are inside {obj.getStatusString()}")
        base.removeObject(obj)
        for o in (obj, sketch):
            doc.removeObject(o.Name)
        arrange.update(doc)
    sensor = doc.addObject("Part::Box", "Sensor")
    sensor.Length, sensor.Width, sensor.Height = 20, 5, 12
    sensor.Placement = App.Placement(V(60, 30, 10), App.Rotation())
    doc.recompute()
    wall_face = face_at(base.Tip, V(0, 1, 0), lambda f: abs(f.CenterOfMass.y - 40 - wall) < 0.05 and f.Area > 200)
    holder = component_holder.create([(sensor, [face_at(sensor, V(0, 1, 0), lambda f: True)]), (base.Tip, [wall_face])])
    arrange.update(doc)
    box = holder.ComponentShape.BoundBox
    expect(holder.isValid() and near(box.YMax, 40, 1e-3), f"a component goes on the inside of that wall {box} {holder.getStatusString()} {holder.Notes}")
    App.closeDocument(doc.Name)


def limits():
    """Values that are far off, given by a formula or in the Data tab, and what is left when something is deleted."""
    doc = App.newDocument("LimitTest")
    board = board_sketch(doc, 70, 50)
    doc.recompute()
    case = plain_case(doc, board)
    arrange.update(doc)
    case.HingeSide, case.ExitSide, case.FastenerCount, case.BatteryCount = -1, -1, -2, 0
    expect((case.HingeSide, case.ExitSide, case.FastenerCount, case.BatteryCount) == (0, 0, 0, 1), "whole numbers stay in their limits")
    case.BatteryCount = 2
    case.Closure = kinds.CLIPS
    expect(case.Proxy.enabled(case)["SnapEngagement"], "the snap engagement is for the tray too")
    case.Connections = "Tabs through the floor" if "Tabs through the floor" in case.getEnumerationsOfProperty("Connections") else case.Connections
    before = case.Connections
    case.Layout = boards.ONE_LID
    between = case.Connections
    case.Layout = boards.STACKED
    expect(before != between and case.Connections == before, f"the connections come back with the layout: {before}, {between}, {case.Connections}")
    case.Layout = boards.ONE_LID
    case.Connections = case.getEnumerationsOfProperty("Connections")[-1]
    chosen = case.Connections
    case.Layout = boards.STACKED
    expect(case.Connections == chosen, "but not in place of what was chosen since")
    case.Connections = before
    arrange.update(doc)
    expect(case.isValid(), f"valid {case.getStatusString()}")

    second = plain_case(doc, rectangle(doc, 60, 40))
    second.Closure, second.FastenerCount = kinds.LATCHES, 2
    arrange.update(doc)
    clip = joints.structure(second).bodies["Clip"]
    expect(clip.Label.startswith("Latch"), f"the latch of a second case is called that: {clip.Label}")
    second.Closure, second.HingeStyle, second.FastenerCount = kinds.HINGE_SCREWS, "Hooks", 9
    for name, value in (("GasketThickness", 20), ("FitClearance", 3)):
        usual = getattr(second, name).Value
        setattr(second, name, value)
        doc.recompute()
        text = second.getStatusString()
        expect(second.isValid() or text.endswith((".", ")")) and "sizes" in text or "mm" in text, f"{name} {value}: {text}")
        setattr(second, name, usual)
    arrange.update(doc)
    expect(second.isValid(), "and back")

    sketch = drawn(doc.Base, "Front", [(0, 0, 8, 4)])
    hole = openings.create(sketch)
    arrange.update(doc)
    doc.removeObject(sketch.Name)
    doc.recompute()
    expect("sketch" in hole.getStatusString() and "gone" in hole.getStatusString(), f"openings without their sketch: {hole.getStatusString()}")
    parts = [o.Tip for o in joints.structure(case).bodies.values() if o.Tip.Proxy.__class__.__name__ == "PartFeature"]
    doc.removeObject(case.Name)
    doc.recompute()
    texts = {o.getStatusString() for o in parts if not o.isValid()}
    expect(texts and all("gone" in text for text in texts), f"parts without their case: {texts}")
    App.closeDocument(doc.Name)


def face_at(obj, normal, wanted):
    return next(f"Face{i}" for i, f in enumerate(obj.Shape.Faces, 1) if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).dot(normal) > 0.999 and wanted(f))


if started(__file__):
    run_parts({"basics": basics, "closures": clips_and_screws, "latches": latches, "notes": notes, "keys": panel_keys, "springs": springs, "shared": shared_closures, "names": names, "battery_names": battery_names, "recovery": recovery, "older_file": older_file, "usual": usual_closure, "sources": sources, "batteries": battery_cases, "battery_sketches": battery_sketches, "boards": board_cases, "fastened": fastened, "inside": inside, "defaults": own_defaults, "beside": beside, "alone": alone, "upright": upright, "standing": standing, "shaped": shaped, "openings": cut_open, "openings_others": cut_others, "held": held_down, "plugged": plugged, "flat_plugged": flat_plugged, "antenna": antenna_jig, "holders": held_components, "crowded": crowded, "presets": ready_made, "components": every_component, "library": own_components, "covers": rain_covers, "edges": edged, "notched": notched, "limits": limits})
