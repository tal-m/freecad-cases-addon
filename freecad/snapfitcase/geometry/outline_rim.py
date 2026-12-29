# SPDX-License-Identifier: MIT
"""Cases around an outline with a hinged lid that lies on the rim, and does not only have hooks and latches outside.

What holds the lid, or the hinge, is inside thicker walls: the outside is that of the outline, stretched
at the front or back.  Or snaps or screws are opposite the hinge.
"""

from dataclasses import dataclass, replace

import FreeCAD as App
import Part

from . import gasket, hinges, latches, rim_lip, rim_slots, rim_snaps, screw_posts, springs
from .hinges import Tongue, straight_sides
from .outline import Outline, Sampled, profile, stretching_line
from .rim_snaps import BESIDE, STOP, pocket_depth
from .shell import Blanks, Params, Result, check_printing, note_rounding
from .solids import FAR, UP, V, block, finished, fused, need, need_total, placeholder, turned, x_prism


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
    if p.outside_snap and not p.slots_inside:
        return 8.0
    if p.hinge_screws:
        return 2 * screw_posts.head(p).radius
    return 2 * BESIDE + 8 if p.inside_snap or p.inside_spring or p.outside_snap else 0.0


def sides(outline, p):
    """Directions, in degrees, of the sides that can have the hinge; the longest first."""
    face = outline.at(p.side)
    front, back = rooms(p)
    found = []
    for angle in straight_sides(face, Sampled(face), min(p.tab_width, 8.0)):
        seen = outline.turned(_to_back(angle))
        flat, points = seen.flat(back=False) or (0, 0), profile(seen.face)
        stretches = all(by <= 0 or stretching_line(points, sign) is not None for by, sign in ((front, -1), (back, 1)))
        if flat[1] - flat[0] >= least_front(p) - 1e-6 and stretches:
            found.append(angle)
    return found


def build(outline, p):
    """The Result for the Outline of the hollow."""
    result = Result(shell=p)
    check_printing(p)
    note_rounding(outline, result)
    if p.slots_inside:
        need_total(p.parting + Tongue(p).crest - p.roof, p.total_height, "slots at this split height")
    angle = p.hinge_angle
    if angle is None:
        usable = sides(outline, p)
        least = least_front(p)
        opposite = f", with a straight wall of at least {least:.0f} mm opposite" if least else ""
        need(usable, f"This closure needs a straight side for the hinge{opposite}; this outline has none.")
        angle = usable[p.hinge_side % len(usable)]
    to = _to_back(angle)
    hollow = outline.turned(to)
    main = hollow.stretched(front=rooms(p)[0])  # the raised wall behind the lid is added later
    rim = Rim(replace(p, hinge_angle=90.0), hollow, main, *p.hollows(hollow, to), main.flat(back=False) or (main.bounds.x0, main.bounds.x1), result)
    result.base, result.lid = _parts(rim, main.flat(back=True) or (main.bounds.x0, main.bounds.x1))
    if p.outside_snap and p.slots and not rim_lip.size(p)[0]:
        result.lid = result.lid.fuse(_stops(rim))
    ring = hollow if p.inside_spring or p.hinge_screws else main
    gasket.build(ring, rim.p, result)
    result.skin = main.stretched(back=rooms(p)[1])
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
    front = rooms(p)[0]
    if p.gasket > 0 and front > 0 and (p.inside_spring or p.hinge_screws):  # the gasket is not in the front wall, but behind it
        base = fused(base, _squeeze_stop(rim, outline))
    blanks = Blanks(base, rim.cavity, lid, rim.dome)
    if p.latches or p.spring:
        (springs if p.spring else latches).build(rim.outline, p, result, blanks, place, hinge)
        return result.base, result.lid
    below, above = (block(-FAR, FAR, -FAR, FAR, *z) for z in ((p.bed - 60, p.bed), (p.roof, p.roof + 60)))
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
    room = lambda extra: side + 0.3 if extra > 0.3 + 2 * p.nozzle else extra + side + 99
    r = inner.grown(room(inner.x0 - s.x0), room(s.x1 - inner.x1), room(inner.y0 - s.y0), room(s.y1 - inner.y1))
    plate = outline.prism(side, p.split_height - 1, p.parting)
    return plate.cut(block(r.x0, r.x1, r.y0, r.y1, p.split_height - 2, p.parting + 1)).Solids


def _stops(rim):
    """Two small ribs on the lid, inside the front wall, that keep it from being pulled forward off its slots.

    With a lip on the base there is no need for them."""
    p, front, parting = rim.p, rim.shell.y0, rim.p.parting
    motion = rim.result.lid_motion.Base
    deep, thick = p.gasket + 3 * p.nozzle, 3 * p.nozzle
    # The front of the lid swings out a little as it rises, so they lean back.
    lean = min(0.5, (motion.z - parting + deep / 2) / (motion.y - front))
    y = front + p.clearance
    ribs = [
        (front - 0.3, 0), (y, 0), (y + lean * deep, -deep), (y + lean * deep + thick, -deep), (y + lean * deep + thick, 0),
        (front - 0.3, y + lean * deep + thick - front + 0.3),
    ]
    a, b = rim.front
    wide = min(STOP, (b - a) / 4)
    return [x_prism([(y, parting + z) for y, z in ribs], x, x + wide) for x in (a + 0.5, b - 0.5 - wide)]


def finish(result, to):
    """Check the parts, and turn everything back."""
    result.base, result.lid = finished(result.base, "base"), finished(result.lid, "lid")
    if result.clip is None:
        result.clip, result.clip_placements = placeholder(), [App.Placement()]
    back = to.inverse()
    result.base, result.lid, result.gasket = (turned(shape, back) for shape in (result.base, result.lid, result.gasket))
    if not back.isIdentity():
        result.clip_placements = [back * placement for placement in result.clip_placements]
        result.lid_motion = back * result.lid_motion
    result.hooks, result.tabs = ([replace(t, placement=back * t.placement) for t in tabs] for tabs in (result.hooks, result.tabs))
    result.posts = [post.turned(back) for post in result.posts]
    result.skin = result.skin.turned(back)
