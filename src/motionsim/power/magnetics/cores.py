"""The cores an inductor or a transformer is proposed on, by shape, each series by the figures
of its usual sizes, said as assumed:

- gapped E cores with a bobbin (IEC 62317), by their effective figures;
- planar E cores closed by a plate, wound in the layers of a board;
- toroids of a powder, by their diameters and height, the winding around the ring;
- cut C cores of wound strip, by their four dimensions, the coil on one leg.

Each gives what a design needs of it: the area and the path of its flux, its volume, the
window its copper fills and how that window lies (its breadth along a layer and its height
across the layers), a mean turn, the surface it sheds heat from and the box it takes up.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from motionsim.power.magnetics.materials import AMORPHOUS, FERRITE, FERRITE_HF, POWDER, Material


@dataclass(frozen=True)
class Core:
    name: str
    ae: float  # m², effective area
    le: float  # m, effective path
    ve: float  # m³, effective volume
    wa: float  # m², the window its copper may fill
    mlt: float  # m, a mean turn
    shape: str = "e"  # "e", "planar", "toroid" or "c"
    breadth: float = 0.0  # m, the window along a layer
    depth: float = 0.0  # m, the core's depth: what stacking adds
    box: float = 0.0  # m³, the box the wound core takes up
    box_deep: float = 0.0  # m, that box along the core's depth
    sheds: float = 33.8  # cm² of surface for each √cm⁴ of area product (the usual fit by shape)
    stack: int = 1

    @property
    def height(self) -> float:
        """m, the window across its layers."""
        return self.wa / self.breadth

    @property
    def surface(self) -> float:
        """m² the core and winding shed heat from: `sheds` √Ap cm², Ap in cm⁴."""
        ap_cm4 = self.ae * self.wa * 1e8
        return self.sheds * math.sqrt(ap_cm4) * 1e-4

    def stacked(self, n: int) -> Core:
        """n of it side by side under one winding: n times the area and volume, a longer turn."""
        if n == 1:
            return self
        return replace(
            self, name=f"{n} × {self.name}", ae=n * self.ae, ve=n * self.ve, stack=n,
            mlt=self.mlt + 2 * (n - 1) * self.depth, box=self.box * (1 + (n - 1) * self.depth / self.box_deep),
        )  # fmt: skip


def _e(name: str, figures: Sequence[float]) -> Core:
    """An E core pair on a bobbin, from mm², mm, mm³, the bobbin's window mm² and a mean turn mm.
    Its name gives its width, half its height and its depth; the bobbin's window is taken three
    and a half times as broad as it is high."""
    ae, le, ve, wa, mlt = figures
    a, b, c = (float(x) * 1e-3 for x in name[1:].split("/"))
    breadth = math.sqrt(3.5 * wa * 1e-6)
    return Core(
        name, ae * 1e-6, le * 1e-3, ve * 1e-9, wa * 1e-6, mlt * 1e-3, "e", breadth, c, a * 2 * b * (c + 0.4 * a),
        c + 0.4 * a,
    )  # fmt: skip


# The usual E-core series, by their effective figures (mm², mm, mm³, the bobbin's window mm², mean turn mm).
E_CORES = tuple(
    _e(name, figures)
    for name, *figures in (
        ("E20/10/6", 32, 46, 1490, 31, 38),
        ("E25/13/7", 52, 57.5, 3020, 61, 50),
        ("E32/16/9", 83, 74, 6180, 100, 64),
        ("E42/21/15", 178, 97, 17300, 180, 88),
        ("E42/21/20", 233, 97, 22700, 180, 98),
        ("E55/28/21", 353, 124, 43700, 280, 115),
        ("E65/32/27", 535, 147, 79000, 390, 140),
        ("E71/33/32", 683, 149, 102000, 490, 155),
    )
)


def _planar(name: str, figures: Sequence[float]) -> Core:
    """A planar E core closed by a plate, from mm², mm, mm³ and its window's width and height mm.
    Its name gives its width, the E's height and its depth. The board's layers lie across the
    window's width and stack up its height."""
    ae, le, ve, width, high = figures
    a, b, c = (float(x) * 1e-3 for x in name.split(" ")[-1][1:].split("/"))
    width, high = width * 1e-3, high * 1e-3
    leg = ae * 1e-6 / c
    mlt = 2 * (leg + c) + math.pi * width
    box = a * (c + 2 * width) * (2 * b - high)
    surface = 2 * a * (c + 2 * width) + 2 * (a + c + 2 * width) * (2 * b - high)
    ap_cm4 = ae * 1e-6 * width * high * 1e8
    return Core(
        name, ae * 1e-6, le * 1e-3, ve * 1e-9, width * high, mlt, "planar", width, c, box,
        c + 2 * width, surface * 1e4 / math.sqrt(ap_cm4),
    )  # fmt: skip


PLANAR_CORES = tuple(
    _planar(name, figures)
    for name, *figures in (
        ("planar E14/3.5/5", 14.5, 16.7, 240, 4.0, 2.0),
        ("planar E18/4/10", 39.5, 20.3, 800, 5.0, 2.0),
        ("planar E22/6/16", 78.5, 26.1, 2040, 5.9, 3.2),
        ("planar E32/6/20", 130, 35.1, 4560, 9.3, 3.2),
        ("planar E38/8/25", 194, 43.7, 8460, 11.3, 4.45),
        ("planar E43/10/28", 229, 50.4, 11500, 13.3, 5.4),
        ("planar E58/11/38", 310, 67.7, 20800, 21.0, 6.5),
        ("planar E64/10/50", 519, 69.7, 35500, 21.8, 5.1),
    )
)


