"""The cordless stick vacuum, modelled at the detail a service manual draws: a generic machine, no
maker's shape. In millimetres, z up, its rear (the grip and the battery) towards +y and the
viewer, its wand raked down and away to the floor head, as the page's own drawing stands it. The
near top quarter of the motor's housing is cut away, to show the motor, its impeller and where
the drive's disc sits behind it; a corner of the battery, to show its cells; the bin is clear.

    blender -b --factory-startup -P tools/model3d/vacuum_cleaner.py -- \
        --out web/src/model/assets/vacuum-cleaner.glb --points web/src/model/assets/vacuum-cleaner.ts

`--preview <png>` also renders a clay picture from the page's isometric view.
"""

from __future__ import annotations

import sys
from math import cos, pi, sin
from pathlib import Path

import bmesh

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_home as kh

X, Z = 80.0, 320.0  # the motor's axis, along y
REAR, FRONT = 428.0, 268.0  # the housing's two ends
TOP = (X, 250.0, 300.0)  # the bin's top, on the wand's line
DOWN = (0.0, -0.486, -0.874)  # the way down that line, the bin's and the wand's one axis
BIN, COLLAR, NECK = 200.0, 250.0, 938.0  # how far down the line the bin, its collar and the wand end
QUARTER = (276.0, 394.0)  # the length of the housing whose near top quarter is cut away
PARTS = [
    *("housing", "handle", "battery", "bin", "cyclone", "filter", "motor", "impeller"),
    *("board_mount", "wand", "floor_head", "brush"),
]
POINTS = {
    "board_anchor": (X, 371.0, Z),
    "motor_terminal": (X, 350.0, 350.0),
    "battery_terminal": (X, 470.0, 266.0),
}


def along(t: float, off: float = 0.0) -> tuple:
    """A point `t` down the wand's line from the bin's top, `off` to the viewer's side of it."""
    return (TOP[0] + off, TOP[1] + DOWN[1] * t, TOP[2] + DOWN[2] * t)


def quarter(grow: float = 0.0):
    """The near top quarter of the housing, as a cutter's builder."""
    lo, hi = (X, QUARTER[0] - grow, Z), (X + 90, QUARTER[1] + grow, Z + 90)
    return lambda b: kit.box(b, lo, hi)


def on_axis(y: float, r: float, deg: float) -> tuple:
    return kh.on_ring((X, y, Z), "y", r, deg)


def housing(root) -> None:
    """The motor's housing: its shell from the domed exhaust cap to the bin's mouth, cut open on
    the near top quarter; the exhaust's slots round its rear; the motor's three mounts inside."""
    part = kit.empty("housing", root)
    shell = [(0, 0), (2, 30), (8, 42), (24, 47), (30, 55), (48, 57), (152, 56), (158, 51), (160, 38)]
    bm = bmesh.new()
    kit.lathe(bm, (X, REAR, Z), (0, -1, 0), shell, 48)
    kh.carve("housing.shell", bm, part, [quarter()], thick=2.5)
    bm = bmesh.new()
    for k in range(30):
        deg = 12 * k + 6
        if not 0 < deg < 90:
            kit.wire(bm, [on_axis(380, 57.4, deg), on_axis(396, 56.2, deg)])
    for r in (16, 28):
        kit.wire(bm, kh.ring((X, REAR - 2 - (30 - r) * 0.4, Z), "y", r, 32), closed=True)
    kit.finish("housing.vents", bm, part, tier="fine")
    bm = bmesh.new()
    for deg in (90, 210, 330):
        strut = kh.added(bm, lambda: kit.box(bm, (X + 25, 322, Z - 3), (X + 54, 334, Z + 3)))
        kh.turned(bm, strut, (X, 0, Z), "y", -deg)
    kit.finish("housing.mounts", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (X - 14, 400, Z + 40), (X + 14, 420, Z + 52), 4, 2, "z")
    kit.cyl(bm, (X, 410, Z + 52), (X, 410, Z + 55), 6, 12)
    kit.finish("housing.button", bm, part)


