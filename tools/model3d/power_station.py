"""The portable power station, modelled at the detail a service manual draws: its case cut away
on the viewer's corner and through its side over the inverter board and the cells under it, its
carrying handle, its front panel with the display, the outlets and the ports, its vents and feet,
and the folding solar panel standing behind it. A generic station, no maker's shape. In
millimetres, x across the front, y from the back to the front, z up.

    blender -b --factory-startup -P tools/model3d/power_station.py -- \
        --out web/src/model/assets/power-station.glb --points web/src/model/assets/power-station.ts
"""

from __future__ import annotations

import sys
from pathlib import Path

import bmesh
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
import kit
import kit_energy as ke

W, D, H = 320.0, 210.0, 240.0
BOARD = (20.0, 25.0, 108.0)  # the inverter board's low corner, on its standoffs over the cells
LEAVES = [-170.0 + 190 * k for k in range(4)]  # each leaf's low edge in x: 180 wide, 342 up its lean
PARTS = ["case", "handle", "panel", "frame", "cells", "folding_panel"]
POINTS = {
    "board_anchor": BOARD,
    "pack_terminal": (160.0, 60.0, 92.0),
    "solar_terminal": (363.0, -138.0, 34.0),
}
# A leaf's own frame: x along its foot, s up its face from the ground, and out of its face.
LEAN = Matrix(((1, 0, 0, 0), (0, -90 / 342, 330 / 342, -150), (0, 330 / 342, 90 / 342, 0), (0, 0, 0, 1)))


def case(root) -> None:
    """The case as a shell 4 thick, its corners rolled: cut away from top to floor on the viewer's
    corner, and through the lower side where the cells' end shows; its feet, its side vents."""
    part = kit.empty("case", root)
    bm = bmesh.new()
    ke.rbx(bm, (0, 0, 6), (W, D, H), 26, "z", 4)
    ob = kit.finish("case.shell", bm, part)
    kit.thicken(ob, 4)
    cutters = [
        kit.solid(lambda b: ke.bx(b, (150, 118, 12), (W + 20, D + 20, H + 20))),
        kit.solid(lambda b: ke.bx(b, (W - 10, 34, 14), (W + 20, 119, 126))),
    ]
    for c in cutters:
        kit.cut(ob, c)
    kit.bake(ob)
    kit.drop(*cutters)

    def feet(bm: bmesh.types.BMesh) -> None:
        for x in (22, W - 72):
            for y in (18, D - 48):
                ke.rbx(bm, (x, y, 0), (x + 50, y + 30, 6), 8, "z", 2)

    ke.mesh(part, "case.feet", feet)
    ke.mesh(part, "case.vents", lambda b: ke.ribs(b, (W, 36, 140), (W + 2, 112, 222), 8), tier="fine")
    ke.mesh(part, "case.lid_ribs", lambda b: ke.ribs(b, (30, 20, H), (290, 80, H + 1.5), 5, "y", 0.3), tier="fine")


def handle(root) -> None:
    """The carrying handle: one round bar arched over the lid from post to post, its grip thicker."""
    part = kit.empty("handle", root)

    def build(bm: bmesh.types.BMesh) -> None:
        kit.tube(bm, [(48, 105, H), (48, 105, 286), (272, 105, 286), (272, 105, H)], 8, 8, bend=30)
        kit.cyl(bm, (104, 105, 286), (216, 105, 286), 11, 12)
        for x in (48, 272):
            kit.cyl(bm, (x, 105, H), (x, 105, H + 10), 15, 12)

    ke.mesh(part, "handle.bar", build)


def panel(root) -> None:
    """The front panel left of the cut: its plate, the display in its bezel, two outlets, the
    ports under them and the power button."""
    part = kit.empty("panel", root)

    def build(bm: bmesh.types.BMesh) -> None:
        ke.rbx(bm, (28, D, 30), (146, D + 1.5, 224), 8, "y", 2)
        ke.bx(bm, (34, D + 1.5, 150), (140, D + 4, 216))
        ke.bx(bm, (40, D + 4, 156), (134, D + 5, 210))
        for x in (60, 114):
            kit.cyl(bm, (x, D + 1.5, 104), (x, D + 4, 104), 21, 24)
        kit.cyl(bm, (122, D + 1.5, 52), (122, D + 4.5, 52), 10, 16)
        kit.cyl(bm, (87, D + 1.5, 136), (87, D + 4, 136), 6, 12)

    ke.mesh(part, "panel.plate", build)

    def small(bm: bmesh.types.BMesh) -> None:
        for x in (60, 114):
            for dx in (-7, 7):
                ke.bx(bm, (x + dx - 1.5, D + 4, 100), (x + dx + 1.5, D + 4.6, 112))
            kit.cyl(bm, (x, D + 4, 93), (x, D + 4.6, 93), 2.4, 8)
        for k in range(3):
            ke.bx(bm, (38 + 24 * k, D + 1.5, 47), (54 + 24 * k, D + 2.5, 55))
        kit.cyl(bm, (122, D + 4.5, 52), (122, D + 5, 52), 5.5, 10)

    ke.mesh(part, "panel.small", small, tier="fine")


