# SPDX-License-Identifier: MIT
"""Pure geometry: numbers and outlines in, solids out.  Nothing here knows about documents.

The shared parts, from the bottom up:

- solids: prisms, blocks, checks and other small helpers
- screws: sizes of screws, nuts and inserts, and the holes for them
- snaps: teeth that click into each other, and how far plastic may bend
- shell: the parameters and results that all cases have in common
- outline: offsets of an outline, and places along it that are flat enough
- pivots: screws that hinges and latches turn on; lid_screws: those that hold a lid
- rim_lip: what is on the rim instead of a gasket
- edges: fillets and chamfers around the bottom and top of a finished case
- gasket, hinges, clips, latches, springs, screw_posts: one kind of feature each

What is built from them:

- enclosure: a base and lid around an outline or a rectangle; from outline_rim (with a lid that lifts or turns;
  rim_snaps and rim_slots are what it has inside the wall) and outline_covers (with one that slides off, a
  cover over the base, or none; slide_off finds the side)
- battery_case: an enclosure around batteries on its bottom; from batteries (sizes and parameters),
  battery_layout (where everything is) and battery_inside (rails, dividers and wires)
- sketch_case: a case around an outline, a circuit board, or both, or a battery_case if there is neither; from
  boards (parameters and screws), board_shape (the hollow), board_parts (posts, hardware and notes) and
  board_faces (planes and lines to measure from).  The batteries are in a tray (tray_place, tray_shape, tray),
  or beside the board (board_beside), or there are none (without_batteries)
- rain_cover: a cover that slides over any shape, from hull (the shell around it)
- cutouts: openings in the walls of any of these, and posts; from holders (brackets, loops for wires,
  strain relief), plug (a soft one in a notch, for long slots) and antenna (a rod outside to wind one on; antenna_snap: one that clicks in from inside; coils has the formulas)
- component: snaps or a bracket on a wall for a component of any shape; from profile (what that looks like from its sides).
  walls has what this and cutouts share: the wall itself, and posts and snaps with a slope below them

Conventions: a case is printed and described floor down, with Z from the base to the lid, and all
sizes are in mm.  Profiles along a wall are lists of (out, z): `out` is the distance outward from
the wall's outer side.
"""
