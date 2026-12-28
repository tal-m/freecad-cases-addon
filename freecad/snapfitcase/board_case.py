# SPDX-License-Identifier: MIT
"""The parametric board case: a circuit board with batteries above or beside it, or none, in one box."""

import FreeCAD as App
import Part

from . import assembly, naming, parameters, source
from .battery_case import CASE_LENGTH, CASE_WIDTH, CELL_FORMULAS, CELLS, CHANNELS, UNWIRED, WIRES, CellCase, cells, is_loading
from .case import Proxy
from .geometry import board_case, board_shape
from .geometry.batteries import CLOSURES, COVER, HINGE_LATCH, HINGED, LIDLESS, SCREWED, SLIDE_SNAP, BatteryParams
from .geometry.boards import ALONE, LAYOUTS, NUT_BELOW, ROUTES, STACKED, TWO_LIDS, UNIT, BoardParams, Hole
from .geometry.cutouts import is_circle
from .geometry.solids import V
from .outline_case import SCREWS as MAIN_SCREWS
from .outline_case import (
    CLOSING, HINGE, INSIDE, LATCHES, PIVOT_PARAMETERS, SPLIT_HEIGHT, ShellCase, lid_screws, shell, unsuitable,
)
from .outline_case import CLOSURES as SHELL_CLOSURES
from .parameters import (
    DISTANCE, FASTENERS, HIDDEN, INSERT, INSERTS, NUT_CLEARANCE, NUTS, PINS, PRINTING, READ_ONLY, USUAL_INSERT, WALLS, Parameter,
)

SNAPS, SCREWS = HOLDING = ["Snaps", "Screws"]
AUTOMATIC, MANUAL = PLACING = ["Automatic", "Manual"]
FILLS, LEAST = TRAY_SIZES = ["Fills the case", "As small as possible"]
PLACES = {"Bottom": "Base", "Front": "Base", "Back": "Base", "Left": "Base", "Right": "Base", "Top": "Lid"}
ON_LID, ON_BASE = STANDS = ["Lid (batteries below)", "Base (board below)"]
IN_BASE, IN_LID = MOUNTS = ["Base", "Lid"]
ANY = "Automatic"
ALONG, TOWARD = "Along the board", "Toward the board"
TRAY_TABS = "Tabs through bottom of tray"
CONNECTIONS = [TRAY_TABS, CHANNELS, UNWIRED]
BATTERY_LIDS = [SLIDE_SNAP, *(c for c in CLOSURES if c not in (SLIDE_SNAP, COVER, HINGE_LATCH, *LIDLESS))]

LAYOUT = [
    Parameter(
        "Layout", "Layout", LAYOUTS, "Layout",
        "Stacked: the batteries are in a tray above the board, for the smallest footprint. "
        "Side by side: they are next to the board, for a flat case without a tray. "
        "With a separate battery lid the board stays covered while you change batteries. "
        "No batteries: only the board, on posts in the base or the lid",
    ),
    Parameter(
        "BoardFixedTo", "Layout", MOUNTS, "Board fixed to",
        "What has the posts for the board if there are no batteries. On the lid, a display or buttons stay at the same distance from it, "
        "and the board comes out with the lid",
    ),
    Parameter(
        "StandsOn", "Layout", STANDS, "Stands on",
        "Which way up a stacked case is used. On its lid the batteries are at the bottom, and latches turn on the base, so that "
        "they are opened from below as well. It is printed the same way",
    ),
    Parameter(
        "BatterySide", "Layout", [ANY, "Right", "Left", "Back", "Front"], "Batteries at the",
        "Side of the board. Automatic: where the case is smallest",
    ),
    Parameter("BatteriesRun", "Layout", [ANY, ALONG, TOWARD], "Batteries point", "Direction of the batteries. Automatic: where the case is smallest"),
    Parameter(
        "BatteryLidType", "Layout", BATTERY_LIDS, "Battery lid",
        "How the battery lid closes. Engagement, tabs, hinge style and screws are those of the main lid",
    ),
]

