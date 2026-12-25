# SPDX-License-Identifier: MIT
"""Battery case checks.  Run: freecadcmd tests/test_battery.py  (CLOSURE=0..7, VARIANTS=a,b limit)."""

import math
import os
import sys
import time
import traceback

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
os.environ["HELPERS"] = "1"

import FreeCAD as App
import Part
from test_geometry import common, moved, overhang

from freecad.snapfitcase import battery as b
from freecad.snapfitcase import geometry as g

V = App.Vector


def params(kind="AA", **kw):
    d, length = b.BATTERIES[kind]
    d = kw.pop("diameter", d)
    k = b.contact_defaults(d)
    pitch = kw.pop("pitch", d + 1.3)
    p = dict(
        diameter=d, length=length, pitch=pitch, plate_width=k["width"], double_width=pitch + k["width"],
        plate_height=k["height"], plate_thickness=k["thickness"], dimple=k["dimple"], spring=k["spring"],
        fitted=k["fitted"], divider=0.35 * d,
    )
    p.update(kw)
    if "screw" in kw:
        p["insert_hole"], p["insert_length"] = b.insert_defaults(kw["screw"])
    return b.BatteryParams(**p)


N06 = dict(nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4, top=1.8)
VARIANTS = {
    "aa1": dict(count=1),
    "aa2_gasket": dict(count=2, gasket=1.6),
    "aa3_series": dict(count=3),
    "aa3_parallel": dict(count=3, parallel=True, gasket=1.6, socket_head=True),
    "aaa4_nuts": dict(kind="AAA", count=4, nuts=True, screw=2.5, screw_length=8),
    "aaaa1_m2": dict(kind="AAAA", count=1, screw=2, latch_screw_length=12, wire=1.2),
    "d2_n06": dict(kind="D", count=2, gasket=1.6, nuts=True, screw_length=12, **N06),
    "c6": dict(kind="C", count=6, socket_head=True, nuts=True, screw_length=12),
    "18650x5_n06": dict(kind="18650", count=5, parallel=True, **N06),
    "a23": dict(kind="A23", count=1, gasket=1.6, screw=2, latch_screw_length=12, flat_latch=True, wire=1.2),
    "tall_plate": dict(count=2, plate_height=16, plate_width=13, double_width=28, flat_latch=True),
    "no_wires": dict(count=2, wire=0, wire_hole=0),
}


def by(shape, motion, step):
    s = shape.copy()
    s.Placement = motion.multiply(step).multiply(motion.inverse()).multiply(s.Placement)
    return s


def turn(a):
    return App.Placement(V(), App.Rotation(V(0, 0, 1), a))


