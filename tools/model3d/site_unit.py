"""The site unit, modelled at the detail a service manual draws: on its pad, a battery cabinet
shut behind its doors with the cooling unit on one of them, a second cut away over its racks of
modules, the power cabinet with its front half taken off its frame where the converter's plates
stand, its roof fans, the grid's kiosk and the charger posts. A generic unit, no maker's shape. In
millimetres from the power cabinet's own corner (the product stands it after its battery
cabinets): x along the row, y from the back to the doors, z up.

    blender -b --factory-startup -P tools/model3d/site_unit.py -- \
        --out web/src/model/assets/site-unit.glb --points web/src/model/assets/site-unit.ts
"""

from __future__ import annotations

import sys
from pathlib import Path

import bmesh

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_energy as ke

FAR, NEAR = -2600.0, -1300.0  # the two battery cabinets' low edges in x, each 1200 wide
POSTS = [-2500.0 + 950 * k for k in range(4)]  # the charger posts' low edges in x, 1400 before the doors
PARTS = [
    *("pad", "battery_far", "cooling_unit", "battery_near", "racks", "power_cabinet", "roof_fans", "grid_box"),
    *(f"charger_post_{k + 1}" for k in range(4)),
]
POINTS = {
    "battery_terminal": (NEAR + 600, 500.0, 2250.0),
    "grid_terminal": (1950.0, 450.0, 1300.0),
    **{f"charger_terminal_{k + 1}": (x + 190, 2400.0, 100.0) for k, x in enumerate(POSTS)},
}


def housing(part, name: str, x0: float, x1: float, cuts: list, roof_to: float = 1035) -> None:
    """A cabinet's housing from x0 to x1: its body on a base with two fork pockets, its roof cap
    with a lifting lug at each front corner, and what is cut out of the body."""
    ke.carved(part, f"{name}.body", lambda b: ke.rbx(b, (x0, 0, 100), (x1, 1000, 2200), 18, "z", 2), cuts)
    slots = [((x + 0.0, 900, 20), (x + 220.0, 1010, 80)) for x in (x0 + 180, x1 - 400)]
    ke.carved(part, f"{name}.base", lambda b: ke.bx(b, (x0 + 30, 30, 0), (x1 - 30, 970, 100)), slots)

    def cap(bm: bmesh.types.BMesh) -> None:
        ke.bx(bm, (x0 - 25, -25, 2200), (x1 + 25, roof_to, 2250))
        for x in (x0 + 50, x1 - 110):
            ke.bx(bm, (x, 60, 2250), (x + 60, 80, 2310))

    ke.mesh(part, f"{name}.roof", cap)


def battery_far(root) -> None:
    """The battery cabinet shut: its two doors with their hinges and handles, the louvres in the
    near door, and the cooling unit on the far one with its grille and its fan behind a guard."""
    part = kit.empty("battery_far", root)
    x0, x1, xm = FAR, FAR + 1200, FAR + 600
    housing(part, "battery_far", x0, x1, [])

    def doors(bm: bmesh.types.BMesh) -> None:
        ke.bx(bm, (x0 + 12, 1000, 135), (xm - 4, 1006, 2165))
        ke.bx(bm, (xm + 4, 1000, 135), (x1 - 12, 1006, 2165))
        ke.bx(bm, (xm + 34, 1006, 1030), (xm + 62, 1030, 1210))
        for x in (x0 + 8, x1 - 8):
            for z in (350, 1150, 1950):
                kit.cyl(bm, (x, 1010, z - 40), (x, 1010, z + 40), 11, 8)

    ke.mesh(part, "battery_far.doors", doors)

    def vents(bm: bmesh.types.BMesh) -> None:
        for z in (260, 1740):
            ke.ribs(bm, (xm + 110, 1006, z), (x1 - 80, 1010, z + 320), 8)
        ke.bx(bm, (xm + 150, 1006, 1380), (xm + 330, 1008, 1500))

    ke.mesh(part, "battery_far.vents", vents, tier="fine")
    unit = kit.empty("cooling_unit", root)
    a, b = x0 + 70, xm - 70
    cx = (a + b) / 2

    def box(bm: bmesh.types.BMesh) -> None:
        ke.rbx(bm, (a, 1006, 900), (b, 1190, 1980), 22, "y", 2)
        kit.cyl(bm, (cx, 1190, 1250), (cx, 1197, 1250), 180, 40)
        kit.cyl(bm, (cx, 1197, 1250), (cx, 1200, 1250), 48, 16)

    ke.mesh(unit, "cooling_unit.box", box)
    ke.mesh(
        unit, "cooling_unit.grille", lambda m: ke.ribs(m, (a + 45, 1190, 1560), (b - 45, 1194, 1900), 9), tier="fine"
    )
    ke.mesh(unit, "cooling_unit.side", lambda m: ke.ribs(m, (b, 1040, 1010), (b + 3, 1160, 1480), 10), tier="fine")
    ke.guard(unit, "cooling_unit.guard", (cx, 1203, 1250), "y", 168)


