"""The front-loading washing machine, modelled at the detail a service manual draws: a generic
direct-drive machine, no maker's shape. In millimetres, x across the front, y from the back to
the front, z up. Its near side is cut away, and the near top quarter of the tub's rear, to show
the motor on the tub's back, the tub's suspension and the drive's board low at the back; the drum
is seen through the door.

    blender -b --factory-startup -P tools/model3d/washing_machine.py -- \
        --out web/src/model/assets/washing-machine.glb --points web/src/model/assets/washing-machine.ts

`--preview <png>` also renders a clay picture from the page's isometric view.
"""

from __future__ import annotations

import sys
from math import cos, radians, sin
from pathlib import Path

import bmesh

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_home as kh

W, D, H = 600.0, 600.0, 850.0
AX, AZ = 300.0, 400.0  # the drum's axis, in x and z
TUB = (170.0, 550.0, 245.0)  # the tub's back, its front and its radius
DRUM = (196.0, 536.0, 215.0)  # the drum's
QUARTER = (169.0, 350.0)  # the length of tub and drum whose near top quarter is cut away
EDGE = (AX - 50, AZ - 60)  # where that quarter starts, in x and z: a little past the axis
WINDOW = ((70.0, 70.0), (540.0, 800.0))  # the cut-away in the near side, in y and z
BOARD = (430.0, 40.0, 72.0)  # the drive board's near corner in its tray
PARTS = [
    *("cabinet", "worktop", "fascia", "door", "tub", "drum", "counterweight", "motor"),
    *("suspension", "drive_tray", "mains_filter", "drain", "inlet_valve", "cables"),
]
POINTS = {
    "board_anchor": BOARD,
    "motor_terminal": (451.0, 154.0, 511.0),
    "mains_terminal": (548.0, 44.0, 206.0),
}


def quarter(grow: float = 0.0):
    """The near top quarter of the tub and the drum, as a cutter's builder."""
    lo, hi = (EDGE[0], QUARTER[0] - grow, EDGE[1]), (AX + 300, QUARTER[1] + grow, AZ + 300)
    return lambda b: kit.box(b, lo, hi)


def cut_away(p: tuple, room: float = 8) -> bool:
    """The point is in the quarter cut away (or within `room` of it)."""
    return p[0] > EDGE[0] - room and p[2] > EDGE[1] - room and QUARTER[0] - room < p[1] < QUARTER[1] + room


def on_axis(y: float, r: float, deg: float) -> tuple:
    return kh.on_ring((AX, y, AZ), "y", r, deg)


def cabinet(root) -> None:
    """The cabinet's four walls with the door's opening and the cut-away side, its floor, its
    plinth and filter cap, its top rails, and its four feet."""
    part = kit.empty("cabinet", root)
    bm = bmesh.new()
    kit.rbox(bm, (0, 0, 20), (W, D, 822), 14)
    kh.open_ends(bm)
    cutters = [
        lambda b: kit.cyl(b, (AX, D - 10, AZ), (AX, D + 10, AZ), 168, 64),
        lambda b: kit.rbox(b, (W - 12, *WINDOW[0]), (W + 12, *WINDOW[1]), 36, 5, "x"),
    ]
    kh.carve("cabinet.body", bm, part, cutters, thick=2)
    bm = bmesh.new()
    kit.box(bm, (2, 2, 20), (W - 2, D - 2, 26))
    kit.finish("cabinet.floor", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (6, D, 24), (W - 6, D + 3, 108), 1.4, 2, "x")
    kit.cyl(bm, (510, D + 3, 66), (510, D + 6, 66), 24, 24)
    kit.box(bm, (492, D + 6, 63), (528, D + 8, 69))
    kit.finish("cabinet.plinth", bm, part)
    bm = bmesh.new()
    for x in (2, W - 38):
        kit.box(bm, (x, 2, 812), (x + 36, D - 2, 815))
    kit.box(bm, (2, 2, 812), (W - 2, 32, 815))
    kit.finish("cabinet.rails", bm, part)
    bm = bmesh.new()
    for x in (50, W - 50):
        for y in (50, D - 50):
            kit.cyl(bm, (x, y, 0), (x, y, 8), 20, 16)
            kit.cyl(bm, (x, y, 8), (x, y, 14), 12, 6)
            kit.cyl(bm, (x, y, 14), (x, y, 20), 6, 8)
    kit.finish("cabinet.feet", bm, part)


