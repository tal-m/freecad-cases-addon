# SPDX-License-Identifier: MIT
"""A case for batteries that lie side by side, with contacts at both ends."""

import math
from dataclasses import replace

import FreeCAD as App

from . import battery_closures, battery_inside, battery_rim, edges, gasket, lid_screws
from .batteries import CLOSURES, COVER, EDGES, HINGE_LATCH, HINGE_SPRING, SCREWED, SCREWS, SLIDING, BatteryResult
from .battery_layout import Layout
from .battery_plan import DRAWER_GRIP, choose, grip, levels, plans, shared, sleeve
from .screws import counted
from .shell import fitted, note_rounding
from .solids import FAR, UP, V, block, finished, need, placeholder, turned, without


PARALLEL = "Batteries in parallel must be the same type and equally charged, or one can overheat the other."


def build(p):
    """Build all parts.  A case that is too low for its closure becomes higher."""
    result, low = fitted(_build, p, lambda q, split, total: replace(q, height_total=max(q.height_total, _height(q)) + split + total))
    if low and p.height_total > 0:
        result.warnings.append(f"The case height cannot be {p.height_total:g} mm; {result.size[2]:.1f} mm is the least for {low.reason}.")
    ears = [replace(t, placement=result.turn * t.placement) for t in (*result.tabs, *result.hooks)] if p.hinged else ()
    edges.trim(result, p, ears=ears, sliding=p.closure in SLIDING, drawer=p.drawer, lid_side=sleeve(p) if p.closure == COVER else None)
    return result


def _height(p):
    """The least one without looking at the closure's parts."""
    p = replace(p, floor=p.bottom)
    return _raised(p, Layout(p, []), lid_screws.head(p) if p.closure in SCREWED else None)[2]


def _build(p):
    result = BatteryResult()
    need(p.closure in CLOSURES, "Unknown closure.")
    p = replace(p, floor=p.bottom)
    lay = result.layout = Layout(p, result.warnings)
    if not p.sealable:
        if p.gasket > 0 and (p.closure in SLIDING or p.drawer):
            result.warnings.append("A sliding lid or drawer would drag the gasket along, so there is none.")
        p = replace(p, gasket=0.0)
    head = lid_screws.head(p) if p.closure in SCREWED else None
    p, lev, least_height = _raised(p, lay, head)
    result.rim = lev.split

    # The closures have the hinge, or the front of a drawer, at the back.
    angle = EDGES[p.edge] if p.hinged else EDGES[p.bare] if p.drawer else 90
    to = App.Placement(V(), App.Rotation(UP, 90 - angle))
    sideways = angle in (0, 180)
    along = lambda pair: pair[::-1] if sideways else pair  # between (length, width) and the closure's (x, y)
    inner = lay.inside.turned(to)
    plan, full, least = choose(plans(p, lay, inner, head, not sideways), *along((p.length_total, p.width_total)), smallest=p.closure == SCREWS)
    result.size = (*along((full.wide, full.high)), lev.top + p.bottom + lev.under)
    _note_size(p, (*along((least.wide, least.high)), least_height), result)

    box = battery_closures.Box(
        p=p, shared=shared(p, lev.split, lev.ceiling, lev.drop), lay=lay, levels=lev, plan=plan, inner=inner, head=head,
        cavity=block(inner.x0, inner.x1, inner.y0, inner.y1, 0, lev.top + 1), dome=_dome(p, lay, lev, to), result=result,
    )
    note_rounding(box.outline, result)
    base, lid = battery_closures.build(box)
    if p.drawer and p.tabs_below:
        lid = lid.cut([turned(slot, to) for slot in battery_closures.drawer_tab_slots(box)])
        result.warnings.append(f"The solder tabs come out of the covered bottom, so the cover has slots for them, open at the {p.bare.lower()}.")
    solid, marks = battery_inside.build(p, lay, lev.split)
    base = without(base.fuse(turned(solid, to)), [turned(mark, to) for mark in marks])
    if lay.channels and p.wire_hole > 0:
        base, lid = _let_wires_out(box, base, lid, full, to, sideways)
    result.base, result.lid = base, lid
    gasket.build(battery_rim.gasket_ring(p, plan, inner).outline(p.rounding), box.shared, result)
    result.base, result.lid = finished(result.base, "base"), finished(result.lid, "lid")
    if result.clip is None:
        result.clip, result.clip_placements = placeholder(), [App.Placement()]

    result.turn = to.inverse()
    turn_back(result, result.turn)
    result.contents = battery_inside.contents(p, lay)
    result.contacts = contacts(p, lay)
    if p.parallel and p.count > 1:
        result.warnings.append(PARALLEL)
    return result


