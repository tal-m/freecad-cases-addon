# SPDX-License-Identifier: MIT
"""Checks of cases with only a board.  Run: freecadcmd tests/test_alone.py  (VARIANTS=a,b and MOUNTS=base,lid limit)."""

import time
from dataclasses import replace

import FreeCAD as App
from helpers import chosen, common, moved, overhang, run_checks, started
from test_battery import params
from test_board import CATCH, ELL, FLUSH, HEXAGON, HOOKS, INSIDE, N06, SCREWS, SPRING, board, drawn, inside_snaps, inside_springs, lid_screws_fit, nut_goes_in, round_board, shell, sunk_roof

from freecad.snapfitcase.geometry.closures import kinds
from freecad.snapfitcase.geometry.closures import enclosure
from freecad.snapfitcase.geometry.contents import boards, sketch_case

V, UP = App.Vector, App.Vector(0, 0, 1)
USUAL, WANTED = board(70, 50, 3.5), dict(length_total=100, width_total=80, height_total=45)

# name: (board, shell, other parameters)
VARIANTS = {
    "snaps": (USUAL, {}, {}),
    "nuts": (USUAL, dict(gasket=1.6), dict(nuts=True)),
    "lip": (USUAL, dict(lip=1.2), {}),
    "n06": (USUAL, dict(lip=1.2, **N06), {}),
    "clips": (USUAL, dict(closure=kinds.CLIPS, gasket=1.6), {}),
    "screws": (USUAL, dict(closure=kinds.SCREWS), {}),
    "compact": (USUAL, dict(lip=1.2, **SCREWS), {}),
    "flush": (USUAL, FLUSH, WANTED),
    "hooks": (USUAL, dict(gasket=1.6, **HOOKS), {}),
    "pins": (USUAL, dict(hinge=kinds.PINS, lip=1.2, **HOOKS), {}),
    "spring": (USUAL, dict(lip=1.2, **SPRING), WANTED),
    "slots": (USUAL, dict(hinge=kinds.SLOTS, lip=1.2, **SPRING), {}),
    "in_snap": (USUAL, dict(hinge=kinds.SLOTS_INSIDE, **INSIDE), dict(below=12.0)),
    "in_catch": (USUAL, dict(hinge=kinds.SLOTS_INSIDE, lip=1.2, **CATCH), WANTED),
    "wanted": (USUAL, dict(lip=1.2), WANTED),
    "flat": (USUAL, dict(lip=1.2, **SPRING), dict(below=5.5, above=6.0)),
    "middle": (board(70, 50, 3.5, more=[(35, 25)]), {}, dict(nuts=True)),
    "near": (board(60, 40, 2.5), dict(gasket=1.6, **HOOKS), dict(nuts=True)),
    "near_spring": (board(60, 40, 2.5), dict(hinge=kinds.SLOTS, **SPRING), dict(below=12.0)),
    "near_in": (board(60, 40, 2.5), dict(hinge=kinds.SLOTS_INSIDE, **CATCH), dict(below=12.0)),
    "round": (round_board(30), dict(lip=1.2), {}),
    "round_nuts": (round_board(30), dict(gasket=1.6), dict(nuts=True)),
    "hexagon": (HEXAGON, dict(lip=1.2, **SPRING), {}),
    "ell": (ELL, dict(corner=4.0), {}),
    "ell_in": (ELL, INSIDE, dict(below=12.0)),
    "ell_flush": (ELL, dict(lip=1.2, **FLUSH), dict(length_total=130, height_total=40)),
    "small": (board(25, 18, 2.5, 2.2), dict(lip=1.2), {}),
}