def worktop(root) -> None:
    """The top: a slab with rolled edges."""
    part = kit.empty("worktop", root)
    bm = bmesh.new()
    kit.rbox(bm, (-3, -3, 822), (W + 3, D + 3, H), 16)
    bm.normal_update()
    top = next(f for f in bm.faces if f.normal.z > 0.9)
    bmesh.ops.bevel(bm, geom=list(top.edges), offset=5, segments=2, profile=0.5, affect="EDGES")
    kit.finish("worktop.slab", bm, part)


def fascia(root) -> None:
    """The control panel across the top of the front: the detergent drawer with its grip, the
    display, four buttons, and the programme knob in its ring of marks."""
    part = kit.empty("fascia", root)
    bm = bmesh.new()
    kit.rbox(bm, (1, D, 728), (W - 1, D + 10, 821), 4, 2, "x")
    kit.finish("fascia.panel", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (28, D + 10, 742), (196, D + 15, 808), 6, 3, "y")
    kit.rbox(bm, (60, D + 15, 750), (164, D + 21, 764), 4, 2, "y")
    kit.finish("fascia.drawer", bm, part)
    bm = bmesh.new()
    kit.rbox(bm, (232, D + 10, 752), (372, D + 12.5, 800), 4, 2, "y")
    for k in range(4):
        kit.cyl(bm, (398 + 24 * k, D + 10, 776), (398 + 24 * k, D + 14, 776), 7.5, 12)
    kit.lathe(bm, (530, D + 10, 776), "y", [(0, 33), (5, 34), (18, 31), (26, 27), (28, 22), (28, 0)], 32)
    kit.box(bm, (527, D + 38, 780), (533, D + 40, 800))
    kit.finish("fascia.controls", bm, part)
    bm = bmesh.new()
    for k in range(12):
        a, b = (kh.on_ring((530, D + 10.4, 776), "y", r, 30 * k) for r in (38, 43))
        kit.wire(bm, [a, b])
    kit.wire(bm, [(240, D + 12.9, 760), (364, D + 12.9, 760)])
    kit.finish("fascia.marks", bm, part, tier="fine")


def door(root) -> None:
    """The door: its ring proud of the front, the glass bowl reaching into the drum (drawn as its
    rings alone, so the drum is seen through it), the hinge on one side and the grip on the other."""
    part = kit.empty("door", root)
    bm = bmesh.new()
    rim = [(0, 150), (0, 212), (10, 214), (24, 208), (36, 190), (38, 176), (30, 160), (16, 152), (0, 150)]
    kit.lathe(bm, (AX, D, AZ), "y", rim, 64)
    kit.finish("door.ring", bm, part)
    bm = bmesh.new()
    for y, r in ((14, 150), (2, 143), (-34, 120), (-58, 78)):
        kit.wire(bm, kh.ring((AX, D + y, AZ), "y", r, 64), closed=True)
    for r, lo, hi in ((132, 100, 150), (126, 108, 138)):
        kit.wire(bm, [kh.on_ring((AX, D + 6, AZ), "y", r, deg) for deg in range(lo, hi + 1, 6)])
    kit.finish("door.glass", bm, part, tier="fine")
    bm = bmesh.new()
    for z in (AZ - 70, AZ + 46):
        kit.rbox(bm, (64, D, z), (96, D + 16, z + 24), 4, 2, "z")
        kit.cyl(bm, (80, D + 10, z - 3), (80, D + 10, z + 27), 5, 10)
    kit.rbox(bm, (486, D + 30, AZ - 34), (506, D + 44, AZ + 34), 5, 2, "z")
    kit.finish("door.hinge", bm, part)


