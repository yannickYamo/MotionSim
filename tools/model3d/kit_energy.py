"""What the energy products' models share, over the modelling kit: a mesh built in one call, a body
with pockets cut out of it, ribs, fins, bolts, a section's hatching, a wire guard, a conduit with
its saddles, and a frame that lays a unit on a wall whichever side the viewer sees it from.
"""

from __future__ import annotations

from math import cos, pi, sin

import bmesh
import bpy
import kit
from mathutils import Matrix, Vector

V = tuple[float, float, float]


def mesh(part, name: str, build, **props: object) -> bpy.types.Object:
    """A mesh built by `build(bm)`, under its part."""
    bm = bmesh.new()
    build(bm)
    return kit.finish(name, bm, part, **props)


def carved(part, name: str, build, cuts: list[tuple[V, V]], **props: object) -> bpy.types.Object:
    """A body built by `build(bm)` with boxes cut out of it: a pocket, a window, a cut-away."""
    ob = mesh(part, name, build, **props)
    cutters = [kit.solid(lambda b, c=c: bx(b, *c)) for c in cuts]
    for c in cutters:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*cutters)
    return ob


def span(a: V, b: V) -> tuple[V, V]:
    """Two corners in order: the low one and the high one."""
    lo = tuple(min(p, q) for p, q in zip(a, b, strict=False))
    hi = tuple(max(p, q) for p, q in zip(a, b, strict=False))
    return lo, hi


def bx(bm: bmesh.types.BMesh, a: V, b: V) -> list:
    """A box between two corners given in any order."""
    return kit.box(bm, *span(a, b))


def rbx(bm: bmesh.types.BMesh, a: V, b: V, r: float, along: str = "z", seg: int = 3) -> None:
    """A box between two corners in any order, its edges along one axis rolled."""
    kit.rbox(bm, *span(a, b), r, seg, along)


def ribs(bm: bmesh.types.BMesh, a: V, b: V, n: int, axis: str = "z", fill: float = 0.45) -> None:
    """`n` bars stacked along `axis` between two corners: a louvre's slats, a vent's ribs, fins."""
    lo, hi = span(a, b)
    k = "xyz".index(axis)
    pitch = (hi[k] - lo[k]) / n
    for i in range(n):
        p, q = list(lo), list(hi)
        p[k] = lo[k] + pitch * (i + 0.5 - fill / 2)
        q[k] = lo[k] + pitch * (i + 0.5 + fill / 2)
        kit.box(bm, tuple(p), tuple(q))


def bolt(bm: bmesh.types.BMesh, at: V, axis: V, r: float = 7, h: float = 5) -> None:
    """A hexagon bolt head standing on `at` along `axis`."""
    kit.cyl(bm, at, tuple(Vector(at) + Vector(axis).normalized() * h), r, 6)


def gland(bm: bmesh.types.BMesh, at: V, axis: V, r: float = 16, length: float = 55) -> None:
    """A cable gland from `at` along `axis`: its hexagon nut, then its cap."""
    a, d = Vector(at), Vector(axis).normalized()
    kit.cyl(bm, at, tuple(a + d * length * 0.35), r + 5, 6)
    kit.cyl(bm, tuple(a + d * length * 0.35), tuple(a + d * length), r, 12)


def ring(c: V, axis: V | str, r: float, n: int = 40) -> list[V]:
    """A circle's points about `axis` at `c`."""
    m = Matrix.Translation(c) @ kit.turn(axis)
    return [tuple(m @ Vector((r * cos(2 * pi * k / n), r * sin(2 * pi * k / n), 0))) for k in range(n)]


def guard(part, name: str, c: V, axis: V | str, r: float, rings: int = 5) -> None:
    """A fan's wire guard: its rings in the fine tier, its rim and eight spokes a tier over them."""
    m = Matrix.Translation(c) @ kit.turn(axis)

    def fine(bm: bmesh.types.BMesh) -> None:
        for k in range(1, rings + 1):
            kit.wire(bm, ring(c, axis, r * k / (rings + 1)), closed=True)

    def firm(bm: bmesh.types.BMesh) -> None:
        kit.wire(bm, ring(c, axis, r), closed=True)
        for k in range(8):
            t = pi / 8 + pi * k / 4
            hub, rim = Vector((0.16 * r * cos(t), 0.16 * r * sin(t), 0)), Vector((r * cos(t), r * sin(t), 0))
            kit.wire(bm, [tuple(m @ hub), tuple(m @ rim)])

    mesh(part, f"{name}.rings", fine, tier="fine")
    mesh(part, f"{name}.spokes", firm)


