# SPDX-License-Identifier: MIT
"""Pure geometry for the snap-fit case: numbers and an outline in, solids out.

Everything is built in a local frame whose XY plane is the source plane and
whose Z axis points from the base to the lid.  ``d`` always means "distance
outward from the inner outline", so the enclosed volume is d <= 0.
"""

import math
from dataclasses import dataclass, field

import numpy as np

import FreeCAD as App
import Part

V = App.Vector
ARC_TOLERANCE = 0.02  # mm, for replacing splines and ellipses by arcs
WEDGE = math.tan(math.radians(3))  # self-locking slope of the slide-on clips
TARGET_STRAIN = 0.010
MAX_STRAIN = 0.020


class CaseError(ValueError):
    """The parameters or outline cannot give a working case."""


@dataclass
class Params:
    total_height: float
    split_height: float
    nozzle: float
    layer: float
    side: float
    bottom: float
    top: float
    gasket: float
    clearance: float
    engagement: float
    tab_width: float
    tab_spacing: float
    clips: bool = False
    hooks: bool = False  # a hinge along one side, latches opposite
    slots: bool = False  # hinge: tongues on the lid in slots behind it, instead of hooks
    spring: bool = False  # spring catches opposite the hinge instead of latches
    hinge_side: int = 0
    latch_count: int = 1
    flat_latch: bool = False  # a tail to pull from behind instead of a lip
    screw_diameter: float = 3.0
    screw_length: float = 16.0
    nut_clearance: float = 0.15  # per side
    teardrop: bool = False  # pointed screw holes, and nut pockets with a corner at the top
    hinge_angle: float = None  # direction of the hinge side, if already known
    latch_drop: float = 0.0  # the latches' own parting plane lies this far below the lid's


@dataclass
class Tab:
    placement: App.Placement  # X along the wall, Y outward, Z up; origin on the wall
    width: float
    sag: float  # how far the wall falls away behind the origin
    flip: bool = False  # latch mounts mirrored along X, with the nuts at the other end


@dataclass
class Result:
    base: Part.Shape = None
    lid: Part.Shape = None
    gasket: Part.Shape = None
    clip: Part.Shape = None  # in printing orientation
    clip_placements: list = field(default_factory=list)
    tabs: list = field(default_factory=list)
    hooks: list = field(default_factory=list)
    # How the parts move.  Z is the direction of opening, or the axis it turns about.
    lid_motion: object = field(default_factory=App.Placement)
    lid_angle: float = 0.0  # largest opening angle of a hinged lid
    clip_motion: object = field(default_factory=App.Placement)  # in the clip's own frame
    hardware: str = ""
    strain: float = 0.0
    bend: float = 0.0  # how far snap tabs or springs flex
    warnings: list = field(default_factory=list)


# --------------------------------------------------------------------------
# Outline
# --------------------------------------------------------------------------


def _as_arcs(edge):
    """Lines and circular arcs offset and chamfer reliably; other curves do not."""
    if edge.Curve.TypeId in ("Part::GeomLine", "Part::GeomCircle"):
        return [edge]
    curve = edge.toNurbs().Edges[0].Curve
    if curve.Degree == 1:
        poles = curve.getPoles()
        return [Part.makeLine(a, b) for a, b in zip(poles, poles[1:])]
    return [a.toShape() for a in curve.toBiArcs(ARC_TOLERANCE)]


def outline_face(wire):
    """Planar face, normal +Z, made of lines and arcs only."""
    edges = [a for e in wire.Edges for a in _as_arcs(e) if a.Length > 1e-5]
    groups = Part.sortEdges(edges, 1e-4)
    if len(groups) != 1:
        raise CaseError("The outline is not one connected loop.")
    clean = Part.Wire(groups[0])
    if not clean.isClosed():
        raise CaseError("The outline is not closed.")
    clean.fix(1e-4, 1e-4, 1e-4)
    face = Part.Face(clean)
    if face.normalAt(0, 0).z < 0:
        face.reverse()
    if not face.isValid() or face.Area < 1e-3:
        raise CaseError("The outline crosses itself or encloses no area.")
    return face


class Outline:
    def __init__(self, wire):
        self.face = outline_face(wire)
        self._cache = {}

    def at(self, d):
        """The face enclosed by the outline grown by d."""
        d = round(d, 6)
        if d == 0:
            return self.face
        if d not in self._cache:
            try:
                grown = self.face.makeOffset2D(d, join=0)
            except Exception as exc:
                raise CaseError(f"Could not offset the outline by {d:.2f} mm.") from exc
            faces = grown.Faces
            if len(faces) != 1 or len(faces[0].Wires) != 1:
                raise CaseError(
                    f"A gap in the outline is too narrow: the case walls need {2 * d:.1f} mm "
                    "between facing sides."
                )
            self._cache[d] = faces[0]
        return self._cache[d]

    def prism(self, d, z0, z1):
        face = self.at(d).copy()
        face.translate(V(0, 0, z0))
        return face.extrude(V(0, 0, z1 - z0))

    def beveled(self, d, z0, z1, bevel, top):
        """prism() with a 45 degree bevel around its top or bottom edge."""
        solid = self.prism(d, z0, z1)
        z = z1 if top else z0
        rim = [e for e in solid.Edges if abs(e.BoundBox.ZMin - z) + abs(e.BoundBox.ZMax - z) < 1e-4]
        a0, a1, a2 = (self.at(d - bevel * f).Area for f in (0, 0.5, 1))
        expected = a0 * (z1 - z0 - bevel) + bevel * (a0 + 4 * a1 + a2) / 6
        try:
            result = solid.makeChamfer(bevel, rim)
            if result.isValid() and abs(result.Volume - expected) < 0.01 * a0 * bevel:
                return result.Solids[0]
        except Exception:
            pass
        # Fall back to a fine staircase, which is what a sliced slope is anyway.
        n = max(4, math.ceil(bevel / 0.1))
        step = bevel / n
        parts = [self.prism(d, z0, z1 - bevel) if top else self.prism(d, z0 + bevel, z1)]
        for i in range(n):
            lo = z1 - bevel + i * step if top else z0 + bevel - (i + 1) * step
            parts.append(self.prism(d - (i + 1) * step, lo, lo + step))
        return parts[0].fuse(parts[1:])

    def wedges(self, blanks, d, depth, z):
        """Cut box blanks down to a triangular section following the outline.

        The apex is at d - depth at height z, with 45 degree flanks.  Working on
        short blanks instead of a full ring keeps this quick on curvy outlines.
        """
        below = self.beveled(d, z - depth - 2, z, depth, top=True)
        above = self.beveled(d, z, z + depth + 2, depth, top=False)
        # One at a time: together, the two large tools would be intersected as well.
        return Part.makeCompound(blanks).cut(below).cut(above).Solids


# --------------------------------------------------------------------------
# Tab placement
# --------------------------------------------------------------------------


