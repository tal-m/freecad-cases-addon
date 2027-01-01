# SPDX-License-Identifier: MIT
"""Panels to edit the parameters of a case and of what is on its walls."""

import html
from contextlib import contextmanager

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from . import arrange, component_holder, library, presets, rain_cover
from .case import is_a, without_number
from .geometry.basics.solids import CaseError
from .openings import Openings
from .parameters import ANGLE, DISTANCE, NUMBER, has_formula, number
from .picking import depends_on, picked_line
from .preferences import PATH
from .rain_cover import RainCover


DELAY = 700  # ms without a change, before the model follows


@contextmanager
def busy():
    """A cursor that asks to wait."""
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        yield
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


def connect(widget, signal, action):
    """Connect by name on purpose.  PySide can mistake a field for a deleted one from an earlier
    panel, and then widget.valueChanged belongs to the dead one."""
    QtCore.QObject.connect(widget, QtCore.SIGNAL(signal), action)


def quantity_field(**properties):
    """A field for a length, or something else with another unit, which also takes formulas."""
    widget = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
    for name, value in {"unit": "mm", **properties}.items():
        widget.setProperty(name, value)
    return widget


def make_field(p):
    """(widget for a parameter, its signal for changes, its property with the value)"""
    if isinstance(p.default, list):
        widget = QtWidgets.QComboBox()
        widget.addItems(p.default)
        narrow(widget)
        return widget, "currentTextChanged(QString)", "currentText"
    if isinstance(p.default, bool):
        return QtWidgets.QCheckBox(), "toggled(bool)", "checked"
    if isinstance(p.default, int):
        widget = Gui.UiLoader().createWidget("Gui::IntSpinBox")
        widget.setProperty("minimum", p.default if p.least is None else p.least)
        widget.setProperty("maximum", p.most)
        return widget, "valueChanged(int)", "value"
    step = p.step or (1.0 if p.default >= 5 else 0.1)
    if p.kind == ANGLE:
        return quantity_field(unit="deg", minimum=-360.0, singleStep=step), "valueChanged(double)", "value"
    if p.kind == NUMBER:
        return quantity_field(unit="", minimum=0.0, singleStep=step), "valueChanged(double)", "value"
    return quantity_field(minimum=-999.0 if p.kind == DISTANCE else 0.0, singleStep=step), "valueChanged(double)", "value"


def narrow(combo):
    """Let a list of choices be narrower than its longest one, so that the panel fits the task view."""
    combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(12)


def for_field(value):
    """What a field takes: a number without a unit as a quantity, or it would show 0."""
    return App.Units.Quantity(value) if isinstance(value, float) else value


def set_silently(widget, name, value):
    """Set a property of a widget without telling the panel."""
    widget.blockSignals(True)
    widget.setProperty(name, value)
    widget.blockSignals(False)


class Section(QtWidgets.QWidget):
    """Fields below a title that folds them away.  Whether they are is remembered."""

    FOLDED = ("Contacts", "Printing")  # at first

    def __init__(self, title):
        super().__init__()
        self.setObjectName("Section" + title.title().replace(" ", ""))
        self.settings, self.title = App.ParamGet(PATH + "/FoldedSections"), title
        self.button = QtWidgets.QToolButton()
        self.button.setText(title)
        self.button.setCheckable(True)
        self.button.setAutoRaise(True)
        self.button.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.button.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.button.setStyleSheet("QToolButton { font-weight: bold; text-align: left; }")
        body = QtWidgets.QWidget()
        self.rows = QtWidgets.QFormLayout(body)
        self.rows.setRowWrapPolicy(QtWidgets.QFormLayout.WrapLongRows)
        self.rows.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.button)
        layout.addWidget(body)
        self.body = body
        self.button.toggled.connect(self.unfold)
        self.button.setChecked(not self.settings.GetBool(title, title in self.FOLDED))
        self.unfold(self.button.isChecked())
        self.button.clicked.connect(lambda on: self.settings.SetBool(title, not on))

    def unfold(self, on):
        self.body.setVisible(on)
        self.button.setArrowType(QtCore.Qt.DownArrow if on else QtCore.Qt.RightArrow)


WARNING, ERROR = "#b8730a", "#d03030"  # to be read on a light and on a dark background


def _paragraph(title, colour, text):
    """In rich text, with a coloured title if there is one."""
    start = f'<b style="color: {colour}">{title}:</b> ' if title else ""
    return f'<p style="margin-top: 0; margin-bottom: 6px">{start}{html.escape(text, quote=False)}</p>'


