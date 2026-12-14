"""The small supplies a drive needs, from its main bus to every rail, each judged where the main
stage asks the most of it: the gate drive (bootstrapped, or an isolated bias for each high side),
the logic and sensing rails, and the converter that makes them from the bus.

What is proposed follows common practice from the design itself, never from a product's name:
- a bus under 60 V feeds a buck to the gate-drive rail, then a buck or a linear regulator to 5 V
  and a linear regulator to 3.3 V;
- a bus over it (a rectified mains, a high-voltage pack) feeds a flyback with the gate-drive rail
  and 5 V as its outputs, then 3.3 V from 5 V;
- the high side's gate is bootstrapped from the low side's rail up to 650 V, and given an
  isolated bias of its own above it, for SiC parts and for modules past 100 A.

Each rail is judged on its load (what it feeds), its efficiency and the part's temperature, its
input range against where the bus goes (the pack at its cut-off sagged under the peak, the mains
at its low line), and the gate drivers' undervoltage lockout. The bootstrap is judged on its
droop each period, its refresh in the low side's shortest on-time, and its hold at the longest
the high side stays on.

Parts are by class (a synchronous buck controller with its switches, a flyback controller, a
linear regulator in a power package) with the usual figures of the class; each is said as assumed.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from motionsim import guard
from motionsim.device.schema import Device
from motionsim.errors import Refusal
from motionsim.power import auxstage, buckfilter, flybackbuilt
from motionsim.power.buckfilter import e6 as _e6

SAFE_TOUCH = 60.0  # V: under it a bus feeds a buck; over it a flyback
BOOTSTRAP_MOST = 650.0  # V: past what a level-shifting gate driver stands, each high side gets an isolated bias
BOOTSTRAP_AMPS = 100.0  # A: a module past it is driven through isolated bias, as power modules are
T_AMBIENT = 40.0  # °C inside the product, where none is given

# The usual of each class of part.
BUCK_R_ON = 0.15  # Ω, each of a synchronous buck's integrated switches
BUCK_T_SW = 10e-9  # s, its switching edges
BUCK_F_SW = 500e3  # Hz
BUCK_IQ = 2e-3  # A it takes itself
BUCK_V_MAX = 100.0  # V its input stands
BUCK_UVLO = 4.5  # V under which it stops
BUCK_ON_MIN = 100e-9  # s, its shortest on-time
BUCK_D_MAX = 0.95
BUCK_RTH = 40.0  # K/W, junction to the air
FLYBACK_V_MIN = 70.0  # V a high-voltage flyback starts from
# The input classes of high-voltage flybacks, by the switch they carry (800, 1200 and 1700 V).
FLYBACK_CLASSES = (450.0, 900.0, 1400.0)
FLYBACK_RTH = 50.0
LDO_DROPOUT = 0.5  # V
LDO_RTH = 60.0  # K/W, a power package on its copper
LDO_IQ = 1e-3
TJ_MOST = 125.0  # °C, the small parts' rating
DRIVER_IQ = 0.3e-3  # A a high-side driver draws from its bootstrap, leakage with it
DRIVER_UVLO_SHARE = 0.7  # a gate driver's lockout, of the gate voltage it is chosen for
BOOT_DIODE = 0.7  # V
BOOT_R = 2.0  # Ω in series with the bootstrap diode
BOOT_DROOP = 0.3  # V a bootstrap is sized to lose in one period
ISOLATED_EFFICIENCY = 0.75
RELAY_COIL = 0.4  # W holding a power relay closed
COIL_RAIL = 9.0  # V: a gate-drive rail from it up holds a relay's coil too
COIL_V = 12.0  # V of a coil's own rail where the gates are driven lower
HOLD_UP = 0.02  # s the supplies stay up on the link alone: a mains period missing


@dataclass(frozen=True)
class Load:
    name: str
    v: float  # V of the rail
    i: float  # A it draws


# What the control side draws, by rail: a microcontroller with its analogue, the sensing
# amplifiers, an encoder or resolver interface, and a bus to the rest of the product.
LOGIC = (Load("microcontroller", 3.3, 0.15), Load("current sensing", 5.0, 0.03), Load("position sensor", 5.0, 0.1),
         Load("communication", 5.0, 0.06))  # fmt: skip


@dataclass(frozen=True)
class Drive:
    """What the main stage asks of its supplies."""

    technology: str  # mosfet, gan, igbt or sic
    module_amps: float  # A, the rating of a module the switches share; 0 for discrete parts
    q_g: float  # C, one switch's gate charge across its swing
    v_on: float  # V the gate is driven to
    v_off: float  # V it is held at off (0, or negative)
    f_sw: float
    switches: int  # in the stage
    high_sides: int
    duty_max: float  # the most a high side is on in a period
    held_on: float  # s the high side may stay on without a period's refresh (0: it always switches)
    v_bus_min: float  # V: the pack at its cut-off, sagged under the peak; the mains at its low line
    v_bus_max: float
    t_air: float = T_AMBIENT
    coil: float = 0.0  # W holding the relay that connects the mains (a pack's contactor is its own management's)
    store: float = 0.0  # F of the link on the mains, which the supplies live on through a dip
    name: str = ""  # which stage's, where a product has several

    @property
    def isolated(self) -> bool:
        """Whether each high side gets an isolated bias of its own, not a bootstrap."""
        return self.technology == "sic" or self.module_amps > BOOTSTRAP_AMPS or self.v_bus_max > BOOTSTRAP_MOST


# What a switch's gate holds across its swing where its charges are not given, by technology: the
# gate charge a rated ampere usually carries.
Q_G_PER_A = {"mosfet": 1.5e-9, "gan": 0.15e-9, "sic": 3e-9, "igbt": 8e-9}


def kind_of(device: Device) -> str:
    """The switch's class as the supplies are chosen by: sic, gan, igbt or mosfet (silicon)."""
    words = device.technology.lower()
    return next((k for k in ("sic", "gan", "igbt") if k in words), "mosfet")


