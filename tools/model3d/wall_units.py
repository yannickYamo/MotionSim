"""The units a house's energy system hangs on its wall, each modelled at a service manual's
detail and laid in a frame on the wall (kit_energy.Frame), so one model serves a wall seen from
either side: the inverter cut away on the viewer's corner over its boards, the battery tower with
its modules, the meter, the breaker panel, the array's isolator, and the wall's own section.
"""

from __future__ import annotations

import bmesh
import kit
import kit_energy as ke
from kit_energy import Frame

V = tuple[float, float, float]


def wall(root, run: tuple[float, float], face: float, top: float, side: int, behind: float | None = None):
    """The wall's section along `run` and the ground it stands on, 520 before it: 240 thick, cut at
    both ends, the cut faces hatched, its cladding's courses along its face. Cut at `top` too where
    no roof is drawn over it; under a roof (`behind` given), the ground goes on that far behind it."""
    x0, x1 = run
    cut_top = behind is None
    part = kit.empty("wall", root)
    back = face - 240
    ke.mesh(part, "wall.block", lambda b: ke.bx(b, (x0, back, 0), (x1, face, top)))
    ke.mesh(part, "wall.ground", lambda b: ke.bx(b, (x0, back - (behind or 0), -100), (x1, face + 520, 0)))
    near = x1 if side > 0 else x0

    def lines(bm: bmesh.types.BMesh) -> None:
        ke.hatch(bm, (near, back, 0), (0, 240, 0), (0, 0, top))
        if cut_top:
            ke.hatch(bm, (x0, back, top), (x1 - x0, 0, 0), (0, 240, 0))

    ke.mesh(part, "wall.hatch", lines, tier="fine")

    def courses(bm: bmesh.types.BMesh) -> None:
        z = 220.0
        while z < top - 60:
            kit.wire(bm, [(x0, face, z), (x1, face, z)])
            z += 220

    ke.mesh(part, "wall.courses", courses, tier="fine")
    return part


def inverter(root, o: V, side: int, cut_from: float, name: str = "inverter") -> None:
    """The inverter's box, 800 by 260 by 1000 from `o` on the wall: its finned back, its body cut
    away on the viewer's lower corner from `cut_from` across (where its boards stand on the back
    plate), a breaker row and a fan over them, its display and its glands."""
    f = Frame(o, 800, side)
    part = kit.empty(name, root)
    pocket = f.span((cut_from, 46, 40), (830, 290, 720))
    ke.carved(part, f"{name}.body", lambda b: f.rbox(b, (0, 36, 0), (800, 260, 1000), 26, "y"), [pocket])

    def face(bm: bmesh.types.BMesh) -> None:
        f.box(bm, (70, 260, 800), (300, 264, 930))
        f.box(bm, (86, 264, 816), (284, 265.5, 914))
        f.cyl(bm, (480, 260, 865), (480, 265, 865), 17, 16)
        f.box(bm, (-14, 0, 880), (814, 6, 1110))
        for u in (60, 400, 740):
            ke.bolt(bm, f.p(u, 6, 1090), (0, 1, 0), 9)
        for u, r in ((110, 18), (230, 18), (560, 14), (690, 14)):
            ke.gland(bm, f.p(u, 215, 0), (0, 0, -1), r)

    ke.mesh(part, f"{name}.face", face)

    def small(bm: bmesh.types.BMesh) -> None:
        for u in (350, 385, 420):
            f.cyl(bm, (u, 260, 865), (u, 263, 865), 8, 8)
        f.box(bm, (560, 260, 825), (740, 262, 905))
        for u in (22, 778):
            for z in (742, 978):
                ke.bolt(bm, f.p(u, 260, z), (0, 1, 0), 6, 3)
        f.ribs(bm, (800, 90, 770), (805, 230, 960), 7)

    ke.mesh(part, f"{name}.small", small, tier="fine")

    def gear(bm: bmesh.types.BMesh) -> None:
        u0 = cut_from + 70
        f.box(bm, (u0 - 20, 46, 630), (u0 + 180, 52, 660))
        for k in range(4):
            f.box(bm, (u0 + 38 * k, 52, 600), (u0 + 38 * k + 34, 112, 690))
        f.box(bm, (640, 46, 596), (740, 76, 696))

    ke.mesh(part, f"{name}.gear", gear)

    def toggles(bm: bmesh.types.BMesh) -> None:
        u0 = cut_from + 70
        for k in range(4):
            f.box(bm, (u0 + 38 * k + 10, 112, 634), (u0 + 38 * k + 24, 124, 656))

    ke.mesh(part, f"{name}.toggles", toggles, tier="fine")
    ke.guard(part, f"{name}.fan", f.p(690, 77, 646), "y", 42, 3)
    sink = kit.empty(f"{name}_sink", root)
    ke.mesh(sink, f"{name}_sink.fins", lambda b: f.ribs(b, (30, 6, 30), (770, 36, 1064), 19, "x", 0.2), tier="fine")


