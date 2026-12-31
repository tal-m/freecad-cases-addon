# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, and what stands inside them, from a sketch on an outside face.

Circles can become posts, loops for wires, a strain relief, or an antenna jig.  What is screwed on, or a soft plug, is a part of
its own, and so is the seal below a jig: each gets a Body, which stays when it is not needed, but hidden."""

import FreeCAD as App
import Part

from . import assembly, joints, naming, parameters, source
from .case import Proxy, in_words, keep_notes
from .geometry import antenna, cutouts
from .geometry.cutouts import ANTENNA, BEVELLED, CIRCLES, GRILL, HOLD, LOOPS, PATTERNS, PLUG, POSTS, RELIEF, SKIN, STYLES, WAYS, WINDOW
from .geometry.solids import UP, CaseError, need, placeholder
from .parameters import ANGLE, HIDDEN, INSERT, INSERTS, READ_ONLY, USUAL_INSERT, Parameter

SIDES = ("Base", "Lid")  # that can have openings
LOOSE = {HOLD: "Bracket", RELIEF: "Clamp", PLUG: "Plug", ANTENNA: "Antenna jig"}  # names of the part, by what the circles are or the style
BRACKET, SEAL = LOOSE_PARTS = ["Bracket", "Seal"]  # that openings can have, each with a shape
SEAL_NAME = "Antenna seal"
FASTENERS = [INSERTS, "Self-tapping screws"]
SELF_TAPPING = FASTENERS[1]
SAME_ROOM = 0.02
PARAMETERS = [
    Parameter(
        "Style", "Opening", STYLES, "Style",
        "Open: straight through. Bevelled: wider at the outside, for plugs. Window: with a ledge inside to glue a clear pane on. "
        "Thin skin: closed outside, but thin enough for a light to shine through. "
        "Grill: many small holes, to let air through for cooling or a sensor. "
        "Slot with a soft plug: for a board or flat cable. A plug to print in TPU fills a larger hole, with the slot as drawn. "
        "A side wall gets a notch from the rim, without a long bridge; in the bottom and top the plug clicks into a ring inside",
    ),
    Parameter("GrillPattern", "Opening", PATTERNS, "Pattern", "Shape of the holes in the grill. Bars stand upright in a side wall"),
    Parameter("GrillGap", "Opening", 3.0, "Gap size", "Width of each hole in the grill, between its flat sides"),
    Parameter(
        "GrillBar", "Opening", 0.0, "Bar width (0 = usual)",
        "Of the plastic between the holes; 0 for three lines, at least 1.2 mm. Bars of a grid are a little wider if that fills the opening evenly",
    ),
    Parameter(
        "BevelWidth", "Opening", 0.0, "Bevel width (0 = widest)",
        "How much wider the opening gets on each side, at 45 degrees; 0 for as much as the wall allows",
    ),
    Parameter("PaneThickness", "Opening", 1.0, "Pane thickness", "Thickness of the clear pane"),
    Parameter("PaneLedge", "Opening", 2.0, "Pane ledge", "How far the pane reaches beyond the opening on each side"),
    Parameter(
        "SkinThickness", "Opening", 0.0, "Skin thickness (0 = thinnest)",
        "What is left of the wall; 0 for two layers, or one line in a side wall",
    ),
    Parameter(
        "PlugClearance", "Opening", 0.15, "Plug clearance",
        "Gap on each side between the plug and the case, and between the plug and what goes through it, because soft filament prints a little "
        "too wide. The flange has 0.1 mm more. Raise it if the plug does not go in, or the board not through it. "
        "It changes only the plug, so the case need not be printed again",
        step=0.05,
    ),
    Parameter(
        "PlugSlit", "Opening", False, "Slit in the plug",
        "From the slot to the plug's edge at the rim, to put the plug around a board whose ends are too large to go through the slot",
    ),
    Parameter(
        "CirclesAre", "Circles", CIRCLES, "Circles are",
        "What circles in the sketch become. Mounting posts stand inside, for the mounting holes of a display or a small board. "
        "Posts and a hold-down bracket: for a part without holes, between two circles. "
        "Loops for wires: along the inside of the wall, one at each circle. "
        "Strain relief: a cable comes out through the circle, and a clamp inside holds it. "
        "Antenna jig: a rod to wind a coil antenna on, screwed on outside, with the circle in its middle",
    ),
    Parameter(
        "HeldThickness", "Circles", 3.0, "Thickness of the part",
        "From the inside of the wall to the back of what the bracket holds down. The bracket is one layer deeper, to press on it",
    ),
    Parameter(
        "WireDiameter", "Circles", 0.0, "Wire or cable diameter (0 = circle's)",
        "Outside diameter of the wire, bundle of wires or cable; 0 for that of the circle"
    ),
    Parameter(
        "WireWay", "Circles", WAYS, "Wires run",
        "Direction of the wires. From circle to circle: each loop points at the nearest other circle. "
        "In a side wall it is always level or upright, to print well",
    ),
    Parameter(
        "CoilDiameter", "Circles", 0.0, "Coil inside diameter (0 = circle's)",
        "Of the coil antenna, inside the wire; 0 for the diameter of the circle",
    ),
    Parameter("CoilWire", "Circles", 0.8, "Antenna wire diameter", "Of the wire that is wound, with its insulation if it has any", step=0.1),
    Parameter("CoilPitch", "Circles", 2.0, "Pitch", "From each turn of the coil to the next, between the middles of the wire", step=0.1),
    Parameter("CoilTurns", "Circles", 17, "Number of turns", "Together with the pitch this gives the length of the coil", least=1, most=200),
    Parameter("CoilEnd", "Circles", 3.0, "Bare end", "Length of the rod beyond the coil"),
    Parameter(
        "JigAngle", "Circles", 0.0, "Turned by (degrees)",
        "0 for a flange along the sketch's X, or level on a side wall",
        kind=ANGLE, step=15.0,
    ),
    Parameter("JigSeal", "Circles", True, "Seal below the flange", "A flat gasket to print in TPU, that keeps water out of the wire's hole"),
    Parameter(
        "JigThread", "Circles", False, "Screw hole in the top end",
        "For a screw of the same size, to fasten a cover over the antenna. The top end is as wide as the insert needs",
    ),
    Parameter(
        "PostHeight", "Circles", 0.0, "Post height (0 = lowest)",
        "Height of the posts above the inside of the wall. 0 for the lowest that hold the screws or inserts, whose holes go into the wall "
        "as far as it stays closed; or, if set, for the longest post. With a bracket they are at least as high as the part is thick",
    ),
    Parameter(
        "MaxPostLength", "Circles", 0.0, "Longest post (0 = any)",
        "For a display right behind its opening: how far its front is above its board. "
        "Where the posts would be longer than this, or too short for their screws, the wall is thicker instead",
    ),
    Parameter(
        "PostScrewDiameter", "Circles", 0.0, "Screw diameter (0 = smallest)",
        "Nominal diameter of the screws, e.g. 2 for M2; 0 for the smallest whose head does not slip through a hole like the circle, "
        "or M2 for a strain relief or an antenna jig",
    ),
    Parameter("PostFastener", "Circles", FASTENERS, "Screw into", "What the screws hold on to in the posts or the wall", setting="FastenWith"),
    *(p.but(name="Post" + p.name, group="Circles", **USUAL_INSERT[p.name]) for p in INSERT),
]


class Openings(Proxy):
    """A feature in the Body of a base or lid that cuts the shapes of one sketch."""

    TITLE = "Openings"
    PARAMETERS = PARAMETERS

    def __init__(self, obj, case, side, sketch):
        super().__init__(obj)
        add = obj.addProperty
        add("App::PropertyLinkGlobal", "Case", "Opening", "The case this belongs to")
        add("App::PropertyString", "Side", "Opening", "Base or Lid", READ_ONLY)
        add("App::PropertyLink", "Sketch", "Opening", "Closed shapes on an outside face")
        parameters.add(obj, PARAMETERS)
        for part in LOOSE_PARTS:
            add("Part::PropertyPartShape", part + "Shape", "Internal", "", HIDDEN)
        add("App::PropertyVector", "BracketBed", "Internal", "Direction of the side that it is printed on", HIDDEN)
        add("App::PropertyVectorList", "Room", "Internal", "What it needs at a side wall: two corners of a box and the way out, for each", HIDDEN)
        add("App::PropertyString", "Hardware", "Result", "What to buy or cut to size", READ_ONLY)
        add("App::PropertyString", "Notes", "Result", "Warnings from the last recompute", READ_ONLY)
        obj.Case, obj.Side, obj.Sketch = case, side, sketch

    def execute(self, obj):
        shape, wires = obj.BaseFeature.Shape, obj.Sketch.Shape.Wires
        need(wires and all(w.isClosed() for w in wires), "The sketch may only have closed shapes.")
        params = cutouts.Params(
            **parameters.values(
                obj, style="Style", bevel="BevelWidth", pane="PaneThickness", ledge="PaneLedge",
                skin="SkinThickness", height="PostHeight", longest="MaxPostLength", held="HeldThickness",
                wire="WireDiameter", way="WireWay", circles="CirclesAre",
                pattern="GrillPattern", gap="GrillGap", bar="GrillBar", slit="PlugSlit", play="PlugClearance",
                screw="PostScrewDiameter",
                insert_hole="PostInsertHole", insert_length="PostInsertLength",
            ),
            **parameters.values(obj.Case, nozzle="NozzleDiameter", layer="LayerHeight", clearance="FitClearance"),
            inserts=obj.PostFastener == INSERTS,
            coil=antenna.Coil(**parameters.values(
                obj, inside="CoilDiameter", wire="CoilWire", pitch="CoilPitch", turns="CoilTurns", end="CoilEnd", seal="JigSeal", threaded="JigThread",
            )),
            turn=obj.JigAngle.Value,
        )
        up = UP if obj.Side == "Base" else UP * -1
        cutter = cutouts.Cutter(shape, wires, _outward(obj, up), up, params, _others(obj))
        # Even if there is something in the way, as that may then move
        parameters.put(obj, "Room", [q for room in cutter.rooms() for q in room])
        result = cutter.run()
        names = _wire_names(obj.Sketch, wires)
        spots = [naming.Anchor(f"{obj.Name}_{names[i]}", *place) for i, *place in result.spots]
        result.shape.ElementMap = naming.for_openings(result.shape, shape, spots, result.top)
        obj.Shape = result.shape
        for part, loose in ((BRACKET, result.bracket), (SEAL, result.seal)):
            loose = loose or placeholder()
            loose.ElementMap = naming.alone(loose)
            setattr(obj, part + "Shape", loose)
        obj.BracketBed = result.bed
        obj.Hardware = result.hardware
        keep_notes(obj, result.warnings)

    # For the panel

    def shown(self, obj):
        kind = obj.CirclesAre
        posts, screws = kind in (POSTS, HOLD), kind in (POSTS, HOLD, RELIEF, ANTENNA)
        return {
            "BevelWidth": obj.Style == BEVELLED,
            **dict.fromkeys(("PaneThickness", "PaneLedge"), obj.Style == WINDOW),
            "SkinThickness": obj.Style == SKIN,
            **dict.fromkeys(("GrillPattern", "GrillGap", "GrillBar"), obj.Style == GRILL),
            **dict.fromkeys(("PlugClearance", "PlugSlit"), obj.Style == PLUG),
            "HeldThickness": kind == HOLD,
            "WireDiameter": kind in (LOOPS, RELIEF),
            "WireWay": kind == LOOPS,
            **dict.fromkeys(("CoilDiameter", "CoilWire", "CoilPitch", "CoilTurns", "CoilEnd", "JigAngle", "JigSeal", "JigThread"), kind == ANTENNA),
            "PostHeight": posts,
            "MaxPostLength": kind == POSTS,
            **dict.fromkeys(("PostScrewDiameter", "PostFastener"), screws),
            **dict.fromkeys(("PostInsertHole", "PostInsertLength"), screws and obj.PostFastener == INSERTS),
        }

    def enabled(self, obj):
        return {}

    def summary(self, obj):
        needs = [f"Needs {obj.Hardware}."] if obj.Hardware else []
        if obj.Style == PLUG:
            needs.append("Print the plug in TPU, on its wide side.")
        if obj.CirclesAre == ANTENNA:
            needs.append("Print the jig standing on its flange" + (", and its seal in TPU." if obj.JigSeal else "."))
        return " ".join(needs)


def loose_names(obj):
    """{which of the LOOSE_PARTS: its name} for those that openings have besides the case."""
    name = LOOSE.get(obj.Style) or LOOSE.get(obj.CirclesAre)
    found = {BRACKET: name} if name else {}
    if name == LOOSE[ANTENNA] and obj.JigSeal:
        found[SEAL] = SEAL_NAME
    return found


class BracketFeature(Proxy):
    """First feature in the Body of what is not one with the case: a bracket, plug or seal, in its place in the case."""

    def __init__(self, obj, openings, part):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkGlobal", "Openings", "Case", "What this belongs to")
        obj.addProperty("App::PropertyBool", "InUse", "Case", "Needed with these parameters", READ_ONLY)
        obj.addProperty("App::PropertyString", "Part", "Case", "Which part of the openings", READ_ONLY)
        obj.Openings, obj.InUse, obj.Part = openings, True, part

    def execute(self, obj):
        openings, body = obj.Openings, obj.getParentGeoFeatureGroup()
        need(openings, "The openings that this belongs to are gone.")
        obj.Shape = getattr(openings, obj.Part + "Shape").copy()
        parameters.put(body, "Placement", openings.Case.Frame)
        name = loose_names(openings).get(obj.Part)
        if name and body.Label.rstrip("0123456789") in LOOSE.values():  # not renamed by the user
            if not body.Label.startswith(name):
                body.Label = name
        if (name is not None) != obj.InUse:
            obj.InUse = name is not None
            if App.GuiUp:
                body.ViewObject.Visibility = obj.InUse


def is_soft(feature):
    """Whether a BracketFeature is to be printed in TPU."""
    return feature.Part == SEAL or feature.Openings.Style == PLUG


def loose_parts(doc):
    """The BracketFeatures."""
    return [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), BracketFeature)]


def arrange_brackets(doc):
    """Bodies for the brackets that have none yet, and none for openings that are gone; whether anything changed.

    A recompute cannot do this, see joints.arrange()."""
    features = loose_parts(doc)
    gone = [o for o in features if o.Openings is None]
    for feature in gone:
        body = feature.getParentGeoFeatureGroup()
        if body:
            for joint in [o for o in body.InList if "Reference2" in o.PropertiesList]:
                doc.removeObject(joint.Name)
            body.removeObjectsFromDocument()
            doc.removeObject(body.Name)
    have = {(o.Openings, o.Part) for o in features if o not in gone}
    missing = [
        (o, part, name) for o in doc.Objects if isinstance(getattr(o, "Proxy", None), Openings) and o.isValid()
        for part, name in loose_names(o).items() if (o, part) not in have
    ]
    added = [_add_bracket(*q) for q in missing]
    return bool(gone) or any(added)


def arrange_rooms(doc):
    """Tell each case with a tray where the openings are, so that nothing that holds the tray is there; whether that has changed.

    The openings depend on the case, so it cannot look at them itself."""
    changed = False
    for case in [o for o in doc.Objects if "KeepClear" in o.PropertiesList]:
        rooms = [o.Room for o in doc.Objects if isinstance(getattr(o, "Proxy", None), Openings) and o.Case == case]
        wanted = [q for room in rooms for q in room] if case.Proxy.uses(case, "Tray") else []
        known = case.KeepClear
        if len(wanted) != len(known) or any((a - b).Length > SAME_ROOM for a, b in zip(wanted, known)):
            case.KeepClear = wanted
            changed = True
    return changed


def _add_bracket(openings, part, label):
    """Whether it could be done."""
    case, name = openings.Case, label.replace(" ", "")
    found = joints.structure(case)
    if found is None:
        return False
    body = case.Document.addObject("PartDesign::Body", name)
    found.assembly.addObject(body)
    feature = body.newObject("PartDesign::FeaturePython", name + "Shell")
    BracketFeature(feature, openings, part)
    body.Tip, body.Label = feature, label
    colour = "Gasket" if is_soft(feature) else "Clip"
    assembly.dress(feature, "ViewProviderBracket", colour)
    assembly.dress(body, None, colour)
    joints.add_fixed(found.group, label, found.bodies[openings.Side], body)
    return True


def _outward(obj, up):
    """The sketch's placement, turned over if it looks into the case, as one on an inside face does."""
    frame = obj.Sketch.Placement
    out = frame.Rotation.multVec(UP)
    if abs(out.z) > 0.7:
        outside = out.z * up.z < 0
    else:
        outside = out.dot(frame.Base - getattr(obj.Case, obj.Side + "Shape").BoundBox.Center) > 0
    return frame if outside else frame * cutouts.HALF_TURN


