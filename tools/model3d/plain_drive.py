"""The drive of an application with no product of its own, modelled at the detail a service
manual draws: a generic industrial drive on its heat sink, and the motor it turns beside it. In
millimetres, x across, y from the back to the front, z up. The near half of the drive's cover is
cut away, to show where its board lies; a quarter of the motor's frame, to show its stator and rotor.

    blender -b --factory-startup -P tools/model3d/plain_drive.py -- \
        --out web/src/model/assets/plain-drive.glb --points web/src/model/assets/plain-drive.ts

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

BOARD = (20.0, 40.0, 70.0)  # the board's near corner on its standoffs
BW, BD = 210.0, 240.0  # the board's size
SINK = (4.0, 30.0, 246.0, 290.0)  # the heat sink's base, in x and y
MX, MZ = 350.0, 100.0  # the motor's axis, along y
FRAME = (70.0, 210.0, 50.0)  # the motor's frame: its two ends and its radius under the fins
PARTS = [
    *("heatsink", "fans", "fan_guards", "cover", "keypad", "terminals", "glands", "mounting"),
    *("motor", "motor_core", "cables"),
]
POINTS = {
    "board_anchor": BOARD,
    "motor_terminal": (MX, 104.0, 188.0),
    "mains_terminal": (44.0, 306.0, 78.0),
}


def heatsink(root) -> None:
    """The heat sink under the board: its base, its fins along the fans' air, and the board's
    four standoffs on it."""
    part = kit.empty("heatsink", root)
    x0, y0, x1, y1 = SINK
    bm = bmesh.new()
    kit.box(bm, (x0, y0, 56), (x1, y1, 64))
    for dx, dy in ((5, 5), (BW - 5, 5), (BW - 5, BD - 5), (5, BD - 5)):
        kit.cyl(bm, (BOARD[0] + dx, BOARD[1] + dy, 64), (BOARD[0] + dx, BOARD[1] + dy, BOARD[2]), 4, 8)
    kit.finish("heatsink.base", bm, part)
    bm = bmesh.new()
    for k in range(16):
        x = x0 + 1 + (x1 - x0 - 5) * k / 15
        kit.box(bm, (x, y0, 6), (x + 3, y1, 56))
    kit.finish("heatsink.fins", bm, part, tier="fine")


def fan_at(x: float) -> tuple:
    return (x, SINK[3] + 13.0, 31.0)


def fans(root) -> None:
    """The two fans on the sink's front end: each frame with its round throat, its hub and its
    seven blades."""
    part = kit.empty("fans", root)
    bm = bmesh.new()
    for x in (68, 182):
        kit.rbox(bm, (x - 26, SINK[3], 5), (x + 26, SINK[3] + 26, 57), 5, 2, "y")
    throats = [lambda b, x=x: kit.cyl(b, (x, SINK[3] - 5, 31), (x, SINK[3] + 31, 31), 23, 32) for x in (68, 182)]
    kh.carve("fans.frames", bm, part, throats)
    bm = bmesh.new()
    for x in (68, 182):
        c = fan_at(x)
        kit.lathe(bm, (c[0], c[1] - 9, c[2]), "y", [(0, 0), (0, 9.5), (18, 9.5), (20, 7), (20, 0)], 20)
    kit.finish("fans.hubs", bm, part)
    bm = bmesh.new()
    for x in (68, 182):
        c = fan_at(x)
        for k in range(7):
            rows = []
            for i in range(4):
                r = 9.5 + 12.5 * i / 3
                t0 = 2 * pi * k / 7 + 0.35 * i / 3
                half = 0.34 - 0.04 * i
                rows.append(
                    [(c[0] + r * cos(t0 + s * half), c[1] + s * 5.5, c[2] + r * sin(t0 + s * half)) for s in (-1, 1)]
                )
            kit.grid(bm, rows)
    kit.finish("fans.blades", bm, part, sheet=1)


def fan_guards(root) -> None:
    """Each fan's protection: wire rings on four spokes over its throat."""
    part = kit.empty("fan_guards", root)
    bm = bmesh.new()
    for x in (68, 182):
        c = (x, SINK[3] + 27.5, 31.0)
        for r in (7, 12, 17, 22):
            kit.wire(bm, kh.ring(c, "y", r, 28), closed=True)
    kit.finish("fan_guards.rings", bm, part, tier="fine")
    bm = bmesh.new()
    for x in (68, 182):
        c = (x, SINK[3] + 27.5, 31.0)
        for deg in (45, 135, 225, 315):
            kit.wire(bm, [kh.on_ring(c, "y", 5, deg), kh.on_ring(c, "y", 31, deg)])
        kit.wire(bm, kh.ring(c, "y", 5, 12), closed=True)
    kit.finish("fan_guards.spokes", bm, part)


