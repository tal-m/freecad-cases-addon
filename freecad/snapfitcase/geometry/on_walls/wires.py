# SPDX-License-Identifier: MIT
"""Loops that hold wires, and strain relief for a cable."""

from ..basics.solids import FAR, UP, V, block, cylinder, need, shifted
from . import holders
from .site import FOLLOW, UPWARD
from .walls import EPS


def loops(site):
    p, middles = site.p, [circle.Center for circle in site.holes]
    level = site.level
    for circle in site.holes:
        at, along = circle.Center, V(level)
        others = sorted((q for q in middles if not q.isEqual(at, 1e-3)), key=lambda q: (q - at).Length)
        if p.way == UPWARD:
            along = UP.cross(level)
        elif p.way == FOLLOW and others:
            along = (others[0] - at).normalize()
        upward = site.upright and abs(along.dot(level)) < 0.707
        if site.upright:  # those that slant would not print well
            along = level
        wire = p.wire or 2 * circle.Radius
        solid, hole = holders.loop(site.stand, wire, upward)
        frame = holders.standing(at.x, at.y, along)
        wide = holders.LOOP_WIDTH / 2 + 2
        near = block(-wide, wide, -wire, wire, 0, FAR) if not upward else block(-wire, wire, -wide, wide, 0, FAR)
        way = hole.common(near)
        for shape in (solid, hole, way):
            shape.Placement = frame * shape.Placement
        site.adds.append(solid.cut(hole))
        site.free.append(("A loop's wire", shifted(way, 0, 0, 0.05)))
        site.margins[at.x, at.y] = 3 * wire + 8


def relief(site):
    need(len(site.holes) == 1, "Strain relief needs exactly one circle in the sketch, where the cable comes out.")
    p, circle = site.p, site.holes[0]
    at, cable = circle.Center, p.wire or 2 * circle.Radius
    need(cable >= 1.5, "The cable is too thin for a strain relief; 1.5 mm is the least.")
    f = site.fastener(p.screw or 2.0)
    made = holders.relief(site.stand, cable, f, p.clearance)
    # In a level wall the block is on the side of the sketch's lower edge.
    frame = holders.standing(at.x, at.y, site.level if site.upright else V(-1, 0))
    for shape in (made.block, made.clamp, made.path, *made.cuts):
        shape.Placement = frame * shape.Placement
    site.adds.append(made.block.cut(made.cuts))
    site.cuts.append(cylinder(at.x, at.y, -EPS, site.wall + EPS, max(circle.Radius, cable / 2 + p.clearance + 0.1)))
    site.free.append(("The cable", made.path))
    site.margins[at.x, at.y] = made.size + 1
    site.free.append(("The clamp", made.clamp))
    site.loose(made.clamp, frame.Rotation.multVec(V(0, 1, 0)), f, made.screw)