class CasePanel:
    """Edits a case live.  OK keeps the changes, Cancel undoes all of them."""

    def __init__(self, obj):
        self.case, self.doc = obj, obj.Document
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(obj.Proxy.TITLE)
        layout = QtWidgets.QVBoxLayout(self.form)
        self.status = QtWidgets.QLabel()  # always there, so that the fields do not jump
        self.status.setObjectName("Status")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.message = QtWidgets.QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        self.inputs, self.groups = {}, {}
        self.rows, self.beside = {}, {}  # what is in the form for a parameter; labels with what it became
        self.sketches = {}  # labels with what is picked
        for name in obj.Proxy.SKETCHES:
            self.add_sketch(name)
        for p in obj.Proxy.PARAMETERS:
            self.inputs[p.name] = widget = self.field(p)
            widget.setToolTip(p.tip)
            widget.setObjectName(p.name)
            self.rows[p.name] = row = widget if isinstance(p.default, (list, bool)) else self.with_label(p.name, widget)
            self.group(p.group).addRow(p.label, row)
        if "Reversed" in obj.PropertiesList:
            group, label = obj.Proxy.REVERSED
            self.reverse = QtWidgets.QCheckBox(label)
            self.reverse.setChecked(obj.Reversed)
            self.reverse.toggled.connect(lambda on: self.set("Reversed", on))
            self.group(group).addRow(self.reverse)
        layout.addStretch()
        self.timer = QtCore.QTimer(self.form)
        self.timer.setObjectName("Recompute")
        self.timer.setSingleShot(True)
        self.timer.setInterval(DELAY)
        self.timer.timeout.connect(self.recompute)
        self.enable()
        self.report()

    # Fields

    def group(self, name):
        """The rows of a Section."""
        if name not in self.groups:
            self.groups[name] = Section(name)
            self.form.layout().addWidget(self.groups[name])
        return self.groups[name].rows

    def add_sketch(self, name):
        """A row to pick the outline or the board."""
        label, _unset, tip = self.case.Proxy.SKETCHES[name]
        self.sketches[name], row = self.picker(
            name, tip, ("Use" + name, "Use selected", "Select a sketch, a flat face or closed edges, and click here", lambda: self.use_sketch(name)),
            ("Clear" + name, "Clear", "Do without", lambda: self.set(name, None)),
        )
        self.group(self.case.Proxy.REVERSED[0]).addRow(label, row)
        self.show_sketches()

    @staticmethod
    def picker(name, tip, *buttons):
        """(label for what is picked in the 3D view, row with that and buttons).  buttons: (name, text, tip, action)"""
        label, row = QtWidgets.QLabel(), QtWidgets.QWidget()
        label.setObjectName(name)
        label.setToolTip(tip)
        layout = QtWidgets.QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)  # a long name is cut off, not the buttons
        layout.addWidget(label, 1)
        for key, text, about, action in buttons:
            button = QtWidgets.QPushButton(text)
            button.setObjectName(key)
            button.setToolTip(about)
            button.clicked.connect(lambda _checked=False, action=action: action())
            layout.addWidget(button)
        return label, row

    def use_sketch(self, name):
        picked = Gui.Selection.getSelectionEx()
        if len(picked) == 1 and not depends_on(picked[0].Object, self.case):
            obj = picked[0].Object
            subs = [] if obj.isDerivedFrom("Sketcher::SketchObject") else list(picked[0].SubElementNames)
            self.set(name, (obj, subs or [""]))
        else:
            self.sketches[name].setText("Select one sketch or face first")

    def show_sketches(self):
        for name, label in self.sketches.items():
            link = getattr(self.case, name)
            label.setText(", ".join([link[0].Label, *filter(None, link[1])]) if link else self.case.Proxy.SKETCHES[name][1])

    def field(self, p):
        widget, signal, value = make_field(p)
        widget.setProperty(value, for_field(getattr(self.case, p.name)))
        if value == "value":  # a number, which also takes formulas
            binding = Gui.ExpressionBinding(widget)
            binding.bind(self.case, p.name)
            binding.setAutoApply(True)
            connect(widget, signal, lambda _value: self.changed(p.name))
        else:
            connect(widget, signal, lambda now: self.set(p.name, now))
        return widget

    def with_label(self, name, widget):
        """The field, with room beside it for what became of a zero, or of a size that is not possible."""
        row = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(widget, 1)
        self.beside[name] = label = QtWidgets.QLabel()
        label.setObjectName("Actual" + name)
        label.setToolTip("What it is in the model now")
        layout.addWidget(label)
        return row

    def show_beside(self):
        """Only where it differs from the field, and is up to date."""
        for name, label in self.beside.items():
            text = self.case.Proxy.beside(self.case, name) if self.case.isValid() else ""
            label.setText(text)
            label.setVisible(bool(text))

    def enable(self):
        proxy = self.case.Proxy
        unsuitable = proxy.unsuitable(self.case)
        for widget in self.inputs.values():
            if isinstance(widget, QtWidgets.QComboBox):
                for i in range(widget.count()):
                    widget.model().item(i).setEnabled(widget.itemText(i) not in unsuitable)
        for name, on in proxy.enabled(self.case).items():
            self.inputs[name].setEnabled(on)
        for name, on in proxy.shown(self.case).items():
            if name in self.groups:
                self.groups[name].setVisible(on)
            else:
                row = self.rows[name]
                row.setVisible(on)
                row.parentWidget().layout().labelForField(row).setVisible(on)

    # Changes

    def set(self, name, value):
        setattr(self.case, name, value)
        self.show_changes()
        self.show_sketches()
        self.enable()
        self.timer.start()

    def changed(self, name):
        """A number was typed, or a formula gave another one."""
        if not has_formula(self.case, name):
            value = number(self.inputs[name].property("value"))  # because a property without a unit takes no quantity
            if abs(value - number(getattr(self.case, name))) > 1e-9:
                setattr(self.case, name, value)
                self.show_changes(name)
        self.timer.start()

    def show_changes(self, but=None):
        """Show values that changed without being typed: results of formulas, and the usual sizes
        for a newly chosen battery or screw."""
        for name, widget in self.inputs.items():
            if name == but:
                continue
            if isinstance(widget, QtWidgets.QComboBox):
                self.show_choices(widget, name)
                continue
            kind = "checked" if isinstance(widget, QtWidgets.QCheckBox) else "value"
            now = getattr(self.case, name)
            if abs(number(now) - number(widget.property(kind))) > 1e-9:
                set_silently(widget, kind, for_field(now))

    def show_choices(self, widget, name):
        """Some depend on another choice."""
        choices, now = self.case.getEnumerationsOfProperty(name), getattr(self.case, name)
        widget.blockSignals(True)
        if choices != [widget.itemText(i) for i in range(widget.count())]:
            widget.clear()
            widget.addItems(choices)
        widget.setCurrentText(now)
        widget.blockSignals(False)

    def recompute(self):
        self.status.setText("Computing...")
        self.status.repaint()
        with busy():
            arrange.update(self.doc)
        self.status.clear()
        self.show_changes()
        self.enable()
        self.report()

    def report(self):
        """What is wrong or worth knowing, each in a paragraph of its own."""
        if self.case.isValid():
            parts = [("", "", self.summary()), *(("Warning", WARNING, note) for note in self.case.Notes.splitlines())]
        else:
            parts = [("Error, so this cannot be built", ERROR, self.case.getStatusString())]
        lines = [_paragraph(*part) for part in parts if part[-1]]
        self.message.setText("".join(lines))
        self.message.setVisible(bool(lines))
        self.show_beside()

    def summary(self):
        return self.case.Proxy.summary(self.case)

    # Buttons

    def accept(self):
        self.timer.stop()
        for widget in self.inputs.values():
            widget.clearFocus()  # commits a half-typed value
        self.timer.stop()
        self.recompute()
        if not self.case.isValid():
            self.status.setText("<b>Correct the error below, or press Cancel to undo all changes.</b>")
            return False
        self.doc.commitTransaction()
        Gui.Control.closeDialog()
        return True

    def reject(self):
        self.timer.stop()
        self.doc.abortTransaction()
        Gui.Control.closeDialog()
        self.doc.recompute()
        return True


