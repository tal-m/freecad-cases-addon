# SPDX-License-Identifier: MIT
"""The parametric case: around an outline, a circuit board, a board inside an outline, or only batteries.

There may be batteries in the others as well, above or beside the board."""

from dataclasses import replace

import Part

from . import assembly, faces, joints, naming, parameters, preferences, source
from .battery_cells import CELLS, CHANNELS, CONNECTIONS, FORMULAS, THROUGH_FLOOR, UNWIRED, WIRES, CellCase, cells
from .case import is_loading
from .closures import CLOSING, HINGE, PIVOT_PARAMETERS, ShellCase, shell, unsuitable
from .geometry.basics.notes import DROPS, Note
from .geometry.basics.outline import Outline
from .geometry.basics.solids import V, CaseError
from .geometry.closures import rim_snaps
from .geometry.closures.kinds import (
    BOTTOM, CLIPS, CLOSURES, COVER, CURVED, DRAW, HINGED, INSIDE_SNAP, LATCHES, LIDLESS, OPEN, PINS, PLACED, SCREWED, SCREWS, SCREWS_INSIDE, SCREWS_OUTSIDE,
    SIDE, SLIDING, SLOTS_INSIDE, SNAP,
)
from .geometry.contents import board_shape, sketch_case, upright
from .geometry.contents.batteries import BatteryParams
from .geometry.contents.boards import (
    ALONE, IN_ONE, LAYOUTS, LYING, NUT_BELOW, ONE_LID, ROUTES, SIDES, STACKED, TWO_LIDS, UPRIGHT, Blocked, BoardParams, Drawing, Hole,
)
from .geometry.on_walls.site import is_circle
from .parameters import DISTANCE, FASTENERS, HIDDEN, INSERTS, NUTS, NUT_CLEARANCE, PRINTING, READ_ONLY, WALLS, Parameter, insert_sizes

GROUP = "Sketches"
HELD_BY_SNAPS, HELD_BY_SCREWS, LOOSE, FRICTION = HOLDING = ["Snaps", "Screws", "Ribs, loose", "Ribs, friction"]
AUTOMATIC, MANUAL = PLACING = ["Automatic", "Manual"]
FILLS, LEAST = TRAY_SIZES = ["Fills the case", "As small as possible"]
ON_LID, ON_BASE = STANDS = ["Lid (batteries below)", "Base (board below)"]
IN_BASE, IN_LID = MOUNTS = ["Base", "Lid"]
ANY = "Automatic"
# The choices of a parameter that depend on the layout: {name: (all, {layout: those that it has})}.  The first is then chosen if the chosen one is missing.
UNTABBED = [CHANNELS, UNWIRED]  # without a tray there is nothing for the tabs to go through
FITTING = {
    "Connections": (CONNECTIONS, {ONE_LID: UNTABBED, TWO_LIDS: UNTABBED}),
    "BoardScrews": (ROUTES, {UPRIGHT: list(IN_ONE)}),
    "TrayHeldBy": (HOLDING, {UPRIGHT: [LOOSE, FRICTION]}),
}
ALONG, TOWARD = "Along the board", "Toward the board"
# The others would need the side where the board is, or could not be opened beside the main lid.
BATTERY_LIDS = [*SLIDING, *(c for c in CLOSURES if c not in (SNAP, CLIPS, LATCHES, COVER, *SLIDING, *LIDLESS))]

