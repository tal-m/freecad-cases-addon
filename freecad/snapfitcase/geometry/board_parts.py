# SPDX-License-Identifier: MIT
"""What a board case consists of in every layout: base and lid, posts for the board, what to look at, and notes."""

from collections import Counter
from dataclasses import replace

import Part

from . import clips, latches, screw_posts
from .boards import NUT_BELOW, POSTS, THROUGH
from .screws import LENGTHS, bridged_hole, counted
from .solids import UP, cylinder, round_up, shifted, solid_on


def with_lid(shell, split, room):
    """The parameters of base and lid for this height of the base's rim, and at least this much room under the lid."""
    shell = replace(shell, split_height=split)
    parting = shell.parting
    total = max(room, parting + 6 * shell.nozzle + shell.clearance - shell.top + 0.1, parting + 0.5)
    if shell.hooks and not shell.spring:  # hung lower than the lid's edge if that is far up
        total, drop = latches.hang_beside(shell, total)
        shell = replace(shell, latch_drop=drop)
    elif shell.clips:
        total = max(total, parting + 2 * shell.nozzle - clips.Sizes(shell, shell.tab_width).bottom - shell.top + 0.01)
    elif shell.screws:
        total = max(total, parting + screw_posts.head(shell).lid - shell.top)
    return replace(shell, total_height=total)


def add_shell(made, result):
    """Take over the outline case; returns its hardware."""
    for name, value in vars(made).items():
        if name not in ("warnings", "hardware"):
            setattr(result, name, value)
    result.warnings += made.warnings
    return made.hardware


# --------------------------------------------------------------------------
# Posts
# --------------------------------------------------------------------------


def post(p, f):
    """Starts inside the bottom, so that it merges with it."""
    return cylinder(f.hole.x, f.hole.y, p.shell.bed / 2, p.below, f.post)


def post_holes(p, f, inside):
    """For an insert in the top of the post, or for a nut or screw head from below."""
    x, y, top, low = f.hole.x, f.hole.y, p.below + 1, p.shell.bed - 1
    if p.route == POSTS and not p.nuts:
        under_insert = p.below - f.insert_length
        return [
            cylinder(x, y, under_insert - 0.5, top, f.insert_hole / 2),
            cylinder(x, y, max(f.blind, min(f.tip_at, under_insert) - 0.5), top, f.bore),
        ]
    if p.route == POSTS:
        seat, pocket = f.nut_at, f.hexagon(f.nut_pocket, low, f.nut_at, inside)
    else:
        seat, pocket = f.head_at, cylinder(x, y, low, f.head_at, f.head / 2 + 0.2)
    return bridged_hole(pocket, x, y, seat, top, f.bore, p.shell.layer)


# --------------------------------------------------------------------------
# Screws, and what to look at
# --------------------------------------------------------------------------


def contents(p, outline, batteries, screws, result):
    """The board, nuts below it, screws, batteries and contacts, in place.  batteries: in their own frame."""
    board = shifted(solid_on(outline, UP * p.thickness), 0, 0, p.below)
    board = board.cut([cylinder(f.hole.x, f.hole.y, p.below - 1, p.below + p.thickness + 1, f.hole.diameter / 2) for f in result.fixings])
    nuts = []
    if p.route == NUT_BELOW:
        for f in result.fixings:
            low = p.below - f.nut
            nuts.append(f.hexagon(f.nut_radius, low, p.below, result.inside).cut(cylinder(f.hole.x, f.hole.y, low, p.below, f.d / 2)))
    held = batteries.copy()
    held.Placement = result.turn * held.Placement
    return Part.makeCompound([board, *nuts, *(screw.drawn() for screw in screws), held])


def hardware(screws, for_latches, for_battery_lid=""):
    counts = Counter(("screw", f"M{f.d:g} x {f.length:g} mm") for f in screws) + Counter(f.part for f in screws)
    items = [counted(count, *item) for item, count in counts.items()]
    if for_latches:
        items.append(f"for the lid {for_latches}")
    if for_battery_lid:
        items.append(f"for the battery lid {for_battery_lid}")
    return ", ".join(items)


# --------------------------------------------------------------------------
# Notes about what may not fit
# --------------------------------------------------------------------------


def length_notes(p, fixings):
    """About the first screw of each kind of problem."""
    loose = next((f for f in fixings if f.loose), None)
    if loose:
        yield f"The head of an M{loose.d:g} screw may slip through the hole at {loose.hole}; use washers or larger screws."
    short = next((f for f in fixings if f.length < f.shortest - 1e-6), None)
    if short:
        yield f"The {short.length:g} mm screws are too short; at least {round_up(short.shortest):.1f} mm is needed at {short.hole}."
    to, raised = ("bottom", p.below) if p.beside else ("tray", p.above)
    for f in fixings:
        longer = [v for v in LENGTHS if v > f.longest]
        if f.odd and longer:
            yield (
                f"There are no common screws of {f.shortest:.1f} to {f.longest:.1f} mm; with "
                f"{round_up(raised + longer[0] - f.longest):.1f} mm from board to {to}, {longer[0]} mm ones would do."
            )
            break


def beneath_note(p, fixings):
    tallest = max(f.beneath for f in fixings)
    if not tallest or p.below >= tallest + 0.3 - 1e-6:
        return None
    what = f"screws and nuts stick out {tallest:.3g} mm below the board" if p.route == NUT_BELOW else f"screw heads are {tallest:.3g} mm high"
    return f"The {what}, too much for the {p.below:g} mm between the board and the bottom."


def edge_notes(p, outline, fixings, inside):
    """inside: Rect of the room for the board."""
    if p.shell.gasket > 0 and (p.route == THROUGH or p.route == POSTS and p.nuts):
        yield "The screw holes in the bottom are not sealed."
    for f in fixings:
        if Part.Vertex(f.hole.x, f.hole.y, 0).distToShape(outline)[0] < max(f.head / 2, f.outer) - 1e-6:
            yield f"The screw head or spacer at {f.hole} reaches beyond the board's outline."
            break
    r = inside
    for f in fixings:
        near = min(f.hole.x - r.x0, r.x1 - f.hole.x, f.hole.y - r.y0, r.y1 - f.hole.y) - p.shell.clearance
        if near < f.across + (0.0 if f.down else p.shell.nozzle):
            trouble = "the screw head does not fit beside it" if f.down else f"the {f.held} has little plastic around it"
            yield f"The mounting hole at {f.hole} is so close to the wall that {trouble}."
            break
