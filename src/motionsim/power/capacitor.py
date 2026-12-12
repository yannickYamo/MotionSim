"""The DC link's capacitor bank, designed: the kind and voltage class of can, how many in series
and in parallel, and each can judged on its voltage, its ripple current, its hot spot and its life.

The link carries two currents: the inverter's at its switching frequency, and on one phase of
mains the rectified line's at twice its frequency. Each heats a can through its resistance at
that frequency. The bank is the fewest cans that hold the capacitance asked, stand the bus with
margin, carry both currents, keep their hot spot under the kind's limit with room, and last the
hours asked.

Practice, from the bus, never from a product's name:
- up to 450 V, aluminium electrolytic cans (radial under 160 V, snap-in over it), each class a
  can of about the same stored energy; up to 100 V, hybrid polymer cans where they carry the
  current in fewer;
- over 450 V, polypropylene film, which stands the voltage in one can and carries far more
  current for its capacitance.

The figures of each kind are those of its usual class, said as assumed: a can's stored energy,
its rated ripple and the hot-spot rise that rating gives, its resistance at each frequency, and
its life at its rated hot spot, doubling for each 10 K cooler.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from motionsim import guard
from motionsim.dclink import CAPACITOR_CLASSES

DERATE = 0.8  # the bus over a can's rated voltage, most
HELD = 0.9  # the same on a link a stage holds: it does not rise with the source, so less is kept free
ELECTROLYTIC_TO = 500.0  # V: the highest class aluminium electrolytic cans are made in
FILM_FROM = 250.0  # V: from this class up a film bank is weighed against an electrolytic one
LIFE_DOUBLES = 10.0  # K cooler a hot spot runs for each doubling of its life
MOST_CANS = 64
HOT_ROOM = 10.0  # K a hot spot is kept under its kind's limit


@dataclass(frozen=True)
class Kind:
    id: str
    name: str
    energy: float  # J a can stores at its rated voltage
    i_rated: float  # A rms a can carries at its reference frequency and hot spot rise
    rise_rated: float  # K the hot spot rises over the air at that current
    f_ref: float  # Hz the rating is given at
    tan_delta: float  # its loss angle at f_ref: the resistance there is tan δ / (2π f C)
    hf_share: float  # its resistance at the switching frequency, over that at f_ref
    t_hot_max: float  # °C
    life_rated: float  # h at t_hot_max
    density: float = 1e6  # J/m³ a can stores at its rated voltage, over the room it takes


RADIAL = Kind("radial", "aluminium electrolytic, radial", 1.5, 0.8, 5.0, 100.0, 0.10, 0.15, 105.0, 5000.0, 0.5e6)
SNAP_IN = Kind("snap_in", "aluminium electrolytic, snap-in", 45.0, 2.0, 5.0, 100.0, 0.10, 0.35, 105.0, 5000.0)
# Rated at 100 kHz, where its loss angle gives about 15 mΩ on 680 µF.
POLYMER = Kind("polymer", "aluminium hybrid polymer", 0.6, 4.0, 5.0, 100e3, 6.0, 1.0, 105.0, 4000.0, 0.3e6)
FILM = Kind("film", "polypropylene film", 40.0, 30.0, 15.0, 10e3, 0.01, 1.0, 105.0, 100000.0, 0.15e6)
E6 = (1.0, 1.5, 2.2, 3.3, 4.7, 6.8)


def _e6_under(x: float) -> float:
    """The largest E6 value at or under x."""
    decade = 10 ** math.floor(math.log10(x))
    return max(m * decade for m in E6 if m * decade <= x * (1 + 1e-9))


@dataclass(frozen=True)
class Can:
    kind: Kind
    v_rated: float
    c: float  # F

    @property
    def esr_ref(self) -> float:
        """Ω at its reference frequency."""
        return self.kind.tan_delta / (2 * math.pi * self.kind.f_ref * self.c)

    @property
    def esr_hf(self) -> float:
        return self.esr_ref * self.kind.hf_share

    @property
    def volume(self) -> float:
        """m³: what it stores at its rated voltage, over its kind's density."""
        return self.c * self.v_rated**2 / 2 / self.kind.density

    @property
    def rth(self) -> float:
        """K/W from its hot spot to the air: the rated current's rise over the loss it makes."""
        return self.kind.rise_rated / (self.kind.i_rated**2 * self.esr_ref)


