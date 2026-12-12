"""The quadcopter, modelled at the detail a service manual draws: a generic camera drone, no maker's
shape. Its arms lie along x and y and it heads between the +x and +y arms, towards the page's
viewer. The canopy over the centre bay is cut on its half, the stack of boards under it; the two
motors nearest the viewer have their bells cut on a quarter, their stators and magnets seen. In
millimetres, z up, the ground at 0.

    blender -b --factory-startup -P tools/model3d/quadcopter.py -- \
        --out web/src/model/assets/quadcopter.glb --points web/src/model/assets/quadcopter.ts
"""

from __future__ import annotations

import sys
from math import cos, pi, radians, sin, sqrt
from pathlib import Path

from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_move as km
from kit_move import CUT, FULL, HALF

REACH = 230.0  # each motor's axis from the centre
TIPS = [(REACH, 0.0), (0.0, REACH), (-REACH, 0.0), (0.0, -REACH)]
ARM_Z = 23.0  # the arms' centre line
MOTOR_Z = 30.0  # the motors' seat
DECK = 36.0  # the body's top
FWD, SIDE, UP = Vector((sqrt(0.5), sqrt(0.5), 0)), Vector((-sqrt(0.5), sqrt(0.5), 0)), Vector((0, 0, 1))
C = km.Frame((0, 0, 0), "z")
PARTS = ["body", "canopy", "arms", "legs", "motors", "propellers", "battery", "camera", "wiring"]
POINTS = {
    "board_anchor": (-22.5, -22.5, 9.0),
    **{f"motor_{k + 1}": (x * 0.91, y * 0.91, MOTOR_Z) for k, (x, y) in enumerate(TIPS)},
    "battery_terminal": tuple(FWD * -40 + UP * (DECK + 2)),
}


def at(s: float, w: float, z: float) -> tuple[float, float, float]:
    """A point `s` along the heading, `w` across it and `z` up."""
    return tuple(FWD * s + SIDE * w + UP * z)


def body(root) -> None:
    """The body: one moulded shell along the heading, the round bay in its deck where the stack
    sits on its four standoffs, the deck's screws, and the two aerials at its tail."""
    part = kit.empty("body", root)
    plan = [(-114, 16, 7), (-104, 32, 13), (-74, 48, 16), (-32, 60, 16), (0, 62, 16)]
    plan += [(32, 60, 16), (74, 46, 16), (104, 30, 13), (114, 15, 7)]
    rings = [km.oval(at(s, 0, 20), SIDE, UP, (w, h), 32, 3.6) for s, w, h in plan]
    ob = km.mesh("body.shell", part, lambda bm: km.loft(bm, rings))
    kit.thicken(ob, 2)
    km.cut_all(ob, [kit.solid(lambda b: kit.cyl(b, (0, 0, 28), (0, 0, 60), 41, 48))])

    def fittings(bm) -> None:
        for x in (-15.25, 15.25):
            for y in (-15.25, 15.25):
                kit.cyl(bm, (x, y, 5), (x, y, 26), 2, 6)
        for s, w in ((60, 30), (60, -30), (-58, 34), (-58, -34), (96, 14), (96, -14)):
            kit.cyl(bm, at(s, w, DECK - 0.6), at(s, w, DECK + 1), 2.6, 6)

    km.mesh("body.fittings", part, fittings)

    def detail(bm) -> None:
        for w in (-1, 1):
            kit.wire(bm, [at(-110, 12 * w, 28), at(-124, 30 * w, 44), at(-134, 66 * w, 70)])
            for k in range(4):
                kit.wire(bm, [at(52 + 9 * k, 61.5 * w - 3 * k * w, 16), at(52 + 9 * k, 61.5 * w - 3 * k * w, 26)])
        kit.wire(bm, [tuple(C.p(DECK + 0.2, 43, t)) for t in km.angles(FULL, 48)], closed=True)

    km.mesh("body.detail", part, detail, tier="fine")


def canopy(root) -> None:
    """The canopy over the bay, cut on the viewer's half: a thin dome with its vents."""
    part = kit.empty("canopy", root)
    skin = [(DECK - 1, 47), (DECK + 8, 46), (DECK + 17, 39), (DECK + 23, 24), (DECK + 25, 0)]
    inner = [(DECK + 23.5, 0), (DECK + 21.6, 23), (DECK + 16, 37.4), (DECK + 8, 44.4), (DECK - 1, 45.4)]
    km.mesh("canopy.dome", part, lambda bm: km.sweep(bm, C, [*skin, *inner, skin[0]], 48, HALF))

    def vents(bm) -> None:
        for k in range(5):
            t = radians(200 + 12.5 * k)
            kit.wire(bm, [tuple(C.p(DECK + 10 + 7 * j / 3, 45.6 - 6.4 * (j / 3) ** 2, t)) for j in range(4)])

    km.mesh("canopy.vents", part, vents, tier="fine")


