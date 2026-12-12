"""The unit's capacitors, built once and judged at each load.

Four banks: the bus's, which carries what the inverter and the boost leave on it; the battery
side's, which carries the boost's ripple; the 12 V side's; and the output filter's three. Each
is the fewest cans of the kind its voltage calls for (`power.capacitor`), built for the currents
of the unit's rated power, and judged on the currents it carries now: its loss, its hot spot,
its life.

What they lose is drawn from the cells: the battery side's as it is, the others' through the
boost, at the efficiency the boost has at that load.
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass, replace
from functools import lru_cache

from motionsim.dclink import CAPACITOR_CLASSES
from motionsim.pack import LOW
from motionsim.power import ac_out, capacitor, dcdc, three_level
from motionsim.power.passives import Wound
from motionsim.power.system.model import AUX, TWELVE, Limit, Running, Unit

RIPPLE = 0.01  # of its voltage, peak to peak: what a side's bank is sized to hold where no capacitance is given
LINK_RIPPLE = 0.05  # of a link fed from one phase, peak to peak, at twice the mains' frequency
BUS_DIP = 0.1  # of the bus, through HOLD of the rated power: what the bus's bank is sized for
HOLD = 2.5e-4  # s
AC_CLASS = 2.0  # a film capacitor on an AC line: its DC class over the line's peak
LIFE = 20000.0  # h the banks are asked to last
T_BUILT = 40.0  # °C, the air a bank is chosen for
SLOW = frozenset({"hot spot", "life"})  # met over minutes or years, not at once


def inverter_ripple(i_rms: float, modulation: float, power_factor: float) -> float:
    """A rms a three-phase inverter leaves on its bus's capacitor, from the legs' current, the
    modulation index (the phase peak over half the bus) and the power factor: the closed form
    for a sine reference, which a space-vector's shares to within a few hundredths."""
    m = min(max(modulation, 0.0), 2 / math.sqrt(3))
    inside = 2 * m * (math.sqrt(3) / (4 * math.pi) + power_factor**2 * (math.sqrt(3) / math.pi - 9 * m / 16))
    return i_rms * math.sqrt(max(inside, 0.0))


# The mean of each half of a three-level bus is held by the control (control/three_level_loops.py);
# the ripple its neutral current leaves on each half at three times the output's frequency is the
# capacitors': held to this share of the half, peak to peak, at the rated power and NEUTRAL_PF.
NEUTRAL_SWING = 0.1
NEUTRAL_PF = 0.7


def bus_capacitance(unit: Unit) -> float:
    """The bus's capacitance: what holds it within a tenth through a quarter of a millisecond
    of the rated power; on three-level legs, and more where that is more, what holds the swing
    their neutral current leaves on each half to NEUTRAL_SWING of it at the rated power and
    NEUTRAL_PF (`neutral_capacitance`); times the unit's `bank`, where more is asked (D340)."""
    v = unit.boost.v_bus if unit.boost else unit.pack.v_nominal
    held = 2 * unit.rated_va * HOLD / (v**2 - ((1 - BUS_DIP) * v) ** 2)
    return unit.bank * (held if unit.legs == "two" else max(held, neutral_capacitance(unit, v)))


def neutral_capacitance(unit: Unit, v_bus: float) -> float:
    """F across the whole bus that holds the swing the neutral current of three-level legs
    leaves on each half to NEUTRAL_SWING of the half, peak to peak, at the rated power and
    NEUTRAL_PF, behind the filter sized for three levels on v_bus."""
    output, rated = unit.output, unit.rated_va
    f = unit.inverter.f_sw or ac_out.default_frequency(unit.inverter.device)
    flt = three_level.sized_filter(output, rated, v_bus, f)
    u, i = ac_out.behind_filter(output, rated * NEUTRAL_PF, rated * math.sin(math.acos(NEUTRAL_PF)), flt)
    pf = math.cos(cmath.phase(u) - cmath.phase(i))
    current = three_level.neutral_current(abs(i) / math.sqrt(2), 2 * abs(u) / v_bus, pf, ac_out.PWM)
    return three_level.neutral_ripple(current, output.f, 1.0) / (NEUTRAL_SWING * v_bus / 2)


