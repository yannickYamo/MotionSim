"""The parts the moving products' models share, beside the kit: turned parts cut open on a sector,
toothed rings, a motor's stator with its coils and its rotor's magnets, bearings, screws, lofted
skins and a clay picture framed on a box.

Every turned part is set out in its own frame: `a` along its axis, `r` out from it and an angle
`t` from the frame's first cross axis towards its second. The quarter between 0 and 90 degrees is
the one turned to the page's viewer, for an axis along x, y or z alike: a part cut open is swept
from `CUT` round to a full turn.
"""

from __future__ import annotations

import sys
from math import cos, pi, sin
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
import kit

V = tuple[float, float, float]
Pair = tuple[float, float]
FULL = (0.0, 2 * pi)
CUT = (pi / 2, 2 * pi)  # what is left of a turned part with the viewer's quarter cut away
HALF = (3 * pi / 4, 7 * pi / 4)  # what is left with the viewer's half cut away

CROSS = {"x": ((0, 1, 0), (0, 0, 1)), "y": ((1, 0, 0), (0, 0, 1)), "z": ((1, 0, 0), (0, 1, 0))}
ALONG = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}


class Frame:
    """A turned part's frame: a point on its axis and the axis's name."""

    def __init__(self, at: V, axis: str) -> None:
        self.o = Vector(at)
        self.w = Vector(ALONG[axis])
        self.u, self.v = (Vector(c) for c in CROSS[axis])

    def p(self, a: float, r: float, t: float) -> Vector:
        return self.o + a * self.w + r * (cos(t) * self.u + sin(t) * self.v)

    def matrix(self, a: float, r: float, t: float) -> Matrix:
        """A turn and a move that lay x outward at the angle, y round the axis and z along it."""
        out = cos(t) * self.u + sin(t) * self.v
        m = Matrix((out, self.w.cross(out), self.w)).transposed().to_4x4()
        m.translation = self.p(a, r, t)
        return m


def angles(span: tuple[float, float], n: int) -> list[float]:
    """`n` steps round the span: a full turn leaves its last point to its first."""
    whole = abs(span[1] - span[0] - 2 * pi) < 1e-6
    steps = n if whole else max(2, round(n * (span[1] - span[0]) / (2 * pi)))
    return [span[0] + (span[1] - span[0]) * k / steps for k in range(steps if whole else steps + 1)]


def sweep(bm, f: Frame, profile: list[tuple[float, float]], n: int = 32, span=FULL) -> None:
    """A profile of (a, r) turned round the frame's axis over the span. A profile that returns to
    its start is a ring's section; over less than a full turn its two ends are closed by it."""
    whole = abs(span[1] - span[0] - 2 * pi) < 1e-6
    closed = profile[0] == profile[-1]
    pts = profile[:-1] if closed else profile
    cols, on_axis = [], {}
    for t in angles(span, n):
        col = []
        for i, (a, r) in enumerate(pts):
            if r <= 1e-6 and i not in on_axis:
                on_axis[i] = bm.verts.new(f.p(a, 0, 0))
            col.append(on_axis[i] if r <= 1e-6 else bm.verts.new(f.p(a, r, t)))
        cols.append(col)
    m = len(pts)
    for k in range(len(cols) if whole else len(cols) - 1):
        lo, hi = cols[k], cols[(k + 1) % len(cols)]
        for i in range(m if closed else m - 1):
            quad = list(dict.fromkeys([lo[i], lo[(i + 1) % m], hi[(i + 1) % m], hi[i]]))
            if len(quad) > 2:
                bm.faces.new(quad)
    if not whole and (closed or (pts[0][1] <= 1e-6 and pts[-1][1] <= 1e-6)):
        for col in (cols[0], cols[-1]):
            face = list(dict.fromkeys(col))
            if len(face) > 2:
                bm.faces.new(face)


