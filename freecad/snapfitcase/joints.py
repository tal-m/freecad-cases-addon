# SPDX-License-Identifier: MIT
"""The joints that let the parts of a case move, and the further clips or latches."""

from dataclasses import dataclass

import FreeCAD as App

from .case import Case, in_words
from .parameters import HIDDEN, number, put

LATCH_ANGLE = 100.0  # how far a latch turns before it meets the lid
ROUNDS = 5  # a change may need others: an opening moves a rib, and then has room for its plug
REVOLUTE, SLIDER = "Revolute", "Slider"
CLIP_NAMES = ("Clip", "Latch")


@dataclass
class Structure:
    """The objects of one case in its assembly."""

    assembly: object
    group: object  # of the joints
    bodies: dict  # {part: Body}
    clips: dict  # {index: moving clip}; the first is the Body, the others are links to it
    joints: dict  # {(part, index): joint}


def structure(case):
    """The Structure of a case, or None if it is not complete."""
    assembly = case.getParentGeoFeatureGroup()
    members = assembly.Group if assembly else []
    group = next((o for o in members if o.TypeId == "Assembly::JointGroup"), None)
    bodies = {
        o.Part: body
        for body in members
        if body.TypeId == "PartDesign::Body"
        for o in body.Group
        if {"Case", "Part"} <= set(o.PropertiesList) and o.Case == case
    }
    if group is None or not set(case.Proxy.PARTS) <= set(bodies):
        return None
    clips = {o.CaseIndex: o for o in members if o.TypeId == "App::Link" and "CaseIndex" in o.PropertiesList}
    clips[0] = bodies["Clip"]
    joints = {(o.CasePart, o.CaseIndex): o for o in group.Group if "CaseIndex" in o.PropertiesList}
    return Structure(assembly, group, bodies, clips, joints)


def _set(joint, turns, at, motion, angle):
    put(joint, "JointType", REVOLUTE if turns else SLIDER)
    put(joint, "Placement1", at * motion)
    put(joint, "Placement2", motion)
    put(joint, "AngleMax", angle)


def close(case, part):
    """After the case has changed, close it and tell the joints where they are now."""
    found = structure(case)
    if found is None:
        return
    joints = found.joints
    if part != "Clip":
        # The parts carry the sketch's placement, not the assembly: FreeCAD 26.3 cannot drag
        # parts properly in an assembly that is itself rotated.
        put(found.bodies[part], "Placement", case.Frame)
        if part in case.Proxy.LIDS and (part, 0) in joints:
            hinged = case.Proxy.hinged(case, part)
            angle = number(getattr(case, part + "Angle")) if hinged else 0.0
            _set(joints[part, 0], hinged, App.Placement(), getattr(case, part + "Motion"), angle)
        return
    latches = case.Proxy.clip_name(case) == "Latch"
    for i, placement in enumerate(case.ClipPlacements):
        if i in found.clips:
            put(found.clips[i], "Placement", case.Frame * placement)
        if ("Clip", i) in joints:
            _set(joints["Clip", i], latches, placement, case.ClipMotion, LATCH_ANGLE)


def add_moving(group, name, part, index, body1, body2):
    """A joint that moves a part; close() makes it fit."""
    import JointObject

    joint = group.newObject("App::FeaturePython", name)
    JointObject.Joint(joint, JointObject.JointTypes.index(SLIDER))
    joint.addProperty("App::PropertyString", "CasePart", "Case", "The part this moves", HIDDEN)
    joint.addProperty("App::PropertyInteger", "CaseIndex", "Case", "", HIDDEN)
    joint.CasePart, joint.CaseIndex = part, index
    # The connectors are set from the case, not from faces, whose names change.
    joint.Detach1 = joint.Detach2 = True
    # A slider uses the length limit and a hinge the angles.
    joint.LengthMin, joint.EnableLengthMin = 0, True
    joint.AngleMin, joint.EnableAngleMin, joint.EnableAngleMax = 0, True, True
    _join(joint, body1, body2)
    return joint


def add_fixed(group, part, body1, body2):
    import JointObject

    joint = group.newObject("App::FeaturePython", part.replace(" ", "") + "Fixed")
    JointObject.Joint(joint, 0)
    joint.Label = part + " fixed"
    _join(joint, body1, body2)


