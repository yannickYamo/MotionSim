"""The air conditioner's outdoor unit, modelled at the detail a service manual draws: a generic
unit, no maker's shape. In millimetres, x across the front, y from the back to the front, z up.

    blender -b --factory-startup -P tools/model3d/outdoor_unit.py -- \
        --out web/src/model/assets/outdoor-unit.glb --points web/src/model/assets/outdoor-unit.ts

`--preview <png>` also renders a clay picture from the page's isometric view.
"""

from __future__ import annotations

import argparse
import sys
from math import cos, pi, radians, sin, sqrt
from pathlib import Path

import bmesh
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
import kit

W, D, H = 880.0, 340.0, 640.0
BASE = 30.0  # the feet under the cabinet
WALL = 612.0  # the partition between the fan's side and the compressor's
FAN = (330.0, 335.0)  # the fan's axis, in x and z
COMP = (765.0, 215.0)  # the compressor's axis, in x and y
ACC = (672.0, 150.0)  # the accumulator's
BOARD = (650.0, 60.0, 482.0)  # the inverter board's near corner in its box
PARTS = [
    *("cabinet", "fan_guard", "fan", "fan_motor", "coil", "compressor", "compressor_motor", "accumulator"),
    *("reversing_valve", "piping", "service_valves", "ebox", "heatsink", "reactor", "cables"),
]
POINTS = {
    "board_anchor": BOARD,
    "compressor_terminal": (795.0, 228.0, 356.0),
    "mains_terminal": (852.0, 145.0, 286.0),
    "fan_terminal": (392.0, 200.0, 341.0),
}


def open_ends(bm: bmesh.types.BMesh, up: bool = True, down: bool = True) -> None:
    """A box's top and bottom taken off: its walls alone, to be given a sheet's thickness."""
    bm.normal_update()
    gone = [f for f in bm.faces if (up and f.normal.z > 0.9) or (down and f.normal.z < -0.9)]
    bmesh.ops.delete(bm, geom=gone, context="FACES")


def turned(bm: bmesh.types.BMesh, verts: list, cent: tuple, axis: str, deg: float) -> None:
    bmesh.ops.rotate(bm, verts=verts, cent=cent, matrix=Matrix.Rotation(radians(deg), 3, axis.upper()))


def slats(bm: bmesh.types.BMesh, lo: tuple, hi: tuple, zs: list[float], axis: str, deg: float) -> None:
    """Louvre slats between two corners (their z taken from `zs`), each tilted about its length."""
    for z in zs:
        a, b = (lo[0], lo[1], z), (hi[0], hi[1], z + (hi[2] - lo[2]))
        turned(bm, kit.box(bm, a, b), tuple((p + q) / 2 for p, q in zip(a, b, strict=False)), axis, deg)


def body(part) -> None:
    """The cabinet's four walls, their corners rolled: the fan's opening, the coil's intakes at the
    back and the far side, the valves' notch, and the cut-away over the compressor's side."""
    bm = bmesh.new()
    kit.rbox(bm, (0, 0, BASE), (W, D, 626), 22)
    open_ends(bm)
    ob = kit.finish("cabinet.body", bm, part)
    kit.thicken(ob, 3)
    cutters = [
        kit.solid(lambda b: kit.cyl(b, (FAN[0], 300, FAN[1]), (FAN[0], 360, FAN[1]), 240, 64)),
        kit.solid(lambda b: kit.box(b, (WALL + 6, 200, 70), (900, 360, 660))),
        kit.solid(lambda b: kit.box(b, (WALL + 6, 60, 440), (900, 360, 660))),
        kit.solid(lambda b: kit.box(b, (60, -10, 80), (590, 10, 600))),
        kit.solid(lambda b: kit.box(b, (-10, 60, 80), (10, 300, 600))),
        kit.solid(lambda b: kit.box(b, (870, 52, 88), (890, 163, 202))),
    ]
    for c in cutters:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*cutters)