def tub(root) -> None:
    """The tub: its ribbed shell, cut open on the near top quarter; the bearing housing on its
    back wall, inside; the door's gasket at its mouth."""
    part = kit.empty("tub", root)
    back, front, r = TUB
    shell = [(0, 0), (0, r - 8), (8, r)]
    for a in (96, 196, 296):
        shell += [(a, r), (a, r + 5), (a + 9, r + 5), (a + 9, r)]
    shell += [(front - back - 8, r), (front - back, r - 8), (front - back, 172)]
    bm = bmesh.new()
    kit.lathe(bm, (AX, back, AZ), "y", shell, 56)
    kh.carve("tub.shell", bm, part, [quarter()], thick=4)
    bm = bmesh.new()
    kit.lathe(bm, (AX, back + 4, AZ), "y", [(0, 64), (10, 52), (22, 48), (24, 20), (24, 0)], 32)
    kh.bolts(bm, [on_axis(back + 4, 56, 30 + 60 * k) for k in range(6)], "y", 5, 9)
    kit.finish("tub.bearing", bm, part)
    bm = bmesh.new()
    kit.lathe(bm, (AX, front, AZ), "y", [(0, 172), (14, 182), (26, 166), (38, 176), (48, 168)], 48)
    kit.finish("tub.gasket", bm, part, sheet=1)
    bm = bmesh.new()
    for deg in (205, 250, 290, 335):
        rib = kh.added(bm, lambda: kit.box(bm, (AX + r - 1, back + 10, AZ - 3), (AX + r + 11, front - 10, AZ + 3)))
        kh.turned(bm, rib, (AX, 0, AZ), "y", -deg)
    kit.finish("tub.ribs", bm, part)


def lifter(bm: bmesh.types.BMesh, deg: float) -> None:
    """One of the drum's lifters: a ridge along its wall, its ends sloped."""
    r = DRUM[2] - 2

    def end(y: float, lean: float) -> list:
        base = [on_axis(y, r, deg - 9), on_axis(y, r, deg + 9)]
        crest = [on_axis(y + lean, r - 46, deg + 3), on_axis(y + lean, r - 46, deg - 3)]
        return base + crest

    kh.prism(bm, end(DRUM[0] + 26, 22), end(DRUM[1] - 22, -22))


def drum(root) -> None:
    """The drum inside the tub, cut with it: its wall and back, its lifters, the perforations of
    its wall, and its shaft through the bearing to the motor."""
    part = kit.empty("drum", root)
    back, front, r = DRUM
    long = front - back
    bm = bmesh.new()
    kit.lathe(bm, (AX, back, AZ), "y", [(0, 0), (0, r - 12), (12, r), (long - 10, r), (long, r - 14), (long, 158)], 56)
    kh.carve("drum.wall", bm, part, [quarter()], thick=2)
    bm = bmesh.new()
    for deg in (40, 160, 280):
        lifter(bm, deg)
    kh.carve("drum.lifters", bm, part, [quarter(1)])
    bm = bmesh.new()
    for row in range(9):
        y = back + 38 + 33 * row
        for k in range(30):
            deg = 12 * k + (6 if row % 2 else 0)
            at = on_axis(y, r - 2.6, deg)
            under = any(abs((deg - rib + 180) % 360 - 180) < 14 for rib in (40, 160, 280))
            if not cut_away(at) and not under:
                kit.wire(bm, kh.ring(at, _radial(deg), 6, 6), closed=True)
    # The back wall's own: two pressed rings and its holes, where the quarter is not cut away.
    for ring_r in (96, 150):
        arc = [on_axis(back + 2.6, ring_r, deg) for deg in range(0, 361, 6)]
        for a, b in zip(arc, arc[1:], strict=False):
            if not cut_away(a) and not cut_away(b):
                kit.wire(bm, [a, b])
    for k in range(26):
        at = on_axis(back + 2.6, 123 if k % 2 else 176, 14 * k)
        if not cut_away(at):
            kit.wire(bm, kh.ring(at, "y", 6, 6), closed=True)
    kit.finish("drum.perforations", bm, part, tier="fine")
    bm = bmesh.new()
    for deg in (30, 150, 270):
        rib = kh.added(bm, lambda: kit.rbox(bm, (AX + 62, back + 2, AZ - 13), (AX + 200, back + 9, AZ + 13), 3, 2, "x"))
        kh.turned(bm, rib, (AX, 0, AZ), "y", -deg)
    kh.carve("drum.spider", bm, part, [quarter(1)])
    bm = bmesh.new()
    kit.cyl(bm, (AX, 104, AZ), (AX, back + 2, AZ), 14, 16)
    kit.lathe(bm, (AX, back + 2, AZ), "y", [(0, 14), (0, 58), (6, 54), (12, 30), (12, 0)], 24)
    kit.finish("drum.shaft", bm, part)


