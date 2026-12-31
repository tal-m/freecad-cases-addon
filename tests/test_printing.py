# SPDX-License-Identifier: MIT
"""Export for printing.  Run with freecadcmd; PART=closures,styles,boards,loose,covers,files; FIRST and EVERY pick some of the cases"""

import os
import sys
import tempfile
import traceback
import zipfile
from xml.etree import ElementTree

import FreeCAD as App
import Part

from freecad.snapfitcase import closures, joints, openings, printing, rain_cover, sketch_case, wall_features
from freecad.snapfitcase.geometry import boards, cutouts
from freecad.snapfitcase.geometry.solids import DOWN, UP

V = App.Vector
NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
failures = 0


def expect(ok, text):
    global failures
    failures += not ok
    print("ok  " if ok else "FAIL", text, flush=True)


def some(items):
    return list(items)[int(os.environ.get("FIRST", 0)) :: int(os.environ.get("EVERY", 1))]


def hanging(shape, up):
    """(area that hangs over at more than 45 degrees above the bed, area on the bed)"""
    low = min(v.Point.dot(up) for v in shape.Vertexes)
    over = flat = 0.0
    for f in shape.Faces:
        points, facets = f.tessellate(0.1)
        for t in facets:
            a, b, c = (points[i] for i in t)
            normal = (b - a).cross(c - a)
            area = normal.Length / 2
            if area < 1e-9:
                continue
            if normal.normalize().dot(up) < -0.72:
                if max(q.dot(up) for q in (a, b, c)) < low + 0.02:
                    flat += area
                else:
                    over += area
    return over, flat


