# SPDX-License-Identifier: MIT
"""Fillets and chamfers around the bottom and the top of a finished case.

They are cut around the walls only: where the mounts of a hinge or latch, or posts for screws, stand out
from the wall at that height, the edge stays as it is.
"""

import math
from dataclasses import dataclass

import FreeCAD as App
import Part

from .outline import Outline
from .solids import V, block, finished, round_down, upside_down, without

FILLET, CHAMFER = "Fillet", "Chamfer"
LEAST = 0.2  # smaller ones are left out
EARS = 30.0  # further than anything stands out from a wall


@dataclass(frozen=True)
class Edge:
    kind: str
    size: float

    def inset(self, z, size):
        """How far the wall is moved in at this height above the bed."""
        return size - z if self.kind == CHAMFER else size - math.sqrt(max(0.0, size**2 - (size - z) ** 2))


def trim(result, p, walls=None, lid_walls=None, ears=(), sliding=False, drawer=False, lid_side=None):
    """Cut both edges into the parts of a Result.  p: has their sizes, and those of the walls.

    walls, lid_walls: Outlines of the outside, where it is known; ears: Tabs where something stands out from it;
    lid_side: thickness of the lid's walls, if not a side wall"""
    lid_side = lid_side or p.side
    lids = [name for name in ("lid", "battery_lid") if getattr(result, name, None) and getattr(result, name).Volume > 1.01]
    footprint = walls or _footprint(result.base, _bed(result.base), ears) if p.top_edge and lids else None
    if p.bottom_edge:
        for name in ["lid"] if drawer else ["base"]:  # a drawer's cover is below it as well
            _cut(result, [name], False, p.bottom_edge, None if drawer else walls, ears, (lid_side, lid_side) if drawer else (p.side, p.bottom), p)
    if p.top_edge and lids:
        if sliding:  # the lid lies between the walls of the base, which are as high
            _cut(result, ["base", "lid"], True, p.top_edge, footprint, ears, (math.inf, math.inf), p, result.rim_beside_lid - p.nozzle)
        else:
            for name in lids:
                _cut(result, [name], True, p.top_edge, lid_walls if name == "lid" else None, ears, (lid_side, p.top), p)
            if not drawer:  # whose front ends the cover
                _cut_beside(result, footprint, p.top_edge, ears, p)


def _cut_beside(result, walls, edge, ears, p):
    """The same edge as on the lid for what the base has beside it, such as the wall behind a lid on slots."""
    if "Top" not in result.trimmed:
        return
    low, top = result.trimmed["Top"]
    if result.base.BoundBox.ZMax > low and result.base.common(walls.prism(0, low, top)).Volume > 0.01:
        _cut(result, ["base"], True, Edge(edge.kind, top - low), walls, ears, (math.inf, math.inf), p, bed=-top)


def _cut(result, names, top, edge, walls, ears, thick, p, most=math.inf, bed=None):
    turn = upside_down if top else lambda shape: shape
    parts = [turn(getattr(result, name)) for name in names]
    bed = min(_bed(part) for part in parts) if bed is None else bed
    walls = walls or _footprint(parts[0], bed, ears)
    size = min(edge.size, most, _limit(edge, *thick, 2 * p.nozzle), 0.6 * max(part.BoundBox.ZMax - bed for part in parts))
    outer = walls.face.OuterWire
    for part in parts if math.isfinite(thick[1]) else ():
        holes = [w for f in _level_faces(part, bed) for w in f.Wires if not w.isSame(f.OuterWire)]
        size = min([size] + [outer.distToShape(w)[0] - p.nozzle for w in holes if walls.face.isInside(w.Vertexes[0].Point, 1e-6, True)])
    size, keep = _beside_ears(parts, walls, bed, size)
    where = "top" if top else "bottom"
    if size < min(edge.size, LEAST) - 1e-6:
        result.warnings.append(f"There is no room for a {edge.kind.lower()} around the {where}.")
        return
    if size < edge.size - 1e-6:
        size = max(LEAST, round_down(size, 20))
        result.warnings.append(
            f"The {edge.kind.lower()} around the {where} is limited to {size:g} mm, or too little would be left of the walls or beside the screws."
        )
    tool = without(walls.prism(0, bed, bed + size).cut(_shaped(walls, bed, edge, size, p.layer / 2)), keep)
    for name, part in zip(names, parts):
        setattr(result, name, finished(turn(part.cut(tool)), name.replace("_", " ")))
    end = "Bottom" if not top else "BatteryTop" if names == ["battery_lid"] else "Top"
    result.trimmed[end] = (-bed - size, -bed) if top else (bed, bed + size)


