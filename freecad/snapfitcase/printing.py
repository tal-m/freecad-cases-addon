# SPDX-License-Identifier: MIT
"""The parts of a case as they are printed: each lying on its right side, in 3MF files.

What is printed in one piece, such as a draw latch with its ring, is one object in the file; everything
else is an object of its own.  Soft parts go into another file, because they need another filament.
"""

import zipfile
from dataclasses import dataclass
from xml.sax.saxutils import quoteattr

import FreeCAD as App
import MeshPart

from . import openings
from .assembly import PartFeature
from .case import Printable
from .geometry.solids import DOWN, V, need, turned

GAP = 6.0  # between the parts on the printer's bed
WIDTH = 200.0  # to put them side by side in; the slicer can arrange them again
FINE, SMOOTH = 0.02, 0.2  # largest distance of the mesh from the shape, and angle between facets in radians


@dataclass
class Piece:
    """A part to print."""

    name: str
    shape: object  # as it lies on the bed, with its corner at the origin
    count: int = 1
    soft: bool = False


def printables(doc, picked=()):
    """The cases and covers that these objects belong to, or all in the document if there are none."""
    every = [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), Printable)]
    chosen = set()
    for obj in picked:
        around = {obj, *obj.InListRecursive}
        chosen |= {o for o in every if o in around or o.getParentGeoFeatureGroup() in around or getattr(obj, "Case", None) == o}
    return [o for o in every if o in chosen] or every


def pieces(case):
    """(the Pieces of a case or cover, notes about them)"""
    doc, proxy, found, notes = case.Document, case.Proxy, [], []
    need(case.isValid(), f"{case.Label} has an error, so there is nothing to print.")
    features = {o.Part: o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), PartFeature) and o.Case == case}
    for part in proxy.PARTS:
        feature = features.get(part)
        body = feature and feature.getParentGeoFeatureGroup()
        if not body or not proxy.uses(case, part):
            continue
        shape, count = _own(body), len(case.ClipPlacements) if part == "Clip" else 1
        other = proxy.printed_instead(case, part)
        if other:
            shape = other
            if body.Tip != feature:
                notes.append(f"{body.Label} is exported as the workbench made it, without your own changes to it.")
        found.append(Piece(body.Label, _lying(shape, proxy.bed_side(case, part)), count, part == "Gasket"))
    for part, name in proxy.LOOSE.items():
        solids = getattr(case, part + "Shape").Solids
        found += [Piece(f"{name} {i}", _lying(solid, DOWN)) for i, solid in enumerate(solids, 1)]
    for feature in openings.loose_parts(doc):
        source = feature.Openings
        if feature.InUse and source.Case == case:
            body = feature.getParentGeoFeatureGroup()
            found.append(Piece(body.Label, _lying(_own(body), source.BracketBed), soft=source.Style == openings.PLUG))
    return found, notes + proxy.printing_notes(case)


def _own(body):
    """A Body's shape in its own frame."""
    need(body.isValid() and body.Shape.Solids, f"{body.Label} has an error, so it cannot be printed.")
    shape = body.Shape.copy()
    shape.Placement = body.Placement.inverse() * shape.Placement
    return shape


def _lying(shape, down):
    """The shape with this side on the bed, and its corner at the origin."""
    turn = App.Rotation(V(1, 0, 0), 180) if V(down).getAngle(DOWN) > 3.14 else App.Rotation(V(down), DOWN)
    shape = turned(shape.copy(), App.Placement(V(), turn))
    box = shape.optimalBoundingBox(False)
    shape.translate(V(-box.XMin, -box.YMin, -box.ZMin))
    return shape


# --------------------------------------------------------------------------
# The files
# --------------------------------------------------------------------------


def export(cases, path):
    """Write the parts of these cases to a 3MF file, and soft ones to another.  Returns ({path: [Piece]}, notes)."""
    found, notes = [], []
    for case in cases:
        some, more = pieces(case)
        found += some
        notes += more
    need(found, "There are no parts to print.")
    hard, soft = [q for q in found if not q.soft], [q for q in found if q.soft]
    files = {name: some for name, some in ((path, hard), (soft_path(path), soft)) if some}
    models = {name: _model(some) for name, some in files.items()}  # all of them before anything is written
    for name, model in models.items():
        _write(name, model)
    return files, notes


def soft_path(path):
    """The file for soft parts beside this one."""
    return path[: -len(".3mf")] + " TPU.3mf"


def _model(some):
    """The XML with an object for each Piece, and an item on the bed for each copy of it."""
    objects, items, places = [], [], iter(_spread([q for q in some for _copy in range(q.count)]))
    for i, piece in enumerate(some, 1):
        mesh = MeshPart.meshFromShape(Shape=piece.shape, LinearDeflection=FINE, AngularDeflection=SMOOTH, Relative=False)
        need(mesh.isSolid() and not mesh.hasNonManifolds(), f"The mesh of {piece.name} is not closed.")
        points, facets = mesh.Topology
        vertices = "".join(f'<vertex x="{q.x:.5f}" y="{q.y:.5f}" z="{q.z:.5f}"/>' for q in points)
        triangles = "".join('<triangle v1="{}" v2="{}" v3="{}"/>'.format(*q) for q in facets)
        objects.append(
            f'<object id="{i}" type="model" name={quoteattr(piece.name)}><mesh><vertices>{vertices}</vertices>'
            f"<triangles>{triangles}</triangles></mesh></object>"
        )
        for _copy in range(piece.count):
            x, y = next(places)
            items.append(f'<item objectid="{i}" transform="1 0 0 0 1 0 0 0 1 {x:.3f} {y:.3f} 0"/>')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<resources>{"".join(objects)}</resources><build>{"".join(items)}</build></model>'
    )


def _spread(some):
    """[(x, y)] for the Pieces, in rows, with nothing on top of anything else."""
    places, x, y, deep = [], GAP, GAP, 0.0
    for piece in some:
        box = piece.shape.optimalBoundingBox(False)
        if x > GAP and x + box.XLength > WIDTH:
            x, y, deep = GAP, y + deep + GAP, 0.0
        places.append((x, y))
        x, deep = x + box.XLength + GAP, max(deep, box.YLength)
    return places


_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>'
)
_LINKS = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
)


def _write(path, model):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        for name, text in (("[Content_Types].xml", _TYPES), ("_rels/.rels", _LINKS), ("3D/3dmodel.model", model)):
            file.writestr(name, text)