def gate_charge(device: Device, v_on: float, v_off: float) -> tuple[float, bool]:
    """C a switch's gate takes from off to on: its total gate charge scaled to the swing driven,
    or the class's per ampere where the datasheet gives none (said as assumed)."""
    q = device.switch.charge
    swing = v_on - v_off
    if q is not None and q.q_g is not None and q.q_g_drive:
        return q.q_g * swing / q.q_g_drive, False
    if q is not None:
        # Over the plateau the gate holds about what it took to reach it again.
        return 1.5 * (q.q_gs + q.q_gd) * swing / max(v_on, 1.0), True
    amps = device.ratings.i_nominal or 10.0
    return Q_G_PER_A[kind_of(device)] * amps * swing / 15.0, True


@dataclass(frozen=True)
class Output:
    """What a rail gives: its voltage, the current drawn from it, and what it feeds."""

    v: float  # V
    i: float  # A
    feeds: list[str]


@dataclass(frozen=True)
class Part:
    """A passive a rail is built with."""

    id: str  # "inductor" or "capacitors"
    name: str
    said: str
    loss: float  # W
    volume: float  # m³


@dataclass
class Rail:
    """A converter or a regulator and what it feeds, judged."""

    id: str
    name: str
    kind: str  # buck, flyback, ldo, bootstrap, isolated
    v_in: tuple[float, float]  # V, the range it is fed from
    v_out: float
    i_out: float
    loss: float
    tj: float | None
    said: str
    feeds: list[str]
    checks: list[guard.Check] = field(default_factory=list)
    parts: list[Part] = field(default_factory=list)  # what it is built with, beside its controller
    figures: dict[str, float] = field(default_factory=dict)
    volume: float = 0.0  # m³, its parts'
    way: str = ""  # how it is made, of the ways its kind has
    why: str = ""  # why it is made this way, in a line
    beside: list[Choice] = field(default_factory=list)  # every way it can be made, the one taken first
    own: Own | None = None  # the person's own supply in its place, by its figures
    stage: dict | None = None  # its power stage's build and parts, where it is not the integrated converter

    @property
    def level(self) -> guard.Level:
        return max((c.level for c in self.checks), default=guard.Level.ok)

    @property
    def efficiency(self) -> float:
        out = self.v_out * self.i_out
        return out / (out + self.loss) if out > 0 else 1.0


def gate_power(d: Drive) -> float:
    """W the gate drive gives the stage: each switch's gate charged and emptied every period."""
    return d.q_g * (d.v_on - d.v_off) * d.f_sw * d.switches


def bootstrap(d: Drive) -> Rail:
    """One high side's bootstrap: sized to lose BOOT_DROOP a period, refreshed while the low side
    is on, held through the longest the high side stays on."""
    t_sw = 1.0 / d.f_sw
    t_high = d.duty_max * t_sw
    charge = d.q_g + DRIVER_IQ * t_high
    c = _e6(10 * charge / BOOT_DROOP) if charge > 0 else 1e-6
    droop = charge / c
    tau = BOOT_R * c
    t_low = (1 - d.duty_max) * t_sw
    # What the low side's on-time puts back of what one period took.
    refilled = 1 - math.exp(-t_low / tau) if tau > 0 else 1.0
    v_boot = d.v_on - BOOT_DIODE
    uvlo = DRIVER_UVLO_SHARE * d.v_on
    settled = v_boot - droop / max(refilled, 1e-9)
    checks = [
        guard.Check(
            guard.Level.ok if settled > uvlo else guard.Level.fail, "refresh",
            f"refreshed in {1e9 * t_low:.0f} ns a period through {BOOT_R:g} Ω, it settles at {settled:.2f} V against the "
            f"driver's {uvlo:g} V lockout", "aux.boot",
        ),
    ]  # fmt: skip
    if d.held_on > 0:
        hold = c * (v_boot - uvlo) / DRIVER_IQ
        level = guard.Level.ok if hold > d.held_on else guard.Level.fail
        asked = f"the {_t(d.held_on)} it is asked to stay on" if math.isfinite(d.held_on) else "a stay with no end"
        checks.append(guard.Check(level, "hold", f"it holds the high side on for {_t(hold)}, against {asked}; "
                                  "a charge pump holds it for good", "aux.boot"))  # fmt: skip
    said = f"{_f(c)} from the {d.v_on:g} V rail through a diode: it loses {1e3 * droop:.0f} mV a period"
    return Rail("bootstrap", "Bootstrap, each high side", "bootstrap", (d.v_on, d.v_on), v_boot, charge * d.f_sw, 0.0,
                None, said, ["high-side gate drivers"], checks)  # fmt: skip


def isolated(d: Drive) -> Rail:
    """Each high side's isolated bias: its gate power, at the efficiency of the class."""
    each = d.q_g * (d.v_on - d.v_off) * d.f_sw * (d.switches / max(d.high_sides * 2, 1)) + DRIVER_IQ * d.v_on
    loss = d.high_sides * each * (1 / ISOLATED_EFFICIENCY - 1)  # all of them
    rating = 1.0 if each < 0.8 else 2.0 if each < 1.6 else 6.0
    level = guard.Level.ok if each <= 0.8 * rating else guard.Level.caution
    checks = [guard.Check(level, "power", f"{each:.2f} W a high side against the {rating:g} W module of the class "
                          "at 80 %", "aux.isolated")]  # fmt: skip
    said = f"+{d.v_on:g}/{d.v_off:g} V, {each:.2f} W a high side, isolated past the bus"
    return Rail("isolated", "Isolated bias, each high side", "isolated", (15.0, 15.0), d.v_on - d.v_off,
                d.high_sides * each / (d.v_on - d.v_off), loss, None, said, ["high-side gate drivers"], checks)  # fmt: skip