BOARD = [
    Parameter("BoardThickness", "Board", 1.6, "Board thickness", "Thickness of the bare board"),
    Parameter(
        "BoardToBottom", "Board", 8.0, "Board to bottom",
        "Free height between the board and the bottom of the case: the tallest part on that side, or a display's distance from its window",
    ),
    Parameter(
        "BoardToTray", "Board", 13.0, "Board to tray or lid",
        "Free height between the board and the battery tray, and the length of the spacers; leave room for the solder tabs. "
        "Without a tray: free height between the board and the lid, and the length of posts in the lid",
    ),
    Parameter(
        "BoardScrews", "Board", ROUTES, "Screws go",
        "From the board into the tray: both are one unit. From the tray into the case: into posts under the board, all from above. "
        "From below the case into the tray: the same posts, with holes in the bottom. "
        "From the tray, nut under the board: one unit that comes apart from above",
    ),
    Parameter("FastenWith", "Board", FASTENERS, "Screw into", "What the board's screws hold on to, in the tray or the posts"),
    Parameter(
        "BoardScrewDiameter", "Board", 0.0, "Screw diameter (0 = smallest)",
        "Nominal diameter of the board's screws, e.g. 2 for M2; 0 for the smallest whose head and nut do not slip through the mounting holes",
    ),
    Parameter(
        "BoardScrewLength", "Board", 0.0, "Screw length (0 = automatic)",
        "Length of the board's screws without the head; 0 for the shortest common one that fits",
    ),
    *(p.but(group="Board", **USUAL_INSERT[p.name]) for p in INSERT),
    Parameter("SpacerDiameter", "Board", 0.0, "Spacer diameter (0 = automatic)", "Outside diameter of the spacers; 0 to choose one"),
]
TRAY = [
    Parameter(
        "TrayHeldBy", "Tray", HOLDING, "Held in the case by",
        "What holds the unit of board and tray in the case: spring fingers, or two screws from above into posts at the walls, "
        "which can make the case a little larger",
    ),
    Parameter(
        "HoldingScrewDiameter", "Tray", 2.0, "Holding screw diameter", "Nominal diameter of the screws that hold the tray in the case"
    ),
    Parameter(
        "TrayPlacing", "Tray", PLACING, "Position",
        "Automatic: where the case is smallest, and then where the batteries are lowest. "
        "In a case with the shape of the board, also at other angles. Manual: use the values below",
    ),
    Parameter(
        "TrayRotation", "Tray", ["0", "90", "180", "270"], "Rotation (degrees)", "Direction of the batteries; 0 is along the sketch's X"
    ),
    Parameter("TrayX", "Tray", 0.0, "Offset in X", "Centre of the tray from the centre of the board", DISTANCE),
    Parameter("TrayY", "Tray", 0.0, "Offset in Y", "Centre of the tray from the centre of the board", DISTANCE),
    Parameter(
        "TraySize", "Tray", TRAY_SIZES, "Size",
        "Fills the case: its floor covers the electronics. As small as possible: only around the batteries and the board's screws, "
        "with arms to the walls if the tray is held there",
    ),
    Parameter("TrayThickness", "Tray", 1.2, "Tray thickness", "Thickness of the tray's floor"),
]


