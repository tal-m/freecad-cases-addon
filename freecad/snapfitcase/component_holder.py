# SPDX-License-Identifier: MIT
"""Snaps or a bracket that hold a component of any shape on the inside of a wall.

The component is an object elsewhere in the document, which stays as it is; the case shows a copy of it in its place."""

import FreeCAD as App

from . import assembly, joints, parameters, presets, source
from .geometry import component
from .geometry.component import BRACKET as SCREWED
from .geometry.component import HOLDS, OPENINGS, WINDOW
from .geometry.solids import UP, CaseError, need, turned
from .naming import Anchor
from .openings import FASTENERS
from .parameters import ANGLE, DISTANCE, HIDDEN, INSERT, INSERTS, READ_ONLY, USUAL_INSERT, Parameter
from .rain_cover import can_cover, whole
from .wall_features import BRACKET, Follower, WallFeature, add_to, others, outward, shell_of, up_of

PLACE, HOLD, OPENING = "Place", "Held by", "Wall"  # groups
PARAMETERS = [
    Parameter(
        "MoveX", PLACE, 0.0, "Move sideways",
        "It starts at the place on the wall that is nearest to where it is in the document. On a side wall this moves it to the right, as seen from outside; "
        "in the bottom or top along the X axis of the case",
        kind=DISTANCE, step=0.5,
    ),
    Parameter("MoveY", PLACE, 0.0, "Move up", "On a side wall up; in the bottom or top along the Y axis of the case", kind=DISTANCE, step=0.5),
    Parameter("Turn", PLACE, 0.0, "Turn (degrees)", "To the left, as seen from outside", kind=ANGLE, step=90.0),
    Parameter(
        "GapToWall", PLACE, 0.0, "Gap to the wall",
        "Between the selected face and the wall, for example for solder joints. The component then rests on small feet. A gap also makes snaps longer, and so easier to bend",
    ),
    Parameter(
        "WithGroup", PLACE, True, "With all of its group",
        "If the component is in a group (a Part container), as imported models with several bodies are, take all of that",
    ),
    Parameter(
        "HeldBy", HOLD, HOLDS, "Held by",
        "Snaps: arms on two sides reach over its back. If it is too thin for two, one of them becomes a fixed hook. "
        "A hook and a snap: put it under the hook first, then press the other side in. "
        "Screwed bracket: a bar across its back on two posts, for heavy parts and those without edges",
    ),
    Parameter("SnapsPerSide", HOLD, 0, "Snaps on each side (0 = automatic)", "Two on sides longer than 60 mm", least=0, most=9),
    Parameter("HoldShift", HOLD, 0.0, "Move them along the side", "Snaps or bracket start in the middle, or next to it where something sticks out", kind=DISTANCE, step=0.5),
    Parameter("HolderScrewDiameter", HOLD, 0.0, "Screw diameter (0 = M2)", "Nominal diameter of the bracket's screws"),
    Parameter("HolderFastener", HOLD, FASTENERS, "Screw into", "What the screws hold on to in the posts", setting="FastenWith"),
    *(p.but(name="Holder" + p.name, group=HOLD, **USUAL_INSERT[p.name]) for p in INSERT),
    Parameter(
        "WallOpening", OPENING, OPENINGS, "Opening",
        "For what reaches into the wall: a hole for anything in front of the selected face, such as a sensor's cap. "
        "Window at the selected face: for a display. For a grill, a pane or another shape, use Openings with a sketch",
    ),
    Parameter("WindowMargin", OPENING, 1.0, "Window margin", "How much smaller the window is than the selected face, on each side"),
]
SCREWS = ("HolderScrewDiameter", "HolderFastener", "HolderInsertHole", "HolderInsertLength")


