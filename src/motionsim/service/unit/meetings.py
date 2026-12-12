"""The places the unit's stages meet that decide whether it works, each said with its figure."""

from __future__ import annotations

import functools
import math

from motionsim import guard
from motionsim import pack as packs
from motionsim.control import power_loops as loops
from motionsim.control import three_level_loops as tl
from motionsim.power import ac_out, system, three_level
from motionsim.power.system import stability
from motionsim.service.unit.levels import _level, _limit
from motionsim.service.unit.together import finding
from motionsim.service.validate import _number


def _start(unit: system.Unit, u: dict, v_bus: float) -> dict | None:
    """A motor started across the line on the output, through the control: whether it starts,
    how deep the voltage dips and how long it takes."""
    kw = (u.get("load") or {}).get("motor_kw")
    if not kw:
        return None
    kw = _number(kw, "motor to start", low=0.1, high=1e4, field="load.motor_kw")
    # Three-level legs start it on their own filter and loops, their neutral point held.
    c_half = 2.0 * system.capacitors.bus_capacitance(unit) if unit.legs != "two" else 0.0
    return dict(_motor_started(unit.output, unit.rated_va, v_bus, unit.inverter.f_sw or 20e3, kw, c_half))


@functools.lru_cache(maxsize=32)
def _motor_started(
    output: ac_out.Output, rated_va: float, v_bus: float, f_sw: float, kw: float, c_half: float = 0.0
) -> dict:
    """The start, worked out once for the figures it rests on: a part swapped elsewhere in the
    unit leaves it as it was. A copy is given each time. c_half: each half of the bus where the
    legs have three levels, nought where they have two."""
    sizing = three_level.sized_filter if c_half else ac_out.sized_filter
    flt = sizing(output, rated_va, v_bus, f_sw)
    i_limit = 2.0 * math.sqrt(2) * rated_va / (math.sqrt(3) * output.v_ll)
    g = loops.forming_tuned(output.v_ll, output.f, flt.henry, flt.farad, f_sw, i_limit)
    motor = loops.motor_for(kw, 4, output.v_ll, output.f, at=0.02)
    connected = loops.Connected(motors=(motor,))
    if c_half:
        ran = tl.forming3_through(tl.forming3_tuned(g, c_half, v_bus), tl.Halves(v_bus, c_half), 1.5, connected).ac
    else:
        ran = loops.forming_through(g, v_bus, 1.5, connected)
    return {
        "kw": kw,
        "started": bool(ran.started),
        "start_time": ran.start_time,
        "dip": ran.dip,
        "recover": ran.recover,
        "i_peak": ran.i_peak,
        "i_limit": ran.i_limit,
    }


def _one(iid: str, title: str, level: str, said: str, figure: dict | None = None) -> dict:
    return {"id": iid, "title": title, "level": level, "said": said, "figure": figure}


def _back(unit: system.Unit, load: dict, back_full: system.Back, back_cold: system.Back) -> dict | None:
    """Power coming back from the loads, into a full pack and into a cold one."""
    back = back_cold.limit or back_full.limit
    if back is not None and back.level is guard.Level.fail:
        return _one("back", "Power coming back", "fail", back.words, {"value": back_cold.p_pack, "unit": "W"})
    if not load.get("back_kw"):
        return None
    frozen = ", and a resistor on the bus takes it when the cells are frozen" if unit.pack.absorber else ""
    return _one(
        "back", "Power coming back", "ok",
        f"{load['back_kw']:g} kW given back reaches the pack as {back_full.p_pack / 1e3:.3g} kW; full and warm it takes "
        f"{back_full.taken / 1e3:.3g} kW{frozen}",
        {"value": back_full.taken, "unit": "W"},
    )  # fmt: skip


def _started(start: dict | None) -> dict | None:
    """A motor started across the line: whether the inverter's current limit lets it run up."""
    if start is None:
        return None
    if start["started"]:
        return _one(
            "start", "Starting a motor", "ok" if start["dip"] < 0.3 else "caution",
            f"a {start['kw']:g} kW motor started across the line runs up in {start['start_time']:.2g} s; the output "
            f"dips {start['dip']:.0%} while the inverter holds its current at {start['i_limit']:.0f} A",
            {"value": start["start_time"], "unit": "s"},
        )  # fmt: skip
    return _one(
        "start", "Starting a motor", "fail",
        f"a {start['kw']:g} kW motor does not start: the inverter's current limit holds the output {start['dip']:.0%} "
        "under its voltage, and the motor stalls. A soft starter or a larger inverter starts it",
        {"value": start["dip"], "unit": ""},
    )  # fmt: skip