def _for_ripple(i_rms: float, f: float, v: float) -> float:
    """F that hold a triangle of i_rms at f to RIPPLE of v, peak to peak."""
    return max(math.sqrt(12) * i_rms / (8 * f * RIPPLE * v), 10e-6)


@lru_cache(maxsize=256)
def _built(v_max: float, c_needed: float, currents: tuple[float, float], held: bool) -> capacitor.Bank:
    return capacitor.chosen(capacitor.Duty(v_max, c_needed, currents[0], currents[1], T_BUILT, LIFE, held=held))


@dataclass(frozen=True)
class _Ask:
    """A bank: what it is built for (the voltage, the capacitance, the current) and what it
    stands and carries now."""

    role: tuple[str, str]  # its id and its name
    v_built: float
    farad: float
    i_built: float
    v_now: float
    i_now: float
    slow_built: float = 0.0  # A rms at twice the mains' frequency, on a link fed from one phase
    slow_now: float = 0.0
    where: tuple[str, str] = ("the bus reaches", "the bus needs")  # how its voltage and capacitance are said
    held: bool = False  # a stage holds this voltage


def _bank(ask: _Ask, t_air: float) -> Wound:
    # Built for figures of four digits, never under what is asked: the same bank for the same ask.
    farad = _up(ask.farad)
    made = _built(round(ask.v_built, 1), farad, (_up(ask.i_built), _up(ask.slow_built)), ask.held)
    duty = capacitor.Duty(ask.v_now, farad, ask.i_now, ask.slow_now, t_air, LIFE, ask.where, ask.held)
    return _as_part(ask.role, made, duty)


def _up(x: float) -> float:
    """x to four digits, rounded up."""
    if x <= 0:
        return 0.0
    step = 10 ** (math.floor(math.log10(x)) - 3)
    return float(f"{math.ceil(x / step - 1e-9) * step:.4g}")


def link_capacitance(v: float, built: tuple[float, float], f: tuple[float, float]) -> float:
    """F for a charger's link where none is given: what holds the mains' rhythm (a sine at
    twice its frequency) to LINK_RIPPLE of the link, peak to peak, and the switching ripple to RIPPLE."""
    fast, slow = built
    f_sw, f_mains = f
    rhythm = 2 * math.sqrt(2) * slow / (2 * math.pi * 2 * f_mains * LINK_RIPPLE * v)
    return max(rhythm, _for_ripple(fast, f_sw, v))


def link(v: float, farad: float, built: tuple[float, float], now: tuple[float, float], t_air: float) -> Wound:
    """A charger's link bank: built for and carrying now (A rms at the switching frequency, A
    rms at twice the mains')."""
    role = ("link_capacitor", "link capacitors")
    return _bank(
        _Ask(role, v, farad, built[0], v, now[0], built[1], now[1], ("the link is held at", "the link needs"), True),
        t_air,
    )


def _as_part(role: tuple[str, str], made: capacitor.Bank, duty: capacitor.Duty) -> Wound:
    at = capacitor.judged(made.can, made.series, made.parallel, duty)
    figures: dict[str, float | str] = {
        "core": f"{at.cans} × {capacitor.farads(at.can.c)} {at.can.v_rated:g} V", "material": at.can.kind.name,
        "farad": at.c, "t_hot": at.t_hot, "rise": at.t_hot - duty.t_air, "life": at.life, "i_can": at.i_can,
    }  # fmt: skip
    checks = tuple(replace(c, field="capacitor") for c in at.checks)
    return Wound(role[0], role[1], at.cans, at.loss, at.cans * at.can.volume, at.said, figures, checks)


