# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, posts to screw things to, and what holds wires and cables."""

from collections import Counter

import Part

from ..basics.screws import counted
from ..basics.solids import UP, V, need, round_up, without
from . import plug, styles, wires
from .antenna import Jig
from .posts import Posts
from .site import ANTENNA, BEVELLED, CUT, GRILL, HOLD, LOOPS, OPEN, PLUG, POST, POSTS, RELIEF, SKIN, WINDOW, Site, is_circle
from .walls import EPS, is_solid, outside, solid_between, touch

NEAR = 2.0  # how far behind and in front of an opening to look for obstacles
STANDING = {CUT: "A window frame", POSTS: "A post or window frame", HOLD: "A post", LOOPS: "A loop", RELIEF: "The strain relief", ANTENNA: "What holds the antenna jig"}
STYLED = {OPEN: styles.opened, BEVELLED: styles.bevelled, SKIN: styles.skin, WINDOW: styles.window, GRILL: styles.grill, PLUG: styles.plug}


def build(shape, wires, frame, up, p, others=()):
    """Cut openings for closed wires, all in the part's frame.

    frame: the sketch's placement, with z out of the case; up: the part's direction when printed;
    others: (name, shape) of the parts around it"""
    return Cutter(shape, wires, frame, up, p, others).run()


