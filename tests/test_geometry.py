# SPDX-License-Identifier: MIT
"""Geometry checks.  Run: freecadcmd tests/test_geometry.py  (CASES=a,b limits outlines)."""

import math
import os
import sys
import time
import traceback

HERE = "/root/.local/share/FreeCAD/v26-3/Mod/SnapFitCase" if "__file__" not in globals() else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "freecad", "snapfitcase"))

import FreeCAD as App
import Part
import geometry as g

V = App.Vector


def poly(*pts):
    pts = [V(x, y, 0) for x, y in pts]
    return Part.makePolygon(pts + pts[:1])


def rounded(a, b, r):
    w = poly((0, 0), (a, 0), (a, b), (0, b))
    s = Part.Face(w).extrude(V(0, 0, 1))
    s = s.makeFillet(r, [e for e in s.Edges if e.BoundBox.ZLength > 0.5])
    return [f for f in s.Faces if f.BoundBox.ZMax < 1e-6][0].OuterWire


def spline():
    c = Part.BSplineCurve()
    c.interpolate([V(30, 0), V(15, 22), V(-10, 18), V(-34, 5), V(-20, -20), V(8, -16)], PeriodicFlag=True)
    return Part.Wire(c.toShape())


def l_fillet():
    s = Part.Face(poly((0, 0), (80, 0), (80, 35), (35, 35), (35, 70), (0, 70))).extrude(V(0, 0, 1))
    s = s.makeFillet(5, [e for e in s.Edges if e.BoundBox.ZLength > 0.5])
    return [f for f in s.Faces if f.BoundBox.ZMax < 1e-6][0].OuterWire


OUTLINES = {
    "rect": lambda: poly((0, 0), (80, 0), (80, 50), (0, 50)),
    "rounded": lambda: rounded(70, 45, 6),
    "circle": lambda: Part.Wire(Part.makeCircle(25)),
    "small_circle": lambda: Part.Wire(Part.makeCircle(9)),
    "ell": lambda: poly((0, 0), (80, 0), (80, 35), (35, 35), (35, 70), (0, 70)),
    "l_fillet": l_fillet,
    "ellipse": lambda: Part.Wire(Part.Ellipse(V(), 35, 22).toShape()),
    "spline": spline,
    "triangle": lambda: poly((0, 0), (70, 0), (20, 50)),
    "hexagon": lambda: poly(*[(30 * math.cos(i * math.pi / 3), 30 * math.sin(i * math.pi / 3)) for i in range(6)]),
}

BASE = dict(
    total_height=36, split_height=18, nozzle=0.4, layer=0.2, side=2, bottom=1.2, top=1.2, gasket=1.6,
    clearance=0.15, engagement=0.4, tab_width=12, tab_spacing=40, clips=False,
)
VARIANTS = {
    "snap": {},
    "snap_nogasket": dict(gasket=0),
    "snap_n06": dict(nozzle=0.6, layer=0.3, engagement=0.6, side=2.4, clearance=0.2),
    "snap_thin_g3": dict(side=1.4, gasket=3),
    # Allowed with a warning
    "thin_wall": dict(side=1.0),
    "thin_n06": dict(side=1.2, nozzle=0.6, layer=0.3, engagement=0.6, gasket=0),
    "short_tabs": dict(split_height=3),
    "short_nogasket": dict(split_height=4, gasket=0),
    "thin_clips": dict(clips=True, side=0.6),
    "clips": dict(clips=True),
    "clips_nogasket": dict(clips=True, gasket=0),
}


def overhang(shape, up):
    """Area of faces steeper than 45 degrees that are not on the bed.

    3 degrees of slack, because flat facets on a 45 degree cone are not exactly 45.
    """
    pts, tris = shape.tessellate(0.02)
    bed = min(p.dot(up) for p in pts)
    bad = 0.0
    for a, b, c in tris:
        a, b, c = pts[a], pts[b], pts[c]
        n = (b - a).cross(c - a)
        if n.Length < 1e-9:
            continue
        if n.dot(up) / n.Length < -math.cos(math.radians(42)) and max(a.dot(up), b.dot(up), c.dot(up)) > bed + 0.01:
            bad += n.Length / 2
    return bad