class ComponentHolder(WallFeature):
    TITLE = "Component holder"
    PARAMETERS = PARAMETERS

    def __init__(self, obj, case, side, wall, faces):
        super().__init__(obj, case, side)
        add = obj.addProperty
        add("App::PropertyLinkSub", "Wall", "Case", "The plane or face of the wall")
        add("App::PropertyLinkSubGlobal", "Faces", PLACE, "The component's face that goes on the wall, then those that must stay free, such as for a plug")
        add("App::PropertyLinkGlobal", "Whole", PLACE, "What is held", READ_ONLY)
        add("Part::PropertyPartShape", "ComponentShape", "Internal", "The component in its place", HIDDEN)
        add("App::PropertyFloat", "SnapStrainPercent", "Result", "Estimated peak strain in a snap", READ_ONLY)
        add("App::PropertyString", "How", "Result", "How it is held", READ_ONLY)
        obj.Wall, obj.Faces = wall, faces

    def onChanged(self, obj, name):
        if name in ("Faces", "WithGroup") and "Whole" in obj.PropertiesList and not obj.Document.Restoring:
            parameters.put(obj, "Whole", whole_of(obj.Faces[0], obj.Case, obj.WithGroup) if obj.Faces else None)

    def execute(self, obj):
        need(obj.Faces and obj.Whole, "The component is gone. Select a face of another, and click \"Use selected\".")
        need(obj.Wall, "The wall is gone.")
        local = obj.Case.Frame.inverse()
        thing, picked = in_frame(source.in_place(obj.Whole), local), in_frame(source.in_place(obj.Faces[0]), local)
        need(thing.Faces, f"{obj.Whole.Label} has no surface.")
        faces = [picked.getElement(sub.split(".")[-1]) for sub in obj.Faces[1]]
        frame = outward(obj, wall_frame(obj.Wall))
        body = obj.BaseFeature.Shape
        place = component.locate(
            thing, faces[0], faces[1:], body, frame.Base, frame.Rotation.multVec(UP), (obj.MoveX.Value, obj.MoveY.Value), obj.Turn.Value,
        )
        params = component.Params(
            **parameters.values(
                obj, held="HeldBy", count="SnapsPerSide", shift="HoldShift", gap="GapToWall", opening="WallOpening", margin="WindowMargin",
                screw="HolderScrewDiameter", insert_hole="HolderInsertHole", insert_length="HolderInsertLength",
            ),
            **parameters.values(obj.Case, nozzle="NozzleDiameter", layer="LayerHeight", clearance="FitClearance"),
            inserts=obj.HolderFastener == INSERTS,
        )
        holder = component.Holder(body, up_of(obj), place, params, others(obj) + held_before(obj))
        self.keep_room(obj, holder.rooms())
        result = holder.run()
        self.store(obj, result, [Anchor(f"{obj.Name}_{name}", *spot) for name, *spot in result.spots], {BRACKET: result.bracket})
        obj.ComponentShape = result.component
        obj.SnapStrainPercent, obj.How = round(100 * result.strain, 2), result.how

    def loose_names(self, obj):
        return {BRACKET: "Bracket"} if obj.HeldBy == SCREWED else {}

    # For the panel

    def shown(self, obj):
        screwed = obj.HeldBy == SCREWED
        inserts = screwed and obj.HolderFastener == INSERTS
        return {
            "WithGroup": bool(obj.Faces) and whole_of(obj.Faces[0], obj.Case, True) != whole_of(obj.Faces[0], obj.Case, False),
            "SnapsPerSide": not screwed,
            **dict.fromkeys(SCREWS[:2], screwed),
            **dict.fromkeys(SCREWS[2:], inserts),
            "WindowMargin": obj.WallOpening == WINDOW,
        }

    def summary(self, obj):
        return " ".join(f"{text}." for text in (obj.How, obj.Hardware and f"Needs {obj.Hardware}") if text)


class ComponentCopy(Follower):
    """The component in its place, only to look at."""

    def shape(self, obj):
        return obj.Source.ComponentShape


def held_before(obj):
    """[(name, shape)] of the components in the holders that come before this one in its Body."""
    found = []
    while obj := getattr(obj, "BaseFeature", None):
        if isinstance(getattr(obj, "Proxy", None), ComponentHolder):
            found.append((obj.Whole.Label if obj.Whole else "other component", obj.ComponentShape))
    return found


