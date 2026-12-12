"""The electric car, modelled at the detail a service manual draws: a generic saloon, no maker's
shape. Its nose is at +x towards the page's viewer, its drive unit on the rear axle and its pack
under the floor. The near side is cut away between its pillars, from the sill to the roof rail, so
the pack, the inverter and the drive unit are seen through the opening; the drive unit itself is
modelled in car_drive.py. In millimetres, z up, the wheels standing on the ground.

    blender -b --factory-startup -P tools/model3d/car.py -- \
        --out web/src/model/assets/car.glb --points web/src/model/assets/car.ts
"""

from __future__ import annotations

import sys
from math import pi, radians, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bmesh
import car_drive
import kit
import kit_move as km

L, WD = 4500.0, 1850.0
YC = WD / 2
WHEELS = (800.0, 3650.0)  # the axles, along the car
RW, ARCH, TRACK = 340.0, 395.0, 190.0  # the wheel's radius, the arch's, the tyre's middle from the side
ROOF = 690.0  # half the roof's width
PARTS = ["body", "trim", "wheels", "brakes", *car_drive.PARTS]

top = km.curve([(0, 880), (200, 955), (520, 1000), (900, 1120), (1500, 1370), (2100, 1440), (2700, 1420)]
               + [(3300, 1000), (3520, 925), (4000, 860), (4400, 780), (4500, 720)])  # fmt: skip
belt = km.curve([(0, 880), (700, 935), (2000, 960), (3400, 905), (4500, 730)])
floor = km.curve([(0, 340), (300, 230), (4200, 230), (4500, 330)])
half = km.curve([(0, 850), (420, 925), (4080, 925), (4500, 835)])


def knots(x: float) -> list[tuple[float, float]]:
    """Half a section at x, bottom middle to roof middle, as (out from the middle, height)."""
    end = min(x, L - x)
    hw = half(x) - (230 if x > L / 2 else 150) * max(0.0, 1 - end / 620) ** 2
    zb, zt, zs = floor(x), top(x), belt(x)
    g = max(zt - zs, 0.0)
    rw = hw - 60 - (hw - 60 - ROOF) * min(1.0, g / 300)
    low = [(0, zb), (hw - 270, zb), (hw - 150, zb + 4), (hw - 25, zb + 50), (hw, (zb + zs) / 2), (hw - 12, zs)]
    return [*low, (hw - 70, zs + min(g, 30)), (rw, zt - min(g * 0.25, 60)), (rw * 0.55, zt - 3), (0, zt)]


def skin(x: float, t: float, side: int = 1, off: float = 0.0) -> tuple[float, float, float]:
    """The body's skin at x and at `t` along the section's knots (0 the floor's middle, 9 the
    roof's), on the near side or the far one; `off` stands the point off the skin."""
    ks = knots(x)
    idx = list(range(len(ks)))
    out = min(km.curve(list(zip(idx, [k[0] for k in ks], strict=True)))(t), max(k[0] for k in ks))
    z = km.curve(list(zip(idx, [k[1] for k in ks], strict=True)))(t)
    end = min(x, L - x)
    inset = 110 - sqrt(max(0.0, 110**2 - max(0.0, 110 - end) ** 2))
    mid = (floor(x) + top(x)) / 2
    out, z = max(0.0, out - inset), z - inset * (1 if z > mid else -1) * min(1.0, abs(z - mid) / 200)
    grow = 1 + off / max(1.0, sqrt(out**2 + (z - mid) ** 2))
    return (x, YC + side * out * grow, mid + (z - mid) * grow)


def ring(x: float, n: int = 24) -> list[tuple]:
    """A whole section at x: up the near side and down the far one."""
    ts = [9 * k / (n - 1) for k in range(n)]
    return [skin(x, t) for t in ts] + [skin(x, t, -1) for t in reversed(ts[1:-1])]


def body(root) -> None:
    """The body shell, its wheel arches cut and its near side opened between the pillars."""
    part = kit.empty("body", root)
    xs = [0, 12, 40, 110, *range(200, 4400, 100), 4390, 4460, 4488, L]
    ob = km.mesh("body.shell", part, lambda bm: km.loft(bm, [ring(x) for x in xs]))
    kit.thicken(ob, 18)
    door = [(1260, 150), (3140, 150), (3140, 930), (2760, 1320), (1600, 1300), (1300, 1200), (800, 1010)]
    door += [(800, 800), (1260, 800)]
    cutters = [kit.solid(lambda b: km.prism(b, door, 1330, 1950))]
    for x in WHEELS:
        cutters.append(kit.solid(lambda b, x=x: kit.cyl(b, (x, WD - 330, RW), (x, WD + 60, RW), ARCH, 48)))
        cutters.append(kit.solid(lambda b, x=x: kit.cyl(b, (x, -60, RW), (x, 330, RW), ARCH, 48)))
    km.cut_all(ob, cutters)
    km.mesh("body.mirror", part, lambda bm: kit.rbox(bm, (3170, WD - 12, 960), (3290, WD + 150, 1060), 40, 3, "y"))


def run(bm, x0: float, x1: float, t: float, side: int = 1, n: int = 16) -> None:
    """A line along the skin at one height of the section."""
    kit.wire(bm, [skin(x0 + (x1 - x0) * k / n, t, side, 5) for k in range(n + 1)])


