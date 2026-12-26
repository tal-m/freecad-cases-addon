# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, and posts to screw things to, from a sketch on an outside face.

Everything is worked out in the frame of the sketch, turned so that z = 0 is the outside of the
wall and z grows into the case.
"""

import math
from dataclasses import dataclass, field

import FreeCAD as App
import Part

from . import battery, board, naming
from . import case as model
from .battery import _need
from .geometry import CaseError

V = App.Vector
OPEN, BEVELLED, WINDOW, SKIN = "Open", "Bevelled", "Window", "Thin skin"
STYLES = [OPEN, BEVELLED, WINDOW, SKIN]
CIRCLES = ["Openings", "Mounting posts"]
FASTENERS = ["Heat-set inserts", "Self-tapping screws"]
EPS = 0.01
NEAR = 2.0  # how far behind and in front of an opening to look for obstacles

# name, type, group, default, description
PARAMETERS = [
    ("Style", "App::PropertyEnumeration", "Opening", STYLES,
     "Open: straight through. Bevelled: wider at the outside, for plugs. Window: with a ledge inside to glue a clear pane on. "
     "Thin skin: closed outside, but thin enough for a light to shine through"),
    ("BevelWidth", "App::PropertyLength", "Opening", 0.0, "How much wider the opening gets on each side, at 45 degrees; 0 for as much as the wall allows"),
    ("PaneThickness", "App::PropertyLength", "Opening", 1.0, "Thickness of the clear pane"),
    ("PaneLedge", "App::PropertyLength", "Opening", 2.0, "How far the pane reaches beyond the opening on each side"),
    ("SkinThickness", "App::PropertyLength", "Opening", 0.0, "What is left of the wall; 0 for two layers, or one line in a side wall"),
    ("CirclesAre", "App::PropertyEnumeration", "Circles", CIRCLES,
     "What circles in the sketch become. Mounting posts stand inside, for the mounting holes of a display or a small board"),
    ("PostHeight", "App::PropertyLength", "Circles", 5.0, "Height of the posts above the inside of the wall"),
    ("PostFastener", "App::PropertyEnumeration", "Circles", FASTENERS, "What the screws hold on to in the posts"),
    ("PostInsertHole", "App::PropertyLength", "Circles", 0.0, "Hole for a heat-set insert; 0 for the usual one"),
    ("PostInsertLength", "App::PropertyLength", "Circles", 0.0, "Length of the heat-set inserts; 0 for the usual one"),
]


@dataclass
class Params:
    style: str = OPEN
    posts: bool = False
    bevel: float = 0.0
    pane: float = 1.0
    ledge: float = 2.0
    skin: float = 0.0
    height: float = 5.0
    inserts: bool = True
    insert_hole: float = 0.0
    insert_length: float = 0.0
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15


@dataclass
class Result:
    shape: Part.Shape = None
    hardware: str = ""
    warnings: list = field(default_factory=list)
    added: Part.Shape = None  # posts and frames
    wall: float = 0.0


def _grow(face, by):
    """The outline of a face, by so much wider all around, with sharp corners."""
    if by < 1e-6:
        return face.OuterWire
    return face.makeOffset2D(by, 2, False, False, False).Faces[0].OuterWire


def _solid(face, z0, z1, by0=0.0, by1=0.0):
    """Between z0 and z1, wider by by0 and by1 there."""
    if abs(by0 - by1) < 1e-6:
        base = Part.Face(_grow(face, by0))
        base.translate(V(0, 0, z0))
        return base.extrude(V(0, 0, z1 - z0))
    low, high = _grow(face, by0), _grow(face, by1)
    middle = Part.Face(_grow(face, (by0 + by1) / 2)).Area
    volume = (z1 - z0) / 6 * (Part.Face(low).Area + 4 * middle + Part.Face(high).Area)
    low.translate(V(0, 0, z0))
    high.translate(V(0, 0, z1))
    body = _facets(low, high) or Part.makeLoft([low, high], True, True)
    if not body.isValid() or abs(abs(body.Volume) - volume) > 0.02 * volume + 0.01:
        raise CaseError("This shape is too intricate to widen at 45 degrees. Use a simpler one, or an open style.")
    if body.Volume < 0:
        body.reverse()
    return body


def _facets(low, high):
    """A solid between two outlines, with real planes and cones, which a loft does not make; None if they have other curves."""
    kinds = {e.Curve.TypeId for e in low.Edges + high.Edges}
    if kinds == {"Part::GeomCircle"} and len(low.Edges) == len(high.Edges) == 1:
        a, b = low.Edges[0].Curve, high.Edges[0].Curve
        return Part.makeCone(a.Radius, b.Radius, b.Center.z - a.Center.z, a.Center)
    if kinds != {"Part::GeomLine"} or len(low.Edges) != len(high.Edges):
        return None
    ends = [v.Point for v in high.Vertexes]
    over = lambda q: min(ends, key=lambda e: (e.x - q.x) ** 2 + (e.y - q.y) ** 2)
    ring = [v.Point for v in low.OrderedVertexes]
    top = [over(q) for q in ring]
    if len({(round(q.x, 5), round(q.y, 5)) for q in top}) < len(ring):
        return None
    sides = []
    for i in range(len(ring)):
        a, b, c, d = ring[i - 1], ring[i], top[i], top[i - 1]
        if (b - a).cross(c - d).Length > 1e-5 or (b - a).dot(c - d) <= 0:
            return None  # not the same side
        sides.append(Part.Face(Part.makePolygon([a, b, c, d, a])))
    ends = [Part.Face(Part.makePolygon(q + q[:1])) for q in (ring, top)]
    return Part.makeSolid(Part.makeShell(sides + ends))


def _wall(shape, faces, reach=40.0):
    """(where the wall's near side is, its thickness) in the shape's frame, where z grows into the case."""
    found = []
    for face in faces:
        b = face.BoundBox
        for i in range(5):
            for j in range(5):
                x, y = b.XMin + (i + 0.5) / 5 * b.XLength, b.YMin + (j + 0.5) / 5 * b.YLength
                if not face.isInside(V(x, y, 0), 1e-6, True):
                    continue
                cut = shape.common(Part.makeLine(V(x, y, -reach), V(x, y, reach)))
                for e in cut.Edges:
                    z = sorted(v.Point.z for v in e.Vertexes)
                    if len(z) == 2 and min(abs(z[0]), abs(z[1])) < 0.02:
                        found.append((round(z[1] - z[0], 4), z[0]))
    _need(found, "The sketch is not on a wall of this part. Put it on one of the outside planes or faces.")
    found.sort()  # ribs behind some of the places do not count
    thick, near = found[(len(found) - 1) // 2]
    return near, thick


def _outside(shape, up, inset=EPS):
    """All the room the part may use: the outline of its outer plate, from there on up."""
    b = shape.optimalBoundingBox(False)  # the quick one is too large around cones
    low = b.ZMin if up.z > 0 else b.ZMax
    outlines = [Part.Face(w) for w in shape.slice(V(0, 0, 1), low + 0.3 * up.z)]
    _need(outlines, "The outside plate of this part was not found.")
    face = max(outlines, key=lambda f: f.Area)
    if inset > EPS:
        face = Part.Face(face.OuterWire).makeOffset2D(-inset, 2, False, False, False).Faces[0]
    face.translate(V(0, 0, (inset - 0.3) * up.z))
    return face.extrude(up * 500)


def build(shape, wires, frame, up, p, others=(), names=()):
    """Cut openings for closed wires, all in the part's frame.

    frame: the sketch's placement, with z out of the case; up: the part's direction when printed;
    others: (name, shape) of the parts around it; names: of the wires, to name the new faces after"""
    res = Result()
    inward = frame.multiply(App.Placement(V(), App.Rotation(V(1, 0, 0), 180)))
    n = p.nozzle

    def local(s):
        s = s.copy()
        s.Placement = inward.inverse().multiply(s.Placement)
        return s

    faces, holes = [], []
    for w in map(local, wires):
        if p.posts and len(w.Edges) == 1 and w.Edges[0].Curve.TypeId == "Part::GeomCircle":
            holes.append((w.Edges[0].Curve.Center, 2 * w.Edges[0].Curve.Radius))
        else:
            faces.append(Part.makeFace([w], "Part::FaceMakerSimple"))
    for i, a in enumerate(faces):
        for b in faces[:i]:
            _need(a.common(b).Area < 1e-4, "Shapes in the sketch overlap or are inside one another. Use a separate sketch for each.")
    spots = faces + [Part.Face(Part.Wire(Part.makeCircle(d / 2, c))) for c, d in holes]
    _need(spots, "The sketch needs at least one closed shape.")
    start, wall = _wall(local(shape), spots)
    inward = inward.multiply(App.Placement(V(0, 0, start), App.Rotation()))  # if it was on the inside of the wall
    res.wall = wall
    body = local(shape)
    rising = inward.Rotation.inverted().multVec(up)
    upright = abs(rising.z) < 0.5  # a side wall, where the upper edge of a pocket needs a slope

    adds, cuts, panes, paths = [], [], [], []

    def pocket(tool, depth):
        """Keep a pocket that starts this deep in the wall from breaking through a wall beside it."""
        return tool.common(local(_outside(shape, up, 0.9 * depth)))

    for face in faces:
        if p.style == OPEN:
            cuts.append(_solid(face, -EPS, wall + EPS))
        elif p.style == BEVELLED:
            most = wall - max(n, 2 * p.layer)
            _need(most > 0, "The wall is too thin for a bevel.")
            bevel = min(p.bevel or most, most)
            if p.bevel > most + 1e-6:
                res.warnings.append(f"The bevel is limited to {most:.2f} mm by the wall.")
            cuts.append(_solid(face, -EPS, bevel, bevel + EPS, 0))
            cuts.append(_solid(face, bevel - EPS, wall + EPS))
        elif p.style == SKIN:
            skin = p.skin or (n if upright else 2 * p.layer)
            _need(skin < wall - 1e-6, f"The wall is only {wall:.2f} mm thick, so a skin of {skin:.2f} mm changes nothing.")
            cuts.append(pocket(_solid(face, skin, wall + EPS, 0, wall + EPS - skin if upright else 0), skin))
        else:
            _need(p.pane > 0 and p.ledge > 0, "The pane and its ledge must be more than zero.")
            lip = max(2 * n, 0.8) if upright else max(3 * p.layer, 0.6)
            deep = lip + p.pane
            around = p.ledge + p.clearance
            flare = p.pane if upright else 0.0
            extra = max(0.0, deep - wall)
            if extra > 0.01:  # a frame inside, on a slope of 45 degrees
                out = around + flare + max(1.2, 3 * n)
                low = max(0.1, wall - 0.2)
                adds.append(_solid(face, low, deep, out + deep - low, out))
            else:
                deep = wall
            cuts.append(_solid(face, -EPS, deep + EPS))
            cuts.append(pocket(_solid(face, lip, deep + EPS, around, around + (deep + EPS - lip if upright else 0)), lip))
            if holes:  # the pane has to get past the posts
                paths.append(_solid(face, deep, max(deep, wall + p.height) + 1, around, around))
                cuts.append(paths[-1])
            pane = _solid(face, lip, lip + p.pane, p.ledge, p.ledge)
            if pane.common(cuts[-2] if holes else cuts[-1]).Volume < pane.Volume - 0.01:
                res.warnings.append("The pane does not fit so close to the edge of the case.")
            b = face.BoundBox
            panes.append(f"pane {b.XLength + 2 * p.ledge:.1f} x {b.YLength + 2 * p.ledge:.1f} x {p.pane:g} mm")

    screws = {}
    for centre, diameter in holes:
        fits = [d for d in board.SCREWS if d <= diameter + 1e-6]
        _need(fits, f"A mounting hole of {diameter:.2f} mm is too small; the smallest screw is M2.")
        _need(p.height > 0, "The posts need a height.")
        d = fits[-1]
        most = p.height + wall - (max(2 * n, 0.8) if upright else max(3 * p.layer, 0.6))
        if p.inserts:
            wide, length = battery.insert_defaults(d)
            wide, length = p.insert_hole or wide, p.insert_length or length
            _need(wide > d, "The insert hole must be wider than the screw.")
            radius, rim, what = wide / 2, max(1.6, 2 * n), f"heat-set insert{{s}} M{d:g} x {length:g} mm"
            deep = min(most, max(p.height, length + 0.5))
        else:
            length = 2 * d
            radius, rim, what = 0.425 * d + 0.05, max(1.2, 3 * n), None
            deep = min(most, max(p.height, length))
        if most < length - 1e-6:
            res.warnings.append(
                f"The posts are too short for M{d:g} {'inserts' if p.inserts else 'screws'}; {battery._up(p.height + length - most):.1f} mm or more would do."
            )
        top, low, R = wall + p.height, max(0.1, wall - 0.2), radius + rim
        post = Part.makeCylinder(R, top - low, V(centre.x, centre.y, low))
        if upright:  # carried by a slope of 45 degrees
            down = V(-rising.x, -rising.y, 0).normalize()
            side = V(0, 0, 1).cross(down)
            at = V(centre.x, centre.y, 0) - side * R
            points = [at + V(0, 0, low), at + V(0, 0, top), at + V(0, 0, top) + down * R, at + V(0, 0, low) + down * (R + top - low)]
            post = post.fuse(Part.Face(Part.makePolygon(points + points[:1])).extrude(side * (2 * R)))
        adds.append(post)
        core = Part.makeCylinder(radius + max(0.8, 2 * n), top - low, V(centre.x, centre.y, low))
        if any(_touch(core, q) for q in paths):
            res.warnings.append("A post is weakened to let the pane past it. A smaller ledge or window would help.")
        cuts.append(Part.makeCylinder(radius, deep + EPS, V(centre.x, centre.y, top - deep)))
        key = (d, what, round(deep, 1))
        screws[key] = screws.get(key, 0) + 1

    # What is around: the wall itself, and other parts
    for face in faces:
        slab = _solid(face, 0.3 * wall, 0.7 * wall)
        if body.common(slab).Volume < 0.98 * slab.Volume:
            res.warnings.append("Part of an opening is not on a flat, closed wall, or overlaps another opening.")
            break
    near = [("rest of this part", body)] + [(name, local(s)) for name, s in others if not name.startswith("board")]
    for where, a, b in (("right behind", wall + 0.05, wall + NEAR), ("in front of", -NEAR, -0.05)):
        slabs = [_solid(f, a, b) for f in faces]
        hit = [name for name, s in near if any(_touch(s, q) for q in slabs)]
        if hit:
            res.warnings.append(f"The {' and the '.join(hit)} {'is' if len(hit) == 1 else 'are'} {where} an opening.")
    if adds:
        room = local(_outside(shape, up))
        adds = [a.common(room) for a in adds]
        hit = [name for name, s in others if any(_touch(local(s), a) for a in adds)]
        if hit:
            res.warnings.append(f"A post or window frame runs into the {' and the '.join(hit)}.")
        res.added = Part.makeCompound(adds)
        res.added.Placement = inward.multiply(res.added.Placement)

    def back(s):
        s.Placement = inward.multiply(s.Placement)
        return s

    result = shape.fuse([back(a) for a in adds]) if adds else shape
    result = result.cut([back(c) for c in cuts])
    _need(result.isValid() and result.Solids, "These openings could not be cut. Move them away from edges a little.")
    if len(result.Solids) > 1:
        res.warnings.append("An opening cuts this part into several pieces.")
    if names:
        margin = 0.1 + {WINDOW: 2 * p.ledge + 2 * p.pane + 3, SKIN: wall, BEVELLED: wall}.get(p.style, 0)
        spots = []
        for name, w in sorted(zip(names, map(local, wires)), key=lambda q: q[1].BoundBox.DiagonalLength):
            b = w.BoundBox
            post = p.posts and len(w.Edges) == 1 and w.Edges[0].Curve.TypeId == "Part::GeomCircle"
            m = 4 + p.height if post else margin
            spots.append(naming.Anchor(name, inward, (b.XMin - m, b.YMin - m, -0.1), (b.XMax + m, b.YMax + m, 100)))
        result.ElementMap = naming.for_openings(result, shape, spots, wall + p.height if p.posts else None)
    res.shape = result
    parts = [f"{panes.count(q)} {q.replace('pane', 'panes', 1) if panes.count(q) > 1 else q}" for q in dict.fromkeys(panes)]
    for (d, what, deep), count in screws.items():
        plural = "s" if count > 1 else ""
        parts.append(f"{count} screw{plural} M{d:g}, at most {deep:g} mm into the post{plural}")
        if what:
            parts.append(f"{count} {what.format(s=plural)}")
    res.hardware = ", ".join(parts)
    res.warnings = list(dict.fromkeys(res.warnings))
    return res


def _touch(a, b):
    return a.BoundBox.intersect(b.BoundBox) and a.common(b).Volume > 0.02


# --------------------------------------------------------------------------
# In the document
# --------------------------------------------------------------------------


def shown(obj):
    """{parameter: whether it is used}"""
    posts = obj.CirclesAre == CIRCLES[1]
    inserts = posts and obj.PostFastener == FASTENERS[0]
    return {
        "BevelWidth": obj.Style == BEVELLED,
        "PaneThickness": obj.Style == WINDOW,
        "PaneLedge": obj.Style == WINDOW,
        "SkinThickness": obj.Style == SKIN,
        "PostHeight": posts,
        "PostFastener": posts,
        "PostInsertHole": inserts,
        "PostInsertLength": inserts,
    }


class Openings:
    """A feature in the Body of a base or lid that cuts the shapes of one sketch."""

    PARAMETERS = PARAMETERS

    def __init__(self, obj, case, side, sketch):
        obj.Proxy = self
        add = obj.addProperty
        add("App::PropertyLinkGlobal", "Case", "Opening", "The case this belongs to")
        add("App::PropertyString", "Side", "Opening", "Base or Lid", 1)
        add("App::PropertyLink", "Sketch", "Opening", "Closed shapes on an outside face")
        for name, kind, group, default, tip in PARAMETERS:
            add(kind, name, group, tip)
            setattr(obj, name, default)
        add("App::PropertyString", "Hardware", "Result", "What to buy or cut to size", 1)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", 1)
        obj.Case, obj.Side, obj.Sketch = case, side, sketch

    def execute(self, obj):
        case = obj.Case
        up = V(0, 0, 1 if obj.Side == "Base" else -1)
        shape = obj.BaseFeature.Shape
        params = Params(
            style=obj.Style,
            posts=obj.CirclesAre == CIRCLES[1],
            bevel=obj.BevelWidth.Value,
            pane=obj.PaneThickness.Value,
            ledge=obj.PaneLedge.Value,
            skin=obj.SkinThickness.Value,
            height=obj.PostHeight.Value,
            inserts=obj.PostFastener == FASTENERS[0],
            insert_hole=obj.PostInsertHole.Value,
            insert_length=obj.PostInsertLength.Value,
            nozzle=case.NozzleDiameter.Value,
            layer=case.LayerHeight.Value,
            clearance=case.FitClearance.Value,
        )
        frame = obj.Sketch.Placement
        out = frame.Rotation.multVec(V(0, 0, 1))
        b = getattr(case, obj.Side + "Shape").BoundBox
        if abs(out.z) > 0.7:
            outside = out.z * up.z < 0
        else:
            outside = out.dot(frame.Base - b.Center) > 0
        if not outside:  # the sketch looks into the case, as one on an inside face does
            frame = frame.multiply(App.Placement(V(), App.Rotation(V(1, 0, 0), 180)))
        wires = obj.Sketch.Shape.Wires
        _need(wires and all(w.isClosed() for w in wires), "The sketch may only have closed shapes.")
        lines = naming.edge_names(obj.Sketch.Shape, App.Placement())
        names = []
        for w in wires:
            own = [n for n, e in lines if any(e.CenterOfMass.isEqual(q.CenterOfMass, 1e-6) and abs(e.Length - q.Length) < 1e-6 for q in w.Edges)]
            names.append(f"{obj.Name}_{min(own, key=lambda n: (len(n), n))}")
        result = build(shape, wires, frame, up, params, self.others(obj), names)
        obj.Shape = result.shape
        obj.Hardware, obj.Notes = result.hardware, " ".join(result.warnings)
        for text in result.warnings:
            App.Console.PrintWarning(f"{obj.Label}: {text}\n")

    @staticmethod
    def others(obj):
        case = obj.Case
        found = []
        for side in ("Base", "Lid"):
            if side != obj.Side and model.in_use(case, side):
                found.append((side.lower(), getattr(case, side + "Shape")))
        if "TrayShape" in case.PropertiesList:
            found.append(("battery tray", case.TrayShape))
            found.append(("board or its screws", case.ContentsShape))
        if model.in_use(case, "Clip"):
            clips = []
            for placement in case.ClipPlacements:
                clip = case.ClipShape.copy()
                clip.Placement = placement.multiply(clip.Placement)
                clips.append(clip)
            if clips:
                found.append((case.Proxy.extra_part(case).lower(), Part.makeCompound(clips)))
        return [(name, s) for name, s in found if not s.isNull()]

    def dumps(self):
        return None

    def loads(self, state):
        return None


def owner(sketch):
    """(case, "Base" or "Lid", Body) of a sketch, or None"""
    if not sketch.isDerivedFrom("Sketcher::SketchObject") or isinstance(getattr(sketch, "Proxy", None), _outline()):
        return None
    body = sketch.getParentGeoFeatureGroup()
    for o in getattr(body, "Group", ()):
        if isinstance(getattr(o, "Proxy", None), model.PartFeature) and o.Part in ("Base", "Lid"):
            return o.Case, o.Part, body
    return None


def _outline():
    from .board_case import Outline

    return Outline


def create(sketch):
    """Cut a sketch's shapes out of the base or lid it is in.  The document still needs a recompute."""
    found = owner(sketch)
    if not found:
        raise CaseError("Select a sketch that is inside the Base or Lid body of a case.")
    case, side, body = found
    before = body.Tip
    obj = body.newObject("PartDesign::FeaturePython", "Openings")
    Openings(obj, case, side, sketch)
    if obj.BaseFeature != before:
        obj.BaseFeature = before
    body.Tip = obj
    if App.GuiUp:
        from . import gui

        gui.ViewProviderOpenings(obj.ViewObject)
        obj.ViewObject.ShapeAppearance = App.Material(DiffuseColor=model.COLOURS[side])
        before.ViewObject.Visibility = sketch.ViewObject.Visibility = False
        obj.ViewObject.Visibility = True
    return obj