def lid(part) -> None:
    """The top panel, a cap with a rolled edge, cut away over the electrical box and over the
    coil's corner."""
    bm = bmesh.new()
    kit.rbox(bm, (-4, -4, 622), (W + 4, D + 4, H), 24)
    bm.normal_update()
    top = next(f for f in bm.faces if f.normal.z > 0.9)
    bmesh.ops.bevel(bm, geom=list(top.edges), offset=6, segments=3, profile=0.5, affect="EDGES")
    open_ends(bm, up=False)
    ob = kit.finish("cabinet.lid", bm, part)
    kit.thicken(ob, 3)
    cutters = [
        kit.solid(lambda b: kit.box(b, (WALL + 6, 60, 600), (900, 360, 660))),
        kit.solid(lambda b: kit.box(b, (-10, -10, 600), (300, 150, 660))),
    ]
    for c in cutters:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*cutters)


def feet(part) -> None:
    """The base pan, and the two feet under it with a bolt slot at each end."""
    bm = bmesh.new()
    kit.rbox(bm, (3, 3, BASE), (W - 3, D - 3, 46), 20)
    kit.finish("cabinet.base", bm, part)
    bm = bmesh.new()
    for x in (90, 730):
        kit.rbox(bm, (x, -22, 0), (x + 60, D + 22, BASE), 8)
    ob = kit.finish("cabinet.feet", bm, part)

    def slots(b: bmesh.types.BMesh) -> None:
        for x in (90, 730):
            for y in (-11, D + 11):
                kit.rbox(b, (x + 16, y - 6, -5), (x + 44, y + 6, BASE + 5), 5.9, 3)

    cutter = kit.solid(slots)
    kit.cut(ob, cutter)
    kit.bake(ob)
    kit.drop(cutter)


def partition(part) -> None:
    """The wall between the two sides, notched for the heatsink and holed for the fan's cable."""
    ob = kit.solid(lambda b: kit.box(b, (WALL - 1.5, 50, 46), (WALL + 1.5, D - 3, 622)), "cabinet.partition")
    ob.parent = part
    cutters = [
        kit.solid(lambda b: kit.box(b, (600, 140, 396), (620, 256, 470))),
        kit.solid(lambda b: kit.cyl(b, (600, 76, 452), (620, 76, 452), 9, 16)),
    ]
    for c in cutters:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*cutters)


def panels(part) -> None:
    """The louvres over the coil's intakes and the side vent, the side service cover with its
    screw, and the fan's bell-mouth in the front."""
    bm = bmesh.new()
    zs = [100 + 48 * k for k in range(11)]
    slats(bm, (62, 2, 0), (588, 9, 14), zs, "x", 28)
    slats(bm, (2, 62, 0), (9, 298, 14), zs, "y", -28)
    slats(bm, (877, 45, 0), (885, 170, 10), [378 + 18 * k for k in range(3)], "y", 28)
    kit.finish("cabinet.louvres", bm, part, tier="fine")
    bm = bmesh.new()
    kit.rbox(bm, (879, 28, 215), (893, 182, 360), 10, 4, "x")
    kit.cyl(bm, (893, 105, 235), (896, 105, 235), 5, 8)
    kit.finish("cabinet.service_cover", bm, part)
    bm = bmesh.new()
    mouth = [(0, 256), (-5, 252), (-5, 236), (6, 227), (20, 219), (42, 215), (72, 213)]
    kit.lathe(bm, (FAN[0], D, FAN[1]), (0, -1, 0), mouth, 72)
    kit.finish("cabinet.bell_mouth", bm, part, sheet=1)


def cabinet(root) -> None:
    part = kit.empty("cabinet", root)
    body(part)
    lid(part)
    feet(part)
    partition(part)
    panels(part)


def dome(r: float) -> float:
    """How far the guard stands off the front at radius `r`: domed, as a wire guard is."""
    return D + 4 + 15 * (1 - (r / 245) ** 2)


