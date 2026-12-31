# SPDX-License-Identifier: MIT
"""Holders for components on every wall.  Run with freecadcmd; WALLS=Bottom,Front,Back,Left,Right THINGS=screen,... and SPECIAL=0 or only to limit"""

import os
import traceback

import FreeCAD as App
import Part

from freecad.snapfitcase.geometry import component as co
from freecad.snapfitcase.geometry.solids import CaseError, block, cylinder

V, UP = App.Vector, App.Vector(0, 0, 1)
L, W, H = 80.0, 60.0, 40.0
failures = 0


def expect(ok, text):
    global failures
    failures += not ok
    print("ok  " if ok else "FAIL", text, flush=True)


def tub(side, floor):
    return Part.makeBox(L, W, H).cut(Part.makeBox(L - 2 * side, W - 2 * side, H, V(side, side, floor)))


OUTWARD = {"Bottom": V(0, 0, -1), "Front": V(0, -1, 0), "Back": V(0, 1, 0), "Right": V(1, 0, 0), "Left": V(-1, 0, 0)}


def on_wall(name):
    """A point on the outside"""
    out = OUTWARD[name]
    return V(L / 2 + out.x * L / 2, W / 2 + out.y * W / 2, H / 2 + out.z * H / 2)


def plate(a, b, z0, z1):
    return block(-a / 2, a / 2, -b / 2, b / 2, z0, z1)


def rounded(size, high, radius):
    solid = plate(size, size, 0, high)
    return solid.makeFillet(radius, [e for e in solid.Edges if abs(e.tangentAt(0).z) > 0.9])


# Each lies with its front up, and has the height of the selected face
THINGS = {
    "screen": (plate(27, 27, 0, 1.6).fuse([plate(26, 19, 1.6, 4.0), block(-5, 5, 10, 12.5, -8, 0)]), 4.0),  # a small OLED with a pin header
    "gas": (plate(32, 20, 0, 1.6).fuse([cylinder(4, 0, 1.6, 11, 8), block(-15, -12, -4, 4, -6, 0)]), 1.6),  # its can goes through the wall
    "temperature": (plate(15.1, 25, 0, 7.7).fuse(plate(15.1, 5, 0, 1.5).translated(V(0, 15))), 7.7),
    "light": (plate(14, 18, 0, 1.6).fuse([plate(3, 3, 1.6, 2.6), block(-6, 6, -8.5, -6, -6, 0)]), 2.6),
    "buzzer": (cylinder(0, 0, 0, 9, 6), 9.0),
    "cube": (rounded(20, 12, 2), 12.0),
    "wide": (plate(70, 22, 0, 6), 6.0),
}


def front_of(shape, z):
    return max((f for f in shape.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).z > 0.99 and abs(f.CenterOfMass.z - z) < 1e-3), key=lambda f: f.Area)


def make(name, thing, body, at=None, move=(0, 0), turn=0, others=(), clear=(), curved=False, **k):
    shape, z = THINGS[thing] if isinstance(thing, str) else thing
    shape = shape.copy()
    shape.translate(at or V(L / 2, W / 2, H / 2))
    face = front_of(shape, z + (at or V(0, 0, H / 2)).z)
    if curved:
        face = next(f for f in shape.Faces if f.Surface.TypeId != "Part::GeomPlane")
    place = co.locate(shape, face, [q.translated(at or V(L / 2, W / 2, H / 2)) for q in clear], body, on_wall(name), OUTWARD[name], move, turn)
    return co.build(body, UP, place, co.Params(**k), others)


def steep(shape, floor):
    """Area that hangs over at more than 45 degrees, above the bed."""
    total = 0.0
    for f in shape.Faces:
        points, facets = f.tessellate(0.05)
        for a, b, c in ((points[i] for i in t) for t in facets):
            normal = (b - a).cross(c - a)
            if normal.Length > 1e-9 and normal.z < -0.7090 * normal.Length and min(a.z, b.z, c.z) > floor + 0.02:
                total += normal.Length / 2
    return total