def check(name, p):
    t0 = time.time()
    r = b.build(p)
    took = time.time() - t0
    lay, bad = r.layout, []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    up = V(0, 0, 1)
    gasket = p.gasket if p.closure not in b.SLIDING else 0
    for n, s, u in (("base", r.base, up), ("lid", r.lid, up * -1), ("gasket", r.gasket, up), ("clip", r.clip, up)):
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} not a valid solid")
        o = overhang(s, u)
        # Short roofs: over nut pockets and sunk screw heads, one layer thick skins included.
        roofs = 0
        for f in s.Faces:
            if f.Surface.TypeId == "Part::GeomPlane":
                slope = f.normalAt(0, 0).dot(u)
                box = f.BoundBox
                if slope < -0.99 and max(box.XLength, box.YLength) < 9.5 and f.Area < 60 and f.Area > 0.05 * max(box.XLength, box.YLength):
                    z = box.ZMin if u.z > 0 else -box.ZMax
                    bed = s.BoundBox.ZMin if u.z > 0 else -s.BoundBox.ZMax
                    if z > bed + 0.01:
                        roofs += f.Area
                elif p.closure == b.HINGE_LATCH and abs(slope + math.cos(math.radians(30))) < 1e-3:
                    roofs += f.Area
        if roofs:
            sunk = (n == "base" and p.nuts and p.closure in b.SCREWED) or (n == "lid" and p.socket_head and p.closure in b.SCREWED)
            expect(sunk or (p.closure == b.HINGE_LATCH and n in ("base", "lid")), f"{n} has flat roofs {roofs:.1f}")
        expect(o - roofs < 0.05, f"{n} overhang {o - roofs:.2f} mm2")
    expect(common(r.base, r.lid) < 0.01, f"base/lid collide {common(r.base, r.lid):.3f}")
    for n, s in (("base", r.base), ("lid", r.lid)):
        expect(common(s, r.contents) < 0.01, f"{n} touches the batteries or contacts {common(s, r.contents):.3f}")
    if gasket:
        expect(common(r.base, r.gasket) < 0.02, "gasket in the base")
        expect(common(r.gasket, r.contents) < 0.01, "gasket touches the contents")

    # Contacts: held without batteries, but free to slide in past the bump.
    for q in lay.plates:
        s = b.plate_shape(p, lay, q)
        box = s.BoundBox
        box.enlarge(3)
        near = r.base.common(Part.makeBox(box.XLength, box.YLength, box.ZLength, V(box.XMin, box.YMin, box.ZMin)))
        for d, what in (
            (V(0.4, 0, 0), "in"), (V(-0.4, 0, 0), "out"), (V(0, p.clearance + 0.2, 0), "right"),
            (V(0, -p.clearance - 0.2, 0), "left"), (V(0, 0, -0.1), "down"), (V(0, 0, 0.6), "up"),
        ):
            if what == "up":  # even when leaning against the rails, away from the bump
                d = d + V(-q.end * b.PLAY, 0, 0)
            expect(common(near, moved(s, d)) > 0.003, f"contact can move {what}")
        for lift in (0.3, 0.7) + tuple(p.plate_height * f for f in (0.3, 0.6, 0.95)):
            t = moved(s, V(-q.end * b.PLAY / 2, 0, lift))
            left = near.common(t)
            deep = left.BoundBox.XLength if left.Volume > 1e-6 else 0
            expect(deep <= lay.bump - b.PLAY / 2 + 0.01, f"contact blocked {deep:.2f} deep when raised {lift:.1f}")

    # Batteries lift straight out, and are kept apart.
    rows = []
    for i, y in enumerate(lay.ys):
        s = lay.plus_end(i, p)
        ends = sorted((s * (lay.span / 2 - p.dimple), -s * (lay.span / 2 - p.fitted)))
        cell = Part.makeCylinder(p.diameter / 2, ends[1] - ends[0], V(ends[0], y, lay.axis), V(1, 0, 0))
        rows.append(cell)
        for lift in (0, 1, p.diameter / 2, p.diameter):
            expect(common(r.base, moved(cell, V(0, 0, lift))) < 0.01, f"battery {i} stuck at {lift:.0f}")
        R, h = p.diameter / 2, min(p.divider, p.diameter / 2)
        loose = b.ROOM / 2 + R - math.sqrt(R * R - (R - h) ** 2) + 0.15  # the wall meets it below its middle
        for d in (-loose, loose):
            if h > 1:
                expect(common(r.base, moved(cell, V(0, d, 0))) > 0.05, f"battery {i} is loose")

    # Wires
    if p.wire and p.wire_hole:
        w, r_w = lay.duct, p.wire / 2 - 0.02
        z = p.wire / 2 + 0.05
        _bump, g0, g1 = b._groove_span(p)
        for q in lay.plates:
            if not q.terminal:
                continue
            y = lay.ys[q.cells[0]] + (g0 + g1) / 2
            back = q.end * (lay.back + w / 2)
            path = [V(back, y, lay.plate_top - 1), V(back, y, z)]
            out = -lay.back - w / 2
            if q.end > 0:
                corner = lay.y1 - p.wire / 2 - 0.05
                path += [V(back, corner, z), V(out, corner, z)]
            zh = max(z, p.wire_hole / 2 - 0.4)
            path += [V(out, 0, z), V(out, 0, zh), V(r.base.BoundBox.XMin - 3, 0, zh)]
            line = Part.makePolygon(path)
            v = min(s.distToShape(line)[0] for s in [r.base, r.lid] + rows)
            expect(v >= r_w, f"wire from {'far' if q.end > 0 else 'near'} contact {q.cells} has only {v:.2f} mm")

    # Moving the lid
    m = r.lid_motion
    if p.closure in b.HINGED:
        expect(90 <= r.lid_angle <= 110, f"lid angle {r.lid_angle:.0f}")
        expect(common(r.base, moved(r.lid, up * 0.6)) > 0.1, "hooks do not hold the lid")
        expect(common(r.base, by(r.lid, m, turn(-2))) > 0.3, "lid can turn past closed")
        snap = p.closure in b.SNAPPED
        for a in (0.5, 1, 2, 4, 7, 11, 16, 22, 30, 45, 70, r.lid_angle):
            hit = r.base.common(by(r.lid, m, turn(a)))
            if snap and hit.Volume > 1e-6:
                # Only the tabs may touch, and by no more than they can bend.
                expect(hit.BoundBox.YMax < lay.y0 + 0.7, f"lid hits the base at {a} degrees")
                deep = max(q.BoundBox.YLength for q in hit.Solids)
                expect(deep < r.bend + 0.06, f"tabs bend {deep:.2f} at {a} degrees")
            else:
                expect(hit.Volume < 0.02, f"lid hits the base at {a} degrees: {hit.Volume:.3f}")
            v = sum(common(by(r.lid, m, turn(a)), c) for c in rows)
            expect(v < 0.01, f"lid hits the batteries at {a} degrees: {v:.2f}")
        if snap:
            hit = max(common(r.base, by(r.lid, m, turn(a))) for a in (1, 2, 4))
            expect(hit > 0.05, "snap does not hold")
    elif p.closure in b.SLIDING:
        expect(common(r.base, moved(r.lid, up * 0.5)) > 1, "lid lifts off")
        expect(common(r.base, moved(r.lid, V(0, 0.6, 0))) > 1, "lid moves sideways")
        expect(common(r.base, moved(r.lid, V(-0.6, 0, 0))) > 0.5, "lid slides through")
        for d in (0.5, 1, 2, 5, 20, p.length):
            hit = r.base.common(moved(r.lid, V(d, 0, 0)))
            deep = hit.BoundBox.ZLength if hit.Volume > 1e-6 else 0
            limit = p.engagement + 0.01 if p.closure == b.SLIDE_SNAP and d < 5 else 0.001
            expect(deep <= limit, f"lid hits {deep:.2f} deep sliding {d}")
        if p.closure == b.SLIDE_SNAP:
            expect(common(r.base, moved(r.lid, V(0.8, 0, 0))) > 0.1, "snap does not hold")
    else:
        for d in (0.3, 1, 3, 10, 30):
            hit = r.base.common(moved(r.lid, up * d))
            if p.closure == b.COVER:
                deep = max([q.BoundBox.YLength for q in hit.Solids] or [0])
                expect(deep < p.engagement + 0.02, f"cover jams {deep:.2f} at {d}")
            else:
                expect(hit.Volume < 0.001, f"lid does not lift off at {d}")
        if p.closure == b.COVER:
            expect(common(r.base, moved(r.lid, up * 0.6)) > 0.1, "snap does not hold")
            expect(common(r.base, moved(r.lid, up * -0.2)) > 1, "cover has no stop")
    if p.closure == b.HINGE_LATCH:
        place = r.clip_placements[0]
        clip = r.clip.copy()
        clip.Placement = place.multiply(clip.Placement)
        axis = place.multiply(r.clip_motion)
        for a in (0, 5, 45, 95):
            v = common(by(clip, axis, turn(a)), r.base) + common(by(clip, axis, turn(a)), r.lid)
            expect(v < 0.02, f"latch hits at {a} degrees: {v:.3f}")
        expect(clip.BoundBox.ZMin > -p.bottom - 0.01, "latch below the case")
    if p.closure in b.SCREWED:
        # The hole is free for the screw, apart from the skins, and the grip is where the tip goes.
        head = b._head(p)
        top = r.lid.BoundBox.ZMax
        tip = top - head.recess - p.screw_length
        R = head.radius
        x1 = r.base.BoundBox.XMax - R
        side = [r.base.BoundBox.YMin + R] if p.closure != b.SLIDE_SCREW else [0.0]
        for y in side:
            shank = Part.makeCylinder(p.screw / 2, top - tip, V(x1, y, tip))
            skin = math.pi / 4 * p.screw**2 * p.layer
            v, u = common(shank, r.base), common(shank, r.lid)
            expect(v <= (skin if p.nuts else 0) + 0.01, f"screw blocked in the base {v:.2f}")
            expect(u <= (skin if p.socket_head else 0) + 0.01, f"screw blocked in the lid {u:.2f}")
            ring = Part.makeCylinder(p.screw / 2 + 0.7, 40, V(x1, y, tip)).cut(Part.makeCylinder(p.screw / 2 + 0.5, 40, V(x1, y, tip)))
            expect(common(ring, r.lid) > 0.1, "nothing under the screw head")
        if r.hooks == []:
            expect(p.closure != b.HINGE_SCREW, "no hooks")
    print(f"{'FAIL' if bad else 'ok  '} {p.closure}/{name} strain={r.strain:.4f} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(bad)} {r.warnings or ''}")
    return not bad


def main():
    ok = True
    closures = [b.CLOSURES[int(i)] for i in os.environ.get("CLOSURE", "0,1,2,3,4,5,6,7").split(",")]
    for closure in closures:
        for vn in os.environ.get("VARIANTS", ",".join(VARIANTS)).split(","):
            try:
                ok &= check(vn, params(closure=closure, **VARIANTS[vn]))
            except g.CaseError as e:
                ok = False
                print(f"REFUSED {closure}/{vn}: {e}")
            except Exception:
                ok = False
                print(f"CRASH {closure}/{vn}\n{traceback.format_exc()}")
            sys.stdout.flush()
    print("ALL OK" if ok else "SOME FAILED")


main()
