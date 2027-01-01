# freecad-case-addon

A FreeCAD addon for making 3d-printable snap-fit enclosures

The **Case Workbench** has these buttons:

- **Case from sketch** makes a case around an outline, around a circuit board, or both, with or without batteries.
  See [Case from a sketch](#case-from-a-sketch).
- **Battery case** makes a box for 1 to 6 batteries, with slots for their contacts. See
  [Battery cases](#battery-cases).
- **Rain cover** makes a cover that slides over any part or assembly. See [Rain covers](#rain-covers).
- **Openings** cuts holes and windows in any of these, and adds mounting posts, hold-down brackets, wire loops, strain relief for cables and jigs for coil antennas. See [Openings](#openings).
- **Component from library** makes such openings for a connector, light, button, knob or display from a list, which you can add your own to. See [Component library](#component-library).
- **Component holder** makes snaps or a bracket on the inside of a wall for a component of any shape that is in your document. See [Component holders](#component-holders).
- **Export for printing...** saves all parts as 3MF files, each on its right side. See [Print](#print).

Everything updates when a sketch or a parameter changes, and nothing needs supports. Your own defaults, such as
the nozzle diameter or the size of screws, go into [the preferences](#your-own-defaults).

Developed and tested with FreeCAD 26.3.

![Snap tabs and separate clips](docs/sections.png)

![Hinge and latches](docs/latch.png)

![Flat latch style](docs/latch-flat.png)

![Spring catch, with hooks and with slots](docs/spring-catch.png)

## Install

With FreeCAD's Addon Manager:

1. Copy the address of this repository on GitHub: the green *Code* button, *HTTPS*.
2. In FreeCAD, open *Edit > Preferences > Addon Manager*. Under *Custom repositories*, click **+**, paste the address as
   *Repository URL*, and enter `main` as *Branch*.
3. Open *Tools > Addon manager*, look for **Case Workbench**, and click *Install*. Restart FreeCAD.

The Addon Manager also tells you when there is an update.

To work on the code instead, clone the repository and link it into FreeCAD's `Mod` folder. On Linux:

    mkdir -p ~/.local/share/FreeCAD/v26-3/Mod
    ln -s "$PWD" ~/.local/share/FreeCAD/v26-3/Mod/SnapFitCase

## Case from a sketch

1. Select a sketch, a flat face, or closed edges.
2. In the **Case Workbench**, click **Case from sketch**.
   - **Without circles**, it is the outline of an empty case: the *inside* of its walls.
   - **With circles** inside, it is a circuit board with its mounting holes. The case goes around it and its batteries; see
     [Boards and batteries](#boards-and-batteries).
3. Set the parameters, first the *Layout* and the *Closure*, which decide what else there is to set. The model follows shortly after you stop typing.
   Beside a field where 0 means automatic, the panel shows what was chosen, such as *now 16 mm*, and so it does if a size had to be changed.
   Click the title of a section to fold it away; the panel remembers that.

To edit later, double-click **Case parameters** in the tree, or use its Data tab. To delete a case with all its parts, delete **Case parameters**
or choose *Delete with all its parts...* in its context menu. Parts that a case does not use are not in the tree.
Click the *fx* button in any field, or type `=`, to enter a formula such as
`Outline.Constraints.Width / 2` or `InsideHeight * 0.4`.

### Outline and board

A case has two sketches, and you can change both in the panel: select one in the tree or the 3D view, and click
**Use selected** beside *Outline* or *Board*.

| Outline | Board | Result |
|---|---|---|
| Set | None | The case follows the outline. It is empty, or holds batteries: set *Layout* to *Stacked* for a tray, or to *Batteries on the bottom* |
| None | None | Only batteries, in a box as small as they allow: *Layout* is *Batteries on the bottom*. The button **Battery case** makes one |
| Automatic | Set | The case is as small as the board and batteries allow |
| Set | Set | The case follows the outline, with the board where it is drawn. The board must be inside the outline |

- With an outline, the case follows it, so *Total length* and *Total width* cannot be set.
- Both can be the same sketch. If it has a shape inside the outer one that goes around the circles, that is the board; otherwise
  the board is as large as the outline.
- Two sketches can be on different planes that are parallel; the board's plane counts for the height.
- An outline with a board and batteries beside it always has one lid, not a separate battery lid.

### Your own changes

Base, Lid, Gasket and Clip are ordinary PartDesign bodies, so you can add holes, posts or text
after the generated feature.

You can sketch on the case's faces. Walls, floor, rim, top and bottom keep their identity when
parameters change: walls follow the line of your sketch they come from, or without one their
side. Small faces are identified by the hook, latch, tab or contact they belong to and their order
there, so a sketch on one may move or break when such details change; prefer the large faces. If a
face disappears, for example because a sketch line is deleted, FreeCAD marks the sketch as broken.

### Parameters

Those for a board and batteries are [below](#boards-and-batteries).

| Parameter | Meaning |
|---|---|
| Total length, width, height | Outside size, without what stands out for the closure, such as the skirt of snap tabs. 0 for as small as possible. The panel shows that size beside the fields, and the size with everything that stands out at its top |
| Inside height | *Without a board:* free height from the bottom to the lid, or to the tray with the batteries |
| Split height | Where the case splits, above the inside of its bottom. 0 to choose a height, which the panel shows. If it or the case is too low for the closure, it gets higher and a note says so. A stacked case can be split as low as the board, see [below](#a-low-base). Sliding lids, covers and open cases do not split |
| Side wall, bottom, top thickness | Wall thicknesses, added outside the enclosed volume |
| Corner radius | *Every kind of case:* of the outside corners between straight sides. 0 for the usual rounding, which follows from the wall thickness. The inside stays as it is, so the radius is limited to what the wall allows, about twice its thickness at a right angle; a note says when it is |
| Base edge, lid edge | *Every kind of case:* a [fillet or chamfer](#edges) around the bottom and the top, each with its own size. Sharp by default |
| Gasket thickness | Thickness when closed; 0 means no gasket |
| Lip height, width | *Without a gasket, where the lid lies on the rim; every kind of case:* a [lip](#lip) on the inner edge of the base's rim that goes into a recess in the lid. Height 1.2 mm by default, 0 for none, and at most 5 mm with a hinge; width 0 is two lines, or less in a thin wall |
| Nozzle diameter, layer height | Used to size walls, tabs and the gasket lip |
| Fit clearance | Gap per side between mating parts |
| Closure | See [Closures](#closures). Those that do not fit the case's shape or layout are greyed out |
| Cover leaves bare | *Cover over the box:* *Bottom*, so that it lifts off, or *Side*, so that the box pulls out like a drawer |
| Grip lip | *A cover that lifts off:* how far the base sticks out below the cover, to hold on to while opening it; 2.5 mm by default, 0 for none. Only if less than 5 mm of the base is left bare |
| Exit side | *Sliding lid, or a cover that leaves a side bare:* 0 for the narrowest suitable side, 1 for the next, and so on |
| Tab, clip or hook width, spacing | Narrower tabs are used automatically on tight curves |
| Snap engagement | How far a snap or latch flexes to close; more holds harder. Follows the nozzle by default |
| Hinge side | *With a hinge:* 0 puts the hinge on the longest suitable side, 1 on the next, and so on |
| Hinge style | *With a hinge:* tabs on the lid that go into slots behind it (default), hooks, screws, or slots inside the wall. *Slots inside* is greyed out with an inside snap if the case is so shallow that the snap would probably break |
| Number of fasteners | Tabs, snaps, clips, latches, spring catches or screws that hold the lid, without the hinges. 0 for automatic: one latch or outside spring catch, two screws opposite a hinge, four or more around a lid, and tabs by their spacing. If there is no room for all, a note says how many there are |
| Latch style | *Hinge and latches:* *Flat* (default) is level with its mounts; *Pull lip* is a little shorter and sticks out for an easy grip; *Draw latch* pulls the lid down with a lever and a ring, see [below](#draw-latches) |
| Turn latches over | *Hinge and latches:* latches are opened at their lower end; turned over, at their upper end |
| Screw diameter, length | *Latches, or a hinge on screws:* length is without the head, and sets the width of latches and hinges. M2 x 12 by default |
| Nut clearance | *Latches, or a hinge on screws:* gap per side around the nuts. Follows the fit clearance by default |
| Teardrop holes | *Latches, or a hinge on screws:* screw holes come to a 45 degree point in each part's printing direction, and nut pockets have a corner there. Turn off for short bridges instead |

### Closures

The same for every kind of case.

![Closures of a case from a sketch](docs/outline-closures.png)

| Closure | Notes | Sides it needs |
|---|---|---|
| Hinge and latches | The default; see [below](#hinge-and-latches) | A flat place for the hinge |
| Snap tabs | On a skirt of the lid around the outside of the base, all around | Any |
| Separate clips | They slide on, and clamp harder | Any |
| Hinge and spring catch | A straight spring in a housing on the outside | A flat place for the hinge |
| Hinge and inside snap | Snap tabs inside the wall, which is about 3 mm thicker there | Straight ones for the hinge and, at least 17 mm long, opposite |
| Hinge and inside spring catch | A V-shaped spring; push its pad in to open. The wall is about 5 mm thicker there | The same |
| Hinge and outside snap | Snap tabs outside the wall | The same, but 8 mm is enough with hooks or screws |
| Hinge and screws | Screws opposite the hinge; see [Screws](#screws) | A straight one for the hinge, and a flat place of 6 or 7 mm opposite |
| Sliding lid, snap or screw | Slides off in grooves | The outline must not get narrower toward the exit |
| Cover over the box | Goes over all of the base, and lifts off or lets the box out at a side | Any; at a side, an end that is not much narrower than the rest |
| Screws | See [Screws](#screws) | Any |
| No lid | Only the base | Any |
| No lid, curved sides | *Only batteries, without an outline:* thin walls along each battery curve over it a little; push the battery in and it is held | |

- For **snaps and spring catches inside**, and for **slots inside**, the outside is the outline made longer at that side;
  your enclosed volume stays as it is.
- For a **sliding lid or a drawer**, the end where it leaves becomes square, so round corners there are filled up. If that would
  add much, as at the tip of a triangle, that side is not offered.
- Sliding lids, drawers and cases without a lid have no gasket, and cannot carry a board on the lid.
- With a separate battery lid, there is no room for clips, a sliding lid or a cover between the two lids.

## Screws

![A lid held by screws: around an outline, beside the board, and inside](docs/lid-screws.png)

For a case that is rarely opened, such as one for a circuit board: the fewest and simplest parts. The lid is
held by countersunk or socket cap screws, in posts at the wall. They go to the corners first.

**Position** decides where the posts are, with and without a hinge:

- **Outside** (default): the case is as small as possible. Around a board or batteries, posts use the space inside that these and the
  wires leave free, and stick out for the rest, by up to about 5 mm. They are never above a board, as it could not be taken out then,
  so a stacked case with little free space beside its board gets them outside. Beside a board and batteries, a screw may
  be up to 45 mm from its corner if that makes the case smaller. In an empty case, where nothing is known of the contents, they are outside.
- **Through the wall:** the wall is thicker around each screw, partly inside and partly outside, so less sticks out.
- **Inside** (default of the button *Battery case*): nothing sticks out, and the case is larger instead.

A gasket has to go around everything inside, so with one, posts that are not *Inside* are all outside, and a note says so for *Through the wall*.

| Lid screws | Meaning |
|---|---|
| Screw diameter, length | M2 x 6 by default. In a deep lid the heads are sunk as far as needed; with longer screws less |
| Screw into | Heat-set inserts in the base from above, or nuts that slide in from the side |
| Insert hole, length | 0 for the usual ones: for inserts M2x3x2, M2.5x3.5x2.5 and M3x4.2x3 (thread, outer diameter, length), with holes 0.3 mm narrower than the insert: 2.7, 3.2 and 3.9 mm. Below the insert, 1 mm is left for the screw's end. Set these for other inserts; longer ones need higher posts |

With a gasket, the posts stop the lid at the right height, so tighten the screws until it rests on them.

## Your own defaults

*Edit > Preferences > Case Workbench* has the defaults for new cases: nozzle, layer height, clearances, wall and gasket
thickness, tabs, latch style, and the screws of latches, hinges, lids and boards. Existing cases do not change.
Only what differs from the built-in defaults is stored.

The same page can turn off common warnings by kind, such as that a board with two mounting holes may tilt or that the gasket's
sealing lip is short. That applies to all cases, from their next recompute on. The panel shows each warning on its own, apart
from errors that keep the case from being built.

## Hinge and latches

Tabs or hooks at the back of the lid tilt into slots or under ledges on the base; the front is held by latches. The lid
comes off completely when opened, unless the hinge is one on screws.

Each latch needs **two screws and two nuts**: the latch turns on the one in the lid and clicks
under the one in the base. The *Hardware* property lists what to buy. The heads of socket head screws
are sunk into one ear, and the screws end flush over the nuts in the other, when their length is as entered.
Tighten the screws only until snug; the latch must turn freely. A drop of thread locker keeps the nuts in place.

### Draw latches

![A draw latch closed, its mounts, turned over with the lever on the lid, and as it is printed](docs/draw-latch.png)

With the latch style *Draw latch*, a lever on the base hooks a ring into a pocket on the lid and pulls the lid down. The ring
stretches a little and passes the lever's screw, so the latch stays shut until you lift the lever. It presses harder on a gasket than the
other styles.

- Each needs **one screw and one nut**, about 30 mm of the wall, about 16 mm of height in the base including any gasket, and 9 mm
  in the lid. The case becomes higher where needed.
- With **Turn latches over** the lever is on the lid, which then needs about 19 mm.
- Lever and ring are printed in one piece, already joined. Print the hidden *Draw latch (to print)*, in which the ring is turned back
  so that both lie on the bed; the body *Latch* shows it closed. Move the ring a few times to free it.
- In the assembly, lever and ring turn as one.

## Hinge styles and spring catch

![A hinge on screws: closed, open, and on a battery case](docs/hinge-screws.png)

- **Slots** (default) stand behind the lid and take tabs on it. They need a little room inside: as the lid opens, its back wall tips
  up to 2 mm into the case near the split, so leave that free behind tall contents.
- **Hooks** go under ledges on the base. They stick out about 2 mm more, but reach deeper, the lid opens further and stays clear of the
  inside, and a straight spring catch bends less with them.
- **Screws:** the lid turns on a screw and nut in each hinge, and stays on. It opens until it lies flat
  behind the case if it is not higher than the base, and otherwise until its edge reaches the table. The
  screws are the same size as those of the latches. Tighten them only until snug.
- **Spring catch:** a spring on the lid clicks into a housing on the outside of the base. It needs no
  screws. Push the pad in to open it. Its spring is a straight one. For a V-shaped one inside the wall,
  choose *Hinge and inside spring catch*.
- **Slots inside** the wall make it 1 to 2.5 mm thicker at the hinge, and nothing sticks out. The back of the lid is
  flush with that of the base, apart from a gap at each slot for the lid to turn. Turn off *Lid flush with the base at the back* to
  have the base higher along the whole back instead, with the lid in front of that.
  - *Slots go through the wall* makes the back thinner: without a gasket 2.5 instead of 3.3 mm with a 0.4 mm nozzle, and 3.5 instead of 4.7 mm with
    a 0.6 mm one. Small openings show at the back. Each tab is then split into
    narrow ones, so that the wall above a slot starts with a bridge of at most 5 mm.
  - *Curved hinge tabs* bends the tabs and the floors of the slots around the line that the lid turns about, to lead it along that line.
    The curve is only one layer high with a 0.6 mm nozzle and 0.3 mm layers.

## Battery cases

![Closures](docs/battery-closures.png)

Click **Battery case**; nothing needs to be selected. It is a [case from a sketch](#case-from-a-sketch) without the sketch: all
parameters and closures are the same, and you can add an outline or a board later. It starts with screws inside. Its *Frame* sets where it stands.

Choosing a battery type fills in the usual
sizes of the battery and its contacts. You can change all of them, or choose *Custom*. Choosing
another type fills them in again, except where you entered a formula.

The contact sizes for AAA and AA were measured on one maker's contacts; those for other types are
scaled from them. **Measure your own contacts before printing.**

![Three batteries in series, and the same with wire channels](docs/battery-inside.png)

- **Series:** the batteries alternate direction, joined by double contacts (one spring, one
  dimple). The two ends use single contacts.
- **Parallel:** all batteries point the same way, with single contacts for you to join. Use
  batteries of the same type and charge only.

There are three ways to connect the batteries:

- **Tabs through the floor** (default): the solder tab of each single contact goes through a
  hole in the floor and sticks out below.
- **Wire channels:** wires run inside, to one hole in a wall. The case is a few mm longer.
  Contacts with their wires drop in from above: a slit behind each contact lets the wire, or the
  tab bent backward, into a trench. With an odd number in series, or in parallel, a wire
  also runs along the side wall from the far end. All of this is open at the top or toward the
  batteries, so wires are laid in after printing; only the wall has a closed hole.
- **No contact wiring:** the contacts still have their slots, but there are no holes or channels.

| Parameter | Meaning |
|---|---|
| Battery diameter, length | The largest your batteries can be. Protected lithium batteries are longer |
| Divider height | Of the thin walls between the batteries; 35% of the diameter by default |
| Plus nub height | How far the nub stands out at least; 0 for flat batteries |
| Contact width, height | Of the plate that slides into the slot, without the solder tab |
| Contact thickness at the edges | Including the small folded tabs at the sides; the slot is made for this |
| Metal thickness | Of the sheet itself |
| Solder tab width, length | The length is measured from the lower edge of the contact |
| Dimple height | From the *back* of the contact to the top of the dimple |
| Spring lengths | Measured from the plate: free, fully compressed, and with a battery |
| Spring to dimple distance | On a double contact. It also sets the distance between the batteries |
| Wire diameter, wire hole | *Wire channels:* for the trenches, and the hole in the wall. The hole follows the wire by default |

![A box that pulls out of its cover](docs/battery-drawer.png)

**Cover over the box:** with *Cover leaves bare: Bottom* the cover lifts off. With *Side* the box pulls out like a drawer, at the side that
*Exit side* sets; hold it by the front, which stands out a little.
If solder tabs or wires come out through a covered side, the cover gets slots for them, open toward
the bare side, and a note says so.

Curved walls get their thickness from the battery size. *Snap engagement* sets how far they reach over
the battery: raise it for thinner batteries that fall out, lower it if they are hard to push in.

![Slots inside: a spring catch, the same with the hinge at the end, and screws through the wall](docs/battery-hinges.png)

**Total size:** a larger size than needed is filled up with solid plastic, which the slicer fills
sparsely. The batteries stay at the top, and centred. If a size is too small, the smallest
possible one is used and a note says so. With extra height the solder tabs end in pockets below the
case.

**Assembly:** push each contact down its slot until it clicks under the small bumps; the lid also
holds it down. Seal the tab holes or the wire hole with glue or silicone if you use a gasket.

The roofs over nuts and sunk socket caps print without support and leave the screw holes open: the
first layer bridges past the hole on two sides, the second across, and the round hole starts on that.
This is the [overhanging counterbore trick](https://blog.rahix.de/design-for-3d-printing/#the-overhanging-counterbore-trick),
as in the FusedFilamentDesign add-on. It needs *Layer height* to match your slicer's.

*Board, screws and batteries* in the tree only shows how they fit; don't print it.

## Boards and batteries

![Board and tray lifted out, the tray, the base, and a section](docs/board-case.png)

One box for a circuit board and its batteries. Opening the lid shows only the batteries: the tray's
floor usually fills the case and hides the electronics.

1. Draw a sketch with the board's outline, including any free space it needs beside it, and a circle
   for each mounting hole.
2. Select it and click **Case from sketch**.

From the bottom of the case up there are the board, a loose spacer on each mounting hole, the battery
tray and the lid. A screw through each mounting hole clamps them together. The screw is
the smallest of M2, M2.5, M3, M4 and M5 whose head and nut do not slip through the hole: M2 for a 3 mm hole,
M2.5 for 3.2 or 3.5 mm. *Screw diameter* sets another one.

![Sections through the mounting holes for each way to screw it together](docs/board-screws.png)

| Screws go | Result | Good for |
|---|---|---|
| From the board into the tray | Board and tray are one unit. The nuts or inserts go into the tray from above | A sealed bottom, and access to both sides of the board |
| From the tray into the case | The board stands on posts in the base, with inserts in their tops, or nuts slid in from the side | The smallest case, with everything from above and a sealed bottom |
| From below the case into the tray | The same posts, with the screw heads sunk into the bottom | Nuts or inserts that the screws pull tight. The bottom is not sealed |
| From the tray, nut under the board | One unit, with a loose nut on each screw | No inserts or nut pockets at all |

Near a side wall, a post is only as deep as its insert or nut needs, and hangs on the wall with a 45° slope below it. It
goes down to the bottom where that takes less plastic, or where there is no wall. *From below the case* always has posts
that go down.

A unit of board and tray stands on ribs in the base. With **Held in the case by: Snaps** it clicks under
small ridges; to take it out, pull the tray up, bending its spring fingers inward. With *Screws*, two
screws beside the board hold it instead, from above into heat-set inserts in posts at the walls. That can make the
case about 10 mm longer or wider, so if you want no snaps, first consider screws into the case.

With *Ribs* there is nothing to bend or unscrew: you just lift the unit out, and pads in the lid end 0.3 mm above it to
keep it down while the case is closed. *Ribs, loose* leaves the usual fit clearance around it, so in a case that stands on its lid the unit can drop out when you lift the base off. *Ribs, friction* adds small
ridges that reach 0.15 mm into each side of the tray (**Squeeze per side**), so that it does not rattle and stays in with the lid
off. Both need the base to reach up past the tray's floor. Without a lid, or with one that slides, nothing keeps the unit down; a note says so.

| Parameter | Meaning |
|---|---|
| Board to bottom | Free height below the board, such as for a display. The sketch is on this side of the board |
| Board to tray or lid | Free height above the board, and the length of the spacers. The solder tabs of the contacts need a few mm of it. The usual 11 mm suit common 16 mm screws |
| Screw into | Heat-set inserts or nuts, in the tray or the posts |
| Screw diameter | 0 picks the smallest that holds |
| Screw length | 0 picks the shortest common length that fits |
| Tray position | *Automatic*, or *Manual* with a rotation and an offset from the board's centre |
| Bottom of the case on the other side | Turns the case over |
| Contact wiring | *Tabs through the floor*: the solder tabs of the end contacts stick out above the board. *Wire channels*: wires run inside the tray to one hole above the board; the tray is a few mm longer. *No contact wiring*: only the slots |

**Automatic position:** without an outline, the case is made as small as possible first. For that size, the tray goes
where the nuts, inserts or screw heads need no extra height; otherwise the batteries are raised, and a note says
which hole is the reason and by how much. Holes under the battery contacts cannot work at all, so then
the case grows a little, also with a note.

### A low base

![A base that ends just above the board, and the tray held by its hooks](docs/low-split.png)

The base usually reaches up to the tray's snaps. If you set a lower **Split height**, down to the top of the board, the ribs
under the tray become springs that go up past its edge and hook over it. To take the tray out, bend them toward the outside. The case is then
about 7 mm longer or wider. With a hinged lid, the ribs are on the walls beside the hinge, and board and tray keep away from where the lid
swings in; a warning says if it still touches something. With holding screws there are posts instead, which stand on the bottom.

### The shape of the case without an outline

![A round case, an L-shaped one, and the same round case with the smallest tray](docs/board-shapes.png)

If the batteries fit inside the board's shape, or there are none, the case has that shape: round, L-shaped or anything else that
an outline can be. The batteries are turned to fit, also at other angles than those of the walls. The tray stands on
ribs and clicks in where the walls are straight, or curve only slightly.

In an outline, the batteries are parallel to the case or the board whenever they fit that way, or to a slanted side if that saves height.
Ribs and snaps are mirror images of each other as far as the shape allows. They need 2 to 3 mm between the board and the walls, or 5 mm with a low base; if there is less, a
warning says so and the tray is not held, unless the board's screws go from the tray into the case.

If they do not fit, a note says so, and the case is the smallest rectangle around board and batteries. It is also a
rectangle with the batteries beside the board. A board that is drawn at an angle gets a case at that angle.

In a case with another shape than a rectangle, *Total length* and *Total width* make it larger by the same amount all around.
Closures that need straight walls are greyed out if the shape has none.

**Tray size:** the tray usually fills the case and hides the electronics. *As small as possible* makes its floor only as large
as the batteries and the mounting holes need, which saves plastic and time if the case is much larger than that. A tray that
is held at the walls keeps arms to its ribs and snaps, and to the walls that keep it from sliding.

### Upright

![Board and tray slide into the base; the channels; and a section through the closed case](docs/upright.png)

With the layout **Stacked, upright** the board and batteries stand, and slide together into a deep base. Its opening is only as
large as the board is wide and the stack is high, and the gap between base and lid is horizontal and near the top, which is easier to keep dry.
To change the batteries, take the whole unit out.

- The tray's two upright edges run in channels on the side walls, loosely or with friction ridges near both ends. Snaps
  and holding screws are not possible. The board has to be one unit with the tray, so its screws go *From the board into the tray* or *From the tray, nut under the board*.
- The unit stands on the bottom, and the lid keeps it down. It stands 15 mm out of the open base, to take hold of it. **Split height** changes that;
  a lower one can make a case with a hinge larger, as the lid has to turn past what stands out.
- **Upper end** is the side of the board that is at the top. *Automatic* is one of the short sides.
- The wall behind the batteries keeps them in the tray, so put them in before the unit goes in.
- **Board to bottom** is then the distance from the board to the front wall. In the sketch planes *Left*, *Right*, *Bottom* and *Top* you
  see the board from its edge, and in *Front* and *Back* its outline and holes. A connector from the library is turned to the board.
- **Connectors and soft plugs:** the whole unit slides past the inside of the walls, so nothing may reach inward from a wall at its height. A connector on the board's edge can face
  the bottom or the top; one on the board's face can face the front, if it stops before the wall. Soft plugs reach inward, so in the side walls put them in front of the board, clear of the channels and the unit.
- With a hinged lid, keep tall parts on the front side of the board below the base's rim, or check that the lid passes them: it only knows the board, its screws and the batteries.

It needs a board. Without an outline the case is a rectangle, as small as possible. *Total length* is along its front, and *Total width* from front to back.

![In a round outline and a tapered one: the combo going in, from above, and the base](docs/upright-outline.png)

**For another shape**, such as a tube, draw the **Outline** on a plane that is *perpendicular* to the board's sketch: it is the inside of the walls, seen from above.
The layout then changes to *Stacked, upright* by itself, also if you turn a sketch later.

- The two sketches tell where the board stands in the case, so *Board to bottom*, *Total length* and *Total width* are not used. If the unit does not fit there, the error says how far to move the board, or how much room it needs. It also tells if the unit may fit with another side of the board up.
- The case opens toward the side that the outline's sketch faces; **Upper end** can turn that around. *Bottom of the case on the other side* puts the batteries on the other side of the board.
- Two sides of the board have to be perpendicular to the outline's plane. The walls can have any direction, and can be round. The tray becomes as wide as the outline is there.
- If the back wall is more than 3 mm from the batteries, ribs on it keep them in the tray. They reach up to the base's rim, so don't split such a case low.
- The outline stays as it is, so if a hinged lid has no room to turn past the unit, that stands out less than 15 mm.

### Which way up, and closures

![Standing on its lid, with latches on the base; and with snaps and slots inside](docs/board-closures.png)

A stacked case usually stands on its lid, with the batteries at the bottom. Its latches therefore turn on the base and click
under the lid, so that you open them in the same way as on other cases. Set **Stands on** to *Base* for latches on the lid.
Draw latches always have their lever on the base, unless you turn them over.
Nothing else depends on it, and the base is still printed with its floor on the bed.

All [closures](#closures) are possible. With these, almost nothing sticks out:

- **Hinge and inside snap:** snap tabs inside the wall opposite the hinge. That wall is about 3 mm thicker.
- **Hinge and inside spring catch:** a V-shaped spring in a pocket in that wall; push its pad in to
  open. The wall is about 5 mm thicker.
- **Slots inside**, a hinge style for all of these: the slots are in the wall, which is
  1 to 2.5 mm thicker. With inside snaps, prefer another hinge style if you open the case often: the lid swings forward on
  its slots, so the snaps bend more. A note gives the strain.

### Batteries beside the board

![With one lid and with a separate battery lid, and sections through both](docs/board-beside.png)

**Layout** can also put the batteries next to the board, for a flatter case with a larger footprint and
no tray or spacers. The board is screwed onto posts, from above into heat-set inserts, or into nuts slid
in from the side.

| Layout | Result | Good for |
|---|---|---|
| Side by side, one lid | The batteries have a bay in the same base, and bars on the lid keep them in. The lid can have a gasket | The fewest parts, and splash resistance |
| Side by side, separate battery lid | A battery case with its own lid, joined to the board's case | Changing batteries without uncovering the board |

| Parameter | Meaning |
|---|---|
| Batteries at the | Side of the board; *Automatic* is where the case is smallest |
| Batteries point | Along the board or toward it; *Automatic* is what makes the case smallest |
| Battery lid | Sliding, screwed or hinged. Screws are the same as those of the board's lid. Its hinge or opening is never next to the board's lid |
| Wire diameter | Two wires go from the contacts through the wall to the board. Push them through before the contacts go in |

With separate lids, only the board's lid can have a gasket. *Screws* suit the board's lid well, as it is rarely opened.

### A board without batteries

![The board fixed to the base, and to the lid](docs/board-alone.png)

Set **Layout** to *No batteries* for a case around only the board, which is screwed onto posts with heat-set inserts or nuts.
**Board fixed to** sets where the posts are:

- **Base:** the board stays in place when you open the case. *Board to bottom* is the length of the posts.
- **Lid:** the board comes out with the lid. *Board to tray or lid* is the length of the posts, so a display or buttons stay at the
  same distance from the lid even if you make the case higher. Under a hinged lid the base ends at the board's lower side, so
  that the board can swing out. If the springs or snaps become too short that way, raise *Board to bottom*.

*Board to tray or lid* starts at 11 mm, to leave room for a tray's solder tabs. Lower it for a flatter case.

The case has the shape of the board unless you set an outline. A board needs mounting holes; for one without, use its shape as the outline.

### Sketching on a case

**Planes and outlines to sketch on:** the Base has a plane on its bottom and on each wall, and the Lid
one on its top. On each plane is an outline sketch with the edges of the case, and the board and its holes
or height and the batteries, if there are any. They are hidden at first. To cut an opening, activate the body, make a sketch
on the plane (see [Openings](#openings)), and bring in lines of the outline as external geometry to measure from. The lines keep
their identity when the case changes; the outline's *LineNames* property says which is which. The
origin is that of the board's sketch, or of the outline's if there is no board.

## Openings

![The first four styles, cut through the middle, the three grills, and a display's window with mounting posts](docs/openings.png)

For connectors, lights, buttons, knobs and displays, in the base or lid of every kind of case:

1. Activate the Base or Lid body and draw a sketch with closed shapes on an outside plane or face.
2. Select the sketch and click **Openings**.

All shapes in one sketch get the same style; use another sketch for another style.

| Style | Result |
|---|---|
| Open | Straight through the wall |
| Bevelled | Wider at the outside, at 45°, so that a plug's housing gets closer |
| Window | A ledge inside to glue a clear pane on; the panel shows the pane's size. In a thin wall it gets a frame |
| Thin skin | Closed outside, with only two layers left (one line in a side wall), for a light to shine through |
| Grill | Many small holes, for ventilation or a sensor that needs outside air: *Hexagons*, a *Grid* or *Bars*. *Gap size* and *Bar width* are adjustable |
| Slot with a soft plug | For a board or flat cable that goes through a side wall, see [below](#slots-with-a-soft-plug) |

A grill stays inside the shape you draw. Bars in a side wall stand upright, and those longer than 25 mm are tied together
in between. In side walls the holes have bridges or shallow roofs no wider than a gap, so keep gaps there below about 10 mm.

**Circles are** sets what the circles in the sketch become:

| Circles are | Result |
|---|---|
| Openings | Holes, like the other shapes |
| Mounting posts | Posts inside the case, for the mounting holes of a display or small board, with heat-set inserts or self-tapping screws |
| Posts and a hold-down bracket | For a part without holes, such as a bare display: *two* circles, one on each side of it, become posts, and a separate bracket across them keeps it down. Set *Thickness of the part*, measured from the inside of the wall; the bracket goes one layer deeper, to press on it. Rectangles in the same sketch are still openings, for the display's window |
| Loops for wires | A closed loop on the inside of the wall at each circle, to push wires through. Set *Wire or cable diameter*, or leave 0 for the size of the circle. The wires run from circle to circle, sideways, or up and down; in side walls always level or upright |
| Strain relief for a cable | *One* circle, where the cable leaves the case. Inside, a separate clamp with two screws squeezes the cable between two notches. *Wire or cable diameter* 0 is the size of the circle; draw it a little larger if the cable must pass easily |
| Antenna jig | *One* circle: outside, a rod to wind a coil antenna on, see [below](#antenna-jigs) |

![A hold-down bracket, loops for wires and a cable's strain relief, on the floor and on a side wall](docs/holders.png)

The bracket and the clamp are bodies of their own in the assembly. Print them on the flat side.
On the floor or the lid the clamp's screws lie sideways, so leave room for a screwdriver; on a side wall they go in from above. The screw is the smallest whose head does not
slip through the circle, or set *Screw diameter*. The screws go
into heat-set inserts or, as self-tapping ones, straight into the plastic.

**Size of the posts.** The wall counts as part of a post: the hole for the insert or screw goes into it, as long as about 0.6 to 1.2 mm
stays closed in front, depending on nozzle and layers. With *Post height* 0 the posts are as low as that allows, 1.8 mm for an M2 insert (2 mm long, in a 3 mm deep hole) in a 2 mm
side wall; set a height if the component needs more room below it. Where the wall holds at least half of the
insert, the post around the rest is also slimmer. The panel tells how high the posts are, and how far the screws should go into them: a screw is that much longer than the component's board is thick.

**Displays right behind their opening.** Set *Longest post* to how far the display's front is above its board. If its posts would be
longer, or too short for their screws, the wall behind the display gets thicker instead, with the opening through all of it.
The wall also gets thicker, and the posts shorter, where the slope below a post on a side wall would be in the way of the opening.
A post that does not fit on the wall, leaves no room around its screw beside an opening, or runs into another wall or part is an error.

Posts, frames and pockets in side walls have 45° slopes, so they print without supports. The upper edge
of an opening in a side wall is a bridge, so very wide ones are better in the bottom or top.
Notes in the panel tell when an opening is not on a flat wall, when a rib, latch, lid or the battery tray is
right behind or in front of it, and when a post, loop or bracket runs into another part
or a wall. With three or more posts, this includes the board or display on them, as far as its outer holes reach.

### Slots with a soft plug

![Base, plug, gasket and lid; the closed case; and the channel for the plug](docs/slot-plug.png)

In a **side wall**, a sensor board that sticks out of the case needs a long slot, which would print with a long bridge. With this style the wall
gets a notch instead, open at the rim where base and lid meet, and a **plug** to print in TPU fills it. The slot in the plug is
the shape you draw plus a small clearance, so draw the board's cross-section, one per sketch, on a side wall of the base or lid.

- The plug is level with the outside. A flange on its inside slides into a channel from the rim, and the closed case keeps it there,
  so it can be neither pulled out nor pushed in. Nothing sticks out.
- The slot is in the base or in the lid, not in both, so the **gasket** stays one ring, which lies on the plug or below it.
  A slot that is too close to the rim, or crosses it, is an error that says how far to move it; or change *Split height*.
- *Plug clearance* is the gap around the plug and around the board in it, on each side: soft filament prints a little too wide.
  Raise it if the plug does not go in, or the board not through it. It changes only the plug, so there is no need to print the case again.
- In a slot that is at least four times as long as it is thick, as for a board, the long sides are only 0.05 mm away from the board, and a
  thin ridge along each of them presses on it, to keep water out. Draw the real thickness.
- *Slit in the plug* opens it from the slot to the rim, to put it around a board whose ends are too large to go through.
- Print the plug on its wide side. The case needs no supports.
- It needs about 3 mm of room inside the wall, 8.5 mm below the slot (above, in the lid), and about 6 mm beside it. Keep it away from the lid's latches, snaps
  and screws, and from the side with the hinge. Notes tell what is in the way.
- The ribs and snaps that hold a battery tray move out of its way by themselves, if necessary to other walls, and so do those behind other openings.
  The tray gets a notch for the plug. Without an outline the case may become a little larger for that.
- In the **bottom or top** the slot can have any shape: round for a cable, for example. Push the plug in from the inside, until its flange clicks into the
  ring there. It is level with the outside, needs about 5.5 mm around the slot and 4 mm of height inside, and *Slit in the plug* goes to its edge.
- The plug does not hold the board: mount that inside. It keeps splashes out, but is not waterproof.

### Antenna jigs

![A jig on the lid of a case, and cut through its middle](docs/antenna-jig.png)

A coil antenna needs a former that keeps its diameter and pitch. Draw one circle on an outside face, where the middle of the coil goes,
click **Openings**, set *Circles are* to *Antenna jig*, and enter the *Frequency* and the *Wire diameter, with insulation*. This makes:

- The **jig**, a body of its own: a rod on a flange, with a groove for the wire. The panel tells the coil's size, its number of turns, and how long the wire is.
- A hole in the case for the wire, which comes up through the flange into the start of the groove.
- Holes for two screws beside it, which go in from outside into heat-set inserts or straight into the plastic. They are closed inside; where the wall
  is too thin for them, it gets thicker around each. *Turned by* turns the flange around the circle, seen from outside.
- A **seal** below the flange, to print in TPU. It is drawn as printed; the screws squeeze it to half of that. A stub on it
  fills the hole around the wire, which goes through a tight hole in it. Print it with the stub up. Without rain, leave it out.

**Without screws**: set *Jig held by* to *Snaps, put in from inside*. The coil then comes out through a round hole, and the flange clicks in behind the wall, between two snaps.
To take the jig out, bend these apart. The seal is a soft sleeve that fills the hole around the rod, with a
tight hole beside the rod for the wire. Push it over the rod before you wind the coil, wide side toward the flange. A bevel on the inside of the wall's hole
keeps it from coming out. Seals keep rain out, but are not waterproof.
The jig needs as much free space behind the wall as it is long, to go in, so this is mostly for the lid, or the bottom of a base; a note tells when there is too little.
In a side wall the snaps are always side by side, with a slope below them.

![A jig held by snaps in a lid, seen from outside and inside, and cut through its middle](docs/antenna-snap.png)

The groove is a V at 45°, so the jig prints standing on its flange without supports, and the wire centres itself in it. The coil turns
to the right, like a usual screw.

**The length** is worked out from fits to simulations: the bare coil (NEC2), the board, which is a small ground (NEC2),
and the wire's insulation and the printed core, which slow the wave down (openEMS). The add-on takes from the case:

- the size of the board, and whether the antenna stands on it (in the bottom or top) or sticks out beside it (in a side wall); without a board, 30 x 50 mm,
- the straight wire from the board to the coil, the shortest way,
- a **rain cover** around the antenna, if there is one in the document: the coil gets shorter by itself when you add it. So add it before you print the jig.

The groove fits the wire diameter, which is 1.5 mm unless you change it: that of AWG 22 hook-up wire with its insulation. The copper inside is taken to be 0.64 mm.
*Choose the coil* sets another copper diameter, or another width or pitch; the number of turns follows.
A note tells when that is outside what was simulated (300 to 930 MHz, 3 to 8 mm wide inside, pitch 1.8 to 3.5 mm).

**Tuning.** Batteries, wires and other plastic near the antenna are not part of this, so the groove is 5 % longer than calculated. Wind all of it, close the case, and shorten the wire by a
fraction of a turn at a time while watching the signal. Then set *Tuned wire length* to what was left, and the next jig fits without trimming.

*Screw hole in the top end* is for fastening a cover of your own over the antenna.

### Component library

Select a flat outside face of a case's Base or Lid, or one of the planes of a case from a sketch, and click
**Component from library**. It goes where you clicked. Choose the component, and change where its middle is and its rotation.
You get a copy of the component's sketch, with its usual style, and with posts for a display.
Both can be changed like any others. The sketch's origin is the component's middle; to place it with a formula, use the
sketch's *Attachment Offset*. Choosing another component draws the sketch again.

On the walls of a case with a board, a USB socket starts at the height for a board that has it on the side
facing the bottom. For the other side, set *Middle, Y* to the board's thickness plus half the socket's height.

**Your own components.** Cut openings from a sketch as above, set them up until they are right, and click **Save to library...**
in their panel. The sketch and its settings go to *My components.FCStd*, and the component is in the list from then on, in every case.
Saving under an existing name replaces your own component, or hides the add-on's.

The library is made of ordinary FreeCAD files: *components.FCStd* in the add-on, and any file you put into
`SnapFitCase/Components` in FreeCAD's user data folder (the tooltip of the list shows the whole path). Each sketch in them is a component:

- Its label is the name in the list, and its origin the component's middle. X and Y are as seen from outside.
- Its properties in the groups *Opening* and *Circles* are the settings, such as **Longest post** for a display:
  how far its front is above its board. *About* is what the panel tells about it. A sketch without these properties works too, as plain openings.
- *To Board* is for components on the edge of the case's board, like the USB sockets: the distance from the middle up to the board.

| Component | Size without gaps, mm | From |
|---|---|---|
| USB-C, Micro USB, Mini USB, USB-A socket | 8.94 x 3.16, 7.8 x 2.7, 7.7 x 4, 14.5 x 7.12 | Drawings of GCT USB4215, USB3075, USB2066, USB1046 |
| USB-C, Micro USB, whole plug | 12.35 x 6.5, 10.6 x 8.5 | *Not checked against a drawing* |
| LED 3 mm, 5 mm, 5 x 2 mm | | Kingbright drawings |
| Light behind a thin skin | 5, 5 x 2 | Change to taste |
| Vent, round or rectangular | 20, 30 x 15 | A grill; change to taste |
| Button on the board | 3.5 | Omron B3F |
| Button or switch with 12 or 16 mm thread | 12, 16 | Thread size; *the part's own drawing may ask for more* |
| Rotary encoder, 7 mm bushing (EC11 type) | 7 | Bourns PEC11R |
| Rotary encoder, 9 mm bushing and lug | 9, and 3 for the lug | Bourns PEC16 |
| Rotary encoder on the board, 6 mm shaft | 6 | Bourns PEC11R |
| OLED 0.91", 0.96", 1.3"; TFT 1.3", 2.8" by Adafruit | screen and holes | Adafruit's board files, newest version |
| OLED 0.96" with 4 pins | 21.74 x 10.86, holes 23.5 x 23.8 | GoldenMorning GME12864-11 |
| LCD 16 x 2, 20 x 4 characters | 71.2 x 25.2, 98 x 42 (metal frame) | DisplayModule DM-LCD1602-410, Powertip PC2004-A |

The nut of an encoder clamps the wall, so check that its bushing is long enough: 5 or 7 mm for the PEC11R, less 2.5 mm for
nut and washer.

Similar-looking parts differ, above all displays from other makers, so measure yours first. Use the *whole
plug* components when the wall is so thick, or the socket so far inside, that the plug itself has to go into the wall.
The posts are for self-tapping screws, as there is rarely room for inserts beside a display.

## Component holders

![A small display and a sensor in snaps, on the bottom and on a side wall](docs/component-holder.png)

For a screen, a sensor or anything else that you have as a solid in the document, for example from a STEP file, the add-on designs what holds it:

1. Select the flat face of the component that goes on the wall. Then, with Ctrl, select a wall of the Base or Lid, inside or outside, or one of its planes.
2. Click **Component holder**.

The case shows a copy of the component in its place; your original stays as it is. The copy starts at the place on the wall that is nearest to the
original, and at least 5 mm from the edges. Up stays up, and a component that is a little askew is put straight. *Move sideways*, *Move up* and *Turn* change that. All of it follows when the component or the case changes.

| Held by | Result |
|---|---|
| Snaps | Arms on two opposite sides reach over the component's back edge, up to 0.6 mm. They have slopes on both sides, so you can also take it out again. If the component is too thin for two, one becomes a fixed hook |
| A hook and a snap | Put the component under the hook first, then press the other side in |
| Screwed bracket | A bar across the back, on two posts with heat-set inserts or self-tapping screws. For heavy parts, and for those with round backs or very thin ones |

- **Around it** are stops, so that it cannot slide. Snaps and stops go where the component's side is even, not in front of a connector that sticks out.
  To keep other places free, for a plug that goes in from the side, for example, select those faces of the component as well, after the first one.
- **Thin components**: an arm must be about 5 to 8 mm long to bend enough, depending on the nozzle, and it is only as long as the component is thick. If that is too little, a note tells
  which *Gap to the wall* would do. With a gap the component rests on small feet below its edges, which also makes room for solder joints.
- **Opening**: whatever is in front of the selected face, such as the cap of a gas sensor on its board, gets a hole through the wall. For a display, choose *Window at the selected face*.
  For a grill, a glued pane or another shape, use [Openings](#openings) with a sketch.
- On a side wall the snaps are always left and right, with a slope below them, and everything prints without supports.
- An imported model with several bodies is taken as a whole if they are in one group; switch *With all of its group* off for the selected body alone.
- Notes tell if the component runs into something, if there is too little room behind it to put it in, or if a stop does not fit.
- The bracket is a body of its own. The copy of the component is not exported for printing.

## Rain covers

![A cover that follows its entity; one with a hat, lip and snaps](docs/rain-cover.png)

Select a part or an assembly (in the tree; a click in the 3D view selects a single part) and click **Rain cover**. To slide it on in some
other direction, select a straight edge or a line in a sketch as well, before or after the part. The
cover is the smallest shell around it that can be slid on, and follows its changes:

- It never gets narrower towards the open end, and has no hollows on the outside: next to an L-shaped entity there is empty space.
- Where the entity is narrower higher up, the cover gets narrower too, with slopes of at most 45 degrees.
- Round entities get a cover with many flat sides.
- Parts that are hidden in an assembly are left out.

| Rain cover | Meaning |
|---|---|
| Direction | From above, or along a line: select a straight edge or a sketch and click *Use selected line*, or select it together with the entity. *Slide on from the other side* turns it around |
| Coverage | As a percentage of the height along the direction, or the height that is covered from the top, or that stays open at the bottom |
| Least clearance | Between the walls and the entity. The top rests on the entity |
| Fit | *Loose:* rests on top. *Friction:* the ribs are too narrow by the *grip* on each side. *Snap:* teeth on springy tabs |
| Ribs | Thin upright ribs that almost touch the entity, at the fit clearance, so that the cover does not rattle |
| Snap count, width, depth | In opposite pairs, on the longest sides first. A side needs a flat, or slightly curved, place near the lower edge |
| Cut slots for the snaps | If the cover does not reach the bottom. See below |
| Hat | Round disks that slope at 45 degrees. Its height follows from the number of disks, the overhang and the diameter of the flat top. They are hollow, with walls of two nozzle widths unless you change it |
| Lip | The lower edge curves outwards |
| Cover the gaps beside the snaps | With a lip and snaps: a small roof with its own lip over each snap, so that no rain gets in through the gaps beside it. On by default |

With full coverage, snaps go under the bottom of the entity, so the cover reaches about 3 mm lower and the entity cannot stand flat
on a table with the cover on. With less, they need something to hold on to: **Cut slots** makes a copy of the parts that they reach, with slots. It is
in the cover's group, as *Parts with slots for the snaps*, and is hidden at first because it is in the same place as the originals. Print it
instead of them; the originals do not change. Without it, choose the coverage so that the snaps meet a groove or edge that is there
already. A warning tells if they do not.

Print the cover standing on its top, or on the flat top of its hat. A hat is open below, so that
it needs no supports; the entity then rests on two ribs inside the hat instead of on a roof.

## Open and close it in FreeCAD

Double-click *Case* or *Battery case* (the assembly) in the tree, then drag the parts with the mouse:

- **Snap tabs:** the lid slides up, and stops when closed.
- **Separate clips:** each clip slides off along the wall, and stops when seated. The lid slides up.
- **Hinge and latches:** each latch turns on its screw, and the lid turns open on its hinge.
- **Other closures, and battery cases:** the lid lifts, slides or turns open, depending on the closure.

Joints do not know about collisions, so FreeCAD lets you open the lid with the clips or latches
still closed. Changing the case closes it again.

Scripts that create or change a case should call `freecad.snapfitcase.arrange.update(doc)` instead of
`doc.recompute()`, so that clips and latches are added as needed.

## Print

**Export for printing...** saves the parts of the selected case (or cover), or of all in the document if none is selected, as a 3MF file:

- Every part lies on its right side, side by side with the others. Use your slicer's *Arrange* if they do not fit on your bed.
- Every part is an object of its own. What is printed in one piece, such as a draw latch with its ring, is one object.
- There are as many clips, latches and spacers as the case needs. Brackets, clamps, plugs and antenna jigs on its walls are included, and so are your own
  changes to the bodies. The board, batteries, screws, and parts that the case does not use, are not.
- With several cases, each part has the name of its case before its own. A case with an error is left out, and you are told so.
- Soft parts, the gasket, seals and plugs, go into a second file, which is asked for after the first, because they need another filament.

No supports are needed: overhangs are at most 45 degrees, apart from the short roofs of
the latch nut pockets, short bridges over the screw holes if *Teardrop holes* is off, and the
roofs of nut pockets and sunk socket caps in battery cases.

| Part | Material | Orientation |
|---|---|---|
| Base | PETG | Floor on the bed, also if the case stands on its lid |
| Battery tray | PETG | Floor on the bed |
| Spacers | PETG | Standing |
| Lid | PETG | Top on the bed (flip it); the cover of a drawer stands on its closed end |
| Clip | PETG | As modelled, standing on its end; print one per position (see *Tab Count*) |
| Latch | PETG | As modelled, lying on its side; print one per position |
| Draw latch | PETG | The hidden *Draw latch (to print)*, as modelled; print one per position |
| Rain cover | PETG | Top, or top of the hat, on the bed (flip it) |
| Gasket | TPU | As modelled, flat side down |

Print a small test case first to tune **Fit clearance**: raise it if parts bind, lower it if
they are loose. If the snap is too weak or strong, change **Snap engagement**.

Snap tabs open by pushing up on the skirt's lower edge, one side at a time. Clips slide on
along the wall and wedge tight; push them back the same way to release. Push the pad of a spring catch in to open it. To open a
flat latch, put a fingertip behind its free end and pull; one with a lip opens by pulling the lip outward.

## Lip

Without a gasket, a lip on the inner edge of the base's rim goes into a recess in the lid's wall. It
centres the lid and covers the gap, and takes no room inside the case.

![The base with its lip, the lid with the recess, and both closed](docs/lip.png)

- The lip and what is left of the lid's wall beside it are each at least one line wide, so it needs a side
  wall of two lines plus the fit clearance. A thin lid makes it lower.
- Under a hinged lid it ends about 12 mm before the hinge, or the lid could not turn. It also leaves room for snaps inside the wall. The recess ends there too,
  which keeps the lid from being pulled forward off its hinge.
- With a gasket there is no room for it.
- A lid with the hinge style *Slots* and outside snaps is also kept from sliding forward by small stops on the base, in front of the
  lid's wall on both sides of each snap.

## Edges

![A fillet with latches, a chamfer with inside screws, and both on a sliding lid](docs/edges.png)

*Base edge* and *Lid edge* are the outside edges around the bottom and the top. Each is *Sharp*, a *Fillet* or a *Chamfer*, with its
own size: the radius, or the width and height of the chamfer. For the upright edges see *Corner radius*.

- The inside stays as it is, so the size is limited to what leaves about two lines between the edge and the hollow, and one beside
  a screw head. A note says when it is. Thicker walls allow more.
- Where a hinge, a latch or a post for a screw stands out at that height, the edge stops beside it.
- Both edges are on the printer's bed. A chamfer prints cleanly; the lowest layers of a fillet step out further than 45 degrees, which is hardly
  visible on a small one.
- With a sliding lid, the lid edge goes around the base's walls and the lid together. With a drawer, both are on the cover.

## Limits

- The gasket is for splashes, not immersion.
- The gasket's sealing lip needs a wall of about 3 nozzle widths. Up to about 4 it is short and
  stiffer, with a warning; below 3 the gasket is a plain flat ring.
- A small lip on the inner edge of the base's rim holds the gasket in place, if the wall is wide
  enough. Stretch the gasket around it.
- The gasket is drawn as printed, so its lip overlaps the lid in the assembly view.
- Holes inside the outline are ignored, except for mounting holes of a board in the same sketch.
- Ellipses and splines are replaced by arcs within 0.02 mm.
- "Clip 2", "Latch 2" and so on in the tree are links to the first one, so there is one body to print.

## Code

[docs/SPEC.md](docs/SPEC.md) is the specification: requirements, the rules that all shapes follow, and how the code is divided.
In `freecad/snapfitcase/`:

- `geometry/`: numbers and outlines in, solids out, without documents. Its `__init__.py` lists the modules, in the groups `basics`, `closures`, `contents`, `on_walls` and `cover`.
- The document objects: `sketch_case.py`, `rain_cover.py`, `openings.py` and `component_holder.py`; `presets.py` makes openings from the component library, which `library.py` reads and writes.
- What they share: `case.py` (their base classes), `parameters.py`, `closures.py` and `battery_cells.py` (parameters for these), `source.py` (reading sketches), `wall_features.py` (openings
  and holders), `assembly.py` (bodies), `joints.py` (moving parts), `faces.py` (planes to sketch on), `arrange.py` (what follows after a recompute), `naming.py` and `names.py` (stable
  names for faces and edges).
- `picking.py` and `supports.py`: what was selected, and where on a wall something goes. `printing.py`: the export.
- `commands.py`, `panels.py`, `views.py`: the buttons, the panels and the tree; `arranger.py` finishes what was changed outside the panels. `preferences.py`, `preference_page.py`: the user's own defaults, and the page to set them.

## Tests

They end with *ALL OK*, or the number of failures and an exit code. What they share is in `tests/helpers.py`.

    python3 tests/test_layers.py         # which modules use which; without FreeCAD
    freecadcmd tests/test_geometry.py    # CASES=rect,ell VARIANTS=snap,clips to limit
    freecadcmd tests/test_closures.py    # CASES=rect,ell VARIANTS=slide,drawer to limit
    freecadcmd tests/test_document.py    # PART=basics to limit
    freecadcmd tests/test_battery.py     # CLOSURE=0,1 VARIANTS=aa1,c6 to limit
    freecadcmd tests/test_board.py       # VARIANTS=usual,hooks to limit
    freecadcmd tests/test_upright.py     # VARIANTS=usual,low to limit
    freecadcmd tests/test_alone.py       # a board without batteries
    freecadcmd tests/test_limits.py      # sizes far from the usual ones; PART=lips,gaskets to limit
    freecadcmd tests/test_combined.py    # WHAT=empty,tray CLOSURES=snaps,slide to limit
    freecadcmd tests/test_beside.py      # VARIANTS=one,two to limit
    freecadcmd tests/test_edges.py       # PART=outlines,cells,boards,limits,posts, ONLY=rect/snap or SHARE=0/4 to limit
    freecadcmd tests/test_openings.py    # PART=walls,grills,posts,lowest,behind,holders,antennas,snapped,plugs,flat_plugs,limits to limit
    freecadcmd tests/test_component.py   # WALLS=Bottom,Front THINGS=screen,gas PART=walls or special to limit
    freecadcmd tests/test_printing.py    # PART=closures,styles,boards,loose,covers,files, FIRST=0 EVERY=3 to limit
    freecadcmd tests/test_rain_cover.py  # ENTITIES=box,sphere to limit
    freecad tests/test_gui.py            # drives the real panel, then exits; PART=outline, sketches, batteries, closures, boards, openings, presets, holders, covers, export, undo, defaults or handling
    freecad tests/test_drag.py           # drags parts; WHICH=snap, clips, latch, spring, slide, hinge, slots, pins, beside or below

## AI disclosure

All of this was coded with [Claude Code](https://claude.com/claude-code). The design is human, but there has been only very minimal human review of
the code.

## Acknowledgements

- [Design for 3D-Printing](https://blog.rahix.de/design-for-3d-printing/) by Rahix, and the
  [Fused Filament Design](https://github.com/Rahix/FusedFilamentDesign) add-on for FreeCAD: the
  [bridges over nut sockets and sunk screw heads](https://blog.rahix.de/design-for-3d-printing/#the-overhanging-counterbore-trick), which leave the
  screw hole open without support, and [teardrop holes](https://blog.rahix.de/design-for-3d-printing/#horizontal-holes).
- The draw latch is inspired by [this one on Printables](https://www.printables.com/model/189696-draw-latch);
  the original is, as far as we know, [this one on Thingiverse](https://www.thingiverse.com/thing:3969571).

These are ideas only: no code or models were copied.

## License

MIT, see [LICENSE](LICENSE).