def _raised(p, lay, head):
    """(p, its Levels, the least height) for a case as high as wanted.

    Extra height goes below the batteries, where it also makes room for screws and latches."""
    lev = levels(p, lay, head)
    least = lev.top + p.floor + lev.under
    for _ in range(12):  # the levels may depend on the bottom
        bottom = max(p.floor, p.height_total - lev.top - lev.under)
        if abs(bottom - p.bottom) < 1e-7:
            break
        p = replace(p, bottom=bottom)
        lev = levels(p, lay, head)
    return p, lev, least


def _note_size(p, least, result):
    for name, wanted, limit in zip(("length", "width", "height"), (p.length_total, p.width_total, p.height_total), least):
        if 0 < wanted < limit - 0.005:
            result.warnings.append(f"The case {name} cannot be {wanted:g} mm; {limit:.1f} mm is the least with these parameters.")


def _dome(p, lay, lev, to):
    """The hollow in the lid, only above the batteries: over the contacts it is solid, to keep them down."""
    if lev.ceiling <= lev.parting + 0.05:
        return None
    radius, up = p.diameter / 2, max(0.0, lev.parting - lay.axis)
    reach = min(radius, math.sqrt(max(0.0, radius**2 - up**2)) + 0.6)
    ends = [x for i in range(p.count) for x in lay.ends(i, p)]
    dome = block(
        max(-lay.rail, min(ends) - 0.5), min(lay.rail, max(ends) + 0.5),
        max(lay.y0, lay.ys[0] - reach), min(lay.y1, lay.ys[-1] + reach), lev.parting - 1, lev.ceiling,
    )
    return turned(dome, to)


def _let_wires_out(box, base, lid, full, to, sideways):
    """(base, lid) with a hole for the wires.  full: Rect of the whole case; to: from the batteries' frame."""
    p, lay, inner = box.p, box.lay, box.inner
    at_hinge = p.hinged and sideways  # the wires leave at the end with the hinge
    z = battery_inside.exit_height(p, box.levels.split, at_hinge and not p.slots)
    y = 0.0
    if not sideways and (p.drawer or box.plan.beside and p.closure in (HINGE_LATCH, HINGE_SPRING)):
        y = to.inverse().multVec(V(0, inner.y1 - p.wire_hole / 2 - 0.4)).y
    whole = full.turned(to.inverse())
    thick = lay.x0 - whole.x0 if lay.out < 0 else whole.x1 - lay.x1
    if p.closure == COVER and not (p.drawer and sideways):
        # The wires come out of the left end; let the cover pass them.
        thick -= p.clearance + sleeve(p) + (DRAWER_GRIP if p.drawer else grip(p, p.floor))
        radius = p.wire_hole / 2 + 0.5
        y0, y1, low = -radius, radius, -p.bottom - 1
        if p.drawer:
            y0, y1, low = (y - radius, FAR, z - radius) if y > 0 else (-FAR, y + radius, z - radius)
        lid = lid.cut(turned(block(whole.x0 - 1, lay.x0 - thick, y0, y1, low, z + 1.5 * radius), to))
        box.result.warnings.append(f"The wires come out of the covered left end, so the cover has a slot for them, open at the {p.bare.lower()}.")
    return base.cut([turned(cut, to) for cut in battery_inside.wire_exit(p, lay, y, z, thick)]), lid


def turn_back(result, turn):
    """Out of the frame of the closure, which has the hinge at the back."""
    result.base, result.lid, result.gasket = (turned(shape, turn) for shape in (result.base, result.lid, result.gasket))
    if not turn.isIdentity():
        result.clip_placements = [turn * placement for placement in result.clip_placements]
        result.lid_motion = turn * result.lid_motion


def contacts(p, lay):
    """What to buy."""
    if p.parallel:
        return f"{p.count} spring and {p.count} dimple contacts"
    doubles = sum(len(plate.cells) == 2 for plate in lay.plates)
    return "1 spring and 1 dimple contact" + (f", {counted(doubles, 'double contact')}" if doubles else "")