def moved(s, v):
    s = s.copy()
    s.translate(v)
    return s


def common(a, b):
    return a.common(b).Volume


def check(name, wire, variant):
    p = g.Params(**{**BASE, **variant})
    t0 = time.time()
    r = g.build(wire, p)
    took = time.time() - t0
    bad = []

    def expect(ok, text):
        if not ok:
            bad.append(text)

    up = V(0, 0, 1)
    parts = {"base": (r.base, up), "lid": (r.lid, up * -1), "gasket": (r.gasket, up), "clip": (r.clip, up)}
    for n, (s, u) in parts.items():
        expect(s.isValid() and len(s.Solids) == 1 and s.isClosed(), f"{n} not a valid solid")
        o = overhang(s, u)
        expect(o < 0.05, f"{n} overhang {o:.2f} mm2")
    inner = g.Outline(wire).prism(0, 0, p.total_height)
    for n in ("base", "lid", "gasket"):
        v = common(inner, parts[n][0])
        expect(v < 0.01, f"{n} intrudes {v:.3f}")
    v = common(r.base, r.lid)
    expect(v < 0.02, f"base/lid collide {v:.3f}")
    v = common(r.base, r.gasket)
    expect(v < 0.02, f"base/gasket collide {v:.3f}")
    # Lifting the lid must meet resistance.
    lifted = moved(r.lid, up * (0.5 if not p.clips else 0.3))
    if p.side < 1.3 or p.split_height < 10:
        expect(any("side wall" in w or "tabs are only" in w for w in r.warnings), "no warning given")
    if not p.clips:
        v = common(r.base, lifted)
        expect(v > 0.02 * len(r.tabs), f"snap does not engage {v:.3f}")
        # A tab only has to flex by the engagement.
        v = common(r.lid, g.Outline(wire).prism(p.side - p.engagement - 0.01, -5, p.split_height))
        expect(v < 0.05, f"ridge deeper than engagement {v:.3f}")
    else:
        for t, pl in zip(r.tabs, r.clip_placements):
            c = r.clip.copy()
            c.Placement = pl.multiply(c.Placement)
            along = t.placement.Rotation.multVec(V(1, 0, 0))
            out = t.placement.Rotation.multVec(V(0, -1, 0))
            for d in (0, 2, t.width / 2, t.width):
                for n in ("base", "lid"):
                    v = common(moved(c, along * d), parts[n][0])
                    expect(v < 0.02, f"clip hits {n} at slide {d}: {v:.3f}")
            expect(common(moved(c, out * 0.6), r.base) > 0.1, "clip pulls off outward")
            expect(common(moved(c, along * -0.8), r.base) > 0.05, "clip does not wedge")
            expect(common(c, lifted) > 0.1, "clip does not hold the lid")
    print(f"{'FAIL' if bad else 'ok  '} {name:13s} tabs={len(r.tabs)} w={sorted({round(t.width,1) for t in r.tabs})} "
          f"strain={r.strain:.4f} {took:.1f}s {'; '.join(bad)} {r.warnings or ''}")
    return not bad


def main():
    names = os.environ.get("CASES", ",".join(OUTLINES)).split(",")
    chosen = os.environ.get("VARIANTS", ",".join(VARIANTS)).split(",")
    ok = True
    for n in names:
        for vn, v in ((k, VARIANTS[k]) for k in chosen):
            try:
                ok &= check(f"{n}/{vn}", OUTLINES[n](), v)
            except g.CaseError as e:
                print(f"REFUSED {n}/{vn}: {e}")
                ok = False
            except Exception:
                ok = False
                print(f"CRASH {n}/{vn}\n{traceback.format_exc()}")
            sys.stdout.flush()
    print("ALL OK" if ok else "SOME FAILED")


main()