def can_of(kind: Kind, v_rated: float) -> Can:
    return Can(kind, v_rated, _e6_under(2 * kind.energy / v_rated**2))


@dataclass
class Bank:
    can: Can
    series: int
    parallel: int
    c: float  # F, the bank's
    loss: float  # W, the bank's
    t_hot: float  # °C, a can's hot spot
    life: float  # h
    i_can: float  # A rms a can carries, both currents together
    said: str
    checks: list[guard.Check] = field(default_factory=list)
    # Every kind weighed for the link this bank was chosen on, this one among them.
    beside: list[Bank] = field(default_factory=list, repr=False, compare=False)

    @property
    def level(self) -> guard.Level:
        return max((c.level for c in self.checks), default=guard.Level.ok)

    @property
    def cans(self) -> int:
        return self.series * self.parallel

    @property
    def volume(self) -> float:
        """m³, all its cans."""
        return self.cans * self.can.volume


POLYMER_UP_TO = 100.0  # V: up to the class it is sold in, a bus weighs hybrid polymer cans against radial ones


def _kinds_for(v_class: float) -> tuple[Kind, ...]:
    """The kinds made in a class. Where two are, each is judged and the one that passes in
    less room is the bank."""
    if v_class > ELECTROLYTIC_TO:
        return (FILM,)
    if v_class >= FILM_FROM:
        return (SNAP_IN, FILM)
    if v_class >= 160:
        return (SNAP_IN,)
    return (RADIAL, POLYMER) if v_class <= POLYMER_UP_TO else (RADIAL,)


@dataclass(frozen=True)
class Duty:
    """What a link asks of its bank: the voltage to stand, the capacitance to hold, the two
    currents to carry, the air around it and the hours to last."""

    v_max: float  # V the bus reaches
    c_needed: float  # F
    i_hf: float  # A rms at the switching frequency, the whole bank's
    i_lf: float  # A rms at twice the mains' frequency, the whole bank's
    t_air: float  # °C
    life_target: float  # h
    where: tuple[str, str] = ("the bus reaches", "the link needs")  # how its voltage and capacitance are said
    held: bool = False  # a stage holds this voltage: it does not rise with the source

    @property
    def derate(self) -> float:
        return HELD if self.held else DERATE