def cover(root) -> None:
    """The cover over the board: its walls and top, its near half cut away, the slots in what is
    left of its top, and its screws."""
    part = kit.empty("cover", root)
    x0, y0, x1, y1 = SINK
    bm = bmesh.new()
    kit.rbox(bm, (x0, y0, 64), (x1, y1, 150), 8)
    kh.open_ends(bm, up=False)
    cutters = [lambda b: kit.rbox(b, (118, y0 - 10, 88), (x1 + 20, y1 + 20, 170), 10, 3, "y")]
    kh.carve("cover.shell", bm, part, cutters, thick=1.5)
    bm = bmesh.new()
    for k in range(9):
        y = 150 + 13 * k
        kit.wire(bm, [(22, y, 150.3), (100, y, 150.3)])
    kit.wire(bm, [(22, 140, 150.3), (100, 140, 150.3), (100, 264, 150.3), (22, 264, 150.3)], closed=True)
    kit.finish("cover.slots", bm, part, tier="fine")
    bm = bmesh.new()
    kh.bolts(bm, [(x, y, 150) for x in (14, 108) for y in (40, 280)], "z", 4, 2.5)
    kh.bolts(bm, [(x1, y, 76) for y in (44, 276)], "x", 4, 2.5)
    kit.finish("cover.screws", bm, part)


def keypad(root) -> None:
    """The operator's panel on the cover: its display, its six keys and its dial."""
    part = kit.empty("keypad", root)
    bm = bmesh.new()
    kit.rbox(bm, (18, 44, 150), (104, 128, 156), 6, 3)
    kit.rbox(bm, (26, 96, 156), (96, 122, 157.5), 2, 2)
    for i in range(3):
        for j in range(2):
            kit.rbox(bm, (28 + 16 * i, 52 + 18 * j, 156), (40 + 16 * i, 64 + 18 * j, 158.5), 2, 2)
    kit.lathe(bm, (86, 67, 156), "z", [(0, 11), (2, 12), (9, 10), (10, 0)], 20)
    kit.finish("keypad.panel", bm, part)


def terminals(root) -> None:
    """The power terminals along the board's near edge: a block of seven ways, a screw in each,
    the barriers between them, and the earth stud beside it."""
    part = kit.empty("terminals", root)
    bm = bmesh.new()
    kit.box(bm, (232, 60, 64), (246, 200, 82))
    for k in range(8):
        kit.box(bm, (230, 60 + 20 * k - 1, 82), (246, 60 + 20 * k + 1, 92))
    for k in range(7):
        kit.cyl(bm, (239, 70 + 20 * k, 82), (239, 70 + 20 * k, 86), 5, 8)
    kit.cyl(bm, (238, 224, 64), (238, 224, 76), 4, 6)
    kit.finish("terminals.block", bm, part)


def gland(bm: bmesh.types.BMesh, at: tuple, axis: str, r: float) -> None:
    """A cable gland through a wall: its hexagon nut on the wall and its dome round the cable."""
    d = {"x": (1, 0, 0), "y": (0, 1, 0), "-x": (-1, 0, 0)}[axis]
    step = lambda k: tuple(a + k * v for a, v in zip(at, d, strict=False))  # noqa: E731
    kit.cyl(bm, at, step(6), r + 3.5, 6)
    kit.cyl(bm, step(6), step(15), r, 16)
    kit.cyl(bm, step(15), step(20), r - 2.5, 16, r1=r - 4)


