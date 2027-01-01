# SPDX-License-Identifier: MIT
"""Rain covers over all kinds of shapes.  Run with freecadcmd; ENTITIES=box,sphere to limit"""

import FreeCAD as App
import Part
from helpers import expect, run_parts

from freecad.snapfitcase.geometry.basics.solids import CaseError
from freecad.snapfitcase.geometry.cover import rain_cover as rc

V = App.Vector


def rotated(shape, axis, angle):
    shape = shape.copy()
    shape.rotate(V(), axis, angle)
    return shape


def raised(shape, z):
    shape = shape.copy()
    shape.translate(V(0, 0, z))
    return shape


BOX = Part.makeBox(80, 50, 40)
WELL = BOX.cut(Part.makeBox(74, 44, 34, V(3, 3, 3)))  # hollow
ENTITIES = {
    "box": BOX,
    "well": WELL,
    "rounded": BOX.makeFillet(5, BOX.Edges),
    "chamfered": BOX.makeChamfer(2, BOX.Edges),
    "turned": rotated(BOX, V(0, 0, 1), 17),
    "tower": BOX.fuse(Part.makeCylinder(8, 30, V(60, 25, 40))),  # narrower at the top
    "foot": Part.makeBox(80, 50, 10, V(-10, -10, 0)).fuse(Part.makeBox(40, 30, 40)),
    "ell": Part.makeBox(80, 20, 40).fuse(Part.makeBox(20, 60, 40)),
    "cylinder": Part.makeCylinder(30, 60),
    "thin": Part.makeCylinder(3, 60),
    "cone": Part.makeCone(30, 0, 60),
    "sphere": Part.makeSphere(25),
    "tilted": rotated(BOX, V(1, 0.3, 0), 27),
    "two": Part.makeCompound([BOX, Part.makeBox(30, 30, 20, V(100, 0, 0))]),  # as in an assembly
    "tiny": Part.makeBox(12, 9, 8),
    "large": Part.makeBox(300, 200, 150),
}
NO_SNAP_BELOW = ("sphere", "tilted", "thin")  # nothing for snaps to go under
NO_SLOTS = ("thin", "cone", "tiny")


def overhangs(shape):
    """Faces that would need support, with the cover standing on its top."""
    top = shape.BoundBox.ZMax
    found = []
    for f in shape.Faces:
        u0, u1, v0, v1 = f.ParameterRange
        steep = max(f.normalAt(u, v).z for u in (u0, u1) for v in (v0, v1))
        if steep > 0.7075 and f.BoundBox.ZMax < top - 1e-3 and f.Area > 1e-3:
            found.append(round(f.Area, 2))
    return found


def check(name, entity, partial, **options):
    text = f"{name} {options}"
    r = rc.build(entity, rc.Params(**options))
    cover, inside, box = r.cover, r.cut or entity, entity.BoundBox
    fits = cover.common(inside).Volume
    slides = max(cover.common(raised(entity, -h)).Volume for h in (0.5, 6, 30))
    expect(cover.isValid() and len(cover.Solids) == 1 and not overhangs(cover), f"{text}: one solid, overhangs {overhangs(cover)}")
    if options.get("fit") == rc.FRICTION:
        expect(fits > 0 or r.warnings, f"{text}: ribs touch {fits:.1f} {r.warnings}")
        return r
    if options.get("hat"):
        rests = cover.common(raised(entity, 0.1)).Volume
        expect(rests > 1e-4, f"{text}: the entity rests on something {rests:.4f}")
        # Seen from above there is no way in: a sheet over the entity's top is covered by the hat.
        z = cover.BoundBox.ZMax
        for x, y in ((0.5, 0.5), (0.3, 0.4), (0.72, 0.6), (0.45, 0.2)):
            at = V(box.XMin + x * box.XLength, box.YMin + y * box.YLength, z - 200)
            expect(cover.common(Part.makeCylinder(0.05, 300, at)).Volume > 0.004, f"{text}: closed above {x}, {y}")
    expect(fits < 1e-3, f"{text}: does not touch {fits:.4f}")
    if options.get("fit") == rc.SNAP:
        held = cover.common(raised(inside, -1.2)).Volume
        expect(held > 0.05, f"{text}: {len(r.snaps)} snaps hold {held:.2f} {r.warnings}")
    else:
        expect(slides < 1e-3, f"{text}: slides on {slides:.4f}")
    if not partial and options.get("fit") != rc.SNAP:
        expect(abs(cover.BoundBox.ZMin - box.ZMin) < 0.02, f"{text}: reaches the bottom")
    return r