def _radial(deg: float) -> str:
    """The axis nearest the drum's radius at `deg`: a perforation's circle is drawn square to it."""
    return "x" if abs(cos(radians(deg))) > abs(sin(radians(deg))) else "z"


def counterweight(root) -> None:
    """The concrete weights that steady the tub: the block on its top and the two half rings
    bolted round its mouth."""
    part = kit.empty("counterweight", root)
    r = TUB[2] + 5

    def arch(y: float, lo: float, hi: float, rise: float) -> list:
        under = [on_axis(y, r, deg) for deg in range(int(lo), int(hi) + 1, 6)]
        over = [on_axis(y, r + rise, deg) for deg in range(int(hi), int(lo) - 1, -6)]
        return under + over

    bm = bmesh.new()
    kh.prism(bm, arch(250, 60, 120, 62), arch(450, 60, 120, 62))
    ob = kit.finish("counterweight.top", bm, part)
    ob["crease"] = 50
    bm = bmesh.new()
    for lo, hi in ((196, 262), (278, 344)):
        kh.prism(bm, arch(452, lo, hi, 34), arch(540, lo, hi, 34))
    ob = kit.finish("counterweight.front", bm, part)
    ob["crease"] = 50
    bm = bmesh.new()
    kh.bolts(bm, [(AX, 300 + 100 * k, AZ + r + 62) for k in range(2)], "z", 9, 8)
    for deg in (206, 252, 288, 334):
        kh.bolts(
            bm,
            [on_axis(496, r + 33, deg)],
            tuple(a - b for a, b in zip(on_axis(0, 1, deg), (AX, 0, AZ), strict=False)),
            9,
            8,
        )
    kit.finish("counterweight.bolts", bm, part)


def motor(root) -> None:
    """The direct-drive motor on the tub's back: the stator bolted to the tub, a coil on each of
    its teeth; the rotor's cup round it with its ring of magnets; its terminal block on the tub."""
    part = kit.empty("motor", root)
    c = (AX, 124.0, AZ)
    bm = bmesh.new()
    kh.stator(bm, c, "y", (72, 100, 146), 40, 36)
    kh.bolts(bm, [on_axis(164, 86, 60 * k) for k in range(6)], "y", 6, 5)
    kit.finish("motor.stator", bm, part)
    bm = bmesh.new()
    kh.coils(bm, c, "y", (103, 139), 40, 36)
    kit.finish("motor.coils", bm, part, tier="fine")
    bm = bmesh.new()
    cup = [(0, 22), (0, 150), (3, 160), (9, 164), (60, 164), (60, 153), (10, 153), (8, 22), (0, 22)]
    kit.lathe(bm, (AX, 106, AZ), "y", cup, 56)
    kit.lathe(bm, (AX, 96, AZ), "y", [(0, 0), (0, 20), (4, 26), (12, 30), (12, 0)], 24)
    kit.finish("motor.rotor", bm, part)
    bm = bmesh.new()
    for k in range(48):
        verts = kh.added(bm, lambda: kit.box(bm, (149.5, -7.6, 14), (153, 7.6, 58)))
        kh.place(bm, verts, (AX, 106, AZ), "y", 7.5 * k)
    kit.finish("motor.magnets", bm, part, tier="fine")
    bm = bmesh.new()
    kit.rbox(bm, (436, 140, 478), (466, 169, 506), 3, 2, "y")
    for k in range(3):
        kit.cyl(bm, (442 + 9 * k, 154, 506), (442 + 9 * k, 154, 511), 3.2, 8)
    kit.finish("motor.terminals", bm, part)
    bm = bmesh.new()
    for k in range(3):
        z = 484 + 8 * k
        kit.tube(bm, [(436, 167.5, z), (424, 167.5, z), (414, 167.5, z - 8)], 1.6, 5, bend=5)
    kit.finish("motor.leads", bm, part)


