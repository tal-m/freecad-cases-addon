# SPDX-License-Identifier: MIT
"""Battery case checks.  Run: freecadcmd tests/test_battery.py  (CLOSURE=a,b and VARIANTS=a,b limit)."""

import math
import os
import sys
import time
import traceback
from dataclasses import fields, replace

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
os.environ["HELPERS"] = "1"

import FreeCAD as App
import Part
from draw import draw_latch_works
from test_geometry import common, holding, moved, overhang, pinned

from freecad.snapfitcase.geometry import batteries as b
from freecad.snapfitcase.geometry import battery_inside, boards, lid_screws, screws, sketch_case
from freecad.snapfitcase.geometry.battery_layout import PLAY, ROOM
from freecad.snapfitcase.geometry.shell import Params
from freecad.snapfitcase.geometry.solids import CaseError

V = App.Vector


def params(kind="AA", **kw):
    d, length = b.BATTERIES[kind]
    d = kw.pop("diameter", d)
    k = b.contact_defaults(d)
    pitch = kw.pop("pitch", d + 1.3)
    p = dict(
        diameter=d, length=length, pitch=pitch, plate_width=k["width"], double_width=k["double"] + pitch - d - 1.3,
        plate_height=k["height"], plate_thickness=k["thickness"], metal=k["metal"], dimple=k["dimple"],
        dimple_base=k["dimple_base"], dimple_top=k["dimple_top"], spring_width=k["spring_width"], spring=k["spring"],
        solid=k["solid"], fitted=k["solid"] + 0.4 * (k["spring"] - k["solid"]), tab=k["tab"], tab_length=k["tab_length"],
        divider=0.35 * d, nub=b.NUBS.get(kind, 0.0),
    )
    p.update(kw)
    return b.BatteryParams(**p)


BATTERY = {f.name for f in fields(b.BatteryParams)} | {"kind"}
SIZES = ("length_total", "width_total", "height_total")
HOOKS = dict(hooks=True)
CLOSURES = {
    "screws": dict(screws=True, screw_place="Inside"),
    "screws_out": dict(screws=True),
    "screws_wall": dict(screws=True, screw_place="Through the wall"),
    "slide": dict(slide=True),
    "slide_screw": dict(slide=True, slide_screw=True),
    "hinge_screws": dict(hinge_screws=True, screw_place="Inside", **HOOKS),
    "hinge_screws_out": dict(hinge_screws=True, **HOOKS),
    "hinge_screws_wall": dict(hinge_screws=True, screw_place="Through the wall", **HOOKS),
    "in_snap": dict(inside_snap=True, **HOOKS),
    "out_snap": dict(outside_snap=True, **HOOKS),
    "in_catch": dict(inside_spring=True, **HOOKS),
    "catch": dict(spring=True, **HOOKS),
    "latch": HOOKS,
    "draw": dict(draw_latch=True, latch_on_base=True, **HOOKS),
    "snaps": {},
    "clips": dict(clips=True),
    "cover": dict(cover=True),
    "open": dict(lidless=True),
    "curved": dict(lidless=True, curved=True),
}


def case(kind="AA", **kw):
    """The BoardParams of a battery case; keywords are fields of its BatteryParams, its Params, or sizes."""
    cells = {k: v for k, v in kw.items() if k in BATTERY and k not in ("nozzle", "layer", "clearance", "engagement", "side", "bottom", "curved", "spring")}
    sizes = {k: v for k, v in kw.items() if k in (*SIZES, "curved")}
    more = {k: v for k, v in kw.items() if k not in cells and k not in sizes}
    if "screw" in more:
        more["insert_hole"], more["insert_length"] = screws.usual_insert(more["screw"])
        more["screw_diameter"] = more["screw"]
    shell = dict(total_height=0, split_height=0, nozzle=0.4, layer=0.2, side=2.0, bottom=1.2, top=1.6, gasket=0.0, clearance=0.15, engagement=0.4,
                 tab_width=12.0, tab_spacing=40.0, teardrop=True)
    return boards.BoardParams(cells=params(cells.pop("kind", kind), **cells), shell=Params(**{**shell, **more}), layout=boards.LYING, **sizes)


