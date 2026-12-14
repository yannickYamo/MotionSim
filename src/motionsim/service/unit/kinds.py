"""The kinds a unit's sources are chosen among, as the page lists them: each kind of cell and each
module the engine has, under a generic name, with the figures the model reads for it and one line
on what it is good and bad at. None is a product."""

from __future__ import annotations

from motionsim.pack import CHEMISTRIES
from motionsim.solar.modules import DATASHEETS, NAMED_W

# Each kind of cell: its name on the page, how a sentence says it, and what it is good and bad at,
# from its own figures.
CELLS = {
    "lfp": ("Iron phosphate (LFP)", "iron-phosphate", "A flat voltage and a long life; takes no charge under 0 °C."),
    "nmc": ("Nickel manganese cobalt (NMC)", "nickel-manganese-cobalt", "The most voltage a cell and little resistance; fewer cycles, no charge under 0 °C."),
    "nca": ("Nickel cobalt aluminium (NCA)", "nickel-cobalt-aluminium", "High voltage a cell; the fewest cycles here, and no charge under 0 °C."),
    "lto": ("Lithium titanate (LTO)", "lithium-titanate", "Charges down to −30 °C, the least resistance, the longest life; 2.3 V a cell, so far more cells."),
    "na-ion": ("Sodium-ion", "sodium-ion", "Charges down to −20 °C; the widest voltage swing and the most resistance."),
    "li-ion": ("Lithium-ion, general", "lithium-ion", "A general nickel-rich cell at 3.6 V; few cycles, no charge under 0 °C."),
}  # fmt: skip

# Each module: its name on the page, and what it is good and bad at, from its own figures.
MODULES = {
    "roof_400": ("Mono PERC, roof", "The common roof module; loses more of its power in heat than the n-type kinds."),
    "field_550": ("Mono PERC, field", "The large field size: fewer modules for the same power, and fewer fit in a string."),
    "n_type_430": ("n-type (TOPCon class)", "More power from the same roof, and less lost in heat; a little more voltage a module."),
    "heterojunction_440": ("Heterojunction", "Loses the least in heat; the highest voltage of the roof sizes, so the shortest strings."),
    "bifacial_540": ("Bifacial", "Judged here on its front side alone: what light on its back adds is not counted."),
    "thin_film_450": ("Thin film (CdTe class)", "High voltage and little current: strings a few modules long, many in parallel."),
    "portable_100": ("Portable, rigid", "A small panel at a voltage safe to handle; slow to fill a large pack."),
    "foldable_200": ("Portable, foldable", "Twice the power to carry out; runs hotter in the sun and loses the most in heat."),
}  # fmt: skip


def kinds() -> dict:
    """The kinds as the page's setup holds them, each with its own figures."""
    cells = [
        {
            "id": key, "name": name, "said": said, "trait": trait, "v": c.v_nominal, "v_full": c.v_full,
            "v_cut": c.v_cut, "ohm_ah": c.r_ah, "t_freeze": c.t_freeze, "cycles": c.cycles,
        }
        for key, (name, said, trait) in CELLS.items()
        for c in [CHEMISTRIES[key]]
    ]  # fmt: skip
    modules = [
        {
            "id": key, "name": name, "trait": trait, "w": NAMED_W[key], "v_oc": d.v_oc, "v_mp": d.v_mp,
            "i_sc": d.i_sc, "i_mp": d.i_mp, "beta_voc": d.beta_voc, "gamma_pmax": d.gamma_pmax, "noct": d.noct,
        }
        for key, (name, trait) in MODULES.items()
        for d in [DATASHEETS[key]]
    ]  # fmt: skip
    return {"cells": cells, "modules": modules}
