"""The robot arm's shoulder joint, modelled at the detail a service manual draws: a generic hollow
shaft actuator, no maker's shape. The joint's axis lies along x; its viewer's quarter is cut away
from the output bearing to the rear support, so the strain-wave gear, the motor, the brake and the
encoder are seen in section, the rotor and the shaft whole. The rear cover is cut on its half, the
drive's ring board behind it. In millimetres, z up.

    blender -b --factory-startup -P tools/model3d/robot_joint.py -- \
        --out web/src/model/assets/robot-joint.glb --points web/src/model/assets/robot-joint.ts
"""

from __future__ import annotations

import sys
from math import cos, pi, radians, sin
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_move as km
from kit_move import CUT, HALF

AXIS = (170.0, 440.0)  # the joint's axis, in y and z
F = km.Frame((0, *AXIS), "x")
R = 95.0  # the housing's radius
BOARD = 246.0  # the ring board's face towards the motor, along x
PARTS = [
    *("base", "links", "housing", "rear_cover", "output_flange", "output_bearing", "strain_wave"),
    *("motor_stator", "motor_rotor", "shaft", "brake", "bearings", "encoder", "gland"),
]


def on(x: float, r: float, deg: float) -> tuple[float, float, float]:
    return tuple(F.p(x, r, radians(deg)))


POINTS = {
    "board_centre": (BOARD, *AXIS),
    "motor_terminal": on(178, 56, 45),
    "supply_terminal": on(238, 118, 118),
}


def base(root) -> None:
    """The arm's base: its plinth bolted down, the column, and the cradle the joint is clamped in."""
    part = kit.empty("base", root)
    z = km.Frame((170, 170, 0), "z")

    def column(bm) -> None:
        plinth = [(0, 0), (0, 134), (10, 134), (14, 128), (26, 104), (34, 96), (318, 96), (326, 88), (326, 0)]
        km.sweep(bm, z, plinth, 48)
        km.ring(bm, z, (150, 158), (96, 99), 48)
        km.bolts(bm, z, 10, (118, 8, pi / 8), (11, 6))

    km.mesh("base.column", part, column)
    ob = km.mesh("base.cradle", part, lambda bm: kit.rbox(bm, (96, 56, 318), (246, 284, 398), 14, 3, "x"))
    km.cut_all(ob, [kit.solid(lambda b: kit.cyl(b, (60, *AXIS), (300, *AXIS), R + 0.5, 64))])

    def feet(bm) -> None:
        for x in (112, 214):
            for y in (AXIS[0] - R - 8, AXIS[0] + R + 8):
                kit.rbox(bm, (x, y - 12, 398), (x + 22, y + 12, 410), 4, 2, "x")
                kit.cyl(bm, (x + 11, y, 410), (x + 11, y, 416), 5, 8)

    km.mesh("base.feet", part, feet)


def links(root) -> None:
    """The arm beyond the joint: the upper arm bolted to the output flange, the elbow, the forearm
    and the wrist's flange."""
    part = kit.empty("links", root)

    def upper(bm) -> None:
        km.sweep(bm, F, [(8, 0), (8, 78), (12, 84), (38, 84), (38, 0)], 48)
        kit.rbox(bm, (8, 118, 470), (38, 222, 900), 30, 4, "x")
        kit.rbox(bm, (4, 138, 520), (8, 202, 880), 16, 3, "x")
        elbow = km.Frame((0, 170, 960), "x")
        km.sweep(bm, elbow, [(8, 0), (8, 70), (12, 76), (40, 76), (40, 0)], 40)
        km.bolts(bm, F, 8, (52, 8, 0), (9, -5))

    km.mesh("links.upper", part, upper)

    def fore(bm) -> None:
        elbow = km.Frame((0, 170, 960), "x")
        shape = [(40, 0), (40, 70), (46, 76), (190, 76), (198, 70), (204, 50), (206, 0)]
        km.sweep(bm, elbow, shape, 40)
        km.bolts(bm, elbow, 204, (40, 6, 0), (7, 4))
        y = km.Frame((122, 0, 960), "y")
        km.sweep(bm, y, [(230, 0), (230, 44), (600, 38), (610, 46), (690, 46), (700, 38), (700, 0)], 32)
        km.sweep(bm, y, [(700, 0), (700, 32), (716, 32), (716, 0)], 32)
        km.bolts(bm, y, 716, (22, 6, 0), (5, 3))

    km.mesh("links.forearm", part, fore)


