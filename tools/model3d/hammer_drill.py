"""The cordless hammer drill, modelled at the detail a service manual draws: a generic tool, no
maker's shape. Its spindle lies along y, the chuck away from the viewer and the motor's rear cap
towards them. The viewer's quarter is cut away from the rear cap's seat to the gear case, so the
motor, its fan, the two planetary stages and the hammer's cams are seen in section, the rotor and
the gears whole. The rear cap is cut on its half, the drive's two ring boards behind it. In
millimetres, z up, the battery standing on the ground.

    blender -b --factory-startup -P tools/model3d/hammer_drill.py -- \
        --out web/src/model/assets/hammer-drill.glb --points web/src/model/assets/hammer-drill.ts
"""

from __future__ import annotations

import sys
from math import pi, radians
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_move as km
from kit_move import CUT, FULL, HALF

Z = 222.0  # the spindle's height
D = km.Frame((0, 0, Z), "y")
BOARD = 305.0  # the power ring's face towards the motor, along y
PARTS = [
    *("housing", "rear_cap", "gear_case", "chuck", "bit", "grip", "trigger", "battery"),
    *("motor_stator", "motor_rotor", "gearbox", "hammer", "heatsink"),
]


# The housing's section and the gear case's, as (place along the spindle, radius).
BARREL = [(322, 35), (320, 38), (236, 38), (222, 36.5), (208, 34), (208, 31.2), (222, 33.5), (236, 35)]
CASE = [(222, 33.4), (208, 31), (176, 31), (150, 29), (146, 22), (146, 13), (150, 13), (152, 26), (176, 28), (222, 28)]


def on(y: float, r: float, deg: float) -> tuple[float, float, float]:
    return tuple(D.p(y, r, radians(deg)))


POINTS = {
    "board_centre": (0.0, BOARD, Z),
    "motor_terminal": on(296, 27, 62),
    "battery_terminal": (0.0, 300.0, 72.0),
}


def arcs(bm, r: float, ys: list[float], lo: float, hi: float) -> None:
    """Slots round the body: an arc at each place along the spindle."""
    for y in ys:
        kit.wire(bm, [on(y, r, lo + (hi - lo) * k / 8) for k in range(9)])


def housing(root) -> None:
    """The motor's housing, two moulded halves: its seam along the top, the air slots by the fan
    and by the boards, the gear selector on its top, its screws, and the two bridges inside it
    that carry the motor's bearings."""
    part = kit.empty("housing", root)

    def body(bm) -> None:
        km.sweep(bm, D, [*BARREL, BARREL[0]], 48, CUT)
        km.ring(bm, D, (226, 231), (9, 35), 32, CUT)

    km.mesh("housing.body", part, body)

    def section(bm) -> None:
        km.hatch(bm, D, BARREL, CUT, 2.5)
        km.hatch(bm, D, km.box_profile((226, 231), (9, 35)), CUT, -2.5)

    km.mesh("housing.section", part, section, tier="fine")

    def fittings(bm) -> None:
        kit.rbox(bm, (-8, 244, Z + 36.5), (8, 276, Z + 41), 2.5, 2, "z")
        kit.rbox(bm, (-5, 262, Z + 41), (5, 270, Z + 43.5), 1.5, 2, "z")
        for y in (244, 312):
            kit.cyl(bm, on(y, 37, 322), on(y, 39.2, 322), 3.4, 10)

    km.mesh("housing.fittings", part, fittings)

    def lines(bm) -> None:
        arcs(bm, 38.3, [236, 240, 244, 248], 318, 354)
        arcs(bm, 38.3, [300, 304, 308, 312], 100, 132)
        kit.wire(bm, [on(208, 34.2, 90), on(222, 36.7, 90), on(236, 38.2, 90), on(244, 38.2, 90)])
        kit.wire(bm, [on(276, 38.2, 90), on(320, 38.2, 90)])

    km.mesh("housing.lines", part, lines, tier="fine")