def battery(root, o: V, side: int, h: float, cutaway: bool, name: str = "battery") -> None:
    """The battery tower, 900 by 300 by `h` on its feet: cut away on the viewer's corner over its
    stacked modules (their handles, terminals and link cables), or shut behind its door."""
    f = Frame(o, 900, side)
    part = kit.empty(name, root)
    top = h - 300
    cuts = [f.span((200, 40, 90), (930, 330, top))] if cutaway else []
    ke.carved(part, f"{name}.body", lambda b: f.rbox(b, (0, 20, 40), (900, 300, h), 22, "z"), cuts)

    def trim(bm: bmesh.types.BMesh) -> None:
        f.box(bm, (60, 0, h - 200), (840, 20, h - 60))
        for u in (40, 720):
            f.box(bm, (u, 40, 0), (u + 140, 290, 40))
        f.box(bm, (60, 300, 520), (140, 305, 650))
        ke.gland(bm, f.p(760, 150, h), (0, 0, 1), 18, 40)
        if not cutaway:
            f.box(bm, (200, 300, 90), (880, 303, top))
            f.box(bm, (840, 303, 560), (856, 318, 760))

    ke.mesh(part, f"{name}.trim", trim)

    def small(bm: bmesh.types.BMesh) -> None:
        f.box(bm, (92, 300, h - 640), (108, 303, h - 380))
        f.box(bm, (92, 305, 570), (108, 314, 600))
        f.box(bm, (60, 300, h - 190), (160, 302, h - 110))
        f.ribs(bm, (300, 300, h - 230), (840, 304, h - 80), 7)
        f.ribs(bm, (900, 80, h - 230), (904, 260, h - 80), 7)

    ke.mesh(part, f"{name}.small", small, tier="fine")
    if cutaway:
        modules(root, f, top, name)


def modules(root, f: Frame, top: float, name: str, n: int = 4) -> None:
    """The battery's modules in the cut: each a block with two handles, its two terminals and its
    status window, linked in series up the stack by a cable from one's terminal to the next's."""
    part = kit.empty(f"{name}_modules", root)
    pitch = (top - 100) / n
    tall = pitch - 20

    def blocks(bm: bmesh.types.BMesh) -> None:
        for k in range(n):
            z = 100 + pitch * k
            f.rbox(bm, (212, 46, z), (888, 288, z + tall), 8, "x")
            for u in (300, 620):
                grip = [(u, 288, z + 0.3 * tall), (u, 314, z + 0.3 * tall), (u, 314, z + 0.7 * tall)]
                f.tube(bm, [*grip, (u, 288, z + 0.7 * tall)], 5, bend=10)
            for zt in (0.28, 0.72):
                f.cyl(bm, (800, 288, z + zt * tall), (800, 302, z + zt * tall), 17, 12)
            if k:
                link = [(800, 302, z - pitch + 0.72 * tall), (800, 322, z - pitch + 0.72 * tall)]
                f.tube(bm, [*link, (800, 322, z + 0.28 * tall), (800, 302, z + 0.28 * tall)], 7, bend=14)
        f.tube(bm, [(800, 302, 100 + pitch * (n - 1) + 0.72 * tall), (800, 322, top - 40), (800, 322, top)], 7, bend=14)
        f.tube(
            bm,
            [(800, 302, 100 + 0.28 * tall), (830, 322, 100 + 0.28 * tall), (900, 322, 100 + 0.28 * tall)],
            7,
            bend=14,
        )

    ke.mesh(part, f"{name}_modules.blocks", blocks)

    def small(bm: bmesh.types.BMesh) -> None:
        for k in range(n):
            z = 100 + pitch * k
            f.box(bm, (420, 288, z + 0.42 * tall), (520, 290, z + 0.58 * tall))
            f.ribs(bm, (888, 80, z + 0.2 * tall), (891, 250, z + 0.8 * tall), 4)

    ke.mesh(part, f"{name}_modules.small", small, tier="fine")


