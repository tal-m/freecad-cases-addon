# SPDX-License-Identifier: MIT
"""Posts to screw things to, and to hold something down with a bracket between them."""

import FreeCAD as App
import Part

from ..basics.screws import holds, smallest_holding
from ..basics.solids import FAR, UP, V, block, cylinder, need, polygon, prism, round_up, shifted, thin_wall, turned
from . import holders
from .site import HOLD, POST, POSTS, SHORTEST
from .walls import EPS, ROOT, is_solid, root_of, standing_post, touch


def apart(face, centre):
    return face.distToShape(Part.Vertex(centre.x, centre.y, 0))[0]


class Posts:
    """At all circles of a Site.  Their size, and that of the wall below them, is known before anything is made."""

    def __init__(self, site):
        self.site = site
        self.at = [(circle.Center, self._screw_for(2 * circle.Radius)) for circle in site.holes]  # with the Fastener of each
        self.slim = False  # as the wall holds most of the screws
        self.height = self._height()  # with what the wall is thicker for them
        self.behind = self._thicken()  # indices of the openings that go through the thicker part

    def _height(self):
        p = self.site.p
        need(p.height >= 0, "The height of the posts cannot be negative.")
        limited = p.circles == POSTS and p.longest
        height = p.height or limited or round_up(max(SHORTEST, self._least()))
        height = self.site.result.chosen["height"] = max(height, p.held) if p.circles == HOLD else height
        return height

    def build(self):
        site = self.site
        if site.p.circles == HOLD:
            self._bracket()
            return
        for centre, f in self.at:
            self._post(centre, f)
        if len(self.at) > 2:  # what is on them is at least as large as this
            more, top = max(circle.Radius for circle in site.holes) + 1.0, site.thick + site.length
            x, y = ([centre[i] for centre, _f in self.at] for i in (0, 1))
            site.free.append(("What is screwed to the posts", block(min(x) - more, max(x) + more, min(y) - more, max(y) + more, top + 0.1, top + 1)))

    # Screws

    def _screw_for(self, diameter):
        """The Fastener for a mounting hole."""
        site, p = self.site, self.site.p
        d = p.screw or smallest_holding(diameter)
        need(d, f"A mounting hole of {diameter:.2f} mm is too small; the smallest screw is M2.")
        if p.circles == HOLD:
            return site.fastener(d).below(self._bracket_thick())
        need(d <= diameter + 1e-6, f"M{d:g} screws do not go through a mounting hole of {diameter:.2f} mm.")
        if not holds(d, diameter):
            site.warn(f"The head of an M{d:g} screw may slip through a hole of {diameter:g} mm; use a washer or larger screws.")
        return site.fastener(d)

    def _core(self, f):
        """Radius of what a post needs at least around its screw."""
        return f.radius + max(0.8, 2 * self.site.p.nozzle)

    def _ring(self, f):
        """Radius of a post."""
        return min(f.around, f.radius + max(1.2, 2 * self.site.p.nozzle)) if self.slim else f.around

    def _depth(self, f):
        """(the most that a hole in a post can have, what it gets)"""
        most = self.site.thick + self.site.length - self.site.thinnest
        return most, min(most, f.deep)

    # Sizes

    def _least(self):
        """Height of posts whose holes are deep enough, when these go into the wall as far as they can."""
        return max(f.deep for _centre, f in self.at) + self.site.thinnest - self.site.wall

    def _thicken(self):
        """Make the wall thicker where posts would be too long, too short for their screws, or in the way of an opening.

        Returns the indices of the openings that go through that part."""
        site, p = self.site, self.site.p
        site.length = self.height
        for centre, f in self.at:
            for face in site.faces:
                need(apart(face, centre) >= self._core(f), "A mounting post is too close to an opening: nothing would be left around its screw.")
        if p.circles == HOLD:  # what they hold lies on the wall between them, so that cannot be thicker
            clear = self._longest_clear() >= self.height - 1e-6
            need(clear, "A post, or the slope below it, is in the way of an opening. Move the circles, or put them side by side.")
            return []
        wanted = min(self.height, p.longest or self.height)
        # Without a limit, the note about screws that are too long for the posts is enough
        height = max(self.height, self._least()) if p.longest else self.height
        for self.slim in (True, False):
            site.length = min(wanted, self._longest_clear())
            if all(site.length <= f.length / 2 for _centre, f in self.at):
                break  # the wall holds at least half of each
        thicker = height - site.length
        if thicker < 0.01:
            return []
        site.thick = site.wall + thicker
        return self._plate(thicker)

    def _longest_clear(self):
        """How long posts can be with neither them nor the slope below them in front of an opening; zero if that leaves hardly anything."""
        site, clear = self.site, float("inf")
        for centre, f in self.at:
            radius = self._ring(f)
            if any(apart(face, centre) < radius for face in site.faces):
                return 0.0
            if site.upright:
                down = UP.cross(site.level) * -1
                corners = [V(centre.x, centre.y) + site.level * x + down * y for x, y in ((-radius, 0), (radius, 0), (radius, FAR), (-radius, FAR))]
                below = Part.Face(polygon(corners))
                for face in site.faces:
                    part = site.flat(face.common(below)) if face.BoundBox.intersect(below.BoundBox) else None
                    if part and part.isValid():
                        clear = min(clear, site.flat(Part.Vertex(centre.x, centre.y, 0)).YMax - part.YMax - radius)
        return clear if clear >= SHORTEST else 0.0

    def _plate(self, thicker):
        """The thicker part of the wall, around the posts and the openings between them.  Returns the indices of those."""
        site, box = self.site, App.BoundBox()
        for centre, f in self.at:
            box.add(site.flat(cylinder(centre.x, centre.y, 0, 1, f.around)))
        inside = [i for i, face in enumerate(site.faces) if site.flat(face).intersect(box)]
        for i in inside:
            around = site.flat(site.faces[i])
            around.enlarge(thicker + thin_wall(site.p.nozzle))
            box.add(around)
        low = site.wall - ROOT
        below = site.thick - low if site.upright else 0.0  # a slope of 45 degrees
        side = [V(box.XMin, box.YMin - below, low), V(box.XMin, box.YMax, low), V(box.XMin, box.YMax, site.thick), V(box.XMin, box.YMin, site.thick)]
        # Only where the wall is: not above its upper edge, for example
        wall = [shifted(Part.Face(w), 0, 0, -site.wall).extrude(UP * (2 * site.thick)) for w in site.body.slice(UP, site.wall / 2)]
        wall = [solid for solid in wall if any(solid.isInside(V(c.x, c.y, site.wall / 2), 1e-6, True) for c, _f in self.at)]
        need(wall, "A mounting post does not fit on this wall.")
        plate = turned(prism(side, V(box.XLength, 0, 0)), site.levelled)
        site.adds.append(plate.common(max(wall, key=lambda solid: solid.Volume)))
        return inside

    def widest_bevel(self, face, bevel):
        """The widest one, up to this, that leaves enough around the screws of the posts."""
        for centre, f in self.at:
            low = self.site.thick + self.site.length - self._depth(f)[1]
            bevel = min(bevel, max(low, apart(face, centre) - self._core(f) + low))
        return bevel

    # What is made

    def _post(self, centre, f):
        """Returns the depth of its hole."""
        site, p = self.site, self.site.p
        most, deep = self._depth(f)
        if most < f.length - 1e-6:
            kind = "inserts" if p.inserts else "screws"
            site.warn(f"The posts are too short for M{f.d:g} {kind}; {round_up(self.height + f.length - most):.1f} mm or more would do.")
        low, top = root_of(site.thick), site.thick + site.length
        foot = cylinder(centre.x, centre.y, 0.3 * site.wall, 0.7 * site.wall, f.around)
        need(is_solid(site.body, foot), "A mounting post does not fit on this wall. Move it away from the edge or the opening there.")
        if site.length > 0.01:
            site.adds.append(standing_post(centre, self._ring(f), site.thick, site.length, site.slope))
        site.free.append((POST, cylinder(centre.x, centre.y, site.wall + 0.05, top, self._ring(f))))
        site.margins[centre.x, centre.y] = 4 + self.height
        core = cylinder(centre.x, centre.y, low, top, self._core(f))
        if any(touch(core, path) for path in site.paths):
            site.warn("A post is weakened to let the pane past it. A smaller ledge or window would help.")
        site.cuts.append(cylinder(centre.x, centre.y, top - deep, top + EPS, f.radius))
        if p.circles == POSTS:
            into = f"{site.length:.3g} mm post" if site.length > 0.01 else "hole"
            site.screws.append((f"M{f.d:g}", f", {f.grip:.3g} to {deep:.3g} mm into the {into}", f.insert))
        return deep

    def _bracket_thick(self):
        need(len(self.site.holes) == 2, "A hold-down bracket needs exactly two circles in the sketch, one for each of its posts.")
        a, b = (circle.Center for circle in self.site.holes)
        return holders.bracket_thickness((b - a).Length)

    def _bracket(self):
        """The two posts, and a bar on them."""
        site, p = self.site, self.site.p
        (a, f), (b, _f) = self.at
        deep = min(self._post(centre, g) for centre, g in self.at)
        along = b - a
        need(along.Length > 1e-3, "The two circles are at the same place.")
        if site.upright and abs(along.normalize().dot(site.rising)) > 0.5:
            site.warn("The slope below the upper post takes some of the room between the posts. Put the circles side by side to avoid that.")
        bar = holders.bracket(site.stand, (b - a).Length, self.height, p.held, f, p.clearance)
        middle = (a + b) / 2
        bar.Placement = holders.standing(middle.x, middle.y, along)
        site.free.append(("The bracket", bar))
        site.loose(bar, UP, f, f.screw_through(self._bracket_thick(), deep))
