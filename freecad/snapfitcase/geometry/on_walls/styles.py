# SPDX-License-Identifier: MIT
"""What becomes of a closed shape in the sketch: an opening of some style, with this face, through a wall of this thickness."""

import FreeCAD as App

from ..basics.solids import UP, V, need, thin_wall, turned
from . import grill as grills
from . import plug as plugs
from .walls import EPS, grown, root_of, solid_between


def opened(site, face, wall):
    site.cuts.append(solid_between(face, -EPS, wall + EPS))


def bevelled(site, face, wall):
    p = site.p
    most = wall - max(p.nozzle, 2 * p.layer)
    need(most > 0, "The wall is too thin for a bevel.")
    bevel = site.result.chosen["bevel"] = min(p.bevel or (site.posts.widest_bevel(face, most) if site.posts else most), most)
    if p.bevel > most + 1e-6:
        site.warn(f"The bevel is limited to {most:.2f} mm by the wall.")
    site.cuts += [solid_between(face, -EPS, bevel, bevel + EPS, 0), solid_between(face, bevel - EPS, wall + EPS)]


def skin(site, face, wall):
    p = site.p
    least = p.nozzle if site.upright else p.layer
    skin = site.result.chosen["skin"] = max(p.skin, least) if p.skin else (p.nozzle if site.upright else 2 * p.layer)
    if skin > p.skin + 0.005 and p.skin:
        site.warn(f"The skin cannot be {p.skin:g} mm; {least:g} mm is the least that prints, {'one line' if site.upright else 'one layer'}.")
    need(skin < wall - 1e-6, f"The wall is only {wall:.2f} mm thick, so a skin of {skin:.2f} mm changes nothing.")
    site.cuts.append(site.pocket(face, skin, wall + EPS))


def grill(site, face, wall):
    p = site.p
    need(p.gap > 0, "The gaps of a grill must be more than zero.")
    bar = site.result.chosen["bar"] = max(p.bar, p.nozzle) if p.bar else thin_wall(p.nozzle)
    if bar < 2 * p.nozzle - 1e-6:
        site.warn(f"Bars of {bar:g} mm are weak; {2 * p.nozzle:g} mm or more would be better.")
    # Bars in a side wall stand upright, to print well, and elsewhere they run the short way.
    box = face.BoundBox
    up = V(site.rising.x, site.rising.y) if site.upright else V(0, 1) if box.XLength >= box.YLength else V(1, 0)
    turn = App.Placement(V(), App.Rotation(V(0, 1), up))
    site.cuts += [solid_between(hole, -EPS, wall + EPS) for hole in grills.holes(face, turn, p.pattern, p.gap, bar)]


def window(site, face, wall):
    p, lip = site.p, site.thinnest
    need(p.pane > 0 and p.ledge > 0, "The pane and its ledge must be more than zero.")
    deep, around = lip + p.pane, p.ledge + p.clearance
    if deep > wall + 0.01:  # a frame inside, on a slope of 45 degrees
        out = around + (p.pane if site.upright else 0.0) + thin_wall(p.nozzle)
        low = root_of(wall)
        site.adds.append(solid_between(face, low, deep, out + deep - low, out))
    else:
        deep = wall
    pocket = site.pocket(face, lip, deep + EPS, around)
    site.cuts += [solid_between(face, -EPS, deep + EPS), pocket]
    if site.holes:  # the pane has to get past the posts
        site.paths.append(solid_between(face, deep, max(deep, site.thick + site.length) + 1, around, around))
        site.cuts.append(site.paths[-1])
    pane = solid_between(face, lip, lip + p.pane, p.ledge, p.ledge)
    if pane.common(pocket).Volume < pane.Volume - 0.01:
        site.warn("The pane does not fit so close to the edge of the case.")
    box = face.BoundBox
    site.panes.append(f"{box.XLength + 2 * p.ledge:.1f} x {box.YLength + 2 * p.ledge:.1f} x {p.pane:g} mm")


def plug(site, face, wall):
    p = site.p
    make, there = (plugs.build, site.levelled) if site.upright else (plugs.build_flat, App.Placement())
    back = there.inverse()
    need(p.play >= 0, "The clearance of a plug cannot be negative.")
    slot, way = (turned(grown(face, by), back) for by in (0, p.play))
    made = make(turned(site.body, back), slot, way, wall, p.nozzle, p.layer, p.play, p.slit)
    site.adds.append(turned(made.holder, there))
    site.cuts += [turned(cut, there) for cut in made.cuts]
    site.gaps = [turned(made.notch, there)]
    site.free.append(("The plug", turned(made.flange, there)))
    site.result.bracket = turned(made.plug, site.inward * there)
    site.result.bed = site.inward.Rotation.multVec(UP)