def hatch(bm: bmesh.types.BMesh, o: V, u: V, v: V, step: float = 110) -> None:
    """A cut face's hatching: lines at 45 degrees over the rectangle from `o` along `u` and `v`."""
    oo, uu, vv = Vector(o), Vector(u), Vector(v)
    lu, lv = uu.length, vv.length
    s = step
    while s < lu + lv:
        a = oo + uu.normalized() * min(s, lu) + vv.normalized() * max(0.0, s - lu)
        b = oo + uu.normalized() * max(0.0, s - lv) + vv.normalized() * min(s, lv)
        kit.wire(bm, [tuple(a), tuple(b)])
        s += step


def conduit(bm: bmesh.types.BMesh, points: list[V], r: float = 16, every: float = 520) -> None:
    """A conduit along the points, its bends swept, a saddle on each straight length that has room."""
    kit.tube(bm, points, r, 8, bend=2.4 * r)
    for a, b in zip(points, points[1:], strict=False):
        va, vb = Vector(a), Vector(b)
        run = (vb - va).length
        if run < 260:
            continue
        k = max(range(3), key=lambda i: abs((vb - va)[i]))
        n = max(1, round(run / every))
        for i in range(n):
            mid = va.lerp(vb, (i + 0.5) / n)
            half = [r + 5.0] * 3
            half[k] = 11.0
            kit.box(bm, tuple(mid - Vector(half)), tuple(mid + Vector(half)))


class Frame:
    """A unit's own frame on a wall: `u` along the wall from its far side to the side the viewer
    sees, `y` out of the wall, `z` up. `side` is +1 where the viewer sees the unit's +x side."""

    def __init__(self, o: V, width: float, side: int = 1) -> None:
        self.o, self.width, self.side = o, width, side

    def p(self, u: float, y: float, z: float) -> V:
        x = self.o[0] + (u if self.side > 0 else self.width - u)
        return (x, self.o[1] + y, self.o[2] + z)

    def span(self, a: V, b: V) -> tuple[V, V]:
        return span(self.p(*a), self.p(*b))

    def box(self, bm: bmesh.types.BMesh, a: V, b: V) -> list:
        return bx(bm, self.p(*a), self.p(*b))

    def rbox(self, bm: bmesh.types.BMesh, a: V, b: V, r: float, along: str = "z") -> None:
        rbx(bm, self.p(*a), self.p(*b), r, along)

    def ribs(self, bm: bmesh.types.BMesh, a: V, b: V, n: int, axis: str = "z", fill: float = 0.45) -> None:
        ribs(bm, self.p(*a), self.p(*b), n, axis, fill)

    def cyl(self, bm: bmesh.types.BMesh, a: V, b: V, r: float, n: int = 16) -> None:
        kit.cyl(bm, self.p(*a), self.p(*b), r, n)

    def tube(self, bm: bmesh.types.BMesh, points: list[V], r: float, bend: float = 0, sides: int = 6) -> None:
        kit.tube(bm, [self.p(*q) for q in points], r, sides, bend=bend)


def place_all(root: bpy.types.Object, m: Matrix) -> None:
    """The whole model turned and moved by `m`: built in one frame, stood in the product in another."""
    for ob in kit.family(root):
        if ob.type == "MESH":
            ob.data.transform(m)
        elif ob.parent is root and not ob.children:
            ob.location = m @ ob.location


def run(script: str, name: str, build, parts: list[str], points: list[str]) -> None:
    """A model's script from its command line: built, checked, exported, its points written."""
    import argparse
    import sys
    from pathlib import Path

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--points")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    root = build()
    checked = kit.validate(root, parts, points)
    size_b = kit.export(root, Path(args.out).resolve())
    if args.points:
        kit.write_points(Path(args.points), name, script, kit.points_of(root, points))
    kit.report(status="exported", file=args.out, bytes=size_b, **checked)