def arms(root) -> None:
    """The four arms: a round tube from its clamp on the body out to the motor's seat."""
    part = kit.empty("arms", root)
    f = km.Frame((0, 0, ARM_Z), "z")

    def tubes(bm) -> None:
        for k, (x, y) in enumerate(TIPS):
            t = k * pi / 2
            kit.tube(bm, [tuple(f.p(0, 50, t)), tuple(f.p(0, REACH - 20, t))], 8.5, 16)
            km.block(bm, f.matrix(0, 74, t), (22, 27, 24), 4)
            km.block(bm, f.matrix(0, REACH - 34, t), (10, 21, 21), 4)
            seat = km.Frame((x, y, 0), "z")
            km.sweep(bm, seat, [(13, 0), (13, 17), (16, 24), (MOTOR_Z - 2, 25), (MOTOR_Z, 22), (MOTOR_Z, 0)], 32)

    km.mesh("arms.tubes", part, tubes)

    def screws(bm) -> None:
        for k in range(4):
            for dy in (-8, 8):
                for r in (68, 80):
                    p = f.matrix(0, r, k * pi / 2) @ Vector((0, dy, 12))
                    kit.cyl(bm, tuple(p), tuple(p + UP * 1.6), 2.2, 6)

    km.mesh("arms.screws", part, screws)


def legs(root) -> None:
    """A landing leg under each motor's seat, splayed outward, on a rubber foot."""
    part = kit.empty("legs", root)

    def make(bm) -> None:
        for x, y in TIPS:
            out = Vector((x, y, 0)).normalized()
            top, foot = Vector((x, y, 13)) + out * 4, Vector((x, y, 4)) + out * 14
            kit.cyl(bm, tuple(top), tuple(foot), 5.5, 12, 4)
            kit.cyl(bm, tuple(foot + UP * 1), tuple(foot - UP * 4), 7, 12, 8)

    km.mesh("legs.struts", part, make)


def motor(part, k: int, x: float, y: float) -> None:
    """One outrunner on its seat: the stator and its coils on the base, the bell with its magnets
    round them and its spoked top, the shaft and the propeller's nut."""
    f = km.Frame((x, y, MOTOR_Z), "z")
    span = CUT if k < 2 else FULL

    def stator(bm) -> None:
        km.sweep(bm, f, [(0, 0), (0, 21), (2.5, 21), (3.5, 9), (17, 9), (17, 0)], 24)
        km.stator(bm, f, (4.5, 15.5), (9, 20.4), 12)
        km.bolts(bm, f, 2.5, (16, 4, pi / 4), (3, 1.2))

    km.mesh(f"motors.stator_{k}", part, stator)
    km.mesh(f"motors.coils_{k}", part, lambda bm: km.coils(bm, f, (2.9, 17.1), (9, 20.4), 12, FULL), tier="fine")

    def bell(bm) -> None:
        km.ring(bm, f, (3.5, 20), (22.6, 24.6), 32, span)
        km.ring(bm, f, (18, 20), (16.5, 24.6), 32, span)
        km.sweep(bm, f, [(18, 0), (18, 7.5), (20, 7.5), (26, 5), (26, 0)], 16)
        for j in range(6):
            t = pi / 6 + j * pi / 3
            if span == FULL or span[0] < t < span[1]:
                km.block(bm, f.matrix(19, 12, t), (10, 4.4, 2))
        km.sweep(bm, f, [(26, 0), (26, 2.4), (38, 2.4), (38, 0)], 8)
        kit.cyl(bm, tuple(f.p(34, 0, 0)), tuple(f.p(38.5, 0, 0)), 5.2, 6)

    km.mesh(f"motors.bell_{k}", part, bell)
    km.mesh(f"motors.magnets_{k}", part, lambda bm: km.magnets(bm, f, (4.5, 16), (20.9, 22.6), 14, span), tier="fine")


def motors(root) -> None:
    part = kit.empty("motors", root)
    for k, (x, y) in enumerate(TIPS):
        motor(part, k, x, y)


def blade(c: Vector, turn: float, hand: int) -> list[list[tuple]]:
    """One blade as rows of points from the hub to the tip: its chord widest a third out, its
    pitch easing towards the tip, its tip rounded; `hand` is the way it turns."""
    rows = []
    for i in range(13):
        u = i / 12
        r = 7 + 115 * u
        chord = 9 + 19 * sin(pi * min(1.0, u / 0.66) / 2) ** 1.4 * (1 - 0.72 * max(0.0, (u - 0.36) / 0.64) ** 1.6)
        chord *= sqrt(max(0.05, 1 - ((u - 0.9) / 0.1) ** 2)) if u > 0.9 else 1
        pitch = radians(30 - 20 * u)
        row = []
        for j in range(5):
            v = j / 4 - 0.5
            t = turn + hand * v * chord * cos(pitch) / r
            row.append((c.x + r * cos(t), c.y + r * sin(t), c.z + v * chord * sin(pitch)))
        rows.append(row)
    return rows