def hatch(bm, f: Frame, profile: list[Pair], span=CUT, pitch: float = 4.0) -> None:
    """Section lines on the two faces a cut leaves on a turned part: its profile hatched at 45
    degrees (the other way with a negative pitch), as a drawing marks what the cut went through."""
    pts = profile[:-1] if profile[0] == profile[-1] else profile
    lean = 1 if pitch > 0 else -1
    reach = [a + lean * r for a, r in pts]
    for t in (span[0] - 0.004, span[1] + 0.004):
        c = min(reach) + abs(pitch) / 2
        while c < max(reach):
            hits = []
            for (a0, r0), (a1, r1) in zip(pts, pts[1:] + pts[:1], strict=True):
                d0, d1 = a0 + lean * r0 - c, a1 + lean * r1 - c
                if (d0 < 0) != (d1 < 0):
                    k = d0 / (d0 - d1)
                    hits.append((a0 + (a1 - a0) * k, r0 + (r1 - r0) * k))
            hits.sort()
            for p, q in zip(hits[0::2], hits[1::2], strict=False):
                kit.wire(bm, [tuple(f.p(*p, t)), tuple(f.p(*q, t))])
            c += abs(pitch)


def box_profile(along: Pair, radii: Pair) -> list[Pair]:
    """A plain ring's section, for its hatching."""
    (a0, a1), (r0, r1) = along, radii
    return [(a0, r0), (a0, r1), (a1, r1), (a1, r0)]


def ring(bm, f: Frame, along: Pair, radii: Pair, n: int = 32, span=FULL) -> None:
    """A plain ring between two radii and between two places along the axis."""
    (a0, a1), (r0, r1) = along, radii
    sweep(bm, f, [(a0, r0), (a0, r1), (a1, r1), (a1, r0), (a0, r0)], n, span)


def band(bm, f: Frame, along: Pair, outer: list, inner: list, whole: bool = True) -> None:
    """A ring between two outlines of (r, t) with as many points each: a gear, a stator's iron."""
    rows = [[bm.verts.new(f.p(a, r, t)) for r, t in line] for a in along for line in (outer, inner)]
    o0, i0, o1, i1 = rows
    n = len(outer)
    for k in range(n if whole else n - 1):
        j = (k + 1) % n
        for quad in ([o0[k], o0[j], o1[j], o1[k]], [i0[k], i0[j], i1[j], i1[k]]):
            bm.faces.new(quad)
        for quad in ([o0[k], o0[j], i0[j], i0[k]], [o1[k], o1[j], i1[j], i1[k]]):
            bm.faces.new(quad)
    if not whole:
        for k in (0, n - 1):
            bm.faces.new([o0[k], o1[k], i1[k], i0[k]])


def toothed(root: float, tip: float, count: int, span=FULL, duty: float = 0.5) -> list[tuple[float, float]]:
    """A toothed outline of (r, t): `count` teeth to a full turn, those inside the span alone."""
    pitch = 2 * pi / count
    out = []
    for k in range(count):
        t = k * pitch
        if t < span[0] - 1e-6 or t + pitch > span[1] + 1e-6:
            continue
        flank = pitch * duty * 0.18
        lo, hi = t + pitch * (1 - duty) / 2, t + pitch * (1 + duty) / 2
        out += [(root, t), (root, lo - flank), (tip, lo + flank), (tip, hi - flank), (root, hi + flank)]
    return [*out, (root, span[1] if span != FULL else 0.0)] if span != FULL else out


def circle_like(outline: list[tuple[float, float]], r: float) -> list[tuple[float, float]]:
    """A plain circle with a point at each of the outline's angles."""
    return [(r, t) for _, t in outline]


def gear(bm, f: Frame, along: Pair, teeth: tuple[float, float, int], bore: float, span=FULL) -> None:
    """A gear from its teeth's root and tip radii and their count: its teeth outward, or inward
    where its bore is the larger radius."""
    line = toothed(*teeth, span)
    band(bm, f, along, line, circle_like(line, bore), span == FULL)


def bolts(bm, f: Frame, a: float, circle: tuple[float, int, float], size: Pair, span=FULL) -> None:
    """Socket-head screws on a circle (its radius, their count, the first one's angle), each of
    `size` (diameter, height), their heads standing off the face at `a`."""
    (r, count, phase), (d, h) = circle, size
    for k in range(count):
        t = phase + 2 * pi * k / count
        if not span[0] - 1e-6 <= t % (2 * pi) <= span[1] + 1e-6:
            continue
        lo, hi = f.p(a, r, t), f.p(a + h, r, t)
        kit.cyl(bm, tuple(lo), tuple(hi), d / 2, 8)
        kit.cyl(bm, tuple(hi - 0.45 * (hi - lo)), tuple(hi + 0.01 * (hi - lo)), d * 0.28, 6)