def check(tag, r, name, floor, may_warn=False):
    shape, thing, inward = r.shape, r.component, OUTWARD[name] * -1
    moved = lambda v: thing.translated(v)
    hits = lambda v, what=None: moved(v).common(what or shape).Volume
    expect(shape.isValid() and len(shape.Solids) == 1 and (may_warn or not r.warnings), f"{tag}: {r.how}; {r.hardware} {r.warnings or ''}")
    expect(hits(V()) < 1e-3, f"{tag}: it fits {hits(V()):.4f}")
    over = steep(r.added, floor if name == "Bottom" else 0)
    expect(over < 0.05, f"{tag}: the holder prints without supports {over:.2f}")
    expect(shape.cut(Part.makeBox(L, W, H)).Volume < 1e-3, f"{tag}: nothing sticks out")
    kept = [r.bracket] if r.bracket else [shape]
    out = sum(hits(inward * 0.6, q) for q in kept)
    expect(out > 0.05 and hits(inward * 0.05) < 1e-3, f"{tag}: it cannot come out {out:.2f}")
    along = [V(0, 0, 1).cross(inward), V(0, 0, 1)] if abs(inward.z) < 0.5 else [V(1, 0, 0), V(0, 1, 0)]
    slides = [hits(v * s) for v in along for s in (1, -1)]
    if not may_warn:
        expect(min(slides) > 0.05, f"{tag}: nor slide {[round(q, 2) for q in slides]}")


def main():
    walls = os.environ.get("WALLS", "Bottom,Front,Back,Left,Right").split(",")
    for (wall, floor), printer in (((2.0, 1.2), {}), ((2.4, 1.8), dict(nozzle=0.6, layer=0.3, clearance=0.2))):
        body = tub(wall, floor)
        for name in walls:
            for thing in os.environ.get("THINGS", ",".join(THINGS)).split(","):
                for held in co.HOLDS:
                    if thing == "wide" and name != "Bottom":
                        continue  # too wide for them
                    try:
                        tag = f"{thing} on {name} {wall}, {held.lower()}"
                        thin = thing in ("gas", "light") and held != co.BRACKET
                        stiff = thing == "screen" and printer and held != co.BRACKET  # its snaps are too short with a wide nozzle
                        r = make(name, thing, body, held=held, gap=4.0 if thin else 0.0, count=1 if held == co.BRACKET else 0, **printer)
                        check(tag, r, name, floor, stiff)
                        expect(not stiff or ["A gap to the wall of 1.1 mm" in q for q in r.warnings] == [True], f"{tag}: says what would help")
                    except CaseError as exc:
                        expect(False, f"{tag}: {exc}")


def refused(text, *args, **k):
    try:
        make(*args, **k)
        expect(False, f"should refuse: {text}")
    except CaseError as exc:
        expect(text in str(exc), f"refuses: {exc}")