def _filter(unit: Unit, r: Running) -> Wound:
    """The output filter's three capacitors, film, each a can of the filter's capacitance: it
    carries the line's own current through it and the inductor's ripple. Its class is the
    first that stands the line and carries that current on the fullest bus: a can of more
    volts is a larger one, and carries more."""
    inv = r.inverter
    assert inv is not None
    farad, v_phase = inv.filter.farad, unit.output.v_ll / math.sqrt(3)
    v_max = AC_CLASS * math.sqrt(2) * v_phase
    line = v_phase * 2 * math.pi * unit.output.f * farad
    v_full = unit.boost.v_bus if unit.boost else unit.pack.v_full

    # Three-level legs step by half the bus: their ripple is half a two-level leg's through the same inductor.
    steps = 2 if inv.levels is not None else 1

    def carried(v_bus: float) -> float:
        return math.hypot(v_bus / steps / (6 * inv.op.f_sw * inv.filter.henry) / math.sqrt(12), line)

    def can(v_class: float) -> capacitor.Can:
        # A can of this size: as much of the usual film can as its energy is of that one's.
        energy = farad * v_class**2 / 2
        share = energy / capacitor.FILM.energy
        return capacitor.Can(
            replace(capacitor.FILM, energy=energy, i_rated=capacitor.FILM.i_rated * share), v_class, farad
        )

    # Over the highest class a can is made in, that class: its voltage check then says so.
    classes = [v for v in CAPACITOR_CLASSES if v * capacitor.DERATE >= v_max] or [CAPACITOR_CLASSES[-1]]
    made = next((c for c in map(can, classes) if carried(v_full) <= c.kind.i_rated), can(classes[-1]))
    # Three cans, one a phase: each carries its own phase's current, so the bank is given three times one's.
    where = ("on this line a film can is taken at", "the filter has")
    duty = capacitor.Duty(v_max, 3 * farad, 3 * carried(inv.v_bus), 0.0, r.t_air, LIFE, where)
    return _as_part(("filter_capacitor", "filter capacitors"), capacitor.Bank(made, 1, 3, 0, 0, 0, 0, 0, ""), duty)


def _bus_sides(
    unit: Unit, r: Running, i_inverter: tuple[float, float], bridged: tuple[float, float] | None = None
) -> list[_Ask]:
    """The bus's bank and, with a boost, the battery side's. `i_inverter` is what the inverter
    leaves on the bus at the rated output and now; `bridged`, what a bus stage made of bridges
    leaves on the battery side's and the bus's at the rated power (None: a boost, or one that
    cannot pass that: what it leaves now)."""
    built_inv, now_inv = i_inverter
    assert r.inverter is not None
    bus = ("bus_capacitor", "bus capacitors")
    if unit.boost is None or r.boost is None:
        return [_Ask(bus, unit.pack.v_full, bus_capacitance(unit), built_inv, r.inverter.v_bus, now_inv)]
    if unit.boost.bridged:
        return _bridged_sides(unit, r, (built_inv, now_inv), bridged or (r.boost.cap_a, r.boost.cap_b))
    b, v_low, phases = unit.boost, unit.pack.ocv(LOW), unit.boost.phases
    mean = unit.rated_va / (phases * v_low)
    share = 1 - v_low / b.v_bus
    low, high = dcdc.capacitor_currents(mean, dcdc.RIPPLE * mean, share, phases)
    # The battery side's is built for a phase's own ripple, shared: it holds what the phases
    # cancel at one duty and do not at another.
    low = max(low, dcdc.capacitor_currents(mean, dcdc.RIPPLE * mean, share, 1)[0] / phases)
    return [
        _Ask(bus, b.v_bus, bus_capacitance(unit), math.hypot(built_inv, high), r.boost.v_b,
             math.hypot(now_inv, r.boost.cap_b), where=("the boost holds the bus at", "the bus needs"), held=True),
        _Ask(("battery_capacitor", "battery-side capacitors"), unit.pack.v_full,
             _for_ripple(low, phases * r.boost.f_sw, v_low), low, r.boost.v_a, r.boost.cap_a,
             where=("the pack reaches", "its ripple asks")),
    ]  # fmt: skip