@dataclass(frozen=True)
class Way:
    """How a rail is stepped down from its input."""

    id: str
    name: str
    share: float = 1.0  # of the input, what the inductor's switches see
    f_times: float = 1.0  # of the class's frequency, what the inductor sees
    edges: float = 1.0  # of a two-level buck's switching loss
    iq_times: float = 1.0  # of its own draw
    ahead: float = 1.0  # the efficiency of what stands ahead of the inductor's switches
    adds: str = ""
    parts: int = 4  # its switches and diodes, wound parts and capacitors (a flyback's, with two outputs)


# A switch of half the voltage's class turns over in half the time, on the same resistance for
# its area. A three-level buck's two cells each switch half the input once a period, so its
# inductor sees half the input at twice the frequency; a divider ahead halves the input at the
# efficiency of its class.
HALF_EDGES = 0.5
DIVIDER_EFFICIENCY = 0.98
FLYING_RIPPLE = 0.05  # of half the input, on a flying capacitor
BUCK_WAYS = (
    Way("buck", "synchronous buck"),
    Way("three_level", "three-level buck", 0.5, 2.0, HALF_EDGES, 1.5, 1.0, "two more switches and a flying capacitor",
        7),
    Way("divided", "switched-capacitor divider, then a buck", 0.5, 1.0, 0.5 * HALF_EDGES, 2.0, DIVIDER_EFFICIENCY,
        "a two-to-one divider ahead: four switches and a flying capacitor", 10),
)  # fmt: skip
FLYBACK_WAYS = (
    # A switch, a transformer, a rectifier and a capacitor an output, and the clamp: a diode, a
    # resistor and a capacitor, or a switch and a capacitor.
    Way("clamped", "valley-switched flyback, its leakage burnt in a clamp", parts=9),
    Way("active_clamp", "active-clamp flyback", adds="a clamp switch and its drive", parts=8),
)
# A way's score: its loss and its passives' room, each against the common way's, the room at
# half the weight. The lowest that passes is proposed.
ROOM_WEIGHT = 0.5


@dataclass(frozen=True)
class Own:
    """A supply the person brings for a rail, by a few of its figures: a bought-in one fed where
    the rail is fed (its input range given), or a rail the product already has (none given)."""

    v_out: float  # V it gives
    amps: float  # A it is rated for
    efficiency: float | None = None  # its own, where given
    loss: float | None = None  # W it loses, where given in place of its efficiency
    v_in: tuple[float, float] | None = None  # V, the input range it takes
    start: float | None = None  # V on its input from which it runs, where given


@dataclass(frozen=True)
class How:
    """What the person has entered for a rail: the way it is made, and its values; or its own
    voltage, or a supply of their own in its place."""

    way: str = ""
    henry: float | None = None
    farad: float | None = None
    volts: float | None = None
    own: Own | None = None
    stage: auxstage.Stage | None = None  # its power stage of parts chosen, in the integrated converter's place


@dataclass(frozen=True)
class Choice:
    """One way a rail can be made, beside the others: what it loses and the room it takes."""

    id: str
    name: str
    loss: float
    volume: float
    said: str
    taken: bool
    proposed: bool = False  # the way with the best score: what is taken where none is entered
    score: float = 0.0
    passes: bool = True
    parts: int = 0


def entered(given: object, part: Callable[[str], Device] | None = None) -> dict[str, How]:
    """What was entered for the supplies' rails, read: by rail, the way it is made and its
    inductor's and output capacitors' values, how its power stage is built and from which parts
    (see auxparts; `part` gives a part held by its name), the logic rail's own voltage, or a
    supply of the person's own in a rail's place (see auxown). Nothing entered is nothing."""
    from motionsim.power import auxown, auxparts

    if given is None:
        return {}
    if not isinstance(given, dict):
        raise Refusal("the supplies' rails are entered by name, each with its way and its values")
    found = {}
    for rid, x in given.items():
        if not isinstance(x, dict) or set(x) - {
            "way",
            "henry",
            "farad",
            "volts",
            "own",
            "build",
            "switch",
            "rectifier",
        }:
            raise Refusal(f"the rail {rid} takes a way, an inductance (henry) and a capacitance (farad), how its power "
                          "stage is built (build) with its switch and its rectifier, a voltage of your own (volts) or "
                          "a supply of your own (own)")  # fmt: skip
        values = {k: x.get(k) for k in ("henry", "farad")}
        for k, v in values.items():
            if v is not None and not (isinstance(v, int | float) and math.isfinite(v) and 1e-9 <= v <= 1.0):
                raise Refusal(f"the rail {rid}'s {k} lies between 1e-9 and 1, and {v} was given")
        rail = str(rid)
        own = auxown.own_of(rail, x.get("own"))
        stage = auxparts.stage_of(rail, x, part)
        if own is not None and (x.get("way") or stage or any(v is not None for v in values.values())):
            raise Refusal(f"the rail {rail} is either made by us (a way, its values) or a supply of your own, "
                          "not both", "keep its way and values, or your own supply's figures")  # fmt: skip
        found[rail] = How(str(x.get("way") or ""), values["henry"], values["farad"], auxown.volts_of(rail, x.get("volts")),
                          own, stage)  # fmt: skip
    return found


def _way(ways: tuple[Way, ...], asked: str) -> Way | None:
    """The way asked for by name; none where none was."""
    if not asked:
        return None
    found = next((w for w in ways if w.id == asked), None)
    if found is None:
        raise Refusal(f"a rail is made as one of {', '.join(w.id for w in ways)}, and {asked} was given")
    return found


def _scores(made: list[tuple[Way, Rail]]) -> dict[str, float]:
    """Each passing way's score against the common way, the first: loss and half the room."""
    common = made[0][1]
    return {
        w.id: r.loss / common.loss + ROOM_WEIGHT * r.volume / max(common.volume, 1e-12)
        for w, r in made
        if r.level == guard.Level.ok or w is made[0][0]
    }


