# SPDX-License-Identifier: MIT
"""Prisms, blocks, checks and other small helpers."""

import math

import FreeCAD as App
import Part

V = App.Vector
UP, DOWN = V(0, 0, 1), V(0, 0, -1)
FAR = 500  # beyond everything


class CaseError(ValueError):
    """The parameters or outline cannot give a working case."""


class TooLow(CaseError):
    """A height is less than something in the case needs; growing by this much makes room for it."""

    def __init__(self, text, reason, split=0.0, total=0.0):
        super().__init__(text)
        self.reason, self.split, self.total = reason, round_up(split, 10), round_up(total, 10)


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------


def need(ok, text):
    if not ok:
        raise CaseError(text)


def need_split(missing, height, reason):
    """height: the split height, which is too low by this much"""
    if missing > 1e-6:
        raise TooLow(f"Split height must be at least {round_up(height + missing, 10):.1f} mm for {reason}.", reason, split=missing)


def need_total(missing, height, reason):
    if missing > 1e-6:
        raise TooLow(f"Total height must be at least {round_up(height + missing, 10):.1f} mm for {reason}.", reason, total=missing)


def need_positive(**values):
    """Names with underscores for spaces, because they are the text of the message as well."""
    for name, value in values.items():
        need(value > 0, f"{name.replace('_', ' ')} must be positive.")


def need_not_negative(**values):
    for name, value in values.items():
        need(value >= 0, f"{name.replace('_', ' ')} cannot be negative.")


def round_up(value, per_mm=20):
    """For messages: the next multiple of 0.05 mm, or of another fraction."""
    return math.ceil(per_mm * value - 1e-6) / per_mm


def round_down(value, per_mm=10):
    return math.floor(per_mm * value + 1e-6) / per_mm


# --------------------------------------------------------------------------
# Solids
# --------------------------------------------------------------------------


def solid_on(wire, along):
    """What a flat closed wire encloses, extruded; or turned around the Z axis if along is None."""
    return swept(Part.Face(wire), along)


def swept(face, along):
    """solid_on, for a flat face."""
    solid = face.extrude(along) if along else face.revolve(V(), UP, 360)
    if solid.Volume < 0:
        solid.reverse()
    return solid


def face_prism(face, z0, z1):
    """A level face at z = 0, extruded between two heights."""
    return shifted(face, 0, 0, z0).extrude(V(0, 0, z1 - z0))


def revolved(profile):
    """The solid of revolution about the Z axis, for [(radius, z)]."""
    return solid_on(polygon([V(r, 0, z) for r, z in profile]), None)


def polygon(points):
    return Part.makePolygon(points + points[:1])


def prism(points, along):
    """From a flat polygon of 3D points."""
    return solid_on(polygon(points), along)


def x_prism(yz, x0, x1):
    return prism([V(x0, y, z) for y, z in yz], V(x1 - x0, 0, 0))


def y_prism(xz, y0, y1):
    return prism([V(x, y0, z) for x, z in xz], V(0, y1 - y0, 0))


def z_prism(xy, z0, z1):
    return prism([V(x, y, z0) for x, y in xy], V(0, 0, z1 - z0))


def between(low, high):
    """The solid between two flat polygons, whose sides are parallel, as lists of points.

    Its faces are real planes, which those of a loft are not; that makes it several times faster to cut with."""
    sides = [[low[i - 1], low[i], high[i], high[i - 1]] for i in range(len(low))]
    shell = Part.makeShell([Part.Face(polygon(points)) for points in (*sides, low, high)])
    shell.sewShape()
    solid = Part.makeSolid(shell)
    if solid.Volume < 0:
        solid.reverse()
    return solid


def from_middle(limit, step):
    """0, 0, step, -step and so on, up to a limit: places to try, the most central first."""
    return [sign * step * k for k in range(int(limit / step) + 1) for sign in (1, -1)]


def thin_wall(nozzle):
    """Thickness of a wall that carries little, such as those around the batteries."""
    return max(1.2, 3 * nozzle)


def wall_prism(profile, x0, x1, rise=0.0):
    """Along a wall, in the frame of a Tab: X follows the wall and outward is -Y.

    profile: (out, z) points; rise shears it upward along X."""
    return prism([V(x0, -out, z) for out, z in profile], V(x1 - x0, 0, rise))


def on_slope(back, front, low, high):
    """Profile of something that stands out from a wall and needs no floor: its underside slopes at 45 degrees.

    back: inside the wall; front: how far it stands out; low: height of the front's lower edge."""
    return [(back, low - front + back), (front, low), (front, high), (back, high)]


def wall_rod(radius, out, z, x0, x1):
    """A round bar along a wall, in the same frame."""
    return Part.makeCylinder(radius, x1 - x0, V(x0, -out, z), V(1, 0, 0))


def block(x0, x1, y0, y1, z0, z1):
    """Between these planes; those in x and in z may be in any order."""
    (x0, x1), (z0, z1) = sorted((x0, x1)), sorted((z0, z1))
    return Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0))


def cylinder(x, y, z0, z1, radius):
    """An upright one."""
    return Part.makeCylinder(radius, z1 - z0, V(x, y, z0))


def is_upright(direction):
    """Whether something that faces this way is a side of a case, not its bottom or top."""
    return abs(direction.z) < 0.5


def placeholder():
    """For a part that is not used, because a Body cannot be empty."""
    return Part.makeBox(1, 1, 1)


# --------------------------------------------------------------------------
# Changing them
# --------------------------------------------------------------------------


def upside_down(shape):
    return shape.mirror(V(0, 0, 0), UP)


def shifted(shape, x, y, z=0.0):
    copy = shape.copy()
    copy.translate(V(x, y, z))
    return copy


def lifted(z):
    return App.Placement(V(0, 0, z), App.Rotation())


def placed(shape, tab, z=0.0):
    """A copy at a Tab, this high."""
    copy = shape.copy()
    copy.Placement = tab.placement.multiply(lifted(z)).multiply(copy.Placement)
    return copy


def turned(shape, placement):
    """Baked into the geometry, because a Body drops its feature's own placement."""
    return shape if placement.isIdentity() else shape.transformed(placement.toMatrix(), True)


def fused(shape, others):
    return shape.fuse(others) if others else shape


def without(shape, others):
    return shape.cut(others) if others else shape


def finished(shape, name):
    """The one valid solid that a printed part must be."""
    solids = shape.Solids
    need(len(solids) == 1, f"The {name} came out as {len(solids)} pieces; try thicker walls.")
    result = solids[0]
    try:
        refined = result.removeSplitter()
        if refined.isValid() and len(refined.Solids) == 1:
            result = refined.Solids[0]
    except Exception:
        pass  # it only merges faces
    need(result.isValid(), f"The {name} geometry is invalid for this outline.")
    return result
