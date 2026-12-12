"""What the home's products and the plain drive are modelled with, over the shared kit: a sheet
cut open, a turned part, a coil spring, a row of bolt heads, a motor's toothed stator with its
coils, and the one way a model's script is run.
"""

from __future__ import annotations

import argparse
import sys
from math import acos, atan2, cos, hypot, pi, radians, sin
from pathlib import Path

import bmesh
import kit
from mathutils import Matrix, Vector

V = tuple[float, float, float]


def open_ends(bm: bmesh.types.BMesh, axis: str = "z", up: bool = True, down: bool = True) -> None:
    """A box's two faces across `axis` taken off: its walls alone, to be given a sheet's thickness."""
    k = "xyz".index(axis)
    bm.normal_update()
    gone = [f for f in bm.faces if (up and f.normal[k] > 0.9) or (down and f.normal[k] < -0.9)]
    bmesh.ops.delete(bm, geom=gone, context="FACES")


def turned(bm: bmesh.types.BMesh, verts: list, cent: V, axis: str, deg: float) -> None:
    """The vertices turned about an axis through `cent`."""
    bmesh.ops.rotate(bm, verts=verts, cent=cent, matrix=Matrix.Rotation(radians(deg), 3, axis.upper()))


def added(bm: bmesh.types.BMesh, build) -> list:
    """The vertices `build` adds to the mesh: what a turn or a move is then given."""
    before = set(bm.verts)
    build()
    return [v for v in bm.verts if v not in before]


def carve(name: str, bm: bmesh.types.BMesh, part, cutters: list, thick: float = 0, **props: object):
    """The mesh under its part, given a sheet's thickness where one is named, with each cutter's
    volume taken out of it. A cutter is a function that builds its solid."""
    ob = kit.finish(name, bm, part, **props)
    if thick:
        kit.thicken(ob, thick)
    solids = [kit.solid(c) for c in cutters]
    for c in solids:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*solids)
    return ob


def on_ring(c: V, axis: str, r: float, deg: float) -> V:
    """A point at `deg` on a circle of radius `r` about `axis` through `c`."""
    t = radians(deg)
    a, b = r * cos(t), r * sin(t)
    if axis == "y":
        return (c[0] + a, c[1], c[2] + b)
    if axis == "x":
        return (c[0], c[1] + a, c[2] + b)
    return (c[0] + a, c[1] + b, c[2])


def ring(c: V, axis: str, r: float, n: int = 32) -> list[V]:
    """A circle's points, for a wire."""
    return [on_ring(c, axis, r, 360 * k / n) for k in range(n)]


def spring(bm: bmesh.types.BMesh, a: V, b: V, r: float, turns: int, wire: float) -> None:
    """A coil spring from `a` to `b`: a straight leg at each end and its turns between them."""
    va, vb = Vector(a), Vector(b)
    d = (vb - va).normalized()
    u = d.orthogonal().normalized()
    v = d.cross(u)
    leg = (vb - va).length * 0.12
    run = (vb - va).length - 2 * leg
    pts = [va]
    steps = turns * 10
    for k in range(steps + 1):
        t = 2 * pi * turns * k / steps
        pts.append(va + d * (leg + run * k / steps) + r * (cos(t) * u + sin(t) * v))
    pts.append(vb)
    kit.tube(bm, [tuple(p) for p in pts], wire, 5)