def rear_cap(root) -> None:
    """The rear cap over the boards, cut on its half: a shallow dome with its air slots."""
    part = kit.empty("rear_cap", root)
    skin = [(322, 38), (328, 37), (334, 31), (338, 18), (339, 0)]
    inner = [(336.6, 0), (335.8, 17), (332, 29), (327, 34.6), (322, 35)]
    km.mesh("rear_cap.dome", part, lambda bm: km.sweep(bm, D, [*skin, *inner, skin[0]], 48, HALF))

    def slots(bm) -> None:
        for deg in range(150, 311, 20):
            kit.wire(bm, [on(334.3, 30, deg), on(336.4, 24, deg), on(338, 17, deg)])

    km.mesh("rear_cap.slots", part, slots, tier="fine")


def gear_case(root) -> None:
    """The metal gear case ahead of the motor, cut with the housing, and the mode collar round it
    with its grip flutes."""
    part = kit.empty("gear_case", root)

    def case(bm) -> None:
        km.sweep(bm, D, [*CASE, CASE[0]], 48, CUT)

    km.mesh("gear_case.body", part, case)
    km.mesh("gear_case.section", part, lambda bm: km.hatch(bm, D, CASE, CUT, -2.5), tier="fine")
    km.mesh("gear_case.collar", part, lambda bm: km.gear(bm, D, (154, 174), (32.2, 34.2, 24), 30.4, CUT))

    def marks(bm) -> None:
        arcs(bm, 31.2, [180, 204], 270, 360)

    km.mesh("gear_case.marks", part, marks, tier="fine")


def chuck(root) -> None:
    """The keyless chuck: its fluted sleeve, the nose and the three jaws on the bit."""
    part = kit.empty("chuck", root)

    def sleeve(bm) -> None:
        km.sweep(
            bm, D, [(146, 0), (146, 18), (138, 18), (136, 21), (94, 22), (90, 20), (78, 12.5), (74, 9), (74, 0)], 40
        )
        for k in range(3):
            km.block(bm, D.matrix(71, 6.4, pi / 2 + k * 2 * pi / 3), (5, 4.4, 8))

    km.mesh("chuck.sleeve", part, sleeve)

    def flutes(bm) -> None:
        for k in range(18):
            deg = 20 * k
            kit.wire(bm, [on(132, 21.4, deg), on(98, 22.2, deg)])
        for y in (136, 94, 90):
            kit.wire(bm, [on(y, 21.2 if y > 90 else 20.2, 15 * k) for k in range(24)], closed=True)

    km.mesh("chuck.flutes", part, flutes, tier="fine")


def bit(root) -> None:
    """The masonry bit: its shank, its two flutes and the carbide plate across its tip."""
    part = kit.empty("bit", root)

    def shank(bm) -> None:
        kit.cyl(bm, (0, 74, Z), (0, -22, Z), 4.2, 12)
        kit.cyl(bm, (0, -22, Z), (0, -30, Z), 4.2, 12, 1.2)
        kit.box(bm, (-5.2, -29, Z - 0.9), (5.2, -21, Z + 0.9))

    km.mesh("bit.shank", part, shank)

    def flutes(bm) -> None:
        for start in (0, pi):
            kit.wire(bm, [tuple(D.p(52 - 72 * k / 60, 4.3, start + k * 5 * 2 * pi / 60)) for k in range(61)])

    km.mesh("bit.flutes", part, flutes, tier="fine")


def grip_ring(z: float, grow: float = 0.0) -> list[tuple]:
    """The grip's section at a height: raked back as it goes down, rounder at its back."""
    u = (190 - z) / 104
    front = 226 + 14 * u + 8 * u * (1 - u)
    back = 286 + 24 * u - 14 * u * u
    mid, half = (front + back) / 2, (back - front) / 2
    return km.oval((0, mid, z), (1, 0, 0), (0, 1, 0), (19 + grow, half + grow), 24, 2.6)


