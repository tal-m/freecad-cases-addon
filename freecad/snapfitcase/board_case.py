# SPDX-License-Identifier: MIT
"""The parametric board case: a circuit board with a battery tray above it, in one box."""

import FreeCAD as App
import Part

from . import battery, battery_case, board, geometry, naming
from . import case as model

FASTENERS = battery_case.FASTENERS
CONNECTIONS = [battery_case.CONNECTIONS[0], battery_case.CONNECTIONS[2]]
HOLDING = ["Snaps", "Screws"]
PLACING = ["Automatic", "Manual"]
ROTATIONS = ["0", "90", "180", "270"]


def _pick(rows, names, **changes):
    """Parameters of the other cases by name; changes: {name: (default, description)}"""
    known = {row[0]: row for row in rows}
    return [(*known[n][:3], *changes.get(n, known[n][3:])) for n in names]


# name, type, group, default, description
PARAMETERS = [
    ("BoardThickness", "App::PropertyLength", "Board", 1.6, "Thickness of the bare board"),
    ("BoardToBottom", "App::PropertyLength", "Board", 8.0,
     "Free height between the board and the bottom of the case: the tallest part on that side, or a display's "
     "distance from its window"),
    ("BoardToTray", "App::PropertyLength", "Board", 13.0,
     "Free height between the board and the battery tray, and the length of the spacers. Leave room for the solder tabs"),
    ("BoardScrews", "App::PropertyEnumeration", "Board", board.ROUTES,
     "From the board into the tray: both are one unit. From the tray into the case: into posts under the board, all from above. "
     "From below the case into the tray: the same posts, with holes in the bottom. "
     "From the tray, nut under the board: one unit that comes apart from above"),
    ("FastenWith", "App::PropertyEnumeration", "Board", FASTENERS, "What the board's screws hold on to, in the tray or the posts"),
    ("BoardScrewLength", "App::PropertyLength", "Board", 0.0,
     "Length of the board's screws without the head; 0 for the shortest common one that fits. The mounting holes set their diameter"),
    ("InsertHole", "App::PropertyLength", "Board", 0.0, "Hole for a heat-set insert; 0 for the usual one"),
    ("InsertLength", "App::PropertyLength", "Board", 0.0, "Length of the heat-set inserts; 0 for the usual one"),
    ("SpacerDiameter", "App::PropertyLength", "Board", 0.0, "Outside diameter of the spacers; 0 to choose one"),
    ("TrayHeldBy", "App::PropertyEnumeration", "Tray", HOLDING,
     "What holds the unit of board and tray in the case: spring fingers, or two screws from above into posts at the walls, "
     "which can make the case a little larger"),
    ("HoldingScrewDiameter", "App::PropertyLength", "Tray", 3.0, "Nominal diameter of the screws that hold the tray in the case"),
    ("TrayPlacing", "App::PropertyEnumeration", "Tray", PLACING,
     "Automatic: where the case is smallest, and then where the batteries are lowest. Manual: use the values below"),
    ("TrayRotation", "App::PropertyEnumeration", "Tray", ROTATIONS, "Direction of the batteries; 0 is along the sketch's X"),
    ("TrayX", "App::PropertyDistance", "Tray", 0.0, "Centre of the tray from the centre of the board"),
    ("TrayY", "App::PropertyDistance", "Tray", 0.0, "Centre of the tray from the centre of the board"),
    ("TrayThickness", "App::PropertyLength", "Tray", 1.2, "Thickness of the tray's floor"),
    *_pick(battery_case.PARAMETERS, [r[0] for r in battery_case.PARAMETERS if r[2] in ("Batteries", "Contacts") and not r[0].startswith("Wire")],
           Connections=(CONNECTIONS, "Tabs through the floor: the solder tabs of the plus and minus contacts reach below the tray. "
                        "No contact wiring: slots for the contacts, but no holes")),
    *_pick(battery_case.PARAMETERS, ["CaseLength", "CaseWidth"],
           CaseLength=(0.0, "Outside length along the sketch's X, without latches and hinges; 0 for as short as possible"),
           CaseWidth=(0.0, "Outside width along the sketch's Y, without latches and hinges; 0 for as narrow as possible")),
    *_pick(model.PARAMETERS, ["SplitHeight", "SideWallThickness", "BottomThickness", "TopThickness", "GasketThickness"],
           SplitHeight=(0.0, "Height of the base's rim above the inside of the bottom; 0 to choose one")),
    *[r for r in model.PARAMETERS if r[2] in ("Closure", "Hinge and latches") and r[0] != "NutClearance"],
    *_pick(model.PARAMETERS, ["NozzleDiameter", "LayerHeight", "FitClearance"]),
    ("NutClearance", "App::PropertyLength", "Printing", 0.15,
     "Gap per side around nuts. Raise it if they are hard to push in, lower it if they fall out"),
]
FORMULAS = {k: v for k, v in battery_case.FORMULAS.items() if k != "WireHole"}
PLACES = {"Bottom": "Base", "Front": "Base", "Back": "Base", "Left": "Base", "Right": "Base", "Top": "Lid"}


