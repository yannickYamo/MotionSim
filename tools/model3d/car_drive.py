"""The electric car's drive: the drive unit on the rear axle (the motor, the reduction and the
differential in one housing, the half-shafts through it), the inverter's tray ahead of it with its
lid off, the pack under the floor and the cables between them. The motor and the reduction are cut
open on the viewer's quarter. Built into the car's model by car.py; in the car's millimetres.
"""

from __future__ import annotations

from math import pi

import kit
import kit_move as km
from kit_move import CUT

AXLE = (800.0, 340.0)  # the rear axle, in x and z
M = km.Frame((AXLE[0], 0, AXLE[1]), "y")
TRAY = ((990.0, 620.0, 240.0), (1430.0, 1000.0, 400.0))  # the inverter's tray, corner to corner
PACK = ((1500.0, 200.0, 150.0), (3450.0, 1650.0, 262.0))
NEAR, FAR = 1660.0, 190.0  # the wheels' middles, across the car
PARTS = ["motor_stator", "motor_rotor", "drive_housing", "reduction", "shafts", "inverter_tray", "pack", "cables"]
PARTS += ["subframe"]
POINTS = {
    "board_anchor": (1010.0, 640.0, 250.0),
    "motor_terminal": (890.0, 830.0, 380.0),
    "pack_terminal": (1560.0, 810.0, 330.0),
}


# The motor's jacket in section and the reduction's case, as (place along the axle, radius).
JACKET = [(704, 138), (704, 152), (1000, 152), (1016, 136), (1016, 52), (1004, 52), (1004, 130), (992, 138)]
CASE = [(704, 152), (704, 186), (690, 192), (560, 192), (528, 160), (520, 60), (534, 60), (540, 150)]
CASE += [(566, 178), (690, 178), (690, 152)]


def housing(root) -> None:
    """The drive unit's housing: the motor's ribbed jacket and its end bell, the reduction's case
    bolted to it, cut with what is inside them; and the terminal box the phase bars come into."""
    part = kit.empty("drive_housing", root)

    def shell(bm) -> None:
        km.sweep(bm, M, [*JACKET, JACKET[0]], 48, CUT)
        km.sweep(bm, M, [*CASE, CASE[0]], 48, CUT)
        km.bolts(bm, M, 704, (170, 12, pi / 12), (22, 12), CUT)

    km.mesh("drive_housing.shell", part, shell)

    def section(bm) -> None:
        km.hatch(bm, M, JACKET, CUT, 9)
        km.hatch(bm, M, CASE, CUT, -9)

    km.mesh("drive_housing.section", part, section, tier="fine")

    def ribs(bm) -> None:
        for y in range(740, 990, 36):
            km.ring(bm, M, (y, y + 10), (152, 160), 48, (pi / 2, 1.3 * pi))

    km.mesh("drive_housing.ribs", part, ribs, tier="fine")

    def box(bm) -> None:
        kit.rbox(bm, (896, 770, 352), (962, 890, 404), 8, 2, "y")
        for y in (795, 830, 865):
            kit.box(bm, (952, y - 9, 366), (TRAY[0][0] + 4, y + 9, 374))

    km.mesh("drive_housing.terminals", part, box)


def motor(root) -> None:
    """The traction motor: its stator's iron and its windings' ends cut with the jacket, its rotor
    whole with its eight magnets."""
    part = kit.empty("motor_stator", root)
    km.mesh("motor_stator.iron", part, lambda bm: km.stator(bm, M, (740, 968), (138, 94), 12, CUT))
    km.mesh("motor_stator.coils", part, lambda bm: km.coils(bm, M, (720, 988), (138, 94), 12, CUT))
    yoke = km.box_profile((740, 968), (124.8, 138))
    km.mesh("motor_stator.section", part, lambda bm: km.hatch(bm, M, yoke, CUT, -6), tier="fine")
    part = kit.empty("motor_rotor", root)

    def rotor(bm) -> None:
        km.sweep(bm, M, [(740, 40), (740, 86), (968, 86), (968, 40), (740, 40)], 40)
        km.magnets(bm, M, (744, 964), (86, 91.5), 8)
        km.sweep(bm, M, [(540, 30), (540, 40), (1010, 40), (1010, 30), (540, 30)], 24)

    km.mesh("motor_rotor.body", part, rotor)


def reduction(root) -> None:
    """The reduction beside the motor, on the axle's own line: the toothed ring cut with the case,
    the sun on the rotor's shaft, four planets on their carrier, and the differential's cage."""
    part = kit.empty("reduction", root)
    km.mesh("reduction.ring", part, lambda bm: km.gear(bm, M, (610, 686), (166, 156, 48), 178, CUT), tier="fine")

    def planets(bm) -> None:
        km.gear(bm, M, (614, 682), (56, 66, 20), 40)
        for k in range(4):
            c = M.p(0, 110, pi / 4 + k * pi / 2)
            f = km.Frame((c.x, 0, c.z), "y")
            km.gear(bm, f, (616, 680), (36, 45, 14), 14)
            kit.cyl(bm, (c.x, 596, c.z), (c.x, 684, c.z), 14, 12)

    km.mesh("reduction.planets", part, planets, tier="fine")

    def cage(bm) -> None:
        km.ring(bm, M, (596, 608), (40, 150), 40)
        km.sweep(bm, M, [(540, 30), (540, 78), (556, 104), (582, 112), (596, 100), (596, 30), (540, 30)], 32)

    km.mesh("reduction.carrier", part, cage)


