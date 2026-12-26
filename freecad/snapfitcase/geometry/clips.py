# SPDX-License-Identifier: MIT
"""Separate clips that slide along the wall over lugs on the base and lid, and wedge tight."""

import math

import FreeCAD as App
import Part

from .outline import place_tabs
from .shell import gasket_room, join
from .solids import V, finished, lifted, need, placed, turned, upside_down, wall_prism

WEDGE = math.tan(math.radians(3))  # self-locking slope


class Sizes:
    """Distances outward from the wall, and heights from the parting plane."""

    def __init__(self, p, width):
        n, c = p.nozzle, p.clearance
        self.width = width
        self.ledge = 3 * n  # thinnest edge of the clamped ledge
        self.back = 0.2  # groove's distance from the wall
        self.lip = 4 * n
        self.out = self.back + 4 * n + 2 * c + self.lip  # how far the lug stands out
        self.far = self.out + c + 5 * n  # and the clip
        self.lip_top = -(self.ledge + self.lip + 6 * n + WEDGE * width)
        self.bottom = self.lip_top - 4 * n - c


def build(outline, p, result, blanks):
    """Lugs on the base and lid, and the clip for them."""
    sizes = Sizes(p, p.tab_width)
    depth = -sizes.bottom + 2 * p.nozzle
    need(p.parting - depth >= p.bed - 1e-6, f"Split height must be at least {depth - p.bottom - p.gasket:.1f} mm for clips.")
    need(p.parting + depth <= p.roof + 1e-6, f"Total height must be at least {p.parting + depth - p.top:.1f} mm for clips with this split height.")
    reach = sizes.far + 1
    max_sag = 1.0  # the lugs are trimmed to the inside of the wall, however thin
    tabs, balanced = place_tabs(outline.at(p.side), p.tab_width, p.tab_spacing, max_sag, 0.5, reach, slide=True)
    need(len(tabs) >= 2, "Could not find two places with room to slide on a clip; try narrower tabs or snap tabs.")
    if not balanced:
        result.warnings.append("The clips are bunched on one side of the case; try narrower tabs.")
    result.tabs = tabs

    sizes = Sizes(p, tabs[0].width)
    lug, groove, clip = _parts(p, sizes, max(t.sag for t in tabs))
    # Printed standing on its end, layers across the pull.
    to_print = App.Placement(V(-sizes.width / 2, 0, 0), App.Rotation(V(1, 1, 1), 120))
    result.clip = turned(clip, to_print.inverse())
    result.clip_placements = [t.placement * lifted(p.parting) * to_print for t in tabs]
    # Clips come off the way they went on: along the wall.
    result.clip_motion = to_print.inverse() * App.Placement(V(), App.Rotation(V(0, 1, 0), 90))

    # Base lugs rise past the gasket and meet the lid lugs: a hard stop for the gasket.
    base_lug = lug.cut(gasket_room(p, sizes.width / 2 + 1)) if p.gasket > 0 else lug
    n, c = p.nozzle, p.clearance
    height, middle = 2.5 * n, V(0, -sizes.out / 2, 0)
    peg = Part.makeCone(3 * n, 1.5 * n, height, middle)
    socket = Part.makeCone(3 * n + c, 1.5 * n + c, height + 0.2, middle)
    everywhere = lambda *shapes: [placed(shape, t, p.parting) for shape in shapes for t in tabs]
    join(
        outline, p, result, blanks, reach + 5,
        base=everywhere(base_lug, peg), base_cuts=everywhere(groove),
        lid=everywhere(upside_down(lug)), lid_cuts=everywhere(upside_down(groove), socket),
    )


def _parts(p, s, sag):
    """(lug, groove, clip) for the base's side."""
    c, half = p.clearance, s.width / 2
    lip_in = s.out - s.lip

    def ceiling(out):
        """The clamped face, at 45 degrees."""
        return -(s.ledge + s.out - out)

    # What is below it; it also drops 3 degrees along X.
    low, high = -2.0, s.far + 1
    drop = WEDGE * (s.width + 1)
    below = wall_prism(
        [(low, ceiling(low) - drop), (high, ceiling(high) - drop), (high, s.bottom - 9), (low, s.bottom - 9)],
        -half - 1, half + 1, WEDGE * (s.width + 2),
    )

    def hook(back, bottom, lip_in, lip_top, out):
        return [(back, ceiling(back)), (back, bottom), (lip_in, bottom), (lip_in, lip_top), (out, lip_top), (out, ceiling(out))]

    embed = sag + 0.4
    lug = wall_prism([(-embed, 0), (s.out, 0), (s.out, s.bottom), (-embed, s.bottom - s.out - embed)], -half, half)
    groove = wall_prism(hook(s.back, s.bottom, lip_in, s.lip_top, s.out + 1), -half - 1, half + 1).common(below)
    finger = wall_prism(hook(s.back + c, s.bottom + c, lip_in - c, s.lip_top + c, s.far), -half, half).common(below)
    end = s.lip_top + c
    spine = wall_prism([(s.out + c, end), (s.far, end), (s.far, -end), (s.out + c, -end)], -half, half)
    return lug, groove, finished(spine.fuse([finger, upside_down(finger)]), "clip")