def shown(case):
    """{parameter or group: whether it is used}"""
    latch, manual = case.Closure == model.LATCHES, case.TrayPlacing == PLACING[1]
    unit, loose_nut = case.BoardScrews in board.IN_ONE, case.BoardScrews == board.NUT_BELOW
    held = unit and case.TrayHeldBy == HOLDING[1]
    inserts = held or case.FastenWith == FASTENERS[0] and not loose_nut
    return {
        "Hinge and latches": case.Closure in model.HINGED,
        **{name: latch for name in ("LatchStyle", "ScrewDiameter", "ScrewLength", "TeardropHoles")},
        "FastenWith": not loose_nut,
        "TrayHeldBy": unit,
        "HoldingScrewDiameter": held,
        "InsertHole": inserts,
        "InsertLength": inserts,
        "NutClearance": latch or case.FastenWith == FASTENERS[1] and not loose_nut,
        "TrayRotation": manual,
        "TrayX": manual,
        "TrayY": manual,
        "ContactTabLength": case.Connections == CONNECTIONS[0],
        "ContactTabWidth": case.Connections == CONNECTIONS[0],
        "DividerHeight": case.BatteryCount > 1,
        "BatterySpacing": case.BatteryCount > 1,
        "DoubleContactWidth": case.BatteryCount > 1 and case.Wiring == battery_case.WIRING[0],
    }


class BoardCase(model.Case):
    PARAMETERS = PARAMETERS
    PARTS = (*model.Case.PARTS, "Tray")

    def __init__(self, obj):
        obj.Proxy = self
        self._add_properties(obj)
        obj.BatteryType = "AA"
        obj.BatteryCount = 2
        for name, formula in FORMULAS.items():
            obj.setExpression(name, formula)

    def _add_properties(self, obj):
        add = obj.addProperty
        add("App::PropertyLinkSubGlobal", "Source", "Board",
            "Sketch with the board's outline, including free space beside it, and a circle for each mounting hole")
        add("App::PropertyBool", "Reversed", "Board", "Turn the case over, so that its bottom is on the other side of the sketch")
        self._add_parameters(obj)
        add("App::PropertyString", "Contacts", "Result", "Battery contacts to buy", 1)
        add("App::PropertyString", "Size", "Result", "Outside length, width and height, without latches and hinges", 1)
        add("App::PropertyString", "TrayAt", "Result", "Where the tray is: its rotation, and the centre's distance from the board's", 1)
        add("App::PropertyPlacement", "Frame", "Internal", "", 4)
        self._add_results(add)
        for name in ("ContentsShape", "SpacersShape"):
            add("Part::PropertyPartShape", name, "Internal", "", 4)
        for name in PLACES:
            add("App::PropertyPlacement", name + "Plane", "Internal", "", 4)

    def onChanged(self, obj, name):
        if name == "BatteryType":
            battery_case.fill_in(obj, name)

    def _params(self, obj):
        manual = obj.TrayPlacing == PLACING[1]
        shell = geometry.Params(
            total_height=0.0,
            split_height=0.0,
            nozzle=obj.NozzleDiameter.Value,
            layer=obj.LayerHeight.Value,
            side=obj.SideWallThickness.Value,
            bottom=obj.BottomThickness.Value,
            top=obj.TopThickness.Value,
            gasket=obj.GasketThickness.Value,
            **model.closure(obj),
        )
        return board.BoardParams(
            cells=battery.BatteryParams(**battery_case.cells(obj)),
            shell=shell,
            thickness=obj.BoardThickness.Value,
            below=obj.BoardToBottom.Value,
            above=obj.BoardToTray.Value,
            floor=obj.TrayThickness.Value,
            route=obj.BoardScrews,
            nuts=obj.FastenWith == FASTENERS[1],
            holder=obj.HoldingScrewDiameter.Value if obj.BoardScrews in board.IN_ONE and obj.TrayHeldBy == HOLDING[1] else 0.0,
            insert_hole=obj.InsertHole.Value,
            insert_length=obj.InsertLength.Value,
            screw_length=obj.BoardScrewLength.Value,
            spacer=obj.SpacerDiameter.Value,
            split=obj.SplitHeight.Value,
            length_total=obj.CaseLength.Value,
            width_total=obj.CaseWidth.Value,
            rotation=int(obj.TrayRotation) if manual else None,
            x=obj.TrayX.Value,
            y=obj.TrayY.Value,
        )

    def compute(self, obj):
        """(frame, result, parameters, warnings).  The outline sketches need it as well."""
        frame, outer, inner, edges, warnings = model.read_wires(obj.Source, obj.Reversed)
        holes, others = [], 0
        for w in inner:
            curve = w.Edges[0].Curve
            if len(w.Edges) == 1 and curve.TypeId == "Part::GeomCircle":
                spot = Part.Vertex(curve.Center)
                name = min(edges, key=lambda e: abs(e[1].Curve.Radius - curve.Radius) + (e[1].Curve.Center - curve.Center).Length if e[1].Curve.TypeId == "Part::GeomCircle" else 1e9)[0]
                holes.append(board.Hole(name, spot.Point.x, spot.Point.y, 2 * curve.Radius))
            else:
                others += 1
        if others:
            warnings.append("Shapes inside the board's outline that are not circles are ignored.")
        params = self._params(obj)
        rim = [(n, e) for n, e in edges if Part.Vertex(e.valueAt((e.FirstParameter + e.LastParameter) / 2)).distToShape(outer)[0] < 1e-5]
        return frame, board.build(outer, holes, params, rim), params, holes, warnings

    def execute(self, obj):
        frame, result, params, holes, warnings = self.compute(obj)
        # The sketch is on the side of the board that faces the bottom.
        obj.Frame = frame.multiply(App.Placement(App.Vector(0, 0, -params.below), App.Rotation()))
        obj.Contacts = result.contacts
        obj.Size = " x ".join(f"{v:.1f}" for v in result.size) + " mm"
        obj.TrayAt = f"{result.rotation} degrees, X {result.offset[0]:.2f} mm, Y {result.offset[1]:.2f} mm"
        obj.ContentsShape, obj.SpacersShape = result.contents, result.spacers
        for name, (placement, _lines) in result.faces.items():
            setattr(obj, name + "Plane", placement)
        self.lines = {name: lines for name, (_placement, lines) in result.faces.items()}
        self._store(obj, result, warnings, naming.for_board(result, params, holes))