class OpeningsPanel(CasePanel):
    """The same for the openings of one sketch, which may be a component from the library."""

    def __init__(self, obj):
        self.sketch = obj.Sketch
        self.is_preset = self.sketch is not None and "Preset" in self.sketch.PropertiesList
        super().__init__(obj)
        self.place = {}
        if self.is_preset:
            self.add_preset()
        save = QtWidgets.QPushButton("Save to library...")
        save.setObjectName("SaveComponent")
        save.setToolTip("Keep a copy of this sketch, with these settings, in your own library of components, to use it in other cases")
        save.clicked.connect(self.save)
        self.form.layout().addWidget(save)

    def add_preset(self):
        """Fields for the component, above the others."""
        section = Section("Component")
        rows = section.rows
        self.form.layout().insertWidget(1, section)
        rows.addRow("For", self.choice("Preset", list(library.components()), self.sketch.Preset, self.redraw))
        self.form.findChild(QtWidgets.QComboBox, "Preset").setToolTip(
            f"Draws the sketch again, so changes made in it are lost. Your own components are in {library.folder()}"
        )
        for axis, value in zip("XY", presets.position(self.sketch)):
            self.place[axis] = widget = quantity_field(minimum=-9999.0, singleStep=0.5)
            widget.setObjectName("Preset" + axis)
            widget.setToolTip(
                "Seen from outside. On a case from a sketch, 0 is the origin of that sketch, or of the board's; "
                "for a board, on its side that faces the bottom"
            )
            widget.setProperty("value", App.Units.Quantity(value, App.Units.Length))
            connect(widget, "valueChanged(double)", lambda _value, axis=axis: self.move(axis))
            rows.addRow(f"Middle, {axis}", widget)
        rows.addRow("Rotation (degrees)", self.choice("PresetRotation", presets.ROTATIONS, f"{presets.rotation(self.sketch):g}", self.turn))

    @staticmethod
    def choice(name, items, now, action):
        widget = QtWidgets.QComboBox()
        widget.setObjectName(name)
        widget.addItems(items if now in items else [*items, now])
        widget.setCurrentText(now)
        widget.currentTextChanged.connect(action)
        return widget

    def move(self, axis):
        presets.place(self.sketch, **{axis.lower(): number(self.place[axis].property("value"))})
        self.timer.start()

    def turn(self, degrees):
        presets.place(self.sketch, degrees=float(degrees))
        self.timer.start()

    def redraw(self, name):
        if name not in library.components():
            return
        old = self.sketch.Preset
        presets.apply(self.case, name)
        if without_number(self.case.Label) == without_number(old):  # not renamed by the user
            self.case.Label = name
        self.show_changes()
        self.enable()
        self.timer.start()

    def save(self):
        name, chosen = QtWidgets.QInputDialog.getText(self.form, "Save to library", "Name of the component:", text=self.case.Label)
        if not chosen:
            return
        try:
            path = library.save(self.case, name)
        except (CaseError, OSError) as exc:
            QtWidgets.QMessageBox.warning(self.form, "Save to library", str(exc))
            return
        combo = self.form.findChild(QtWidgets.QComboBox, "Preset")
        if combo and combo.findText(name.strip()) < 0:
            combo.addItem(name.strip())
        self.message.setText(f"Saved as \"{name.strip()}\" in {path}")
        self.message.show()

    def summary(self):
        text = super().summary()
        return f"{presets.about(self.sketch)} {text}" if self.is_preset else text