def judged(can: Can, series: int, parallel: int, duty: Duty) -> Bank:
    """A bank of `series` × `parallel` cans on this link, judged."""
    v_max, c_needed, t_air, life_target = duty.v_max, duty.c_needed, duty.t_air, duty.life_target
    each_hf, each_lf = duty.i_hf / parallel, duty.i_lf / parallel
    loss_can = each_hf**2 * can.esr_hf + each_lf**2 * can.esr_ref
    t_hot = t_air + loss_can * can.rth
    life = can.kind.life_rated * 2 ** ((can.kind.t_hot_max - t_hot) / LIFE_DOUBLES)
    c = can.c * parallel / series
    stands = can.v_rated * series * duty.derate
    # The two currents as the one at the rating's frequency that heats the can as much.
    i_can = math.sqrt(each_lf**2 + each_hf**2 * can.kind.hf_share)
    checks = [
        guard.Check(guard.Level.ok if v_max <= stands else guard.Level.fail, "voltage",
                    f"{duty.where[0]} {v_max:.0f} V, against {100 * duty.derate:.0f} % of the {series} × {can.v_rated:g} V it stands",
                    "link.capacitor"),
        guard.Check(guard.Level.ok if c >= c_needed * (1 - 1e-9) else guard.Level.fail, "capacitance",
                    f"{farads(c)} against the {farads(c_needed)} {duty.where[1]}", "link.capacitor"),
        guard.Check(guard.Level.ok if i_can <= can.kind.i_rated else guard.Level.fail, "ripple current",
                    f"{i_can:.2f} A a can, as heating as at {can.kind.f_ref:g} Hz, against its rated {can.kind.i_rated:g} A",
                    "link.capacitor"),
        guard.Check(
            guard.Level.ok if t_hot <= can.kind.t_hot_max - HOT_ROOM
            else guard.Level.caution if t_hot <= can.kind.t_hot_max else guard.Level.fail,
            "hot spot", f"{t_hot:.0f} °C, against the kind's {can.kind.t_hot_max:g} °C", "link.capacitor"),
        guard.Check(guard.Level.ok if life >= life_target else guard.Level.fail, "life",
                    f"{_h(life)} at that hot spot, against the {_h(life_target)} asked", "link.capacitor"),
    ]  # fmt: skip
    shape = f"{parallel}" if series == 1 else f"{series} in series × {parallel}"
    said = (f"{shape} × {farads(can.c)} {can.v_rated:g} V {can.kind.name}: {farads(c)}, {loss_can * series * parallel:.2f} W, "
            f"{t_hot:.0f} °C hot spot")  # fmt: skip
    return Bank(can, series, parallel, c, loss_can * series * parallel, t_hot, life, i_can, said, checks)


def bank(*, v_max: float, c_needed: float, i_hf: float, i_lf: float = 0.0, t_air: float = 40.0,
         life_target: float = 20000.0) -> Bank:  # fmt: skip
    """`chosen`, for a link that rises with its source."""
    return chosen(Duty(v_max, c_needed, i_hf, i_lf, t_air, life_target))


def chosen(duty: Duty, kind: str = "") -> Bank:
    """The bank that passes on this link in the least room: of each kind made in the class the
    bus calls for, the fewest cans that pass, and of those banks the smallest. Where none
    passes within MOST_CANS, that many, judged, so the reason shows. A kind asked for is taken
    where it is made in the class; where it is not (the bus has changed since it was chosen),
    the proposed kind is, and the caller says so."""
    banks = weighed(duty)
    mine = next((b for b in banks if b.can.kind.id == kind), None) or best(banks)
    mine.beside = banks
    return mine


def best(banks: list[Bank]) -> Bank:
    """Of the kinds weighed, the one proposed: it passes, in the least room."""
    return min(banks, key=lambda b: (b.level != guard.Level.ok, b.volume, b.loss))


def weighed(duty: Duty) -> list[Bank]:
    """Each kind made in the class the bus calls for, as the fewest cans of it that pass."""
    v_max = duty.v_max
    v_class = next((v for v in CAPACITOR_CLASSES if v * duty.derate >= v_max), None)
    series = 1
    if v_class is None:
        series = math.ceil(v_max / (duty.derate * CAPACITOR_CLASSES[-1]))
        v_class = next(v for v in CAPACITOR_CLASSES if v * duty.derate * series >= v_max)
    return [_fewest(can_of(kind, v_class), series, duty) for kind in _kinds_for(v_class)]


def _fewest(can: Can, series: int, duty: Duty) -> Bank:
    first = max(math.ceil(duty.c_needed * series / can.c - 1e-9), 1)
    found = None
    for parallel in range(first, MOST_CANS + 1):
        found = judged(can, series, parallel, duty)
        if found.level == guard.Level.ok:
            return found
    assert found is not None
    return found


def farads(c: float) -> str:
    return f"{1e6 * c:,.0f} µF" if c >= 10e-6 else f"{1e6 * c:.3g} µF"


def _h(h: float) -> str:
    return f"{h:,.0f} h" if h < 1e7 else "over 10 million h"
