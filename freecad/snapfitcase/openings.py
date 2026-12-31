# SPDX-License-Identifier: MIT
"""Openings in the walls of a case, and what stands inside them, from a sketch on an outside face.

Circles can become posts, loops for wires, a strain relief, or an antenna jig.  What is screwed on, or a soft plug, is a part of
its own, and so is the seal below a jig."""

import math

import FreeCAD as App
import Part

from . import naming, parameters, rain_cover, source
from .geometry import antenna, coils, cutouts
from .geometry.cutouts import ANTENNA, BEVELLED, CIRCLES, GRILL, HOLD, JIG_HOLDS, LOOPS, PATTERNS, PLUG, POSTS, RELIEF, SKIN, SNAPPED, STYLES, WAYS, WINDOW
from .geometry.solids import FAR, UP, CaseError, need
from .parameters import ANGLE, HIDDEN, INSERT, INSERTS, NUMBER, READ_ONLY, USUAL_INSERT, Parameter
from .wall_features import BRACKET, SEAL, WallFeature, add_to, others, outward, shell_of

LOOSE = {HOLD: "Bracket", RELIEF: "Clamp", PLUG: "Plug", ANTENNA: "Antenna jig"}  # names of the part, by what the circles are or the style
SEAL_NAME = "Antenna seal"
FASTENERS = [INSERTS, "Self-tapping screws"]
SELF_TAPPING = FASTENERS[1]
SAME_SHARE, SAME_DISTANCE = 0.003, 0.5  # of a cover around an antenna
OWN_COIL = {"CoilCopper": "copper", "CoilDiameter": "inside", "CoilPitch": "pitch", "CoilLength": "length"}  # and what they are in an Antenna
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
        "Antenna jig: a rod to wind a coil antenna on, outside, with the circle in its middle",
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
        "AntennaFrequency", "Circles", 433.92, "Frequency (MHz)",
        "What the antenna is for, such as 433.92, 868.3 or 915. The coil follows from it, and from the board, the plastic and a rain cover around it",
        kind=NUMBER, step=1.0,
    ),
    Parameter("CoilWire", "Circles", 1.5, "Wire diameter, with insulation", "Of the antenna's wire. The groove is made for it, and the number of turns follows. 1.5 mm is usual for AWG 22 hook-up wire"),
    Parameter("OwnCoil", "Circles", False, "Choose the coil", "Set what is usually chosen for you. The number of turns still follows"),
    Parameter("CoilCopper", "Circles", 0.0, "Copper diameter (0 = 0.64 mm)", "Of the wire without its insulation. The same as the whole wire if that is bare", step=0.05),
    Parameter("CoilDiameter", "Circles", 0.0, "Coil inside diameter (0 = 5 mm)", "Of the coil, inside the wire", step=0.5),
    Parameter("CoilPitch", "Circles", 0.0, "Pitch (0 = smallest)", "From each turn of the coil to the next. 0 for the smallest that prints well"),
    Parameter(
        "CoilLead", "Circles", 0.0, "Straight wire inside (0 = shortest)",
        "From the ground of the board to the inside of the wall; 0 for the shortest way to the board",
    ),
    Parameter(
        "CoilLength", "Circles", 0.0, "Tuned wire length (0 = calculated)",
        "If you have trimmed such an antenna: its wire's length from the board to the end. The next one then needs no trimming", step=1.0,
    ),
    Parameter("CoilEnd", "Circles", 3.0, "Bare end", "Length of the rod beyond the coil"),
    Parameter(
        "JigHeldBy", "Circles", JIG_HOLDS, "Jig held by",
        "Screws from outside: into the wall, on both sides of the coil. "
        "Snaps, put in from inside: the coil comes out through a round hole, and the flange clicks in behind the wall. "
        "Nothing shows outside but the coil, but the case needs as much room inside as the jig is long",
    ),
    Parameter(
        "JigAngle", "Circles", 0.0, "Turned by (degrees)",
        "0 for a flange along the sketch's X, or level on a side wall, where snaps stay that way",
        kind=ANGLE, step=15.0,
    ),
    Parameter("JigSeal", "Circles", True, "Seal at the flange", "A gasket to print in TPU, between the flange and the wall. It keeps water out"),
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