def _bridged_sides(unit: Unit, r: Running, i_inverter: tuple[float, float], built: tuple[float, float]) -> list[_Ask]:
    """The bus's bank and the battery side's beside a bus stage made of bridges: each built for
    what the bridges leave on it at the rated power (`built`, A rms, the battery side's and the
    bus's) with what the inverter does, the battery side's holding its ripple at twice the
    switching frequency to RIPPLE of a nearly empty pack."""
    assert r.boost is not None and unit.boost is not None
    built_inv, now_inv = i_inverter
    low, high = built
    v_low = unit.pack.ocv(LOW)
    return [
        _Ask(("bus_capacitor", "bus capacitors"), unit.boost.v_bus, bus_capacitance(unit), math.hypot(built_inv, high),
             r.boost.v_b, math.hypot(now_inv, r.boost.cap_b), where=("the stage holds the bus at", "the bus needs"),
             held=True),
        _Ask(("battery_capacitor", "battery-side capacitors"), unit.pack.v_full,
             _for_ripple(low, 2 * r.boost.f_sw, v_low), low, r.boost.v_a, r.boost.cap_a,
             where=("the pack reaches", "its ripple asks")),
    ]  # fmt: skip


def of(
    unit: Unit, r: Running, i_twelve: float | None = None, bridged: tuple[float, float] | None = None
) -> dict[str, list[Wound]]:
    """Every bank at this load, under the stage it belongs to. `i_twelve` is what the 12 V
    side's is built to carry (left out: what it carries now); `bridged`, what a bus stage made
    of bridges leaves on its two banks at the rated power (_bus_sides)."""
    if r.inverter is None:
        return {}
    inv, t_air = r.inverter, r.t_air
    rated = unit.rated_va / (math.sqrt(3) * unit.output.v_ll)
    v_sized = unit.boost.v_bus if unit.boost else unit.pack.v_full
    m_rated = math.sqrt(2) * unit.output.v_ll / math.sqrt(3) / (v_sized / 2)
    now = inverter_ripple(inv.i_rms, float(inv.modulation_index), inv.power_factor)
    bus, *battery = _bus_sides(unit, r, (inverter_ripple(rated, m_rated, 1.0), now), bridged)
    out = {"inverter": [_bank(bus, t_air), _filter(unit, r)]}
    if battery:
        out["boost"] = [_bank(battery[0], t_air)]
    if r.aux is not None:
        built = i_twelve or r.aux.cap_b
        farad = _for_ripple(built, 2 * r.aux.f_sw, TWELVE)
        ask = _Ask(("low_capacitor", "12 V capacitors"), TWELVE, farad, built, TWELVE, r.aux.cap_b,
                   where=("the 12 V side reaches", "its ripple asks"))  # fmt: skip
        out[AUX] = [_bank(ask, t_air)]
    return out


def drawn(r: Running, banks: dict[str, list[Wound]]) -> float:
    """W more the cells give for what the banks lose."""
    battery = sum(w.loss for w in banks.get("boost", []))
    rest = sum(w.loss for name, ws in banks.items() if name != "boost" for w in ws)
    through = r.boost.efficiency if r.boost is not None and r.boost.power > 0 else 1.0
    return battery + rest / max(through, 0.5)


def passed(r: Running, banks: dict[str, list[Wound]]) -> float:
    """W the boost loses passing what the banks behind it lose."""
    rest = sum(w.loss for name, ws in banks.items() if name != "boost" for w in ws)
    return drawn(r, banks) - rest - sum(w.loss for w in banks.get("boost", []))


def checks(banks: dict[str, list[Wound]], out: list[Limit]) -> None:
    """The banks' checks as the unit's: a hot spot and a life are temperatures, met over time."""
    for name, parts in banks.items():
        for w in parts:
            for c in w.checks:
                topic = "temperature" if c.topic in SLOW else c.topic
                out.append(Limit(name, topic, f"the {w.name}: {c.message}", c.level))
