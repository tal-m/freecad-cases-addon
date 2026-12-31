# SPDX-License-Identifier: MIT
"""Cases around an outline with a hinged lid that lies on the rim, and does not only have hooks and latches outside.

What holds the lid, or the hinge, is inside thicker walls: the outside is that of the outline, stretched
at the front or back.  Or snaps or screws are opposite the hinge.
"""

from dataclasses import dataclass, replace

import FreeCAD as App
import Part

from ..basics.outline import Outline, points_around, stretching_line
from ..basics.places import Sampled
from ..basics.solids import UP, V, finished, fused, need, need_total, turned
from . import gasket, hinges, latches, rim_slots, rim_snaps, screw_posts, springs
from .hinges import Tongue, straight_sides
from .rim_snaps import BESIDE, pocket_depth
from .shell import BESIDE_GASKET, Blanks, Params, Result, below_bed, note_rounding


@dataclass
class Rim:
    """What the case is built from, with the hinge at the back."""

    p: Params
    hollow: Outline
    outline: Outline  # that the outside is one side wall from, without a raised wall behind the lid
    cavity: Part.Shape
    dome: Part.Shape  # the hollow in the lid
    front: tuple  # (first, last x) of the straight part of the front
    result: Result
    front_room: float  # how much the wall there is thicker, see rooms()

    @property
    def gasket_behind_front(self):
        """Whether what holds the lid is outside the gasket."""
        return self.p.inside_spring or self.p.hinge_screws

    @property
    def shell(self):
        return self.outline.bounds


def rooms(p):
    """How much the walls are thicker at the (front, back) for what is inside them."""
    front = pocket_depth(p)
    if front:  # behind it is a wall, on which a gasket may lie
        front += p.side if p.inside_spring and p.gasket > 0 else 2 * p.nozzle
    if p.hinge_screws:
        front = screw_posts.front_room(p)
    return front, sum(rim_slots.raised_wall(p)) - p.side if p.slots_inside else 0.0


def _to_back(angle):
    """Into a frame with this direction at the back."""
    return App.Placement(V(), App.Rotation(UP, 90 - angle))


def least_front(p):
    """Length of the straight wall that is needed opposite the hinge."""
    if p.outside_snap and not (p.slots_inside or rim_snaps.stopped_outside(p)):
        return 8.0
    if p.hinge_screws:
        return 2 * screw_posts.head(p).radius
    return 2 * BESIDE + 8 if p.inside_snap or p.inside_spring or p.outside_snap else 0.0


def sides(outline, p, stretched=True):
    """Directions, in degrees, of the sides that can have the hinge; the longest first.

    stretched: whether only those where the outline can be made longer, for the thicker walls"""
    face = outline.at(p.side)
    front, back = rooms(p)
    found = []
    for angle in straight_sides(face, Sampled(face), min(p.tab_width, 8.0)):
        seen = outline.turned(_to_back(angle))
        flat, points = seen.flat(back=False) or (0, 0), points_around(seen.face)
        stretches = all(by <= 0 or stretching_line(points, sign) is not None for by, sign in ((front, -1), (back, 1)))
        if flat[1] - flat[0] >= least_front(p) - 1e-6 and (stretches or not stretched):
            found.append(angle)
    return found


def build(outline, p):
    """The Result for the Outline of the hollow."""
    result = Result(shell=p)
    note_rounding(outline, result)
    if p.slots_inside:
        need_total(p.parting + Tongue(p).crest - p.roof, p.total_height, "slots at this split height")
    angle = p.hinge_angle
    if angle is None:
        usable = sides(outline, p)
        least = least_front(p)
        opposite = f", with a straight wall of at least {least:.0f} mm opposite" if least else ""
        need(
            usable or not sides(outline, p, stretched=False),
            "This closure needs thicker walls at the hinge or opposite it, but this outline cannot be made longer there without changing its shape. "
            "Choose another hinge style or closure.",
        )
        need(usable, f"This closure needs a straight side for the hinge{opposite}; this outline has none.")
        angle = usable[p.hinge_side % len(usable)]
    to = _to_back(angle)
    hollow = outline.turned(to)
    front_room, back_room = rooms(p)
    main = hollow.stretched(front=front_room)  # the raised wall behind the lid is added later
    clear = None if p.clear_side is None else p.clear_side + 90 - angle
    front = main.flat(back=False) or (main.bounds.x0, main.bounds.x1)
    rim = Rim(replace(p, hinge_angle=90.0, clear_side=clear), hollow, main, *p.hollows(hollow, to), front, result, front_room)
    result.base, result.lid = _parts(rim, main.flat(back=True) or (main.bounds.x0, main.bounds.x1))
    if rim_snaps.stopped_outside(p):
        result.base = result.base.fuse(rim_snaps.outer_stops(rim))
    gasket.build(hollow if rim.gasket_behind_front else main, rim.p, result)
    result.skin = main.stretched(back=back_room)
    finish(result, to)
    return result