def _chosen(made: list[tuple[Way, Rail]], asked: Way | None) -> Rail:
    """The rail made the way asked for, else the way with the best score, with every way that
    passes beside it: what each loses or saves against the one taken, and what it adds."""
    scores = _scores(made)
    passing = [w for w, r in made if r.level == guard.Level.ok]
    best = min(passing, key=lambda w: scores[w.id]) if passing else made[0][0]
    way, taken = next((w, r) for w, r in made if w is (asked or best))
    taken.beside = [Choice(way.id, way.name, taken.loss, taken.volume, f"{taken.loss:.2f} W lost", True, way is best,
                           scores.get(way.id, 0.0), taken.level == guard.Level.ok, way.parts)]  # fmt: skip
    taken.why = _why((way, taken), made, best) if passing else "no way of making it passes here"
    for other, rail in made:
        if other is way:
            continue
        if rail.level != guard.Level.ok:
            failed = next((c.message for c in rail.checks if c.level == rail.level), "a check fails")
            taken.beside.append(Choice(other.id, other.name, rail.loss, rail.volume,
                                       f"does not pass here: {failed}", False, other is best, 0.0, False, other.parts))  # fmt: skip
            continue
        saved = taken.loss - rail.loss
        less = f"{saved:.2f} W less" if saved >= 0 else f"{-saved:.2f} W more"
        alike = abs(rail.volume - taken.volume) <= 0.05 * taken.volume
        room = "" if alike else f"{1e9 * rail.volume:.0f} mm³ of passives against {1e9 * taken.volume:.0f} mm³, "
        adds = f"with {other.adds}" if other.adds else "the common way"
        said = f"{rail.loss:.2f} W lost, {less}, {room}{adds}"
        taken.beside.append(Choice(other.id, other.name, rail.loss, rail.volume, said, False, other is best,
                                   scores[other.id], True, other.parts))  # fmt: skip
    return taken


def _against(mine: Rail, other: Rail) -> str:
    """One rail against another, in a few words: the loss, and the room where it differs."""
    saved = other.loss - mine.loss
    loss = ("about the same loss" if abs(saved) < 0.05 * other.loss
            else f"{saved:.2f} W less" if saved > 0 else f"{-saved:.2f} W more")  # fmt: skip
    if abs(mine.volume - other.volume) <= 0.05 * other.volume:
        return loss
    return f"{loss}, {1e9 * mine.volume:.0f} mm³ of passives against {1e9 * other.volume:.0f} mm³"


def _why(mine: tuple[Way, Rail], made: list[tuple[Way, Rail]], best: Way) -> str:
    """Why a rail is made the way it is: proposed for its score against the common way, or
    chosen, with what the proposed way would give."""
    way, taken = mine
    common_way, common = made[0]
    if way is not best:
        proposed = next(r for w, r in made if w is best)
        return f"chosen; the proposed {best.name} would give {_against(proposed, taken)}"
    if way is common_way:
        return "proposed: the common way, and no other scores better here" if len(made) > 1 else ""
    return f"proposed over the common {common_way.name}: {_against(taken, common)}"


def buck(rid: str, name: str, v_in: tuple[float, float], out: Output, t_air: float, how: How | None = None) -> Rail:  # fmt: skip
    """A step-down rail of the class, made the way entered, else the way with the best score,
    with the other ways beside it. An inductance or a capacitance entered is held on every way:
    the ways are scored with it, so what is proposed is the best way of using it."""
    how = how or How()
    held = How("", how.henry, how.farad, stage=how.stage)
    ways = _common(BUCK_WAYS, how)
    made = [(w, _buck((rid, name), (v_in, t_air), out, (w, held))) for w in ways]
    return _chosen(made, _way(ways, how.way))


def _common(ways: tuple[Way, ...], how: How) -> tuple[Way, ...]:
    """The ways open to a rail: all of them for the class's integrated parts, the common one
    alone for a power stage of parts chosen."""
    if how.stage is None:
        return ways
    if how.way not in ("", ways[0].id):
        raise Refusal(f"a rail made as a {how.way} is an integrated part here: its switches are not chosen",
                      f"make it as a {ways[0].name} to choose its parts, or keep the integrated converter")  # fmt: skip
    return ways[:1]


def _buck(named: tuple[str, str], fed: tuple[tuple[float, float], float], out: Output, made: tuple[Way, How]) -> Rail:  # fmt: skip
    """A synchronous buck of the class with its inductor, its output capacitors and its loop
    (see buckfilter), worst at its highest input for switching, its lowest for conduction:
    judged at both ends of its input. Made another way, its switches see a share of the input."""
    way, how = made
    v_in, t_air = fed
    lo, hi = v_in
    v_out, i_out = out.v, out.i
    f_sw = way.f_times * BUCK_F_SW
    ask = buckfilter.Ask((way.share * lo, way.share * hi), v_out, i_out, f_sw, t_air, how.henry, how.farad)
    built = buckfilter.proposed(ask)
    # A power stage of parts chosen, where it is not the class's integrated converter.
    parts = how.stage and auxstage.buck(how.stage, auxstage.BuckAsk(v_in, v_out, i_out, built.henry, f_sw, t_air,
                                                                    BUCK_R_ON))  # fmt: skip
    worst = inside = 0.0
    for k, (v, coil) in enumerate(zip((lo, hi), built.loss, strict=True)):
        # Both switches together carry the output current all period: conduction does not
        # depend on the duty; switching grows with the input.
        mine = i_out**2 * BUCK_R_ON + way.edges * v * i_out * BUCK_T_SW * BUCK_F_SW + way.iq_times * BUCK_IQ * v
        held = mine
        if parts:  # the controller keeps its own draw and drives the gates; the rest is the parts'
            mine, held = parts.loss[k] + BUCK_IQ * v, parts.drive + BUCK_IQ * v
        inside = max(inside, held)
        worst = max(worst, mine + coil + (v_out * i_out + mine + coil) * (1 / way.ahead - 1))
    tj = t_air + inside * BUCK_RTH
    checks = [*_buck_input(way, v_in, out, parts.r_on if parts else BUCK_R_ON), _hot(tj), *built.checks]
    from_ = f"{lo:.3g} V" if lo == hi else f"{lo:.3g} to {hi:.3g} V"
    said = f"{from_} in, {v_out:g} V at {1e3 * i_out:.0f} mA, {worst:.2f} W lost at the worst"
    rail = Rail(named[0], named[1], "buck", v_in, v_out, i_out, worst, tj, said, out.feeds, checks, way=way.id)
    flying = _flying(way, hi, i_out)
    rail.parts, rail.figures = [*_buck_parts(built), *flying], _buck_figures(built)
    if parts:
        _staged(rail, how.stage, parts)
    rail.volume = built.volume + sum(p.volume for p in flying)
    return rail