def frame(root) -> None:
    """What holds the board over the cells: its four standoffs from the floor."""
    part = kit.empty("frame", root)

    def build(bm: bmesh.types.BMesh) -> None:
        for dx in (5, 275):
            for dy in (5, 155):
                kit.cyl(bm, (BOARD[0] + dx, BOARD[1] + dy, 10), (BOARD[0] + dx, BOARD[1] + dy, BOARD[2]), 3.5, 8)

    ke.mesh(part, "frame.standoffs", build)


def cells(root) -> None:
    """The pack under the board: sixteen round cells standing in two rows between their two
    holders, the straps that join them in pairs, and the protection board on the pack's front."""
    part = kit.empty("cells", root)
    at = [(36 + 35 * i, 42 + 46 * j) for j in range(2) for i in range(8)]

    def build(bm: bmesh.types.BMesh) -> None:
        for x, y in at:
            kit.cyl(bm, (x, y, 18), (x, y, 86), 10.5, 14)
        for z in (12, 82):
            ke.bx(bm, (20, 20, z), (300, 110, z + 6))
        ke.bx(bm, (60, 110, 26), (260, 113, 78))

    ke.mesh(part, "cells.pack", build)

    def straps(bm: bmesh.types.BMesh) -> None:
        for i in range(8):
            ke.bx(bm, (32 + 35 * i, 42, 88), (40 + 35 * i, 88, 89))

    ke.mesh(part, "cells.straps", straps, tier="fine")


def folding_panel(root) -> None:
    """The folding solar panel leaning on its legs behind the station: four framed leaves with
    their cells, the hinge between each two, two legs, and the junction its lead leaves from."""
    part = kit.empty("folding_panel", root)

    def laid(build):
        def run(bm: bmesh.types.BMesh) -> None:
            build(bm)
            bmesh.ops.transform(bm, matrix=LEAN, verts=list(bm.verts))

        return run

    def leaves(bm: bmesh.types.BMesh) -> None:
        for x in LEAVES:
            ke.rbx(bm, (x, 0, 0), (x + 180, 342, 6), 10, "z", 2)
        for x in LEAVES[1:]:
            ke.bx(bm, (x - 10, 40, 1), (x, 302, 4))
        ke.bx(bm, (LEAVES[2] + 130, 8, 6), (LEAVES[2] + 176, 44, 20))

    ke.mesh(part, "folding_panel.leaves", laid(leaves))

    def lines(bm: bmesh.types.BMesh) -> None:
        for x in LEAVES:
            lo, hi = (x + 12, 14), (x + 168, 328)
            kit.wire(
                bm, [(lo[0], lo[1], 6.5), (hi[0], lo[1], 6.5), (hi[0], hi[1], 6.5), (lo[0], hi[1], 6.5)], closed=True
            )
            kit.wire(bm, [(x + 90, lo[1], 6.5), (x + 90, hi[1], 6.5)])
            for k in range(1, 4):
                s = lo[1] + (hi[1] - lo[1]) * k / 4
                kit.wire(bm, [(lo[0], s, 6.5), (hi[0], s, 6.5)])

    ke.mesh(part, "folding_panel.cells", laid(lines), tier="fine")

    def legs(bm: bmesh.types.BMesh) -> None:
        for x in (LEAVES[0] + 90, LEAVES[-1] + 90):
            top = tuple(LEAN @ Vector((x, 250, 0)))
            kit.tube(bm, [top, (x, -330, 0)], 4, 6)

    ke.mesh(part, "folding_panel.legs", legs)


def build():
    kit.reset()
    root = kit.empty("power_station")
    for make in (case, handle, panel, frame, cells, folding_panel):
        make(root)
    for name, at in POINTS.items():
        kit.empty(name, root, at)
    return root


ke.run(Path(__file__).name, "POWER_STATION", build, PARTS, list(POINTS))
