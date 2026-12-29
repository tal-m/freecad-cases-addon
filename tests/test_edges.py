# SPDX-License-Identifier: MIT
"""Fillets and chamfers around cases, and posts at round corners.  Run: freecadcmd tests/test_edges.py  (PART=, ONLY= limit)."""

import os
import sys
import time
import traceback
from dataclasses import replace

import FreeCAD as App

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [HERE, os.path.join(HERE, "tests")]
for name in ("HELPERS", "HELPERS_ONLY", "BATTERY_HELPERS", "BOARD_HELPERS"):  # the other tests' functions, without running them
    os.environ[name] = "1"

import test_battery
import test_board
import test_closures
import test_geometry
from test_geometry import BASE, common, enclosed, overhang, poly

from freecad.snapfitcase import naming
from freecad.snapfitcase.geometry import boards, screw_posts, sketch_case
from freecad.snapfitcase.geometry.edges import CHAMFER, FILLET, Edge
from freecad.snapfitcase.geometry.outline import Outline, Rect
from freecad.snapfitcase.geometry.shell import Params

V = App.Vector
UP = V(0, 0, 1)
ELL = lambda: poly((0, 0), (60, 0), (60, 20), (30, 20), (30, 40), (0, 40))
RECT = lambda: poly((0, 0), (60, 0), (60, 40), (0, 40))


def section(shape, z):
    return sum(f.Area for f in test_geometry.slices(shape, UP, [z]) if f)


def compare(plain, made, edge, long, where, expect, around=0.75):
    """made is plain with the edge around the bottom and top.  where: {"Bottom" or "Top": its parts}
    long: about how long the edge is; around: at least this share of it is there"""
    for end, parts in where.items():
        expect(end in made.trimmed, f"no edge at the {end.lower()}")
        if end not in made.trimmed:
            continue
        low, high = made.trimmed[end]
        expect(abs(high - low - edge.size) < 1e-6, f"the edge at the {end.lower()} is {high - low:.2f} mm")
        z = low + 0.02 if end == "Bottom" else high - 0.02
        lost = sum(section(getattr(plain, n), z) - section(getattr(made, n), z) for n in parts)
        inset = edge.inset(0.02, edge.size)
        expect(around * inset * long < lost < 1.3 * inset * long, f"{end}: {lost:.0f} mm2 less, not {inset * long:.0f}")
    for n in ("base", "lid"):
        a, b = getattr(plain, n), getattr(made, n)
        expect(b.isValid() and len(b.Solids) == 1 and b.isClosed(), f"{n} is not a valid solid")
        expect(b.cut(a).Volume < 0.01, f"{n} has something more")
        ends = [made.trimmed[end] for end, parts in where.items() if n in parts and end in made.trimmed]
        for q in a.cut(b).Solids:
            if q.Volume > 0.01:
                box = q.BoundBox
                expect(any(low - 0.01 < box.ZMin and box.ZMax < high + 0.01 for low, high in ends), f"{n} lost something elsewhere, {box}")
        if edge.kind == CHAMFER:
            up = UP if n == "base" else UP * -1
            expect(overhang(b, up) < overhang(a, up) + 0.05, f"{n} overhang {overhang(b, up):.2f}")
    expect(common(made.base, made.lid) < common(plain.base, plain.lid) + 0.02, "base and lid collide")


OUTLINE = {
    "snap": {}, "clips": dict(clips=True), "latch": dict(hooks=True, teardrop=True), "latch_low": dict(hooks=True, gasket=0, split_height=9, total_height=20),
    "pins": dict(hooks=True, pins=True, teardrop=True), "spring": dict(hooks=True, spring=True), "screws": dict(screws=True),
    "slots_low": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=False, gasket=0, total_height=22, split_height=18),
    "flush_low": dict(hooks=True, inside_spring=True, slots_inside=True, flush_back=True, gasket=0, total_height=22, split_height=18),
    "screws_in": dict(screws=True, screw_place="Inside", gasket=0, corner=4.0),
    **{n: test_closures.VARIANTS[n] for n in ("corner", "corner_sharp", "slots_out", "lip_pins", "flush_screws", "slide", "slide_screw", "cover_grip", "drawer", "none")},
}


def outlines():
    for name, wire in (("rect", RECT), ("ell", ELL), ("circle", test_geometry.OUTLINES["circle"]), ("l_fillet", test_geometry.OUTLINES["l_fillet"])):
        for variant, more in OUTLINE.items():
            if name != "rect" and variant not in ("snap", "latch", "screws", "cover_grip", "none"):
                continue
            for edge in (Edge(CHAMFER, 1.0), Edge(FILLET, 1.5)):
                yield f"{name}/{variant}/{edge.kind}", lambda expect, wire=wire, more=more, edge=edge: outline(wire(), more, edge, expect)


