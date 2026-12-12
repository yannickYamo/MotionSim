"""The modelling kit the product models are built with, in headless Blender (bpy and bmesh).

A product is modelled in millimetres, z up, x across its front and y from its back to its front,
the frame the page draws in. Each named part is an empty under the model's root; its meshes are
the part's children. The page reads a mesh's own properties: `tier` ("fine" for detail lines),
`sheet` (a surface with no thickness, seen from both sides) and `crease` (the angle in degrees
past which an edge between two faces is drawn).

Run by a model's own script: `blender -b --factory-startup -P tools/model3d/<model>.py -- --out <glb>`.
"""

from __future__ import annotations

import json
from math import cos, pi, sin
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

V = tuple[float, float, float]


def reset() -> None:
    """An empty file: nothing of Blender's own scene is exported by mistake."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def turn(axis: V | str) -> Matrix:
    """The turn that lays the kit's own z along `axis`."""
    named = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}
    v = Vector(named[axis] if isinstance(axis, str) else axis).normalized()
    return v.to_track_quat("Z", "Y").to_matrix().to_4x4()


def box(bm: bmesh.types.BMesh, lo: V, hi: V) -> list:
    """A box from corner to corner; its vertices are returned for a bevel."""
    size = [h - a for a, h in zip(lo, hi, strict=False)]
    mid = [(a + h) / 2 for a, h in zip(lo, hi, strict=False)]
    m = Matrix.Translation(mid) @ Matrix.Diagonal((*size, 1))
    return bmesh.ops.create_cube(bm, size=1, matrix=m)["verts"]


def rbox(bm: bmesh.types.BMesh, lo: V, hi: V, r: float, seg: int = 4, along: str = "z") -> None:
    """A box with its edges along one axis rolled to radius `r` (all its edges with `along` "all")."""
    verts = box(bm, lo, hi)
    k = "xyz".find(along)
    edges = {e for v in verts for e in v.link_edges}
    if k >= 0:
        edges = {e for e in edges if abs((e.verts[0].co - e.verts[1].co)[k]) > 1e-6}
    bmesh.ops.bevel(bm, geom=list(edges), offset=r, segments=seg, profile=0.5, affect="EDGES", clamp_overlap=True)


def cyl(bm: bmesh.types.BMesh, a: V, b: V, r: float, n: int = 24, r1: float | None = None) -> None:
    """A closed cylinder (a cone where `r1` differs) from `a` to `b`."""
    va, vb = Vector(a), Vector(b)
    m = Matrix.Translation((va + vb) / 2) @ turn(tuple(vb - va))
    bmesh.ops.create_cone(
        bm, cap_ends=True, segments=n, radius1=r, radius2=r if r1 is None else r1, depth=(vb - va).length, matrix=m
    )


def lathe(bm: bmesh.types.BMesh, at: V, axis: V | str, profile: list[tuple[float, float]], n: int = 32) -> None:
    """A profile of (distance along the axis, radius) turned about the axis from `at`."""
    m = Matrix.Translation(at) @ turn(axis)
    rings = []
    for a, r in profile:
        if r <= 1e-6:
            rings.append([bm.verts.new(m @ Vector((0, 0, a)))])
        else:
            rings.append(
                [bm.verts.new(m @ Vector((r * cos(2 * pi * k / n), r * sin(2 * pi * k / n), a))) for k in range(n)]
            )
    for lo, hi in zip(rings, rings[1:], strict=False):
        if len(lo) == 1 and len(hi) == 1:
            continue
        for k in range(n):
            j = (k + 1) % n
            quad = [lo[k % len(lo)], lo[j % len(lo)], hi[j % len(hi)], hi[k % len(hi)]]
            bm.faces.new(list(dict.fromkeys(quad)))