def _staged(rail: Rail, stage: auxstage.Stage | None, parts: auxstage.Made) -> None:
    """A rail's power stage of parts chosen, put on the rail: its parts among what it is built
    with, their checks with its own, and its hottest part's temperature."""
    from motionsim.power import auxparts

    assert stage is not None
    rail.stage = {"build": stage.build, "parts": parts.parts}
    rail.parts += [Part(rid, name, said, loss, 0.0) for rid, name, said, loss in auxparts.parts_said(parts)]
    rail.checks += parts.checks
    rail.tj = max(rail.tj or 0.0, parts.tj)


def _buck_input(way: Way, v_in: tuple[float, float], out: Output, r_on: float = BUCK_R_ON) -> list[guard.Check]:
    """A buck's input against what it needs and stands, and its shortest on-time."""
    lo, hi = way.share * v_in[0], way.share * v_in[1]
    ok, fail = guard.Level.ok, guard.Level.fail
    needs = out.v / BUCK_D_MAX + out.i * r_on
    on = out.v / max(hi, 1e-9) / (way.f_times * BUCK_F_SW)
    halved = "" if way.share == 1 else ", halved,"
    return [
        guard.Check(ok if lo >= needs and lo > BUCK_UVLO else fail, "input",
                    f"its input{halved} falls to {lo:.3g} V, against the {needs:.3g} V it needs to hold {out.v:g} V",
                    "aux.input"),
        guard.Check(ok if hi <= 0.8 * BUCK_V_MAX else fail, "voltage",
                    f"its input{halved} reaches {hi:.3g} V, against 80 % of the {BUCK_V_MAX:g} V the class stands",
                    "aux.input"),
        guard.Check(ok if on >= BUCK_ON_MIN else guard.Level.caution, "on-time",
                    f"{1e9 * on:.0f} ns on at {hi:.3g} V, against the class's {1e9 * BUCK_ON_MIN:.0f} ns shortest",
                    "aux.input"),
    ]  # fmt: skip


def _flying(way: Way, hi: float, i_out: float) -> list[Part]:
    """The flying capacitor of a way that halves the input: it carries the load for at most half
    a period and holds half the input within FLYING_RIPPLE."""
    if way.share == 1:
        return []
    half = way.share * hi
    farad = _e6(max(i_out, 1e-3) * 0.5 / (BUCK_F_SW * FLYING_RIPPLE * half))
    rated = next((c for c in buckfilter.CERAMIC_CLASSES if c >= 1.25 * half), buckfilter.CERAMIC_CLASSES[-1])
    return [Part("flying", "Flying capacitor", f"{_f(farad)} of ceramic rated {rated:g} V, holding {half:.3g} V", 0.0,
                 buckfilter.CERAMIC_ROOM * farad * rated**2)]  # fmt: skip


def _buck_parts(f: buckfilter.Filter) -> list[Part]:
    coil = f.inductor
    cans = buckfilter.CERAMIC_ROOM * f.farad * f.v_rated**2
    return [
        Part("inductor", "Inductor", f"{1e6 * f.henry:.3g} µH, {coil.said}", max(f.loss), coil.volume),
        Part("capacitors", "Output capacitors",
             f"{1e6 * f.farad:.3g} µF of ceramic rated {f.v_rated:g} V: {1e3 * f.ripple:.0f} mV of ripple, "
             f"{1e3 * f.step:.0f} mV on a step of half the load", 0.0, cans),
    ]  # fmt: skip


def _buck_figures(f: buckfilter.Filter) -> dict[str, float]:
    return {"henry": f.henry, "farad": f.farad, "ripple": f.ripple, "step": f.step, "crossover": f.crossover,
            "margin": f.margin, "ramp": f.ramp}  # fmt: skip


def flyback(v_in: tuple[float, float], outputs: list[tuple[float, float]], t_air: float, feeds: list[str],
            how: How | None = None) -> Rail:  # fmt: skip
    """A flyback of the class, its leakage's energy burnt in a clamp or given back by an active
    one: the way entered, else the way with the best score, with the other beside it."""
    how = how or How()
    ways = _common(FLYBACK_WAYS, how)
    made = [(w, _flyback(v_in, outputs, (t_air, feeds), w, how.stage)) for w in ways]
    return _chosen(made, _way(ways, how.way))


