# SPDX-License-Identifier: MIT
"""Upright screws that hold a lid on its base."""

from dataclasses import dataclass

import Part

from .screws import (
    BEYOND, GRIP, SHELF, around_insert, bridged_hole, clearance_radius, corner_radius, counted, flat_head, hexagon, nut_from_side, nut_size, nut_slot,
    socket_head,
)
from .solids import V, TooLow, cylinder, need, need_positive, round_down, round_up


@dataclass
class Head:
    """How a screw sits in the lid."""

    diameter: float
    radius: float  # of the plastic around it and what it holds on to
    recess: float  # from the top of the lid to the screw head's lower side
    lid: float  # thickness of lid it needs


def head(p):
    """The Head for these parameters."""
    need(1.5 <= p.screw <= 6, "Screw diameter must be between 1.5 and 6 mm.")
    wall = 2 * p.nozzle
    if p.socket_head:
        diameter, height = socket_head(p.screw)
        recess = height + 0.3
        lid = recess + max(1.6, 4 * p.layer)
    else:
        diameter = flat_head(p.screw)
        recess = 0.2
        lid = recess + (diameter - p.screw) / 2 + 1.0
    if p.nuts:
        grip = _nut_corner(p) + wall
    else:
        need(p.insert_hole > p.screw, "The insert hole must be wider than the screw.")
        need_positive(Insert_length=p.insert_length)
        grip = around_insert(p.insert_hole, p.nozzle)
    return Head(diameter, max(grip, diameter / 2 + 0.2 + wall), recess, lid)


def end_radius(p, head):
    """Half the thickness of an end wall with a screw in it: a nut from below lies flat along the wall."""
    grip = nut_size(p.screw)[0] / 2 + p.nut_clearance + 2 * p.nozzle if p.nuts else head.radius
    return max(grip, head.diameter / 2 + 0.2 + 2 * p.nozzle)


def _nut_corner(p):
    return corner_radius(nut_size(p.screw)[0] + 2 * p.nut_clearance)


def _tip(p, head, top):
    return top - head.recess - p.lid_screw_length


def _nut_seat(p, tip):
    """What is above the nuts; the screws end half a millimetre beyond them."""
    return tip + nut_size(p.screw)[1] + 0.5


def _below_insert(p, parting):
    return parting - p.insert_length - BEYOND


def post_low(p, head, parting, top):
    """A post in the base needs nothing below this, if nuts go in from the side."""
    return (_nut_seat(p, _tip(p, head, top)) - nut_slot(p.screw) if p.nuts else _below_insert(p, parting)) - SHELF


def cuts(p, head, centres, parting, top, result, sides=None, nut_turn=0.0):
    """(cuts in the base, cuts in the lid) for screws at these places.

    sides: the direction, in degrees, from which each nut goes in; from below if not given, and
    then nut_turn is the direction, in radians, of a corner of the nuts"""
    tip = _tip(p, head, top)
    in_base = _nut_cuts(p, head, tip, parting, nut_turn) if p.nuts else _insert_cuts(p, tip, parting, result)
    base = [cut for (x, y), side in zip(centres, sides or [None] * len(centres)) for cut in in_base(x, y, side)]
    lid = [cut for x, y in centres for cut in _head_cuts(p, head, x, y, parting, top)]
    count, size = len(centres), f"M{p.screw:g} x "
    kind = "socket head" if p.socket_head else "countersunk (Phillips)"
    fastener = counted(count, "nut") if p.nuts else counted(count, "heat-set insert", size + f"{p.insert_length:g} mm")
    hinge = f", for the hinge {result.hardware}" if result.hardware else ""
    result.hardware = f"{counted(count, 'screw', size + f'{p.lid_screw_length:g} mm')}, {kind}, and {fastener}{hinge}"
    return base, lid


def _need_tip(p, tip, lowest):
    longest = p.lid_screw_length + tip - lowest
    if tip < lowest - 1e-6:
        text = f"The screws can be at most {round_down(longest):.1f} mm long for this case."
        # Far too long ones are rather a mistake than a reason for a higher case.
        need(longest > p.lid_screw_length / 2, text)
        raise TooLow(text, f"screws of {p.lid_screw_length:g} mm", split=lowest - tip, total=lowest - tip)


def _lowest(p):
    """How deep holes from above may go."""
    return -p.bottom + max(0.8, 2 * p.layer)


def _nut_cuts(p, head, tip, parting, turn):
    """The nuts go into pockets that are open below, or into slots."""
    bed, radius = -p.bottom, clearance_radius(p.screw, p.clearance)
    seat = _nut_seat(p, tip)
    _need_tip(p, tip + 0.5, bed)
    shortest = p.lid_screw_length + seat + 2.0 - parting
    need(seat + 2.0 <= parting + 1e-6, f"The screws must be at least {round_up(shortest, 10):.1f} mm long to reach the nuts.")

    def at(x, y, side):
        if side is not None:
            _need_tip(p, tip - 0.5, _lowest(p))
            blind = cylinder(x, y, tip - 0.5, seat, radius)
            return [blind, *nut_from_side(x, y, side, p.screw, p.nut_clearance, seat, parting + 1, radius, p.layer, head.radius + 1)]
        return bridged_hole(hexagon(x, y, _nut_corner(p), bed - 1, seat, turn), x, y, seat, parting + 1, radius, p.layer)

    return at


def _insert_cuts(p, tip, parting, result):
    """The inserts go in from the base's rim, a millimetre deep."""
    lowest = _lowest(p)
    _need_tip(p, tip - 0.5, lowest)
    under_insert = _below_insert(p, parting)
    need(under_insert >= lowest - 1e-6, "The inserts are too long for this case.")
    grip = parting - tip
    need(grip > 0.5, f"The screws must be at least {round_up(p.lid_screw_length - grip + 1.0, 10):.1f} mm long to reach the inserts.")
    if grip < GRIP * p.insert_length:
        result.warnings.append(f"The screws reach only {grip:.1f} mm into the {p.insert_length:g} mm inserts; use longer ones.")

    def at(x, y, _side):
        return [
            cylinder(x, y, under_insert, parting + 1, p.insert_hole / 2),
            cylinder(x, y, min(tip - 0.5, under_insert), parting, clearance_radius(p.screw, p.clearance)),
        ]

    return at


def _head_cuts(p, head, x, y, parting, top):
    radius = clearance_radius(p.screw, p.clearance)
    if p.socket_head:
        seat = top - head.recess
        pocket = cylinder(x, y, seat, top + 1, head.diameter / 2 + 0.2)
        return bridged_hole(pocket, x, y, seat, parting - 1, radius, -p.layer)
    wide = head.diameter / 2 + 0.1
    cone = top - head.recess - (wide - radius)
    return [
        cylinder(x, y, top - head.recess, top + 1, wide),
        Part.makeCone(radius, wide, wide - radius, V(x, y, cone)),
        cylinder(x, y, parting - 1, top + 1, radius),
    ]