def fillet(points: list[V], r: float, seg: int = 4) -> list[Vector]:
    """A run of straight lengths with each corner rounded, about radius `r`."""
    pts = [Vector(p) for p in points]
    out = [pts[0]]
    for a, p, b in zip(pts, pts[1:], pts[2:], strict=False):
        d = min(r, (p - a).length / 2, (b - p).length / 2)
        p0, p1 = p + (a - p).normalized() * d, p + (b - p).normalized() * d
        for k in range(seg + 1):
            t = k / seg
            out.append((1 - t) ** 2 * p0 + 2 * t * (1 - t) * p + t**2 * p1)
    out.append(pts[-1])
    return out


def tube(bm: bmesh.types.BMesh, points: list[V], r: float, sides: int = 8, bend: float = 0, caps: bool = True) -> None:
    """A round tube along the points, its corners rounded to about `bend`."""
    path = fillet(points, bend) if bend > 0 else [Vector(p) for p in points]
    tangents = [(path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized() for i in range(len(path))]
    normal = tangents[0].orthogonal().normalized()
    rings = []
    for i, (p, t) in enumerate(zip(path, tangents, strict=False)):
        if i:
            normal = (tangents[i - 1].rotation_difference(t) @ normal).normalized()
        side = t.cross(normal)
        ring = [p + r * (cos(2 * pi * k / sides) * normal + sin(2 * pi * k / sides) * side) for k in range(sides)]
        rings.append([bm.verts.new(q) for q in ring])
    for lo, hi in zip(rings, rings[1:], strict=False):
        for k in range(sides):
            j = (k + 1) % sides
            bm.faces.new([lo[k], lo[j], hi[j], hi[k]])
    if caps:
        bm.faces.new(rings[0])
        bm.faces.new(rings[-1])


def grid(bm: bmesh.types.BMesh, rows: list[list[V]]) -> None:
    """A surface through rows of points (a blade, a shroud): one face between each four."""
    vs = [[bm.verts.new(p) for p in row] for row in rows]
    for lo, hi in zip(vs, vs[1:], strict=False):
        for k in range(len(lo) - 1):
            bm.faces.new([lo[k], lo[k + 1], hi[k + 1], hi[k]])


def wire(bm: bmesh.types.BMesh, points: list[V], closed: bool = False) -> None:
    """A wire through the points, as edges alone: drawn as one line, hiding nothing."""
    vs = [bm.verts.new(p) for p in points]
    for a, b in zip(vs, vs[1:], strict=False):
        bm.edges.new([a, b])
    if closed:
        bm.edges.new([vs[-1], vs[0]])


def empty(name: str, parent: bpy.types.Object | None = None, at: V = (0, 0, 0)) -> bpy.types.Object:
    """A named node: a part's holder, or a point the page places something at."""
    ob = bpy.data.objects.new(name, None)
    ob.location = at
    ob.parent = parent
    ob["managed"] = True
    bpy.context.scene.collection.objects.link(ob)
    return ob


def finish(
    name: str, bm: bmesh.types.BMesh, parent: bpy.types.Object | None = None, **props: object
) -> bpy.types.Object:
    """The mesh as an object under its part, its doubled points joined and its faces turned outward."""
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.01)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.parent = parent
    ob["managed"] = True
    for k, v in props.items():
        ob[k] = v
    bpy.context.scene.collection.objects.link(ob)
    return ob


def solid(build, name: str = "cutter") -> bpy.types.Object:
    """An object built by `build(bm)`: a cutter, or a part before it is cut."""
    bm = bmesh.new()
    build(bm)
    return finish(name, bm)


def thicken(ob: bpy.types.Object, t: float) -> None:
    """A sheet given its thickness, inward."""
    m = ob.modifiers.new("thick", "SOLIDIFY")
    m.thickness = t
    m.offset = -1


def cut(ob: bpy.types.Object, cutter: bpy.types.Object) -> None:
    """The cutter's volume taken out of the object (an exact boolean), baked when `bake` is called."""
    m = ob.modifiers.new("cut", "BOOLEAN")
    m.operation = "DIFFERENCE"
    m.solver = "EXACT"
    m.object = cutter