def fan_guard(root) -> None:
    """The fan's protection: concentric wire rings on radial spokes over the opening, a blank
    plate at its centre."""
    part = kit.empty("fan_guard", root)

    def ring(r: float, n: int = 72) -> list[tuple]:
        return [(FAN[0] + r * cos(2 * pi * k / n), dome(r), FAN[1] + r * sin(2 * pi * k / n)) for k in range(n)]

    bm = bmesh.new()
    for r in range(46, 240, 18):
        kit.wire(bm, ring(r), closed=True)
    kit.finish("fan_guard.rings", bm, part, tier="fine")
    bm = bmesh.new()
    kit.wire(bm, ring(240), closed=True)
    for k in range(8):
        t = pi / 8 + k * pi / 4
        at = lambda r, y, t=t: (FAN[0] + r * cos(t), y, FAN[1] + r * sin(t))  # noqa: E731
        kit.wire(bm, [at(r, dome(r)) for r in range(30, 241, 30)] + [at(248, D + 5)])
    kit.finish("fan_guard.spokes", bm, part)
    bm = bmesh.new()
    kit.lathe(bm, (FAN[0], dome(0) + 1, FAN[1]), "y", [(0, 0), (0, 24), (-3, 30)], 32)
    kit.finish("fan_guard.plate", bm, part, sheet=1)


def blade(turn: float) -> list[list[tuple]]:
    """One blade as rows of points from the hub to the tip: its chord growing and its pitch
    easing outward, swept forward, its tip rounded."""
    rows = []
    for i in range(10):
        u = i / 9
        r = 44 + 152 * u
        chord = (56 + 120 * u**0.8) * (sqrt(1 - 0.8 * ((u - 0.8) / 0.2) ** 2) if u > 0.8 else 1)
        pitch = radians(34 - 14 * u)
        row = []
        for j in range(7):
            v = j / 6 - 0.5
            t = turn + 0.55 * u + v * chord * cos(pitch) / r
            row.append((FAN[0] + r * cos(t), 282 + v * chord * sin(pitch), FAN[1] + r * sin(t)))
        rows.append(row)
    return rows


def fan(root) -> None:
    """The axial fan: its hub and three pitched blades."""
    part = kit.empty("fan", root)
    bm = bmesh.new()
    kit.lathe(bm, (FAN[0], 258, FAN[1]), "y", [(0, 0), (0, 40), (4, 44), (40, 44), (48, 38), (52, 24), (53, 0)])
    kit.finish("fan.hub", bm, part)
    bm = bmesh.new()
    for k in range(3):
        kit.grid(bm, blade(k * 2 * pi / 3))
    kit.finish("fan.blades", bm, part, sheet=1)


def fan_motor(root) -> None:
    """The fan's motor with its shaft, on its bracket: two uprights from the base to the top, two
    cross plates and the motor's ears."""
    part = kit.empty("fan_motor", root)
    bm = bmesh.new()
    shape = [(0, 0), (0, 40), (5, 52), (72, 52), (80, 46), (84, 26), (88, 14), (96, 14), (96, 7), (110, 7), (110, 0)]
    kit.lathe(bm, (FAN[0], 150, FAN[1]), "y", shape)
    kit.finish("fan_motor.body", bm, part)
    bm = bmesh.new()
    for x in (262, 386):
        kit.box(bm, (x, 176, 46), (x + 12, 224, 622))
    for z in (272, 392):
        kit.box(bm, (262, 180, z), (398, 220, z + 6))
    for x in (272, 380):
        kit.box(bm, (x, 188, 325), (x + 8, 212, 345))
    kit.finish("fan_motor.bracket", bm, part)


def fins(part) -> None:
    """The fin pack, an L along the back and round the far side: fewer, thicker fins than a real
    coil's, so their pitch reads."""
    bm = bmesh.new()
    quad = lambda a, b: bm.faces.new([bm.verts.new(p) for p in ((*a, 62), (*b, 62), (*b, 602), (*a, 602))])  # noqa: E731
    for k in range(41):
        quad((80 + 14 * k, 14), (80 + 14 * k, 44))
    for k in range(1, 17):
        quad((14, 80 + 14 * k), (44, 80 + 14 * k))
    for deg in range(15, 90, 15):
        s, c = sin(radians(deg)), cos(radians(deg))
        quad((80 - 66 * s, 80 - 66 * c), (80 - 36 * s, 80 - 36 * c))
    kit.finish("coil.fins", bm, part, tier="fine", sheet=1)