def _wire_names(sketch, wires):
    """Each wire gets the name of the first of its lines."""
    lines = source.named_edges(sketch.Shape, App.Placement())

    def same(a, b):
        return a.CenterOfMass.isEqual(b.CenterOfMass, 1e-6) and abs(a.Length - b.Length) < 1e-6

    return [
        min((name for name, line in lines if any(same(line, edge) for edge in wire.Edges)), key=lambda name: (len(name), name))
        for wire in wires
    ]


def _others(obj):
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
        if isinstance(getattr(o, "Proxy", None), assembly.PartFeature) and o.Part in SIDES:
            return o
    return None


def shell_under(sketch):
    """The PartFeature of the body that a sketch for openings is in, or None."""
    if not sketch.isDerivedFrom("Sketcher::SketchObject") or "CaseFace" in sketch.PropertiesList:
        return None
    return shell_of(sketch.getParentGeoFeatureGroup())


def create(sketch):
    """Cut a sketch's shapes out of the base or lid it is in.  The document still needs a recompute."""
    shell = shell_under(sketch)
    if not shell:
        raise CaseError("Select a sketch that is inside the Base or Lid body of a case.")
    body = sketch.getParentGeoFeatureGroup()
    before = body.Tip
    obj = body.newObject("PartDesign::FeaturePython", "Openings")
    Openings(obj, shell.Case, shell.Part, sketch)
    if obj.BaseFeature != before:
        obj.BaseFeature = before
    body.Tip = obj
    assembly.dress(obj, "ViewProviderOpenings", shell.Part)
    if App.GuiUp:
        before.ViewObject.Visibility = sketch.ViewObject.Visibility = False
        obj.ViewObject.Visibility = True
    return obj