def outline(wire, more, edge, expect):
    p = Params(**{**BASE, **more})
    plain, made = (enclosed(wire, q) for q in (p, replace(p, bottom_edge=edge, top_edge=edge)))
    where = {"Bottom": ("lid",)} if p.drawer else {"Bottom": ("base",)}
    if not p.lidless:
        where["Top"] = ("base", "lid") if p.slide or as_high_behind(p) else ("lid",)
    compare(plain, made, edge, Outline(wire).at(p.side).OuterWire.Length, where, expect, 0.6 if p.total_height <= 20 else 0.75)
    names = naming.for_enclosure(made, made.shell, Outline(wire, rounding=p.rounding), [(f"g{i}", e) for i, e in enumerate(wire.Edges, 1)])
    for n in ("base", "lid"):
        got = [k for k, v in names[n].items() if v.startswith("Face")]
        expect(len(got) == len(getattr(made, n).Faces), f"{n}: not all faces have names")
        if not p.sideways and not (p.lidless and n == "lid") and not (p.cover and p.corner == 0 and len(wire.Edges) > 6):  # small arcs vanish far outside
            prefix = "BottomEdge_g" if n == "base" else "TopEdge_g"
            expect(all(any(k.startswith(f"{prefix}{i}") for k in got) for i in range(1, len(wire.Edges) + 1)), f"{n}: an edge has no name")


def as_high_behind(p):
    """Whether the wall behind a lid on slots inside comes near its top."""
    return p.slots_inside and p.total_height <= 22


def cells():
    for closure in test_battery.CLOSURES:
        for edge in (Edge(CHAMFER, 0.8), Edge(FILLET, 0.8 if closure == "snaps" else 1.0)):  # there the skirt limits it
            yield f"{closure}/{edge.kind}", lambda expect, closure=closure, edge=edge: battery(closure, edge, expect)
    for closure in ("in_snap", "in_catch", "hinge_screws"):
        for edge in (Edge(CHAMFER, 0.8), Edge(FILLET, 1.5)):  # with a wall behind the lid that is as high
            yield f"{closure}, slots/{edge.kind}", lambda expect, closure=closure, edge=edge: battery(closure, edge, expect, slots_inside=True)


def battery(closure, edge, expect, **more):
    p = test_battery.case("AA", count=2, channels=True, **test_battery.CLOSURES[closure], **more)
    build = lambda p: sketch_case.build(boards.Drawing(), p)
    plain, made = build(p), build(replace(p, shell=replace(p.shell, bottom_edge=edge, top_edge=edge)))
    where = {"Bottom": ("base",)}
    if not p.shell.lidless:
        where["Top"] = ("base", "lid") if p.shell.slide or more else ("lid",)
    x, y, _z = made.size
    behind = x if more else 0  # along the back, both the lid and the wall behind it have one
    compare(plain, made, edge, 2 * (x + y) + behind - 10, where, expect, 0.5 if p.shell.clips else 0.6)
    names = naming.for_sketch_case(made, p)
    expect(all(sum(v.startswith("Face") for v in names[n].values()) == len(getattr(made, n).Faces) for n in ("base", "lid")), "not all faces have names")


BOARDS = {
    "usual": (test_board.board(70, 50, 3.5), {}, {}),
    "hooks": (test_board.board(70, 50, 3.5), dict(gasket=1.6, **test_board.HOOKS), {}),
    "screws": (test_board.board(70, 50, 3.5), dict(corner=4.0, **test_board.SCREWS), {}),
    "through": (test_board.board(70, 50, 3.5), {}, dict(route=boards.THROUGH)),
    "alone": (test_board.board(70, 50, 3.5), dict(lip=1.2, **test_board.FLUSH), dict(layout=boards.ALONE)),
    "alone_ell": (test_board.ELL, dict(lip=1.2), dict(layout=boards.ALONE, on_lid=True)),
    "one": (test_board.board(70, 50, 3.5), dict(gasket=1.6), dict(layout=boards.ONE_LID)),
    "two": (test_board.board(70, 50, 3.5), dict(**test_board.HOOKS), dict(layout=boards.TWO_LIDS)),
}


def on_boards():
    for name in BOARDS:
        yield name, lambda expect, name=name: board(*BOARDS[name], Edge(CHAMFER, 1.0), expect)


def board(where, sh, other, edge, expect):
    drawing = test_board.drawn(*where)
    p = boards.BoardParams(cells=test_battery.params("AA", count=2, channels=other.get("layout", boards.ALONE) != boards.ALONE), shell=test_board.shell(**sh), **other)
    p = replace(p, battery_shell=replace(p.shell, hooks=False, screws=True))
    q = replace(p, shell=replace(p.shell, bottom_edge=edge, top_edge=edge))
    plain, made = sketch_case.build(drawing, p), sketch_case.build(drawing, q)
    x, y, _z = made.size
    notes = [w for w in made.warnings if w not in plain.warnings]
    if notes:  # limited by the heads of screws from below
        expect(p.route == boards.THROUGH and "limited" in notes[0], notes[0])
        edge = Edge(edge.kind, made.trimmed["Bottom"][1] - made.trimmed["Bottom"][0])
        compare(plain, made, edge, 2 * (x + y), {"Bottom": ("base",)}, lambda ok, text: "elsewhere" in text or expect(ok, text), 0.6)
        return
    compare(plain, made, edge, 2 * (x + y), {"Bottom": ("base",), "Top": ("lid",)}, expect, 0.35 if p.beside else 0.6)
    if made.battery_lid.Volume > 1.01:
        expect(plain.battery_lid.Volume - made.battery_lid.Volume > 20, "the battery lid has no edge")
    names = naming.for_sketch_case(made, q)
    expect(all(sum(v.startswith("Face") for v in names[n].values()) == len(getattr(made, n).Faces) for n in ("base", "lid")), "not all faces have names")


