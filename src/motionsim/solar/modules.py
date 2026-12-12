"""Three made-up modules, each with the figures usual for its class: a roof module of 108
half-cells, a field module of 144, and a small portable panel. None is a product. A half-cell
module counts half its cells in series, since its two halves are in parallel."""

from __future__ import annotations

from functools import cache

from motionsim.solar.module import Datasheet, Module, fitted

ROOF_400 = Datasheet(
    name="example 400 W module, 108 half-cells",
    v_oc=37.1,
    i_sc=13.75,
    v_mp=31.0,
    i_mp=12.91,
    cells=54,
    alpha_isc=0.0005,
    beta_voc=-0.0027,
    gamma_pmax=-0.0033,
    noct=45.0,
)
FIELD_550 = Datasheet(
    name="example 550 W module, 144 half-cells",
    v_oc=49.6,
    i_sc=14.0,
    v_mp=41.7,
    i_mp=13.2,
    cells=72,
    alpha_isc=0.0005,
    beta_voc=-0.0027,
    gamma_pmax=-0.0033,
    noct=45.0,
)
PORTABLE_100 = Datasheet(
    name="example 100 W portable panel",
    v_oc=24.0,
    i_sc=5.35,
    v_mp=20.0,
    i_mp=5.0,
    cells=36,
    alpha_isc=0.0005,
    beta_voc=-0.0028,
    gamma_pmax=-0.0034,
    noct=47.0,
)
DATASHEETS = {"roof_400": ROOF_400, "field_550": FIELD_550, "portable_100": PORTABLE_100}


@cache
def example(key: str) -> Module:
    """One of the made-up modules, fitted; the fit is done once and kept."""
    return fitted(DATASHEETS[key])