def coil(root) -> None:
    """The condenser coil: the fin pack, its two rows of tubes, the end plates, the return bends
    on the end in the compressor's side, and the header that feeds them."""
    part = kit.empty("coil", root)
    fins(part)
    bm = bmesh.new()
    rows = [(8, 78.0), (22, 99.5)]
    for off, z0 in rows:
        for k in range(12):
            z = z0 + 43 * k
            run = [(640, 14 + off, z), (14 + off, 14 + off, z), (14 + off, 300, z)]
            kit.tube(bm, run, 4.5, 6, bend=66 - off)
    kit.box(bm, (640, 8, 58), (642.5, 50, 606))
    kit.box(bm, (8, 300, 58), (50, 302.5, 606))
    kit.finish("coil.tubes", bm, part)
    bm = bmesh.new()
    for k in range(12):
        a, b = Vector((642.5, 22, 78 + 43 * k)), Vector((642.5, 36, 99.5 + 43 * k))
        mid, half = (a + b) / 2, (a - b) / 2
        arc = [mid + half * cos(pi * i / 8) + Vector((half.length * sin(pi * i / 8), 0, 0)) for i in range(9)]
        kit.tube(bm, [tuple(p) for p in arc], 4.5, 6)
    kit.finish("coil.return_bends", bm, part)
    bm = bmesh.new()
    kit.tube(bm, [(660, 62, 70), (660, 62, 590)], 7, 8)
    for z in range(100, 561, 92):
        kit.tube(bm, [(660, 62, z), (650, 40, z), (643, 29, z)], 3, 6, bend=8)
    kit.finish("coil.header", bm, part)


def window(grow: float = 0.0):
    """The quarter cut out of the compressor towards the viewer, to show its motor."""
    lo, hi = (COMP[0], COMP[1], 150 - grow), (COMP[0] + 90, COMP[1] + 90, 292 + grow)
    return kit.solid(lambda b: kit.box(b, lo, hi))


def compressor(root) -> None:
    """The rotary compressor: its shell with the two weld seams, cut open on the viewer's quarter,
    the pump under the motor, the terminal cover on its top, and its three rubber feet."""
    part = kit.empty("compressor", root)
    bm = bmesh.new()
    shell = [(0, 0), (0, 34), (5, 52), (16, 60), (28, 62), (60, 62), (60, 63.2), (214, 63.2), (214, 62)]
    shell += [(246, 62), (260, 57), (270, 47), (277, 30), (280, 0)]
    kit.lathe(bm, (*COMP, 58), "z", shell, 40)
    ob = kit.finish("compressor.shell", bm, part)
    kit.thicken(ob, 4)
    cutter = window()
    kit.cut(ob, cutter)
    kit.bake(ob)
    kit.drop(cutter)
    bm = bmesh.new()
    kit.lathe(bm, (*COMP, 84), "z", [(0, 0), (0, 54), (50, 54), (50, 20), (60, 20), (60, 0)])
    kit.finish("compressor.pump", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (777, 210, 318), (813, 246, 350), 8)
    kit.cyl(bm, (795, 228, 350), (795, 228, 356), 7, 12)
    kit.finish("compressor.terminal_cover", bm, part)
    bm = bmesh.new()
    for deg in (90, 210, 330):
        x, y = COMP[0] + 82 * cos(radians(deg)), COMP[1] + 82 * sin(radians(deg))
        kit.cyl(bm, (x, y, 46), (x, y, 64), 13, 16)
        kit.cyl(bm, (x, y, 64), (x, y, 72), 6, 6)
        lug = kit.box(bm, (COMP[0] + 50, COMP[1] - 11, 60), (COMP[0] + 95, COMP[1] + 11, 64))
        turned(bm, lug, (*COMP, 62), "z", deg)
    kit.finish("compressor.feet", bm, part)