def limits():
    def large(expect):
        for kind, bottom, top in ((FILLET, 3.35, 2.15), (CHAMFER, 2.05, 1.25)):
            edge = Edge(kind, 9.0)
            r = enclosed(RECT(), Params(**{**BASE, "cover": True, "bottom_edge": edge, "top_edge": edge}))
            got = [r.trimmed[end][1] - r.trimmed[end][0] for end in ("Bottom", "Top")]
            expect(abs(got[0] - bottom) < 0.06 and abs(got[1] - top) < 0.06 and sum("is limited to" in w for w in r.warnings) == 2, f"{kind}: {got} {r.warnings}")
            for name, z in (("base", -0.6), ("lid", 36.6)):  # nothing is cut open
                s = getattr(r, name)
                expect(s.isValid() and len(s.Solids) == 1 and s.isInside(V(30, 20, z), 1e-3, False), f"{name} {kind}")

    def one(expect):
        edge = Edge(CHAMFER, 1.0)
        r = enclosed(RECT(), Params(**{**BASE, "bottom_edge": edge}))
        expect(list(r.trimmed) == ["Bottom"] and not any("chamfer" in w for w in r.warnings), "only the base")
        r = enclosed(RECT(), Params(**{**BASE, "top_edge": edge}))
        expect(list(r.trimmed) == ["Top"], "only the lid")

    yield "large", large
    yield "one", one


def posts():
    """Screws at round corners: only the posts themselves, and what joins them to the wall from outside, may stand out."""
    for shape, wire, contents in (("rect", RECT, None), ("contents", RECT, [Rect(3, 57, 3, 37)]), ("low", RECT, [Rect(6, 54, 6, 34)]), ("ell", ELL, None)):
        for corner in (0.0, 1.0, 4.0, 8.0):
            for inside in (False, True):
                more = dict(screws=True, screw_place="Inside" if inside else "Outside", corner=corner, contents=contents, gasket=0, total_height=30, split_height=20, side=2.4, nozzle=0.6, layer=0.3)
                yield f"{shape}/{corner:g}/{'in' if inside else 'out'}", lambda expect, wire=wire, more=more: at_corners(wire(), more, expect)


def at_corners(wire, more, expect):
    p = Params(**{**BASE, **more})
    r = enclosed(wire, p)
    skin = r.skin or Outline(wire, rounding=p.rounding)
    for n, z0, z1 in (("base", p.bed - 1, p.split_height + 1), ("lid", p.parting - 1, p.roof + 1)):
        s = getattr(r, n)
        expect(s.isValid() and len(s.Solids) == 1, f"{n} is not a valid solid")
        fine = skin.prism(p.side, z0, z1)
        if p.screw_place != "Inside":
            fine = fine.fuse([replace(q, ways=[way for way in q.ways if way[0].dot(q.out) < -0.999]).column(z0, z1, 0.01) for q in r.posts])
        more = sum(q.Volume for q in s.cut(fine).Solids)
        expect(more < 0.02, f"{more:.2f} mm3 of the {n} stick out")
    seat = screw_posts.head(p)
    for q in r.posts:
        around = p.insert_hole / 2 + 1.0
        ring = [V(q.x + around * x, q.y + around * y, p.split_height - 2) for x, y in ((1, 0), (0, 1), (-1, 0), (0, -1), (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7))]
        expect(all(r.base.isInside(at, 1e-4, True) for at in ring) and seat.radius >= around, "little plastic around an insert")


PARTS = dict(outlines=outlines, cells=cells, boards=on_boards, limits=limits, posts=posts)


def main():
    ok, only, share = True, os.environ.get("ONLY", ""), os.environ.get("SHARE", "0/1").split("/")
    jobs = [(part, *job) for part in os.environ.get("PART", ",".join(PARTS)).split(",") for job in PARTS[part]() if only in job[0]]
    for part, name, run in jobs[int(share[0]) :: int(share[1])]:
        bad, t0 = [], time.time()
        try:
            run(lambda fine, text: fine or bad.append(text))
        except Exception:
            bad.append(traceback.format_exc())
        ok &= not bad
        print(f"{'FAIL' if bad else 'ok  '} {part} {name} {time.time() - t0:.1f}s {'; '.join(bad)}")
        sys.stdout.flush()
    print("ALL OK" if ok else "FAILED")


main()