class Openings(WallFeature):
    """Cuts the shapes of one sketch."""

    TITLE = "Openings"
    PARAMETERS = PARAMETERS

    def __init__(self, obj, case, side, sketch):
        super().__init__(obj, case, side)
        add = obj.addProperty
        add("App::PropertyLink", "Sketch", "Opening", "Closed shapes on an outside face")
        add("App::PropertyVectorList", "CoilAxis", "Internal", "Start and end of the antenna's coil", HIDDEN)
        add("App::PropertyVector", "Cover", "Internal", "Share and distance of the rain cover around the antenna, see arrange_covers()", HIDDEN)
        add("App::PropertyString", "Coil", "Result", "The antenna's coil", READ_ONLY)
        obj.Sketch = sketch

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
            **(_antenna(obj) if obj.CirclesAre == ANTENNA else {}),
            turn=obj.JigAngle.Value,
        )
        up = UP if obj.Side == "Base" else UP * -1
        cutter = cutouts.Cutter(shape, wires, outward(obj, obj.Sketch.Placement), up, params, others(obj))
        self.keep_room(obj, cutter.rooms())  # even if there is something in the way, as that may then move
        result = cutter.run()
        names = _wire_names(obj.Sketch, wires)
        spots = [naming.Anchor(f"{obj.Name}_{names[i]}", *place) for i, *place in result.spots]
        self.store(obj, result, spots, {BRACKET: result.bracket, SEAL: result.seal}, result.top)
        obj.Coil = result.coil
        parameters.put(obj, "CoilAxis", result.axis)

    def loose_names(self, obj):
        name = LOOSE.get(obj.Style) or LOOSE.get(obj.CirclesAre)
        found = {BRACKET: name} if name else {}
        if name == LOOSE[ANTENNA] and obj.JigSeal:
            found[SEAL] = SEAL_NAME
        return found

    def is_soft(self, obj, part):
        return part == SEAL or obj.Style == PLUG

    # For the panel

    def shown(self, obj):
        kind = obj.CirclesAre
        posts, screws = kind in (POSTS, HOLD), kind in (POSTS, HOLD, RELIEF, ANTENNA)
        if kind == ANTENNA and obj.JigHeldBy == SNAPPED:
            screws = obj.JigThread
        return {
            "BevelWidth": obj.Style == BEVELLED,
            **dict.fromkeys(("PaneThickness", "PaneLedge"), obj.Style == WINDOW),
            "SkinThickness": obj.Style == SKIN,
            **dict.fromkeys(("GrillPattern", "GrillGap", "GrillBar"), obj.Style == GRILL),
            **dict.fromkeys(("PlugClearance", "PlugSlit"), obj.Style == PLUG),
            "HeldThickness": kind == HOLD,
            "WireDiameter": kind in (LOOPS, RELIEF),
            "WireWay": kind == LOOPS,
            **dict.fromkeys(("AntennaFrequency", "CoilWire", "OwnCoil", "JigHeldBy", "JigAngle", "JigSeal", "JigThread"), kind == ANTENNA),
            **dict.fromkeys((*OWN_COIL, "CoilLead", "CoilEnd"), kind == ANTENNA and obj.OwnCoil),
            "PostHeight": posts,
            "MaxPostLength": kind == POSTS,
            **dict.fromkeys(("PostScrewDiameter", "PostFastener"), screws),
            **dict.fromkeys(("PostInsertHole", "PostInsertLength"), screws and obj.PostFastener == INSERTS),
        }

    def summary(self, obj):
        needs = [f"Needs {obj.Hardware}."] if obj.Hardware else []
        if obj.Style == PLUG:
            needs.append("Print the plug in TPU, on its wide side.")
        if obj.CirclesAre == ANTENNA:
            if obj.Coil:
                needs.insert(0, f"Coil: {obj.Coil}.")
            needs.append("Print the jig standing on its flange" + (", and its seal in TPU." if obj.JigSeal else "."))
        return " ".join(needs)


def arrange_covers(doc):
    """Tell each antenna about the rain cover around it, which changes its frequency; whether that has changed.

    The cover depends on the case with the antenna, so the antenna cannot look at it itself."""
    changed = False
    covers = [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), rain_cover.RainCover) and o.Entity and o.isValid()]
    for obj in [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), Openings) and o.CirclesAre == ANTENNA and o.CoilAxis]:
        around = [q for q in covers if obj.Case in q.Entity.OutListRecursive]
        share, distance = _around([obj.Case.Frame.multVec(q) for q in obj.CoilAxis], around)
        if abs(share - obj.Cover.x) > SAME_SHARE or abs(distance - obj.Cover.y) > SAME_DISTANCE:
            obj.Cover = App.Vector(share, distance)
            changed = True
    return changed


def _around(axis, covers):
    """(share, distance) of the walls of rain covers around the axis of a coil, see coils.Cover."""
    start, end = axis
    turn = App.Rotation(UP, end - start)
    share, distances, lines = 0.0, [], [(height, 22.5 * i) for height in (0.1, 0.5, 0.9) for i in range(16)]
    for cover in covers:
        shape = cover.CoverShape.copy()
        shape.Placement = cover.Frame * shape.Placement
        for height, angle in lines:
            at = start + (end - start) * height
            out = turn.multVec(App.Rotation(UP, angle).multVec(App.Vector(1, 0, 0)))
            for edge in shape.common(Part.makeLine(at, at + out * FAR)).Edges:
                near, far = sorted((q.Point - at).Length for q in edge.Vertexes)
                if near > 0.1:
                    share += math.log(far / near) / len(lines)
                    distances.append(near)
    return share, sum(distances) / len(distances) if distances else 0.0


def _antenna(obj):
    """What the Params need for an antenna."""
    need(obj.CoilWire > 0, "The antenna's wire diameter must be more than zero.")
    own = parameters.values(obj, **{field: name for name, field in OWN_COIL.items()}) if obj.OwnCoil else {}
    more = {"lead": obj.CoilLead.Value} if obj.OwnCoil else {}
    end = {"end": obj.CoilEnd.Value} if obj.OwnCoil else {}
    cover = coils.Cover(share=obj.Cover.x, distance=obj.Cover.y)
    return dict(
        antenna=coils.Antenna(frequency=obj.AntennaFrequency, wire=obj.CoilWire.Value, cover=cover, **own), board=obj.Case.Proxy.board(obj.Case),
        coil=antenna.Coil(seal=obj.JigSeal, threaded=obj.JigThread, snaps=obj.JigHeldBy == SNAPPED, **end), **more,
    )


def _wire_names(sketch, wires):
    """Each wire gets the name of the first of its lines."""
    lines = source.named_edges(sketch.Shape, App.Placement())

    def same(a, b):
        return a.CenterOfMass.isEqual(b.CenterOfMass, 1e-6) and abs(a.Length - b.Length) < 1e-6

    return [
        min((name for name, line in lines if any(same(line, edge) for edge in wire.Edges)), key=lambda name: (len(name), name))
        for wire in wires
    ]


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
    return add_to(sketch.getParentGeoFeatureGroup(), "Openings", lambda obj: Openings(obj, shell.Case, shell.Part, sketch), "ViewProviderOpenings", sketch)