def _flyback(v_in: tuple[float, float], outputs: list[tuple[float, float]], at: tuple[float, list[str]],
             way: Way, stage: auxstage.Stage | None = None) -> Rail:  # fmt: skip
    """A flyback of the class with its transformer, its clamp, its rectifiers, its output
    capacitors and its loop (see flybackbuilt), judged at both ends of its input."""
    lo, hi = v_in
    t_air, feeds = at
    rid = "flyback"
    rated = next((c for c in FLYBACK_CLASSES if 0.8 * c >= hi), FLYBACK_CLASSES[-1])
    p_out = sum(v * i for v, i in outputs)
    ask = flybackbuilt.Ask(v_in, tuple(outputs), rated, t_air)
    built = flybackbuilt.built(ask)
    if way.id == "active_clamp":
        built.at = flybackbuilt.active(built)
    parts = None
    if stage is not None:
        # Parts chosen: the switch's and the rectifiers' loss theirs, and the part's own rating
        # held against the clamp's spike in place of the class's.
        parts, built.at = auxstage.flyback(stage, ask, built)
        built.checks = [c for c in built.checks if c.topic != "switch"]
    loss = built.loss
    inside = max(x.inside for x in built.at) if parts is None else flybackbuilt.P_CONTROL + parts.drive
    tj = t_air + inside * FLYBACK_RTH
    checks = [
        guard.Check(guard.Level.ok if lo >= FLYBACK_V_MIN else guard.Level.fail, "input",
                    f"its input falls to {lo:.3g} V, against the {FLYBACK_V_MIN:g} V the class starts from", "aux.input"),
        guard.Check(guard.Level.ok if hi <= 0.8 * rated else guard.Level.fail, "voltage",
                    f"its input reaches {hi:.3g} V, against 80 % of the {rated:g} V its class stands", "aux.input"),
        _hot(tj),
        *built.checks,
    ]  # fmt: skip
    v_main = outputs[0][0]
    said = (f"{lo:.3g} to {hi:.3g} V in, " + " and ".join(f"{v:g} V at {1e3 * i:.0f} mA" for v, i in outputs)
            + f", {loss:.2f} W lost")  # fmt: skip
    rail = Rail(rid, "Flyback from the bus", "flyback", v_in, v_main, p_out / v_main, loss, tj, said, feeds, checks)
    rail.way = way.id
    rail.parts, rail.figures, rail.volume = _flyback_parts(built, outputs, way), _flyback_figures(built), built.volume
    if parts:
        rail.parts = [p for p in rail.parts if p.id != "rectifiers"]
        _staged(rail, stage, parts)
    return rail


def _flyback_parts(b: flybackbuilt.Built, outputs: list[tuple[float, float]], way: Way) -> list[Part]:
    core = b.transformer
    cans = ", ".join(f"{1e6 * c:.3g} µF on {v:g} V" for c, (v, _) in zip(b.farads, outputs, strict=True))
    worst = max(b.at, key=lambda x: x.loss)
    return [
        Part("transformer", "Transformer",
             f"{1e3 * b.henry:.3g} mH at the primary, {b.reflected:.0f} V reflected, {core.said}",
             max(x.transformer for x in b.at), core.volume),
        Part("clamp", "Clamp", f"the leakage's energy, {100 * flybackbuilt.LEAKAGE:g} % of the primary's, "
             + ("burnt each period" if way.id == "clamped" else
                f"given back by a clamp switch but for {100 * flybackbuilt.CLAMP_KEPT:g} % of it"), worst.clamp, 0.0),
        Part("rectifiers", "Rectifiers", f"a Schottky diode on each output, {flybackbuilt.V_RECT:g} V across it",
             worst.rectifiers, 0.0),
        Part("capacitors", "Output capacitors",
             f"{cans}: {100 * b.ripple:.2g} % of ripple and {100 * b.step:.2g} % on a step of half the load, at the worst",
             0.0, b.volume - core.volume),
    ]  # fmt: skip


def _flyback_figures(b: flybackbuilt.Built) -> dict[str, float]:
    return {"henry": b.henry, "reflected": b.reflected, "ripple": b.ripple, "step": b.step,
            "crossover": b.crossover, "margin": b.margin}  # fmt: skip


def ldo(rid: str, name: str, v_in: float, out: Output, t_air: float) -> Rail:
    v_out, i_out = out.v, out.i
    loss = (v_in - v_out) * i_out + LDO_IQ * v_in
    tj = t_air + loss * LDO_RTH
    checks = [
        guard.Check(guard.Level.ok if v_in - v_out >= LDO_DROPOUT else guard.Level.fail, "dropout",
                    f"{v_in - v_out:.2f} V across it, against its {LDO_DROPOUT:g} V dropout", "aux.input"),
        _hot(tj),
    ]  # fmt: skip
    said = f"{v_in:g} V to {v_out:g} V at {1e3 * i_out:.0f} mA, {loss:.2f} W in it"
    return Rail(rid, name, "ldo", (v_in, v_in), v_out, i_out, loss, tj, said, out.feeds, checks)


def _starts_at(first: Rail) -> float | None:
    """V on the bus from which the first converter runs: a flyback's least input; a buck's
    output over its most duty, seen through the share of the bus its way puts on its switches;
    a supply of the person's own from its start or its least input (none: a rail the product
    already has, up before the drive's)."""
    if first.own is not None:
        mine = first.own
        return mine.start if mine.start is not None else mine.v_in[0] if mine.v_in else None
    if first.kind == "flyback":
        return FLYBACK_V_MIN
    share = next((w.share for w in BUCK_WAYS if w.id == first.way), 1.0)
    return max(BUCK_UVLO, first.v_out / BUCK_D_MAX / share)


def _hold_up(d: Drive, first: Rail, least: float) -> guard.Check:
    """How long the link alone keeps the supplies up once the mains is gone and the stage has
    stopped: its store between the low line and where the first converter stops (`least`)."""
    drawn = first.v_out * first.i_out + first.loss
    held = d.store * max(d.v_bus_min**2 - least**2, 0.0) / (2 * drawn) if drawn > 0 else math.inf
    return guard.Check(
        guard.Level.ok if held >= HOLD_UP else guard.Level.caution, "hold-up",
        f"with the mains gone the link keeps the supplies up for {_t(held)}, against the {_t(HOLD_UP)} of a "
        "missing period", "aux.input",
    )  # fmt: skip