def meter(root, o: V, name: str = "meter") -> None:
    """The meter on the wall, 320 wide from `o`: its base, its round glass over the dial, its
    sealed cover, the hub on its top, and its conduit down into the ground."""
    f = Frame(o, 320)
    part = kit.empty(name, root)

    def body(bm: bmesh.types.BMesh) -> None:
        f.rbox(bm, (0, 0, 0), (320, 100, 460), 18, "y")
        f.cyl(bm, (160, 100, 290), (160, 112, 290), 124, 32)
        f.cyl(bm, (160, 112, 290), (160, 150, 290), 112, 32)
        kit.lathe(bm, f.p(160, 150, 290), "y", [(0, 112), (16, 100), (25, 70), (28, 0)], 32)
        f.box(bm, (50, 100, 25), (270, 118, 150))
        f.cyl(bm, (160, 50, 460), (160, 50, 492), 24, 12)
        ke.conduit(bm, [f.p(160, 60, 0), (f.p(160, 60, 0)[0], o[1] + 60, 40)], 20)
        kit.cyl(bm, (o[0] + 160, o[1] + 60, 0), (o[0] + 160, o[1] + 60, 70), 36, 12)

    ke.mesh(part, f"{name}.body", body)

    def small(bm: bmesh.types.BMesh) -> None:
        f.box(bm, (120, 178, 300), (200, 179, 330))
        ke.bolt(bm, f.p(160, 118, 60), (0, 1, 0), 9, 4)

    ke.mesh(part, f"{name}.small", small, tier="fine")
    dial = ke.ring(f.p(160, 179, 290), "y", 64, 24)
    ke.mesh(part, f"{name}.dial", lambda b: kit.wire(b, dial, closed=True), tier="fine")


def breaker_panel(root, o: V, side: int, name: str = "breaker_panel") -> None:
    """The breaker panel, 400 by 110 by 480 from `o`: a window in its front over the row of
    breakers on their rail, its hinges on the far side and its latch on the near one."""
    f = Frame(o, 400, side)
    part = kit.empty(name, root)
    window = f.span((70, 56, 170), (330, 140, 330))
    ke.carved(part, f"{name}.body", lambda b: f.rbox(b, (0, 0, 0), (400, 110, 480), 14, "y"), [window])

    def rail(bm: bmesh.types.BMesh) -> None:
        for k in range(6):
            f.box(bm, (82 + 40 * k, 56, 185), (116 + 40 * k, 98, 315))
        f.box(bm, (372, 110, 215), (392, 120, 265))
        for z in (90, 390):
            f.cyl(bm, (0, 112, z - 30), (0, 112, z + 30), 7, 8)

    ke.mesh(part, f"{name}.rail", rail)

    def small(bm: bmesh.types.BMesh) -> None:
        for k in range(6):
            f.box(bm, (92 + 40 * k, 98, 238), (106 + 40 * k, 108, 262))
        f.box(bm, (70, 110, 350), (330, 112, 385))

    ke.mesh(part, f"{name}.small", small, tier="fine")


def isolator(bm: bmesh.types.BMesh, o: V) -> None:
    """The array's isolator, 170 by 110 by 250 from `o`: its box, its rotary handle on a round
    boss, a gland on its top and one under it."""
    f = Frame(o, 170)
    f.rbox(bm, (0, 0, 0), (170, 110, 250), 12, "y")
    f.cyl(bm, (85, 110, 125), (85, 122, 125), 44, 20)
    f.box(bm, (71, 122, 80), (99, 142, 170))
    ke.gland(bm, f.p(85, 55, 250), (0, 0, 1), 15, 40)
    ke.gland(bm, f.p(85, 55, 0), (0, 0, -1), 15, 40)