def propellers(root) -> None:
    """A two-blade propeller on each motor, each pair turning against its neighbours."""
    part = kit.empty("propellers", root)

    def blades() -> list[list[list[tuple]]]:
        out = []
        for k, (x, y) in enumerate(TIPS):
            c = Vector((x, y, MOTOR_Z + 30))
            turn = radians((35, 100, 160, 65)[k])
            out += [blade(c, turn + half, 1 if k % 2 else -1) for half in (0, pi)]
        return out

    km.mesh("propellers.blades", part, lambda bm: [kit.grid(bm, rows) for rows in blades()], sheet=1)

    def twist(bm) -> None:
        for rows in blades():
            kit.wire(bm, [row[1] for row in rows[1:-1]])
            for i in (3, 6, 9):
                kit.wire(bm, rows[i])

    km.mesh("propellers.twist", part, twist, tier="fine")

    def hubs(bm) -> None:
        for x, y in TIPS:
            f = km.Frame((x, y, MOTOR_Z), "z")
            km.sweep(bm, f, [(26.5, 0), (26.5, 8), (33.5, 8), (33.5, 0)], 16)

    km.mesh("propellers.hubs", part, hubs)


def battery(root) -> None:
    """The battery on the deck behind the canopy, under its two straps, its lead into the body."""
    part = kit.empty("battery", root)

    def pack(bm) -> None:
        km.loft(bm, [km.oval(at(s, 0, DECK + 15), SIDE, UP, (23, 14), 16, 5) for s in (-112, -110, -54, -52)])
        for s in (-98, -68):
            km.loft(
                bm, [km.oval(at(s + d, 0, DECK + 14.6), SIDE, UP, (24.2, 15.4), 16, 5) for d in (-5, 5)], caps=False
            )
        km.block(bm, km.Matrix.Translation(at(-47, 12, DECK + 7)) @ kit.turn(tuple(FWD)), (9, 6, 9))

    km.mesh("battery.pack", part, pack)

    def lead(bm) -> None:
        for dw in (-2.4, 2.4):
            run = [
                at(-51, 12 + dw, DECK + 20),
                at(-43, 12 + dw, DECK + 20),
                at(-40, dw, DECK + 9),
                at(-40, dw, DECK - 2),
            ]
            kit.tube(bm, run, 1.9, 6, bend=5)
        for s in (-104, -84, -62):
            kit.wire(bm, [at(s, -23.2, DECK + 6), at(s, -23.2, DECK + 24)])

    km.mesh("battery.lead", part, lead, tier="fine")


def camera(root) -> None:
    """The camera at the nose: its yoke under the body and the camera's ball with its lens."""
    part = kit.empty("camera", root)

    def make(bm) -> None:
        ball = km.Frame(at(126, 0, 15), "z")
        km.sweep(bm, ball, [(-13, 0), (-11, 7), (-6, 12), (0, 13.5), (6, 12), (11, 7), (13, 0)], 16)
        kit.cyl(bm, at(134, 0, 14), at(141, 0, 13), 7, 16)
        kit.cyl(bm, at(141, 0, 13), at(142.4, 0, 12.8), 5, 16)

    km.mesh("camera.ball", part, make)

    def yoke(bm) -> None:
        for w in (-16.5, 16.5):
            kit.tube(bm, [at(108, w * 0.8, 20), at(118, w, 20), at(126, w, 15)], 2.6, 8, bend=5)
            kit.cyl(bm, at(126, w - 2 if w > 0 else w + 2, 15), at(126, w * 0.8, 15), 3.4, 8)

    km.mesh("camera.yoke", part, yoke)


def wiring(root) -> None:
    """Each motor's three leads along its arm, from the body to the motor's base."""
    part = kit.empty("wiring", root)
    f = km.Frame((0, 0, ARM_Z), "z")

    def leads(bm) -> None:
        for k in range(4):
            for dy in (-3.4, 0, 3.4):
                m = f.matrix(0, 0, k * pi / 2)
                run = [(88, dy, 9.6), (150, dy, 9.4), (REACH - 42, dy, 9.4), (REACH - 26, dy * 1.6, 7)]
                kit.wire(bm, [tuple(m @ Vector(p)) for p in run])

    km.mesh("wiring.leads", part, leads, tier="fine")


def build():
    kit.reset()
    root = kit.empty("quadcopter")
    for make in (body, canopy, arms, legs, motors, propellers, battery, camera, wiring):
        make(root)
    for name, p in POINTS.items():
        kit.empty(name, root, p)
    return root


km.run(Path(__file__).name, "QUADCOPTER", build, PARTS, list(POINTS), ((-300, -300, 0), (300, 300, 110)))