def suspension(root) -> None:
    """What the tub hangs and stands on: a spring from each top rail to a lug on the tub, and a
    damper from each side of its underside to a bracket on the floor."""
    part = kit.empty("suspension", root)
    bm = bmesh.new()
    for side in (-1, 1):
        lug = on_axis(400, TUB[2] + 16, 90 - side * 42)
        top = (AX + side * 270, 400, 812)
        kh.spring(bm, lug, top, 12, 10, 2.4)
    kit.finish("suspension.springs", bm, part)
    bm = bmesh.new()
    for side in (-1, 1):
        lug = on_axis(400, TUB[2] + 8, 90 - side * 42)
        kit.rbox(bm, (lug[0] - 14, 388, lug[2] - 12), (lug[0] + 14, 412, lug[2] + 10), 4, 2, "y")
        kit.box(bm, (AX + side * 270 - 8, 392, 804), (AX + side * 270 + 8, 408, 812))
        foot = on_axis(330, TUB[2] + 6, 270 + side * 40)
        base = (AX + side * 232, 330, 40)
        mid = tuple(f + (b - f) * 0.45 for f, b in zip(foot, base, strict=False))
        kit.cyl(bm, foot, mid, 5.5, 10)
        kit.cyl(bm, mid, base, 15, 16)
        for at in (foot, base):
            kit.cyl(bm, (at[0], at[1] - 13, at[2]), (at[0], at[1] + 13, at[2]), 10, 12)
        kit.box(bm, (base[0] - 16, 312, 26), (base[0] + 16, 348, 30))
        for y in (314, 343):
            kit.box(bm, (base[0] - 14, y, 30), (base[0] + 14, y + 3, 54))
    kit.finish("suspension.dampers", bm, part)


def drive_tray(root) -> None:
    """Where the drive's board sits, low at the back beside the motor: its tray with the lid off,
    the board's four standoffs, the tray's two feet on the floor and its connector shroud."""
    part = kit.empty("drive_tray", root)
    x, y, z = BOARD
    bm = bmesh.new()
    kit.rbox(bm, (x - 8, y - 8, z - 10), (x + 148, y + 118, z + 22), 6)
    kh.open_ends(bm, down=False)
    kh.carve("drive_tray.tray", bm, part, [], thick=2)
    bm = bmesh.new()
    for dx in (5, 135):
        for dy in (5, 105):
            kit.cyl(bm, (x + dx, y + dy, z - 8), (x + dx, y + dy, z), 4, 8)
    for dy in (10, 92):
        kit.box(bm, (x - 4, y + dy, 26), (x + 144, y + dy + 10, z - 10))
    kit.box(bm, (x + 148, y + 14, z - 4), (x + 156, y + 62, z + 18))
    kit.finish("drive_tray.standoffs", bm, part)


def mains_filter(root) -> None:
    """The mains' way in on the back wall: the interference filter's can, its terminals, and the
    cord's grommet through the wall."""
    part = kit.empty("mains_filter", root)
    bm = bmesh.new()
    kit.rbox(bm, (520, 4, 214), (576, 40, 292), 6, 3, "y")
    kit.box(bm, (530, 40, 196), (566, 48, 214))
    for k in range(3):
        kit.cyl(bm, (538 + 10 * k, 44, 196), (538 + 10 * k, 44, 190), 3, 8)
    kit.lathe(bm, (548, -8, 320), "y", [(0, 9), (6, 9), (6, 13), (10, 13), (10, 9), (16, 9), (16, 0)], 16)
    kit.finish("mains_filter.can", bm, part)