def in_frame(shape, placement):
    """A shape as seen from a frame, without a placement of its own, which that of a feature would replace."""
    there = placement * shape.Placement
    shape.Placement = App.Placement()
    return turned(shape, there)


def wall_frame(link):
    """A placement on a plane or flat face, with Z along its normal."""
    obj, (sub, *_more) = link
    if not sub:
        return obj.Placement
    face = obj.Shape.getElement(sub.split(".")[-1])
    return App.Placement(face.CenterOfMass, App.Rotation(UP, face.normalAt(0, 0)))


def whole_of(obj, case, with_group):
    """The component that an object with a selected face belongs to."""
    obj = whole(obj)
    group = obj.getParentGeoFeatureGroup() if with_group else None
    while group is not None and group.TypeId == "App::Part" and case not in group.OutListRecursive:
        obj, group = group, group.getParentGeoFeatureGroup()
    return obj


# --------------------------------------------------------------------------
# Making one
# --------------------------------------------------------------------------


def is_flat(obj, sub):
    face = face_of(obj, sub)
    return face is not None and face.Surface.TypeId == "Part::GeomPlane"


def face_of(obj, sub):
    """A selected face, or None."""
    sub = sub.split(".")[-1]
    return obj.Shape.getElement(sub) if sub.startswith("Face") and hasattr(obj, "Shape") else None


def suitable(obj, subs, case=None):
    """Whether these are faces of a component, the first of them flat, that does not depend on a case."""
    if not subs or not can_cover(obj) or shell_of(whole(obj)) is not None or not is_flat(obj, subs[0]):
        return False
    return all(face_of(obj, sub) for sub in subs) and not (case and (case == obj or case in obj.OutListRecursive))


def sort_out(picked):
    """(Support of the wall, component, its faces) for [(object, sub-elements)] of a selection, in any order; or None."""
    if len(picked) != 2:
        return None
    for (wall, on_wall), (thing, faces) in (picked, picked[::-1]):
        if len(on_wall) > 1 or shell_of(whole(wall)) is None:
            continue
        support = presets.support(wall, "".join(on_wall))
        if support and suitable(thing, faces, shell_of(support.body).Case):
            return support, thing, faces
    return None


def create(picked):
    """Hold a component on a wall; see sort_out().  The document still needs a recompute."""
    found = sort_out(picked)
    if not found:
        raise CaseError("Select a flat face of a component, and a flat wall of a case's Base or Lid.")
    support, thing, faces = found
    shell, body = shell_of(support.body), support.body
    wall = _plane_behind(support) or support.attachment
    obj = add_to(body, "ComponentHolder", lambda obj: ComponentHolder(obj, shell.Case, shell.Part, wall, (thing, list(faces))), "ViewProviderHolder")
    obj.Label = f"Holder for {obj.Whole.Label}"
    _show(obj, body)
    return obj


def _plane_behind(support):
    """The case's plane on the outside of the wall if its inside was selected: planes follow the case better than faces."""
    if not support.attachment[1]:
        return None
    frame = wall_frame((support.attachment[0], [support.attachment[1]]))
    normal, found = frame.Rotation.multVec(UP), []
    for plane, _outline in presets.planes(support.body):
        out = plane.Placement.Rotation.multVec(UP)
        behind = out.dot(plane.Placement.Base - frame.Base)
        if out.dot(normal) < -1 + 1e-6 and 0.1 < behind < 12:
            found.append((behind, plane.Name, plane))
    return (min(found)[2], "") if found else None


def _show(obj, body):
    """Put a copy of the component in the assembly."""
    parts = joints.structure(obj.Case)
    if parts is None:
        return
    copy = obj.Document.addObject("Part::FeaturePython", "ComponentCopy")
    ComponentCopy(copy, obj)
    copy.Label = f"{obj.Whole.Label} in the case"
    parts.assembly.addObject(copy)
    assembly.dress(copy, "ViewProviderLoose", "Contents")
    joints.add_fixed(parts.group, copy.Label, body, copy)
