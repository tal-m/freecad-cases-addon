# freecad-case-addon

A FreeCAD addon for making 3d-printable snap-fit enclosures

Turns a closed flat outline into a two-part, 3D-printable case. The outline is the *inside*
of the case. Everything updates when the outline or a parameter changes.

Developed and tested with FreeCAD 26.3.

![Snap tabs and separate clips](docs/sections.png)

![Hooks and latches](docs/latch.png)

![Flat latch style](docs/latch-flat.png)

## Install

Clone this repository, then copy or link it into FreeCAD's `Mod` folder and restart FreeCAD. On Linux:

    mkdir -p ~/.local/share/FreeCAD/v26-3/Mod
    ln -s "$PWD" ~/.local/share/FreeCAD/v26-3/Mod/SnapFitCase

## Use

1. Select a sketch, a flat face, or closed edges.
2. In the **Snap-fit Case** workbench, click **Snap-fit case**.
3. Set the parameters. The model updates as you type.

To edit later, double-click **Case parameters** in the tree, or use its Data tab.
Click the *fx* button in any field, or type `=`, to enter a formula such as
`Outline.Constraints.Width / 2` or `TotalHeight * 0.4`.

Base, Lid, Gasket and Clip are ordinary PartDesign bodies, so you can add holes, posts or text
after the generated feature. Attach those sketches to the body's origin planes, not to
generated faces, so they stay put when the case changes.

## Parameters

| Parameter | Meaning |
|---|---|
| Total height | Height of the enclosed volume above the source plane |
| Split height | Where the case splits, above the source plane |
| Side wall, bottom, top thickness | Wall thicknesses, added outside the enclosed volume |
| Gasket thickness | Thickness when closed; 0 means no gasket |
| Nozzle diameter, layer height | Used to size walls, tabs and the gasket lip |
| Fit clearance | Gap per side between mating parts |
| Closure type | *Snap tabs*; *Separate clips* that slide on and clamp harder; or *Hooks and latches* |
| Tab, clip or hook width, spacing | Narrower tabs are used automatically on tight curves |
| Snap engagement | How far a snap or latch flexes to close; more holds harder. Follows the nozzle by default |
| Hinge side | *Hooks and latches:* 0 puts the hooks on the longest suitable side, 1 on the next, and so on |
| Number of latches | *Hooks and latches:* how many latches opposite the hooks |
| Latch style | *Hooks and latches:* *Pull lip* sticks out for an easy grip; *Flat* is level with its mounts and a little longer |
| Screw diameter, length | *Hooks and latches:* length is without the head, and sets the latch width |
| Nut clearance | *Hooks and latches:* gap per side around the nuts. Follows the fit clearance by default |
| Teardrop holes | *Hooks and latches:* screw holes come to a 45 degree point in each part's printing direction, and nut pockets have a corner there. Turn off for short bridges instead |

## Hooks and latches

The back of the lid tilts in under ledges on the base; the front is held by latches. The lid
comes off completely when opened.

Each latch needs **two screws and two nuts**: the latch turns on the one in the lid and clicks
under the one in the base. The *Hardware* property lists what to buy. Plain nuts sit flush in
their pockets when the screw length is as entered. Tighten the screws only until snug; the latch
must turn freely. A drop of thread locker keeps the nuts in place.

## Open and close it in FreeCAD

Double-click *Snap-fit case* in the tree, then drag the parts with the mouse:

- **Snap tabs:** the lid slides up, and stops when closed.
- **Separate clips:** each clip slides off along the wall, and stops when seated. The lid slides up.
- **Hooks and latches:** each latch turns on its screw, and the lid turns open on the hooks.

Joints do not know about collisions, so FreeCAD lets you open the lid with the clips or latches
still closed. Changing the case closes it again.

Scripts that create or change a case should call `freecad.snapfitcase.case.update(doc)` instead of
`doc.recompute()`, so that clips and latches are added as needed.

## Print

No supports are needed: overhangs are at most 45 degrees, apart from the short roofs of
the latch nut pockets, and short bridges over the screw holes if *Teardrop holes* is off.

| Part | Material | Orientation |
|---|---|---|
| Base | PETG | Floor on the bed |
| Lid | PETG | Top on the bed (flip it) |
| Clip | PETG | As modelled, standing on its end; print one per position (see *Tab Count*) |
| Latch | PETG | As modelled, lying on its side; print one per position |
| Gasket | TPU | As modelled, flat side down |

Print a small test case first to tune **Fit clearance**: raise it if parts bind, lower it if
they are loose. If the snap is too weak or strong, change **Snap engagement**.

Snap tabs open by pushing up on the skirt's lower edge, one side at a time. Clips slide on
along the wall and wedge tight; push them back the same way to release. Latches open by pulling
the lip at the bottom outward; for flat ones, put a fingertip behind the lower end and pull.

## Limits

- The gasket is for splashes, not immersion.
- The gasket's sealing lip needs a wall of about 3 nozzle widths. Up to about 4 it is short and
  stiffer, with a warning; below 3 the gasket is a plain flat ring.
- A small lip on the inner edge of the base's rim holds the gasket in place, if the wall is wide
  enough. Stretch the gasket around it.
- The gasket is drawn as printed, so its lip overlaps the lid in the assembly view.
- Holes inside the outline are ignored.
- Ellipses and splines are replaced by arcs within 0.02 mm.
- "Clip 2", "Latch 2" and so on in the tree are links to the first one, so there is one body to print.

## Tests

    freecadcmd tests/test_geometry.py    # CASES=rect,ell VARIANTS=snap,clips to limit
    freecadcmd tests/test_document.py    # PART=basics to limit
    freecad tests/test_gui.py            # drives the real panel, then exits
    freecad tests/test_drag.py           # drags parts with the mouse; WHICH=snap, clips or latch

## License

MIT, see [LICENSE](LICENSE).
