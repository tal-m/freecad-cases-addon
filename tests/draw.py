# SPDX-License-Identifier: MIT
"""What the tests of several kinds of cases check about draw latches."""

import FreeCAD as App
from helpers import common, moved, overhang

V, UP = App.Vector, App.Vector(0, 0, 1)


def draw_latch_works(r, p, expect, down=0.0):
    """p: the Params that the latch was built with; down: how much lower than there it all is"""
    expect(r.clip.isValid() and len(r.clip.Solids) == 2, "a lever and a ring")
    lever, ring = r.latch_print.Solids
    expect(lever.isValid() and ring.isValid() and lever.distToShape(ring)[0] > 0.35, "lever and ring would be printed as one")
    expect(max(abs(s.BoundBox.ZMin) for s in (lever, ring)) < 1e-3, "lever and ring do not both lie on the printer's bed")
    most = 20 * p.screw_diameter
    expect(overhang(lever, UP) < most and overhang(ring, UP) < most, f"overhang {overhang(lever, UP):.1f}, {overhang(ring, UP):.1f}")  # round pins and edges
    turn = r.clip_placements[0] * r.clip_motion
    expect((turn.Base.z + down < p.parting) == p.latch_on_base, "the lever is on the wrong part")
    lever, ring = r.clip.Solids
    for s in (lever, ring):
        s.Placement = r.clip_placements[0] * s.Placement
        box = s.BoundBox
        expect(box.ZMin + down > p.bed - 0.01 and box.ZMax + down < p.roof + 0.01, f"longer than the case is high: {box.ZMin:.2f} to {box.ZMax:.2f}")
        expect(common(s, r.base) + common(s, r.lid) < 0.02, "the closed latch overlaps the case")
    # It holds the part that the lever is not on.
    lifted = common(moved(r.lid, UP * 0.6), ring) if p.latch_on_base else common(moved(ring, UP * 0.6), r.base)
    expect(lifted > 0.2, "the ring does not hold the lid")
    for angle in (10, 30, 60, 90):
        q = lever.copy()
        q.Placement = turn * App.Placement(V(), App.Rotation(UP, angle)) * turn.inverse() * q.Placement
        expect(common(q, r.base) + common(q, r.lid) < 0.02, f"the lever hits the case at {angle} degrees")
    outward = r.tabs[0].placement.Rotation.multVec(V(0, -1, 0))
    reach = lambda s: max(v.Point.dot(outward) for v in s.Vertexes)
    expect(reach(q) > reach(lever) + 5, "the lever does not swing outward")
    out = r.hooks[0].placement.Rotation.multVec(V(0, -1, 0))
    for d in (-0.8, 0.8):
        expect(common(moved(r.lid, out * d), r.base) > 0.1, f"the lid slides {d:+} mm")