class BoardCase(CellCase, ShellCase):
    TITLE = "Board case"
    REVERSED = "Board", "Bottom of the case on the other side of the sketch"  # group and label in the panel
    SIZE = CellCase.SIZE + ", without what stands out for the closure"
    PARTS = (*CellCase.PARTS, "Tray", "BatteryLid")
    LIDS = ("Lid", "BatteryLid")
    MORE_SHAPES = ("Contents", "Spacers")
    PARAMETERS = [
        *LAYOUT,
        *BOARD,
        *TRAY,
        *parameters.changed(
            CELLS,
            Connections=dict(
                default=CONNECTIONS,
                tip="Tabs through bottom of tray: the solder tabs of the plus and minus contacts stick out above the board. "
                "Wire channels: wires run inside the tray to one hole above the board; the tray is a little longer. "
                "To a board beside the batteries, wires go through the wall. "
                "No contact wiring: slots for the contacts, but no holes or channels",
            ),
        ),
        next(p for p in WIRES if p.name == "WireDiameter"),
        CASE_LENGTH.but(tip="Outside length along the sketch's X, without latches and hinges; 0 for as short as possible"),
        CASE_WIDTH.but(tip="Outside width along the sketch's Y, without latches and hinges; 0 for as narrow as possible"),
        Parameter(
            "CaseHeight", "Case", 0.0, "Total height (0 = smallest)",
            "Outside height; 0 for as low as possible. Extra height goes under the lid, or below a board that is fixed to the lid. "
            "With a separate battery lid, that part stays as low as it can be",
            step=1.0,
        ),
        SPLIT_HEIGHT.but(
            default=0.0, label="Split height (0 = automatic)", tip="Height of the base's rim above the inside of the bottom; 0 to choose one"
        ),
        *WALLS,
        *parameters.changed(
            CLOSING,
            Closure=dict(
                default=[*SHELL_CLOSURES, *INSIDE],
                tip="Snap tabs on the lid, separate slide-on clips, a hinge on one side with latches or spring catches opposite, "
                "or screws into posts at the corners, for a case that is rarely opened. "
                "With the snaps or spring catches inside, nothing sticks out there, but the wall is 3 or 5 mm thicker",
            ),
            ScrewDiameter=dict(label="Latch and hinge screw diameter"),
            ScrewLength=dict(label="Latch and hinge screw length"),
        ),
        *PRINTING,
        NUT_CLEARANCE.but(group="Printing", tip=NUT_CLEARANCE.tip.replace("the nuts", "nuts")),
    ]
    FORMULAS = CELL_FORMULAS
    ACTUAL = {"CaseLength": "ActualLength", "CaseWidth": "ActualWidth", "CaseHeight": "ActualHeight", "SplitHeight": "ActualSplitHeight"}

    def actual(self, result):
        return *result.size, result.shell.split_height

    def add_properties(self, obj):
        add = obj.addProperty
        add(
            "App::PropertyLinkSubGlobal", "Source", "Board",
            "Sketch with the board's outline, including free space beside it, and a circle for each mounting hole",
        )
        add("App::PropertyBool", "Reversed", "Board", "Turn the case over, so that its bottom is on the other side of the sketch")
        super().add_properties(obj)
        add("App::PropertyString", "TrayAt", "Result", "Where the batteries are: their rotation, and the centre's distance from the board's", READ_ONLY)
        for name in ("Frame", *(face + "Plane" for face in PLACES)):
            add("App::PropertyPlacement", name, "Internal", "", HIDDEN)
        add("App::PropertyStringList", "Unsuitable", "Internal", "Choices that the board's shape has no sides for", HIDDEN)

    def unsuitable(self, obj):
        return obj.Unsuitable

    def uses(self, obj, part):
        if part == "Tray":
            return obj.Layout == STACKED
        if part == "BatteryLid":
            return obj.Layout == TWO_LIDS
        return super().uses(obj, part)

    def hinged(self, obj, lid="Lid"):
        return obj.BatteryLidType in HINGED if lid == "BatteryLid" else super().hinged(obj)

    def clip_carrier(self, obj):
        if obj.Closure == LATCHES and obj.Layout == STACKED and obj.StandsOn == ON_LID:
            return "Base"
        return super().clip_carrier(obj)

    def screwed(self, obj):
        return super().screwed(obj) or obj.Layout == TWO_LIDS and obj.BatteryLidType in SCREWED

    def onChanged(self, obj, name):
        super().onChanged(obj, name)
        if name == "Layout" and "ContentsShape" in obj.PropertiesList and not is_loading(obj):
            # Without a tray there is nothing for the tabs to go through.
            now = obj.Connections
            choices = CONNECTIONS if obj.Layout == STACKED else CONNECTIONS[1:]
            obj.Connections = choices
            obj.Connections = now if now in choices else CHANNELS

    def has_channels(self, obj):
        """Whether wires run inside to the board."""
        return obj.Connections == CHANNELS

    def shown(self, obj):
        alone = obj.Layout == ALONE
        stacked, two_lids = obj.Layout == STACKED, obj.Layout == TWO_LIDS
        in_one, nut_below = stacked and obj.BoardScrews in (UNIT, NUT_BELOW), stacked and obj.BoardScrews == NUT_BELOW
        held = in_one and obj.TrayHeldBy == SCREWS
        main_hinge, manual = self.hinged(obj), obj.TrayPlacing == MANUAL
        any_hinge = main_hinge or two_lids and self.hinged(obj, "BatteryLid")
        pivots = obj.Closure == LATCHES or any_hinge and obj.HingeStyle == PINS
        return {
            **ShellCase.shown(self, obj),
            **CellCase.shown(self, obj),
            "BoardFixedTo": alone,
            **dict.fromkeys(("Batteries", "Contacts"), not alone),
            "StandsOn": stacked and obj.Closure == LATCHES,
            **dict.fromkeys(("BatterySide", "BatteriesRun"), not stacked and not alone),
            "BatteryLidType": two_lids,
            HINGE: any_hinge,  # for the hinge style
            **dict.fromkeys(PIVOT_PARAMETERS, pivots),
            "HingeSide": main_hinge,
            "LatchCount": main_hinge and obj.Closure not in INSIDE,
            **dict.fromkeys(("LidScrewCount", "LidScrewPlaces"), obj.Closure == MAIN_SCREWS),
            "SnapEngagement": obj.Closure != MAIN_SCREWS or stacked or two_lids,
            **dict.fromkeys(("TabWidth", "TabSpacing"), obj.Closure != MAIN_SCREWS or two_lids),
            **dict.fromkeys(("Tray", "BoardScrews", "SpacerDiameter"), stacked),
            "WireDiameter": self.has_channels(obj),
            "ContactTabWidth": obj.Connections != UNWIRED,
            "ContactTabLength": stacked and obj.Connections == TRAY_TABS,
            "FastenWith": not nut_below,
            "TrayHeldBy": in_one,
            "HoldingScrewDiameter": held,
            **dict.fromkeys(("InsertHole", "InsertLength"), held or obj.FastenWith == INSERTS and not nut_below),
            "NutClearance": pivots or self.screwed(obj) and obj.LidScrewInto == NUTS or obj.FastenWith == NUTS and not nut_below,
            **dict.fromkeys(("TrayRotation", "TrayX", "TrayY"), manual),
        }

    def params(self, obj):
        shown = self.shown(obj)
        screws = lid_screws(obj)
        if obj.BatteryLidType not in SCREWED:
            screws["screw"] = obj.ScrewDiameter.Value  # that of a hinge
        batteries = BatteryParams(
            **cells(obj),
            **parameters.values(obj, wire="WireDiameter", closure="BatteryLidType", screw_length="LidScrewLength"),
            **screws,
            channels=self.has_channels(obj),
        )
        return BoardParams(
            cells=batteries,
            shell=shell(obj, total_height=0.0, split_height=0.0, latch_on_base=self.clip_carrier(obj) == "Base"),
            **parameters.values(
                obj, thickness="BoardThickness", below="BoardToBottom", above="BoardToTray", floor="TrayThickness", route="BoardScrews",
                insert_hole="InsertHole", insert_length="InsertLength", screw="BoardScrewDiameter", screw_length="BoardScrewLength", spacer="SpacerDiameter",
                split="SplitHeight", length_total="CaseLength", width_total="CaseWidth", height_total="CaseHeight", x="TrayX", y="TrayY",
            ),
            nuts=obj.FastenWith == NUTS,
            holder=obj.HoldingScrewDiameter.Value if shown["HoldingScrewDiameter"] else 0.0,
            rotation=int(obj.TrayRotation) if shown["TrayRotation"] else None,
            least_tray=obj.TraySize == LEAST,
            layout=obj.Layout,
            on_lid=obj.BoardFixedTo == IN_LID,
            battery_side="" if obj.BatterySide == ANY else obj.BatterySide,
            toward=None if obj.BatteriesRun == ANY else obj.BatteriesRun == TOWARD,
        )

    def compute(self, obj):
        """(Source, parameters, result); self.lines are those for the outline sketches."""
        found = source.read(obj.Source, obj.Reversed)
        turn = board_shape.upright(found.outer)
        if not turn.isIdentity():  # a board drawn at an angle; its origin stays where it is
            found.frame = found.frame * turn.inverse()
            for shape in (found.outer, *found.inner, *(edge for _name, edge in found.edges)):
                shape.Placement = turn * shape.Placement
        circles = [wire for wire in found.inner if is_circle(wire)]
        if len(circles) < len(found.inner):
            found.warnings.append("Shapes inside the board's outline that are not circles are ignored.")
        params = self.params(obj)
        rim = [(name, edge) for name, edge in found.edges if _middle(edge).distToShape(found.outer)[0] < 1e-5]
        result = board_case.build(found.outer, [_hole(wire, found.edges) for wire in circles], params, rim)
        self.lines = {face: dict(lines) for face, (_placement, lines) in result.faces.items()}
        return found, params, result

    def lines_on(self, obj, face):
        """{name: geometry} for an outline sketch."""
        if not hasattr(self, "lines"):  # after loading a file, if the case itself has not been recomputed
            self.compute(obj)
        return self.lines[face]

    def execute(self, obj):
        found, params, result = self.compute(obj)
        # The sketch is on the side of the board that faces the bottom.
        obj.Frame = found.frame * App.Placement(V(0, 0, -result.below), App.Rotation())
        obj.Unsuitable = unsuitable(result.shape, params.shell, obj.Closure) if result.shape else []
        x, y = result.offset
        beside = f"{result.battery_side} of the board, " if result.battery_side else ""
        obj.TrayAt = "" if params.layout == ALONE else beside + f"{result.rotation:g} degrees, X {x:.2f} mm, Y {y:.2f} mm"
        for face, (placement, _lines) in result.faces.items():
            setattr(obj, face + "Plane", placement)
        self.store(obj, result, found.warnings, naming.for_board(result, params))