class _Sampled:
    """Evenly spaced points on an outline, to look for places flat enough for a tab."""

    def __init__(self, face):
        wire = face.OuterWire
        self.length = wire.Length
        self.n = int(min(2000, max(400, self.length / 0.4)))
        pts = np.array([(p.x, p.y) for p in wire.discretize(Number=self.n + 1)][:-1])
        nxt = np.roll(pts, -1, axis=0)
        if np.sum(pts[:, 0] * nxt[:, 1] - nxt[:, 0] * pts[:, 1]) < 0:
            pts = pts[::-1].copy()  # counter-clockwise
        self.pts = pts
        self.step = self.length / self.n

    def frame(self, i, window):
        """(origin, tangent, sag) of the stretch of wall centred on sample i."""
        m = max(1, int(round(window / 2 / self.step)))
        pts = self.pts[np.arange(i - m, i + m + 1) % self.n]
        chord = pts[-1] - pts[0]
        size = np.hypot(*chord)
        if size < 1e-6:
            return None
        t = chord / size
        out = np.array((t[1], -t[0]))
        mid = (pts[0] + pts[-1]) / 2
        off = (pts - mid) @ out
        return mid + out * off.max(), t, float(off.max() - off.min())

    def sags(self, window):
        """The sag of frame() for every sample at once."""
        m = max(1, int(round(window / 2 / self.step)))
        idx = (np.arange(self.n)[:, None] + np.arange(-m, m + 1)) % self.n
        pts = self.pts[idx]
        chord = pts[:, -1] - pts[:, 0]
        size = np.maximum(np.hypot(chord[:, 0], chord[:, 1]), 1e-9)
        out = np.stack((chord[:, 1], -chord[:, 0]), axis=1) / size[:, None]
        off = np.einsum("ijk,ik->ij", pts - pts[:, :1], out)
        return off.max(axis=1) - off.min(axis=1)

    def blocked(self, origin, t, x0, x1, reach):
        """Does other wall stand in the way of x0..x1 along, 0..reach outward?"""
        rel = self.pts - origin
        x = rel @ t
        y = rel @ np.array((t[1], -t[0]))
        return bool(np.any((x > x0) & (x < x1) & (y > 0.05) & (y < reach)))