def drain(root) -> None:
    """The drain: the pump on the floor at the front with its filter housing, and the bellows
    hose down to it from the tub's sump."""
    part = kit.empty("drain", root)
    bm = bmesh.new()
    kit.lathe(bm, (510, 520, 66), "y", [(0, 0), (0, 30), (50, 30), (54, 26), (72, 26), (72, 0)], 24)
    kit.lathe(bm, (510, 520, 66), "y", [(0, 26), (-34, 26), (-40, 20), (-40, 0)], 24)
    kit.cyl(bm, (510, 500, 92), (510, 500, 122), 9, 12)
    kit.finish("drain.pump", bm, part)
    bm = bmesh.new()
    hose = [(0, 15), (0, 19)]
    for k in range(7):
        hose += [(6 + 10 * k, 23), (11 + 10 * k, 19)]
    kit.lathe(bm, (AX + 96, 492, 168), (1, 0, -0.62), hose + [(88, 16)], 16)
    kit.finish("drain.hose", bm, part, sheet=1)
    bm = bmesh.new()
    kit.tube(
        bm,
        [
            (510, 500, 116),
            (510, 420, 116),
            (586, 420, 60),
            (586, 60, 60),
            (586, 22, 100),
            (586, 22, 700),
            (586, -8, 730),
        ],
        11,
        8,
        bend=40,
    )
    for z in (240, 470, 660):
        kit.box(bm, (572, 6, z), (598, 10, z + 14))
    kit.finish("drain.outlet", bm, part)


def inlet_valve(root) -> None:
    """The water's way in, on the back wall under the top: the valve's body, its two coils and the
    threaded inlet through the wall."""
    part = kit.empty("inlet_valve", root)
    bm = bmesh.new()
    kit.rbox(bm, (476, 6, 744), (548, 34, 772), 5, 2, "x")
    for x in (492, 530):
        kit.rbox(bm, (x - 13, 34, 742), (x + 13, 66, 774), 4, 2, "y")
        kit.box(bm, (x - 6, 66, 752), (x + 6, 72, 764))
    kit.lathe(bm, (512, -22, 758), "y", [(0, 0), (0, 15), (20, 15), (20, 19), (28, 19), (28, 0)], 16)
    kit.finish("inlet_valve.body", bm, part)
    bm = bmesh.new()
    kit.tube(bm, [(492, 72, 758), (492, 110, 758), (470, 130, 770), (200, 130, 770)], 7, 6, bend=20)
    kit.tube(bm, [(530, 72, 758), (530, 150, 758), (500, 170, 772), (200, 170, 772)], 7, 6, bend=20)
    kit.finish("inlet_valve.hoses", bm, part)


def cables(root) -> None:
    """The harness: the tray to the motor's terminals up the tub's back, the filter down to the
    tray, and the cord in to the filter."""
    part = kit.empty("cables", root)
    x, y, z = BOARD
    runs = [
        [
            (x + 152, y + 30, z + 8),
            (572, y + 30, z + 8),
            (572, 12, z + 8),
            (572, 12, 540),
            (451, 12, 540),
            (451, 154, 540),
        ]
        + [(451, 154, 511)],
        [(548, 44, 190), (548, 44, 130), (x + 152, y + 50, 130), (x + 152, y + 50, z + 12)],
        [(548, 8, 320), (548, 22, 320), (548, 22, 292)],
    ]
    bm = bmesh.new()
    for run in runs:
        kit.tube(bm, run, 3.2, 6, bend=12)
    kit.finish("cables.harness", bm, part)


def build(root) -> None:
    for make in (cabinet, worktop, fascia, door, tub, drum, counterweight, motor):
        make(root)
    for make in (suspension, drive_tray, mains_filter, drain, inlet_valve, cables):
        make(root)


kh.run(build, "WASHING_MACHINE", PARTS, POINTS, (W, D, H), Path(__file__).name)