def one(name, entity):
    height = entity.BoundBox.ZLength
    for clearance in (0.5, 2.0):
        r = check(name, entity, False, clearance=clearance, ribs=False)
        gap = raised(r.cover, clearance).distToShape(entity)[0]
        expect(gap > clearance - 0.06, f"{name}: walls stay {gap:.2f} away with clearance {clearance}")
    check(name, entity, False)
    check(name, entity, True, percent=70, hat=True, lip=3.0)
    check(name, entity, True, coverage=rc.FROM_TOP, distance=0.75 * height, hat=True, disks=1, hat_top=12.0)
    check(name, entity, False, fit=rc.FRICTION)
    for impossible, options in (
        (name in NO_SNAP_BELOW, {}), (name in NO_SNAP_BELOW, dict(snaps=4, lip=4.0, hoods=True)), (name in NO_SLOTS, dict(coverage=rc.FROM_BOTTOM, distance=0.4 * height)),
    ):
        try:
            check(name, entity, bool(options.get("coverage")), fit=rc.SNAP, **options)
            expect(not impossible, f"{name} {options}: snaps")
        except CaseError as exc:
            expect(impossible, f"{name} {options}: {exc}")


def rests():
    """The ribs below the hat, which FreeCAD tends to lose where they cross a corner."""
    for size in ((50, 70, 40), (45, 65, 33), (90, 60, 25)):
        box = Part.makeBox(*size)
        r = rc.build(box, rc.Params(hat=True))
        on = r.cover.common(raised(box, 0.1)).Volume
        expect(len(r.cover.Solids) == 1 and on > 3, f"{size}: the entity rests on both ribs {on:.1f}")


def limits():
    for text, options in {
        "at least 5 mm": dict(coverage=rc.FROM_TOP, distance=3.0),
        "cover would only be 0.0": dict(coverage=rc.FROM_BOTTOM, distance=60.0),
        "at least two nozzle": dict(side=0.5),
        "cannot be negative": dict(clearance=-1.0),
        "too low for this rain lip": dict(coverage=rc.FROM_TOP, distance=6.0, lip=8.0),
    }.items():
        try:
            rc.build(BOX, rc.Params(**options))
            expect(False, f"no error: {text}")
        except CaseError as exc:
            expect(text in str(exc), f"{options}: {exc}")
    r = rc.build(BOX, rc.Params(coverage=rc.FROM_TOP, distance=90.0))
    expect(abs(r.cover.BoundBox.ZMin) < 1e-6, "more than the height covers all of it")
    grooved = BOX.cut(Part.makeBox(90, 60, 3, V(-5, -5, 8.5)).cut(Part.makeBox(77, 47, 3, V(1.5, 1.5, 8.5))))
    for entity, good in ((BOX, False), (grooved, True)):
        r = rc.build(entity, rc.Params(coverage=rc.FROM_BOTTOM, distance=8.0, fit=rc.SNAP, cut=False))
        expect(r.cut is None and bool(r.warnings) != good, f"without cutting, a groove {good}: {r.warnings}")
    thin = BOX.cut(Part.makeBox(78, 48, 38, V(1, 1, 1)))
    r = rc.build(thin, rc.Params(percent=60, fit=rc.SNAP))
    expect(any("slot" in w for w in r.warnings), f"thin wall: {r.warnings}")


run_parts({**{name: lambda name=name: one(name, ENTITIES[name]) for name in ENTITIES}, "rests": rests, "limits": limits}, "ENTITIES")