class Outline:
    """A sketch with the outlines of the case on one of its faces, to measure from.

    Each line keeps its identity in the sketch as long as it exists, whatever else changes."""

    def __init__(self, obj, case, face):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyString", "CaseFace", "Case", "The face of the case it is on")
        obj.addProperty("App::PropertyStringList", "LineNames", "Case", "What each line is: the first is Edge1, and so on")
        for name in ("CaseFace", "LineNames"):
            obj.setEditorMode(name, 1)  # a sketch would not let a script change a read-only property
        obj.Case, obj.CaseFace = case, face

    def execute(self, obj):
        known = getattr(obj.Case.Proxy, "lines", None)
        if known is None:  # after loading a file, if the case itself has not been recomputed
            result = obj.Case.Proxy.compute(obj.Case)[1]
            known = obj.Case.Proxy.lines = {name: lines for name, (_placement, lines) in result.faces.items()}
        wanted = dict(known[obj.CaseFace])
        names = list(obj.LineNames)
        shapes = obj.Geometry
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

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _reshape(shape, like):
    """Move a sketch's line to where another one is, so that it stays the same line."""
    if like.TypeId == "Part::GeomLineSegment":
        shape.StartPoint = like.StartPoint + App.Vector(1e5, 1e5, 0)  # the ends may never meet on the way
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


class Drawn:
    """Shapes in place in the case that are not Bodies: the spacers, and what to look at."""

    def __init__(self, obj, case, part):
        obj.Proxy = self
        obj.addProperty("App::PropertyLinkGlobal", "Case", "Case", "The case this belongs to")
        obj.addProperty("App::PropertyString", "Part", "Case", "Which part of the case", 1)
        obj.Case, obj.Part = case, part

    def execute(self, obj):
        obj.Shape = getattr(obj.Case, obj.Part + "Shape").copy()
        obj.Placement = obj.Case.Frame

    def dumps(self):
        return None

    def loads(self, state):
        return None


def create(doc, obj, subs=()):
    """Create a board case from a sketch.  The document still needs case.update(doc) or a recompute."""
    case = doc.addObject("App::FeaturePython", "BoardCase")
    BoardCase(case)
    case.Label = "Board case parameters"
    case.Source = (obj, list(subs) or [""])
    asm = model.assemble(case, "BoardAssembly", "Board case")
    bodies = model._structure(case)[2]

    # Planes and outlines, in the bodies so that they move with them
    for face, part in PLACES.items():
        body = bodies[part]
        tip = body.Tip
        plane = body.newObject("PartDesign::Plane", face + "Plane")
        plane.Label = f"{face} plane"
        sketch = body.newObject("Sketcher::SketchObjectPython", face + "Outline")
        Outline(sketch, case, face)
        sketch.MakeInternals = False  # its lines cross, and are only there to measure from
        sketch.Label = f"{face} outline"
        for o in (plane, sketch):
            o.setExpression("Placement", f"{case.Name}.{face}Plane")
        body.Tip = tip
        if App.GuiUp:
            sketch.ViewObject.Proxy = 0
            plane.ViewObject.Visibility = sketch.ViewObject.Visibility = False
    drawn = []
    for name, part, label in (("Spacers", "Spacers", "Spacers"), ("Contents", "Contents", "Board, screws and batteries (not to print)")):
        o = doc.addObject("Part::FeaturePython", name)
        Drawn(o, case, part)
        o.Label = label
        asm.addObject(o)
        drawn.append(o)
    if App.GuiUp:
        from . import gui

        gui.ViewProviderBoard(case.ViewObject)
        for o, colour in zip(drawn, ((0.93, 0.55, 0.23), (0.80, 0.68, 0.38))):
            gui.ViewProviderPart(o.ViewObject)
            o.ViewObject.ShapeAppearance = App.Material(DiffuseColor=colour)
    return case