def bake(ob: bpy.types.Object, flat: float = 0.02) -> None:
    """The object's modifiers made its mesh, and faces left in one plane by a cut joined again."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    ob.modifiers.clear()
    ob.data = me
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.01)
    bmesh.ops.dissolve_limit(bm, angle_limit=flat, verts=list(bm.verts), edges=list(bm.edges))
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(me)
    bm.free()


def drop(*obs: bpy.types.Object) -> None:
    """Cutters done with: never exported."""
    for ob in obs:
        bpy.data.objects.remove(ob, do_unlink=True)


def family(root: bpy.types.Object) -> list[bpy.types.Object]:
    out, stack = [], [root]
    while stack:
        ob = stack.pop()
        out.append(ob)
        stack.extend(ob.children)
    return out


def validate(root: bpy.types.Object, parts: list[str], points: list[str]) -> dict:
    """Every named part there with a mesh under it, every point there; the counts for the report."""
    names = {c.name: c for c in root.children}
    missing = [p for p in parts + points if p not in names]
    hollow = [p for p in parts if p in names and not any(o.type == "MESH" for o in family(names[p]))]
    if missing or hollow:
        raise RuntimeError(f"missing {missing}, without a mesh {hollow}")
    meshes = [o for o in family(root) if o.type == "MESH"]
    return {
        "parts": len(parts),
        "meshes": len(meshes),
        "vertices": sum(len(o.data.vertices) for o in meshes),
        "triangles": sum(len(p.vertices) - 2 for o in meshes for p in o.data.polygons),
        "wire_edges": sum(len(o.data.edges) for o in meshes if not o.data.polygons),
    }


def export(root: bpy.types.Object, out: Path) -> int:
    """The root's hierarchy alone as one GLB: positions only, no materials, wires as lines."""
    bpy.ops.object.select_all(action="DESELECT")
    for ob in family(root):
        ob.select_set(True)
    bpy.context.view_layer.objects.active = root
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_extras=True,
        export_normals=False,
        export_texcoords=False,
        export_materials="NONE",
        use_mesh_edges=True,
        export_animations=False,
        export_skins=False,
        export_morph=False,
        export_cameras=False,
        export_lights=False,
        export_draco_mesh_compression_enable=False,
    )
    return out.stat().st_size


def points_of(root: bpy.types.Object, names: list[str]) -> dict[str, list[float]]:
    """The named points, in the model's millimetres, for the page's own placing."""
    by = {c.name: c for c in root.children}
    return {n: [round(v, 3) for v in by[n].location] for n in names}


def write_points(out: Path, name: str, script: str, points: dict[str, list[float]]) -> None:
    """The named points as a module the page's code reads: where the board sits, where a cable ends."""
    rows = "".join(f"  {k}: [{', '.join(f'{v:g}' for v in p)}],\n" for k, p in points.items())
    head = f"// Written by tools/model3d/{script} with the model: its named points, in millimetres.\n"
    kind = "Record<string, [number, number, number]>"
    out.write_text(f"{head}export const {name}: {kind} = {{\n{rows}}};\n")


def preview(out: Path, size: V, px: tuple[int, int] = (1400, 1000)) -> None:
    """A clay picture from the page's own isometric view, to check the geometry by eye."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = px
    mid = Vector(size) / 2
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(size) * 1.7
    cam.data.clip_end = 100000
    cam.location = mid + Vector((1, 1, 1)) * 3000
    cam.rotation_euler = (mid - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    for name, energy, at in (("key", 3.0, (0.3, 1, 1.2)), ("fill", 1.2, (1.4, 0.2, 0.5))):
        sun = bpy.data.objects.new(name, bpy.data.lights.new(name, "SUN"))
        sun.data.energy = energy
        sun.rotation_euler = Vector(at).to_track_quat("Z", "Y").to_euler()
        scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("w")
    scene.world = world
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)


def report(**what: object) -> None:
    print("MODEL_REPORT " + json.dumps(what))
