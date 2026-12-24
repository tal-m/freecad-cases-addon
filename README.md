# freecad-case-addon

A FreeCAD addon for making 3d-printable snap-fit enclosures

Turns a closed flat outline into a two-part, 3D-printable case. The outline is the *inside*
of the case. Everything updates when the outline or a parameter changes.

Developed and tested with FreeCAD 26.3.

![Cross-sections through both closures](docs/sections.png)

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
| Closure type | *Snap tabs*, or *Separate clips* that slide on and clamp harder |
| Tab or clip width, spacing | Narrower tabs are used automatically on tight curves |
| Snap engagement | How far the snap catches; more holds harder. Follows the nozzle by default |

## Print

No supports are needed; no overhang is steeper than 45 degrees.

| Part | Material | Orientation |
|---|---|---|
| Base | PETG | Floor on the bed |
| Lid | PETG | Top on the bed (flip it) |
| Clip | PETG | As modelled, standing on its end; print one per position (see *Tab Count*) |
| Gasket | TPU | As modelled, flat side down |

Print a small test case first to tune **Fit clearance**: raise it if parts bind, lower it if
they are loose. If the snap is too weak or strong, change **Snap engagement**.

Snap tabs open by pushing up on the skirt's lower edge, one side at a time. Clips slide on
along the wall and wedge tight; push them back the same way to release.

## Limits

- The gasket is for splashes, not immersion.
- The gasket is drawn as printed, so its lip overlaps the lid in the assembly view.
- Holes inside the outline are ignored.
- Ellipses and splines are replaced by arcs within 0.02 mm.
- "Other clips" in the tree only displays the clip at its other positions.

## Tests

    freecadcmd tests/test_geometry.py    # CASES=rect,ell VARIANTS=snap,clips to limit
    freecadcmd tests/test_document.py    # PART=basics to limit
    freecad tests/test_gui.py            # drives the real panel, then exits

## License

MIT, see [LICENSE](LICENSE).
