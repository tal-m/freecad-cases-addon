# SPDX-License-Identifier: MIT
"""What openings and holders for components have in common: they are features on a wall, in the Body of a base or lid.

What is screwed on, or soft, is a part of its own: each gets a Body, which stays when it is not needed, but hidden."""

import FreeCAD as App
import Part

from . import assembly, joints, naming, parameters
from .case import Proxy, add_chosen, all_of, in_words, is_a, keep_notes, without_number
from .geometry.basics.solids import DOWN, UP, is_upright, need, placeholder
from .geometry.on_walls.site import HALF_TURN
from .geometry.on_walls.walls import is_within
from .parameters import HIDDEN, READ_ONLY
from .picking import whole

IN_FRONT = 1.0  # of a wall, where it is more than the gap between a base and a cover around it
SIDES = ("Base", "Lid")  # that can have them
BRACKET, SEAL = LOOSE_PARTS = ["Bracket", "Seal"]  # that they can have, each with a shape; "Bracket" is also a clamp, a plug or an antenna jig


class WallFeature(Proxy):
    """A feature in the Body of a base or lid."""

    def __init__(self, obj, case, side):
        super().__init__(obj)
        obj.Case, obj.Side = case, side

    def add_properties(self, obj):
        add = obj.addProperty
        add("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        add("App::PropertyString", "Side", "Case", "Base or Lid", READ_ONLY)
        parameters.add(obj, self.PARAMETERS)
        for part in LOOSE_PARTS:
            add("Part::PropertyPartShape", part + "Shape", "Internal", "", HIDDEN)
        add("App::PropertyVector", "BracketBed", "Internal", "Direction of the side that it is printed on", HIDDEN)
        add("App::PropertyVectorList", "Room", "Internal", "What it needs at a side wall: two corners of a box and the way out, for each", HIDDEN)
        add("App::PropertyString", "Hardware", "Result", "What to buy or cut to size", READ_ONLY)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", READ_ONLY)
        add_chosen(obj)

    def keep_room(self, obj, rooms):
        """rooms: [(corner, corner, way out)], see arrange.py"""
        parameters.put(obj, "Room", [q for room in rooms for q in room])

    def store(self, obj, result, spots, loose, top=None):
        """Put a result of geometry into the properties.  spots: Anchors to name faces after; loose: {one of the LOOSE_PARTS: shape or None}"""
        result.shape.ElementMap = naming.for_openings(result.shape, obj.BaseFeature.Shape, spots, top)
        obj.Shape = result.shape
        for part, shape in loose.items():
            shape = shape or placeholder()
            shape.ElementMap = naming.alone(shape)
            setattr(obj, part + "Shape", shape)
        obj.BracketBed, obj.Hardware = result.bed, result.hardware
        keep_notes(obj, result.warnings)

    def loose_names(self, obj):
        """{which of the LOOSE_PARTS: its name} for those that there are besides the case."""
        return {}

    def bed(self, obj, part):
        """The direction of the side that a loose part is printed on."""
        return obj.BracketBed

    def is_soft(self, obj, part):
        """Whether a loose part is to be printed in TPU."""
        return False


def up_of(obj):
    """The direction that is up when the part with this feature is printed."""
    return UP if obj.Side == "Base" else DOWN


# --------------------------------------------------------------------------
# What goes with them
# --------------------------------------------------------------------------


class Follower(Proxy):
    """Shows one of the shapes of a WallFeature, and is removed with it."""

    def __init__(self, obj, source):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkGlobal", "Source", "Case", "What this belongs to")
        obj.Source = source

    def execute(self, obj):
        need(obj.Source, "What this belongs to is gone.")
        obj.Shape = self.shape(obj).copy()
        parameters.put(whole(obj), "Placement", obj.Source.Case.Frame)

    def shape(self, obj):
        raise NotImplementedError


class LoosePart(Follower):
    """First feature in the Body of what is not one with the case: a bracket, plug or seal, in its place in the case."""

    def __init__(self, obj, source, part):
        super().__init__(obj, source)
        obj.addProperty("App::PropertyBool", "InUse", "Case", "Needed with these parameters", READ_ONLY)
        obj.addProperty("App::PropertyString", "Part", "Case", "Which part", READ_ONLY)
        obj.addProperty("App::PropertyString", "UsualName", "Case", "", HIDDEN)
        obj.InUse, obj.Part = True, part

    def shape(self, obj):
        return getattr(obj.Source, obj.Part + "Shape")

    def execute(self, obj):
        super().execute(obj)
        source, body = obj.Source, obj.getParentGeoFeatureGroup()
        name = source.Proxy.loose_names(source).get(obj.Part)
        if name and name != obj.UsualName:
            if not obj.UsualName or without_number(body.Label) == obj.UsualName:  # not renamed by the user
                body.Label = name
            obj.UsualName = name
        assembly.follow_use(obj, body, name is not None)


def loose_parts(doc):
    """The features with a LoosePart."""
    return all_of(doc, LoosePart)


def arrange_loose(doc):
    """Bodies for the loose parts that have none yet, and none for what is gone; whether anything changed.

    A recompute cannot do this, see joints.arrange()."""
    gone = [o for o in all_of(doc, Follower) if o.Source is None]
    for feature in gone:
        top = whole(feature)
        for joint in [o for o in top.InList if "Reference2" in o.PropertiesList]:
            doc.removeObject(joint.Name)
        if top != feature:
            top.removeObjectsFromDocument()
        doc.removeObject(top.Name)
    have = {(o.Source, o.Part) for o in loose_parts(doc) if o not in gone}
    missing = [
        (o, part, name) for o in all_of(doc, WallFeature) if o.isValid()
        for part, name in o.Proxy.loose_names(o).items() if (o, part) not in have
    ]
    added = [_add_loose(*q) for q in missing]
    return bool(gone) or any(added)


def _add_loose(source, part, label):
    """Whether it could be done."""
    case, name = source.Case, label.replace(" ", "")
    found = joints.structure(case)
    if found is None:
        return False
    colour = "Gasket" if source.Proxy.is_soft(source, part) else "Clip"
    body = assembly.new_body(found.assembly, name, label, lambda feature: LoosePart(feature, source, part), "ViewProviderLoose", colour)
    joints.add_fixed(found.group, label, found.bodies[source.Side], body)
    return True


# --------------------------------------------------------------------------
# Where they are
# --------------------------------------------------------------------------


def outward(obj, frame, at):
    """The placement of something flat on a wall, turned over if it looks into the case, as on an inside face.  at: a point on the wall

    What is in front of a wall in a notch of the case's outline is still outside."""
    out, up = frame.Rotation.multVec(UP), up_of(obj)
    if is_upright(out):
        outside = not is_within(obj.Case.BaseShape, at + out * IN_FRONT)
    else:
        outside = out.z * up.z < 0
    return frame if outside else frame * HALF_TURN


def others(obj):
    """[(name, shape)] of the other parts of the case."""
    case = obj.Case
    proxy = case.Proxy
    found = [(side.lower(), getattr(case, side + "Shape")) for side in SIDES if side != obj.Side and proxy.uses(case, side)]
    found += [(in_words(part).lower(), getattr(case, part + "Shape")) for part in ("BatteryLid", "Tray") if part in proxy.PARTS and proxy.uses(case, part)]
    if "Tray" in proxy.PARTS:
        found.append(("board, its screws or the batteries", case.ContentsShape))
    if proxy.uses(case, "Clip") and case.ClipPlacements:
        clips = [case.ClipShape.copy() for _placement in case.ClipPlacements]
        for clip, placement in zip(clips, case.ClipPlacements):
            clip.Placement = placement * clip.Placement
        found.append((proxy.clip_name(case).lower(), Part.makeCompound(clips)))
    return [(name, shape) for name, shape in found if shape.Solids]


def shell_of(body):
    """The PartFeature of a Base or Lid, or None."""
    for o in getattr(body, "Group", ()):
        if is_a(o, assembly.PartFeature) and o.Part in SIDES:
            return o
    return None


def add_to(body, name, proxy, provider, sketch=None):
    """A new feature at the end of a Body, given its proxy by proxy(obj).  sketch: what it is made from, to hide

    The document still needs a recompute."""
    before = body.Tip
    obj = body.newObject("PartDesign::FeaturePython", name)
    proxy(obj)
    if obj.BaseFeature != before:
        obj.BaseFeature = before
    body.Tip = obj
    assembly.dress(obj, provider, obj.Side)
    if App.GuiUp:
        before.ViewObject.Visibility = False
        if sketch:
            sketch.ViewObject.Visibility = False
        obj.ViewObject.Visibility = True
    return obj