def outline(doc, a=70, b=50, holes=False):
    sk = doc.addObject("Sketcher::SketchObject", "Outline")
    p = [V(0, 0), V(a, 0), V(a, b), V(0, b)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    for x, y in ((3.5, 3.5), (a - 3.5, 3.5), (a - 3.5, b - 3.5), (3.5, b - 3.5)) if holes else ():
        sk.addGeometry(Part.Circle(V(x, y), UP, 1.6))
    doc.recompute()
    return sk


def new_case(name, holes=False, **values):
    doc = App.newDocument(name)
    case = sketch_case.create(doc, outline(doc, 110, 60, holes))
    for key, value in values.items():
        setattr(case, key, value)
    joints.update(doc)
    return doc, case


def well_laid(found, tag):
    """Each part has less hanging over than on any other of its six sides, or almost nothing"""
    for q in found:
        box = q.shape.optimalBoundingBox(False)
        over, flat = hanging(q.shape, UP)
        others = {n: hanging(q.shape, up) for n, up in dict(turned=DOWN, x=V(1, 0, 0), y=V(0, 1, 0), left=V(-1, 0, 0), back=V(0, -1, 0)).items()}
        best = min(others.values())[0]
        good = over < best + 15 and flat > 3 and max(abs(box.XMin), abs(box.YMin), abs(box.ZMin)) < 1e-3
        expect(good, f"{tag}: {q.count} x {q.name}, {over:.0f} mm2 hang over, {flat:.0f} on the bed; other sides {[round(o[0]) for o in others.values()]}")


def names(found):
    return sorted(q.name for q in found)


def by_closure():
    for closure in some(closures.CLOSURES):
        doc, case = new_case("Closure", Closure=closure, GasketThickness=2)
        found, notes = printing.pieces(case)
        want = {"Base"} | ({"Lid"} if case.Proxy.uses(case, "Lid") else set()) | ({"Gasket"} if case.Proxy.uses(case, "Gasket") else set())
        want |= {case.Proxy.clip_name(case)} - {None}
        expect(set(names(found)) == want and not notes, f"{closure}: {names(found)} {notes}")
        expect([q.name for q in found if q.soft] == [n for n in ["Gasket"] if n in want], f"{closure}: only the gasket is soft")
        well_laid([q for q in found if not q.soft], closure)
        App.closeDocument(doc.Name)
        if closure == closures.COVER:
            doc, case = new_case("Drawer", Closure=closure, BareSide=closures.SIDE)
            well_laid(printing.pieces(case)[0], "drawer")
            App.closeDocument(doc.Name)


def styles():
    for style, over in some([(s, t) for s in ("Flat", "Pull lip", "Draw latch") for t in (False, True)]):
        doc, case = new_case("Latch", Closure=closures.LATCHES, LatchStyle=style, FlipLatches=over, FastenerCount=2)
        found, notes = printing.pieces(case)
        latch = next(q for q in found if q.name == "Latch")
        solids = 2 if style == "Draw latch" else 1
        expect(latch.count == len(case.ClipPlacements) > 1 and len(latch.shape.Solids) == solids and not notes, f"{style}, {over}: {latch.count} latches of {len(latch.shape.Solids)} solids")
        well_laid(found, f"{style}, turned over {over}")
        App.closeDocument(doc.Name)


def by_layout():
    ways = [dict(Layout=boards.STACKED), dict(Layout=boards.ONE_LID), dict(Layout=boards.ALONE)]
    ways += [dict(Layout=boards.TWO_LIDS, BatteryLidType=kind) for kind in sketch_case.BATTERY_LIDS]
    for values in some(ways):
        doc, case = new_case("Board", holes=True, **values)
        found, _notes = printing.pieces(case)
        expect(("Battery tray" in names(found) or "Tray" in names(found)) == (case.Layout == boards.STACKED), f"{values}: {names(found)}")
        expect(sum(n.startswith("Spacer") for n in names(found)) == len(case.SpacersShape.Solids), "all spacers")
        expect(("Battery lid" in names(found)) == (case.Layout == boards.TWO_LIDS), "the battery lid")
        well_laid(found, " ".join(values.values()))
        App.closeDocument(doc.Name)


def drawn(body, face, shapes):
    sk = body.newObject("Sketcher::SketchObject", face + "Sketch")
    sk.AttachmentSupport, sk.MapMode = [(body.Document.getObject(face + "Plane"), "")], "FlatFace"
    for q in shapes:
        if len(q) == 3:
            sk.addGeometry(Part.Circle(V(*q[:2], 0), UP, q[2]))
        else:
            x, y, w, h = q
            p = [V(x, y), V(x + w, y), V(x + w, y + h), V(x, y + h)]
            for i in range(4):
                sk.addGeometry(Part.LineSegment(p[i], p[(i + 1) % 4]))
    body.Document.recompute()
    return sk


def loose():
    doc, case = new_case("Loose", Closure=closures.SCREWS, InsideHeight=45, SplitHeight=36)
    kinds = [("Front", [(20, 14, 1.1), (50, 14, 1.1)], dict(CirclesAre=cutouts.HOLD)), ("Right", [(25, 14, 2.5)], dict(CirclesAre=cutouts.RELIEF))]
    kinds += [("Bottom", [(20, -30, 1.1), (50, -30, 1.1)], dict(CirclesAre=cutouts.HOLD)), ("Back", [(-45, 27, 20, 1.6)], dict(Style=cutouts.PLUG))]
    kinds += [("Left", [(-25, 20, 2.5)], dict(CirclesAre=cutouts.ANTENNA, AntennaFrequency=868.3))]
    for face, shapes, values in kinds:
        cut = openings.create(drawn(doc.Base, face, shapes))
        for key, value in values.items():
            setattr(cut, key, value)
        joints.update(doc)
        expect(cut.isValid(), f"{face}: {cut.getStatusString()}")
    found, _notes = printing.pieces(case)
    expect([sum(n.startswith(k) for n in names(found)) for k in ("Bracket", "Clamp", "Plug", "Antenna jig")] == [2, 1, 1, 1], f"{names(found)}")
    expect([q.name for q in found if q.soft] == ["Plug", "Antenna seal"], "the plug and the seal are soft")
    path = os.path.join(tempfile.mkdtemp(), "plug.3mf")
    printing.save(printing.collect([case])[1], path)
    expect(read(path)[0] == {"Plug": 1, "Antenna seal": 1}, "and in the file for soft parts")
    well_laid(found, "loose parts")
    wall_features.loose_parts(doc)[0].Source.CirclesAre = cutouts.POSTS
    joints.update(doc)
    expect(sum(n.startswith("Bracket") for n in names(printing.pieces(case)[0])) == 1, "a bracket out of use is left out")


def covers():
    doc = App.newDocument("Covers")
    box = doc.addObject("Part::Box", "Box")
    box.Length, box.Width, box.Height = 50, 40, 30
    doc.recompute()
    cover = rain_cover.create(doc, box)
    doc.recompute()
    for values in some([{}, dict(RainHat=True), dict(FitStyle="Snap", Coverage="Percentage", CoveragePercent=60)]):
        for key, value in values.items():
            setattr(cover, key, value)
        doc.recompute()
        found, notes = printing.pieces(cover)
        well_laid(found[:1], f"cover {values}")
        expect((len(found) > 1) == bool(cover.CutShape.Solids) == bool(notes), f"parts with slots {names(found)} {notes}")


def read(path):
    """({object: [its shells]}, {object: number of copies}, whether the copies are apart)"""
    with zipfile.ZipFile(path) as file:
        expect(file.testzip() is None and len(file.namelist()) == 3, f"{os.path.basename(path)} is whole")
        root = ElementTree.fromstring(file.read("3D/3dmodel.model"))
    shells, count, boxes, label, size = {}, {}, [], {}, {}
    for o in root.iter(NS + "object"):
        points = [tuple(float(q.get(k)) for k in "xyz") for q in o.iter(NS + "vertex")]
        up, edges = list(range(len(points))), set()

        def top(a):
            while up[a] != a:
                up[a] = up[up[a]]
                a = up[a]
            return a

        for t in o.iter(NS + "triangle"):
            a, b, c = (int(t.get(k)) for k in ("v1", "v2", "v3"))
            edges |= {(a, b), (b, c), (c, a)}
            up[top(a)] = top(b)
            up[top(b)] = top(c)
        name = label[o.get("id")] = o.get("name")
        shells[name] = len({top(i) for i in range(len(points))})
        size[o.get("id")] = max(q[0] for q in points), max(q[1] for q in points)
        expect(all((b, a) in edges for a, b in edges) and abs(min(q[2] for q in points)) < 1e-3, f"{name} is closed and on the bed")
    for item in root.iter(NS + "item"):
        key, place = item.get("objectid"), [float(q) for q in item.get("transform").split()]
        count[label[key]] = count.get(label[key], 0) + 1
        x, y = place[9:11]
        boxes.append((x, y, x + size[key][0], y + size[key][1]))
    apart = all(a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1] for i, a in enumerate(boxes) for b in boxes[:i])
    return shells, count, apart