def built(p, outline=None):
    """The result, moved into the frame of the batteries, and what they stand on."""
    r = sketch_case.build(boards.Drawing(outline), p)
    r.built = dict(base=r.base, lid=r.lid, lid_motion=r.lid_motion)  # where it was
    down = r.turn.inverse()
    for part in ("base", "lid", "gasket", "contents"):
        setattr(r, part, moved(getattr(r, part), down.Base) if not outline else getattr(r, part).transformed(down.toMatrix(), True))
    r.lid_motion = down * r.lid_motion
    r.clip_placements = [down * q for q in r.clip_placements]
    return r


N06 = dict(nozzle=0.6, layer=0.3, engagement=0.6, clearance=0.2, side=2.4, top=1.8)
WIRES = dict(channels=True)
VARIANTS = {
    "aa1": dict(count=1),
    "aa2_gasket": dict(count=2, gasket=1.6),
    "lip": dict(count=2, lip=1.2),
    "grip": dict(count=2, grip=2.5, **WIRES),
    "grip_size": dict(count=2, grip=2.5, length_total=110, width_total=70, height_total=30),
    "lip_slots": dict(count=2, lip=1.2, slots_inside=True, **WIRES),
    "corner": dict(count=2, gasket=1.6, corner=4),
    "corner_small": dict(count=3, corner=0.4),
    "aa3_series": dict(count=3, **WIRES),
    "aa3_parallel": dict(count=3, parallel=True, gasket=1.6, socket_head=True, **WIRES),
    "aaa4_nuts": dict(kind="AAA", count=4, nuts=True, screw=2.5, lid_screw_length=8),
    "aaaa1_m2": dict(kind="AAAA", count=1, screw=2, screw_length=12, wire=1.2, wire_hole=2.8, **WIRES),
    "d2_n06": dict(kind="D", count=2, gasket=1.6, nuts=True, lid_screw_length=14, **N06),
    "c6": dict(kind="C", count=6, socket_head=True, nuts=True, lid_screw_length=12),
    "18650x5_n06": dict(kind="18650", count=5, parallel=True, dimple=2.0, **N06, **WIRES),
    "a23": dict(kind="A23", count=1, gasket=1.6, screw=2, screw_length=12, flat_latch=True),
    "tall_plate": dict(count=2, plate_height=16, plate_width=13, double_width=28, flat_latch=True),
    "no_wires": dict(count=2, wire=0, wire_hole=0, **WIRES),
    # Other hinges
    "slots": dict(count=2, slots_inside=True),
    "slots_gasket": dict(count=1, slots_inside=True, gasket=1.6, flat_latch=True),
    "pins": dict(count=2, pins=True),
    "pins_gasket": dict(count=2, pins=True, gasket=1.6, **WIRES),
    "pins_end": dict(count=3, pins=True, hinge_angle=0.0, **WIRES),
    "pins_m3": dict(kind="18650", count=2, pins=True, screw=3, screw_length=16),
    "pins_n06": dict(kind="C", count=1, pins=True, **N06),
    "slots_front": dict(count=3, slots_inside=True, hinge_angle=270.0, **WIRES),
    "left": dict(kind="AAA", count=3, hinge_angle=180.0, **WIRES),
    "right_slots": dict(count=2, hinge_angle=0.0, slots_inside=True, gasket=1.6, **WIRES),
    "slots_n06": dict(kind="C", count=1, slots_inside=True, **N06),
    "slots_curved": dict(count=2, slots_inside=True, curved_tabs=True, open_slots=True),
    "slots_curved_n06": dict(kind="C", count=1, slots_inside=True, curved_tabs=True, **N06),
    "slots_open_n06": dict(kind="C", count=1, slots_inside=True, open_slots=True, hinge_angle=0.0, gasket=1.8, **N06, **WIRES),
    # Wanted outside sizes
    "big": dict(count=2, length_total=125, width_total=85, height_total=45, gasket=1.6),
    "long": dict(count=1, length_total=130, slots_inside=True, **WIRES),
    "wide": dict(count=1, width_total=75, height_total=32, **WIRES),
    "wide_left": dict(count=1, width_total=90, hinge_angle=180.0, height_total=27),
    "no_wiring": dict(count=2, tab_length=0, gasket=1.6),
    "apart": dict(count=3, pitch=20.0, parallel=True),
    # Covers that open at a side
    "pull_right": dict(count=3, drawer=True, exit_angle=0.0, gasket=1.6),
    "pull_left": dict(kind="AAA", count=3, drawer=True, exit_angle=180.0, **WIRES),
    "pull_front": dict(count=2, drawer=True, exit_angle=270.0, length_total=80, width_total=60, height_total=30),
    "pull_back": dict(count=3, drawer=True, exit_angle=90.0, **WIRES),
    "pull_back_front_wires": dict(count=1, drawer=True, exit_angle=270.0, parallel=True, **WIRES),
    "pull_n06": dict(kind="18650", count=2, drawer=True, exit_angle=0.0, dimple=2.0, **N06),
    "small": dict(count=2, length_total=20, width_total=20, height_total=5),
}