def add_ground(group, body):
    import JointObject

    ground = group.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(ground, body)
    if App.GuiUp:
        JointObject.ViewProviderGroundedJoint(ground.ViewObject)


def _join(joint, body1, body2):
    import JointObject

    # Referring to origins, which never move, instead of faces, which do.  And not via the
    # assembly: that would make it depend on its own content.
    joint.Reference1, joint.Reference2 = _origin(body1), _origin(body2)
    if App.GuiUp:
        JointObject.ViewProviderJoint(joint.ViewObject)
        joint.ViewObject.Visibility = False


def _origin(body):
    return [body, ["", ""]]


# --------------------------------------------------------------------------
# After a recompute
# --------------------------------------------------------------------------


def arrange(case):
    """Match the moving parts and joints to the case.  Returns whether anything changed.

    A recompute cannot add or remove objects, so this is done after it, and another recompute
    is needed if it returns True.  In the GUI both happen by themselves.
    """
    found = structure(case)
    if found is None or not case.isValid() or not case.ClipPlacements:
        return False
    put(found.assembly, "Placement", App.Placement())
    name = case.Proxy.clip_name(case)
    count = len(case.ClipPlacements) if name else 1
    name = name or "Clip"
    # Clips slide on the base; latches usually turn on the lid and go with it.
    carrier = found.bodies[case.Proxy.clip_carrier(case)]
    changes = [_remove_clips(found, count), _add_clips(found, name, count), _join_clips(found, carrier, count)]
    if any(changes):
        for part in found.bodies:
            close(case, part)
    _label(case, found, name)
    return any(changes)


def _remove_clips(found, count):
    """Those from this many on."""
    extra = {i for i in (*found.clips, *(i for part, i in found.joints if part == "Clip")) if i >= count}
    for i in sorted(extra):
        for o in (found.joints.pop(("Clip", i), None), found.clips.pop(i, None)):
            if o is not None:
                o.Document.removeObject(o.Name)
    return bool(extra)


def _add_clips(found, name, count):
    missing = [i for i in range(1, count) if i not in found.clips]
    for i in missing:
        link = found.assembly.Document.addObject("App::Link", "ClipCopy")
        link.LinkedObject = found.bodies["Clip"]
        link.addProperty("App::PropertyInteger", "CaseIndex", "Case", "", HIDDEN)
        link.CaseIndex = i
        link.Label = f"{name} {i + 1}"
        found.assembly.addObject(link)
        found.clips[i] = link
    return bool(missing)


def _join_clips(found, carrier, count):
    changed = False
    for i in range(count):
        joint = found.joints.get(("Clip", i))
        if joint is None:
            found.joints["Clip", i] = add_moving(found.group, "ClipJoint", "Clip", i, carrier, found.clips[i])
            changed = True
        elif joint.Reference1[0] != carrier:
            joint.Reference1 = _origin(carrier)
            changed = True
    return changed


def _label(case, found, name):
    """Name clips and joints after what they are now, unless the user renamed a clip."""
    for i, clip in found.clips.items():
        if i and clip.Label in [f"{other} {i + 1}" for other in CLIP_NAMES]:
            put(clip, "Label", f"{name} {i + 1}")
    for (part, i), joint in found.joints.items():
        if part == "Clip":
            turns, label = name == "Latch", f"{name} {i + 1}"
        else:
            turns, label = case.Proxy.hinged(case, part), in_words(part)
        put(joint, "Label", f"{label} {'hinge' if turns else 'slide'}")


def arrange_all(doc):
    """arrange() every case in the document, and what belongs to what is on their walls; whether anything changed."""
    from . import openings, wall_features  # which need this module

    cases = [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), Case)]  # first, as arrange() removes objects
    return any([*[arrange(case) for case in cases], wall_features.arrange_loose(doc), wall_features.arrange_rooms(doc), openings.arrange_covers(doc)])


def update(doc):
    """Recompute and arrange everything."""
    doc.recompute()
    for _round in range(ROUNDS):
        if not arrange_all(doc):
            break
        doc.recompute()
