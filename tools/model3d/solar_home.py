"""The solar inverter's house, modelled at the detail a service manual draws: the section of the
front wall the inverter hangs on under its single-pitch roof, the framed modules on their rails
and clamps, the cable run over the eave to the isolator, the inverter with its finned back cut
away over its boards, the battery tower and the meter. A generic system, no maker's shape. Built
in the house's own frame (x along the front wall, its face at y = 6500, z up) and stood in the
product turned a quarter round, as products-energy.ts draws that house.

    blender -b --factory-startup -P tools/model3d/solar_home.py -- \
        --out web/src/model/assets/solar-home.glb --points web/src/model/assets/solar-home.ts
"""

from __future__ import annotations

import sys
from math import atan, cos, sin
from pathlib import Path

import bmesh
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_energy as ke
import wall_units as wu

FACE, WIDTH = 6500.0, 8000.0  # the front wall's face in y, and the house's width the quarter turn is about
X0, X1 = 2050.0, 5210.0  # the section's two cuts
EAVE, BACK = 2600.0, FACE - 1560  # the wall's top at its face, and where the roof is cut
PITCH = atan(1600 / 6500)  # the roof's slope, rising to the back
TOP = (FACE + 300, EAVE - 300 * 1600 / 6500 + 170)  # the roof's upper edge over the eave, in y and z
BOX = (3900.0, FACE, 1000.0)
BATTERY = (2700.0, FACE, 0.0)
METER = (2300.0, FACE, 1300.0)
ISOLATOR = (4790.0, FACE, 1250.0)
PANELS = [2110.0 + 1020 * k for k in range(3)]  # each module's low edge in x: 1000 wide, 1700 up the slope
PARTS = ["wall", "roof", "array", "solar_feed", "inverter", "inverter_sink", "battery", "meter", "conduit"]
POINTS = {
    "inverter_box": (BOX[0] + 800, FACE, BOX[2]),
    "battery_terminal": (3600.0, FACE + 215, 760.0),
    "meter_terminal": (2460.0, FACE + 178, 1590.0),
    "solar_terminal": (4875.0, FACE + 110, 1375.0),
    "view_low": (X1, BACK, -100.0),
    "view_high": (X0, FACE + 520, 3260.0),
}
# The roof's own frame: x along the eave, s up the slope from the eave's edge, and out of the roof.
SLOPE = Matrix(
    (
        (1, 0, 0, 0),
        (0, -cos(PITCH), sin(PITCH), TOP[0]),
        (0, sin(PITCH), cos(PITCH), TOP[1]),
        (0, 0, 0, 1),
    )
)


def on_roof(part, name: str, build, **props: object) -> None:
    """A mesh built in the roof's own frame, laid on the slope."""

    def laid(bm: bmesh.types.BMesh) -> None:
        build(bm)
        bmesh.ops.transform(bm, matrix=SLOPE, verts=list(bm.verts))

    ke.mesh(part, name, laid, **props)


def prism(bm: bmesh.types.BMesh, profile: list[tuple[float, float]], x0: float, x1: float) -> None:
    """A profile in y and z drawn out along x."""
    ends = [[bm.verts.new((x, y, z)) for y, z in profile] for x in (x0, x1)]
    bm.faces.new(ends[0])
    bm.faces.new(ends[1])
    n = len(profile)
    for k in range(n):
        j = (k + 1) % n
        bm.faces.new([ends[0][k], ends[0][j], ends[1][j], ends[1][k]])


def roof(root, wall) -> None:
    """The roof's section on the wall: its slab cut at the back and at both ends, the wall's wedge
    under it, the fascia on its eave, and the standing seams of its sheets."""
    part = kit.empty("roof", root)
    rise = lambda y: (FACE - y) * 1600 / 6500  # noqa: E731
    slab = [(TOP[0], TOP[1] - 170), (TOP[0], TOP[1]), (BACK, EAVE + rise(BACK) + 170), (BACK, EAVE + rise(BACK))]
    ke.mesh(part, "roof.slab", lambda b: prism(b, slab, X0, X1))
    ke.mesh(part, "roof.fascia", lambda b: ke.bx(b, (X0, TOP[0], TOP[1] - 215), (X1, TOP[0] + 18, TOP[1] + 6)))
    wedge = [(FACE - 240, EAVE), (FACE, EAVE), (FACE - 240, EAVE + rise(FACE - 240))]
    ke.mesh(wall, "wall.wedge", lambda b: prism(b, wedge, X0, X1))

    def seams(bm: bmesh.types.BMesh) -> None:
        x = X0 + 230
        while x < X1:
            kit.wire(bm, [(x, 0, 1), (x, 1900, 1)])
            x += 450

    on_roof(part, "roof.seams", seams, tier="fine")