def _bus(unit: system.Unit, usual: system.Running) -> dict:
    """The AC voltage the bus makes: the boost's room over what the output needs, or the pack's own."""
    inv = usual.inverter
    if unit.boost is None or inv is None:
        return _one(
            "bus", "The voltage the bus makes", "ok",
            f"the pack alone makes {unit.output.v_ll:g} V down to its last tenth, cold",
        )  # fmt: skip
    least = inv.v_bus_least
    return _one(
        "bus", "The voltage the bus makes", "ok" if unit.boost.v_bus >= least else "fail",
        f"{unit.output.v_ll:g} V takes a bus of {least:.0f} V; the boost holds it at {unit.boost.v_bus:.0f} V whatever the "
        f"charge, from {unit.pack.ocv(packs.LOW):.0f} V nearly empty to {unit.pack.v_full:.0f} V full",
        {"value": least, "unit": "V"},
    )  # fmt: skip


def _held_still(m: stability.Margin | None) -> dict | None:
    """Whether the bus holds still under what its stages draw: the boost's loops, nearly empty,
    against the inverter and the 12 V supply drawing their power whatever the bus does."""
    if m is None:
        return None
    level = m.level.name
    if not m.stable:
        said = (
            f"the boost's bus loop against what the stages draw at full load, nearly empty: the bus swings at "
            f"about {m.at:.0f} Hz and does not settle; a larger bus bank or a slower bus loop holds it"
        )
    else:
        said = (
            f"the boost's bus loop against what the stages draw at full load, nearly empty: "
            f"{m.vector:.2f} from swinging, {stability.ENOUGH:g} the least kept, closest at {m.at:.0f} Hz"
        )
        if level != "ok":
            said += "; a larger bus bank or a slower bus loop gives it more"
    return _one("still", "The bus holding still", level, said, {"value": m.vector, "unit": ""})


def _spoken(seconds: float) -> str:
    return {10.0: "10 s", 60.0: "a minute", 600.0: "10 minutes", 3600.0: "an hour"}.get(seconds, f"{seconds:g} s")


def _heat(unit: system.Unit, load: dict, hot: float, spells: list[system.Spell]) -> dict:
    """What the unit holds for each spell in hot air, nearly empty with cold cells, from its
    rating with its heatsinks settled: the hour against the rating, the shorter spells as the
    surges it carries."""
    rated_kw = unit.rated_va * load["pf"]
    hour = spells[-1]
    runs: list[str] = []
    # Spells held to the same figure by the same limit are said together.
    for s in spells:
        why = f" (the {s.limit.stage}'s {s.limit.topic})" if s.limit else ""
        said = f"{s.p / 1e3:.3g} kW for {_spoken(s.seconds)}"
        if runs and runs[-1].startswith(f"{s.p / 1e3:.3g} kW for ") and runs[-1].endswith(why):
            runs[-1] = runs[-1].removesuffix(why) + f" and {_spoken(s.seconds)}{why}"
        else:
            runs.append(said + why)
    return _one(
        "heat", "Heat over time", "ok" if hour.p >= rated_kw else "fail",
        f"in {hot:g} °C air, nearly empty with cold cells, it holds " + "; ".join(runs)
        + f", against its rated {rated_kw / 1e3:.3g} kW at a power factor of {load['pf']:g}",
        {"value": hour.p, "unit": "W", "spells": [{"seconds": x.seconds, "w": x.p, "limit": _limit(x.limit)} for x in spells]},
    )  # fmt: skip