def block(bm, m: Matrix, size: V, roll: float = 0, seg: int = 2) -> None:
    """A box of `size` about the matrix's own origin, its edges along its x rolled."""
    tmp = bmesh.new()
    verts = bmesh.ops.create_cube(tmp, size=1, matrix=Matrix.Diagonal((*size, 1)))["verts"]
    if roll > 0:
        edges = {e for v in verts for e in v.link_edges if abs((e.verts[0].co - e.verts[1].co).x) > 1e-6}
        bmesh.ops.bevel(tmp, geom=list(edges), offset=roll, segments=seg, profile=0.5, affect="EDGES")
    made = {v: bm.verts.new(m @ v.co) for v in tmp.verts}
    for face in tmp.faces:
        bm.faces.new([made[v] for v in face.verts])
    tmp.free()


def stator(bm, f: Frame, along: Pair, radii: Pair, slots: int, span=FULL) -> None:
    """A stator's iron from `radii` (its back, its air gap): its teeth reach to the gap, inward
    where the gap is the smaller radius, outward for an outer rotor."""
    back, gap = radii
    teeth = toothed(gap + (back - gap) * 0.7, gap, slots, span, 0.42)
    band(bm, f, along, circle_like(teeth, back), teeth, span == FULL)


def coils(bm, f: Frame, along: Pair, radii: Pair, slots: int, span=FULL) -> None:
    """A coil round each tooth of a stator of `radii` (its back, its air gap), `along` its whole
    length with the end windings that stand past the iron."""
    back, gap = radii
    pitch = 2 * pi / slots
    lo, hi = sorted((gap + 0.14 * (back - gap), gap + 0.66 * (back - gap)))
    for k in range(slots):
        t = (k + 0.5) * pitch
        if not span[0] + 0.2 * pitch <= t <= span[1] - 0.2 * pitch and span != FULL:
            continue
        mid = (lo + hi) / 2
        size = (hi - lo, 2 * mid * sin(pitch / 2) * 0.8, along[1] - along[0])
        block(bm, f.matrix((along[0] + along[1]) / 2, mid, t), size, min(size[1], size[2]) * 0.22)


def magnets(bm, f: Frame, along: Pair, radii: Pair, poles: int, span=FULL) -> None:
    """Arc magnets on a rotor between two radii, a gap between each and the next."""
    pitch = 2 * pi / poles
    for k in range(poles):
        t0, t1 = (k + 0.08) * pitch, (k + 0.92) * pitch
        if span != FULL and (t0 < span[0] - 1e-6 or t1 > span[1] + 1e-6):
            continue
        ring(bm, f, along, radii, 48, (t0, t1))


def ball(bm, c: Vector, r: float) -> None:
    bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=5, radius=r, matrix=Matrix.Translation(c))


def bearing(bm, f: Frame, a: float, radii: Pair, w: float, span=FULL) -> None:
    """A ball bearing between two radii, `w` wide and centred at `a`: its races and its balls."""
    r0, r1 = radii
    mid, rb = (r0 + r1) / 2, min((r1 - r0) * 0.3, w * 0.36)
    ring(bm, f, (a - w / 2, a + w / 2), (r0, mid - rb * 0.55), 32, span)
    ring(bm, f, (a - w / 2, a + w / 2), (mid + rb * 0.55, r1), 32, span)
    balls = max(7, round(2 * pi * mid / (rb * 4.4)))
    for k in range(balls):
        t = 2 * pi * (k + 0.5) / balls
        if span == FULL or span[0] + 0.1 <= t <= span[1] - 0.1:
            ball(bm, f.p(a, mid, t), rb)