KIND = "Kind of case"  # the group of what decides which other parameters there are
LAYOUT = [
    Parameter(
        "Layout", KIND, LAYOUTS, "Layout",
        "Stacked: the batteries are in a tray above the board, for the smallest footprint. "
        "Stacked, upright: board and tray slide together into a deep base, and come out to change the batteries. The opening is small and near the top. "
        "Side by side: they are next to the board, for a flat case without a tray. "
        "With a separate battery lid the board stays covered while you change batteries. "
        "No batteries: an empty case, or only the board, on posts in the base or the lid. "
        "Batteries on the bottom: there is no board. The case is as small as the batteries allow, or follows an outline",
    ),
    Parameter(
        "BoardFixedTo", KIND, MOUNTS, "Board fixed to",
        "What has the posts for the board if there are no batteries. On the lid, a display or buttons stay at the same distance from it, "
        "and the board comes out with the lid",
    ),
    Parameter(
        "StandsOn", KIND, STANDS, "Stands on",
        "Which way up a stacked case is used. On its lid the batteries are at the bottom, and latches turn on the base, so that "
        "they are opened from below as well. Draw latches always have their lever on the base, unless they are turned over. It is printed the same way",
    ),
    Parameter(
        "UpperEnd", KIND, [ANY, "Right", "Left", "Back", "Front"], "Upper end",
        "Which side of the board, as seen in its sketch, is at the top of an upright case. Automatic: one of the short sides, "
        "or with an outline the one on the side that its sketch faces",
    ),
    Parameter(
        "BatterySide", KIND, [ANY, "Right", "Left", "Back", "Front"], "Batteries at the",
        "Side of the board. Automatic: where the case is smallest",
    ),
    Parameter("BatteriesRun", KIND, [ANY, ALONG, TOWARD], "Batteries point", "Direction of the batteries. Automatic: where the case is smallest"),
    Parameter(
        "BatteryLidType", KIND, BATTERY_LIDS, "Battery lid",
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
        "BoardToTray", "Board", 11.0, "Board to tray or lid",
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
    *insert_sizes("Board"),
    Parameter("SpacerDiameter", "Board", 0.0, "Spacer diameter (0 = automatic)", "Outside diameter of the spacers; 0 to choose one"),
]
TRAY = [
    Parameter(
        "TrayHeldBy", "Tray", HOLDING, "Held in the case by",
        "What holds the unit of board and tray in the case: spring fingers, or two screws from above into posts at the walls, "
        "which can make the case a little larger. Or only ribs, with the lid to keep it down: loose, to just lift it out, "
        "or with ridges that squeeze the tray, so that it does not rattle",
    ),
    Parameter(
        "TraySqueeze", "Tray", 0.15, "Squeeze per side", "How far the friction ridges reach into the tray's edge, usually 0.1 to 0.3 mm; more for a tighter fit"
    ),
    Parameter(
        "HoldingScrewDiameter", "Tray", 2.0, "Holding screw diameter", "Nominal diameter of the screws that hold the tray in the case"
    ),
    Parameter(
        "TrayPlacing", "Tray", PLACING, "Position",
        "Automatic: where the case is smallest, and then where the batteries are lowest. "
        "In a case that follows a shape, also at other angles. Manual: use the values below",
    ),
    Parameter(
        "TrayRotation", "Tray", ["0", "90", "180", "270"], "Rotation (degrees)", "Direction of the batteries; 0 is along the sketch's X"
    ),
    Parameter("TrayX", "Tray", 0.0, "Offset in X", "Centre of the tray from the centre of the board, or of the outline if there is no board", DISTANCE),
    Parameter("TrayY", "Tray", 0.0, "Offset in Y", "Centre of the tray from the centre of the board, or of the outline if there is no board", DISTANCE),
    Parameter(
        "TraySize", "Tray", TRAY_SIZES, "Size",
        "Fills the case: its floor covers the electronics. As small as possible: only around the batteries and the board's screws, "
        "with arms to the walls if the tray is held there",
    ),
    Parameter("TrayThickness", "Tray", 1.2, "Tray thickness", "Thickness of the tray's floor"),
]


class SketchCase(CellCase, ShellCase):
    TITLE = "Case"
    # {property: (label in the panel, text while it is not set, tip)}
    SKETCHES = {
        "Outline": (
            "Outline", "automatic",
            "Sketch, flat face or closed edges with the inside of the walls, which the case then follows. "
            "If it is perpendicular to the board, the board and batteries stand upright in the case. "
            "If it is not set, the case is as large as its contents need",
        ),
        "Board": (
            "Board", "none",
            "Sketch with the edge of a circuit board, including free space beside it, and a circle for each mounting hole. "
            "If it is that of the outline too, the board is a shape in it around the circles, or else as large as the outline",
        ),
    }
    REVERSED = GROUP, "Bottom of the case on the other side of the sketch"  # group and label in the panel
    PARTS = (*CellCase.PARTS, "Tray", "BatteryLid")
    LIDS = ("Lid", "BatteryLid")
    MORE_SHAPES = ("Contents", "Spacers", "LatchPrint")
    LOOSE = {"Spacers": "Spacer"}
    PARAMETERS = [
        LAYOUT[0],
        *(p.but(group=KIND) for p in CLOSING if p.name in ("Closure", "BareSide")),
        *LAYOUT[1:],
        Parameter(
            "CaseLength", "Case", 0.0, "Total length (0 = smallest)",
            "Outside length along the sketch's X, or along the batteries if there is no sketch; without latches and hinges. 0 for as short as possible",
            step=1.0,
        ),
        Parameter(
            "CaseWidth", "Case", 0.0, "Total width (0 = smallest)",
            "Outside width along the sketch's Y, or across the batteries if there is no sketch; without latches and hinges. 0 for as narrow as possible",
            step=1.0,
        ),
        Parameter(
            "CaseHeight", "Case", 0.0, "Total height (0 = smallest)",
            "Outside height; 0 for as low as possible. Extra height goes under the lid, or below a board that is fixed to the lid, "
            "or below batteries on the bottom. "
            "With a separate battery lid, that part stays as low as it can be",
            step=1.0,
        ),
        Parameter(
            "InsideHeight", "Case", 30.0, "Inside height",
            "Free height in a case without a board: from the bottom to the lid, or to the tray with the batteries",
        ),
        Parameter("SplitHeight", "Case", 0.0, "Split height (0 = automatic)",
                  "Height of the base's rim above the inside of the bottom. "
                  "In a stacked case it can be as low as the board, and hooks on the base then hold the tray. "
                  "In an upright one, board and tray stand 15 mm out of the base if this is 0"),
        *WALLS,
        *BOARD,
        *TRAY,
        *CELLS,
        *WIRES,
        *(p for p in CLOSING if p.name not in ("Closure", "BareSide")),
        *PRINTING,
        NUT_CLEARANCE,
    ]
    FORMULAS = FORMULAS
    ACTUAL = {
        "CaseLength": "ActualLength", "CaseWidth": "ActualWidth", "CaseHeight": "ActualHeight", "SplitHeight": "ActualSplitHeight",
        "InsideHeight": "ActualInsideHeight",
    }

    def actual(self, result):
        return *result.size, result.shell.split_height, result.levels.tray if result.levels else result.shell.total_height

    def chosen(self, obj, result):
        screws, holders = result.fixings, result.holders
        with_inserts = [f for f in (*screws, *holders) if f.part[0] != "nut"]
        found = {
            "BoardScrewDiameter": [f.d for f in screws], "BoardScrewLength": [f.length for f in screws],
            "SpacerDiameter": [2 * f.outer for f in screws],
            "InsertHole": [f.insert_hole for f in with_inserts], "InsertLength": [f.insert_length for f in with_inserts],
        }
        up = {"UpperEnd": result.upper_end.lower()} if obj.Layout == UPRIGHT and obj.UpperEnd == ANY else {}
        return super().chosen(obj, result) | parameters.chosen(obj, found) | up

    def add_properties(self, obj):
        add = obj.addProperty
        for name, (_label, _unset, tip) in self.SKETCHES.items():
            add("App::PropertyLinkSubGlobal", name, GROUP, tip)
        add("App::PropertyBool", "Reversed", GROUP, "Turn the case over, so that its bottom is on the other side of the sketch")
        super().add_properties(obj)
        add("App::PropertyString", "TrayAt", "Result", "Where the batteries are: rotation, and the middle's distance from the board's or outline's", READ_ONLY)
        add("App::PropertyPlacement", "Frame", "Case", "Where the case stands. With a sketch it follows from that")
        for name in (face + "Plane" for face in faces.PLACES):
            add("App::PropertyPlacement", name, "Internal", "", HIDDEN)
        for name in FITTING:
            add("App::PropertyString", "Usual" + name, "Internal", "The choice to go back to after a layout that does not have it", HIDDEN)
        add("App::PropertyVectorList", "KeepClear", "Internal", "Where the openings need room at the walls, see arrange.py", HIDDEN)
        add("App::PropertyStringList", "Unsuitable", "Internal", "Choices that the shape of the case has no sides for", HIDDEN)

    def unsuitable(self, obj):
        found = set(obj.Unsuitable)
        if obj.Board:
            found.add(LYING)
            if obj.Outline:  # the sketches tell whether the board stands in it
                found |= {True: {STACKED, ALONE, ONE_LID}, False: {UPRIGHT}}.get(self.stands(obj), set())
        else:
            found.add(UPRIGHT)
            found |= {ONE_LID, TWO_LIDS} if obj.Outline else {STACKED, ALONE, ONE_LID, TWO_LIDS}
        if obj.Outline or obj.Layout != LYING:
            found.add(CURVED)
        if obj.Outline:
            found.add(TWO_LIDS)
        if obj.Layout == TWO_LIDS:
            found |= {CLIPS, COVER, *SLIDING}  # they need the side where the batteries are
        if obj.Board and obj.Layout == ALONE:
            if obj.BoardFixedTo == IN_LID:
                found |= {OPEN, *SLIDING, SIDE}
            elif not self.sealable(obj):
                found.add(IN_LID)
        return found

    def stands(self, obj):
        """Whether the outline is perpendicular to the board, or None if it is neither that nor parallel."""
        try:
            outline, board = (source.read(link, False) for link in (obj.Outline, obj.Board))
        except CaseError:
            return None  # the panel will tell what is wrong
        return outline.crosses(board.frame) or (False if outline.parallel(board.frame) else None)

    def follow_sketches(self, obj):
        """Choose the layout that the directions of the sketches ask for; whether it was another one."""
        stands = self.stands(obj) if obj.Board and obj.Outline else None
        if stands is None or stands == (obj.Layout == UPRIGHT):
            return False
        obj.Layout = UPRIGHT if stands else STACKED
        return True

    def uses(self, obj, part):
        if part == "Tray":
            return obj.Layout in (STACKED, UPRIGHT)
        if part == "BatteryLid":
            return obj.Layout == TWO_LIDS
        return super().uses(obj, part)

    def above(self, obj):
        return V(0, 1, 0) if obj.Layout == UPRIGHT else super().above(obj)

    def bed_side(self, obj, part):
        return self.above(obj) * -1 if part in ("Tray", "Spacers") else super().bed_side(obj, part)  # these lie as they would in a flat case

    def board(self, obj):
        return obj.ContentsShape.Solids[0] if obj.Board else None

    def hinged(self, obj, lid="Lid"):
        return obj.BatteryLidType in HINGED if lid == "BatteryLid" else super().hinged(obj)

    def on_its_lid(self, obj):
        return obj.Layout == STACKED and obj.StandsOn == ON_LID

    def screwed(self, obj):
        return super().screwed(obj) or obj.Layout == TWO_LIDS and obj.BatteryLidType in SCREWED

    def onChanged(self, obj, name):
        super().onChanged(obj, name)
        if "ContentsShape" not in obj.PropertiesList or is_loading(obj):
            return
        if name == "Board" and obj.Board and obj.Layout == LYING:
            obj.Layout = STACKED
        elif name == "Layout":
            self.fit_choices(obj)
        if name in ("Board", "Outline"):
            self.follow_sketches(obj)

    def onDocumentRestored(self, obj):
        super().onDocumentRestored(obj)
        self.fit_choices(obj)  # that has brought back all of the choices

    def fit_choices(self, obj):
        """Offer only what the layout can have."""
        for name, (every, limited) in FITTING.items():
            instead = [fewer[0] for fewer in limited.values()]  # what such a layout has put in the place of another choice
            now, before, usual = getattr(obj, name), getattr(obj, "Usual" + name), "Usual" + name
            choices = limited.get(obj.Layout, every)
            setattr(obj, name, choices)
            if now not in choices:
                setattr(obj, name, choices[0])
                setattr(obj, usual, now)
            elif before in choices and now in instead:
                setattr(obj, name, before)
                setattr(obj, usual, "")
            else:
                setattr(obj, name, now)

    def has_channels(self, obj):
        """Whether wires run inside to the board."""
        return obj.Connections == CHANNELS

    def shown(self, obj):
        board, alone, lying = bool(obj.Board), obj.Layout == ALONE, obj.Layout == LYING
        stacked, two_lids = self.uses(obj, "Tray"), obj.Layout == TWO_LIDS
        nut_below = board and stacked and obj.BoardScrews == NUT_BELOW
        in_one = stacked and (not board or obj.BoardScrews in IN_ONE)
        held, snapped = (in_one and obj.TrayHeldBy == way for way in (HELD_BY_SCREWS, HELD_BY_SNAPS))
        lid, cell = ShellCase.shown(self, obj), CellCase.shown(self, obj)
        main_hinge, manual = self.hinged(obj), obj.TrayPlacing == MANUAL
        any_hinge = main_hinge or two_lids and self.hinged(obj, "BatteryLid")
        pivots = obj.Closure == LATCHES or any_hinge and obj.HingeStyle == PINS
        return {
            **lid,
            **cell,
            "DividerHeight": cell["DividerHeight"] and obj.Closure != CURVED,
            "InsideHeight": not board and not lying,
            "SplitHeight": lid["SplitHeight"] and not lying,
            "BoardFixedTo": alone and board,
            **dict.fromkeys(("Batteries", "Contacts"), not alone),
            "StandsOn": obj.Layout == STACKED and obj.Closure == LATCHES and obj.LatchStyle != DRAW,
            **dict.fromkeys(("BatterySide", "BatteriesRun"), obj.Layout in (ONE_LID, TWO_LIDS)),
            "UpperEnd": obj.Layout == UPRIGHT,
            "TraySize": obj.Layout == STACKED,
            "BatteryLidType": two_lids,
            HINGE: any_hinge,  # for the hinge style
            **dict.fromkeys(PIVOT_PARAMETERS, pivots),
            "HingeSide": main_hinge,
            "TopThickness": lid["TopThickness"] or two_lids,
            "SnapEngagement": lid["SnapEngagement"] or snapped or two_lids,
            **{name: lid[name] or two_lids for name in ("TabWidth", "TabSpacing")},
            "NutClearance": pivots or self.screwed(obj) and obj.LidScrewInto == NUTS or board and obj.FastenWith == NUTS and not nut_below,
            "LidScrewPlaces": lid["LidScrewPlaces"] or two_lids and obj.BatteryLidType in PLACED,
            "Tray": stacked,
            "Board": board or held,  # for the inserts
            **dict.fromkeys(("BoardThickness", "BoardToTray", "BoardScrewDiameter", "BoardScrewLength"), board),
            "BoardToBottom": board and not (obj.Outline and obj.Layout == UPRIGHT),  # the sketches tell
            **dict.fromkeys(("BoardScrews", "SpacerDiameter"), board and stacked),
            "WireDiameter": self.has_channels(obj),
            "WireHole": self.has_channels(obj) and lying and not obj.Outline,
            "ContactTabWidth": obj.Connections != UNWIRED,
            "ContactTabLength": (stacked or lying) and obj.Connections == THROUGH_FLOOR,
            "FastenWith": board and not nut_below,
            "TrayHeldBy": in_one,
            "HoldingScrewDiameter": held,
            "TraySqueeze": in_one and obj.TrayHeldBy == FRICTION,
            **dict.fromkeys(("InsertHole", "InsertLength"), held or board and obj.FastenWith == INSERTS and not nut_below),
            **dict.fromkeys(("TrayRotation", "TrayX", "TrayY"), manual),
        }

    def enabled(self, obj):
        found = super().enabled(obj)
        return {
            **found,
            "SnapEngagement": found["SnapEngagement"] or obj.Layout in (STACKED, TWO_LIDS),  # also for the tray or the other lid
            **dict.fromkeys(("CaseLength", "CaseWidth"), not obj.Outline),
        }

    def params(self, obj):
        shown = self.shown(obj)
        walls = shell(obj, latch_on_base=self.clip_carrier(obj) == "Base")
        battery_lid = obj.BatteryLidType
        return BoardParams(
            cells=BatteryParams(
                **cells(obj), **parameters.values(obj, wire="WireDiameter", wire_hole="WireHole"), channels=self.has_channels(obj)
            ),
            shell=walls,
            battery_shell=replace(
                walls, closure=battery_lid, bare_side=BOTTOM, count=0, latch_on_base=False,
                screw_place=obj.LidScrewPlaces if battery_lid in PLACED else SCREWS_OUTSIDE,
            ),
            curved=obj.Closure == CURVED,
            **parameters.values(
                obj, thickness="BoardThickness", below="BoardToBottom", above="BoardToTray" if obj.Board else "InsideHeight",
                floor="TrayThickness", route="BoardScrews", insert_hole="InsertHole", insert_length="InsertLength",
                screw="BoardScrewDiameter", screw_length="BoardScrewLength", spacer="SpacerDiameter",
                split="SplitHeight", length_total="CaseLength", width_total="CaseWidth", height_total="CaseHeight", x="TrayX", y="TrayY",
            ),
            nuts=obj.FastenWith == NUTS,
            holder=obj.HoldingScrewDiameter.Value if shown["HoldingScrewDiameter"] else 0.0,
            squeeze={LOOSE: 0.0, FRICTION: obj.TraySqueeze.Value}.get(obj.TrayHeldBy),
            rotation=int(obj.TrayRotation) if shown["TrayRotation"] else None,
            least_tray=obj.TraySize == LEAST,
            layout=obj.Layout,
            on_lid=obj.BoardFixedTo == IN_LID,
            up="" if obj.UpperEnd == ANY else obj.UpperEnd,
            battery_side="" if obj.BatterySide == ANY else obj.BatterySide,
            blocked=tuple(Blocked(*obj.KeepClear[i : i + 3]) for i in range(0, len(obj.KeepClear), 3)),
            toward=None if obj.BatteriesRun == ANY else obj.BatteriesRun == TOWARD,
        )

    def drawing(self, obj):
        """(Drawing, frame that it is in or None without a sketch, warnings)"""
        board = source.read(obj.Board, obj.Reversed) if obj.Board else None
        outline = source.read(obj.Outline, False) if obj.Outline else None
        stands = outline and board and outline.crosses(board.frame)
        if outline and obj.Reversed and not stands:  # otherwise its direction is that in which the case opens, and only the board turns over
            outline = source.read(obj.Outline, True)
        first = board or outline
        if not first:
            return Drawing(), None, []
        same, warnings = obj.Outline == obj.Board, []
        if same:
            _find_board(board)
        elif outline and board and not stands:
            outline.move_into(board.frame)
        # What the case follows may be drawn at an angle; the origin stays where it is.
        flat = [board] if stands else [q for q in (outline, board) if q]
        turn = board_shape.upright(flat[0].outer)
        frame = first.frame * turn.inverse()
        for found in flat:
            found.move(turn)
        result = Drawing(plan=frame.inverse() * outline.frame if stands else None)
        if outline:
            result.outline, result.outline_edges = outline.outer, outline.along_outer()
            if outline.inner and not same:
                warnings.append("Holes inside the outline are ignored.")
        if board:
            circles = [wire for wire in board.inner if is_circle(wire)]
            if len(circles) < len(board.inner):
                warnings.append("Shapes inside the board's outline that are not circles are ignored.")
            result.board, result.board_edges = board.outer, board.along_outer()
            result.holes = [_hole(wire, board.edges) for wire in circles]
        return result, frame, warnings

    def compute(self, drawing, params):
        """The result; self.lines are those for the outline sketches."""
        result = sketch_case.build(drawing, params)
        self.lines = {face: dict(lines) for face, (_placement, lines) in result.faces.items()}
        return result

    def lines_on(self, obj, face):
        """{name: geometry} for an outline sketch."""
        if not hasattr(self, "lines"):  # after loading a file, if the case itself has not been recomputed
            self.compute(self.drawing(obj)[0], self.params(obj))
        return self.lines[face]

    def execute(self, obj):
        (drawing, frame, warnings), params = self.drawing(obj), self.params(obj)
        # Known even if the case cannot be built, so that the panel tells what can be chosen instead.
        barred = upright.barred_ends(drawing)
        parameters.put(obj, "Unsuitable", [*(name for name in obj.Unsuitable if name not in SIDES), *barred])
        if drawing.outline:
            shape = upright.hollow_around(drawing, params.up, None) or Outline(drawing.outline)
        else:
            shape = drawing.board and board_shape.shape_of(drawing.board)
        self.find_unsuitable(obj, shape, barred)
        try:
            result = self.compute(drawing, params)
        except (Part.OCCError, ZeroDivisionError) as exc:
            raise CaseError(f"The case cannot be built with these sizes. Try values closer to the usual ones. ({exc})") from exc
        if not drawing.outline:
            self.find_unsuitable(obj, result.shape, barred)
        if obj.Closure == INSIDE_SNAP and rim_snaps.breaks_on_slots(result.shell, result.depth):
            parameters.put(obj, "Unsuitable", [*obj.Unsuitable, SLOTS_INSIDE])
        if frame:  # otherwise the user can move it
            obj.Frame = frame * result.stand  # the sketch is on the side of the board that faces the bottom, or the front if it is upright
        if params.ribs_only and not params.squeeze and self.shown(obj)["StandsOn"] and self.on_its_lid(obj):
            text = "The case stands on its lid, so the loose board and batteries stay in that or drop out when you lift the base off. "
            result.warnings.append(Note(DROPS, text + f"Hold them by \"{FRICTION}\", or let it stand on its base."))
        x, y = result.offset
        beside = f"{result.battery_side} of the board, " if result.battery_side else ""
        obj.TrayAt = "" if params.layout == ALONE or not frame else beside + f"{result.rotation:g} degrees, X {x:.2f} mm, Y {y:.2f} mm"
        for face, (placement, _lines) in result.faces.items():
            setattr(obj, face + "Plane", placement)
        self.store(obj, result, warnings, naming.for_sketch_case(result, params))

    def find_unsuitable(self, obj, shape, barred):
        """shape: the Outline that the case follows, or None for a rectangle, which has sides for everything; barred: other choices"""
        parameters.put(obj, "Unsuitable", [*(unsuitable(shape, shell(obj), obj.Closure) if shape else []), *barred])


def _find_board(found):
    """In a sketch with an outline and a board inside it, the board is the smallest shape around all the circles."""
    circles = [wire for wire in found.inner if is_circle(wire)]
    around = [wire for wire in found.inner if wire not in circles and all(Part.Face(wire).isInside(q.Edges[0].Curve.Center, 1e-6, True) for q in circles)]
    if circles and around:
        found.outer = around[-1]
        found.inner = circles


def _hole(wire, edges):
    """The mounting hole for a circle, with the name of its edge in the sketch."""
    circle = wire.Edges[0].Curve
    known = [(name, edge.Curve) for name, edge in edges if edge.Curve.TypeId == "Part::GeomCircle"]
    name, _curve = min(known, key=lambda k: abs(k[1].Radius - circle.Radius) + (k[1].Center - circle.Center).Length)
    return Hole(name, circle.Center.x, circle.Center.y, 2 * circle.Radius)


def create(doc, obj, subs=()):
    """Create a case from a sketch, or a face or closed edges.  The document still needs arrange.update(doc) or a recompute.

    With circles in it, it is a board; otherwise it is the outline of an empty case."""
    case = assembly.new_case(doc, SketchCase, "SketchCase", "ViewProviderCase")
    link = obj, list(subs) or [""]
    if _has_circles(link):
        case.Board = link
    else:
        case.Outline, case.Layout = link, ALONE
    return _assembled(case, "CaseAssembly")


def create_for_batteries(doc):
    """Create a case for only batteries, without a sketch, likewise."""
    case = assembly.new_case(doc, SketchCase, "BatteryCase", "ViewProviderBattery")
    case.Layout = LYING
    for name, value in dict(Closure=SCREWS, LidScrewPlaces=SCREWS_INSIDE, TopThickness=1.6).items():
        if not preferences.is_set(name):
            setattr(case, name, value)
    _assembled(case, "BatteryAssembly")
    case.Label = "Battery case parameters"
    joints.structure(case).assembly.Label = "Battery case"
    return case


def _assembled(case, name):
    bodies = assembly.assemble(case, name)
    for face, part in faces.PLACES.items():
        faces.add(case, bodies[part], face)
    assembly.draw(case, "Spacers", "Spacers", "Spacers")
    assembly.draw(case, "Contents", "Contents", "Board, screws and batteries (not to print)")
    assembly.draw(case, "LatchPrint", "LatchPrint", "Draw latch (to print)", shown=False)
    return case


def _has_circles(link):
    """Whether there are circles inside the outer shape."""
    try:
        return any(is_circle(wire) for wire in source.read(link, False).inner)
    except CaseError:
        return False  # the panel will tell what is wrong