def housing(root) -> None:
    """The actuator's housing with its cooling ribs, the two inner supports the shaft's bearings
    sit in, the board's standoffs, and the plate with the joint's rating on its top."""
    part = kit.empty("housing", root)

    def body(bm) -> None:
        shell = [(54, 88), (56, 93), (60, R), (264, R), (268, 92), (268, 86), (60, 86), (54, 88)]
        km.sweep(bm, F, shell, 64, CUT)
        km.ring(bm, F, (106, 114), (30, 86), 48, CUT)
        km.ring(bm, F, (212, 220), (30, 86), 48, CUT)
        km.ring(bm, F, (118, 184), (84, 86), 48, CUT)

    km.mesh("housing.body", part, body)

    def section(bm) -> None:
        km.hatch(bm, F, [(54, 88), (56, 93), (60, R), (264, R), (268, 92), (268, 86), (60, 86)])
        for x in (106, 212):
            km.hatch(bm, F, km.box_profile((x, x + 8), (30, 86)), CUT, -4)

    km.mesh("housing.section", part, section, tier="fine")

    def ribs(bm) -> None:
        for k in range(7):
            km.ring(bm, F, (126 + 8 * k, 129 + 8 * k), (R, R + 5), 64, (pi / 2, 1.42 * pi))

    km.mesh("housing.ribs", part, ribs, tier="fine")

    def fittings(bm) -> None:
        for deg in (64, 120, 246, 345):
            kit.cyl(bm, on(220, 48, deg), on(BOARD, 48, deg), 3.2, 8)
        for k in range(8):
            t = pi / 8 + k * pi / 4
            if not HALF[0] <= t <= HALF[1]:
                kit.cyl(bm, tuple(F.p(262, 90.5, t)), tuple(F.p(268.4, 90.5, t)), 2.6, 8)

    km.mesh("housing.fittings", part, fittings)

    def plate(bm) -> None:
        corners = [(134, 112), (176, 112), (176, 136), (134, 136)]
        kit.wire(bm, [on(x, R + 0.6, deg) for x, deg in corners], closed=True)
        for x, deg in ((138, 115), (172, 115), (172, 133), (138, 133)):
            kit.wire(bm, [on(x + 1.5 * cos(k), R + 0.6, deg + sin(k)) for k in (0, 1.57, 3.14, 4.71)], closed=True)
        for deg in (119, 124, 129):
            kit.wire(bm, [on(142, R + 0.6, deg), on(168, R + 0.6, deg)])

    km.mesh("housing.plate", part, plate, tier="fine")


def rear_cover(root) -> None:
    """The rear cover over the board, cut on its half: a shallow dome on eight screws."""
    part = kit.empty("rear_cover", root)

    def dome(bm) -> None:
        skin = [(268, R), (274, R), (282, 88), (287, 66), (288, 0)]
        inner = [(285, 0), (284, 64), (279, 85), (273, 91), (268, 91)]
        km.sweep(bm, F, [*skin, *inner, skin[0]], 64, HALF)
        km.bolts(bm, F, 276, (90.5, 8, pi / 8), (7, 3.5), HALF)

    km.mesh("rear_cover.dome", part, dome)


def output(root) -> None:
    """The output flange the upper arm bolts to, and the crossed-roller bearing that carries it."""
    part = kit.empty("output_flange", root)

    def flange(bm) -> None:
        km.sweep(bm, F, [(40, 14), (40, 72), (56, 72), (56, 62), (62, 62), (62, 14), (40, 14)], 48, CUT)
        km.bolts(bm, F, 62, (40, 12, pi / 12), (5, 3), CUT)

    km.mesh("output_flange.body", part, flange)
    profile = [(40, 14), (40, 72), (56, 72), (56, 62), (62, 62), (62, 14)]
    km.mesh("output_flange.section", part, lambda bm: km.hatch(bm, F, profile, CUT, -4), tier="fine")
    part = kit.empty("output_bearing", root)

    def races(bm) -> None:
        km.ring(bm, F, (58, 80), (74.6, 86), 64, CUT)
        km.ring(bm, F, (58, 80), (62, 73.4), 64, CUT)
        km.bolts(bm, F, 80, (80, 16, pi / 16), (4.5, 2.5), CUT)

    km.mesh("output_bearing.races", part, races)

    def rollers(bm) -> None:
        for k in range(1, 12):
            t = pi / 2 + k * 1.5 * pi / 12
            km.block(bm, F.matrix(69, 74, t) @ km.Matrix.Rotation(pi / 4, 4, "Y"), (7, 7, 7))

    km.mesh("output_bearing.rollers", part, rollers, tier="fine")


def strain_wave(root) -> None:
    """The strain-wave gear: the toothed ring fixed in the housing, the thin toothed cup bolted to
    the output, and the wave generator on the motor's shaft, whole inside the cup."""
    part = kit.empty("strain_wave", root)
    km.mesh("strain_wave.ring", part, lambda bm: km.gear(bm, F, (88, 102), (59.6, 57.8, 72), 84, CUT), tier="fine")

    def cup(bm) -> None:
        wall = [(64, 16), (64, 50), (68, 56.4), (102, 56.4), (102, 54.6), (70, 54.6), (66.5, 49), (66.5, 16), (64, 16)]
        km.sweep(bm, F, wall, 64, CUT)

    km.mesh("strain_wave.cup", part, cup)
    km.mesh("strain_wave.teeth", part, lambda bm: km.gear(bm, F, (88, 102), (56.4, 57.6, 72), 55, CUT), tier="fine")

    def generator(bm) -> None:
        km.sweep(bm, F, [(89, 20), (89, 30), (91, 46), (99, 46), (101, 30), (101, 20), (89, 20)], 48)
        km.bearing(bm, F, 95, (46, 54.2), 9)

    km.mesh("strain_wave.generator", part, generator)