def handle(root) -> None:
    """The loop handle behind the housing, from the cap's top round to the battery's top: the grip
    its rear bar, the trigger inside the loop."""
    part = kit.empty("handle", root)
    loop = [(X, 414, 358), (X, 468, 368), (X, 508, 358), (X, 514, 320), (X, 508, 284), (X, 468, 276), (X, 414, 280)]
    bm = bmesh.new()
    kit.tube(bm, loop, 15, 12, bend=26)
    kit.finish("handle.loop", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (X - 5, 484, 328), (X + 5, 499, 350), 4, 2, "x")
    for z in (300, 308, 316, 324, 332, 340):
        kit.wire(bm, kh.ring((X, 512, z), "z", 15.6, 12), closed=True)
    kit.finish("handle.trigger", bm, part, tier="fine")


def battery(root) -> None:
    """The battery pack under the handle: its case, cut away at one corner to show its cells; its
    latch at the rear and its contacts on top."""
    part = kit.empty("battery", root)
    bm = bmesh.new()
    kit.rbox(bm, (44, 420, 190), (116, 520, 266), 9, 3, "y")
    kh.carve("battery.case", bm, part, [lambda b: kit.box(b, (92, 436, 204), (130, 506, 280))], thick=2.5)
    bm = bmesh.new()
    for x in (62, 98):
        for k in range(4):
            y = 437 + 22 * k
            kit.cyl(bm, (x, y, 196), (x, y, 258), 9, 14)
            kit.cyl(bm, (x, y, 258), (x, y, 261), 4, 8)
    kit.finish("battery.cells", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (64, 520, 232), (96, 525, 256), 4, 2, "y")
    kit.box(bm, (66, 456, 266), (94, 484, 270))
    for z in (204, 214, 224):
        kit.box(bm, (43, 430, z), (44, 510, z + 4))
    kit.finish("battery.latch", bm, part)


def bin_(root) -> None:
    """The clear dust bin on the wand's line, drawn as its rings and outline so the cyclone is
    seen in it; the rim of its bottom door."""
    part = kit.empty("bin", root)
    bm = bmesh.new()
    kh.clear_lathe(bm, TOP, DOWN, [(-6, 44), (8, 56), (90, 57), (170, 57), (192, 52), (BIN, 32)])
    kit.finish("bin.wall", bm, part)
    bm = bmesh.new()
    kit.lathe(bm, along(184), DOWN, [(0, 54.5), (0, 58.5), (6, 58.5), (10, 53), (16, 33)], 40)
    kit.finish("bin.door", bm, part, sheet=1)


def cyclone(root) -> None:
    """Inside the bin: the shroud with its mesh, the skirt under it, and the cone the dust spins
    down."""
    part = kit.empty("cyclone", root)
    bm = bmesh.new()
    kit.lathe(bm, along(4), DOWN, [(0, 36), (70, 36), (74, 46), (78, 46), (78, 30), (160, 11), (172, 11)], 32)
    kit.finish("cyclone.cone", bm, part, sheet=1)
    bm = bmesh.new()
    for k in range(8):
        kit.wire(bm, _round(along(10 + 8 * k), 36.6, 32), closed=True)
    for k in range(24):
        t = 2 * pi * k / 24
        a, b = _round(along(8), 36.6, 1, t)[0], _round(along(70), 36.6, 1, t)[0]
        kit.wire(bm, [a, b])
    kit.finish("cyclone.mesh", bm, part, tier="fine")


def _round(c: tuple, r: float, n: int, start: float = 0.0) -> list:
    """Points round the wand's line at `c`."""
    u, w = (1.0, 0.0, 0.0), (0.0, DOWN[2], -DOWN[1])
    out = []
    for k in range(n):
        t = start + 2 * pi * k / n
        out.append(tuple(c[i] + r * (cos(t) * u[i] + sin(t) * w[i]) for i in range(3)))
    return out


