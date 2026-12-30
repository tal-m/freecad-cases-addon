# SPDX-License-Identifier: MIT
"""Rounded edges on small parts.  They are only for touch and looks, so what cannot be rounded stays as it is."""

import FreeCAD as App
import Part

from .solids import V, polygon

NEAR = 0.02
FAILED = (Part.OCCError, RuntimeError, ValueError)  # what is raised for a fillet that cannot be made


def ends(edge):
    """[(x, out, z)] of an edge's ends, in the frame of a Tab."""
    return [(v.Point.x, -v.Point.y, v.Point.z) for v in edge.Vertexes]


def same(a, b):
    return abs(a - b) < NEAR


def softened(solid, radius, pick):
    """With fillets on the edges for which pick(ends) is true; without if they fail."""
    edges = [e for e in solid.Edges if len(e.Vertexes) == 2 and e.Length > 0.05 and pick(ends(e))]
    try:
        made = solid.makeFillet(radius, edges)
    except FAILED:
        return solid
    most = radius**2 * (sum(e.Length for e in edges) + 3)
    whole = made.isValid() and len(made.Solids) == 1 and 0 <= solid.Volume - made.Volume < most
    return made.Solids[0] if whole else solid


def section(solid, out):
    """The faces of a cut parallel to the wall."""
    far = 200
    plane = Part.Face(polygon([V(-far, -out, -far), V(far, -out, -far), V(far, -out, far), V(-far, -out, far)]))
    return plane.common(solid).removeSplitter().Faces


def seen(x0, x1, z0, z1, corners=(), radius=0.0):
    """A rectangle seen from the front; corners: those that are round, [(x, z)]"""
    solid = Part.makeBox(x1 - x0, 1, z1 - z0, V(x0, 0, z0))
    if corners:
        solid = solid.makeFillet(radius, [e for e in solid.Edges if any(all(same(x, a) and same(z, b) for x, _out, z in ends(e)) for a, b in corners)])
    return next(f for f in solid.Faces if same(f.CenterOfMass.y, 0))


def shaving(face, start, end, size, chamfer=False):
    """What rounding, or a chamfer, takes off a part at `end`, if it has this outline from `start` to there.

    A fillet on the part itself often fails, because its edges are in many pieces."""
    outline = face.copy()
    outline.translate(V(0, -start - outline.Vertexes[0].Point.y, 0))
    prism = outline.extrude(V(0, start - end, 0))
    middle = lambda e: e.valueAt((e.FirstParameter + e.LastParameter) / 2)
    rim = [e for e in prism.Edges if all(same(-q.y, end) for q in (middle(e), *(v.Point for v in e.Vertexes)))]
    try:
        made = (prism.makeChamfer if chamfer else prism.makeFillet)(size, rim)
        if made.isValid() and 0 < prism.Volume - made.Volume < size**2 * sum(e.Length for e in rim):
            return [prism.cut(made)]
    except FAILED:
        pass
    return []


def about(shape, out, z, angle):
    """Turned about a line along the wall."""
    copy = shape.copy()
    copy.Placement = App.Placement(V(), App.Rotation(V(1, 0, 0), angle), V(0, -out, z)) * copy.Placement
    return copy