def special():
    """Openings, keeping clear, several snaps, placing, and what is in the way."""
    body = tub(2, 1.2)
    box = lambda r: r.component.optimalBoundingBox(False)
    r = make("Front", "screen", body, opening=co.WINDOW)
    see = Part.makeBox(20, 5, 12, V(30, -1, box(r).Center.z - 6))
    whole = body.common(see).Volume
    expect(whole > 300 and any(make("Front", "screen", body, opening=o).shape.common(see).Volume > whole - 1e-3 for o in (co.REACHES,)), "a screen has no window by itself")
    hole = body.cut(r.shape).Volume
    expect(abs(hole - 2 * 24 * 17) < 0.5, f"a window 1 mm inside its face {hole:.1f}")
    r = make("Front", "gas", body, gap=4, opening=co.CLOSED)
    expect(any("reaches into the wall" in w for w in r.warnings), f"no opening: {r.warnings}")
    refused("too small for a window", "Front", "light", body, opening=co.WINDOW, margin=2)

    # What goes to a plug on the left stays free
    shape, z = THINGS["temperature"]
    left = next(f for f in shape.Faces if f.normalAt(0, 0).x < -0.99)
    r = make("Bottom", "temperature", body, clear=[left])
    front = r.added.common(Part.makeBox(10, 25, 30, V(box(r).XMax, 17.5, 1.3)))  # it is turned over
    expect(front.Volume < 1e-6 and "no room for a stop on one side" in "".join(r.warnings), f"a side that is kept clear {front.Volume:.2f} {r.how} {r.warnings}")
    wide = make("Bottom", "wide", body, count=2)
    expect(len([s for s in wide.spots if s[0].startswith("Snap")]) == 4 and len(wide.shape.Solids) == 1, "two snaps on each side")

    # Its place
    at = V(25, 50, 30)
    r = make("Bottom", "cube", body, at=at)
    expect((box(r).Center - V(25, box(r).Center.y, box(r).Center.z)).Length < 1e-6 and box(r).YMax <= W - 5 + 1e-6, f"nearest to where it was, but inside {box(r)}")
    a, b = box(make("Bottom", "cube", body)).Center, box(make("Bottom", "cube", body, move=(6, -4))).Center
    expect((b - a - V(6, -4, 0)).Length < 1e-6, f"moved along X and Y on the bottom {b - a}")
    a, b = box(make("Front", "buzzer", body)).Center, box(make("Front", "buzzer", body, move=(6, -4))).Center
    expect((b - a - V(6, 0, -4)).Length < 1e-6, f"to the right and up on the front {b - a}")
    a, b = box(make("Back", "buzzer", body)).Center, box(make("Back", "buzzer", body, move=(6, -4))).Center
    expect((b - a - V(-6, 0, -4)).Length < 1e-6, f"as seen from outside {b - a}")
    r = make("Front", "temperature", body, turn=90)
    expect(abs(box(r).XLength - 30) < 1e-6 and not r.warnings, f"turned {box(r)} {r.warnings}")
    check("turned a little", make("Bottom", "temperature", body, turn=30), "Bottom", 1.2)
    askew = THINGS["cube"][0].copy()
    askew.rotate(V(), UP, 7)
    r = make("Bottom", (askew, 12.0), body)
    expect(abs(box(r).XLength - 20) < 1e-3, f"a component that is a little askew is put straight {box(r)}")
    lying = THINGS["temperature"][0].copy()
    lying.rotate(V(), V(1, 0, 0), 90)  # it looks to the front
    lying.translate(V(40, 30, 20))
    face = max((f for f in lying.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).y < -0.99), key=lambda f: f.Area)
    r = co.build(body, UP, co.locate(lying, face, [], body, on_wall("Front"), OUTWARD["Front"]), co.Params())
    expect(abs(box(r).XLength - 15.1) < 1e-6 and abs(box(r).Center.x - 40) < 1e-6, "one that stands is not turned over")
    check("standing", r, "Front", 1.2)

    # In a lid, which is printed upside down
    lid = tub(2, 1.2).mirror(V(0, 0, H / 2), UP)
    shape, z = THINGS["buzzer"]
    shape = shape.translated(V(40, 30, 10))
    r = co.build(lid, UP * -1, co.locate(shape, front_of(shape, 19), [], lid, V(40, 30, H), UP), co.Params())
    expect(abs(box(r).ZMax - (H - 1.2)) < 1e-6 and not r.warnings and r.component.common(r.shape).Volume < 1e-3, f"in a lid {box(r)} {r.warnings}")
    r = co.build(lid, UP * -1, co.locate(shape, front_of(shape, 19), [], lid, V(40, 0, 20), V(0, -1, 0)), co.Params())
    over = steep(r.added.mirror(V(), UP), -H)
    expect(over < 0.05 and not r.warnings, f"on a lid's side wall {over:.2f} {r.warnings}")

    # In the way
    r = make("Bottom", "cube", body, others=[("lid", block(0, L, 0, W, 10, 12))])
    expect(any("component runs into the lid" in w for w in r.warnings), f"too high: {r.warnings}")
    r = make("Front", (plate(20, 10, 0, 31), 31.0), body)
    expect(any("too little room behind" in w for w in r.warnings), f"too long to go in: {r.warnings}")
    r = make("Bottom", (plate(20, 20, 0, 1.6), 1.6), body)
    expect(any("A gap to the wall of" in w for w in r.warnings), f"thin: {r.warnings}")
    gap = float(r.warnings[0].split("gap to the wall of ")[1].split()[0])
    r = make("Bottom", (plate(20, 20, 0, 1.6), 1.6), body, gap=gap)
    expect(not r.warnings, f"with that gap of {gap} it is good: {r.how} {r.warnings}")
    refused("There is no room on this wall", "Left", "wide", body)
    refused("not flat", "Bottom", (cylinder(0, 0, 0, 9, 6), 9.0), body, curved=True)


if __name__ in ("__main__", "test_component"):
    try:
        if os.environ.get("SPECIAL", "1") != "0":
            special()
        if os.environ.get("SPECIAL") != "only":
            main()
    except Exception:
        failures += 1
        traceback.print_exc()
    print("ALL OK" if not failures else f"{failures} FAILED", flush=True)