def filter_(root) -> None:
    """The pleated filter between the bin and the motor's inlet, in its collar."""
    part = kit.empty("filter", root)
    bm = bmesh.new()
    kit.lathe(bm, along(-40), DOWN, [(0, 36), (0, 44), (6, 48), (30, 48), (34, 44), (34, 36)], 32)
    kit.finish("filter.collar", bm, part)
    bm = bmesh.new()
    for k in range(24):
        t = 2 * pi * k / 24
        kit.wire(bm, [_round(along(-33), 48.5, 1, t)[0], _round(along(-11), 48.5, 1, t)[0]])
    kit.finish("filter.pleats", bm, part, tier="fine")


def motor(root) -> None:
    """The high-speed motor on the housing's axis: its stator and coils, cut with the housing's
    quarter; its rotor whole on its shaft, a bearing at each end; its terminals on top."""
    part = kit.empty("motor", root)
    c = (X, 304.0, Z)
    bm = bmesh.new()
    kh.stator(bm, c, "y", (18, 25, 11.5), 58, 6)
    kh.carve("motor.stator", bm, part, [quarter(2)])
    bm = bmesh.new()
    kh.coils(bm, c, "y", (12.5, 17.5), 58, 6)
    kh.carve("motor.coils", bm, part, [quarter(8)], tier="fine")
    bm = bmesh.new()
    kit.lathe(bm, (X, 298, Z), "y", [(0, 0), (0, 3.5), (8, 3.5), (8, 10), (62, 10), (62, 3.5), (70, 3.5), (70, 0)], 20)
    for y in (298, 364):
        kit.lathe(bm, (X, y, Z), "y", [(0, 4), (0, 9), (5, 9), (5, 4), (0, 4)], 16)
    kit.finish("motor.rotor", bm, part)
    bm = bmesh.new()
    kit.box(bm, (X - 9, 344, Z + 25), (X + 9, 358, Z + 30))
    for k in range(3):
        kit.cyl(bm, (X - 6 + 6 * k, 351, Z + 30), (X - 6 + 6 * k, 351, Z + 33), 1.8, 6)
    kit.finish("motor.terminals", bm, part)


def blade(k: int) -> list[list[tuple]]:
    """One of the impeller's blades, swept back from its eye to its rim."""
    rows = []
    for i in range(6):
        u = i / 5
        r, t = 14 + 26 * u, 2 * pi * k / 9 + 0.9 * u
        rows.append([(X + r * cos(t), y, Z + r * sin(t)) for y in (296.0, 296 - 16 + 9 * u)])
    return rows


def impeller(root) -> None:
    """The impeller in front of the motor: its back plate and hub, its nine swept blades, and
    the ring of vanes that turns its air back past the motor."""
    part = kit.empty("impeller", root)
    bm = bmesh.new()
    kit.lathe(bm, (X, 298, Z), (0, -1, 0), [(0, 0), (0, 41), (2, 41), (2, 12), (16, 7), (20, 0)], 32)
    kit.finish("impeller.plate", bm, part)
    bm = bmesh.new()
    for k in range(9):
        kit.grid(bm, blade(k))
    kit.finish("impeller.blades", bm, part, sheet=1)
    bm = bmesh.new()
    for k in range(12):
        vane = kh.added(bm, lambda: kit.box(bm, (X + 44, 300, Z - 1.2), (X + 53, 316, Z + 1.2)))
        kh.turned(bm, vane, (X, 0, Z), "y", -(30 * k + 15))
    kit.finish("impeller.vanes", bm, part, tier="fine")


def board_mount(root) -> None:
    """Where the drive's disc sits behind the motor: three posts from the motor's end to the
    disc, in the exhaust's air."""
    part = kit.empty("board_mount", root)
    bm = bmesh.new()
    kh.bolts(bm, [on_axis(364, 23, deg) for deg in (135, 255, 15)], "y", 2.6, 7)
    kit.lathe(bm, (X, 374, Z), "y", [(0, 27.5), (0, 29), (3, 29), (3, 27.5), (0, 27.5)], 32)
    kit.finish("board_mount.posts", bm, part)