def battery_near(root) -> None:
    """The battery cabinet cut away over its racks, the post between its two columns left in."""
    part = kit.empty("battery_near", root)
    x0, x1 = NEAR, NEAR + 1200
    housing(part, "battery_near", x0, x1, [((x0 + 50, 300, 150), (x1 - 50, 1010, 2120))])
    ke.mesh(part, "battery_near.post", lambda b: ke.bx(b, (x0 + 582, 930, 150), (x0 + 618, 992, 2120)))


def racks(root) -> None:
    """The racks in the cut: two columns of six modules, each with its handles and terminals,
    linked up each column, the string's switch box over them."""
    part = kit.empty("racks", root)
    x0, x1 = NEAR, NEAR + 1200
    slots = [(xa, 170 + 280 * k) for xa in (x0 + 60, x0 + 620) for k in range(6)]

    def blocks(bm: bmesh.types.BMesh) -> None:
        for xa, z in slots:
            ke.rbx(bm, (xa, 330, z), (xa + 520, 960, z + 255), 8, "y", 2)
            for x in (xa + 200, xa + 320):
                kit.cyl(bm, (x, 960, z + 128), (x, 976, z + 128), 21, 12)
        ke.bx(bm, (x0 + 60, 330, 1860), (x1 - 60, 960, 2100))
        ke.bx(bm, (x0 + 140, 960, 1900), (x0 + 330, 966, 2060))
        for x in (x0 + 820, x0 + 960):
            kit.cyl(bm, (x, 960, 1975), (x, 982, 1975), 34, 16)

    ke.mesh(part, "racks.modules", blocks)

    def leads(bm: bmesh.types.BMesh) -> None:
        for xa, z in slots:
            for x in (xa + 70, xa + 450):
                grip = [(x, 960, z + 70), (x, 992, z + 70), (x, 992, z + 185), (x, 960, z + 185)]
                kit.tube(bm, grip, 7, 6, bend=14)
            if z < 170 + 280 * 5:
                link = [(xa + 320, 976, z + 128), (xa + 320, 997, z + 128), (xa + 200, 997, z + 408)]
                kit.tube(bm, [*link, (xa + 200, 976, z + 408)], 9, 6, bend=18)

    ke.mesh(part, "racks.leads", leads)

    def small(bm: bmesh.types.BMesh) -> None:
        for xa, z in slots:
            ke.bx(bm, (xa + 240, 960, z + 195), (xa + 280, 962, z + 222))
        ke.bx(bm, (x0 + 215, 966, 1950), (x0 + 255, 990, 2010))
        ke.bx(bm, (x0 + 420, 960, 1930), (x0 + 640, 963, 2030))

    ke.mesh(part, "racks.small", small, tier="fine")


def power_cabinet(root) -> None:
    """The power cabinet: its back half whole (the air tunnel, its side louvred), its front half
    taken off the frame's posts and rails where the converter's plates stand, the cables' entry
    through the floor, and the hinges the doors came off."""
    part = kit.empty("power_cabinet", root)
    housing(part, "power_cabinet", 0, 1500, [((40, 560, 140), (1530, 1030, 2260))], roof_to=560)

    def frame(bm: bmesh.types.BMesh) -> None:
        ke.bx(bm, (1440, 940, 140), (1500, 1000, 2200))
        ke.bx(bm, (40, 940, 2140), (1440, 1000, 2200))
        ke.bx(bm, (1440, 560, 2140), (1500, 940, 2200))
        ke.bx(bm, (480, 620, 140), (1020, 900, 150))
        for x in (600, 750, 900):
            kit.cyl(bm, (x, 760, 150), (x, 760, 190), 34, 6)
            kit.cyl(bm, (x, 760, 190), (x, 760, 330), 22, 10)
        for x in (8, 1492):
            for z in (400, 1150, 1900):
                kit.cyl(bm, (x, 1010, z - 40), (x, 1010, z + 40), 11, 8)

    ke.mesh(part, "power_cabinet.frame", frame)
    ke.mesh(part, "power_cabinet.louvres", lambda b: ke.ribs(b, (1500, 80, 400), (1504, 500, 1900), 16), tier="fine")
    fans = kit.empty("roof_fans", root)

    def rims(bm: bmesh.types.BMesh) -> None:
        for x in (400, 1100):
            kit.cyl(bm, (x, 270, 2250), (x, 270, 2292), 195, 40)
            kit.cyl(bm, (x, 270, 2292), (x, 270, 2298), 50, 16)

    ke.mesh(fans, "roof_fans.rims", rims)
    for k, x in enumerate((400, 1100)):
        ke.guard(fans, f"roof_fans.guard{k}", (x, 270, 2300), "z", 184)