def _limit(edge, side, plate, least):
    """The largest size that leaves this much between the edge and the corner of the hollow."""
    if math.isinf(side):
        return math.inf
    least = min(least, side, plate)
    if edge.kind == CHAMFER:
        return side + plate - least * math.sqrt(2)
    size = max(side, plate)
    left = lambda r: r - math.hypot(max(0.0, r - side), max(0.0, r - plate))
    while size < 50 and left(size + 0.05) >= least:
        size += 0.05
    return size


def _level_faces(part, bed):
    return [f for f in part.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.BoundBox.ZMax < bed + 1e-4]


def _bed(part):
    return min(f.CenterOfMass.z for f in part.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).z < -0.999)


def _footprint(part, bed, ears):
    """The Outline of what is on the bed, without what stands out from the walls."""
    face = Part.Face(max(_level_faces(part, bed), key=lambda f: Part.Face(f.OuterWire).Area).OuterWire)
    for t in ears:
        ear = block(-t.width / 2 - 12, t.width / 2 + 12, -EARS, 0, -EARS, EARS)
        ear.Placement = App.Placement(V(0, 0, bed), App.Rotation()) * t.placement
        face = max(face.cut(ear).Faces, key=lambda f: f.Area)
    outline = Outline(face.OuterWire.copy())
    outline.face.translate(V(0, 0, -outline.face.BoundBox.ZMin))
    return outline


def _beside_ears(parts, walls, bed, size):
    """(size, blocks where the edge stays): something that goes all around, like the skirt of a lid, limits the size."""
    keep = []
    if size <= 0:
        return size, keep
    middle, around = walls.face.BoundBox.Center, walls.face.BoundBox
    slab = block(around.XMin - EARS, around.XMax + EARS, around.YMin - EARS, around.YMax + EARS, bed - 1, bed + size)
    for part in parts:
        for ear in part.common(slab).cut(walls.prism(0, bed - 1, bed + size + 1)).Solids:
            box = ear.BoundBox
            if ear.Volume < 1e-3:
                continue
            if box.XMin < middle.x < box.XMax and box.YMin < middle.y < box.YMax:
                size = min(size, box.ZMin - bed)
            else:
                more = size + 0.1
                keep.append(block(box.XMin - more, box.XMax + more, box.YMin - more, box.YMax + more, bed - 1, bed + size + 1))
    return size, keep


def _shaped(walls, bed, edge, size, step):
    """A slab of this height with the edge around its lower side."""
    whole = walls.prism(0, bed, bed + size + 1)
    # Round corners that are smaller than the edge are cut from one around sharp corners.
    sharp = walls.sharpened(size + 0.05)
    solid = sharp.prism(0, bed, bed + size + 1)
    rim = [e for e in solid.Edges if e.BoundBox.ZMax < bed + 1e-4]
    try:
        made = (solid.makeChamfer if edge.kind == CHAMFER else solid.makeFillet)(size, rim)
        wanted = _volume(sharp, edge, size)
        if made.isValid() and abs(solid.Volume - made.Volume - wanted) < 0.03 * wanted:
            return made if sharp is walls else made.common(whole)
    except Exception:
        pass  # then in steps, which is what a sliced slope is anyway
    count = max(4, math.ceil(size / step))
    high = size / count
    steps = [walls.prism(-edge.inset((i + 0.5) * high, size), bed + i * high, bed + (i + 1) * high) for i in range(count)]
    return walls.prism(0, bed + size, bed + size + 1).fuse(steps)


def _volume(walls, edge, size):
    """What the edge takes away, from how the area shrinks as the walls move in."""
    whole, half, all_in = (walls.at(-size * share).Area for share in (0, 0.5, 1))
    along = (4 * (whole - half) - (whole - all_in)) / size
    bend = (along * size - (whole - all_in)) / size**2
    first, second = (1 / 2, 1 / 3) if edge.kind == CHAMFER else (1 - math.pi / 4, 5 / 3 - math.pi / 2)
    return along * size**2 * first - bend * size**3 * second