def wand(root) -> None:
    """The wand down to the floor head: the bin's collar with its catch, the tube, and the
    coupling at its foot."""
    part = kit.empty("wand", root)
    bm = bmesh.new()
    kit.lathe(bm, along(BIN), DOWN, [(0, 32), (8, 28), (36, 26), (50, 21), (50, 17), (NECK - BIN, 17)], 20)
    kit.lathe(bm, along(NECK - 96), DOWN, [(0, 17), (4, 21), (70, 21), (76, 17)], 20)
    kit.finish("wand.tube", bm, part, sheet=1)
    bm = bmesh.new()
    at = along(BIN + 20, 24)
    kit.rbox(bm, (at[0] - 2, at[1] - 9, at[2] - 14), (at[0] + 6, at[1] + 9, at[2] + 14), 3, 2, "x")
    at = along(NECK - 60, 19)
    kit.rbox(bm, (at[0] - 2, at[1] - 7, at[2] - 11), (at[0] + 5, at[1] + 7, at[2] + 11), 3, 2, "x")
    kit.finish("wand.catches", bm, part)
    bm = bmesh.new()
    for t in (COLLAR + 30, COLLAR + 36, NECK - 130, NECK - 124):
        kit.wire(bm, _round(along(t), 17.5, 16), closed=True)
    kit.finish("wand.rings", bm, part, tier="fine")


def floor_head(root) -> None:
    """The floor head: its low body with the brush's window in its top, the neck the wand turns
    on, and its two rear wheels."""
    part = kit.empty("floor_head", root)
    foot = along(NECK)
    y0 = foot[1]
    bm = bmesh.new()
    kit.rbox(bm, (-4, y0 - 72, -600), (164, y0 + 44, -562), 14, 4, "x")
    window = lambda b: kit.rbox(b, (10, y0 - 66, -584), (150, y0 - 28, -540), 6, 2, "z")  # noqa: E731
    kh.carve("floor_head.body", bm, part, [window])
    bm = bmesh.new()
    kit.cyl(bm, (X - 30, y0 + 2, -548), (X + 30, y0 + 2, -548), 19, 20)
    kit.lathe(
        bm,
        (foot[0], foot[1] + DOWN[1] * 30, foot[2] + DOWN[2] * 30),
        tuple(-v for v in DOWN),
        [(0, 19), (40, 21), (40, 17)],
        16,
    )
    for x in (-8, 156):
        kit.cyl(bm, (x, y0 + 30, -584), (x + 12, y0 + 30, -584), 15, 16)
        kit.cyl(bm, (x - 1, y0 + 30, -584), (x + 13, y0 + 30, -584), 5, 8)
    kit.finish("floor_head.neck", bm, part)
    bm = bmesh.new()
    kit.wire(bm, [(0, y0 - 18, -561.6), (160, y0 - 18, -561.6)])
    kit.wire(bm, [(0, y0 + 24, -561.6), (160, y0 + 24, -561.6)])
    for z in (-592, -586):
        kit.wire(bm, [(164.4, y0 - 60, z), (164.4, y0 + 34, z)])
    for k in range(5):
        kit.wire(bm, [(58 + 11 * k, y0 + 30, -561.6), (58 + 11 * k, y0 + 40, -561.6)])
    kit.finish("floor_head.seams", bm, part, tier="fine")


def brush(root) -> None:
    """The brush roller in the head's window, its bristles in a spiral round it."""
    part = kit.empty("brush", root)
    y0 = along(NECK)[1] - 47
    bm = bmesh.new()
    kit.cyl(bm, (12, y0, -574), (148, y0, -574), 15, 16)
    kit.finish("brush.roller", bm, part)
    bm = bmesh.new()
    for start in (0.0, pi):
        run = [
            (12 + 136 * k / 40, y0 + 15.6 * cos(start + k * 0.47), -574 + 15.6 * sin(start + k * 0.47))
            for k in range(41)
        ]
        kit.wire(bm, run)
    kit.finish("brush.bristles", bm, part, tier="fine")


def build(root) -> None:
    for make in (housing, handle, battery, bin_, cyclone, filter_, motor, impeller):
        make(root)
    for make in (board_mount, wand, floor_head, brush):
        make(root)


kh.run(build, "VACUUM_CLEANER", PARTS, POINTS, (300.0, 820.0, 980.0), Path(__file__).name)