class Cutter:
    """Does the work of build(), in this order: the sizes of posts and of a jig, the openings, what the circles become, and what is around."""

    def __init__(self, shape, shapes, frame, up, p, others):
        site = self.site = Site(shape, shapes, frame, up, p, others)
        if p.style == PLUG:
            need(p.circles not in (HOLD, RELIEF, ANTENNA), "A plug cannot share its sketch with a bracket, a strain relief or an antenna jig. Use a separate sketch for each.")
            need(len(site.faces) == 1, "A soft plug needs exactly one slot in the sketch. Use a separate sketch for each.")
        if site.holes and p.posts:
            site.posts = Posts(site)
        self.jig = Jig(site) if site.holes and p.circles == ANTENNA else None

    def rooms(self):
        """[(outer corner, inner corner, way out)] of the boxes that openings in a side wall need for themselves, in the part's frame."""
        site = self.site
        if not site.upright:
            return []
        p, there = site.p, site.inward * site.levelled
        shapes = [site.flat(wire) for wire in site.wires]
        if p.style == PLUG and site.faces:
            rim = site.flat(site.body).YMax
            boxes = [plug.room(site.flat(face), rim, site.wall, p.nozzle, p.layer) for face in site.faces]
            shapes = [site.flat(circle.toShape()) for circle in site.holes]
        else:
            boxes = []
        if self.jig:  # as large as its flange
            shapes = [site.flat(face) for face in site.faces] + [site.flat(self.jig.footprint)]
        if p.circles in (HOLD, RELIEF) and shapes:  # with something between them
            for other in shapes[1:]:
                shapes[0].add(other)
            shapes = shapes[:1]
        more = 1.0 + {WINDOW: p.ledge + p.pane + 1, BEVELLED: site.wall}.get(p.style, 0) + (0 if p.circles == CUT or not site.holes else 4)
        boxes += [(V(box.XMin - more, box.YMin - more, 0), V(box.XMax + more, box.YMax + more, 0)) for box in shapes]
        out = there.Rotation.multVec(UP * -1)
        return [(there.multVec(a), there.multVec(b), out) for a, b in boxes]

    def run(self):
        site, p, result = self.site, self.site.p, self.site.result
        behind = site.posts.behind if site.posts else []
        for i, face in enumerate(site.faces):
            STYLED[p.style](site, face, site.thick if i in behind else site.wall)
        if site.posts:
            site.posts.build()
        elif self.jig:
            self.jig.build()
        elif site.holes:
            {LOOPS: wires.loops, RELIEF: wires.relief}[p.circles](site)
        self.look_around()
        result.wall, result.top = site.wall, site.thick + site.length if p.posts else None
        result.spots = [self.spot(i, wire) for i, wire in sorted(enumerate(site.wires), key=lambda q: q[1].BoundBox.DiagonalLength)]
        result.hardware = ", ".join(self.hardware())
        shape = site.shape
        if site.adds:
            result.added = site.back(Part.makeCompound(site.adds))
            shape = shape.fuse([site.back(a) for a in site.adds])
        shape = without(shape, [site.back(c) for c in site.cuts])
        need(shape.isValid() and shape.Solids, "These openings could not be cut. Move them away from edges a little.")
        if len(shape.Solids) > 1:
            pieces = sorted(shape.Solids, key=lambda solid: solid.Volume)[:-1]
            loose = p.posts and result.added and any(touch(piece, result.added) for piece in pieces)
            need(not loose, "The way for the pane cuts a mounting post off. Use a smaller ledge or window, or higher posts.")
            need(p.style != PLUG, "The slot and its plug cut this part into several pieces. Move the slot away from hinges and latches.")
            site.warn("An opening cuts this part into several pieces.")
        result.shape = shape
        return result

    def look_around(self):
        """At the wall itself, and other parts."""
        site, p = self.site, self.site.p
        for face in site.faces:
            if not is_solid(site.body, solid_between(face, 0.3 * site.wall, 0.7 * site.wall)):
                site.warn("Part of an opening is not on a flat, closed wall, or overlaps another opening.")
                break
        near = [("rest of this part", site.body)] + [(name, other) for name, other in site.others if not name.startswith("board")]
        for where, a, b in (("right behind", site.wall + 0.05, site.wall + NEAR), ("in front of", -NEAR, -0.05)):
            slabs = [solid_between(face, a, b) for face in site.gaps]
            hit = [name for name, other in near if any(touch(other, slab) for slab in slabs)]
            if hit:
                text = f"The {' and the '.join(hit)} {'is' if len(hit) == 1 else 'are'} {where} an opening."
                by = self.from_rim(slabs, [other for name, other in near if name in ("base", "lid")]) if where == "in front of" else 0
                site.warn(text + (f" Move it {by:.1f} mm away from the rim to clear that." if by else ""))
        if site.adds:
            room = site.local(outside(site.shape, site.up))
            site.adds = [a.common(room) for a in site.adds]
            hit = [name for name, other in site.others if any(touch(other, a) for a in site.adds)]
            text = f" runs into the {' and the '.join(hit)}."
            need(not (hit and site.holes and p.posts), f"{POST}, or the wall made thicker for it,{text} Move the circles, or make room there.")
            if hit and p.style == PLUG:
                self.plug_hits("The plug's holder" + text, hit)
            elif hit:
                site.warn(STANDING[p.circles] + text)
            for what, shape in site.free:
                if touch(site.body, shape) or shape.cut(room).Volume > 0.02:
                    text = f"{what} runs into a wall or something else of this part. Move the circles away from it."
                    need(what != POST, text)
                    site.warn(text)
        for what, shape in site.free:
            hit = [name for name, other in site.others if touch(other, shape)]
            if hit and what != POST:  # which is one of the adds
                text = f"{what} runs into the {' and the '.join(hit)}."
                if p.style == PLUG:
                    self.plug_hits(text, hit)
                else:
                    self.site.warn(text)

    def from_rim(self, slabs, others):
        """How far openings in a side wall have to move away from the rim, to leave what comes from there; zero if there is no such thing."""
        site = self.site
        if not site.upright:
            return 0
        pairs = [(site.flat(slab).YMax, slab.common(other)) for slab in slabs for other in others]
        return round_up(max((top - site.flat(q).YMin for top, q in pairs if q.Volume > EPS), default=0), 10)

    def plug_hits(self, text, hit):
        """The base and the lid cannot make room, what is inside may."""
        need(not {"base", "lid"} & set(hit), f"{text} Move the slot, or choose another closure.")
        self.site.warn(text)

    def spot(self, i, wire):
        """The box around an opening or post, to name its faces after it."""
        p, box = self.site.p, wire.BoundBox
        margin = 0.1 + {WINDOW: 2 * p.ledge + 2 * p.pane + 3, SKIN: self.site.wall, BEVELLED: self.site.wall, PLUG: 12}.get(p.style, 0)
        if p.circles != CUT and is_circle(wire):
            centre = wire.Edges[0].Curve.Center
            margin = self.site.margins[centre.x, centre.y]
        return i, self.site.inward, (box.XMin - margin, box.YMin - margin, -0.1), (box.XMax + margin, box.YMax + margin, 100)

    def hardware(self):
        for size, count in Counter(self.site.panes).items():
            yield counted(count, "pane", size)
        for (size, note, insert), count in Counter(self.site.screws).items():
            yield counted(count, "screw", size) + note + ("s" if note and count > 1 else "")
            if insert:
                yield counted(count, "heat-set insert", insert)
        yield from self.site.coils
