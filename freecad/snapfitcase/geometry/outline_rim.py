# SPDX-License-Identifier: MIT
"""Cases around an outline with a hinged lid like that of a battery case.

What holds the lid, or the hinge, is inside thicker walls: the outside is that of the outline, stretched
at the front or back.  Or snaps or screws are opposite the hinge.
"""

from dataclasses import replace

import FreeCAD as App

from . import battery_rim, gasket, rim_lip
from .batteries import HINGE_IN, HINGE_LATCH, HINGE_OUT, HINGE_SCREW, HINGE_SPRING, BatteryParams
from .battery_case import turn_back
from .battery_closures import Box
from .battery_plan import BESIDE, Levels, Plan, pocket_depth, raised_wall
from .hinges import Tongue, straight_sides
from .outline import Sampled, profile, stretching_line
from .shell import Result, check_printing, note_rounding
from .solids import UP, V, finished, need, need_total, placeholder, x_prism


def as_batteries(p, closure=None):
    """The same parameters for the code of the battery case."""
    kinds = {HINGE_IN: p.inside_snap, HINGE_SPRING: p.inside_spring, HINGE_OUT: p.outside_snap, HINGE_SCREW: p.hinge_screws, HINGE_LATCH: True}
    return BatteryParams(
        diameter=0.0, length=0.0, closure=closure or next(kind for kind, on in kinds.items() if on), slots=p.slots_inside, pins=p.pins,
        curved_tabs=p.curved_tabs, open_slots=p.open_slots,
        side=p.side, corner=p.corner, bottom=p.bottom, floor=p.bottom, top=p.top, gasket=p.gasket, nozzle=p.nozzle, layer=p.layer, clearance=p.clearance,
        engagement=p.engagement, tab_width=p.tab_width, tab_spacing=p.tab_spacing, screw=p.screw, screw_length=p.lid_screw_length,
        socket_head=p.socket_head, nuts=p.nuts, insert_hole=p.insert_hole, insert_length=p.insert_length, nut_clearance=p.nut_clearance,
    )


def rooms(p):
    """How much the walls are thicker at the (front, back) for what is inside them."""
    cells = as_batteries(p)
    front = pocket_depth(cells)
    if front:  # behind it is a wall, on which a gasket may lie
        front += p.side if p.inside_spring and p.gasket > 0 else 2 * p.nozzle
    return front, sum(raised_wall(cells)) - p.side if p.slots_inside else 0.0


def _to_back(angle):
    """Into a frame with this direction at the back."""
    return App.Placement(V(), App.Rotation(UP, 90 - angle))


def least_front(p):
    """Length of the straight wall that is needed opposite the hinge."""
    if p.outside_snap and not p.slots_inside:
        return 8.0
    return 2 * BESIDE + 8 if p.inside_snap or p.inside_spring or p.outside_snap else 0.0


def sides(outline, p):
    """Directions, in degrees, of the sides that can have the hinge; the longest first."""
    face = outline.at(p.side)
    front, back = rooms(p)
    found = []
    for angle in straight_sides(face, Sampled(face), min(p.tab_width, 8.0)):
        seen = outline.turned(_to_back(angle))
        flat, points = seen.flat(back=False) or (0, 0), profile(seen.face)
        stretches = all(by <= 0 or stretching_line(points, sign) is not None for by, sign in ((front, -1), (back, 1)))
        if flat[1] - flat[0] >= least_front(p) - 1e-6 and stretches:
            found.append(angle)
    return found


def build(outline, p):
    """The Result for the Outline of the hollow."""
    result = Result(shell=p)
    check_printing(p)
    note_rounding(outline, result)
    if p.slots_inside:
        need_total(p.parting + Tongue(p).crest - p.roof, p.total_height, "slots at this split height")
    angle = p.hinge_angle
    if angle is None:
        usable = sides(outline, p)
        least = least_front(p)
        opposite = f", with a straight wall of at least {least:.0f} mm opposite" if least else ""
        need(usable, f"This closure needs a straight side for the hinge{opposite}; this outline has none.")
        angle = usable[p.hinge_side % len(usable)]
    to = _to_back(angle)
    hollow = outline.turned(to)
    front, _back = rooms(p)
    main = hollow.stretched(front=front)  # the raised wall behind the lid is added later
    cells, bounds = as_batteries(p), main.bounds
    level = Levels(p.split_height, p.parting, p.total_height, p.roof, p.latch_drop)
    box = Box(
        p=cells, shared=replace(p, hinge_angle=90.0), lay=None, levels=level, plan=Plan(bounds, (p.side,) * 4), inner=hollow.bounds, head=None,
        cavity=hollow.prism(0, 0, level.top + 1), dome=hollow.prism(0, level.parting - 1, level.ceiling), result=result,
        hollow=hollow, outline=main, front=main.flat(back=False) or (), back=main.flat(back=True) or (),
    )
    result.base, result.lid = battery_rim.build(box)
    if p.outside_snap and p.slots and not rim_lip.size(p)[0]:
        result.lid = result.lid.fuse(_stops(box))
    ring = hollow if p.inside_spring or p.hinge_screws else main
    gasket.build(ring, box.shared, result)
    result.skin = main.stretched(back=rooms(p)[1]) if result.skin is None or p.slots_inside else result.skin
    finish(result, to)
    return result


def _stops(box):
    """Two small ribs on the lid, inside the front wall, that keep it from being pulled forward off its slots.

    With a lip on the base there is no need for them."""
    p, front, parting = box.shared, box.plan.shell.y0, box.levels.parting
    motion = box.result.lid_motion.Base
    deep, thick = p.gasket + 3 * p.nozzle, 3 * p.nozzle
    # The front of the lid swings out a little as it rises, so they lean back.
    lean = min(0.5, (motion.z - parting + deep / 2) / (motion.y - front))
    y = front + p.clearance
    ribs = [
        (front - 0.3, 0), (y, 0), (y + lean * deep, -deep), (y + lean * deep + thick, -deep), (y + lean * deep + thick, 0),
        (front - 0.3, y + lean * deep + thick - front + 0.3),
    ]
    a, b = box.front
    wide = min(battery_rim.STOP, (b - a) / 4)
    return [x_prism([(y, parting + z) for y, z in ribs], x, x + wide) for x in (a + 0.5, b - 0.5 - wide)]


def finish(result, to):
    """Check the parts, and turn everything back."""
    result.base, result.lid = finished(result.base, "base"), finished(result.lid, "lid")
    if result.clip is None:
        result.clip, result.clip_placements = placeholder(), [App.Placement()]
    back = to.inverse()
    turn_back(result, back)
    result.hooks, result.tabs = ([replace(t, placement=back * t.placement) for t in tabs] for tabs in (result.hooks, result.tabs))
    result.skin = result.skin.turned(back)