def _parts(rim, back):
    """(base, lid) without a gasket.  back: (first, last x) of the straight part of the wall with the hinge"""
    p, result, outline = rim.p, rim.result, rim.outline
    s = rim.shell
    place = hinges.place(replace(s, x0=back[0], x1=back[1]).outline(p.rounding), p)
    if not outline.rect:
        place = replace(place, sampled=Sampled(outline.at(p.side)))
    if p.slots_inside:
        base, lid, hinge, outline = rim_slots.build(rim, place.hooks)
    else:
        base, lid = outline.prism(p.side, p.bed, p.split_height), outline.prism(p.side, p.parting, p.roof)
        hinge = hinges.build(p, result, place.hooks)
    if p.gasket > 0 and rim.front_room > 0 and rim.gasket_behind_front:
        base = fused(base, _squeeze_stop(rim, outline))
    blanks = Blanks(base, rim.cavity, lid, rim.dome)
    if p.latches or p.spring:
        (springs if p.spring else latches).build(rim.outline, p, result, blanks, place, hinge)
        return result.base, result.lid
    below, above = below_bed(p)
    if p.hinge_screws:
        screw_posts.build(rim.hollow, p, result, blanks, rim.outline)
        base_hinge = [q.cut([rim.cavity, below, *hinge.cuts]) for q in hinge.base]
        base = result.base.cut(hinge.cuts) if hinge.cuts else result.base
        return fused(base, base_hinge), fused(result.lid, [q.cut([rim.dome, above]) for q in hinge.lid])
    motion = result.lid_motion.Base
    base_cuts, lid_cuts, tabs = (rim_snaps.catches if p.inside_spring else rim_snaps.tabs)(rim, (motion.y, motion.z))
    base = fused(base, hinge.base).cut([rim.cavity, *hinge.cuts, *base_cuts, below])
    lid = fused(lid, hinge.lid).cut([rim.dome, *lid_cuts, above])
    return base, fused(lid, tabs)


def _squeeze_stop(rim, outline):
    """Beyond the gasket the base is higher and stops the lid, so that it cannot be squeezed too far."""
    p, s, inner = rim.p, rim.shell, rim.hollow.bounds
    side = p.side
    room = lambda extra: side + BESIDE_GASKET if extra > BESIDE_GASKET + 2 * p.nozzle else extra + side + 99
    r = inner.grown(room(inner.x0 - s.x0), room(s.x1 - inner.x1), room(inner.y0 - s.y0), room(s.y1 - inner.y1))
    plate = outline.prism(side, p.split_height - 1, p.parting)
    return plate.cut(r.block(p.split_height - 2, p.parting + 1)).Solids


def finish(result, to):
    """Check the parts, and turn everything back."""
    result.base, result.lid = finished(result.base, "base"), finished(result.lid, "lid")
    if result.clip is None:
        result.without_clip()
    back = to.inverse()
    result.base, result.lid, result.gasket = (turned(shape, back) for shape in (result.base, result.lid, result.gasket))
    if not back.isIdentity():
        result.clip_placements = [back * placement for placement in result.clip_placements]
        result.lid_motion = back * result.lid_motion
    result.hooks, result.tabs = ([replace(t, placement=back * t.placement) for t in tabs] for tabs in (result.hooks, result.tabs))
    result.posts = [post.turned(back) for post in result.posts]
    result.skin = result.skin.turned(back)