def loft(bm, rings: list[list[V]], caps: bool = True, closed: bool = True) -> None:
    """A skin through sections of as many points each, each section a closed loop."""
    vs = [[bm.verts.new(p) for p in ring_] for ring_ in rings]
    n = len(vs[0])
    for lo, hi in zip(vs, vs[1:], strict=False):
        for k in range(n if closed else n - 1):
            j = (k + 1) % n
            bm.faces.new([lo[k], lo[j], hi[j], hi[k]])
    if caps:
        bm.faces.new(vs[0])
        bm.faces.new(vs[-1])


def oval(c: V, across: V, up: V, size: Pair, n: int = 16, power: float = 2.0) -> list[V]:
    """A section about `c`: a superellipse of `size` (half its width, half its height) on two directions."""
    cv, av, uv = Vector(c), Vector(across), Vector(up)
    out = []
    for k in range(n):
        t = 2 * pi * k / n
        x = (abs(cos(t)) ** (2 / power)) * (1 if cos(t) >= 0 else -1)
        y = (abs(sin(t)) ** (2 / power)) * (1 if sin(t) >= 0 else -1)
        out.append(tuple(cv + av * (size[0] * x) + uv * (size[1] * y)))
    return out


def curve(knots: list[tuple[float, float]]):
    """A smooth curve through (x, value) knots, read at any x: a cubic between each two knots."""
    xs, ys = [k[0] for k in knots], [k[1] for k in knots]
    n = len(xs)
    slope = [
        (ys[min(i + 1, n - 1)] - ys[max(i - 1, 0)]) / (xs[min(i + 1, n - 1)] - xs[max(i - 1, 0)]) for i in range(n)
    ]

    def read(x: float) -> float:
        i = max(0, min(n - 2, sum(1 for v in xs[1:-1] if v <= x)))
        h = xs[i + 1] - xs[i]
        t = max(0.0, min(1.0, (x - xs[i]) / h))
        a, b = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t
        return a * ys[i] + b * h * slope[i] + (1 - a) * ys[i + 1] + (t**3 - t**2) * h * slope[i + 1]

    return read


def prism(bm, outline: list[tuple[float, float]], lo: float, hi: float, axis: str = "y") -> None:
    """An outline in the plane across a world axis, drawn out along it from `lo` to `hi`."""
    put = {"x": lambda p, a: (a, *p), "y": lambda p, a: (p[0], a, p[1]), "z": lambda p, a: (*p, a)}[axis]
    loft(bm, [[put(p, a) for p in outline] for a in (lo, hi)])


def cut_all(ob, cutters: list) -> None:
    """Every cutter taken out of the object, and the cutters dropped."""
    for c in cutters:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*cutters)


def mesh(name: str, part, build, **props):
    """A mesh built by `build(bm)` under its part."""
    bm = bmesh.new()
    build(bm)
    return kit.finish(name, bm, part, **props)


def preview(out: Path, lo: V, hi: V, px: tuple[int, int] = (1400, 1000)) -> None:
    """A clay picture of the box from the page's own isometric view, to check the geometry by eye."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 6
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = px
    mid = (Vector(lo) + Vector(hi)) / 2
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = (Vector(hi) - Vector(lo)).length * 1.05
    cam.data.clip_end = 100000
    cam.location = mid + Vector((1, 1, 1)) * 6000
    cam.rotation_euler = (mid - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    for name, energy, at in (("key", 3.0, (0.3, 1, 1.2)), ("fill", 1.4, (1.4, 0.2, 0.5))):
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.energy = energy
        sun.rotation_euler = Vector(at).to_track_quat("Z", "Y").to_euler()
        scene.collection.objects.link(sun)
    scene.world = bpy.data.worlds.new("w")
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)


def run(script: str, name: str, build, parts: list[str], points: list[str], box: tuple[V, V]) -> None:
    """A model's script from its command line: built, checked, exported, its points written."""
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--points")
    ap.add_argument("--preview")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    root = build()
    checked = kit.validate(root, parts, points)
    size = kit.export(root, Path(args.out).resolve())
    if args.points:
        kit.write_points(Path(args.points), name, script, kit.points_of(root, points))
    if args.preview:
        preview(Path(args.preview).resolve(), *box)
    kit.report(status="exported", file=args.out, bytes=size, **checked)
