# SPDX-License-Identifier: MIT
"""What the tests share: running and reporting, and measuring solids.

Each test is run by freecadcmd, and ends with an exit code.  Some use the cases of another one, by importing it."""

import math
import os
import sys
import traceback

import FreeCAD as App
import Part
import Sketcher

from freecad.snapfitcase.geometry.basics.solids import CaseError

V = App.Vector
UP = V(0, 0, 1)
failures = 0


# --------------------------------------------------------------------------
# Running them
# --------------------------------------------------------------------------


def started(file):
    """Whether this is the test to run, and not only imported by it."""
    return any(os.path.basename(argument) == os.path.basename(file) for argument in sys.argv)


def expect(ok, text):
    global failures
    failures += not ok
    print("ok  " if ok else "FAIL", text, flush=True)


def chosen(variable, names):
    """What an environment variable names, separated by commas, or else all of them."""
    return os.environ.get(variable, ",".join(names)).split(",")


def run_parts(parts, variable="PART"):
    """parts: {name: function}, which call expect()"""
    global failures
    for name in chosen(variable, parts):
        try:
            parts[name]()
        except Exception:
            failures += 1
            print(f"CRASH {name}\n{traceback.format_exc()}", flush=True)
    finish()


def run_checks(checks, may_refuse=()):
    """checks: [(name, function that returns whether all is well)]; may_refuse: names of cases that are too small"""
    global failures
    for name, check in checks:
        try:
            good = check()
        except CaseError as exc:
            good = name in may_refuse
            print(f"REFUSED {name}: {exc}")
        except Exception:
            good = False
            print(f"CRASH {name}\n{traceback.format_exc()}")
        failures += not good
        sys.stdout.flush()
    finish()


def finish():
    print("ALL OK" if not failures else f"{failures} FAILED", flush=True)
    os._exit(bool(failures))


# --------------------------------------------------------------------------
# Shapes
# --------------------------------------------------------------------------


def poly(*points):
    points = [V(x, y, 0) for x, y in points]
    return Part.makePolygon(points + points[:1])


def tub(length, width, height, side, floor):
    """An open box."""
    return Part.makeBox(length, width, height).cut(Part.makeBox(length - 2 * side, width - 2 * side, height, V(side, side, floor)))


def moved(shape, by):
    """by: a Vector, or a Placement to move it by"""
    shape = shape.copy()
    if isinstance(by, App.Placement):
        shape.Placement = by * shape.Placement
    else:
        shape.translate(by)
    return shape


def turn(angle):
    return App.Placement(V(), App.Rotation(UP, angle))


def in_motion(shape, motion, step):
    """Moved by a step in the frame of a motion."""
    return moved(shape, motion * step * motion.inverse())


# --------------------------------------------------------------------------
# Measuring
# --------------------------------------------------------------------------


def common(a, b):
    return a.common(b).Volume


def holding(a, b):
    """The overlap of parts that should hold each other.

    FreeCAD sometimes finds none at all between parts that clearly overlap.  Then it looks again with b
    shifted a little, both ways, so that parts that only touch do not count.
    """
    nudge = V(0.003, 0.002, 0.004)
    return common(a, b) or min(common(a, moved(b, nudge)), common(a, moved(b, nudge * -1)))


def slices(shape, along, positions):
    """A face for each position, or None where there is nothing."""
    wires = [shape.slice(along, x) for x in positions]
    return [Part.makeFace(w, "Part::FaceMakerBullseye") if w else None for w in wires]


def overhang(shape, up, above=None, fine=0.02, slack=3):
    """Area of faces that hang over at more than 45 degrees, higher than this, or than the lowest point.

    A few degrees of slack, because flat facets on a 45 degree cone are not exactly 45."""
    points, facets = shape.tessellate(fine)
    bed, limit, area = min(p.dot(up) for p in points) if above is None else above, -math.cos(math.radians(45 - slack)), 0.0
    for a, b, c in ((points[i] for i in facet) for facet in facets):
        normal = (b - a).cross(c - a)
        if normal.Length > 1e-9 and normal.dot(up) < limit * normal.Length and max(a.dot(up), b.dot(up), c.dot(up)) > bed + 0.01:
            area += normal.Length / 2
    return area


def steep(shape, up, floor):
    """Area of faces that hang over at more than 45 degrees, above the printer's bed."""
    total = 0.0
    for f in shape.Faces:
        points, facets = f.tessellate(0.05)
        for t in facets:
            a, b, c = (points[i] for i in t)
            normal = (b - a).cross(c - a)
            area = normal.Length / 2
            if area < 1e-9:
                continue
            if f.Surface.TypeId != "Part::GeomPlane":  # facets are a little off
                exact = f.normalAt(*f.Surface.parameter((a + b + c) / 3))
                normal = exact if exact.dot(normal) > 0 else -exact
            slope = normal.normalize().dot(up)
            if slope < -0.7072 - 1e-3 and min(q.dot(up) for q in (a, b, c)) > floor + 0.01:
                total += area
    return total


def bridges(shape, up, bed):
    """Flat ceilings short enough to print as bridges (over screw holes and nut pockets)."""
    found = []
    for f in shape.Faces:
        b = f.BoundBox
        if f.Surface.TypeId == "Part::GeomPlane" and b.ZLength < 1e-6 and f.normalAt(0, 0).dot(up) < -0.99:
            e = sorted(q.Length for q in f.Edges)
            if e[0] < 4.2 and f.Area < 25 and abs(b.ZMin - bed) > 0.01:
                found.append(f.Area)
    return found


# --------------------------------------------------------------------------
# Sketches
# --------------------------------------------------------------------------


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


def board_sketch(doc, a, b, inset=3.5, hole=3.2):
    sk = rectangle(doc, a, b)
    for i, (x, y) in enumerate(((0, 0), (a, 0), (a, b), (0, b))):
        dx, dy = inset if x == 0 else -inset, inset if y == 0 else -inset
        k = sk.addGeometry(Part.Circle(V(x + dx, y + dy, 0), V(0, 0, 1), hole / 2))
        sk.addConstraint(Sketcher.Constraint("DistanceX", i, 1, k, 3, dx))
        sk.addConstraint(Sketcher.Constraint("DistanceY", i, 1, k, 3, dy))
    return sk


def plain_case(doc, *of):
    """A case from a sketch with snap tabs, which take the least time and room: for tests of all the rest."""
    from freecad.snapfitcase import sketch_case

    case = sketch_case.create(doc, *of)
    case.Closure, case.HingeStyle = "Snap tabs", "Hooks"
    return case
