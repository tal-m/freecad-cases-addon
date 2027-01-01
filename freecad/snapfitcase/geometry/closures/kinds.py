# SPDX-License-Identifier: MIT
"""The ways a case can close, as the user chooses them.  The first of each list is the default."""

SNAP, CLIPS, LATCHES, SPRINGS, SCREWS = "Snap tabs", "Separate clips", "Hinge and latches", "Hinge and spring catch", "Screws"
IN_WALLS = INSIDE_SNAP, INSIDE_SPRING = "Hinge and inside snap", "Hinge and inside spring catch"  # which are thicker for them
OUTSIDE_SNAP, HINGE_SCREWS = "Hinge and outside snap", "Hinge and screws"
SLIDING = SLIDE_SNAP, SLIDE_SCREW = "Sliding lid, snap", "Sliding lid, screw"
COVER = "Cover over the box"
LIDLESS = OPEN, CURVED = "No lid", "No lid, curved sides"
CLOSURES = [LATCHES, SNAP, CLIPS, SPRINGS, *IN_WALLS, OUTSIDE_SNAP, HINGE_SCREWS, *SLIDING, COVER, SCREWS, *LIDLESS]
UNSPLIT = (COVER, *LIDLESS, *SLIDING)  # the base is as high as the inside
HINGED = (LATCHES, SPRINGS, *IN_WALLS, OUTSIDE_SNAP, HINGE_SCREWS)
SCREWED = (SCREWS, HINGE_SCREWS, SLIDE_SCREW)
UNTABBED = (SCREWS, *LIDLESS, *SLIDING)  # those without tabs, clips or hooks along the walls
PLACED = (SCREWS, HINGE_SCREWS)  # those whose screws have a choice of places

SLOTS, HOOKS, PINS, SLOTS_INSIDE = HINGE_STYLES = ["Slots", "Hooks", "Screws", "Slots inside"]
FLAT, PULL_LIP, DRAW = LATCH_STYLES = ["Flat", "Pull lip", "Draw latch"]
BOTTOM, SIDE = BARE_SIDES = ["Bottom", "Side"]  # of a box with a cover over it
SCREWS_OUTSIDE, SCREWS_IN_WALL, SCREWS_INSIDE = SCREW_PLACES = ["Outside", "Through the wall", "Inside"]