def by(shape, motion, step):
    s = shape.copy()
    s.Placement = motion.multiply(step).multiply(motion.inverse()).multiply(s.Placement)
    return s


def turn(a):
    return App.Placement(V(), App.Rotation(V(0, 0, 1), a))


class Both:
    """All the parameters of a case that was built: those of its walls, and of its batteries from the frame of those."""

    WALLS = ("side", "nozzle", "layer", "clearance", "engagement", "top")

    def __init__(self, r):
        self.shell, self.cells = r.shell, r.cells

    def __getattr__(self, name):
        first, then = (self.shell, self.cells) if name in self.WALLS else (self.cells, self.shell)
        return getattr(first, name) if hasattr(first, name) else getattr(then, name)


def way(angle):
    return V(math.cos(math.radians(angle)), math.sin(math.radians(angle)), 0)


def screw_place(lid, x, top):
    """y of the hole through the lid at this x."""
    line = Part.makeLine(V(x, lid.BoundBox.YMin - 1, top - 0.3), V(x, lid.BoundBox.YMax + 1, top - 0.3))
    parts = sorted(lid.common(line).Edges, key=lambda e: e.BoundBox.YMin)
    gaps = [(e.BoundBox.YMax + f.BoundBox.YMin) / 2 for e, f in zip(parts, parts[1:])]
    return gaps[:1]