def glands(root) -> None:
    """The cables' ways in: two glands on the near side for the motor's cable and its screen, one
    on the front for the mains."""
    part = kit.empty("glands", root)
    bm = bmesh.new()
    for y in (100, 136):
        gland(bm, (246, y, 76), "x", 8.5)
    gland(bm, (44, SINK[3], 78), "y", 8.5)
    kit.finish("glands.body", bm, part)


def mounting(root) -> None:
    """What the drive is fixed by: a flange at each end of the sink, a slot at each end of it."""
    part = kit.empty("mounting", root)
    bm = bmesh.new()
    for y in (SINK[1] - 4, SINK[3] - 22):
        kit.box(bm, (-18, y, 0), (268, y + 26, 5))
    slots = [
        lambda b, x=x, y=y: kit.rbox(b, (x - 5, y + 7, -3), (x + 5, y + 19, 8), 4.5, 3)
        for x in (-8, 258)
        for y in (SINK[1] - 4, SINK[3] - 22)
    ]
    kh.carve("mounting.flanges", bm, part, slots)


def quarter(grow: float = 0.0):
    """The near top quarter of the motor's middle, as a cutter's builder."""
    return lambda b: kit.box(b, (MX, 140 - grow, MZ), (MX + 90, 200 + grow, MZ + 90))


def motor_frame(part) -> None:
    """The frame's barrel, cut open on the near top quarter, and its fins: whole where the frame
    is, short of the cut and of the terminal box where those are."""
    back, front, r = FRAME
    bm = bmesh.new()
    kit.lathe(bm, (MX, back, MZ), "y", [(0, r - 5), (0, r), (front - back, r), (front - back, r - 5), (0, r - 5)], 40)
    kh.carve("motor.frame", bm, part, [quarter()])
    bm = bmesh.new()
    for k in range(28):
        deg = 360 * k / 28 + 6
        cut, boxed = -6 < deg < 96, 62 < deg < 118
        if cut and boxed:
            continue
        lo, hi = (136 if boxed else back + 4), (136 if cut else front - 4)
        fin = kh.added(bm, lambda lo=lo, hi=hi: kit.box(bm, (MX + r - 1, lo, MZ - 1.6), (MX + r + 9, hi, MZ + 1.6)))
        kh.turned(bm, fin, (MX, 0, MZ), "y", -deg)
    kit.finish("motor.fins", bm, part, tier="fine")


def motor(root) -> None:
    """The motor beside the drive: its finned frame, its two end shields, the fan's cowl at its
    rear, its shaft with the key, its terminal box on top, and its feet."""
    part = kit.empty("motor", root)
    back, front, r = FRAME
    motor_frame(part)
    bm = bmesh.new()
    kit.lathe(bm, (MX, front, MZ), "y", [(0, r + 8), (6, r + 8), (14, r - 6), (18, 26), (26, 22), (26, 0)], 40)
    kit.lathe(bm, (MX, back, MZ), "y", [(0, r + 8), (-8, r + 8), (-8, 0)], 40)
    kit.lathe(bm, (MX, back - 8, MZ), "y", [(0, r + 9), (-34, r + 9), (-42, r + 2), (-42, 0)], 40)
    kh.bolts(bm, [kh.on_ring((MX, front + 6, MZ), "y", r + 2, 45 + 90 * k) for k in range(4)], "y", 4.5, 4)
    kit.finish("motor.shields", bm, part)
    bm = bmesh.new()
    kit.cyl(bm, (MX, front + 26, MZ), (MX, front + 74, MZ), 12, 20)
    kit.rbox(bm, (MX - 4, front + 34, MZ + 10), (MX + 4, front + 68, MZ + 15), 3.9, 3)
    kit.finish("motor.shaft", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (MX - 34, 74, MZ + r - 2), (MX + 34, 134, MZ + r + 30), 5, 2)
    kit.rbox(bm, (MX - 36, 72, MZ + r + 30), (MX + 36, 136, MZ + r + 36), 5, 2)
    kh.bolts(bm, [(MX + dx, 104 + dy, MZ + r + 36) for dx in (-29, 29) for dy in (-25, 25)], "z", 3.5, 2.5)
    gland(bm, (MX - 34, 104, MZ + r + 14), "-x", 8.5)
    kit.finish("motor.terminal_box", bm, part)
    bm = bmesh.new()
    for y in (back + 14, front - 34):
        kit.box(bm, (MX - 62, y, 0), (MX + 62, y + 20, 9))
        for side in (-1, 1):
            kit.box(bm, (MX + side * 34 - 5, y + 4, 9), (MX + side * 34 + 5, y + 16, MZ - 34))
        kh.bolts(bm, [(MX + side * 52, y + 10, 9) for side in (-1, 1)], "z", 5, 4)
    kit.finish("motor.feet", bm, part)
    bm = bmesh.new()
    for r_ in (20, 34, 48):
        kit.wire(bm, kh.ring((MX, back - 50.4, MZ), "y", r_, 32), closed=True)
    plate = [kh.on_ring((MX, y, MZ), "y", r + 9.6, deg) for y, deg in ((84, 20), (128, 20), (128, -8), (84, -8))]
    kit.wire(bm, plate, closed=True)
    kit.finish("motor.marks", bm, part, tier="fine")


