# SPDX-License-Identifier: MIT
"""Battery sizes, the usual contacts for them, and the parameters of a box for them."""

import math
from dataclasses import dataclass, replace

import numpy as np

# Largest diameter and length (mm) of common cylindrical batteries; lithium ones without a
# protection circuit, which makes them up to 5 mm longer.
BATTERIES = {
    "AAAA": (8.3, 42.5),
    "AAA": (10.5, 44.5),
    "AA": (14.5, 50.5),
    "A": (17.0, 50.5),
    "C": (26.2, 50.0),
    "D": (34.2, 61.5),
    "N": (12.0, 30.2),
    "A23": (10.3, 28.5),
    "A27": (8.0, 28.2),
    "CR2": (15.6, 27.0),
    "CR123A": (17.0, 34.5),
    "10440": (10.5, 44.5),
    "14250": (14.5, 25.5),
    "14500": (14.5, 50.5),
    "16340": (17.0, 35.0),
    "18350": (18.6, 35.5),
    "18500": (18.6, 50.0),
    "18650": (18.6, 65.5),
    "20700": (20.7, 70.5),
    "21700": (21.6, 70.5),
    "26650": (26.7, 66.0),
    "32650": (32.7, 66.0),
}
# How far the plus nub stands out at least, IEC 60086.  Rechargeable lithium ones may be flat.
NUBS = {"AAAA": 0.7, "AAA": 0.8, "AA": 1.0, "A": 1.0, "C": 1.5, "D": 1.5, "N": 0.5, "A23": 0.5, "A27": 0.5, "CR2": 0.6, "CR123A": 0.6}


FLAT_DIMPLE = 1.9  # least height of the dimples for batteries without a nub, to reach past the plastic that holds the contacts


def contact_defaults(d, nub):
    """Contacts for a battery of this diameter, whose nub stands out so far: measured ones for AAA and AA, scaled for others."""
    half = lambda v: round(2 * v) / 2
    big, small = max(0.0, d - 14.5), min(1.0, d / 10.5)
    # AAA 8 x 9 mm and 21 x 9 mm, AA 10 x 9 mm and 24 x 9 mm
    width = half(float(np.interp(d, (10.5, 14.5), (8, 10))) * small + 0.4 * big)
    height = half(9 * small + 0.4 * big)
    double = d + 1.3 + width + float(np.interp(d, (10.5, 14.5), (1.2, -1.8)))
    free = round(8.5 + 0.2 * big, 1)
    return dict(
        width=width,
        height=height,
        double=half(double),
        thickness=1.0,
        metal=0.3,
        dimple=max(round(1.6 + 0.025 * (d - 10.5), 1), 0.0 if nub else FLAT_DIMPLE),
        dimple_base=round(5 + 0.25 * (d - 10.5), 1),
        dimple_top=round(2.5 + 0.25 * (d - 10.5), 1),
        spring_width=round(5.2 * small + 0.35 * big, 1),
        spring=free,
        solid=round(free * 2.25 / 8.5, 2),
        tab=2.66,
        # Longer for thick batteries, to come out below the floor
        tab_length=max(7.0, float(math.ceil((d - height) / 2 + 4.2))) if d > 14.5 else 7.0,
    )


@dataclass
class BatteryParams:
    diameter: float
    length: float
    count: int = 1
    parallel: bool = False
    divider: float = 5.0  # height of the walls between the batteries
    nub: float = 1.0  # how far the plus nub stands out
    # Contacts
    pitch: float = 15.8  # from spring to dimple on a double plate, and between batteries
    plate_width: float = 10.0
    double_width: float = 24.0
    plate_height: float = 9.0
    plate_thickness: float = 1.0  # of the slot it needs, with the folded edges
    metal: float = 0.3
    dimple: float = 1.7  # its top above the back of the plate
    dimple_base: float = 6.0
    dimple_top: float = 3.5
    spring_width: float = 5.2
    spring: float = 8.5
    solid: float = 2.25  # length of the spring when fully compressed
    fitted: float = 4.75  # the spring's length with a battery in place
    tab: float = 2.66  # width of the solder tab
    tab_length: float = 7.0  # zero for no holes for the tabs
    channels: bool = False  # wires inside the box, instead of tabs through its floor
    wire: float = 1.6
    wire_hole: float = 3.6
    wires_right: bool = False  # they leave at the right end instead of the left one
    curved: bool = False  # thin walls that curve over the batteries hold them
    # The box, see within()
    side: float = 2.0
    bottom: float = 1.2
    floor: float = 1.2  # the same without what raises the batteries
    nozzle: float = 0.4
    layer: float = 0.2
    clearance: float = 0.15
    engagement: float = 0.4

    @property
    def tabs_below(self):
        """Whether solder tabs come out of the floor."""
        return not self.channels and self.tab_length > 0

    def within(self, shell, **more):
        """The same for a box that is a part of a case with these Params."""
        return replace(self, nozzle=shell.nozzle, layer=shell.layer, clearance=shell.clearance, engagement=shell.engagement, **more)
