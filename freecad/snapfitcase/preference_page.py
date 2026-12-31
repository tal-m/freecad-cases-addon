# SPDX-License-Identifier: MIT
"""The page in FreeCAD's preferences with the defaults for new cases."""

import FreeCAD as App
from PySide import QtWidgets

from . import preferences
from .closures import CLOSING, HINGE, LID_SCREWS
from .geometry.basics.notes import KINDS
from .panels import make_field
from .parameters import NUT_CLEARANCE, PRINTING, WALLS, number
from .sketch_case import BOARD, TRAY

TITLE = "Case Workbench"
_BY_NAME = {p.name: p for p in (*WALLS, *PRINTING, *CLOSING, *BOARD, *TRAY)}


def _pick(group, *names, **changes):
    """Parameters of cases, with other texts or defaults: name=dict(tip="...")"""
    return [_BY_NAME[name].but(group=group, **changes.get(name, {})) for name in names]


SETTINGS = [
    *_pick("Printing", "NozzleDiameter", "LayerHeight", "FitClearance"),
    NUT_CLEARANCE.but(default=0.0, label="Nut clearance (0 = fit clearance)"),
    *_pick(
        "Walls and gasket", "SideWallThickness", "CornerRadius", "BaseEdge", "BaseEdgeSize", "LidEdge", "LidEdgeSize",
        "BottomThickness", "TopThickness", "GasketThickness", "LipHeight", "LipWidth",
        TopThickness=dict(tip="Top thickness. Battery cases have 1.6 mm, unless another value than the usual 1.2 mm is set here"),
    ),
    *_pick(
        "Closure", "SnapEngagement", "TabWidth", "TabSpacing",
        SnapEngagement=dict(default=0.0, label="Snap engagement (0 = nozzle diameter)"),
    ),
    *_pick(
        HINGE, "LatchStyle", "FlipLatches", "ScrewDiameter", "ScrewLength", "TeardropHoles",
        ScrewDiameter=dict(tip="Nominal diameter of the screws of latches and hinges"),
    ),
    *_pick(
        LID_SCREWS, "LidScrewPlaces", "LidScrewDiameter", "LidScrewLength", "LidScrewHead", "LidScrewInto",
        LidScrewPlaces=dict(tip="Where the screws of a lid are. In battery cases they are inside, unless another place than the usual one is set here"),
    ),
    *_pick(
        "Board and displays", "FastenWith", "BoardScrewDiameter", "HoldingScrewDiameter",
        FastenWith=dict(tip="What the screws of boards and displays hold on to"),
        HoldingScrewDiameter=dict(label="Tray holding screw diameter"),
    ),
]


class PreferencePage:
    """FreeCAD makes one, and calls loadSettings() and saveSettings()."""

    def __init__(self, _parent=None):
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Defaults")
        layout = QtWidgets.QVBoxLayout(self.form)
        note = QtWidgets.QLabel("Values for new cases. Those that exist keep their own.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.fields, groups = [], {}
        for p in SETTINGS:
            if p.group not in groups:
                box = QtWidgets.QGroupBox(p.group)
                groups[p.group] = QtWidgets.QFormLayout(box)
                layout.addWidget(box)
            widget, _signal, value = make_field(p)
            widget.setObjectName("Default" + p.name)
            widget.setToolTip(p.tip)
            groups[p.group].addRow(p.label, widget)
            self.fields.append((p, widget, value))
        box = QtWidgets.QGroupBox("Warnings to show")
        rows = QtWidgets.QVBoxLayout(box)
        about = QtWidgets.QLabel("In all cases, from their next recompute on. Errors, and warnings that are not listed, are always shown.")
        about.setWordWrap(True)
        rows.addWidget(about)
        self.warnings = {}
        for kind, (label, tip) in KINDS.items():
            self.warnings[kind] = check = QtWidgets.QCheckBox(label)
            check.setObjectName("Warn" + kind)
            check.setToolTip(tip)
            rows.addWidget(check)
        layout.addWidget(box)
        reset = QtWidgets.QPushButton("Built-in defaults")
        reset.setObjectName("BuiltInDefaults")
        reset.setToolTip("Fill in the values that the workbench comes with")
        reset.clicked.connect(self._reset)
        layout.addWidget(reset)
        layout.addStretch()

    def _reset(self):
        self._fill(preferences.built_in)
        for check in self.warnings.values():
            check.setChecked(True)

    def _fill(self, value_of):
        for p, widget, value in self.fields:
            now = value_of(p)
            widget.setProperty(value, App.Units.Quantity(now, App.Units.Length) if isinstance(now, float) else now)

    def loadSettings(self):
        self._fill(preferences.default)
        for kind, check in self.warnings.items():
            check.setChecked(not preferences.is_silent(kind))

    def saveSettings(self):
        for p, widget, value in self.fields:
            preferences.store(p, number(widget.property(value)))
        for kind, check in self.warnings.items():
            preferences.silence(kind, not check.isChecked())