def check(name, wanted):
    t0 = time.time()
    r = built(wanted)
    took = time.time() - t0
    lay, bad, p, shell = r.layout, [], Both(r), r.shell
    hinged, snapped, screwed = shell.hooks, shell.inside_snap or shell.outside_snap or shell.inside_spring, shell.screws or shell.hinge_screws or shell.slide_screw
    # To the frame with the hinge at the back, or where a lid slides off to the right
    home = turn(90 - shell.hinge_angle if hinged else -shell.exit_angle if shell.slide else 0)
    ahead = way(shell.hinge_angle) if hinged else V(0, 1, 0)
    split = shell.split_height - r.raised

    def local(shape):
        q = shape.copy()
        q.Placement = home.multiply(q.Placement)
        return q

    def expect(ok, text):
        if not ok:
            bad.append(text)

    up = V(0, 0, 1)
    pull = way(shell.exit_angle) if shell.drawer else None
    gasket = 0 if shell.lidless or shell.drawer or shell.slide else shell.gasket
    if shell.draw_latch:
        draw_latch_works(r, r.shell, expect, r.raised)
    clip = r.latch_print.Solids[0] if shell.draw_latch else r.clip
    for n, s, u in (("base", r.base, up), ("lid", r.lid, pull or up * -1), ("gasket", r.gasket, up), ("clip", clip, up)):
        rounded = shell.draw_latch and n in ("lid", "clip")  # its edges
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} not a valid solid")
        o = overhang(s, u)
        lines = []  # bridges one line wide over the slots
        if p.open_slots and p.slots_inside and hinged and n == "base":
            lines = [f for f in s.Faces if f.normalAt(0, 0).z < -0.99 and p.nozzle * 2 < f.Area < p.nozzle * 5.01]
            lines = [f for f in lines if min(f.BoundBox.XLength, f.BoundBox.YLength) < p.nozzle + 0.01]
            expect(lines, "no bridges over the slots")
            o -= sum(f.Area for f in lines)
        # Short roofs: over nut pockets and sunk screw heads.
        roofs = 0
        for f in s.Faces:
            if f.Surface.TypeId == "Part::GeomPlane" and not (pull and n == "lid") and not any(f.isSame(q) for q in lines) and f.Area > 0.1 * f.BoundBox.DiagonalLength:
                slope = f.normalAt(0, 0).dot(u)
                box = f.BoundBox
                box = f.BoundBox
                if slope < -0.99 and max(box.XLength, box.YLength) < 9.5 and f.Area < 60 and f.Area > 0.05 * max(box.XLength, box.YLength):
                    z = box.ZMin if u.z > 0 else -box.ZMax
                    bed = s.BoundBox.ZMin if u.z > 0 else -s.BoundBox.ZMax
                    if z > bed + 0.01:
                        roofs += f.Area
                elif (shell.latches or hinged and p.pins) and abs(slope + math.cos(math.radians(30))) < 1e-3:
                    roofs += f.Area
        flat = roofs
        if roofs:
            if n == "base" and not p.channels and p.tab_length:
                roofs = 0 if roofs < 1.3 * 3.2 * len(lay.plates) else roofs  # over the tab holes
            sunk = (n == "base" and p.nuts and screwed) or (n == "lid" and p.socket_head and screwed)
            expect(not roofs or sunk or rounded or ((shell.latches or hinged and p.pins) and n in ("base", "lid")), f"{n} has flat roofs {roofs:.1f}")
        expect(o - max(roofs, flat) < (40 if rounded else 0.05), f"{n} overhang {o - roofs:.2f} mm2")
    if shell.lidless:
        r.lid = moved(r.lid, V(0, 0, 500))  # not used
        if not p.channels and not p.tab_length:
            expect(len(r.base.slice(V(0, 0, 1), -0.7 * p.bottom)) == 1, "holes in the floor")
    expect(common(r.base, r.lid) < 0.01, f"base/lid collide {common(r.base, r.lid):.3f}")
    for n, s in (("base", r.base), ("lid", r.lid)):
        expect(common(s, r.contents) < 0.01, f"{n} touches the batteries or contacts {common(s, r.contents):.3f}")
    if gasket:
        expect(common(r.base, r.gasket) < 0.02, "gasket in the base")
        expect(common(r.gasket, r.contents) < 0.01, "gasket touches the contents")

    # Outside size
    lidless = shell.lidless
    everything = [r.base] if lidless else [r.base, r.lid]
    if shell.latches:
        for place in r.clip_placements:
            k = r.clip.copy()
            k.Placement = place.multiply(k.Placement)
            everything.append(k)
            expect(common(k, r.base) + common(k, r.lid) < 0.05, "a latch does not sit free")
    box = Part.makeCompound(everything).BoundBox
    for got, said, least, what in zip((box.XLength, box.YLength, box.ZLength), r.size, (wanted.length_total, wanted.width_total, wanted.height_total), ("length", "width", "height")):
        outside = (hinged or shell.clips or shell.snaps or screwed and shell.screw_place != "Inside") and what != "height"  # they do not count
        expect(got > said - 0.02 if outside else abs(got - said) < 0.02, f"{what} is {got:.2f}, not {said:.2f}")
        noted = any(f"case {what} cannot" in w for w in r.warnings)
        expect(noted if 0 < least < said - 0.01 else said >= least - 0.01 and not noted, f"{what} is {said:.2f}, not {least}")

    # Contacts: held without batteries, but free to slide in past the bump.
    for q in lay.plates:
        s = battery_inside.plate(p.cells, lay, q)
        box = s.BoundBox
        box.enlarge(3)
        near = r.base.common(Part.makeBox(box.XLength, box.YLength, box.ZLength, V(box.XMin, box.YMin, box.ZMin)))
        for d, what in (
            (V(0.5, 0, 0), "in"), (V(-0.5, 0, 0), "out"), (V(0, p.clearance + 0.2, 0), "right"),
            (V(0, -p.clearance - 0.2, 0), "left"), (V(0, 0, -0.1), "down"), (V(0, 0, 0.6), "up"),
        ):
            if what == "up":  # even when leaning against the rails, away from the bump
                d = d + V(-q.end * PLAY, 0, 0)
                if not lay.bumps[q.end]:
                    continue
            expect(common(near, moved(s, d)) > 0.003, f"contact can move {what}")
        for lift in (0.3, 0.7) + tuple(p.plate_height * f for f in (0.3, 0.6, 0.95)):
            t = moved(s, V(-q.end * PLAY / 2, 0, lift))
            left = near.common(t)
            deep = left.BoundBox.XLength if left.Volume > 1e-6 else 0
            if q.terminal and not p.channels and p.tab_length:
                low = moved(battery_inside.plate(p.cells, lay, q), V(-q.end * PLAY / 2, 0, lift)).BoundBox.ZMin
                expect(lift > 0.5 or low < -shell.bottom - 1.4, "tab does not come out of the floor")
            expect(deep <= lay.bump - PLAY / 2 + 0.01, f"contact blocked {deep:.2f} deep when raised {lift:.1f}")

    # Batteries lift straight out, and are kept apart.
    rows = []
    for i, y in enumerate(lay.ys):
        plus, minus = lay.ends(i, p.cells)
        toward = V(math.copysign(1, plus), 0, 0)
        cell = Part.makeCylinder(p.diameter / 2, p.length - p.nub, V(minus, y, lay.axis), toward).fuse(
            Part.makeCylinder(0.19 * p.diameter, p.length, V(minus, y, lay.axis), toward)
        )
        rows.append(cell)
        expect(common(r.base, cell) < 0.01, f"battery {i} does not fit")
        for lift in (1, 1.5, 2, 3, p.diameter / 4, p.diameter / 2, p.diameter):
            hit = r.base.common(moved(cell, V(0, 0, lift)))
            if p.curved:  # only the walls touch it, by as much as they are meant to bend
                deep = max([q.BoundBox.YLength for q in hit.Solids] or [0])
                expect(deep < r.bend + 0.01 and hit.BoundBox.XLength < 2 * lay.rail - 1.9 if hit.Volume > 1e-6 else True, f"battery {i} stuck {deep:.2f} deep at {lift:.0f}")
            else:
                expect(hit.Volume < 0.01, f"battery {i} stuck at {lift:.0f}")
        if p.curved:
            expect(common(r.base, moved(cell, V(0, 0, 1.2))) > 0.1, f"battery {i} is not held")
            # Also a thinner one that lies against either wall
            thin = p.diameter - 1.5 * p.engagement
            slim = Part.makeCylinder(thin / 2, 10, V(-5, y, lay.axis), V(1, 0, 0))
            held = min(max(common(r.base, moved(slim, V(0, d, h))) for h in (1, 2, 3, 4, 5)) for d in (-0.4, 0, 0.4))
            expect(held > 0.01, f"a thin battery {i} falls out")
        R, h = p.diameter / 2, min(p.divider, p.diameter / 2)
        if p.curved:
            h = R
        loose = ROOM / 2 + R - math.sqrt(R * R - (R - h) ** 2) + 0.15  # the wall meets it below its middle
        for d in (-loose, loose):
            if h > 1:
                expect(common(r.base, moved(cell, V(0, d, 0))) > 0.05, f"battery {i} is loose")

    # Wires: there is room for them, and they can be laid in after printing: from above, or
    # sideways where the wall leans over the batteries.  Only the end wall has a closed hole.
    if lay.channels and p.wire_hole:
        r_w = p.wire / 2 - 0.02
        z = p.wire / 2 + 0.05
        low = hinged and abs(ahead.x) > 0.5 and not shell.slots_inside
        hole = battery_inside.exit_height(p.cells, split, low)
        s = lay.out
        a = lay.x0 if s < 0 else lay.x1  # the end wall's inner side
        out, aside, across = V(s, 0, 0), bool(pull) and abs(pull.y) > 0.5, V(0, 1, 0)
        if aside:  # it is in the wall at the open side
            out, across, a = pull, V(1, 0, 0), lay.y0 if pull.y < 0 else lay.y1
        start = V(0, a, 0) if aside else V(a, 0, 0)
        ways = [across * (0.5 * k * sign) for k in range(80) for sign in (1, -1)]
        # It may have moved aside, from what holds the lid.
        found = [w for w in ways if r.base.distToShape(Part.makeLine(start + w + out * 0.2 + up * hole, start + w + out * (p.side + 0.2) + up * hole))[0] > p.wire_hole / 2 - 0.3]
        expect(found, "no wire hole")
        mouth = start + (found[0] if found else V())
        if found and aside:
            mouth = V(s * (lay.back + lay.backing + lay.duct / 2), a, 0)
        yh = 0.0 if aside else mouth.y
        x_in = s * (lay.back + lay.backing + lay.duct / 2)
        for q in lay.plates:
            if not q.terminal:
                continue
            y = lay.ys[q.cells[0]]
            x = q.end * (lay.back + lay.backing + lay.duct / 2)
            path = [V(q.end * (lay.back + p.wire / 2 + 0.05), y, z + 3), V(x, y, z + 3)]
            if q.end != s:
                corner = lay.y1 - p.wire / 2 - 0.05
                path += [V(x, corner, z + 3), V(q.end * lay.rail, corner, z), V(-q.end * lay.rail, corner, z), V(x_in, corner, z + 3)]
            path += [V(x_in, yh, z + 3)]
            line = Part.makePolygon(path)
            v = min(k.distToShape(line)[0] for k in [r.base, r.lid] + rows)
            expect(v >= r_w, f"wire from {'far' if q.end != s else 'near'} contact {q.cells} has only {v:.2f} mm")
            for m, k in zip(path, path[1:]):  # the wire's stretches
                beside = not p.curved and abs(m.y - lay.y1) < p.wire and abs(k.y - m.y) < 1e-6 and abs(k.x - m.x) > 10
                lifts = [V(0, -lay.duct * f, 0) for f in (0.5, 1.0)] if beside else [V(0, 0, f) for f in (3, 7, 12, 20)]
                if beside:
                    k, m = (V(q.x * (1 - 2 / abs(q.x)), q.y, q.z) for q in (k, m))
                if (k - m).Length > 1e-6:
                    for d in lifts:
                        v = r.base.distToShape(Part.makeLine(m + d, k + d))[0]
                        expect(v >= r_w - 0.1, f"wire cannot be laid in: {v:.2f} mm at {m + d}")
        # The hole: straight, and short
        first = out * (1.6 if aside else 0)  # it is wider than the trench that it starts from
        line = Part.makeLine(mouth + first + up * hole, mouth + out * 200 + up * hole)
        v = min(k.distToShape(line)[0] for k in (r.base, r.lid))
        expect(v >= p.wire_hole / 2 - 0.02, f"wire hole is blocked: {v:.2f}")
        if not shell.cover and not shell.snaps and not shell.slots_inside:
            below = Part.makeLine(mouth + out * (p.side + 1.6), mouth + out * 200).extrude(up * -100)
            expect(r.base.common(below.extrude(across * 0.4)).Volume < 0.01, "long bore for the wires")

    if p.curved:
        # The outer walls can bend that far without meeting anything.
        for sign in (-1, 1):
            wall = [q for q in lay.grip.walls(lay, lay.lift + 0.6 * lay.grip.length)][0 if sign < 0 else 1]
            others = r.base.cut(Part.makeCompound(lay.grip.walls(lay, lay.lift - 1)))
            expect(common(others, moved(wall, V(0, sign * r.bend, 0))) < 0.01, "no room for a wall to bend")
            expect(common(others, wall) < 0.01, "a wall is stuck to the rest")

    # Moving the lid
    sag = max((t.sag for t in r.tabs), default=0.0)  # of the wall, where a tab reaches a round corner
    m = r.lid_motion
    if lidless:
        pass
    elif pull:
        slits = p.tab_length and not p.channels
        expect(any("solder tabs" in w for w in r.warnings) == bool(slits), "warning about the tabs")
        parts = [r.contents]
        if lay.channels and p.wire_hole:  # a wire that sticks out of the hole
            parts.append(Part.makeCylinder(p.wire_hole / 2 - 0.05, 60, mouth + up * hole, out))
            expect(common(parts[-1], r.base) < 0.01, "wire hole is not free")
        for d in (0, 0.3, 1, 3, 10, 40, 90):
            lid = moved(r.lid, pull * -d)
            for q in parts:
                expect(common(q, lid) < 0.01, f"cover hits tabs, batteries or wires at {d}")
            hit = r.base.common(lid) if d else None
            deep = max([min(q.BoundBox.XLength, q.BoundBox.YLength) for q in hit.Solids] or [0]) if d and hit.Volume > 1e-6 else 0
            expect(deep < p.engagement + sag + 0.02, f"cover jams {deep:.2f} at {d}")
        expect(holding(r.base, moved(r.lid, pull * -0.6)) > 0.1, "snap does not hold")
        expect(holding(r.base, moved(r.lid, pull * 0.2)) > 1, "cover has no stop")
        side = V(pull.y, pull.x, 0)
        for d in (side * 0.4, side * -0.4, up * 0.4, up * -0.4):
            expect(holding(r.base, moved(r.lid, d)) > 1, "cover is loose")
        expect((m.Rotation.multVec(up) + pull).Length < 1e-6, "joint direction")
    elif hinged:
        expect(90 <= r.lid_angle <= (180 if p.pins else 110), f"lid angle {r.lid_angle:.0f}")
        if p.pins:
            held = pinned(replace(r, **r.built), shell, expect).base
            held.Placement = r.turn.inverse() * held.Placement
            expect(common(held, r.contents) < 0.01, "a hinge's screw is in the batteries")
            r.base = held
            expect(f"x {shell.screw_length:g} mm" in r.hardware, "hinge screws: " + r.hardware)
        expect(holding(r.base, moved(r.lid, up * 0.6)) > 0.1, "hooks do not hold the lid")
        expect(holding(r.base, by(r.lid, m, turn(-2))) > 0.3, "lid can turn past closed")
        snap = snapped or shell.spring
        for a in (0.5, 1, 2, 4, 7, 11, 16, 22, 30, 45, 70, r.lid_angle):
            hit = r.base.common(by(r.lid, m, turn(a)))
            if snap and hit.Volume > 1e-6:
                # Only the tabs may touch, and by no more than they can bend.
                hit = local(hit)
                expect(hit.BoundBox.YMax < local(r.base).BoundBox.YMin + p.side + 5.5, f"lid hits the base at {a} degrees")
                deep = max(q.BoundBox.YLength for q in hit.Solids)
                expect(deep < r.bend * (1.2 if shell.spring else 1) + 0.06, f"tabs bend {deep:.2f} at {a} degrees")
            else:
                expect(hit.Volume < 0.02, f"lid hits the base at {a} degrees: {hit.Volume:.3f}")
            v = sum(common(by(r.lid, m, turn(a)), c) for c in rows)
            expect(v < 0.01, f"lid hits the batteries at {a} degrees: {v:.2f}")
        if snap:
            hit = max(common(r.base, by(r.lid, m, turn(a))) for a in (0.2, 0.5, 1, 2, 4))
            expect(hit > 0.05, "snap does not hold")
        for d in (-1.0, 1.0) if snap else ():
            stuck = common(r.base, moved(r.lid, ahead * d))
            expect(stuck > 0.3, f"lid shifts {d:+.0f} mm off its hinge: {stuck:.2f}")
    elif shell.slide:
        off = m.Rotation.multVec(up)
        expect(holding(r.base, moved(r.lid, up * 0.5)) > 1, "lid lifts off")
        expect(holding(r.base, moved(r.lid, V(off.y, off.x, 0) * 0.6)) > 1, "lid moves sideways")
        expect(holding(r.base, moved(r.lid, off * -0.6)) > 0.5, "lid slides through")
        for d in (0.5, 1, 2, 5, 20, p.length):
            hit = r.base.common(moved(r.lid, off * d))
            deep = hit.BoundBox.ZLength if hit.Volume > 1e-6 else 0
            limit = p.engagement + 0.01 if not shell.slide_screw and d < 5 else 0.001
            expect(deep <= limit, f"lid hits {deep:.2f} deep sliding {d}")
        if not shell.slide_screw:
            expect(holding(r.base, moved(r.lid, off * 0.8)) > 0.1, "snap does not hold")
    else:
        for d in (0.3, 1, 3, 10, 30):
            hit = r.base.common(moved(r.lid, up * d))
            if shell.cover or shell.snaps:
                deep = max([min(q.BoundBox.XLength, q.BoundBox.YLength) for q in hit.Solids] or [0])
                expect(deep < p.engagement + sag + 0.02, f"cover jams {deep:.2f} at {d}")
            else:
                expect(hit.Volume < 0.001, f"lid does not lift off at {d}")
        if shell.cover or shell.snaps:
            expect(holding(r.base, moved(r.lid, up * 0.6)) > 0.1, "snap does not hold")
        if shell.cover or not gasket:
            expect(holding(r.base, moved(r.lid, up * -0.2)) > 1, "cover has no stop")
    if shell.latches and not shell.draw_latch:
        place = r.clip_placements[0]
        clip = r.clip.copy()
        clip.Placement = place.multiply(clip.Placement)
        axis = place.multiply(r.clip_motion)
        for a in (0, 5, 45, 95):
            v = common(by(clip, axis, turn(a)), r.base) + common(by(clip, axis, turn(a)), r.lid)
            expect(v < 0.05, f"latch hits at {a} degrees: {v:.3f}")
        expect(clip.BoundBox.ZMin > r.base.BoundBox.ZMin - 0.01, "latch below the case")
    if screwed:
        # The hole is free for the screw, and the grip is where the tip goes.
        head = lid_screws.head(shell)
        top = r.lid.BoundBox.ZMax
        seat = top - head.recess
        near_base, near_lid = local(r.base), local(r.lid)
        if shell.slide_screw:
            x1 = near_base.BoundBox.XMax - lid_screws.end_radius(shell, head)
            spots = [(x1, y) for y in screw_place(near_lid, x1, top)]
        else:
            spots = [(q.x, q.y) for q in (home.multVec(V(post.x, post.y)) for post in r.posts)]
        expect(len(spots) >= (1 if hinged or shell.slide else 2), "too few screws")
        for x1, y in spots:
            if not shell.slide_screw:  # the heads may be sunk, to reach deeper
                edge = V(x1 + head.diameter / 2 + 0.08 if not p.socket_head else x1 + screws.socket_head(p.screw)[0] / 2 - 0.05, y, 0)
                seat = next(z for z in (top - 0.02 - 0.05 * k for k in range(800)) if near_lid.isInside(edge + up * z, 1e-4, False)) + 0.05
            tip = seat - p.lid_screw_length
            shank = Part.makeCylinder(p.screw / 2, top - tip, V(x1, y, tip))
            v, u = common(shank, near_base), common(shank, near_lid)
            expect(v <= 0.01, f"screw blocked in the base {v:.2f}")
            expect(u <= 0.01, f"screw blocked in the lid {u:.2f}")
            ring = Part.makeCylinder(p.screw / 2 + 0.7, 40, V(x1, y, tip)).cut(Part.makeCylinder(p.screw / 2 + 0.5, 40, V(x1, y, tip)))
            expect(common(ring, near_lid) > 0.1, "nothing under the screw head")
            # Roofs over nuts and heads: bridges beside a slot, bridges across it, then a round hole
            roofs = []
            if p.nuts:
                roofs.append(("nut", near_base, tip + screws.nut_size(p.screw)[1] + 0.5, p.layer))
            if p.socket_head:
                roofs.append(("head", near_lid, seat, -p.layer))
            e = p.screw / 2 + p.clearance + 0.05
            for what, part, z, step in roofs:
                solid = lambda dx, dy, k: part.isInside(V(x1 + dx, y + dy, z + (k + 0.5) * step), 1e-4, False)
                got = [[solid(e + 0.15, 0, k), solid(0, e + 0.15, k), solid(e - 0.05, e - 0.05, k)] for k in range(3)]
                want = [[True, False, False], [True, True, False], [True, True, True]]
                across = [[k[1], k[0], k[2]] for k in want]  # a nut may go in from another side
                expect(got in (want, across), f"bridges over the {what}: {got}")
    print(f"{'FAIL' if bad else 'ok  '} {name} strain={r.strain:.4f} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(bad)} {r.warnings or ''}")
    return not bad


def main():
    ok = True
    for closure in os.environ.get("CLOSURE", ",".join(CLOSURES)).split(","):
        for vn in os.environ.get("VARIANTS", ",".join(VARIANTS)).split(","):
            if vn.startswith("pull") and closure != "cover":
                continue
            try:
                ok &= check(f"{closure}/{vn}", case(**{**CLOSURES[closure], **VARIANTS[vn]}))
            except CaseError as e:
                ok = False
                print(f"REFUSED {closure}/{vn}: {e}")
            except Exception:
                ok = False
                print(f"CRASH {closure}/{vn}\n{traceback.format_exc()}")
            sys.stdout.flush()
    print("ALL OK" if ok else "SOME FAILED")


if "BATTERY_HELPERS" not in os.environ:  # test_board.py uses the functions above
    main()