def bolts(bm: bmesh.types.BMesh, at: list[V], axis: V | str, r: float, h: float) -> None:
    """A hexagon head at each point, standing `h` along `axis`."""
    d = Vector({"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis] if isinstance(axis, str) else axis)
    for p in at:
        kit.cyl(bm, p, tuple(Vector(p) + d.normalized() * h), r, 6)


def prism(bm: bmesh.types.BMesh, a: list[V], b: list[V]) -> None:
    """A solid between two outlines of as many points: a rib, a lifter, a wedge."""
    va, vb = [bm.verts.new(p) for p in a], [bm.verts.new(p) for p in b]
    n = len(a)
    for k in range(n):
        j = (k + 1) % n
        bm.faces.new([va[k], va[j], vb[j], vb[k]])
    bm.faces.new(va)
    bm.faces.new(vb)


def stator(bm: bmesh.types.BMesh, c: V, axis: str, radii: tuple[float, float, float], deep: float, teeth: int) -> None:
    """A stator's core about `axis` from `c`, `deep` along it: its yoke between the first two
    radii, and `teeth` teeth from the yoke to the third (outward where that is the larger, inward
    where it is the smaller), each with its shoe."""
    lo, hi, tip = radii
    kit.lathe(bm, c, axis, [(0, lo), (0, hi), (deep, hi), (deep, lo), (0, lo)], 48)
    out = tip > hi
    root, shoe = (hi - 1, tip - 4) if out else (lo + 1, tip + 4)
    wide = 2 * pi * (root if out else tip) / teeth
    for k in range(teeth):

        def tooth() -> None:
            kit.box(bm, (min(root, shoe), -wide * 0.2, 2), (max(root, shoe), wide * 0.2, deep - 2))
            kit.box(bm, (min(shoe, tip), -wide * 0.38, 2), (max(shoe, tip), wide * 0.38, deep - 2))

        place(bm, added(bm, tooth), c, axis, 360 * k / teeth)


def coils(bm: bmesh.types.BMesh, c: V, axis: str, span: tuple[float, float], deep: float, n: int) -> None:
    """A coil round each of `n` teeth: a rounded block between two radii, standing past the core's
    two faces as an end winding does."""
    lo, hi = min(span), max(span)
    wide = 2 * pi * lo / n * 0.64

    def coil() -> None:
        kit.rbox(bm, (lo, -wide / 2, -5), (hi, wide / 2, deep + 5), min(wide, deep) * 0.22, 2, "x")

    for k in range(n):
        place(bm, added(bm, coil), c, axis, 360 * k / n)


def place(bm: bmesh.types.BMesh, verts: list, c: V, axis: str, deg: float) -> None:
    """Vertices built about the kit's own z (x outward) laid about `axis` through `c`, at `deg` round it."""
    m = Matrix.Translation(c) @ kit.turn(axis) @ Matrix.Rotation(radians(deg), 4, "Z")
    bmesh.ops.transform(bm, matrix=m, verts=verts)


def run(build, name: str, parts: list[str], points: dict[str, V], size: V, script: str) -> None:
    """A model's script run: built, checked, exported, its points written, a preview where asked."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--points")
    ap.add_argument("--preview")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    kit.reset()
    root = kit.empty(name.lower())
    build(root)
    for point, at in points.items():
        kit.empty(point, root, at)
    checked = kit.validate(root, parts, list(points))
    size_b = kit.export(root, Path(args.out).resolve())
    if args.points:
        kit.write_points(Path(args.points), name, script, kit.points_of(root, list(points)))
    if args.preview:
        kit.preview(Path(args.preview).resolve(), size)
    kit.report(status="exported", file=args.out, bytes=size_b, **checked)


def clear_lathe(bm: bmesh.types.BMesh, at: V, axis: V, profile: list[tuple[float, float]], n: int = 40) -> None:
    """A clear turned part (a dust bin, a sight glass), as wires alone so what is inside it is
    seen: a ring at each station of its profile, and the two lines of its outline as the page's
    one view (from +x, +y, +z) sees them."""
    m = Matrix.Translation(at) @ kit.turn(axis)
    d = Vector(axis).normalized()
    u, w = (m.to_3x3() @ Vector(e) for e in ((1, 0, 0), (0, 1, 0)))
    view = Vector((1, 1, 1)).normalized()
    a, b, c = u.dot(view), w.dot(view), d.dot(view)
    sides: list[list[Vector]] = [[], []]
    for i, (t, r) in enumerate(profile):
        centre = Vector(at) + d * t
        kit.wire(
            bm, [tuple(centre + r * (cos(2 * pi * k / n) * u + sin(2 * pi * k / n) * w)) for k in range(n)], closed=True
        )
        (t0, r0), (t1, r1) = profile[max(i - 1, 0)], profile[min(i + 1, len(profile) - 1)]
        lean = (r1 - r0) / (t1 - t0) * c / hypot(a, b)
        if abs(lean) >= 1:
            continue
        mid, half = atan2(b, a), acos(lean)
        for side, turn_ in zip(sides, (mid + half, mid - half), strict=False):
            side.append(centre + r * (cos(turn_) * u + sin(turn_) * w))
    for side in sides:
        if len(side) > 1:
            kit.wire(bm, [tuple(p) for p in side])
