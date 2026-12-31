# SPDX-License-Identifier: MIT
"""The groups of geometry only use those below them, and nothing of the document or the GUI.  Run: python3 tests/test_layers.py"""

import ast
import sys
from pathlib import Path

GEOMETRY = Path(__file__).resolve().parent.parent / "freecad/snapfitcase/geometry"
BELOW = {"basics": (), "closures": ("basics",), "contents": ("basics", "closures"), "on_walls": ("basics",), "cover": ("basics",)}


def groups_used(path):
    """The groups that a module imports from, besides its own; or "outside" for something that is not geometry."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.level > 1:
            names = [node.module.split(".")[0]] if node.module else [alias.name for alias in node.names]
            found |= set(names) if node.level == 2 else {"outside"}
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [alias.name for alias in node.names]
            found |= {"outside" for name in names if name.split(".")[0] in ("FreeCADGui", "PySide", "freecad")}
    return found


wrong = [
    f"{path.relative_to(GEOMETRY)} uses {', '.join(sorted(more))}"
    for path in sorted(GEOMETRY.glob("*/*.py"))
    if (more := groups_used(path) - set(BELOW[path.parent.name]))
]
print("\n".join(wrong) or "ALL OK")
sys.exit(bool(wrong))