def _middle(edge):
    return Part.Vertex(edge.valueAt((edge.FirstParameter + edge.LastParameter) / 2))


def _hole(wire, edges):
    """The mounting hole for a circle, with the name of its edge in the sketch."""
    circle = wire.Edges[0].Curve
    known = [(name, edge.Curve) for name, edge in edges if edge.Curve.TypeId == "Part::GeomCircle"]
    name, _curve = min(known, key=lambda k: abs(k[1].Radius - circle.Radius) + (k[1].Center - circle.Center).Length)
    return Hole(name, circle.Center.x, circle.Center.y, 2 * circle.Radius)


# --------------------------------------------------------------------------
# Sketches to measure from
# --------------------------------------------------------------------------


class OutlineSketch(Proxy):
    """A sketch with the outlines of the case on one of its faces.

    Each line keeps its identity in the sketch as long as it exists, whatever else changes."""

    def __init__(self, obj, case, face):
        super().__init__(obj)
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyString", "CaseFace", "Case", "The face of the case it is on")
        obj.addProperty("App::PropertyStringList", "LineNames", "Case", "What each line is: the first is Edge1, and so on")
        for name in ("CaseFace", "LineNames"):
            obj.setEditorMode(name, 1)  # a sketch would not let a script change a read-only property
        obj.Case, obj.CaseFace = case, face

    def execute(self, obj):
        wanted = obj.Case.Proxy.lines_on(obj.Case, obj.CaseFace)
        names, shapes = list(obj.LineNames), obj.Geometry
        for i in reversed(range(len(names))):
            if names[i] not in wanted or wanted[names[i]].TypeId != shapes[i].TypeId:
                obj.delGeometry(i)
                names.pop(i)
        for name, line in wanted.items():
            if name not in names:
                obj.addGeometry(line, False)
                names.append(name)
        shapes = obj.Geometry
        for shape, name in zip(shapes, names):
            _reshape(shape, wanted[name])
        obj.Geometry = shapes
        if names != list(obj.LineNames):
            obj.LineNames = names
        return False  # FreeCAD goes on with its own part of the work