def _toroid(od: float, bore: float, high: float) -> Core:
    """A ring by its outer diameter, its bore and its height, mm. The winding goes through the
    bore, of which it may fill the outer part; a layer lies around the bore."""
    od, bore, high = od * 1e-3, bore * 1e-3, high * 1e-3
    ae = high * (od - bore) / 2
    le = math.pi * (od - bore) / math.log(od / bore)
    build = 0.15 * bore
    return Core(
        f"T{1e3 * od:g}/{1e3 * bore:g}/{1e3 * high:g}", ae, le, ae * le, math.pi * bore**2 / 4,
        2 * high + (od - bore) + 4 * build, "toroid", math.pi * bore, high,
        (od + 2 * build) ** 2 * (high + 2 * build), high + 2 * build, 32.5,
    )  # fmt: skip


TOROIDS = tuple(
    _toroid(*dims)
    for dims in (
        (27, 14, 11), (33, 20, 11), (40, 24, 15), (47, 24, 18), (57, 26, 15), (78, 49, 16),
        (102, 57, 17), (133, 78, 26), (165, 102, 32),
    )
)  # fmt: skip

STRIP_FILLS = 0.82  # of a cut core's leg that is metal


def _c(leg: float, window: float, high: float, deep: float) -> Core:
    """A cut C core by its leg's width, its window's width and height and its depth, mm. The
    coil sits on one leg, as broad as the window is high."""
    leg, window, high, deep = leg * 1e-3, window * 1e-3, high * 1e-3, deep * 1e-3
    ae = leg * deep * STRIP_FILLS
    le = 2 * (window + high) + math.pi * leg
    return Core(
        f"C{1e3 * leg:g}/{1e3 * window:g}/{1e3 * high:g}/{1e3 * deep:g}", ae, le, ae * le, window * high,
        2 * (leg + deep) + math.pi * window / 2, "c", high, deep,
        (2 * leg + 2 * window) * (high + 2 * leg) * (deep + 2 * window), deep + 2 * window, 39.2,
    )  # fmt: skip


C_CORES = tuple(
    _c(*dims)
    for dims in ((11, 13, 40, 20), (16, 20, 70, 25), (19, 25, 85, 35), (25, 35, 85, 45), (33, 40, 105, 45), (40, 50, 120, 55))
)  # fmt: skip


BOARD_SHEDS = 2.5  # times a moulded part's own surface, with the copper it is soldered to


def _moulded(side: float, high: float) -> Core:
    """A moulded inductor by its side and its height, mm: a coil on a post, pressed into the
    powder that closes its path. The post is 0.44 of the side across, the coil 0.16 of the side
    thick and 0.55 of the height tall."""
    side, high = side * 1e-3, high * 1e-3
    post, thick, tall = 0.22 * side, 0.16 * side, 0.55 * high
    ae = math.pi * post**2
    le = 2 * tall + 2 * (post + thick)
    # Soldered flat, it sheds through the board's copper as well as its own faces.
    sheds = BOARD_SHEDS * (2 * side**2 + 4 * side * high) * 1e4 / math.sqrt(ae * thick * tall * 1e8)
    return Core(
        f"moulded {1e3 * side:g} × {1e3 * side:g} × {1e3 * high:g}", ae, le, ae * le, thick * tall,
        2 * math.pi * (post + thick / 2), "moulded", tall, side, side * side * high, side, sheds,
    )  # fmt: skip


MOULDED_CORES = tuple(
    _moulded(*dims) for dims in ((3, 1.5), (4, 2), (5, 2.5), (6, 3), (8, 4), (10, 5), (12, 6), (17, 7))
)


@dataclass(frozen=True)
class Family:
    """A way a magnetic part is built: a material on a series of cores, wound one way."""

    id: str
    name: str
    materials: tuple[Material, ...]
    cores: tuple[Core, ...]
    winding: str  # "litz", "board", "round" or "foil"
    fill: float  # of the window that is copper
    gapped: bool
    stacks: tuple[int, ...] = (1,)


FAMILIES = (
    Family("e", "ferrite E core, litz", (FERRITE, FERRITE_HF), E_CORES, "litz", 0.35, True, (1, 2)),
    Family("planar", "planar ferrite, board windings", (FERRITE, FERRITE_HF), PLANAR_CORES, "board", 0.25, True),
    Family("toroid", "powder toroid", (POWDER,), TOROIDS, "round", 0.30, False, (1, 2)),
    Family("c", "amorphous cut core, foil", (AMORPHOUS,), C_CORES, "foil", 0.45, True, (1, 2, 3)),
)
# A small supply's transformer: the smaller E cores, wound in wire. A fifth of the window is
# copper, with the room insulation takes between primary and secondaries, and each side has
# half of it: the fill is one side's, which carries the windings' current in its turn.
SUPPLY_E = Family(
    "supply_e", "ferrite E core, insulated windings", (FERRITE,),
    (_e("E13/7/4", (12.4, 29.6, 367, 11, 24)), _e("E16/8/5", (20.1, 37.6, 750, 22, 33)), *E_CORES[:3]),
    "round", 0.10, True,
)  # fmt: skip
# The small supplies' inductors: not weighed for a power stage, whose current they cannot carry.
MOULDED = Family("moulded", "moulded alloy powder", (POWDER,), MOULDED_CORES, "round", 0.55, False)