def grip(root) -> None:
    """The pistol grip under the housing, its foot the battery slides onto, and the soft ribs
    down its back."""
    part = kit.empty("grip", root)
    km.mesh("grip.handle", part, lambda bm: km.loft(bm, [grip_ring(z) for z in range(196, 81, -6)]))

    def foot(bm) -> None:
        kit.rbox(bm, (-32, 216, 70), (32, 332, 88), 14, 4, "z")
        kit.cyl(bm, (0, 220, 79), (0, 214.5, 79), 5.5, 16)

    km.mesh("grip.foot", part, foot)

    def ribs(bm) -> None:
        for z in range(104, 177, 9):
            ring = grip_ring(z, 0.4)
            kit.wire(bm, ring[2:11])

    km.mesh("grip.ribs", part, ribs, tier="fine")


def trigger(root) -> None:
    """The trigger ahead of the grip, and the direction selector's pin across the housing over it."""
    part = kit.empty("trigger", root)

    def make(bm) -> None:
        kit.rbox(bm, (-7, 214, 150), (7, 232, 178), 6, 3, "x")
        kit.cyl(bm, (-23, 240, 186), (23, 240, 186), 4.5, 12)

    km.mesh("trigger.body", part, make)


def battery(root) -> None:
    """The battery pack on its rails under the foot: its case, the latch at the front, the charge
    lamps and the ribs along its sides."""
    part = kit.empty("battery", root)

    def case(bm) -> None:
        kit.rbox(bm, (-42, 208, 0), (42, 340, 62), 12, 4, "z")
        kit.rbox(bm, (-36, 212, 62), (36, 336, 70), 8, 3, "z")
        kit.rbox(bm, (-14, 204, 44), (14, 210, 66), 3, 2, "y")

    km.mesh("battery.case", part, case)

    def marks(bm) -> None:
        for z in (14, 22, 30):
            kit.wire(bm, [(42.2, 240, z), (42.2, 322, z)])
        for k in range(4):
            x = 18 - 7 * k
            kit.wire(bm, [(x, 340.2, 44), (x + 4, 340.2, 44), (x + 4, 340.2, 48), (x, 340.2, 48)], closed=True)
        kit.wire(bm, [(-30, 340.2, 12), (30, 340.2, 12), (30, 340.2, 34), (-30, 340.2, 34)], closed=True)

    km.mesh("battery.marks", part, marks, tier="fine")


def motor(root) -> None:
    """The brushless motor: its stator's iron and coils cut with the housing; its rotor whole with
    its magnets, the fan ahead of it and the shaft through both bearings."""
    part = kit.empty("motor_stator", root)
    km.mesh("motor_stator.iron", part, lambda bm: km.stator(bm, D, (250, 294), (34, 18.6), 12, CUT))
    km.mesh("motor_stator.coils", part, lambda bm: km.coils(bm, D, (246, 298), (34, 18.6), 12, CUT))
    yoke = km.box_profile((250, 294), (29.4, 34))
    km.mesh("motor_stator.section", part, lambda bm: km.hatch(bm, D, yoke, CUT, -1.6), tier="fine")
    part = kit.empty("motor_rotor", root)

    def rotor(bm) -> None:
        km.sweep(bm, D, [(250, 0), (250, 15.4), (294, 15.4), (294, 0)], 32)
        km.magnets(bm, D, (251, 293), (15.4, 17.8), 8)
        kit.cyl(bm, (0, 196, Z), (0, 303, Z), 3.6, 12)

    km.mesh("motor_rotor.body", part, rotor)

    def fan(bm) -> None:
        km.sweep(bm, D, [(236, 4), (236, 29), (237.6, 29), (237.6, 9), (245, 6), (245, 4), (236, 4)], 32)
        for k in range(11):
            km.block(bm, D.matrix(241.4, 20, k * 2 * pi / 11) @ km.Matrix.Rotation(0.5, 4, "Z"), (17, 1.4, 7.6))

    km.mesh("motor_rotor.fan", part, fan)

    def bearings(bm) -> None:
        km.bearing(bm, D, 228.5, (3.6, 9), 5, CUT)
        km.bearing(bm, D, 300.6, (3.6, 9), 5, FULL)

    km.mesh("motor_rotor.bearings", part, bearings)