def _sequence(d: Drive, rails: list[Rail], v_logic: float = 3.3) -> list[str]:
    """The order the rails come up in as the bus rises, and where the gates are let go: after the
    logic by their driver's lockout, or held off by the controller's reset where the lockout
    lies under it."""
    first = rails[0]
    least = _starts_at(first)
    logic_up = v_logic + LDO_DROPOUT  # V on the 5 V rail where the logic regulates
    # Where the gates' rail stands as the logic comes up: a flyback's outputs rise together; a
    # 5 V buck fed from the gates' rail starts once that rail can hold it; a shared rail is both.
    at = (d.v_on * logic_up / 5.0 if first.kind == "flyback" else logic_up if first.id == "rail_5"
          else 5.0 / BUCK_D_MAX)  # fmt: skip
    uvlo = DRIVER_UVLO_SHARE * d.v_on
    gates = (
        f"the gate drivers are let go at {uvlo:.3g} V on their rail, after the logic is up (with {at:.3g} V on it)"
        if uvlo > at
        else f"the gate drivers' {uvlo:.3g} V lockout lies under where the logic is up ({at:.3g} V): they are held "
        "off by the controller's reset until it runs"
    )
    up = (f"{first.name} starts once the bus passes {least:.3g} V" if least is not None
          else f"{first.name} is the product's own, up before the drive's")  # fmt: skip
    return [up, f"5 V follows, then {v_logic:g} V once 5 V passes {logic_up:g} V", gates]


def _hot(tj: float) -> guard.Check:
    level = guard.Level.ok if tj <= TJ_MOST - 25 else guard.Level.caution if tj <= TJ_MOST else guard.Level.fail
    return guard.Check(level, "temperature", f"{tj:.0f} °C, against the class's {TJ_MOST:g} °C", "aux.cooling")


def _t(s: float) -> str:
    return f"{1e3 * s:.3g} ms" if s < 1 else f"{s:.3g} s"


def _f(c: float) -> str:
    return f"{1e9 * c:.3g} nF" if c < 1e-6 else f"{1e6 * c:.3g} µF"


@dataclass
class Tree:
    rails: list[Rail]
    gate: str  # "bootstrap" or "isolated"
    why: str
    assumed: list[str]
    loads: float = 0.0  # W the rails give: the gates' charge, the logic and sensing, a coil
    sequence: list[str] = field(default_factory=list)  # the order the rails come up in

    @property
    def drawn(self) -> float:
        """W the supplies take from the bus: what their loads use and what the rails lose."""
        return self.loads + self.loss

    @property
    def loss(self) -> float:
        return sum(r.loss for r in self.rails)

    @property
    def level(self) -> guard.Level:
        return max((r.level for r in self.rails), default=guard.Level.ok)


def _high_sides(x: Drive) -> Rail:
    """A further stage's high-side supply, named for its stage."""
    rail = isolated(x) if x.isolated else bootstrap(x)
    rail.id, rail.name = f"{rail.id}_{x.name.replace(' ', '_')}", f"{rail.name}, {x.name}"
    rail.feeds = [f"{x.name}'s high-side gate drivers"]
    return rail


@dataclass(frozen=True)
class _Asked:
    """What the control side asks of the rails under the gate-drive rail, and what was entered."""

    gates: list[str]  # what the gate-drive rail feeds
    i_gate: float  # A the gates, their drivers and the high sides' supplies draw from it
    i5: float
    i33: float
    feeds5: list[str]
    feeds33: list[str]
    coil: list[tuple[float, float]]  # a relay coil's own output (V, A) where not on the gates' rail
    v_logic: float  # V of the logic rail: 3.3, or the person's own
    how: dict[str, How]


def _made(named: tuple[str, str], v_in: tuple[float, float], out: Output, d: Drive, how: How | None) -> Rail:
    """A rail made by a buck of the class, or the person's own supply in its place."""
    if how is not None and how.own is not None:
        from motionsim.power import auxown

        gates = d.v_on if any("gate drivers" in f for f in out.feeds) else None
        return auxown.own_rail(named, v_in, out, how.own, gates)
    return buck(named[0], named[1], v_in, out, d.t_air, how)


def _gate_then_five(d: Drive, a: _Asked, first: str) -> list[Rail]:
    """The gate-drive rail from the bus (a buck, or the person's own supply in the place of the
    first converter), then 5 V by a buck from it."""
    mine = a.how.get(first)
    v_gate = mine.own.v_out if mine is not None and mine.own is not None else d.v_on
    five = _made(("rail_5", "Buck to 5 V"), (v_gate, v_gate),
                 Output(5.0, a.i5 + a.i33, [*a.feeds5, f"{a.v_logic:g} V rail"]), d, a.how.get("rail_5"))  # fmt: skip
    # The 5 V buck draws its output and its loss from the gate-drive rail; a 5 V rail the product
    # already has draws nothing from it.
    fed_five = not (five.own is not None and five.own.v_in is None)
    i_five = (five.v_out * five.i_out + five.loss) / v_gate if fed_five else 0.0
    # A coil not wound for the gates' rail is, where the first converter is one's own, wound for it.
    i_coil = sum(v * i for v, i in a.coil) / v_gate
    feeds = [*a.gates, *(["relay coil"] if a.coil else []), *(["5 V rail"] if fed_five else [])]
    was = "Flyback from the bus" if first == "flyback" else f"Buck to {d.v_on:g} V"
    gate = _made((first, was), (d.v_bus_min, d.v_bus_max),
                 Output(d.v_on, a.i_gate + i_five + i_coil, feeds), d, mine)  # fmt: skip
    return [gate, five]