def place_tabs(face, width, spacing, max_sag, margin, reach, slide, min_width=5.0):
    """Spread tabs over the straight-enough parts of the outline.

    margin: free wall wanted either side of a tab.  slide: extra free length on
    the +X side, for clips.  Narrower tabs are tried where the full width does
    not fit; clips all share one width.
    """
    s = _Sampled(face)
    widths = []
    for f in (1, 0.8, 0.6, 0.45):
        w = max(min_width, width * f)
        if w not in widths and w <= width:
            widths.append(w)
    chosen = []  # (position, Tab)

    def distance(a, b):
        return min((a - b) % s.length, (b - a) % s.length)

    for w in widths or [width]:
        slide_len = w * 1.05 if slide else 0
        min_pitch = w + 2 * margin + 2 + slide_len
        window = w + 2 * margin
        if window >= s.length / 2:
            continue
        ok = [False] * s.n
        for i in np.flatnonzero(s.sags(window) <= max_sag):
            f = s.frame(i, window)
            ok[i] = f is not None and not s.blocked(
                f[0], f[1], -window / 2, window / 2 + slide_len, reach
            )
        if all(ok):
            count = int(min(max(3, round(s.length / spacing)), s.length // min_pitch))
            centres = [s.length * k / count for k in range(count)]
        else:
            centres = []
            start = ok.index(False)
            run = []
            for k in range(start, start + s.n + 1):
                if ok[k % s.n] and k < start + s.n:
                    run.append(k)
                elif run:
                    a, b = run[0] * s.step, run[-1] * s.step
                    usable = b - a + w
                    count = max(1, min(round(usable / spacing), int((b - a) // min_pitch) + 1))
                    for j in range(count):
                        c = a - w / 2 + usable * (j + 0.5) / count
                        centres.append(min(max(c, a), b))
                    run = []
        found = []
        for c in centres:
            # Tabs from an earlier, wider pass already serve their neighbourhood.
            if any(distance(c, o) < max(min_pitch, 0.6 * spacing) for o, _ in chosen):
                continue
            if any(distance(c, o) < min_pitch for o, _ in found):
                continue
            origin, t, sag = s.frame(int(round(c / s.step)) % s.n, w + 2 * margin)
            rot = App.Rotation(V(0, 0, 1), math.degrees(math.atan2(t[1], t[0])))
            # Y must point outward, i.e. to the right of the direction of travel.
            m = App.Placement(V(origin[0], origin[1], 0), rot)
            found.append((c, Tab(m, w, sag)))
        chosen += found
        if slide and _balanced([c for c, _ in chosen], s.length):
            break
        if slide:
            if w != (widths or [width])[-1]:
                chosen = []
    chosen.sort(key=lambda item: item[0])
    return [t for _, t in chosen], _balanced([c for c, _ in chosen], s.length)


def _balanced(positions, length):
    if len(positions) < 2:
        return False
    p = sorted(positions)
    gaps = [b - a for a, b in zip(p, p[1:])] + [p[0] + length - p[-1]]
    return max(gaps) <= 0.62 * length


# --------------------------------------------------------------------------
# Helpers in a tab's frame.  Outward is -Y there once X follows the outline
# counter-clockwise, so these take "out" as a positive number and flip it.
# --------------------------------------------------------------------------


def _box(tab, x0, x1, out0, out1, z0, z1):
    b = Part.makeBox(x1 - x0, out1 - out0, z1 - z0, V(x0, -out1, z0))
    b.Placement = tab.placement.multiply(b.Placement)
    return b


def _extrude(points, x0, x1, rise=0.0):
    """Prism along X from (out, z) points; rise shears it upward along X."""
    vs = [V(x0, -o, z) for o, z in points]
    face = Part.Face(Part.makePolygon(vs + vs[:1]))
    solid = face.extrude(V(x1 - x0, 0, rise))
    if solid.Volume < 0:
        solid.reverse()
    return solid


def _mirror(shape):
    return shape.mirror(V(0, 0, 0), V(0, 0, 1))


def _placed(shape, tab, z):
    s = shape.copy()
    s.Placement = tab.placement.multiply(App.Placement(V(0, 0, z), App.Rotation()))
    return s


def _finish(shape, name):
    solids = shape.Solids
    if len(solids) != 1:
        raise CaseError(f"The {name} came out as {len(solids)} pieces; try thicker walls.")
    result = solids[0]
    try:
        refined = result.removeSplitter()
        if refined.isValid() and len(refined.Solids) == 1:
            result = refined.Solids[0]
    except Exception:
        pass
    if not result.isValid():
        raise CaseError(f"The {name} geometry is invalid for this outline.")
    return result


# --------------------------------------------------------------------------
# Parts
# --------------------------------------------------------------------------


def _check(p, res):
    for name, value in (
        ("Total height", p.total_height),
        ("Split height", p.split_height),
        ("Nozzle diameter", p.nozzle),
        ("Layer height", p.layer),
        ("Tab width", p.tab_width),
        ("Tab spacing", p.tab_spacing),
        ("Snap engagement", p.engagement),
    ):
        if value <= 0:
            raise CaseError(f"{name} must be positive.")
    if p.gasket < 0 or p.clearance < 0:
        raise CaseError("Gasket thickness and fit clearance cannot be negative.")
    if p.layer > 0.8 * p.nozzle + 1e-6:
        raise CaseError("Layer height should be at most 80% of the nozzle diameter.")
    for name, value in (("Bottom", p.bottom), ("Top", p.top)):
        if value < 2 * p.layer - 1e-6:
            raise CaseError(f"{name} thickness must be at least two layers.")
    if p.split_height + p.gasket >= p.total_height:
        raise CaseError("Split height plus gasket thickness must be below the total height.")
    # Only refuse what cannot exist; a merely weak wall gets a warning.
    solid_wall = p.clips or p.hooks
    groove = 0 if solid_wall else p.engagement + p.clearance
    if p.side < groove + 0.05 - 1e-6:
        raise CaseError(
            f"Side wall thickness must be at least {groove + 0.05:.2f} mm, or the snap groove cuts "
            "right through it. A smaller snap engagement needs less."
        )
    left = p.side - groove
    if left < 2 * p.nozzle - 1e-6:
        where = "The side wall is" if solid_wall else "Behind the snap groove the side wall is only"
        risk = (
            "less than one nozzle width, so it may print with gaps"
            if left < p.nozzle - 1e-6
            else "less than two nozzle widths, so it may be weak or leak"
        )
        res.warnings.append(f"{where} {left:.2f} mm: {risk}.")


def _gasket(outline, p, res, thickness):
    """(gasket, retaining lip for the base or None)

    The gasket is a flat ring around a small lip on the inner edge of the base's rim, which a
    closed ring cannot leave in either direction.  From the ring a thin sealing lip leans inward
    at 45 degrees; it is drawn as printed, not yet bent by the lid.
    """
    z = p.split_height
    foot_min = 2 * p.layer
    lip, margin = 1.1 * p.nozzle, 0.3  # the sealing lip spreads when bent
    supple = 2 * p.nozzle  # a lip this tall bends easily
    squeeze = min(p.nozzle, thickness / 4)
    rise = min(p.side - lip - margin, thickness + squeeze - foot_min)
    if rise < supple:
        # A short lip is stiffer: make it thinner and bend it less.
        lip = p.nozzle
        room = p.side - lip - margin
        share = max(0.0, min(1.0, min(room, thickness + squeeze - foot_min) / supple))
        squeeze = max(squeeze * share, min(squeeze, 0.2))
        rise = min(room, thickness + squeeze - foot_min)
    sealing = rise >= 1.35 * p.nozzle
    if sealing and rise < supple - 1e-6 and p.gasket > 0:
        wall = supple + 1.1 * p.nozzle + margin
        height = max((supple + foot_min) / 1.25, supple + foot_min - p.nozzle)
        wanted = []
        if p.side < wall:
            wanted.append(f"a side wall of {math.ceil(20 * wall - 1e-6) / 20:.2f} mm")
        if thickness < height:
            wanted.append(f"a gasket of {math.ceil(20 * height - 1e-6) / 20:.2f} mm")
        res.warnings.append(
            "The gasket's sealing lip is short, so it is stiffer and seals with less reserve; "
            + " and ".join(wanted or ["a thicker side wall"])
            + " would give it full height."
        )
    if not sealing and p.gasket > 0:
        res.warnings.append(
            "The gasket is too thin or the wall too narrow for a sealing lip, so the gasket "
            "is a plain flat ring and seals less well."
        )
    foot = thickness + squeeze - rise if sealing else thickness

    # The retaining lip is level with the part of the gasket that does not bend.
    stop, gap = 1.2 * p.nozzle, 0.1
    height = foot if sealing else thickness / 2
    keep = p.side - stop - gap >= 1.5 * p.nozzle - 1e-6 and height >= 2 * p.layer
    inner = stop + gap if keep else 0
    retainer = None
    if keep:
        # Starts inside the wall so that the two really merge.
        retainer = outline.prism(stop, z - 0.2, z + height).cut(outline.prism(0, z - 1, z + height + 1))
    ring = outline.prism(p.side, z, z + foot).cut(outline.prism(inner, z - 1, z + foot + 1))
    if sealing:
        low, top, d = z + foot - 0.2, z + foot + rise, p.side - 0.05  # rooted in the ring
        outside = outline.beveled(d, low, top, rise, top=True)
        inside = outline.beveled(d - lip, low, top, rise, top=True)
        ring = ring.fuse(outside.cut(inside))
    return _finish(ring, "gasket"), retainer


def _snap(outline, p, res, base_outer, base_inner, lid_outer, lid_inner):
    n, c, e, w = p.nozzle, p.clearance, p.engagement, p.side
    parting = p.split_height + p.gasket
    skirt = 3 * n
    depth = e + c
    tail = max(2 * p.layer, n)  # skirt below the ridge

    length = math.sqrt(1.5 * skirt * e / TARGET_STRAIN)
    length = max(length, p.gasket + depth + 2 * n)
    length = math.ceil(length / p.layer - 1e-6) * p.layer
    room = parting + p.bottom - depth - tail  # tab length if the skirt reached the bed
    safe = max(math.sqrt(1.5 * skirt * e / MAX_STRAIN), p.gasket + depth + n)
    # Leave 2 mm of base below the skirt to push against, but give that up before tab length.
    length = min(length, max(room - 2.0, min(safe, room - 0.5)))
    shortest = p.gasket + depth + p.layer  # or the groove would break through the rim
    if length < shortest - 1e-6:
        raise CaseError(
            f"Split height must be at least {p.split_height + shortest - length:.1f} mm to fit the "
            "snap groove below the rim."
        )
    res.strain = 1.5 * skirt * e / length**2
    if res.strain > 1.25 * TARGET_STRAIN:
        risk = (
            "are likely to break"
            if res.strain > 2 * MAX_STRAIN
            else "may wear or crack with frequent opening"
            if res.strain > MAX_STRAIN + 1e-9
            else "are stiffer than ideal"
        )
        res.warnings.append(
            f"The tabs are only {length:.1f} mm long and {risk} ({100 * res.strain:.1f}% strain). "
            "Raise the split height or reduce the snap engagement."
        )
    flare_top = parting + skirt + c + skirt
    if flare_top > p.total_height + p.top + 1e-6:
        raise CaseError(
            f"The lid is too shallow: total height must be at least {flare_top - p.top:.1f} mm "
            "with this split height."
        )

    slot = 2 * n
    outline.at(w + c + skirt)
    tabs, balanced = place_tabs(
        outline.at(w), p.tab_width, p.tab_spacing, skirt / 2, slot, 2 * (c + skirt) + e, slide=False
    )
    if len(tabs) < 2:
        raise CaseError("Could not find two places flat enough for a tab; try narrower tabs.")
    if not balanced:
        res.warnings.append("The tabs are bunched on one side of the case; try narrower tabs.")
    res.tabs = tabs

    ridge_z = parting - length
    skirt_z = ridge_z - depth - tail
    # The ridge's upper flank rests on the groove's, so the lid cannot rattle upward.
    groove_z = ridge_z - c
    ridges, grooves, slots = [], [], []
    for t in tabs:
        half, back = t.width / 2, -t.sag - depth - 0.5
        ridges.append(_box(t, -half, half, back, c + 0.3, ridge_z - depth, ridge_z + depth))
        g = half + slot / 2
        grooves.append(_box(t, -g, g, back, 1, groove_z - depth, groove_z + depth))
        for x in (-half - slot, half):
            slots.append(_box(t, x, x + slot, -t.sag, c + skirt + 1, skirt_z - 1, parting))
    base = base_outer.cut([base_inner] + outline.wedges(grooves, w, depth, groove_z))

    skirt_outer = outline.beveled(w + c + skirt, skirt_z, flare_top, c + skirt, top=True)
    lid = lid_outer.fuse(skirt_outer).cut(
        [lid_inner, outline.prism(w + c, skirt_z - 1, parting)] + slots
    )
    return base, lid.fuse(outline.wedges(ridges, w + c, depth, ridge_z))


def _clip_sizes(p, width):
    n, c = p.nozzle, p.clearance
    s = {}
    s["ledge"] = 3 * n  # thinnest edge of the clamped ledge
    s["back"] = 0.2  # groove's distance from the wall
    s["hook"] = 4 * n
    s["lip"] = 4 * n
    s["out"] = s["back"] + s["hook"] + 2 * c + s["lip"]  # how far the lug stands out
    s["spine"] = 5 * n
    s["lip_top"] = -(s["ledge"] + s["lip"] + 6 * n + WEDGE * width)
    s["bottom"] = s["lip_top"] - 4 * n - c
    return s


def _clip_parts(p, width, sag):
    """(lug, groove, clip) for the base side, z measured from the parting plane."""
    c = p.clearance
    s = _clip_sizes(p, width)
    out, bottom, lip_top = s["out"], s["bottom"], s["lip_top"]
    lip_in = out - s["lip"]
    half = width / 2
    far = out + c + s["spine"]

    def ceiling(o):
        return -(s["ledge"] + out - o)

    # Below the clamped 45 degree face, which also drops 3 degrees along X.
    lo, hi = -2.0, far + 1
    drop = WEDGE * (width + 1)
    below = _extrude(
        [(lo, ceiling(lo) - drop), (hi, ceiling(hi) - drop), (hi, bottom - 9), (lo, bottom - 9)],
        -half - 1,
        half + 1,
        WEDGE * (width + 2),
    )
    embed = sag + 0.4
    lug = _extrude(
        [(-embed, 0), (out, 0), (out, bottom), (-embed, bottom - out - embed)], -half, half
    )
    groove = _extrude(
        [
            (s["back"], ceiling(s["back"])),
            (s["back"], bottom),
            (lip_in, bottom),
            (lip_in, lip_top),
            (out + 1, lip_top),
            (out + 1, ceiling(out + 1)),
        ],
        -half - 1,
        half + 1,
    ).common(below)
    finger = _extrude(
        [
            (s["back"] + c, ceiling(s["back"] + c)),
            (s["back"] + c, bottom + c),
            (lip_in - c, bottom + c),
            (lip_in - c, lip_top + c),
            (far, lip_top + c),
            (far, ceiling(far)),
        ],
        -half,
        half,
    ).common(below)
    spine = _extrude(
        [(out + c, lip_top + c), (far, lip_top + c), (far, -lip_top - c), (out + c, -lip_top - c)],
        -half,
        half,
    )
    clip = _finish(spine.fuse([finger, _mirror(finger)]), "clip")
    return s, lug, groove, clip


def _clips(outline, p, res, base_outer=None, base_inner=None, lid_outer=None, lid_inner=None):
    n, c, w = p.nozzle, p.clearance, p.side
    required = p.clips
    parting = p.split_height + p.gasket
    sizes = _clip_sizes(p, p.tab_width)
    if required:
        depth = -sizes["bottom"] + 2 * n
        if parting - depth < -p.bottom - 1e-6:
            raise CaseError(
                f"Split height must be at least {depth - p.bottom - p.gasket:.1f} mm for clips."
            )
        if parting + depth > p.total_height + p.top + 1e-6:
            raise CaseError(
                f"Total height must be at least {parting + depth - p.top:.1f} mm for clips with "
                "this split height."
            )
    reach = sizes["out"] + c + sizes["spine"] + 1
    max_sag = 1.0  # the lugs are trimmed to the inside of the wall, however thin
    tabs, balanced = ([], False)
    if required:
        tabs, balanced = place_tabs(
            outline.at(w), p.tab_width, p.tab_spacing, max_sag, 0.5, reach, slide=True
        )
        if len(tabs) < 2:
            raise CaseError(
                "Could not find two places with room to slide on a clip; try narrower tabs or "
                "snap tabs."
            )
        if not balanced:
            res.warnings.append("The clips are bunched on one side of the case; try narrower tabs.")
    width = tabs[0].width if tabs else p.tab_width
    sag = max([t.sag for t in tabs], default=0)
    sizes, lug, groove, clip = _clip_parts(p, width, sag)

    # Clip in printing orientation: standing on its end, layers across the pull.
    to_print = App.Placement(V(-width / 2, 0, 0), App.Rotation(V(1, 1, 1), 120))
    # Baked into the geometry, because a Body drops its feature's own placement.
    res.clip = clip.transformed(to_print.inverse().toMatrix(), True)
    if not required:
        res.clip_placements = [App.Placement()]
        return None
    res.tabs = tabs
    # Clips come off the way they went on: along the wall.
    off = App.Placement(V(), App.Rotation(V(0, 1, 0), 90))
    res.clip_motion = to_print.inverse() * off
    res.clip_placements = [
        t.placement.multiply(App.Placement(V(0, 0, parting), App.Rotation())).multiply(to_print)
        for t in tabs
    ]

    # Base lugs rise past the gasket and meet the lid lugs: a hard stop for the gasket.
    out, half = sizes["out"], width / 2
    if p.gasket > 0:
        rim = _extrude([(-9, -p.gasket), (c, -p.gasket), (c, 1), (-9, 1)], -half - 1, half + 1)
        base_lug = lug.cut(rim)
    else:
        base_lug = lug
    peg_h = 2.5 * n
    peg = Part.makeCone(3 * n, 1.5 * n, peg_h, V(0, -out / 2, 0))
    socket = Part.makeCone(3 * n + c, 1.5 * n + c, peg_h + 0.2, V(0, -out / 2, 0))
    lid_lug, lid_groove = _mirror(lug), _mirror(groove)

    def everywhere(shape):
        return [_placed(shape, t, parting) for t in tabs]

    top, bot = p.total_height + p.top, -p.bottom
    beyond_bed = outline.prism(w + reach + 5, bot - 60, bot)
    beyond_roof = outline.prism(w + reach + 5, top, top + 60)
    base = base_outer.fuse(everywhere(base_lug) + everywhere(peg)).cut(
        [base_inner, beyond_bed] + everywhere(groove)
    )
    lid = lid_outer.fuse(everywhere(lid_lug)).cut(
        [lid_inner, beyond_roof] + everywhere(lid_groove) + everywhere(socket)
    )
    return base, lid


# --------------------------------------------------------------------------
# Hooks along one side, screw-pivoted latches opposite
# --------------------------------------------------------------------------

# Nominal diameter: (nut width across flats, nut thickness), ISO 4032
NUTS = {2.0: (4.0, 1.6), 2.5: (5.0, 2.0), 3.0: (5.5, 2.4), 4.0: (7.0, 3.2), 5.0: (8.0, 4.7)}


def _nut(d):
    sizes = sorted(NUTS)
    return tuple(float(np.interp(d, sizes, [NUTS[k][i] for k in sizes])) for i in (0, 1))


def _latch_sizes(p):
    n, c, d = p.nozzle, p.clearance, p.screw_diameter
    flats, nut = _nut(d)
    z = {"r": d / 2, "nut_flats": flats + 2 * p.nut_clearance, "nut_depth": nut + 0.6}
    z["ear"] = z["nut_flats"] / math.sqrt(3) + 2 * n  # ear radius around the screw
    z["ear_head"] = max(4 * n, 0.6 * d)
    z["ear_nut"] = z["nut_depth"] + 3 * n
    z["width"] = p.screw_length - z["ear_head"] - z["ear_nut"] - 2 * c
    z["eye"] = d / 2 + c + max(3 * n, 0.5 * d)
    z["out"] = z["ear"] + 0.5  # screw's distance from the wall
    z["spring"] = max(d, 4 * n)  # thickness of the C-shaped spring
    gap = 0.5 if p.flat_latch else 1.8
    z["offset"] = d / 2 + c + gap + z["spring"] / 2  # of the spring from the line of pull
    z["front"] = z["out"] + z["ear"]  # of the ears
    if p.flat_latch:
        z["front"] = max(z["front"], z["out"] + z["offset"] + z["spring"] / 2)
    z["jaw"] = z["spring"] + 0.2
    z["preload"] = 0.35 * p.engagement
    return z


def _latch_parts(p, z, rise, sag, tail, gap=0.0):
    """(ears, tongue groove, ear cuts, latch) for the base side, from the parting plane.

    rise: distance of each screw from the parting plane.
    tail: how far a flat latch reaches below its jaw.
    gap: room between the wall and lid ears that hang below the lid's edge.
    """
    c, r, out = p.clearance, z["r"], z["out"]
    half = p.screw_length / 2
    embed = sag + 0.4
    front = z["front"]
    low = -(rise + (math.sqrt(2) - 1) * z["ear"])
    t0, tw = max(c, gap) + 0.4, 1.2  # ridge that keeps the lid from sliding toward the hooks

    def ear_profile(ridge):
        top = [(t0, 0), (t0 + tw, tw), (t0 + 2 * tw, 0)] if ridge else []
        return [(-embed, 0)] + top + [(front, 0), (front, low), (-embed, low - front - embed)]

    spans = ((-half, -half + z["ear_head"]), (half - z["ear_nut"], half))
    base_ears = [_extrude(ear_profile(True), a, b) for a, b in spans]
    lid_ears = [_mirror(_extrude(ear_profile(False), a, b)) for a, b in spans]
    e = c * math.sqrt(2)
    notch = _extrude(
        [(t0 - e, 0), (t0 + tw, tw + e), (t0 + 2 * tw + e, 0), (t0 + tw, -1)], -half - 1, half + 1
    )

    # Screw hole with a roof that prints as a short bridge, and a hexagonal nut pocket.
    rh = r + c
    k, q = rh / math.sqrt(2), rh * (math.sqrt(2) - 1)
    if p.teardrop:
        roof = [(out - k, k - rise), (out, 2 * k - rise), (out + k, k - rise)]
    else:
        roof = [(out - k, k - rise), (out - q, rh - rise), (out + q, rh - rise), (out + k, k - rise)]
    hole = Part.makeCylinder(rh, 2 * half + 2, V(-half - 1, -out, -rise), V(1, 0, 0)).fuse(
        _extrude(roof, -half - 1, half + 1)
    )
    corner = z["nut_flats"] / math.sqrt(3)
    first = math.pi / 6 if p.teardrop else 0.0  # a corner at the top, or a flat
    angles = [first + i * math.pi / 3 for i in range(6)]
    hexagon = [(out + corner * math.cos(a), -rise + corner * math.sin(a)) for a in angles]
    cuts = [hole, _extrude(hexagon, half - z["nut_depth"], half + 1)]

    # The latch hangs from the lid's screw and its jaw closes under the base's screw.
    x0 = -half + z["ear_head"] + c
    x1 = x0 + z["width"]
    inner = out + z["offset"] - z["spring"] / 2
    outer = inner + z["spring"]
    seat = -rise - r + z["preload"]
    floor = seat - z["jaw"]
    crest = 0.67 * r
    tip = r + 1.5
    detent = p.engagement - z["preload"]
    fillet = 0.6 if p.flat_latch else 1.0
    if p.flat_latch:
        end = floor - tail
        taper = min(1.2, 0.4 * tail)
        pull = [
            (inner - 0.6, floor),
            (inner, floor - 0.6),
            (inner, end + 1.5 * taper),
            (inner + taper, end),  # thinner at the end, to let a fingertip in
            (outer - 0.4, end),
            (outer, end + 0.4),
            (outer, seat + 1),
        ]
    else:
        pull = [
            (outer + 4, floor),  # lip to pull on
            (outer + 4, floor + 2),
            (outer + 3, floor + 2.4),
            (outer - 0.1, floor + 2.4),
            (outer - 0.1, seat + 1),
        ]
    jaw = [
        (inner + 0.1, seat + fillet),
        (inner - fillet, seat),
        (out, seat),
        (out - crest, seat + detent),
        (out - tip, seat + detent - 0.7 * (tip - crest)),
        (out - tip, floor + 1),
        (out - tip + 1, floor),
    ] + pull
    eye = z["eye"]
    latch = _extrude([(inner, floor + 0.1), (outer, floor + 0.1), (outer, rise + eye), (inner, rise + eye)], x0, x1)
    latch = latch.fuse(
        [
            _extrude(jaw, x0, x1),
            _extrude([(out, rise - eye), (outer - 0.1, rise - eye), (outer - 0.1, rise + eye), (out, rise + eye)], x0, x1),
            _extrude([(inner - 1, rise - eye + 0.1), (inner + 0.1, rise - eye + 0.1), (inner + 0.1, rise - eye - 1)], x0, x1),
            Part.makeCylinder(eye, x1 - x0, V(x0, -out, rise), V(1, 0, 0)),
        ]
    ).cut(Part.makeCylinder(rh, x1 - x0 + 2, V(x0 - 1, -out, rise), V(1, 0, 0)))
    return base_ears, lid_ears, notch, cuts, _finish(latch, "latch"), x0


def _hook_parts(p, sag):
    """(ledge, hook) profiles: the lid's hook tucks under a ledge on the base."""
    n, c = p.nozzle, p.clearance
    ledge, reach, thick, edge = 5 * n, 4 * n, 4 * n, 3 * n
    embed = sag + 0.4
    base = [(-embed, 0), (ledge, 0), (ledge, -edge), (-embed, -edge - ledge - embed)]
    gap = c / 2  # vertical play
    face = lambda o: -(edge + ledge - o) - gap  # the 45 degree face that holds the lid down
    outer = ledge + c + thick
    toe = ledge - reach
    hook = [
        (ledge + c, 0),
        (outer, 0),
        (outer, face(toe) - 0.5),
        (outer - 0.6, face(toe) - 1.1),
        (toe + 0.5, face(toe) - 1.1),
        (toe, face(toe) - 0.6),
        (toe, face(toe)),
        (ledge + c, face(ledge + c)),
    ]
    # Above the parting plane the hook hangs from a block that flares out from the lid wall.
    block = [(-embed, 0), (outer, 0), (outer, thick), (-embed, thick + outer + embed)]
    return base, hook, block


def _frame_tab(s, i, window, width):
    origin, t, sag = s.frame(i, window)
    rot = App.Rotation(V(0, 0, 1), math.degrees(math.atan2(t[1], t[0])))
    return Tab(App.Placement(V(origin[0], origin[1], 0), rot), width, sag)


def _spread(s, good, count, width, pitch):
    """Up to count sample indices, evenly spread over the usable ones, at least pitch apart."""
    good = np.asarray(good)
    if not len(good):
        return []
    # Start after the largest gap, so that a stretch across the seam stays in one piece.
    gaps = np.diff(np.append(good, good[0] + s.n))
    first = (int(np.argmax(gaps)) + 1) % len(good)
    order = np.concatenate((good[first:], good[:first] + s.n))
    a, b = order[0] * s.step, order[-1] * s.step
    usable = b - a + width
    for k in range(count, 0, -1):
        even = [a - width / 2 + usable * (j + 0.5) / k for j in range(k)]
        # If evenly spread ones are too close together, move them out to the ends.
        apart = [a + (b - a) * j / (k - 1) for j in range(k)] if k > 1 else even
        for wanted in (even, apart):
            picks = [int(order[np.argmin(np.abs(order * s.step - x))]) for x in wanted]
            if all((y - x) * s.step >= pitch for x, y in zip(picks, picks[1:])) and (
                k == 1 or (picks[0] + s.n - picks[-1]) * s.step >= pitch
            ):
                return [i % s.n for i in picks]
    return []


def _hinge_sides(face, s, width):
    """Outward directions of the sides that can carry hooks, longest first."""
    sides = {}
    for e in face.OuterWire.Edges:
        if e.Curve.TypeId != "Part::GeomLine" or e.Length < width:
            continue
        a, b = (np.array((v.X, v.Y)) for v in e.Vertexes)
        t = (b - a) / np.hypot(*(b - a))
        for n in (np.array((t[1], -t[0])), np.array((-t[1], t[0]))):
            # Nothing may lie beyond the hooks, or the lid could not swing.
            if (s.pts @ n).max() <= a @ n + 0.05:
                angle = round(math.degrees(math.atan2(n[1], n[0])) % 360, 1)
                sides[angle] = sides.get(angle, 0) + e.Length
    if sides:
        # The back (+Y) wins among equals, and the order does not depend on the edge order.
        return sorted(sides, key=lambda q: (-round(sides[q], 2), abs((q - 90 + 180) % 360 - 180), q))
    return [90.0, 270.0, 0.0, 180.0]


def _place_hooks(outline, p):
    """(hooks, outward normal of the hinge side, sampled outline)"""
    face = outline.at(p.side)
    s = _Sampled(face)
    if p.hinge_angle is None:
        sides = _hinge_sides(face, s, min(p.tab_width, 8.0))
        angle = math.radians(sides[p.hinge_side % len(sides)])
    else:
        angle = math.radians(p.hinge_angle)
    normal = np.array((math.cos(angle), math.sin(angle)))
    far = (s.pts @ normal).max()
    hook_width, picks = p.tab_width, []
    while not picks:
        frames = [s.frame(i, hook_width) for i in range(s.n)]
        aligned = [
            i
            for i, q in enumerate(frames)
            if q and np.array((q[1][1], -q[1][0])) @ normal > 0.9998
            and q[0] @ normal > far - 0.05
            and q[2] <= 1.0
        ]
        count = max(1, round((len(aligned) * s.step + hook_width) / p.tab_spacing))
        picks = _spread(s, aligned, max(2, count), hook_width, 1.5 * hook_width)
        if not picks:
            hook_width *= 0.8
            if hook_width < 4:
                raise CaseError("There is no room for a hook there; choose another hinge side.")
    return [_frame_tab(s, i, hook_width, hook_width) for i in picks], normal, s


def _hook_shapes(p, hooks):
    """([base ledges], [lid hooks and their blocks]) in place."""
    parting = p.split_height + p.gasket
    ledge, hook, block = _hook_parts(p, max(t.sag for t in hooks))
    hw = hooks[0].width / 2
    ledge, hook = _extrude(ledge, -hw, hw), _extrude(hook, -hw, hw)
    block = _mirror(_extrude([(o, -v) for o, v in block], -hw, hw))
    if p.gasket > 0:
        ledge = ledge.cut(_gasket_room(p, hw + 1))
    return (
        [_placed(ledge, t, parting) for t in hooks],
        [_placed(q, t, parting) for t in hooks for q in (block, hook)],
    )


BEVEL = 1.5  # of the wall at a slot hinge


def _tongue(p):
    """(length, thickness at its end, room above it) of the tongues of a slot hinge."""
    return 3 * p.nozzle, 2 * p.layer, math.sqrt(2) * p.clearance


def _swing(axis, points, face, rim, outward):
    """How far the lid's points near the front wall dig into it while the lid turns open.

    face: y of the wall's surface, or a function of z.  outward: whether the wall is on its -Y side.
    """
    ay, az = axis
    worst = 0.0
    for k in range(120):
        t = 0.01 * k
        for y, z in points:
            y, z = y - ay, z - az
            y, z = ay + y * math.cos(t) + z * math.sin(t), az - y * math.sin(t) + z * math.cos(t)
            if z < rim:
                at = face(z) if callable(face) else face
                worst = max(worst, at - y if outward else y - at)
    return worst


def _slot_shapes(p, hooks):
    """([base blocks], [lid tongues], [slots to cut]) in place, for a hinge that lifts out.

    The blocks stand behind the lid.  The tongues have a sloping top, along which they leave the
    slots when the front of the lid is raised.
    """
    n, c, g = p.nozzle, p.clearance, p.gasket
    parting = p.split_height + g
    long, thin, play = _tongue(p)
    half = hooks[0].width / 2
    space = half + c + 0.1
    wide = space + 2 * n
    embed = max(t.sag for t in hooks) * (wide / half) ** 2 + 0.4
    wall = c + max(long + 0.3 + 2 * n, BEVEL + 2 * n)  # its outer side
    lip = thin + long + play
    crest = lip + 0.6
    high = max(crest, min(crest + BEVEL, p.total_height + p.top - parting))
    low = -max(0.3, g) - 2 * n
    block = [
        (-embed, -g), (c, -g), (c, crest), (c + high - crest, high), (wall, high), (wall, low), (-embed, low - wall - embed)
    ]
    tongue = [(-embed, 0), (c, 0), (c + long, 0.2), (c + long, thin), (-embed, thin + long + c + embed)]
    end = c + long + 0.3
    slot = [(c - 0.01, -0.3), (end, -0.3), (end, thin + play - 0.3), (c - 0.01, lip + 0.01)]
    return tuple(
        [_placed(_extrude(points, -a, a), t, parting) for t in hooks]
        for points, a in ((block, wide), (tongue, half), (slot, space))
    )


def _slot_motion(p, res, hooks):
    c, parting = p.clearance, p.split_height + p.gasket
    long, thin, _play = _tongue(p)
    h = hooks[0].placement
    res.hooks = hooks
    res.lid_motion = App.Placement(
        h.multVec(V(0, -(c + 0.8 * long), parting + thin + long + 1.3)), h.Rotation * App.Rotation(V(0, 1, 0), 90)
    )
    res.lid_angle = 90.0  # the lid then lies just above the blocks


def _hinge(p, res, hooks):
    """(solids for the base, solids for the lid, solids to cut from the base)"""
    if p.slots:
        blocks, tongues, slots = _slot_shapes(p, hooks)
        _slot_motion(p, res, hooks)
        return blocks, tongues, slots
    ledges, hangers = _hook_shapes(p, hooks)
    _hinge_motion(p, res, hooks)
    return ledges, hangers, []


def _gasket_room(p, half):
    """What parts outside the base's wall must leave free over its rim, from the parting plane."""
    g, c = p.gasket, p.clearance
    return _extrude([(-9, -g), (c, -g), (c, 3), (-9, 3)], -half, half)


def _hinge_motion(p, res, hooks):
    # The lid turns about a line outside and below the hooks' toes: from there the toes leave
    # along the ledge's 45 degree face and nothing on the lid moves down onto the base.
    parting = p.split_height + p.gasket
    top, bot = p.total_height + p.top, -p.bottom
    out, depth = 5 * p.nozzle, 11 * p.nozzle + p.clearance / 2
    h = hooks[0].placement
    res.hooks = hooks
    res.lid_motion = App.Placement(
        h.multVec(V(0, -out, parting - depth)), h.Rotation * App.Rotation(V(0, 1, 0), 90)
    )
    # Stop before the lid's top edge would reach the table.
    above, table = top - parting + depth, parting - depth - bot
    res.lid_angle = min(110.0, math.degrees(math.acos(max(-1.0, -max(table, 0.0) / above))))


def _latch_reach(p):
    """How far a closed latch and its mounts stand out from the wall."""
    z = _latch_sizes(p)
    lip = z["out"] + z["offset"] + z["spring"] / 2 + (0.0 if p.flat_latch else 4.0)
    return max(z["front"], lip)


def _hooks_and_latches(
    outline, p, res, base_outer, base_inner, lid_outer, lid_inner, latches=None, hangers=None
):
    """latches: where they go, if already known.  hangers: the lid's side of another hinge, to use
    instead of the hooks; its motion is then up to the caller."""
    n, c, w = p.nozzle, p.clearance, p.side
    parting = p.split_height + p.gasket
    level = parting - p.latch_drop
    if p.screw_diameter < 1.5 or p.screw_diameter > 6:
        raise CaseError("Screw diameter must be between 1.5 and 6 mm.")
    if p.latch_count < 1:
        raise CaseError("At least one latch is needed.")
    if p.hinge_side < 0:
        raise CaseError("Hinge side cannot be negative.")
    z = _latch_sizes(p)
    least_width = 2 * n
    if z["width"] < least_width - 1e-6:
        raise CaseError(
            f"The screws must be at least {math.ceil(10 * (p.screw_length + least_width - z['width']) - 1e-6) / 10:.1f} mm long for this "
            "diameter."
        )
    if z["width"] < 4.0:
        res.warnings.append(
            f"The latches are only {z['width']:.1f} mm wide; longer screws make them stronger."
        )

    # Place the screws far enough apart for the spring to flex gently, if there is room.
    def strain(rise):
        spring = 2 * rise - z["eye"] + z["r"] - z["preload"]
        return p.engagement * z["spring"] / (2 * z["offset"] * spring)

    below = max(z["ear"], z["r"] - z["preload"] + z["jaw"])
    room_base = level + p.bottom - below
    room_lid = p.total_height + p.top - level - max(z["ear"], z["eye"])
    least = z["ear"] + 0.2
    if room_base < least - 1e-6:
        raise CaseError(
            f"Split height must be at least {p.split_height + least - room_base:.1f} mm for "
            "latches with these screws."
        )
    if room_lid < least - 1e-6:
        raise CaseError(
            f"Total height must be at least {p.total_height + least - room_lid:.1f} mm for "
            "latches with these screws and this split height."
        )
    rise = least
    # A flat latch keeps some height for its tail.
    room = min(room_base - (4.0 if p.flat_latch else 0.0), room_lid)
    while strain(rise) > TARGET_STRAIN and rise < room - 0.1:
        rise += 0.1
    tail = 0.0
    if p.flat_latch:
        free = level + p.bottom - rise - (z["r"] - z["preload"] + z["jaw"])
        tail = min(6.0, free)
        if tail < 3.0:
            res.warnings.append(
                f"The latches reach only {tail:.1f} mm below the catch, which is little to pull "
                "on; raise the split height or use smaller screws."
            )
    res.strain = strain(rise)
    if res.strain > MAX_STRAIN:
        res.warnings.append(
            f"The latches are short and stiff ({100 * res.strain:.1f}% strain) and may wear; use "
            "smaller screws, a lower snap engagement or a taller case."
        )

    hooks, normal, s = _place_hooks(outline, p)
    if latches is None:
        length = p.screw_length
        # Free space on the head's side to push the screw in.
        free = -1.5 * length - 4, length / 2 + 2, z["out"] + z["offset"] + z["spring"] + 5
        latches = _place_latches(p, res, s, normal, length, z["width"], free)
    ledges, slots = [], []
    if hangers is None:
        ledges, hangers, slots = _hinge(p, res, hooks)
    length = p.screw_length

    sag = max(t.sag for t in latches)
    gap = 0.0
    if p.latch_drop > 0:
        # As the lid opens, ears below its edge first swing a little toward the base's wall.
        origins = [np.array((t.placement.Base.x, t.placement.Base.y)) for t in latches]
        away = max(1.0, (s.pts @ normal).max() - max(o @ normal for o in origins))
        arm = 11 * n + c / 2
        gap = c + 0.1 + min(p.latch_drop, arm) * arm / away
    base_ears, lid_ears, notch, cuts, latch, x0 = _latch_parts(p, z, rise, sag, tail, gap)
    if gap:
        wall = _extrude([(-9, -9), (gap, -9), (gap, p.latch_drop), (-9, p.latch_drop)], -length, length)
        lid_ears = [q.cut(wall) for q in lid_ears]

    def at(shapes):
        turned = [q.mirror(V(0, 0, 0), V(1, 0, 0)) for q in shapes] if any(t.flip for t in latches) else []
        return [_placed(q, t, level) for t in latches for q in (turned if t.flip else shapes)]

    if p.gasket > 0 and not gap:
        base_ears = [q.cut(_gasket_room(p, length)) for q in base_ears]
    top, bot = p.total_height + p.top, -p.bottom
    wide = w + _latch_reach(p) + 15
    base = base_outer.fuse(at(base_ears) + ledges).cut(
        [base_inner, outline.prism(wide, bot - 60, bot)] + at(cuts) + slots
    )
    lid = lid_outer.fuse(at(lid_ears) + hangers).cut(
        [lid_inner, outline.prism(wide, top, top + 60)]
        + at([_mirror(q) for q in cuts] + [notch])
    )
    # Printed lying on its side, so that it flexes along the layers.
    to_print = App.Placement(V(x0, 0, 0), App.Rotation(V(1, 1, 1), 120))
    res.clip = latch.transformed(to_print.inverse().toMatrix(), True)
    res.clip_placements = [
        t.placement.multiply(
            App.Placement(V(-2 * x0 - z["width"] if t.flip else 0, 0, level), App.Rotation())
        ).multiply(to_print)
        for t in latches
    ]
    res.tabs = latches
    turn = App.Rotation(V(0, 1, 0), 90)
    pivot = App.Placement(V(0, -z["out"], level + rise), turn.inverted())
    res.clip_motion = res.clip_placements[0].inverse() * latches[0].placement * pivot
    count = 2 * len(latches)
    res.hardware = f"{count} screws M{p.screw_diameter:g} x {length:g} mm and {count} nuts"
    return base, lid


def _place_latches(p, res, s, normal, length, width, free, kind="latches", advice="shorter screws"):
    """Places opposite the hinge, or as nearly opposite as the outline allows.

    free: what must be clear of other walls, from and to along the wall, and outward.
    """
    window = length + 2
    picks = []
    sags = s.sags(window)
    # Prefer flat places facing away from the hooks.  On a curved wall the mounts reach back.
    for max_sag in (1.0, 6.0):
        facing = {}
        for i in np.flatnonzero(sags <= max_sag):
            q = s.frame(i, window)
            toward = -(np.array((q[1][1], -q[1][0])) @ normal)
            if toward > 0.3 and not s.blocked(q[0], q[1], *free):
                facing[int(i)] = toward
        for limit in (0.97, 0.3):
            good = sorted(i for i, v in facing.items() if v >= limit)
            found = _spread(s, good, p.latch_count, length, 2 * length + 5)
            if len(found) > len(picks):
                picks = found
            if len(picks) == p.latch_count:
                break
        if picks:
            break
    if not picks:
        raise CaseError(
            f"There is no flat enough place for {kind} opposite the hinge; choose another hinge "
            f"side or {advice}."
        )
    if len(picks) < p.latch_count:
        res.warnings.append(f"Only {len(picks)} of {p.latch_count} {kind} fit.")
    return [_frame_tab(s, i, window, width) for i in picks]


def _hinge_and_springs(outline, p, res, base_outer, base_inner, lid_outer, lid_inner):
    """A hinge, and opposite it springs on the lid that click into housings outside the base.

    Each spring hangs from a bracket on the lid.  Its teeth catch in the front wall of the housing,
    at both sides of a notch; through the notch comes a pad to push the spring in with.
    """
    n, c = p.nozzle, p.clearance
    parting = p.split_height + p.gasket
    top, bot = p.total_height + p.top, -p.bottom
    if p.latch_count < 1:
        raise CaseError("At least one spring catch is needed.")
    if p.hinge_side < 0:
        raise CaseError("Hinge side cannot be negative.")
    hooks, normal, s = _place_hooks(outline, p)
    base_adds, lid_adds, base_cuts = _hinge(p, res, hooks)

    leg, catch, cheek = 2 * n, 1.5 * p.engagement, 6 * n
    depth = catch + c
    front = depth + 2 * n  # thickness of the housing's front wall
    proud = depth + 0.3  # the pad is flush when the spring is free
    out = c + front + proud  # of the pad from the spring
    tail = out - depth + 2.0  # from the tooth to the end of the pad
    least = max(depth + 1.0, 3.0)
    room = parting - bot - max(0.8, 3 * p.layer) - 0.4 - tail
    if room < least - 1e-6:
        raise CaseError(f"Split height must be at least {math.ceil(10 * (p.split_height + least - room) - 1e-6) / 10:.1f} mm for spring catches.")
    length = min(room, max(least, math.sqrt(1.5 * leg * catch / TARGET_STRAIN)))

    width = max(8.0, p.tab_width)
    around = 2 * (cheek + 1.0)
    places = _place_latches(
        p, res, s, normal, width + around, width, (-width / 2 - around, width / 2 + around, 12.0),
        "spring catches", "narrower tabs",
    )
    # While the lid turns, the springs do not leave straight up.
    axis = np.array((res.lid_motion.Base.x, res.lid_motion.Base.y)) @ normal, res.lid_motion.Base.z
    bend, turned = catch, 0.0
    for t in places:
        o = t.placement.Base
        outward = t.placement.Rotation.multVec(V(0, -1, 0))
        facing = -(outward.x * normal[0] + outward.y * normal[1])
        turned = max(turned, math.sqrt(max(0.0, 1 - facing**2)))
        face = o.x * normal[0] + o.y * normal[1] - 4.0
        points = [(face - catch, parting - length), (face + c, parting - length - depth)]
        flared = lambda z: face - depth * max(0.0, 1 + (z - parting) / (length - depth))
        bend = max(bend, _swing(axis, points, flared, parting, True))
    res.strain = 1.5 * leg * bend / length**2
    if res.strain > MAX_STRAIN:
        risk = "are likely to break" if res.strain > 2 * MAX_STRAIN else "may wear or crack with frequent opening"
        help_ = "Hooks instead of slots, a" if p.slots else "A"
        res.warnings.append(
            f"The springs are {length:.1f} mm long, bend {bend:.1f} mm and {risk} ({100 * res.strain:.1f}% strain). "
            f"{help_} higher split or a lower snap engagement helps."
        )
    beside = 0.5 + bend * turned  # play along the wall
    face = c + leg + 1.4 * bend + 0.4  # inner side of the housing's front wall
    embed = max(t.sag for t in places) + 0.4
    half, pad = width / 2, max(4.0, 0.4 * width) / 2
    whole = half + beside + cheek
    tooth, end = -length, -length - tail
    floor = end - 0.4

    # Ridges on the housing keep the lid from sliding off its hinge.
    t0, tw, e = c + 0.4, 1.2, c * math.sqrt(2)
    outer = face + front
    housing = _extrude(
        [(-embed, 0), (t0, 0), (t0 + tw, tw), (t0 + 2 * tw, 0), (outer, 0), (outer, floor - 2 * n), (-embed, floor - 2 * n - outer - embed)],
        -whole, whole,
    )
    if p.gasket > 0:
        housing = housing.cut(_gasket_room(p, whole + 1))
    box = lambda x, o0, o1, z0, z1: Part.makeBox(2 * x, o1 - o0, z1 - z0, V(-x, -o1, z0))
    a, b = half + beside, face + depth
    socket = [(face - 0.2, tooth - c - depth - 0.2), (b, tooth - c), (face - 0.2, tooth - c + depth + 0.2)]
    # The front wall is flared toward the top, because the springs swing out as the lid turns.
    pocket = [(0, floor), (face, floor), (face, tooth + depth), (b, 0), (b, 0.01), (0, 0.01)]
    housing = housing.cut(
        [_extrude(pocket, -a, a), box(a, -0.01, outer + 1, 0, 9), box(pad + beside, face - 0.1, outer + 9, floor, 9), _extrude(socket, -a, a)]
    )
    bracket = _extrude([(-embed, 0), (outer, 0), (outer, 3 * n), (-embed, 3 * n + outer + embed)], -whole, whole)
    groove = [(t0 - e, 0), (t0 + tw, tw + e), (t0 + 2 * tw + e, 0), (t0 + tw, -1)]
    bracket = bracket.cut([_extrude(groove, -whole - 1, -half - 0.1), _extrude(groove, half + 0.1, whole + 1)])
    r, f = face - c - leg, face - c
    spring = [
        _extrude([(r, 0.3), (f, 0.3), (f, tooth - depth), (r, tooth - depth - leg)], -half, half),
        _extrude([(f - 0.3, tooth - depth - 0.3), (face + catch, tooth), (f - 0.3, tooth + depth + 0.3)], -half, half),
        # The pad's upper side slopes like the tooth's, so that it prints without support.
        _extrude([(r, tooth), (f, tooth + depth), (f + out, tooth + depth - out), (f + out, end), (r, end)], -pad, pad),
    ]
    at = lambda shapes: [_placed(q, t, parting) for t in places for q in shapes]
    wide = p.side + outer + proud + 15
    base = base_outer.fuse(at([housing]) + base_adds).cut([base_inner, outline.prism(wide, bot - 60, bot)] + base_cuts)
    lid = lid_outer.fuse(at([bracket]) + lid_adds).cut([lid_inner, outline.prism(wide, top, top + 60)])
    res.tabs = places
    res.bend = bend
    res.clip = Part.makeBox(1, 1, 1)  # not used, but a Body cannot be empty
    res.clip_placements = [App.Placement()]
    return base, lid.fuse(at(spring))


def build(wire, p):
    """Build all parts for a closed planar wire lying in the local XY plane."""
    res = Result()
    _check(p, res)
    outline = Outline(wire)
    w = p.side
    parting = p.split_height + p.gasket
    shells = (
        outline.prism(w, -p.bottom, p.split_height),
        outline.prism(0, 0, parting + 1),
        outline.prism(w, parting, p.total_height + p.top),
        # In the snap lid this must not reach down into the skirt's own cut.
        outline.prism(0, parting, p.total_height),
    )
    if p.hooks and p.spring:
        base, lid = _hinge_and_springs(outline, p, res, *shells)
    elif p.hooks:
        base, lid = _hooks_and_latches(outline, p, res, *shells)
    elif p.clips:
        base, lid = _clips(outline, p, res, *shells)
    else:
        base, lid = _snap(outline, p, res, *shells)
        _clips(outline, p, res)
    # An unused gasket still needs a valid shape, because a Body cannot be empty.
    res.gasket, retainer = _gasket(outline, p, res, p.gasket or 4 * p.layer)
    if p.gasket > 0 and retainer:
        base = base.fuse(retainer)
    res.base = _finish(base, "base")
    res.lid = _finish(lid, "lid")
    return res
