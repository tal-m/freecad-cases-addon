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
    clips: bool


@dataclass
class Tab:
    placement: App.Placement  # X along the wall, Y outward, Z up; origin on the wall
    width: float
    sag: float  # how far the wall falls away behind the origin


@dataclass
class Result:
    base: Part.Shape = None
    lid: Part.Shape = None
    gasket: Part.Shape = None
    clip: Part.Shape = None  # in printing orientation
    clip_placements: list = field(default_factory=list)
    tabs: list = field(default_factory=list)
    strain: float = 0.0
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
    groove = 0 if p.clips else p.engagement + p.clearance
    if p.side < groove + 0.05 - 1e-6:
        raise CaseError(
            f"Side wall thickness must be at least {groove + 0.05:.2f} mm, or the snap groove cuts "
            "right through it. A smaller snap engagement needs less."
        )
    left = p.side - groove
    if left < 2 * p.nozzle - 1e-6:
        where = "The side wall is" if p.clips else "Behind the snap groove the side wall is only"
        risk = (
            "less than one nozzle width, so it may print with gaps"
            if left < p.nozzle - 1e-6
            else "less than two nozzle widths, so it may be weak or leak"
        )
        res.warnings.append(f"{where} {left:.2f} mm: {risk}.")


def _gasket(outline, p, res, thickness):
    """Flat ring with a 45 degree lip, drawn as printed (lip not yet bent)."""
    z = p.split_height
    foot_min = 2 * p.layer
    lip = 1.1 * p.nozzle
    inset = 0.2
    run = p.side - 0.1 - lip - inset  # horizontal room for the lip
    squeeze = min(p.nozzle, thickness / 4)
    rise = min(run, thickness + squeeze - foot_min)
    if rise < 2 * p.nozzle:
        if p.gasket > 0:
            res.warnings.append(
                "The gasket is too thin or the wall too narrow for a sealing lip, so the gasket "
                "is a plain flat ring and seals less well."
            )
        return _finish(
            outline.prism(p.side, z, z + thickness).cut(outline.prism(0, z - 1, z + thickness + 1)),
            "gasket",
        )
    foot = thickness + squeeze - rise
    ring = outline.prism(p.side, z, z + foot).cut(outline.prism(0, z - 1, z + foot + 1))
    # Start slightly inside the foot so the two really merge.
    z1, h = z + foot, rise
    outer = outline.beveled(inset + lip + h, z1, z1 + h + 1, h, top=False)
    inner = outline.beveled(inset + h, z1, z1 + h + 1, h, top=False)
    above = outline.prism(p.side + 1, z1 + h, z1 + h + 2)
    return _finish(ring.fuse(outer.cut([inner, above])), "gasket")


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
    if p.clips:
        base, lid = _clips(outline, p, res, *shells)
    else:
        base, lid = _snap(outline, p, res, *shells)
        _clips(outline, p, res)
    res.base = _finish(base, "base")
    res.lid = _finish(lid, "lid")
    # An unused gasket still needs a valid shape, because a Body cannot be empty.
    res.gasket = _gasket(outline, p, res, p.gasket or 4 * p.layer)
    return res
