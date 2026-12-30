# SPDX-License-Identifier: MIT
"""The user's own defaults for new cases, kept in FreeCAD's user settings.

Only what differs from the built-in default is stored, under the name of the parameter."""

import FreeCAD as App

PATH = "User parameter:BaseApp/Preferences/Mod/SnapFitCase"
_KINDS = {float: "Float", bool: "Bool", str: "String"}


def built_in(p):
    return p.default[0] if isinstance(p.default, list) else p.default


def default(p):
    """The value of a parameter in a new case."""
    usual = built_in(p)
    kind = _KINDS.get(type(usual))
    if kind is None:
        return usual
    value = getattr(App.ParamGet(PATH), "Get" + kind)(p.setting or p.name, usual)
    return usual if isinstance(p.default, list) and value not in p.default else value


def is_silent(kind):
    """Whether the user does not want to see this kind of warning.  kind: one of geometry.notes.KINDS, or None"""
    return kind is not None and not App.ParamGet(PATH + "/Warnings").GetBool(kind, True)


def silence(kind, on):
    group = App.ParamGet(PATH + "/Warnings")
    if on:
        group.SetBool(kind, False)
    else:
        group.RemBool(kind)


def is_set(name):
    """Whether the user has their own default for a parameter."""
    return any(key == name for _kind, key, _value in App.ParamGet(PATH).GetContents() or ())


def store(p, value):
    group, usual = App.ParamGet(PATH), built_in(p)
    kind = _KINDS[type(usual)]
    if value == usual or kind == "Float" and abs(value - usual) < 1e-9:
        getattr(group, "Rem" + kind)(p.name)
    else:
        getattr(group, "Set" + kind)(p.name, value)