def boot(bm, y0: float, y1: float, wide: float) -> None:
    """A joint's rubber boot: its folds from the wide end at `y0` to the shaft at `y1`."""
    folds = []
    for k in range(9):
        r = wide - (wide - 30) * k / 8
        folds.append((y0 + (y1 - y0) * k / 8, r if k % 2 else r - 9))
    km.sweep(bm, M, [(y0, 0), *folds, (y1, 0)], 20)


def shafts(root) -> None:
    """The two half-shafts from the differential out to the wheels, a boot over each joint."""
    part = kit.empty("shafts", root)

    def make(bm) -> None:
        kit.cyl(bm, (AXLE[0], 1010, AXLE[1]), (AXLE[0], NEAR - 60, AXLE[1]), 22, 16)
        kit.cyl(bm, (AXLE[0], FAR + 60, AXLE[1]), (AXLE[0], 520, AXLE[1]), 22, 16)
        boot(bm, 1016, 1110, 62)
        boot(bm, NEAR - 66, NEAR - 160, 58)
        boot(bm, 520, 430, 62)
        boot(bm, FAR + 66, FAR + 160, 58)

    km.mesh("shafts.half", part, make)


def tray(root) -> None:
    """The inverter's tray ahead of the motor, its lid off: its walls, the lid's six bosses, the
    two high-voltage sockets towards the pack and the coolant's two pipes."""
    part = kit.empty("inverter_tray", root)
    lo, hi = TRAY
    ob = km.mesh("inverter_tray.walls", part, lambda bm: kit.rbox(bm, lo, hi, 22, 3, "z"))
    cutter = kit.solid(
        lambda b: kit.rbox(b, (lo[0] + 8, lo[1] + 8, lo[2] + 8), (hi[0] - 8, hi[1] - 8, hi[2] + 40), 16, 3)
    )
    km.cut_all(ob, [cutter])

    def fittings(bm) -> None:
        for x in (lo[0] + 16, (lo[0] + hi[0]) / 2, hi[0] - 16):
            for y in (lo[1] - 4, hi[1] + 4):
                kit.cyl(bm, (x, y, hi[2] - 26), (x, y, hi[2]), 9, 8)
        for y in (760, 860):
            kit.cyl(bm, (hi[0], y, 330), (hi[0] + 26, y, 330), 24, 16)
        for x in (1080, 1160):
            kit.tube(
                bm, [(x, hi[1], 300), (x, hi[1] + 60, 300), (x, hi[1] + 90, 262), (x - 200, hi[1] + 90, 240)], 11, 8, 24
            )

    km.mesh("inverter_tray.fittings", part, fittings)


def pack(root) -> None:
    """The pack under the floor: its tray with the flange it is bolted through, its lid pressed
    over twelve modules, and the junction box at its rear where the cables leave."""
    part = kit.empty("pack", root)
    lo, hi = PACK

    def case(bm) -> None:
        kit.rbox(bm, lo, hi, 60, 3, "z")
        kit.rbox(bm, (lo[0] - 24, lo[1] - 24, 196), (hi[0] + 24, hi[1] + 24, 208), 70, 3, "z")
        kit.rbox(bm, (lo[0], 700, hi[2]), (lo[0] + 150, 920, 340), 14, 2, "z")

    km.mesh("pack.case", part, case)

    def modules(bm) -> None:
        for k in range(6):
            x = 1680 + k * 292
            for y0, y1 in ((250, 900), (950, 1600)):
                kit.rbox(bm, (x, y0, hi[2] - 2), (x + 262, y1, hi[2] + 9), 18, 2, "z")

    km.mesh("pack.modules", part, modules)

    def marks(bm) -> None:
        for k in range(6):
            x = 1680 + k * 292
            for y0, y1 in ((250, 900), (950, 1600)):
                for dx in (66, 131, 196):
                    kit.wire(bm, [(x + dx, y0 + 30, hi[2] + 9.6), (x + dx, y1 - 30, hi[2] + 9.6)])
        for k in range(16):
            x = lo[0] + 60 + k * 122
            for y in (lo[1] - 12, hi[1] + 12):
                kit.wire(
                    bm, [(x + 8 * c, y + 8 * s, 208.6) for c, s in ((1, 0), (0, 1), (-1, 0), (0, -1))], closed=True
                )

    km.mesh("pack.marks", part, marks, tier="fine")


def cables(root) -> None:
    """The two high-voltage cables from the pack's junction box to the inverter's sockets."""
    part = kit.empty("cables", root)

    def make(bm) -> None:
        for y in (760, 860):
            kit.tube(bm, [(TRAY[1][0] + 26, y, 330), (PACK[0][0] + 4, y, 330)], 15, 10)
            kit.cyl(bm, (PACK[0][0] - 10, y, 330), (PACK[0][0] + 2, y, 330), 21, 6)

    km.mesh("cables.high_voltage", part, make)


def subframe(root) -> None:
    """The rear subframe the drive unit hangs in: two rails along the car, the cross member
    behind the motor, and the unit's three mounts."""
    part = kit.empty("subframe", root)

    def make(bm) -> None:
        for y in (400, 1450):
            kit.rbox(bm, (420, y - 30, 196), (1470, y + 30, 250), 10, 2, "x")
        kit.rbox(bm, (470, 400, 200), (530, 1450, 262), 10, 2, "y")
        kit.rbox(bm, (1396, 400, 196), (1452, 1450, 240), 10, 2, "y")
        for at, deg in (((560, 620, 262), 0), ((560, 900, 262), 0)):
            kit.cyl(bm, at, (at[0] + 60 + deg, at[1], 330), 26, 12)
        for y in (640, 980):
            kit.box(bm, (1040, y - 20, 240), (1380, y + 20, 250))

    km.mesh("subframe.rails", part, make)


def build(root) -> None:
    for make in (housing, motor, reduction, shafts, tray, pack, cables, subframe):
        make(root)
