# SPDX-License-Identifier: MIT
"""Pure geometry: numbers and outlines in, solids out.  Nothing here knows about documents.

It is in groups, each of which only uses those before it:

basics: what every solid is made with
- solids: prisms, blocks, checks and other small helpers; mesh: triangles, to measure a shape without cutting it
- screws: sizes of screws, nuts and inserts, and the holes for them
- snaps: teeth that click into each other, and how far plastic may bend
- outline: offsets of an outline; places: spots along it that are flat enough
- edges: fillets and chamfers around the bottom and top of a finished case; rounding: of single parts
- notes: the kinds of warnings that can be turned off

closures: a base and lid around an outline or a rectangle
- kinds: the names of the closures and of their styles, as the user chooses them
- shell: the parameters and results that all of them have in common
- enclosure: puts them together, from outline_rim (with a lid that lifts or turns) or outline_covers (with one that
  slides off, a cover over the base, or none; slide_off finds the side)
- rim_lip, rim_slots, rim_snaps and gasket: what is at the rim
- hinges, clips, latches, draw_latch, springs, skirt_snaps, lid_screws: one kind of feature each;
  pivots: the screws that hinges and latches turn on; screw_posts: where those of a lid go

contents: the case itself, by what is in it
- sketch_case: around an outline, a circuit board, both, or a battery_case if there is neither
- batteries (sizes and parameters), battery_layout (where everything is), battery_inside (rails, dividers and wires)
- boards (parameters and screws), board_shape (the hollow), board_parts (posts, hardware and notes),
  board_faces (planes and lines to measure from), heights (of the split and the lid)
- the batteries are in a tray (tray_place, tray_shape, tray_plate, tray, and unit: what it shares with the board below),
  which can also stand (upright), or beside the board (board_beside), or there are none (without_batteries)

on_walls: what is on the walls of a finished case
- walls: the wall itself, and what can stand on it with a slope below
- cutouts: what a sketch on a wall becomes. A site is the wall with what is added and cut there; styles (with grill, and plug: a soft
  one around a slot), posts (also with a bracket), wires (loops and strain relief) and antenna add to it; holders: the shapes for some of them
- antenna_jig: a rod outside to wind an antenna on; antenna_snap: one that clicks in from inside; antenna_tuning: the formulas for its wire
- component: snaps or a bracket for a component of any shape, from its profile

cover: rain_cover, which slides over any shape, from the hull around that

Conventions: a case is printed and described floor down, with Z from the base to the lid, and all
sizes are in mm.  Profiles along a wall are lists of (out, z): `out` is the distance outward from
the wall's outer side.
"""