def grid_box(root) -> None:
    """The grid's kiosk beside the power cabinet: its body on a plinth under its roof, its door
    with handle and louvres, and the two ducts that take its cables down into the ground."""
    part = kit.empty("grid_box", root)

    def body(bm: bmesh.types.BMesh) -> None:
        ke.bx(bm, (1690, 90, 0), (2210, 810, 60))
        ke.rbx(bm, (1700, 100, 60), (2200, 800, 1250), 12, "z", 2)
        ke.bx(bm, (1675, 75, 1250), (2225, 825, 1300))
        ke.bx(bm, (1722, 800, 100), (2178, 805, 1210))
        ke.bx(bm, (1750, 805, 600), (1776, 826, 760))
        for x in (1850, 2050):
            kit.tube(bm, [(x, 800, 220), (x, 900, 220), (x, 900, 0)], 30, 8, bend=70)
            kit.cyl(bm, (x, 900, 0), (x, 900, 40), 44, 10)

    ke.mesh(part, "grid_box.body", body)

    def small(bm: bmesh.types.BMesh) -> None:
        ke.ribs(bm, (1820, 805, 960), (2140, 809, 1160), 6)
        ke.ribs(bm, (2200, 180, 900), (2204, 720, 1160), 7)
        ke.bx(bm, (1880, 805, 640), (2080, 807, 760))

    ke.mesh(part, "grid_box.small", small, tier="fine")


def charger_post(root, k: int, x0: float) -> None:
    """A charger post on its foot plate: its body, its screen and reader, its light, the holster
    on its side with the connector in it, and the cable looped down from the post to it."""
    part = kit.empty(f"charger_post_{k + 1}", root)
    name = f"charger_post_{k + 1}"

    def body(bm: bmesh.types.BMesh) -> None:
        ke.rbx(bm, (x0, 2400, 20), (x0 + 380, 2660, 1600), 36, "z", 3)
        ke.bx(bm, (x0 - 30, 2370, 0), (x0 + 410, 2690, 20))
        ke.bx(bm, (x0 + 70, 2660, 1100), (x0 + 310, 2665, 1450))
        ke.bx(bm, (x0 + 380, 2480, 900), (x0 + 424, 2580, 1120))
        kit.cyl(bm, (x0 + 452, 2530, 1000), (x0 + 452, 2530, 1190), 27, 12)
        loop = [(x0 + 380, 2530, 1330), (x0 + 470, 2530, 1330), (x0 + 540, 2560, 760), (x0 + 500, 2545, 330)]
        kit.tube(bm, [*loop, (x0 + 452, 2530, 560), (x0 + 452, 2530, 1000)], 13, 6, bend=90)

    ke.mesh(part, f"{name}.body", body)

    def small(bm: bmesh.types.BMesh) -> None:
        ke.bx(bm, (x0 + 84, 2665, 1114), (x0 + 296, 2666, 1436))
        ke.bx(bm, (x0 + 150, 2660, 940), (x0 + 230, 2663, 1030))
        ke.bx(bm, (x0 + 40, 2660, 1500), (x0 + 340, 2663, 1530))
        for x in (x0 - 12, x0 + 392):
            for y in (2385, 2675):
                ke.bolt(bm, (x, y, 20), (0, 0, 1), 9, 6)

    ke.mesh(part, f"{name}.small", small, tier="fine")


def build():
    kit.reset()
    root = kit.empty("site_unit")
    pad = kit.empty("pad", root)
    ke.mesh(pad, "pad.slab", lambda b: ke.bx(b, (FAR - 150, -250, -150), (2330, 1300, 0)))
    for make in (battery_far, battery_near, racks, power_cabinet, grid_box):
        make(root)
    for k, x in enumerate(POSTS):
        charger_post(root, k, x)
    for name, at in POINTS.items():
        kit.empty(name, root, at)
    return root


ke.run(Path(__file__).name, "SITE_UNIT", build, PARTS, list(POINTS))