def _reshape(shape, like):
    """Move a sketch's line to where another one is, so that it stays the same line."""
    if like.TypeId == "Part::GeomLineSegment":
        shape.StartPoint = like.StartPoint + V(1e5, 1e5, 0)  # the ends may never meet on the way
        shape.EndPoint = like.EndPoint
        shape.StartPoint = like.StartPoint
    elif like.TypeId in ("Part::GeomCircle", "Part::GeomArcOfCircle"):
        shape.Center, shape.Radius = like.Center, like.Radius
        if like.TypeId == "Part::GeomArcOfCircle":
            shape.setParameterRange(like.FirstParameter, like.LastParameter)
    else:
        shape.buildFromPolesMultsKnots(
            like.getPoles(), like.getMultiplicities(), like.getKnots(), like.isPeriodic(), like.Degree, like.getWeights()
        )


def _add_face(case, body, face):
    """A plane and an outline on one of the outside faces, in the Body so that they move with it."""
    tip = body.Tip
    plane = body.newObject("PartDesign::Plane", face + "Plane")
    plane.Label = f"{face} plane"
    sketch = body.newObject("Sketcher::SketchObjectPython", face + "Outline")
    OutlineSketch(sketch, case, face)
    sketch.MakeInternals = False  # its lines cross, and are only there to measure from
    sketch.Label = f"{face} outline"
    for o in (plane, sketch):
        o.setExpression("Placement", f"{case.Name}.{face}Plane")
    body.Tip = tip
    if App.GuiUp:
        sketch.ViewObject.Proxy = 0
        plane.ViewObject.Visibility = sketch.ViewObject.Visibility = False


def create(doc, obj, subs=()):
    """Create a board case from a sketch.  The document still needs joints.update(doc) or a recompute."""
    case = assembly.new_case(doc, BoardCase, "BoardCase", "ViewProviderBoard")
    case.Source = (obj, list(subs) or [""])
    bodies = assembly.assemble(case, "BoardAssembly")
    for face, part in PLACES.items():
        _add_face(case, bodies[part], face)
    assembly.draw(case, "Spacers", "Spacers", "Spacers")
    assembly.draw(case, "Contents", "Contents", "Board, screws and batteries (not to print)")
    return case
