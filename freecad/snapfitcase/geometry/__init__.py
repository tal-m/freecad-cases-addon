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

- outline_case: a base and lid around an outline; outline_rim: the same with a hinged lid like that of a
  battery case; outline_covers: with one that slides off, a cover over the base, or none
- battery_case: from batteries (sizes and parameters), battery_layout (where everything is),
  battery_inside (rails, dividers and wires), battery_plan (heights and footprint for each kind of
  closure), and battery_closures and battery_rim (base and lid)
- board_case: from boards (parameters and screws), tray_place (where the tray goes), tray,
  board_faces (planes and lines to measure from), board_rim (base and lid: those of an outline case),
  and a battery case without lid
- rain_cover: a cover that slides over any shape, from hull (the shell around it)
- cutouts: openings in the walls of any of these, and posts; from holders (brackets, loops for wires,
  strain relief)

Conventions: a case is printed and described floor down, with Z from the base to the lid, and all
sizes are in mm.  Profiles along a wall are lists of (out, z): `out` is the distance outward from
the wall's outer side.
"""
