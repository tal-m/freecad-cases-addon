# SPDX-License-Identifier: MIT
"""The gasket, and the lip on the base's rim that keeps it in place."""

from ..basics.notes import SEAL, Note
from ..basics.solids import finished, round_up
from . import rim_lip

MARGIN = 0.3  # beside the sealing lip, which spreads when bent


def build(outline, p, result):
    """The gasket and, if there is one, the base with its lip; into the result.

    The gasket is a flat ring around a small lip on the inner edge of the base's rim, which a
    closed ring cannot leave in either direction.  From the ring a thin sealing lip leans inward
    at 45 degrees; it is drawn as printed, not yet bent by the lid.
    """
    thickness = p.gasket or 4 * p.layer  # an unused one still needs a shape, because a Body cannot be empty
    lip, rise, squeeze = _sealing_lip(p, thickness)
    sealing = rise >= 1.35 * p.nozzle
    if p.gasket > 0:
        _advise(p, thickness, rise, sealing, result)
    foot = thickness + squeeze - rise if sealing else thickness  # the part that does not bend

    # The retaining lip is level with the foot.
    z = p.split_height
    stop, gap = 1.2 * p.nozzle, 0.1
    height = foot if sealing else thickness / 2
    retained = p.side - stop - gap >= 1.5 * p.nozzle - 1e-6 and height >= 2 * p.layer - 1e-6
    inner = stop + gap if retained else 0

    ring = outline.prism(p.side, z, z + foot).cut(outline.prism(inner, z - 1, z + foot + 1))
    if sealing:
        low, top, d = z + foot - 0.2, z + foot + rise, p.side - 0.05  # rooted in the ring
        outside = outline.beveled(d, low, top, rise, top=True)
        inside = outline.beveled(d - lip, low, top, rise, top=True)
        ring = ring.fuse(outside.cut(inside))
        if outline.rounding:  # at very round corners the wall is thinner than the lip leans in
            ring = ring.cut(outline.prism(0, z - 1, top + 1))
    result.gasket = finished(ring, "gasket")
    if p.gasket > 0 and retained:
        # Starts inside the wall so that the two really merge.
        retainer = outline.prism(stop, z - 0.2, z + height).cut(outline.prism(0, z - 1, z + height + 1))
        result.base = result.base.fuse(retainer)
    rim_lip.build(outline, p, result)



def _supple(p):
    """A sealing lip this tall bends easily."""
    return 2 * p.nozzle


def _usual_lip(p):
    """Thickness of the sealing lip, if there is enough room for it."""
    return 1.1 * p.nozzle


def _sealing_lip(p, thickness):
    """(thickness of the sealing lip, its height, how much of that is squeezed)"""
    least_foot = 2 * p.layer
    lip = _usual_lip(p)
    room = p.side - lip - MARGIN
    squeeze = min(p.nozzle, thickness / 4)
    rise = min(room, thickness + squeeze - least_foot)
    if rise < _supple(p):
        # A short lip is stiffer: make it thinner and bend it less.
        lip = p.nozzle
        room = p.side - lip - MARGIN
        share = max(0.0, min(1.0, min(room, thickness + squeeze - least_foot) / _supple(p)))
        squeeze = max(squeeze * share, min(squeeze, 0.2))
        rise = min(room, thickness + squeeze - least_foot)
    return lip, rise, squeeze


def _advise(p, thickness, rise, sealing, result):
    supple, least_foot = _supple(p), 2 * p.layer
    if not sealing:
        text = "The gasket is too thin or the wall too narrow for a sealing lip, so the gasket is a plain flat ring and seals less well."
        result.warnings.append(Note(SEAL, text))
    elif rise < supple - 1e-6:
        wall = supple + _usual_lip(p) + MARGIN
        height = max((supple + least_foot) / 1.25, supple + least_foot - p.nozzle)
        wanted = []
        if p.side < wall:
            wanted.append(f"a side wall of {round_up(wall):.2f} mm")
        if thickness < height:
            wanted.append(f"a gasket of {round_up(height):.2f} mm")
        text = f"{' and '.join(wanted or ['a thicker side wall'])} would give it full height."
        result.warnings.append(Note(SEAL, f"The gasket's sealing lip is short, so it is stiffer and seals with less reserve; {text}"))