def files():
    doc, case = new_case("Files", Closure=closures.LATCHES, LatchStyle="Draw latch", GasketThickness=2, FastenerCount=2)
    doc.Lid.Label = 'Lid "A" & <B>'
    path = os.path.join(os.environ.get("OUT") or tempfile.mkdtemp(), "box.3mf")
    soft_path = path.replace("box", "box-TPU")
    hard, soft, notes = printing.collect([case])
    printing.save(hard, path)
    printing.save(soft, soft_path)
    expect(not notes, "no notes")
    shells, count, apart = read(path)
    expect(shells == {"Base": 1, 'Lid "A" & <B>': 1, "Latch": 2}, f"lever and ring are one object, the others their own: {shells}")
    expect(count == {"Base": 1, 'Lid "A" & <B>': 1, "Latch": len(case.ClipPlacements)} and count["Latch"] == 2 and apart, f"copies, side by side: {count}")
    expect(read(soft_path)[0] == {"Gasket": 1}, "the gasket is in a file of its own")

    # Changes that the user made to a body are exported
    pocket = doc.Base.newObject("PartDesign::SubtractiveBox", "Hole")
    pocket.Length, pocket.Width, pocket.Height = 5, 5, 5
    pocket.Placement.Base = V(20, 20, -4)
    doc.Base.Tip = pocket
    before = printing.pieces(case)[0][0].shape.Volume
    doc.recompute()
    after = printing.pieces(case)[0][0].shape.Volume
    expect(pocket.isValid() and after < before - 10, f"changes to a body are in it {before:.0f} {after:.0f}")

    # What is selected
    second = sketch_case.create_for_batteries(doc)
    joints.update(doc)
    pick = lambda *q: printing.printables(doc, q)
    expect(pick() == [case, second], "all without a selection")
    expect(pick(case) == pick(doc.Base) == pick(doc.Lid.Tip) == pick(case.getParentGeoFeatureGroup()) == [case], "the case of what is selected")
    expect(pick(second.getParentGeoFeatureGroup()) == [second] and pick(second, doc.Base) == [case, second], "or both")
    case.SideWallThickness = 0.01
    doc.recompute()
    try:
        printing.collect([case])
        expect(case.isValid(), "refuses a case with an error")
    except ValueError as exc:
        expect("error" in str(exc), f"refuses: {exc}")


try:
    for name in os.environ.get("PART", "closures,styles,boards,loose,covers,files").split(","):
        {"closures": by_closure, "styles": styles, "boards": by_layout, "loose": loose, "covers": covers, "files": files}[name]()
except Exception:
    failures += 1
    traceback.print_exc()
print("ALL OK" if not failures else f"{failures} FAILED")
sys.stdout.flush()
os._exit(bool(failures))