def check(name, on_lid):
    t0 = time.time()
    (outline, holes), sh, other = VARIANTS[name]
    p = boards.BoardParams(cells=params("AA"), shell=shell(**sh), layout=boards.ALONE, on_lid=on_lid, **{"above": 10.0, **other})
    r = sketch_case.build(drawn(outline, holes), p)
    took, bad = time.time() - t0, []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    parts = [("base", r.base), ("lid", r.lid)] + ([("gasket", r.gasket)] if p.shell.gasket else [])
    for n, s in parts:
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} is not a valid solid")
    for a, s, b, q in (("base", r.base, "lid", r.lid), ("base", r.base, "contents", r.contents), ("lid", r.lid, "contents", r.contents)):
        expect(common(s, q) < 0.05, f"{a} and {b} overlap by {common(s, q):.2f}")

    # Printing: the base upright, the lid upside down
    plain = enclosure.build(r.room, r.shell)
    sunk = sum(sunk_roof(p, f) for f in r.fixings)
    for n, up, extra in (("base", UP, 0 if on_lid else sunk), ("lid", UP * -1, sunk if on_lid else 0)):
        more = overhang(getattr(r, n), up) - overhang(getattr(plain, n), up)
        expect(more < extra + 0.1, f"{n} overhang {more:.2f} more, not {extra:.2f}")

    # The board is where it should be, rests on its posts, and comes out away from them
    plate, away, holder = r.contents.Solids[0], UP * (-1 if on_lid else 1), r.lid if on_lid else r.base
    box, ceiling = plate.BoundBox, r.shell.total_height
    expect(abs(box.ZMin - r.below) < 1e-5 and abs(box.ZLength - p.thickness) < 1e-5, f"board at {box.ZMin:.2f}, not {r.below:.2f}")
    expect(abs(ceiling - box.ZMax - p.above) < 1e-5 if on_lid else r.below == p.below and ceiling - box.ZMax > p.above - 1e-5, "distance to the lid")
    expect(r.below > p.below - 1e-5, "too little room below the board")
    rest = common(moved(plate, away * -0.05), holder)
    expect(rest > 0.15 * len(r.fixings), f"posts do not carry the board {rest:.2f}")
    for d in (0.5, 2, 6, 15, 40):
        expect(common(moved(plate, away * d), holder) < 0.02, f"board jams at {d}")
    screws = r.contents.Solids[1:]
    expect(len(screws) == len(holes), f"{len(screws)} screws")
    if p.nuts:
        seen = replace(r, base=r.lid.mirror(V(0, 0, ceiling / 2), UP)) if on_lid else r
        expect(all(nut_goes_in(p, f, seen) for f in r.fixings), "no way in for a nut")

    # The lid opens, with the board if that is on it, or there is a note
    noted = any("touches the base" in w for w in r.warnings)
    expect(noted == (name == "flat" and on_lid), "note about the way the lid opens")
    for step in (1, 2, 4, 8, 15, 30, 60, 85) if p.shell.hinged else (0.5, 2, 5, 12, 30):
        move = App.Placement(V(), App.Rotation(UP, step)) if p.shell.hinged else App.Placement(UP * step, App.Rotation())
        opened = r.contents.transformed((r.lid_motion * move * r.lid_motion.inverse()).toMatrix(), True) if on_lid else r.contents
        if on_lid:
            expect(noted or common(opened, r.base) < 0.05, f"board hits the base when opened by {step}: {common(opened, r.base):.2f}")
        else:
            lid = r.lid.transformed((r.lid_motion * move * r.lid_motion.inverse()).toMatrix(), True)
            expect(common(lid, opened) < 0.05, f"lid hits the board when opened by {step}")
    if p.shell.inside_snap:
        inside_snaps(r, p, expect)
    if p.shell.inside_spring:
        inside_springs(r, p, expect)
    if p.shell.screws:
        lid_screws_fit(r, p, expect)
    for want, is_ in zip((p.length_total, p.width_total, p.height_total), r.size):
        expect(not want or (is_ >= want - 1e-4 if r.shape else abs(want - is_) < 1e-4), f"not the wanted size {r.size}")
    for face, (place, lines) in r.faces.items():
        names = [n for n, _l in lines]
        expect(len(set(names)) == len(names) and not any(n.startswith(("Tray", "Batter")) for n in names), f"{face}: lines")
        normal, body = place.Rotation.multVec(UP), r.lid if face == "Top" else r.base
        ends = [normal.dot(f.CenterOfMass) for f in body.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).dot(normal) > 0.999]
        expect(r.shape or any(abs(normal.dot(place.Base) - k) < 1e-4 for k in ends), f"{face} plane is not on the case")
    if name == "snaps":
        expect(not r.warnings, "should need no notes")
    size = " x ".join(f"{v:.1f}" for v in r.size)
    print(f"{'FAIL' if bad else 'ok  '} {name} {'lid' if on_lid else 'base'} {size} {took:.1f}+{time.time() - t0 - took:.1f}s {'; '.join(bad)} {r.hardware} {r.warnings or ''}")
    return not bad


if started(__file__):
    run_checks((f"{name} {mount}", lambda name=name, mount=mount: check(name, mount == "lid")) for name in chosen("VARIANTS", VARIANTS) for mount in chosen("MOUNTS", ("base", "lid")))
