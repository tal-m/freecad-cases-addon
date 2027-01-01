# SPDX-License-Identifier: MIT
"""The battery tray and the board below it: what is the same however they stand in the case, and how ribs alone hold them.

Heights are from the floor of the case, or from the front wall if they stand upright in it."""

from dataclasses import dataclass, replace

from ..basics.notes import RAISED, Note
from ..basics.screws import LENGTHS
from ..basics.solids import cylinder, round_up, thin_wall
from .battery_layout import Layout
from .board_parts import BESIDE_HEAD, edge_notes, length_notes
from .boards import NUT_BELOW, THROUGH, Fixing

ABOVE = 0.3  # from the unit to what keeps it down in the lid
MUCH_PLAY = 1.0  # more than this is worth a note if nothing keeps it down
LEAD = 3.0  # length of the slope at the end of a ridge, for its height


@dataclass
class Levels:
    """Heights above the floor of the case."""

    tray: float  # its underside
    floor: float  # below the batteries
    walls: float  # top of the tray's walls


def prepare(drawing, p, result):
    """Put the layout of the batteries and the board's screws into the result.  Returns the parameters, with room for what is below the board."""
    p = replace(p, cells=p.cells.within(p.shell, side=thin_wall(p.shell.nozzle), bottom=p.floor, floor=p.floor))
    lay = Layout(p.cells, result.warnings)
    fixings = [Fixing(hole, p) for hole in drawing.holes]
    least = round_up(max((f.beneath + BESIDE_HEAD for f in fixings if f.beneath), default=0.0), 10)
    if not drawing.plan and p.below < least - 1e-6:  # an outline that is perpendicular to the board tells how much there is
        what = "screws and nuts" if p.route == NUT_BELOW else "screw heads"
        result.note_least("Board to bottom", p.below, least, f"for the {what} below the board")
        p = replace(p, below=least)
        fixings = [Fixing(hole, p) for hole in drawing.holes]
    result.cells, result.layout, result.fixings = p.cells, lay, fixings
    return p


def spacers(p, fixings):
    """Between the board and the tray, around the screws."""
    low = p.below + p.thickness
    column = lambda f, radius: cylinder(f.hole.x, f.hole.y, low, p.under, radius)
    return [column(f, f.outer).cut(column(f, f.inner)) for f in fixings]


# --------------------------------------------------------------------------
# Only ribs
# --------------------------------------------------------------------------


def squeezing(root, tip, low, high, face=0.0):
    """Profile of a ridge on a wall that presses on the tray's edge between these heights, and lets it in on a slope.

    face: where the wall's surface is, in the direction in which the ridge ends at `tip`"""
    above = high + LEAD * (tip - face)
    return [(root, low - tip + root), (tip, low), (tip, high), (face, above), (root, above)]


def lid_has_pads(p, result, top):
    """Whether pads in the lid have to keep the unit down, and can; with a note if nothing does.  top: of what they are above"""
    play = result.shell.total_height - top
    if p.shell.lidless:
        result.warnings.append("Without a lid, nothing but the ribs holds the board and batteries in the case.")
    elif p.shell.sideways and play > MUCH_PLAY:
        result.warnings.append(f"This kind of lid has nothing that keeps the board and batteries down, so they can lift by {play:.1f} mm.")
    return not p.shell.sideways and not p.shell.lidless and play >= ABOVE + 2 * p.shell.layer


# --------------------------------------------------------------------------
# Notes about what may not fit
# --------------------------------------------------------------------------


def advise(p, board, place, result):
    """Add the notes to the result."""
    notes = [
        _raised_note(p, place, result.raised),
        *length_notes(p, result.fixings),
        *edge_notes(p, board, result.fixings, result.room),
        _tab_note(p, result),
    ]
    result.warnings += [note for note in notes if note]


def _raised_note(p, place, raised):
    if raised <= 0:
        return None
    f = place.culprit
    text = f"The batteries are raised {raised:.1f} mm to make room for the {f.held} at {f.hole} below them."
    over = 0.0 if f.down or p.route == THROUGH else f.tip - f.top
    if over > 0.3:
        shorter = [v for v in LENGTHS if v < f.length and v - f.least - p.thickness > 0]
        if shorter:
            above = shorter[-1] - f.least - p.thickness
            text += f" Its screw ends {over:.1f} mm above it; with {above:.1f} mm from board to tray, {shorter[-1]} mm screws would do."
    return Note(RAISED, text)


def _tab_note(p, result):
    below = p.cells.tab_length - result.layout.seat - (result.levels.floor - result.levels.tray)
    if p.cells.tab_length > 0 and below + 1.0 > p.above:
        return f"The solder tabs reach {below:.1f} mm below the tray and may touch the board."
    return None
