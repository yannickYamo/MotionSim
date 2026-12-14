"""Made-up modules, each with the figures usual for its class: monocrystalline PERC for a roof
(108 half-cells) and for a field (144), an n-type module with passivated contacts, a
heterojunction one, a bifacial glass-glass one (its front side alone: nothing here counts light
on its back), a thin-film cadmium-telluride one, and two portable panels, one rigid and one that
folds. None is a product. A half-cell module counts half its cells in series, since its two
halves are in parallel; a thin-film module counts its strips."""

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
N_TYPE_430 = Datasheet(
    name="example 430 W n-type module, 108 half-cells",
    v_oc=38.6,
    i_sc=14.0,
    v_mp=32.2,
    i_mp=13.36,
    cells=54,
    alpha_isc=0.00045,
    beta_voc=-0.0025,
    gamma_pmax=-0.0030,
    noct=45.0,
)
HETEROJUNCTION_440 = Datasheet(
    name="example 440 W heterojunction module, 120 half-cells",
    v_oc=44.9,
    i_sc=12.4,
    v_mp=37.7,
    i_mp=11.68,
    cells=60,
    alpha_isc=0.0004,
    beta_voc=-0.0023,
    gamma_pmax=-0.0026,
    noct=44.0,
)
BIFACIAL_540 = Datasheet(
    name="example 540 W bifacial module, 144 half-cells, its front side",
    v_oc=49.8,
    i_sc=13.9,
    v_mp=41.6,
    i_mp=13.0,
    cells=72,
    alpha_isc=0.00046,
    beta_voc=-0.0026,
    gamma_pmax=-0.0030,
    noct=45.0,
)
THIN_FILM_450 = Datasheet(
    name="example 450 W thin-film module, cadmium telluride",
    v_oc=220.0,
    i_sc=2.60,
    v_mp=182.0,
    i_mp=2.47,
    cells=264,
    alpha_isc=0.0004,
    beta_voc=-0.0028,
    gamma_pmax=-0.0032,
    noct=45.0,
)
FOLDABLE_200 = Datasheet(
    name="example 200 W foldable panel",
    v_oc=24.4,
    i_sc=10.5,
    v_mp=20.4,
    i_mp=9.8,
    cells=36,
    alpha_isc=0.0005,
    beta_voc=-0.0028,
    gamma_pmax=-0.0035,
    noct=48.0,
)
DATASHEETS = {
    "roof_400": ROOF_400,
    "field_550": FIELD_550,
    "portable_100": PORTABLE_100,
    "n_type_430": N_TYPE_430,
    "heterojunction_440": HETEROJUNCTION_440,
    "bifacial_540": BIFACIAL_540,
    "thin_film_450": THIN_FILM_450,
    "foldable_200": FOLDABLE_200,
}
# W, each module's power as it is named.
NAMED_W = {
    "roof_400": 400,
    "field_550": 550,
    "portable_100": 100,
    "n_type_430": 430,
    "heterojunction_440": 440,
    "bifacial_540": 540,
    "thin_film_450": 450,
    "foldable_200": 200,
}


@cache
def example(key: str) -> Module:
    """One of the made-up modules, fitted; the fit is done once and kept."""
    return fitted(DATASHEETS[key])