def _first_rails(d: Drive, a: _Asked) -> tuple[str, list[Rail]]:
    """Why the rails are made from the bus as they are, and the rails down to 5 V."""
    lo, hi = d.v_bus_min, d.v_bus_max
    first = "rail_5" if hi <= SAFE_TOUCH and d.v_on <= 5.0 else "gate_rail" if hi <= SAFE_TOUCH else "flyback"
    mine = a.how.get(first)
    logic = f"{a.v_logic:g} V"
    if first == "rail_5":
        # A gate driven at 5 V (GaN) shares the 5 V rail: one buck from the bus feeds both.
        why = f"a bus under {SAFE_TOUCH:g} V feeds one buck to 5 V for the gates and the logic, then {logic} from it"
        out = Output(5.0, a.i_gate + a.i5 + a.i33, [*a.gates, *a.feeds5, f"{logic} rail"])
        rails = [_made(("rail_5", "Buck to 5 V"), (lo, hi), out, d, mine)]
        return why, rails + [_made(("rail_coil", f"Buck to {v:g} V"), (lo, hi), Output(v, i, ["relay coil"]), d,
                                   a.how.get("rail_coil")) for v, i in a.coil]  # fmt: skip
    if mine is not None and mine.own is not None:
        why = f"your supply makes the gate-drive rail, then 5 V by a buck from it and {logic} from 5 V"
        return why, _gate_then_five(d, a, first)
    if first == "gate_rail":
        why = f"a bus under {SAFE_TOUCH:g} V feeds a buck to the gate-drive rail, then 5 V and {logic} from it"
        return why, _gate_then_five(d, replace(a, coil=[]), first)
    why = f"a bus over {SAFE_TOUCH:g} V feeds a flyback with the gate-drive rail and 5 V as its outputs"
    fly = flyback((lo, hi), [(d.v_on, a.i_gate), (5.0, a.i5 + a.i33), *a.coil], d.t_air,
                  [*a.gates, *a.feeds5, f"{logic} rail", *(["relay coil"] if a.coil else [])], mine)  # fmt: skip
    return why, [fly]


def _asked(d: Drive, logic: tuple[Load, ...], tops: list[Rail], gate_w: float, how: dict[str, How]) -> _Asked:  # fmt: skip
    """What the control side asks of its rails: the gates' rail with what hangs on it, 5 V, the
    logic's rail at its voltage, and a coil's own where it is not wound for the gates' rail."""
    # A coil is wound for the gate-drive rail where that is high enough to hold it.
    on_gate = d.coil > 0 and d.v_on >= COIL_RAIL
    # Each high side's supply (bootstrap or isolated bias) draws what it loses from the
    # gate-drive rail, with the gate power it passes on.
    i_gate = (gate_w + sum(t.loss for t in tops)) / d.v_on + (d.coil / d.v_on if on_gate else 0.0)
    logic_how = how.get("rail_33")
    v_logic = logic_how.volts if logic_how is not None and logic_how.volts is not None else 3.3
    return _Asked(
        ["gate drivers", *(["relay coil"] if on_gate else [])], i_gate,
        sum(x.i for x in logic if x.v == 5.0), sum(x.i for x in logic if x.v == 3.3),
        [x.name for x in logic if x.v == 5.0], [x.name for x in logic if x.v == 3.3],
        [(COIL_V, d.coil / COIL_V)] if d.coil > 0 and not on_gate else [], v_logic, how,
    )  # fmt: skip


def tree(d: Drive, logic: tuple[Load, ...] = LOGIC, more: tuple[Drive, ...] = (),
         entered: dict[str, How] | None = None) -> Tree:  # fmt: skip
    """The supplies of a drive's control side, from its bus to every rail, proposed and judged.
    `more` are a product's other switched stages: their gates are driven from the same rail,
    and each has its own high-side supply. A rail entered with a supply of the person's own is
    that supply, judged with the same checks as ours (see auxown)."""
    isolated_gate = d.isolated
    how = entered or {}
    tops = [isolated(d) if isolated_gate else bootstrap(d), *(_high_sides(x) for x in more)]
    gate_w = sum(gate_power(x) + DRIVER_IQ * x.v_on * x.switches for x in (d, *more))
    a = _asked(d, logic, tops, gate_w, how)
    why, rails = _first_rails(d, a)
    least = _starts_at(rails[0])
    if d.store > 0 and least is not None:
        rails[0].checks.append(_hold_up(d, rails[0], least))
    five = next((r.v_out for r in rails if r.id == "rail_5"), 5.0)
    out = Output(a.v_logic, a.i33, a.feeds33)
    named = ("rail_33", f"Linear regulator to {a.v_logic:g} V")
    mine = how.get("rail_33")
    if mine is not None and mine.own is not None:
        from motionsim.power import auxown

        rails.append(auxown.own_rail(named, (five, five), out, mine.own, None))
    else:
        rails.append(ldo(*named, five, out, d.t_air))
    rails += tops
    gate = "isolated" if isolated_gate else "bootstrap"
    loads = gate_w + d.coil + sum((a.v_logic if x.v == 3.3 else x.v) * x.i for x in logic)
    return Tree(rails, gate, f"{why}; {_reason(d)}", _assumed(d, logic, rails, how), loads,
                _sequence(d, rails, a.v_logic))  # fmt: skip


def _reason(d: Drive) -> str:
    """Why the high sides are driven as they are, in a few words."""
    if not d.isolated:
        return "the high sides are bootstrapped from the low side's rail"
    return "each high side gets an isolated bias: " + (
        "SiC parts, driven below nought" if d.technology == "sic"
        else f"a module of {d.module_amps:g} A" if d.module_amps > BOOTSTRAP_AMPS
        else f"a bus over {BOOTSTRAP_MOST:g} V"
    )  # fmt: skip


def _assumed(d: Drive, logic: tuple[Load, ...], rails: list[Rail], how: dict[str, How]) -> list[str]:
    """What the supplies rest on: the class's figures, the coil's, the control side's draw; each
    rail made of the person's own figures, and any entered for a rail this design has not."""
    made = {r.id for r in rails}
    own = [f"{r.name}: your figures, judged with our checks" for r in rails if r.own is not None]
    own += [f"{r.name}: its power stage of parts chosen, on the class's controller; a part proposed is made up by "
            "rule, not a real part" for r in rails if r.stage is not None]  # fmt: skip
    unused = [f"your figures for {rid} are not used: this design has no such rail"
              for rid, h in how.items() if (h.own is not None or h.volts is not None) and rid not in made]  # fmt: skip
    return [
        "the small supplies' parts by class, with the usual figures of the class",
        *([f"the relay coil held at {d.coil:g} W, the usual of its class"] if d.coil > 0 else []),
        "the control side's draw: " + ", ".join(f"{x.name} {1e3 * x.i:.0f} mA at {x.v:g} V" for x in logic),
        *own,
        *unused,
    ]
