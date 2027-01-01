# Case Workbench: specification

What the add-on has to do, the rules that its shapes follow, and how the code is divided. The [README](../README.md) is the manual: it
explains each button and parameter to a user. This document is for reviewers and for those who change the code. Where both describe
something, the README has the details of use and this one the requirement.

1. [Purpose and scope](#1-purpose-and-scope)
2. [Terms](#2-terms)
3. [Principles](#3-principles)
4. [Rules for printable shapes](#4-rules-for-printable-shapes)
5. [Cases](#5-cases)
6. [Closures](#6-closures)
7. [Features on walls](#7-features-on-walls)
8. [Rain covers](#8-rain-covers)
9. [Export for printing](#9-export-for-printing)
10. [Documents](#10-documents)
11. [Architecture of the code](#11-architecture-of-the-code)
12. [Errors and warnings](#12-errors-and-warnings)
13. [Verification](#13-verification)
14. [Known limits](#14-known-limits)

## 1. Purpose and scope

A FreeCAD workbench that makes parametric cases to print at home, for circuit boards, batteries, or anything with a flat outline.

| Requirement | |
|---|---|
| R1 | Cases can be opened and closed many times by hand |
| R2 | All parts print on an FDM printer without supports: hard ones in PETG, gaskets, seals and plugs in TPU |
| R3 | With a gasket, a case keeps out splashes. It is not made for immersion |
| R4 | Shapes follow their sketches and parameters by themselves, and any parameter can be a formula |
| R5 | The user can go on working on the parts, and what they add stays in place when parameters change |
| R6 | Nozzle, layer height and fit are parameters. 0.4 mm nozzles with 0.2 mm layers and 0.6 mm nozzles with 0.3 mm layers are tested |
| R7 | Only common hardware: M2 to M5 screws, nuts and heat-set inserts. The smallest that works is the default |

It needs FreeCAD 26.3 and nothing else. There are no older files in use, so there is no code to convert them.

## 2. Terms

| Term | Meaning |
|---|---|
| Base, lid | The two halves. The base stands on its floor, Z goes up to the lid |
| Hollow, room | The space inside the walls: an `Outline` of any shape, or a `Rect` |
| Split height | From the inside of the floor to the base's rim |
| Parting plane | The lid's lower edge: the split height plus the closed gasket's thickness |
| Engagement | How far a snap reaches over what holds it, and so how far it has to bend |
| Fit clearance | The gap per side between parts that fit into each other |
| Tray | The part with the batteries, above a circuit board |
| Unit | Board and tray, if they are screwed together and go into the case as one |
| Room of an opening | The space at a wall that an opening or holder needs for itself |
| Bed side | The side of a part that lies on the printer's bed |

## 3. Principles

1. **Simple and robust before clever.** The fewest parts, no loose small ones without need, and tolerant fits.
2. **Warn, don't refuse,** if something can be built but may be weak, stiff or leaky. Refuse only what cannot be built, and tell what would help.
3. **Make it fit.** If a size is too small, use the smallest possible one and say so, instead of failing. That also goes for a size that is too large to work, such as a
   lip that the lid could not open past.
4. **Zero means automatic** for sizes, counts and sides that the add-on can choose. The panel shows beside each such field what was chosen, and
   the same if a size had to be changed. Its summary has the size with everything that stands out, and the hardware.
5. **The user's shapes are kept.** The enclosed volume and the drawn openings stay as drawn; walls grow outward.
6. **Symmetrical and parallel,** unless there is a good reason: batteries, supports, latches and hinges.
7. **Nothing reaches into the case where contents may be,** and pockets that would collect dirt or water are avoided.

## 4. Rules for printable shapes

These hold for every part, on its bed side. n is the nozzle diameter and h the layer height.

**Overhangs**
- At most 45 degrees. What stands out from a wall has a 45 degree slope below it, or continues to the bed.
- Flat roofs only as short bridges: over nuts, and over sunk socket heads. Those are made in steps of one layer that leave the
  screw hole open (`screws`). A slot that is open at the back is split so that each bridge is at most 5 mm.
- Horizontal screw holes of latches and hinges end in a 45 degree point, and their nut pockets have a corner there, unless *Teardrop holes* is off. The small horizontal
  holes of posts, jigs and clamps on walls are round.
- A feature never relies on being near the bed, unless it always is.

**Thickness**
- Two lines are wanted for a wall. A side wall below that gets a warning, also if it is below one line, but is built as asked.
- A skin over an opening has at least one layer, or one line in a side wall, and the bars of a grill at least one line.
- A lip on the rim is at least one line wide, and leaves at least one line of the lid's wall.

**Bending parts** (`snaps`)
- The strain of a tab with thickness t and length l that bends by b is 1.5 t b / l².
- Tabs are made long enough for 1 % where there is room. Above 2 % a warning says that they may wear or crack, and above 4 % that they are likely to break.
- Teeth have flanks of 45 degrees on both sides, so that they open again.

**Hardware** (`screws`)
- Nuts are to ISO 4032, socket heads to ISO 4762, countersunk heads to ISO 7046.
- Usual inserts are M2x3x2, M2.5x3.5x2.5 and M3x4.2x3 (thread, outer diameter, length). Holes are 0.3 mm narrower. Below an insert there is 1 mm
  for the end of the screw. 1 mm of plastic is left below a nut that slides in from the side, or below a hole.
- Suggested screws have lengths that are easy to buy, and go at least three quarters into an insert.
- The screw for a mounting hole is the smallest whose head and nut do not slip through it.

**Gasket** (`gasket`)
- A flat ring with a thin lip that leans inward at 45 degrees, and is squeezed by the lid. It prints flat, without supports.
- The lip is about 1.1 n thick if it can be 2 n high. In a thinner wall it is n thick and squeezed less; if there is no room for it, the gasket is a plain ring.
- A lip on the inner edge of the base's rim keeps the ring in place, if the wall is wide enough.

**Lip without a gasket** (`rim_lip`)
- It is on the inner edge of the base's rim and goes into a recess in the lid. It is 1.2 mm high and two lines wide by default, and
  ends 12 mm before a hinge's axis so that the lid can turn. With a hinge it is at most 5 mm high, or a sixth of the way from the hinge to the front.

**Outside edges** (`edges`)
- Fillets and chamfers around the bottom and top are made after everything else. They are limited so that about two lines are left between the edge and the
  hollow, and stop beside what stands out from the walls.

## 5. Cases

There is one kind of case object, `SketchCase`, with an optional outline, an optional board, and a layout. **Case from sketch** and **Battery case** only start it differently.

### 5.1 Input

- **Outline**: a sketch, a flat face or closed edges: the inside of the walls. It is one closed wire; ellipses and splines are replaced by arcs within 0.02 mm.
- **Board**: a sketch with the board's outline and a circle for each mounting hole. It has to be inside the outline, if there is one.
- One sketch can be both. A sketch with circles inside counts as a board when a case is made from it.
- Without a board and outline, the case is around the batteries.

### 5.2 Layouts

| Layout | Contents | Built by |
|---|---|---|
| Stacked | Board below, batteries in a tray above it, one lid | `sketch_case`, `tray*` |
| Stacked, upright | The same, standing in a deep base that opens at the top | `upright`, `tray*` |
| Side by side, one lid | Board and batteries beside each other | `board_beside` |
| Side by side, separate battery lid | The same, with a lid for each | `board_beside` |
| No batteries | Only the board, on the base or on the lid | `without_batteries` |
| Batteries on the bottom | Batteries only, in an outline or in a box around them | `battery_case` |

### 5.3 Size

- Without an outline the case is as small as its contents, closure and posts allow. *Total length*, *width* and *height* can make it larger.
- The size that is reported includes everything that stands out for the closure, and that of the walls alone beside it. *Total length*, *width* and *height* are of the walls.
- Beside a board there is room for spacers and screw heads that reach over its edge, and below and above it for screw heads and nuts. In a given outline that is too small,
  the first is an error; the distances below and above are raised, with a note.
- A case around a board has the board's shape. If the batteries do not fit in that, it is a rectangle around both, with a note.
- Heights are found by building: if a closure finds that the split is too low (`TooLow`), `fitted()` raises it by what is missing and
  builds again. So each closure states its needs in one place only.

### 5.4 Batteries

- 1 to 6 of one type, in series or in parallel. In series they alternate and are joined by double contacts.
- Contact plates slide into slots from above. All of their sizes are parameters, with defaults by battery type. Only those for AAA and AA were measured.
- Connections go through the floor as solder tabs, or as wires in channels to one hole, or are left to the user. Wires can be laid in from
  above, except the way to a board beside batteries with a lid of their own, which is a short tunnel.
- Batteries without a nub get higher dimples, so that they reach the contact.
- With curved sides the walls hold the batteries, without a lid.

### 5.5 The tray of a stacked case

- Its place and rotation are searched for: the lowest place first, where screws and nuts stay clear of the batteries, then the most central one. Batteries are parallel to the
  case or the board as a whole, unless a slanted place is at least 2 mm lower.
- It rests on ribs at the walls and is held by snaps or by screws. Supports move out of the way of openings, to another wall if necessary. If they cannot, the case gets larger or a note tells.
- If the base is lower than the tray, the ribs stand free above the rim and hook over the tray's edge.
- With the tray's *Size* set to *As small as possible* it is only a plate around the batteries and screws, with arms to its supports.
- Or only ribs hold it: loosely, or with ridges that reach a given distance into the tray's edge. The base then reaches past the tray's floor, and pads in the lid end 0.3 mm
  above the walls around the batteries. They are beside the batteries, never above them. If the lid cannot have pads, because it slides or there is none, a note tells.
- The board's screws take one of four ways, which decide whether the board is one unit with the tray or stands on posts in the base (`boards.ROUTES`).

### 5.6 Upright

- Board and tray are laid out as for a flat case (`tray_place`), and then turned. `BoardResult.unit` is that flat unit, and `stand` is where the case is in the drawing's frame, so
  that the board stays on its sketch. In the case's own frame the front wall faces the board, and X = 0, Y = 0 is the sketch's origin.
- The unit is one piece (the board's screws go into the tray, or through it into nuts), and only ribs hold it. There has to be a board.
- An outline has to be perpendicular to the board, and to two of its sides. `Drawing.plan` is its plane. Choosing such sketches, or turning them, changes the layout to this one, and back for parallel ones.
  The outline's normal is up, unless *Upper end* is the opposite side. The case follows it exactly; it is not made larger for anything.
- In an outline the channels are where its walls are closest to each other at the tray's floor, and are filled up to a slanted or round wall. It is an error if the board, screws, tray or batteries are not
  inside it; the text says how to move the board, if it fits elsewhere, or else whether it may fit with another side up.
- The tray's floor is as wide as the case, and its edges run in channels up to the rim. Above the rim it is only as wide as the unit needs, for the lid. A channel stops at an opening and starts again with a slope above it.
- The unit stands on the bottom with the tray's edge. The lid's top, or pads below it, end 0.3 mm above.
- The split is 15 mm below the unit's upper end, or as asked for, but at least 10 mm above the floor (or half of the unit's height, if that is less), and not above the unit. Less than 5 mm to take hold of gives a note.
- A hinged lid gets room to turn past the unit: in front and behind as far as it needs there, or for a hinge on a side wall the same on both sides, so that the channels stay symmetrical. Only what the add-on knows counts: the board, screws, spacers, tray and batteries.
  In an outline there is no more room, so the unit stands out by 10, 5 or 0 mm instead, whichever is the first that the lid does not touch.
  If a rectangle gets more than 4 mm larger for this, a note tells from which split height it would not.
- The back wall is close to the batteries, also if *Total width* makes the case larger, so that they cannot leave the tray. If it is more than 3 mm away, in an outline or for a lid that is hinged at the front,
  there are ribs on it behind each standing battery, or two behind lying ones. They end at the rim; if the middle of a battery is above that, a note tells.

## 6. Closures

`shell.Params` describes a base and lid around a hollow, and `enclosure.build()` makes them. All closures are available for all contents,
apart from the combinations below.

| Closure | How it holds | Hardware |
|---|---|---|
| Hinge and latches | The default, on slots. A hinge at the back, latches at the front | 2 screws and nuts for each latch, or 1 for a draw latch |
| Snap tabs | Teeth on the lid's skirt, which goes around the outside of the base's wall. The case's size is given without the skirt | |
| Separate clips | They slide on along the wall, with a self-locking wedge of 3 degrees | |
| Hinge and spring catch | A straight spring outside | |
| Hinge and inside snap, or spring catch | In a front wall that is about 3 or 5 mm thicker | |
| Hinge and outside snap | Tabs outside the front wall | |
| Hinge and screws; Screws | Posts with inserts or nuts | Screws, and inserts or nuts |
| Sliding lid, with a snap or a screw | It slides in grooves, off at a side | 1 screw |
| Cover over the box | It lifts off, or the box pulls out like a drawer | |
| No lid; No lid, curved sides | | |

**Hinges**: hooks under ledges, tabs in slots behind the lid, tabs in slots inside the wall, or screws. The first three let the lid come off when it is open.
The lid must be able to turn without touching the base, the contents or the walls beside it.

**Latches**: flat, with a pull lip, or a draw latch. The draw latch is a lever with a ring, printed in one piece and already joined. The ring pulls a V-shaped edge of the lid down
and stretches by about 0.25 mm past the screw, so it stays shut. All of them can be turned over, to open at their upper end.

**Posts for screws** (`screw_posts`): at the corners first, *Outside*, *Through the wall* or *Inside*. Posts outside are never above a board, which could not be taken out then.

**Count**: automatic, or as given if there is room. A note says how many there are if fewer fit.

**Not possible**

| Combination | Why |
|---|---|
| Hinges and what is opposite them on a side that is not straight | They need a flat place; the choices are greyed out |
| Closures that make the wall thicker, if the outline cannot be made longer there | Its shape would change |
| Sliding lid or drawer if the outline gets narrower toward the exit | It could not come out |
| A gasket with a sliding lid, a drawer or no lid | Nothing presses on it |
| Clips, a sliding lid or a cover beside a separate battery lid | There is no room between the lids |
| A board on the lid with a sliding lid, a drawer or no lid | |

## 7. Features on walls

These are features in the Body of a base or lid, on any flat outside wall, including the bottom and top. They measure the wall that is there, so they also work on
walls that the user changed. Which side of a wall is outside follows from the shape of the case, so the walls of a notch count as well. `walls` has the slope below everything that stands on a wall.

### 7.1 Openings (`cutouts`, `site`, `styles`, `posts`, `wires`, `antenna`)

- **Styles** of closed shapes in a sketch: open, bevelled, window with a ledge, thin skin, grill, slot with a soft plug.
- **Circles** in it become openings, mounting posts, posts with a bracket, wire loops, a strain relief or an antenna jig.
- The wall counts as part of a post, as long as enough of it stays closed. If posts would be longer than *Longest post*, or in the way of the opening, the wall gets thicker instead.
- It is an error if a post does not fit on the wall, or runs into another part. What only may be in the way is a warning.

### 7.2 Soft plugs (`plug`)

- In a side wall a slot is a notch from the rim, so that it needs no bridge. The plug's flange slides into a channel behind it, and the closed case keeps it there. Nothing stands out.
- In the bottom or top the plug clicks into a ring from inside.
- The slot belongs to the base or to the lid, not to both, so that the gasket stays one ring.
- It is an error if the plug or what holds it overlaps the base or lid, or if its slot cuts the part into pieces. Without a lid a note says that nothing holds the plug.
- For a board, the long sides of the slot are close to it and have a ridge that presses on it.

### 7.3 Antenna jigs (`antenna_jig`, `antenna_snap`, `antenna_tuning`)

- The input is a frequency and the wire's diameter with insulation. The length of the wire comes from fits to simulations, which count in the wire inside the case, the board's size and place,
  the insulation, the core and a rain cover. Outside 300 to 930 MHz, 3 to 8 mm inside width and 1.8 to 3.5 mm pitch a note says that it was not simulated.
- The groove is 5 % longer than calculated, because a wire can be shortened but not made longer.
- The jig is held by screws from outside, which do not open the case, or by snaps from inside, each with an optional soft seal.
- The seal is tight around the wire, which would let water in along it. Below a screwed flange it is flat, with a stub in the wire's hole. With snaps, which are too weak to
  squeeze a flat one, it is a sleeve between rod and wall, held by a bevel on the hole's inner edge. The flange always rests on the wall itself, so that the rod does not wobble.
- The snapped flange is only as thick as the snaps are long on the bar between these; the rest is a thin round rim on a 45° slope.

### 7.4 Component library (`library`, `presets`)

- A component is a sketch in an ordinary FreeCAD file, with the settings of its openings as properties. The add-on has one file, and users can add their own. Only the name of the one that is offered first is in the code.

### 7.5 Component holders (`component`, `profile`)

- The input is a flat face of any solid, and a wall. The face goes on the wall, upright, at the place that is nearest to where the solid is.
- It is held by two snaps, a fixed hook and a snap, or a bracket on two posts. Stops keep it from sliding.
- Nothing of the holder reaches into the component, whatever its shape.
- Snaps and stops only go where the component's side is even, and not at faces that the user selected to keep free.
- If the snaps would be too short to bend, a note gives the gap to the wall that makes them long enough.

## 8. Rain covers

- The smallest shell around any part or assembly that can be slid on along a direction: it never gets narrower toward the open end, and shoulders slope by at most 45 degrees (`hull`).
- The entity is measured by its triangles, so that imported models which are not quite sound also work.
  Only slots for snaps need a solid.
- It is loose, held by friction ribs, or by snaps with optional hoods against rain. Snaps need a groove or an edge; the add-on can make a copy of the entity with slots for them.
- A hat and a lip are optional. Two ribs below the hat carry what is covered, unless a short roof can do that. The cover prints upside down.

## 9. Export for printing

- Every part is on its bed side and an object of its own. What is printed in one piece is one object. Parts that are needed several times are there as often.
- Soft parts go into a second file.
- With several cases, the names of the parts start with that of their case. Of several, those with an error are left out, with a note.
- The parts include the user's own changes. What only shows the contents, and what the case does not use, are left out.

## 10. Documents

### 10.1 Objects

```
Case, or Battery case (assembly)
├── Case parameters        SketchCase: all parameters, and the shapes of all parts
├── Base (Body)            PartFeature "BaseShell"; planes and outlines to sketch on; Openings, ComponentHolder; the user's own features
├── Lid, Gasket, Clip...   a Body for each part
├── Bracket, Plug...       a Body for each LoosePart of the features on walls
├── Board, screws...       Drawn: only to look at
└── Joints
```

- One object computes all shapes, and the features in the Bodies only pick up theirs. So the parts always fit each other.
- Proxies have no state of their own, except for what can be worked out again. Everything is in properties, so that undo, copies and files work.
- A Body cannot be empty. A part that is not used gets a small placeholder, is hidden, also in the tree, and is not exported.
- Deleting the parameters of a case deletes the case with all its parts, after a question and as one step to undo.
- The class names and modules of the proxies are part of the file format: `SketchCase`, `RainCover`, `Openings`, `ComponentHolder`, `ComponentCopy`, `PartFeature`, `Drawn`,
  `OutlineSketch`, `Follower` and `LoosePart`.

### 10.2 Updates

- A recompute cannot add or remove objects, and an object cannot depend on one that depends on it. `arrange.py` does both after a recompute: it matches clips,
  joints and loose bodies to the case, tells a case where its openings are, and tells an antenna about the rain cover around it.
  This is repeated while something changes, at most five times.
- In the GUI this happens by itself, as a step of its own that is undone and redone together with the change before it. Scripts call `arrange.update(doc)`.
- A property is only set if its value changes, so that this comes to an end.

### 10.3 Names of faces

- Each part's shape has an `ElementMap`, with names by what the faces are: `Outer_g1` for the wall along the sketch line g1, `Floor`, `Rim`, `Hook1_out_down`. Edges and corners are named by the
  faces that meet there. FreeCAD keeps sketches and features on these names.
- Large faces keep their name when parameters change. Small ones are numbered within the feature that they belong to, so they may change when its details do.

### 10.4 Parameters, panel and preferences

- A `Parameter` holds the name, group, default, label, tip and limits, once. The properties, the panel and the preferences page are made from these.
  Whole numbers keep within their limits everywhere, also in a formula.
- Defaults that follow another parameter are formulas, which the user can change like any other.
- The panel hides what has no effect and greys out choices that are not possible. It starts with what decides the others: layout and closure.
- What is shown beside a field comes from `Proxy.beside()`: sizes with a property of their own are in `ACTUAL`, and the texts for what a zero became in the property `Chosen`.
- The user's own defaults are kept in FreeCAD's settings, only where they differ from the built-in ones. They apply to new objects.

### 10.5 Assembly

- Lids and latches have joints that let them move as they really do. Clips and latches after the first are links to one Body. Changing a case closes it again.

## 11. Architecture of the code

```
commands  panels  views  preference_page          GUI
        │
sketch_case  rain_cover  openings                 document objects
component_holder  presets
        │
case  closures  battery_cells  parameters         shared by them
assembly  joints  arrange  wall_features
faces  supports  picking  source  printing
library  naming  names  preferences
        │
geometry/                                         numbers and outlines in, solids out
   contents    on_walls    cover
       │           │         │
   closures        │         │
       └───────────┴─────────┴──── basics
```

- **`geometry/` knows nothing about documents or the GUI.** It takes dataclasses such as `Params`, `BoardParams` and `BatteryParams`, and returns results with solids, warnings and what
  the document needs to know, for example how the lid moves.
- **Packages only use those below them.** `basics` uses none, `closures` uses `basics`, and `contents` uses both. `on_walls` and `cover` use only `basics`. `tests/test_layers.py` checks this.
- **Modules without a GUI** can be imported by `freecadcmd`. Only `commands`, `panels`, `preference_page`, `views` and `arranger` are imported when FreeCAD has a window.
- The modules of `geometry` are listed in its [`__init__.py`](../freecad/snapfitcase/geometry/__init__.py), and those of the document in the [README](../README.md#code).

| To add | Change |
|---|---|
| A parameter | A `Parameter` in the list of its object, and its field where the parameters of `geometry` are made. The panel and preferences follow |
| A closure | Its name in `geometry/closures/kinds.py`, a property of `shell.Params` that asks for it, and a module in `geometry/closures`. `enclosure.build()` calls it, or `outline_rim` if it makes a wall thicker, or `outline_covers` if the base is as high as the case. Then its names in `naming` |
| A style of openings | `site.STYLES`, and a function in `styles` that `cutouts.STYLED` names |
| A component | A sketch in the library, no code |

Conventions: sizes are in mm and angles in degrees. Profiles along a wall are lists of (out, z), with `out` from the wall's outer side.
Names say what something is for the user, comments why it is so.
A solid between two polygons is made with `solids.between`, not as a loft: the sides of a loft are not real planes, and cutting with them is several times slower.

## 12. Errors and warnings

- `CaseError`: it cannot be built with these parameters. The object gets an error with the text, and keeps its last shapes.
  The text names the parameter and, where that is known, the least value that works.
  If FreeCAD's geometry kernel fails, which happens with sizes that are far off, the text says so.
- `TooLow`: a `CaseError` that tells how much height is missing. `fitted()` catches it and builds higher.
- Warnings are texts in the result. They are shown in the panel, each on its own, and in the report view when they are new.
- A `Note` is a warning of a common kind that the user can turn off in the preferences: a board that may tilt, a short sealing lip, stiff snaps, a thin wall, raised batteries,
  no common screw, batteries in parallel, and a case that is larger than its contents need.
- Only what a closure uses is checked, so a value that the panel hides cannot be the reason for an error.
- Every part is checked before it is used: one valid solid (`solids.finished`). FreeCAD can also lose a piece without an error when it joins shapes; where that was
  seen, in the hat of a rain cover, the result is searched for the pieces.

## 13. Verification

Tests run in FreeCAD itself, because they measure real solids. They check what matters for the printed part, not the code's steps:

| What | How |
|---|---|
| Parts do not overlap, and stay clear of board and batteries | Volume of the common part |
| No supports needed | Area of the faces that hang over by more than 45 degrees, on the bed side |
| It holds | Moving a part against its snap, latch or hook makes it overlap |
| It opens and closes | The lid is turned or slid in steps; nothing may touch, apart from snaps by as much as they bend |
| Screws, nuts and inserts go in | Solids for them and their way in are free, with plastic around the holes |
| Shapes are sound | One valid closed solid for each part |
| Names stay | Sketches on faces keep their place while parameters change |
| Documents | Creating, changing, undo, saving and opening again, formulas, export |
| The panel | The real one is driven in a window |

The README lists the [tests](../README.md#tests) and how to run a part of them. The whole suite takes about an hour of computing, so usually only the parts for what changed are run, several at a time.

Fits, forces and feel cannot be tested like this. Those of the latches, hinges, snaps and side wall plugs were tuned with test prints in PETG and TPU.
Not printed so far: trays that only ribs hold, upright cases, component holders, antenna jigs, plugs in the bottom or top.

## 14. Known limits

- Joints do not know about collisions: a lid can be opened in FreeCAD while its latches are closed.
- An outline is one closed wire. Holes in it are ignored, apart from a board's mounting holes.
- Contact sizes other than for AAA and AA are estimates.
- The antenna's length leaves out batteries, wires and other plastic nearby, and no real antenna was measured.
- A case is computed as a whole after each change, which takes some seconds for large ones with a tray.
- A recompute without the GUI does not arrange clips, joints and loose bodies; scripts have to call `arrange.update(doc)`.