def across(bm, x: float, t0: float, t1: float, sides=(1, -1), n: int = 8) -> None:
    """A line across the skin at one place along the car, on each side named."""
    for s in sides:
        kit.wire(bm, [skin(x, t0 + (t1 - t0) * k / n, s, 5) for k in range(n + 1)])


def trim(root) -> None:
    """What is laid on the body: the screens' edges, the shoulder's crease, the bonnet's shut
    line, the roof's glass, the lamps, the intake and the plate on the nose, the charge flap."""
    part = kit.empty("trim", root)

    def glass(bm) -> None:
        for lo, hi in ((2760, 3330), (930, 1500)):
            for s in (1, -1):
                run(bm, lo, hi, 7.1, s, 8)
            across(bm, lo, 7.1, 9)
            across(bm, hi, 7.1, 9)
        for x0, x1, t in ((1700, 2620, 8.2),):
            for s in (1, -1):
                run(bm, x0, x1, t, s, 6)
            across(bm, x0, t, 9)
            across(bm, x1, t, 9)
        for x0, x1 in ((300, 1240), (3160, 4250)):
            run(bm, x0, x1, 5.0)
        run(bm, 300, 4250, 5.0, -1, 24)

    km.mesh("trim.glass", part, glass)

    def panels(bm) -> None:
        for s in (1, -1):
            run(bm, 3400, 4330, 7.6, s, 8)
            box = [(4290, 5.15), (4440, 5.15), (4440, 6.3), (4290, 6.3)]
            kit.wire(bm, [skin(x, t, s, 5) for x, t in box], closed=True)
        across(bm, 4330, 7.6, 9)
        across(bm, 3400, 7.6, 9)
        flap = [(1020, 4.25), (1130, 4.25), (1130, 4.75), (1020, 4.75)]
        kit.wire(bm, [skin(x, t, 1, 5) for x, t in flap], closed=True)
        for y0, y1, z0, z1 in ((560, 1290, 452, 512), (790, 1060, 532, 596)):
            kit.wire(bm, [(L + 4, y0, z0), (L + 4, y1, z0), (L + 4, y1, z1), (L + 4, y0, z1)], closed=True)
        for z in (472, 492):
            kit.wire(bm, [(L + 4, 580, z), (L + 4, 1270, z)])

    km.mesh("trim.panels", part, panels, tier="fine")


def wheel(tyres, rims, discs, x: float, y: float, out: int) -> None:
    """A wheel on its axle: the tyre with its grooves, the rim with its five twin spokes and its
    nuts, and behind the spokes the brake's disc and its caliper. `out` is the way it faces."""
    f = km.Frame((x, y, RW), "y")
    wall = [(-100, 236), (-112, 262), (-112, 312), (-100, 334), (-84, RW), (84, RW), (100, 334), (112, 312)]
    km.sweep(tyres[0], f, [*wall, (112, 262), (100, 236), (100, 228), (-100, 228), (-100, 236)], 40)
    for a in (-48, 0, 48):
        kit.wire(tyres[1], [tuple(f.p(a, RW + 0.6, t)) for t in km.angles(km.FULL, 40)], closed=True)
    for k in range(30):
        t = 2 * pi * k / 30
        kit.wire(tyres[1], [tuple(f.p(out * 70, RW + 0.6, t)), tuple(f.p(out * 104, 331, t + 0.05))])
    km.ring(rims, f, (-98, 98), (222, 230), 40)
    km.sweep(rims, f, [(out * 62, 0), (out * 62, 64), (out * 86, 58), (out * 92, 30), (out * 92, 0)], 20)
    km.bolts(rims, f, out * 88, (40, 5, 0), (16, out * 8))
    for k in range(5):
        for d in (-0.13, 0.13):
            t = pi / 2 + 2 * pi * k / 5 + d
            km.block(rims, f.matrix(out * 76, 142, t + d * 0.9), (166, 20, 16))
    km.ring(discs, f, (-out * 34, -out * 8), (72, 168), 32)
    km.ring(discs, f, (-out * 34, out * 20), (40, 72), 20)
    km.block(discs, f.matrix(-out * 21, 150, radians(35)), (62, 112, 64), 10)


def wheels(root) -> None:
    part, stop = kit.empty("wheels", root), kit.empty("brakes", root)
    tyres, rims, discs = (bmesh.new(), bmesh.new()), bmesh.new(), bmesh.new()
    for x in WHEELS:
        wheel(tyres, rims, discs, x, WD - TRACK, 1)
        wheel(tyres, rims, discs, x, TRACK, -1)
    kit.finish("wheels.tyres", tyres[0], part)
    kit.finish("wheels.tread", tyres[1], part, tier="fine")
    kit.finish("wheels.rims", rims, part)
    kit.finish("brakes.discs", discs, stop)


def build():
    kit.reset()
    root = kit.empty("car")
    for make in (body, trim, wheels):
        make(root)
    car_drive.build(root)
    for name, p in car_drive.POINTS.items():
        kit.empty(name, root, p)
    return root


km.run(Path(__file__).name, "CAR", build, PARTS, list(car_drive.POINTS), ((0, 0, 0), (L, WD, 1440)))