def compressor_motor(root) -> None:
    """The compressor's motor, seen through the cut: the stator and its end windings cut with the
    shell, the whole rotor on its shaft inside them."""
    part = kit.empty("compressor_motor", root)
    bm = bmesh.new()
    kit.lathe(bm, (*COMP, 172), "z", [(0, 40), (0, 57), (86, 57), (86, 40), (0, 40)], 40)
    for z in (164, 266):
        loop = [(8 * sin(2 * pi * k / 8), 48.5 + 8 * cos(2 * pi * k / 8)) for k in range(9)]
        kit.lathe(bm, (*COMP, z), "z", loop, 40)
    ob = kit.finish("compressor_motor.stator", bm, part)
    cutter = window(4)
    kit.cut(ob, cutter)
    kit.bake(ob)
    kit.drop(cutter)
    bm = bmesh.new()
    kit.lathe(bm, (*COMP, 176), "z", [(0, 0), (0, 30), (4, 36), (74, 36), (78, 30), (78, 0)])
    kit.cyl(bm, (*COMP, 134), (*COMP, 300), 9, 16)
    kit.finish("compressor_motor.rotor", bm, part)


def accumulator(root) -> None:
    part = kit.empty("accumulator", root)
    bm = bmesh.new()
    can = [(0, 0), (0, 8), (4, 20), (12, 28), (22, 30), (160, 30), (170, 28), (178, 20), (182, 8), (182, 0)]
    kit.lathe(bm, (*ACC, 118), "z", can, 24)
    kit.lathe(bm, (*ACC, 118), "z", [(84, 30.4), (84, 32), (98, 32), (98, 30.4)], 24)
    kit.box(bm, (ACC[0] + 28, ACC[1] + 4, 204), (COMP[0] - 50, ACC[1] + 16, 214))
    kit.finish("accumulator.can", bm, part)


def reversing_valve(root) -> None:
    """The four-way valve: its body across the pipes and the pilot's coil on it."""
    part = kit.empty("reversing_valve", root)
    bm = bmesh.new()
    kit.lathe(bm, (622, 100, 400), "x", [(0, 0), (0, 11), (6, 15), (94, 15), (100, 11), (100, 0)], 20)
    kit.rbox(bm, (656, 113, 406), (690, 137, 430), 4, 3, "x")
    kit.finish("reversing_valve.body", bm, part)


def piping(root) -> None:
    """The copper runs: the discharge to the valve, the valve to the coil, to the accumulator and to
    the gas service valve, the suction into the shell, and the liquid line through its expansion
    valve."""
    part = kit.empty("piping", root)
    cx, cy = COMP
    runs = [
        (6, [(cx, cy, 336), (cx, cy, 430), (cx, 100, 430), (672, 100, 430), (672, 100, 412)]),
        (7, [(672, 100, 388), (672, 100, 345), (*ACC, 345), (*ACC, 298)]),
        (7, [(647, 100, 388), (647, 100, 370), (660, 62, 370)]),
        (8, [(697, 100, 388), (697, 100, 372), (852, 100, 372), (852, 100, 142), (852, 80, 120), (862, 80, 120)]),
        (7, [(*ACC, 120), (*ACC, 96), (690, 196, 96), (706, 207, 96)]),
        (5, [(862, 130, 170), (838, 130, 170), (838, 130, 62), (690, 130, 62), (690, 70, 62), (690, 70, 102)]),
        (5, [(690, 70, 138), (690, 70, 165), (655, 40, 165), (643, 29, 165)]),
    ]
    bm = bmesh.new()
    for r, run in runs:
        kit.tube(bm, run, r, 8, bend=16)
    kit.cyl(bm, (690, 70, 100), (690, 70, 140), 10, 12)
    kit.box(bm, (680, 80, 112), (700, 96, 132))
    kit.finish("piping.runs", bm, part)


def service_valves(root) -> None:
    """The two service valves on their bracket at the side: the gas valve under, the liquid valve
    over, each with its cap, its service port and its flare connection."""
    part = kit.empty("service_valves", root)
    bm = bmesh.new()
    kit.box(bm, (856, 50, 86), (859, 165, 204))
    for y, z, r in ((80, 120, 13), (130, 170, 10)):
        kit.cyl(bm, (858, y, z), (898, y, z), r, 16)
        kit.cyl(bm, (898, y, z), (909, y, z), r + 2.5, 6)
        kit.cyl(bm, (880, y, z + r - 1), (880, y, z + r + 14), 5.5, 8)
        kit.cyl(bm, (889, y - r + 1, z), (889, y - r - 20, z), r - 2, 6)
    kit.finish("service_valves.body", bm, part)