def _unbalanced(ub: system.Unbalanced | None) -> dict | None:
    """The inverter's hottest leg under the heaviest phase."""
    if ub is None:
        return None
    above = f"its heaviest phase {ub.share:.0%} above the average"
    if ub.limit is not None or ub.tj is None:
        words = ub.limit.words if ub.limit else "the inverter does not make the output"
        return _one("unbalance", "An unbalanced load", "fail", f"with {above}: {words}")
    room = ub.tj_max - ub.tj
    return _one(
        "unbalance", "An unbalanced load", "ok" if room >= system.MARGIN else "caution",
        f"with {above}, that phase's leg peaks at {ub.tj:.0f} °C, {room:.0f} K under its {ub.tj_max:g} °C rating, "
        f"over a heatsink the three legs warm to {ub.t_sink:.0f} °C",
        {"value": ub.tj, "unit": "°C"},
    )  # fmt: skip


def _charging(
    unit: system.Unit, ac: system.Charging | None, dc: system.Charging | None, plug: system.Plugged | None, kw: float
) -> dict | None:
    """How long the pack takes to fill, from an AC point and from a DC fast charger."""
    if ac is None or unit.chargers is None:
        return None
    if ac.hours:
        said = f"{ac.hours:.3g} h from a {unit.chargers.inlet / 1e3:g} kW AC point (held by {ac.held_by})"
    else:
        said = "no charge from the AC point"
    if dc is not None and dc.hours:
        said += (
            f", {dc.hours:.2g} h on a DC fast charger (held by {dc.held_by}), which stops the output while it charges"
        )
    if plug is not None:
        lasts = f"one charge lasts {plug.hours:.3g} h" if plug.hours else "the chargers keep up"
        said += (
            f"; plugged in while it runs {kw / 1e3:g} kW, {lasts}, and it runs without end up to "
            f"{plug.endless / 1e3:.3g} kW"
        )
    level = _level(*(x.level for x in ac.limits)) if ac.limits else "ok"
    return _one("charge", "Charging", level, said, {"value": ac.hours, "unit": "h"})


def _twelve(u: dict) -> dict | None:
    """Whether the 12 V battery still wakes the unit after it has stood asleep."""
    a = u.get("aux")
    if not a:
        return None
    sleep = _number(a.get("sleep_w"), "standby draw", low=0, high=1e3, field="aux.sleep_w")
    ah = _number(a.get("battery_ah"), "12 V battery", low=1, high=1e4, field="aux.battery_ah")
    days = None if sleep == 0 else ah * 12 * 0.5 / sleep / 24  # to half its charge, where it still starts the unit
    asleep = "nothing draws it while the unit sleeps" if days is None else (
        f"{sleep:g} W asleep takes it to half its charge in {days:.0f} days"
    )  # fmt: skip
    return _one(
        "twelve", "The 12 V battery", "ok" if days is None or days >= 14 else "caution",
        f"the unit wakes from its 12 V battery: {asleep}; while the unit runs, its 12 V supply keeps it charged",
        {"value": days, "unit": "days"},
    )  # fmt: skip


def _interactions(unit: system.Unit, u: dict, cases: dict, found_in: dict) -> list[dict]:
    """The places the stages meet, each a sentence with its level. Where the bus does not make
    the output at all, that is said once, and what follows from it is not judged."""
    load = u["load"]
    f = found_in
    short = next(
        (r.first for r in (cases["usual"]["_r"], cases["worst"]["_r"]) if r.first and r.first.topic == "bus"), None
    )
    if short is not None:
        found: list[dict | None] = [_one("bus", "The voltage the bus makes", "fail", short.words)]
        found += [
            _one(iid, title, "undecided", "not judged: the output is not made from this bus")
            for iid, title in (
                ("back", "Power coming back"),
                ("start", "Starting a motor"),
                ("heat", "Heat over time"),
                ("unbalance", "An unbalanced load"),
            )
        ]
    else:
        found = [
            _back(unit, load, f["back_full"], f["back_cold"]), _started(f["start"]), _bus(unit, cases["usual"]["_r"]),
            _heat(unit, load, u["air"]["hot"], f["spells"]), _unbalanced(f["unbalanced"]),
            _held_still(f.get("still")), finding(f.get("together"), bool(load.get("motor_kw"))),
        ]  # fmt: skip
    found += [_charging(unit, f["ac"], f["dc"], f["plugged"], f["kw"]), _twelve(u)]
    return [x for x in found if x is not None]