def stage(bm, y0: float, y1: float, sun: float) -> None:
    """One planetary stage, whole: its sun, three planets on their pins and the carrier ahead."""
    km.gear(bm, D, (y0, y1), (sun - 1.4, sun, 10), 3.6)
    reach = (sun + 24.6) / 2
    for k in range(3):
        c = D.p(0, reach, pi / 6 + k * 2 * pi / 3)
        f = km.Frame((c.x, 0, c.z), "y")
        km.gear(bm, f, (y0, y1), (24.6 - reach - 1.4, 24.6 - reach, 14), 2.4)
        kit.cyl(bm, (c.x, y0 - 3, c.z), (c.x, y1 + 0.6, c.z), 2.4, 8)


def gearbox(root) -> None:
    """The two planetary stages in their toothed ring, the ring cut with the case."""
    part = kit.empty("gearbox", root)
    km.mesh("gearbox.ring", part, lambda bm: km.gear(bm, D, (180, 221), (26.2, 24.8, 36), 28, CUT), tier="fine")

    def stages(bm) -> None:
        stage(bm, 205, 220, 6)
        stage(bm, 184, 199, 8)

    km.mesh("gearbox.planets", part, stages, tier="fine")

    def carriers(bm) -> None:
        km.ring(bm, D, (200.5, 203.5), (3.6, 23.6), 32)
        km.ring(bm, D, (179.5, 182.5), (3.6, 23.6), 32)

    km.mesh("gearbox.carriers", part, carriers)


def hammer(root) -> None:
    """The hammer's two cam rings face to face on the spindle, the spindle and its bearing."""
    part = kit.empty("hammer", root)

    def spindle(bm) -> None:
        km.sweep(bm, D, [(140, 0), (140, 7), (156, 7), (160, 10), (180, 10), (180, 0)], 24)
        km.bearing(bm, D, 149, (7, 13), 6, CUT)

    km.mesh("hammer.spindle", part, spindle)

    def cams(bm) -> None:
        km.gear(bm, D, (158, 164), (19, 22, 16), 10)
        km.gear(bm, D, (165.5, 172), (19, 22, 16), 10)
        km.ring(bm, D, (172, 177), (10, 16), 24)

    km.mesh("hammer.cams", part, cams, tier="fine")


def heatsink(root) -> None:
    """The motor's rear bridge, the switches' heat spreader: a ribbed ring under the power board,
    on three legs to the housing, the boards' standoffs on it."""
    part = kit.empty("heatsink", root)

    def ring(bm) -> None:
        km.ring(bm, D, (298, 301.6), (9, 30), 32)
        km.ring(bm, D, (301.6, 303.6), (19, 22), 32)
        km.ring(bm, D, (301.6, 303.6), (26, 28.5), 32)
        for deg in (150, 270, 30):
            km.block(bm, D.matrix(299.8, 32.4, radians(deg)), (5.4, 9, 3.6))
        for deg in (90, 210, 330):
            kit.cyl(bm, on(301.6, 20.5, deg), on(315, 20.5, deg), 1.5, 6)

    km.mesh("heatsink.ring", part, ring)


def build():
    kit.reset()
    root = kit.empty("hammer_drill")
    makers = (housing, rear_cap, gear_case, chuck, bit, grip, trigger, battery, motor, gearbox, hammer, heatsink)
    for make in makers:
        make(root)
    for name, p in POINTS.items():
        kit.empty(name, root, p)
    return root


km.run(Path(__file__).name, "HAMMER_DRILL", build, PARTS, list(POINTS), ((-60, -30, 0), (60, 345, 270)))
