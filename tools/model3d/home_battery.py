"""The home battery, modelled at the detail a service manual draws: the section of the house's
wall it hangs on, the hybrid inverter with its finned back cut away over its boards, the battery
tower cut away over its modules, the breaker panel, the meter, the conduits between them and the
array's isolator. A generic system, no maker's shape. In millimetres, in the house's own frame
(products-energy.ts): x along the front wall, the wall's face at y = 7000, z up.

    blender -b --factory-startup -P tools/model3d/home_battery.py -- \
        --out web/src/model/assets/home-battery.glb --points web/src/model/assets/home-battery.ts
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_energy as ke
import wall_units as wu

FACE = 7000.0  # the wall's face, in y
BOX = (7400.0, FACE, 1000.0)  # the inverter's box, its low corner on the wall
BATTERY = (6300.0, FACE, 0.0)
METER = (5800.0, FACE, 1300.0)
PANEL = (6480.0, FACE, 1650.0)
ISOLATOR = (8320.0, FACE, 1250.0)
PARTS = [
    *("wall", "inverter", "inverter_sink", "battery", "battery_modules", "meter", "breaker_panel"),
    *("conduit", "solar_feed"),
]
POINTS = {
    "inverter_box": BOX,
    "battery_terminal": (7200.0, FACE + 215, 760.0),
    "meter_terminal": (5960.0, FACE + 178, 1590.0),
    "solar_terminal": (8405.0, FACE + 110, 1375.0),
    "view_low": (5700.0, FACE - 240, -100.0),
    "view_high": (8590.0, FACE + 520, 2280.0),
}


def conduits(root) -> None:
    """The runs on the wall: the battery's to the inverter, the inverter's to the breaker panel,
    and the panel's to the meter."""
    part = kit.empty("conduit", root)
    y = FACE + 215
    runs = [
        [(7200, y, 760), (7510, y, 760), (7510, y, 945)],
        [(7400, FACE + 70, 1850), (6880, FACE + 70, 1850)],
        [(6480, FACE + 50, 1900), (5960, FACE + 50, 1900), (5960, FACE + 50, 1792)],
    ]
    ke.mesh(part, "conduit.runs", lambda b: [ke.conduit(b, r, 18) for r in runs])


def solar_feed(root) -> None:
    """What comes from the array: its conduit down the wall, its isolator, and the run on to the
    inverter."""
    part = kit.empty("solar_feed", root)
    x, y = ISOLATOR[0] + 85, FACE + 55

    def build(bm) -> None:
        wu.isolator(bm, ISOLATOR)
        ke.conduit(bm, [(x, y, 1290 + 250), (x, y, POINTS["view_high"][2])], 16)
        ke.conduit(
            bm, [(x, y, 1210), (x, y, 900), (x, FACE + 215, 900), (8090, FACE + 215, 900), (8090, FACE + 215, 945)], 16
        )

    ke.mesh(part, "solar_feed.run", build)


def build():
    kit.reset()
    root = kit.empty("home_battery")
    wu.wall(root, (POINTS["view_low"][0], POINTS["view_high"][0]), FACE, POINTS["view_high"][2], 1)
    wu.inverter(root, BOX, 1, 180)
    wu.battery(root, BATTERY, 1, 1500, True)
    wu.meter(root, METER)
    wu.breaker_panel(root, PANEL, 1)
    conduits(root)
    solar_feed(root)
    for name, at in POINTS.items():
        kit.empty(name, root, at)
    return root


ke.run(Path(__file__).name, "HOME_BATTERY", build, PARTS, list(POINTS))