def motor_core(root) -> None:
    """Inside the frame, seen through the cut: the stator and its coils cut with the frame, the
    rotor whole on its shaft."""
    part = kit.empty("motor_core", root)
    back, front, r = FRAME
    c = (MX, 96.0, MZ)
    bm = bmesh.new()
    kh.stator(bm, c, "y", (36, r - 5, 27), 92, 24)
    kh.carve("motor_core.stator", bm, part, [quarter(1)], tier="fine")
    bm = bmesh.new()
    kh.coils(bm, c, "y", (29, 35), 92, 24)
    kh.carve("motor_core.coils", bm, part, [quarter(9)], tier="fine")
    bm = bmesh.new()
    kit.lathe(bm, (MX, 94, MZ), "y", [(0, 12), (0, 25.5), (96, 25.5), (96, 12), (0, 12)], 32)
    kit.cyl(bm, (MX, back, MZ), (MX, front + 26, MZ), 12, 20)
    kit.finish("motor_core.rotor", bm, part)
    bm = bmesh.new()
    for k in range(16):
        t = 2 * pi * k / 16
        a = (MX + 25.9 * cos(t), 94, MZ + 25.9 * sin(t))
        b = (MX + 25.9 * cos(t + 0.25), 190, MZ + 25.9 * sin(t + 0.25))
        kit.wire(bm, [a, b])
    kit.finish("motor_core.bars", bm, part, tier="fine")


def cables(root) -> None:
    """The motor's cable from the drive's gland to the terminal box, the mains' cable away from
    its gland, and the cores from the glands to the terminal block."""
    part = kit.empty("cables", root)
    bm = bmesh.new()
    kit.tube(
        bm,
        [(266, 100, 76), (290, 100, 76), (290, 104, 100), (290, 104, MZ + 64), (MX - 54, 104, MZ + 64)],
        5.5,
        8,
        bend=16,
    )
    kit.tube(
        bm,
        [(44, SINK[3] + 20, 78), (44, SINK[3] + 44, 78), (44, SINK[3] + 60, 40), (44, SINK[3] + 60, 4)],
        5.5,
        8,
        bend=18,
    )
    kit.finish("cables.sheathed", bm, part)
    bm = bmesh.new()
    for k in range(3):
        y = 90 + 20 * k
        kit.tube(bm, [(246, 100, 76), (252, 100, 76 + 4 * k), (252, y, 96), (239, y, 96), (239, y, 86)], 1.8, 5, bend=5)
    kit.finish("cables.cores", bm, part)


def build(root) -> None:
    for make in (heatsink, fans, fan_guards, cover, keypad, terminals, glands, mounting, motor, motor_core, cables):
        make(root)


kh.run(build, "PLAIN_DRIVE", PARTS, POINTS, (420.0, 320.0, 260.0), Path(__file__).name)
