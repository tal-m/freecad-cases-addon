# SPDX-License-Identifier: MIT
"""What has to happen after a recompute, which cannot add or remove objects, nor tell a case about what depends on it.

In the GUI this happens by itself; scripts call update()."""

import itertools
import math

import FreeCAD as App
import Part

from . import joints, wall_features
from .case import Case, all_of
from .geometry.basics.solids import FAR, UP
from .geometry.on_walls.site import ANTENNA
from .openings import Openings
from .rain_cover import RainCover
from .sketch_case import SketchCase
from .wall_features import WallFeature

ROUNDS = 5  # a change may need others: an opening moves a rib, and then has room for its plug
SAME_ROOM = 0.02
SAME_SHARE, SAME_DISTANCE = 0.003, 0.5  # of a cover around an antenna


def update(doc):
    """Recompute and arrange everything."""
    doc.recompute()
    for _round in range(ROUNDS):
        if not arrange_all(doc):
            break
        doc.recompute()


def arrange_all(doc):
    """Match everything to the cases in the document; whether anything changed, and another recompute is needed."""
    return any([_follow_sketches(doc), *[joints.arrange(case) for case in all_of(doc, Case)], wall_features.arrange_loose(doc), _tell_rooms(doc), _tell_covers(doc)])


def _follow_sketches(doc):
    """Change the layout of cases whose sketches were turned; whether there were any."""
    return any([case.Proxy.follow_sketches(case) for case in all_of(doc, SketchCase)])


def _tell_rooms(doc):
    """Tell each case with a tray where openings and holders are, so that nothing that holds the tray is there; whether that has changed.

    These depend on the case, so it cannot look at them itself."""
    changed = False
    for case in [o for o in doc.Objects if "KeepClear" in o.PropertiesList]:
        rooms = [o.Room for o in all_of(doc, WallFeature) if o.Case == case]
        wanted = [q for room in rooms for q in room] if case.Proxy.uses(case, "Tray") else []
        known = case.KeepClear
        if len(wanted) != len(known) or any((a - b).Length > SAME_ROOM for a, b in zip(wanted, known)):
            case.KeepClear = wanted
            changed = True
    return changed


def _tell_covers(doc):
    """Tell each antenna about the rain cover around it, which changes its frequency; whether that has changed.

    The cover depends on the case with the antenna, so the antenna cannot look at it itself."""
    changed = False
    covers = [o for o in all_of(doc, RainCover) if o.Entity and o.isValid()]
    for obj in [o for o in all_of(doc, Openings) if o.CirclesAre == ANTENNA and o.CoilAxis]:
        around = [q for q in covers if obj.Case in q.Entity.OutListRecursive]
        share, distance = _cover_around([obj.Case.Frame.multVec(q) for q in obj.CoilAxis], around)
        if abs(share - obj.Cover.x) > SAME_SHARE or abs(distance - obj.Cover.y) > SAME_DISTANCE:
            obj.Cover = App.Vector(share, distance)
            changed = True
    return changed


def _cover_around(axis, covers):
    """(share, distance) of the walls of rain covers around the axis of a coil, see antenna_tuning.Cover."""
    start, end = axis
    turn = App.Rotation(UP, end - start)
    share, distances, lines = 0.0, [], []
    for height, i in itertools.product((0.1, 0.5, 0.9), range(16)):
        at = start + (end - start) * height
        lines.append(Part.makeLine(at, at + turn.multVec(App.Rotation(UP, 22.5 * i).multVec(App.Vector(1, 0, 0))) * FAR))
    rays, up = Part.makeCompound(lines), turn.multVec(UP)
    for cover in covers:
        shape = cover.CoverShape.copy()
        shape.Placement = cover.Frame * shape.Placement
        for edge in shape.common(rays).Edges:  # together, which is much faster than one by one
            near, far = sorted((q.Point - start).cross(up).Length for q in edge.Vertexes)
            if near > 0.1:
                share += math.log(far / near) / len(lines)
                distances.append(near)
    return share, sum(distances) / len(distances) if distances else 0.0