class CoverPanel(CasePanel):
    """The same for a rain cover, whose direction can be picked in the 3D view."""

    def __init__(self, obj):
        super().__init__(obj)
        self.direction, row = self.picker(
            "Direction", "", ("UseLine", "Use selected line", "Select a straight edge, or a line in a sketch, and click here", self.use_line),
            ("UseVertical", "Vertical", "Slide the cover on from above", lambda: self.turn(None)),
        )
        self.group(rain_cover.COVER).insertRow(0, "Direction", row)
        self.direction.setText(rain_cover.direction_text(obj))

    def use_line(self):
        line = picked_line(Gui.Selection.getSelectionEx())
        if line and not depends_on(line[0], self.case):
            self.turn(line)
        else:
            self.direction.setText("Select a straight edge or a sketch first")

    def turn(self, line):
        self.case.Direction = line
        self.direction.setText(rain_cover.direction_text(self.case))
        self.timer.start()


class HolderPanel(CasePanel):
    """The same for a component holder, whose component can be picked in the 3D view."""

    def __init__(self, obj):
        super().__init__(obj)
        self.faces, row = self.picker(
            "Component", "The component, and which of its faces is on the wall",
            ("UseComponent", "Use selected", "Select the flat face that goes on the wall, then any that must stay free, such as for a plug, and click here", self.use),
        )
        self.group(component_holder.PLACE).insertRow(0, "Component", row)
        self.show_component()

    def use(self):
        picked = Gui.Selection.getSelectionEx()
        if len(picked) == 1 and component_holder.suitable(picked[0].Object, picked[0].SubElementNames, self.case.Case):
            self.set("Faces", (picked[0].Object, list(picked[0].SubElementNames)))
            self.show_component()
        else:
            self.faces.setText("Select a flat face of a component first")

    def show_component(self):
        self.faces.setText(self.case.Whole.Label if self.case.Whole else "None")


PANELS = {Openings: OpeningsPanel, RainCover: CoverPanel, component_holder.ComponentHolder: HolderPanel}


def show(obj):
    """Open the panel for a case, cover or feature on a wall, in the document's current transaction."""
    panel = next((panel for kind, panel in PANELS.items() if is_a(obj, kind)), CasePanel)
    Gui.Control.showDialog(panel(obj))


def edit(obj):
    if Gui.Control.activeDialog():
        return False
    obj.Document.openTransaction(f"Edit {obj.Proxy.TITLE.lower()}")
    show(obj)
    return True