def motor(root) -> None:
    """The frameless motor: its stator's iron and coils cut with the housing, its rotor whole with
    its fourteen magnets on the hollow shaft."""
    part = kit.empty("motor_stator", root)
    km.mesh("motor_stator.iron", part, lambda bm: km.stator(bm, F, (124, 178), (84, 60), 12, CUT))
    km.mesh("motor_stator.coils", part, lambda bm: km.coils(bm, F, (116, 186), (84, 60), 12, CUT))

    yoke = km.box_profile((124, 178), (76.8, 84))
    km.mesh("motor_stator.section", part, lambda bm: km.hatch(bm, F, yoke, CUT, -2.5), tier="fine")
    part = kit.empty("motor_rotor", root)

    def rotor(bm) -> None:
        km.sweep(bm, F, [(124, 20), (124, 30), (132, 48), (132, 54), (170, 54), (170, 48), (178, 30), (178, 20)], 48)
        km.ring(bm, F, (122, 180), (54, 55), 48)
        km.magnets(bm, F, (124, 178), (55, 58.6), 14)

    km.mesh("motor_rotor.body", part, rotor)


def shaft(root) -> None:
    """The hollow shaft through the joint, its cables' way; and the two bearings it turns in."""
    part = kit.empty("shaft", root)
    tube = [(66, 9), (66, 20), (236, 20), (240, 12.5), (270, 12.5), (270, 9), (66, 9)]
    km.mesh("shaft.tube", part, lambda bm: km.sweep(bm, F, tube, 32))
    part = kit.empty("bearings", root)

    def pair(bm) -> None:
        km.bearing(bm, F, 110, (20, 30), 8, CUT)
        km.bearing(bm, F, 216, (20, 30), 8, CUT)

    km.mesh("bearings.pair", part, pair)


def brake(root) -> None:
    """The holding brake behind the motor: its magnet's body with the coil in it, cut; the armature
    plate and the friction disc on the shaft, whole."""
    part = kit.empty("brake", root)

    def body(bm) -> None:
        km.sweep(bm, F, [(190, 34), (190, 76), (202, 76), (202, 34), (190, 34)], 48, CUT)
        km.bolts(bm, F, 190, (68, 6, pi / 6), (5, -3), CUT)

    km.mesh("brake.magnet", part, body)
    magnet = km.box_profile((190, 202), (34, 76))
    km.mesh("brake.section", part, lambda bm: km.hatch(bm, F, magnet, CUT, 3), tier="fine")

    def coil(bm) -> None:
        for t in (pi / 2, 2 * pi):
            kit.wire(bm, [tuple(F.p(x, r, t)) for x, r in ((193, 44), (200, 44), (200, 64), (193, 64))], closed=True)

    km.mesh("brake.coil", part, coil, tier="fine")

    def discs(bm) -> None:
        km.ring(bm, F, (203.2, 205.6), (26, 74), 48)
        km.ring(bm, F, (206.6, 209), (20, 70), 48)
        km.ring(bm, F, (205, 210), (20, 27), 32)

    km.mesh("brake.discs", part, discs)


def encoder(root) -> None:
    """The encoder: its code disc on the shaft and the reading head on the rear support."""
    part = kit.empty("encoder", root)

    def disc(bm) -> None:
        km.ring(bm, F, (227, 228.6), (20, 42), 48)
        km.ring(bm, F, (224, 231), (20, 26), 32)
        km.block(bm, F.matrix(226, 38, radians(58)), (14, 18, 12))

    km.mesh("encoder.disc", part, disc)

    def track(bm) -> None:
        for r in (33, 37, 40):
            kit.wire(bm, [tuple(F.p(228.8, r, t)) for t in km.angles(km.FULL, 48)], closed=True)

    km.mesh("encoder.track", part, track, tier="fine")


def gland(root) -> None:
    """The supply's cable into the joint: a gland on the housing by the board, and the cable
    leaving it towards the base."""
    part = kit.empty("gland", root)

    def body(bm) -> None:
        kit.cyl(bm, on(238, R - 2, 118), on(238, R + 6, 118), 12, 6)
        kit.cyl(bm, on(238, R + 6, 118), on(238, R + 16, 118), 9, 16)
        kit.cyl(bm, on(238, R + 16, 118), on(238, R + 23, 118), 10.5, 6)
        run = [on(238, R + 23, 118), on(238, R + 40, 118), on(238, R + 36, 150), on(238, R + 30, 186), (238, 52, 300)]
        kit.tube(bm, run, 5, 8, bend=22)

    km.mesh("gland.body", part, body)


def build():
    kit.reset()
    root = kit.empty("robot_joint")
    for make in (base, links, housing, rear_cover, output, strain_wave, motor, shaft, brake, encoder, gland):
        make(root)
    for name, at in POINTS.items():
        kit.empty(name, root, at)
    return root


km.run(Path(__file__).name, "ROBOT_JOINT", build, PARTS, list(POINTS), ((40, 70, 340), (290, 270, 540)))