def array(root) -> None:
    """The array on the roof: each module's frame and glass with its cells, the two rails under
    them on their feet, the clamps between the modules and at the ends of the row."""
    part = kit.empty("array", root)

    def frames(bm: bmesh.types.BMesh) -> None:
        for x in PANELS:
            ke.bx(bm, (x, 120, 55), (x + 1000, 1820, 90))

    on_roof(part, "array.frames", frames)

    def rails(bm: bmesh.types.BMesh) -> None:
        for s in (500, 1440):
            ke.bx(bm, (PANELS[0] - 60, s - 20, 8), (PANELS[-1] + 1060, s + 20, 55))
            for x in (PANELS[0] - 40, *(p + 1010 for p in PANELS[:-1]), PANELS[-1] + 1040):
                ke.bx(bm, (x - 40, s - 45, 0), (x + 40, s + 45, 8))
            for x in (p + 1010 for p in PANELS[:-1]):
                ke.bx(bm, (x - 22, s - 22, 55), (x + 22, s + 22, 98))
            for x in (PANELS[0] - 14, PANELS[-1] + 1014):
                ke.bx(bm, (x - 14, s - 22, 55), (x + 14, s + 22, 98))

    on_roof(part, "array.rails", rails)

    def cells(bm: bmesh.types.BMesh) -> None:
        for x in PANELS:
            lo, hi = (x + 30, 150), (x + 970, 1790)
            kit.wire(bm, [(lo[0], lo[1], 91), (hi[0], lo[1], 91), (hi[0], hi[1], 91), (lo[0], hi[1], 91)], closed=True)
            for k in range(1, 6):
                u = lo[0] + (hi[0] - lo[0]) * k / 6
                kit.wire(bm, [(u, lo[1], 91), (u, hi[1], 91)])
            for k in range(1, 10):
                s = lo[1] + (hi[1] - lo[1]) * k / 10
                kit.wire(bm, [(lo[0], s, 91), (hi[0], s, 91)])

    on_roof(part, "array.cells", cells, tier="fine")


def solar_feed(root) -> None:
    """The array's cable run: from under the modules over the eave, back under it to the wall and
    down to the isolator, then on to the inverter."""
    part = kit.empty("solar_feed", root)
    x, y = ISOLATOR[0] + 85, FACE + 55
    over = [tuple(SLOPE @ Vector((x, s, 30))) for s in (200, -30)]

    def build(bm: bmesh.types.BMesh) -> None:
        wu.isolator(bm, ISOLATOR)
        kit.tube(bm, [*over, (x, TOP[0] + 45, 2440), (x, y, 2440), (x, y, 1540)], 16, 8, bend=40)
        run = [(x, y, 1210), (x, y, 900), (x, FACE + 215, 900), (4590, FACE + 215, 900), (4590, FACE + 215, 945)]
        ke.conduit(bm, run, 16)
        for z in (1800, 2200):
            ke.bx(bm, (x - 22, FACE, z - 11), (x + 22, y + 22, z + 11))

    ke.mesh(part, "solar_feed.run", build)


def conduits(root) -> None:
    """The runs on the wall: the battery's to the inverter, and the inverter's over the battery to
    the meter."""
    part = kit.empty("conduit", root)
    y = FACE + 215
    runs = [
        [(3600, y, 760), (4010, y, 760), (4010, y, 945)],
        [(3900, FACE + 50, 1850), (2460, FACE + 50, 1850), (2460, FACE + 50, 1792)],
    ]
    ke.mesh(part, "conduit.runs", lambda b: [ke.conduit(b, r, 18) for r in runs])


def build():
    kit.reset()
    root = kit.empty("solar_home")
    wall = wu.wall(root, (X0, X1), FACE, EAVE, -1, behind=1320)
    roof(root, wall)
    array(root)
    solar_feed(root)
    wu.inverter(root, BOX, -1, 30)
    wu.battery(root, BATTERY, -1, 1500, False)
    wu.meter(root, METER)
    conduits(root)
    for name, at in POINTS.items():
        kit.empty(name, root, at)
    # The house's front, drawn on its own +y, stood on the product's +x: (x, y) to (y, WIDTH - x).
    ke.place_all(root, Matrix(((0, 1, 0, 0), (-1, 0, 0, WIDTH), (0, 0, 1, 0), (0, 0, 0, 1))))
    return root


ke.run(Path(__file__).name, "SOLAR_HOME", build, PARTS, list(POINTS))