def ebox(root) -> None:
    """The electrical box over the compressor: its tray with the lid off, the board's four
    standoffs where the inverter board sits, its arms to the partition, and the mains terminal
    block on the side behind the service cover."""
    part = kit.empty("ebox", root)
    bm = bmesh.new()
    kit.rbox(bm, (BOARD[0] - 14, BOARD[1] - 14, 466), (BOARD[0] + 222, BOARD[1] + 216, 498), 6)
    open_ends(bm, down=False)
    ob = kit.finish("ebox.tray", bm, part)
    kit.thicken(ob, 2)
    kit.bake(ob)
    bm = bmesh.new()
    for dx in (6, 194):
        for dy in (6, 194):
            kit.cyl(bm, (BOARD[0] + dx, BOARD[1] + dy, 468), (BOARD[0] + dx, BOARD[1] + dy, BOARD[2]), 4, 8)
    for y in (60, 250):
        kit.box(bm, (WALL, y, 460), (BOARD[0] - 14, y + 12, 466))
    kit.finish("ebox.standoffs", bm, part)
    bm = bmesh.new()
    kit.box(bm, (838, 112, 250), (866, 178, 286))
    for k in range(4):
        kit.cyl(bm, (838, 121 + 16 * k, 268), (834, 121 + 16 * k, 268), 5, 8)
    kit.finish("ebox.terminal_block", bm, part)


def heatsink(root) -> None:
    """The switches' fin block under the board, through the partition into the fan's air."""
    part = kit.empty("heatsink", root)
    bm = bmesh.new()
    kit.box(bm, (560, 146, 452), (716, 250, 466))
    for k in range(10):
        x = 562 + 16.6 * k
        kit.box(bm, (x, 146, 402), (x + 3, 250, 452))
    kit.finish("heatsink.block", bm, part)


def reactor(root) -> None:
    """The front end's reactor bolted to the partition: its core, its winding and its flange."""
    part = kit.empty("reactor", root)
    bm = bmesh.new()
    kit.box(bm, (616, 232, 92), (676, 298, 150))
    kit.rbox(bm, (624, 224, 98), (668, 306, 144), 10, 4, "x")
    kit.box(bm, (613.5, 220, 88), (617, 310, 92))
    kit.finish("reactor.core", bm, part)


def cables(root) -> None:
    """The harness: the board to the compressor's terminals, to the fan's motor through the
    partition, the mains terminal block to the board, and the reactor's two leads."""
    part = kit.empty("cables", root)
    runs = [
        [(816, 178, 468), (816, 178, 400), (795, 228, 372), (795, 228, 356)],
        [(700, 76, 468), (700, 76, 452), (404, 76, 452), (404, 200, 452), (404, 200, 345), (392, 200, 341)],
        [(852, 145, 286), (852, 145, 345), (838, 232, 345), (838, 232, 468)],
        [(622, 228, 140), (619, 200, 170), (619, 130, 170), (619, 130, 455), (660, 90, 455), (660, 90, 468)],
        [(622, 228, 132), (619, 194, 162), (619, 122, 162), (619, 122, 449), (668, 90, 449), (668, 90, 468)],
    ]
    bm = bmesh.new()
    for run in runs:
        kit.tube(bm, run, 3.2, 6, bend=10)
    kit.finish("cables.harness", bm, part)


def build():
    kit.reset()
    root = kit.empty("outdoor_unit")
    for make in (cabinet, fan_guard, fan, fan_motor, coil, compressor, compressor_motor, accumulator):
        make(root)
    for make in (reversing_valve, piping, service_valves, ebox, heatsink, reactor, cables):
        make(root)
    for name, at in POINTS.items():
        kit.empty(name, root, at)
    return root


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--points")
    ap.add_argument("--preview")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    root = build()
    checked = kit.validate(root, PARTS, list(POINTS))
    size = kit.export(root, Path(args.out).resolve())
    if args.points:
        kit.write_points(Path(args.points), "OUTDOOR_UNIT", Path(__file__).name, kit.points_of(root, list(POINTS)))
    if args.preview:
        kit.preview(Path(args.preview).resolve(), (W, D, H))
    kit.report(status="exported", file=args.out, bytes=size, **checked)


main()
