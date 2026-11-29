"""The bench work a verdict asks for, in the order a board is brought up.

A verdict rests on figures nobody measured on this board: a loop inductance taken as usual, a
switching energy estimated from charges, a thermal path computed for a generic package. Each
is a kind of doubt a known bench test removes. This module names those tests for one part's
verdict and gives each its operating points, its instrument, what the tool predicts, when to
stop and which box the measured value goes in.

The order is a bring-up's: with no link voltage first, then single pulses, then the thermal
path, and the full power run last, so that no test is reached before the ones that make it
safe. Beside each is how much the verdict leans on it, from what the verdict itself already
flags (a check it cannot decide, a design action, the assumption that leads the junction's
range); the plan names the one it leans on most. Nothing is solved again to say so.

The plan orders the bench work. It never says a test can be left out.
"""

from __future__ import annotations

from typing import Any

from motionsim.guard import WORTH_SAYING
from motionsim.text import written

# The share of a voltage rating a test is stopped at; where the link is already above it, the
# stop is half way from the link to the rating.
STOP_SHARE = 0.9
STEPS = (0.5, 0.75, 1.0)
# K under the junction's limit a case is stopped at where the tool predicts no case temperature.
CASE_UNDER = 50.0

# Which doubt each note of the engine belongs to. A code not named here asks no test of its own.
SWITCHING = frozenset(
    {
        "charge-estimate",
        "output-charge-scaled",
        "output-charge-beyond-curve",
        "recovery-charge-assumed",
        "voltage-beyond-test",
        "voltage-scaled",
        "voltage-along-figure",
        "current-beyond-table",
        "current-below-data",
        "cold-energy-taken",
        "hot-temperature-taken",
        "plateau-taken",
        "gate-source-charge-taken",
        "typical-values",
    }
)
CONDUCTION = frozenset(
    {
        "single-temperature",
        "temperature-beyond-data",
        "current-beyond-curve",
        "table-points",
        "resistance-rise-assumed",
        "reverse-drop-assumed",
    }
)
OVERSHOOT = frozenset({"overshoot-unchecked", "overshoot-near-rating", "overshoot-above-rating"})
THERMAL = frozenset({"junction-to-air-taken", "cooling-sized", "case-taken-as-sink"})
DEAD_TIME = frozenset({"dead-time-estimated", "dead-time-taken"})
BY_CODE = (
    (OVERSHOOT, "overshoot"),
    (SWITCHING, "switching"),
    (CONDUCTION, "conduction"),
    (THERMAL, "thermal_path"),
    (DEAD_TIME, "dead_time"),
)

# Which test answers a check that is not passed, by the check's topic.
TOPIC = {
    "gate": "gate",
    "voltage": "overshoot",
    "temperature": "temperature",
    "dead time": "dead_time",
    "braking": "braking",
    "link": "braking",
    # A motor that charges the link when the drive stops switching at speed: read on the link too.
    "trip": "braking",
}

# The tests in the order a board is brought up: no link voltage, single pulses, the thermal
# path, then power.
TITLE = {
    "dead_time": "Dead time as the board makes it",
    "switching": "Switching energy, by double pulse",
    "overshoot": "Turn-off overshoot at the peak current",
    "gate": "The gate held off through the other switch's edge",
    "conduction": "On-state voltage, hot",
    "thermal_path": "The thermal path from case to air",
    "temperature": "Temperature at the design point",
    "braking": "The link voltage when the motor gives energy back",
}
ORDER = tuple(TITLE)

# How much the verdict leans on a test, by its score, in a word.
RANK = {
    3.0: "decides the verdict",
    2.0: "design action",
    1.5: "widest doubt",
    1.0: "estimated",
    0.5: "confirms the rest",
}

GRAVITY = {"caution": 1, "undecided": 2, "fail": 3}

INSTRUMENT = {
    "switching": "current shunt or Rogowski coil of 100 MHz or more, differential voltage probe of 200 MHz or more, "
    "the two deskewed",
    "overshoot": "voltage probe of 200 MHz or more with the shortest ground, at the device's own pins",
    "gate": "probe with a spring ground across the gate and its return pin, on the switch that is off",
    "dead_time": "two probes on the two gate signals of one leg, the same model, deskewed",
    "conduction": "a pulsed current source or curve tracer, a voltmeter with its own sense wires at the pins, a "
    "thermocouple on the case",
    "thermal_path": "DC supply, thermocouples on the case and on the heatsink or board, a meter for the power",
    "temperature": "thermocouple on the case of the hottest switch, or a thermal camera on a board painted matt",
    "braking": "voltage probe on the link, current probe on the supply",
}

CHANGES = {
    "switching": "give the measured energies as the part's double-pulse data (Device step): the estimate is replaced",
    "overshoot": "give your board's loop inductance (Gate drive and layout): the gate resistors are chosen again",
    "gate": "give the gate's level when off, or fit a Miller clamp (Gate drive and layout)",
    "dead_time": "give the dead time measured (Gate drive and layout)",
    "conduction": "give the hot on-state figure in the part's file: the conduction loss is worked out on it",
    "thermal_path": "give the measured resistance as the cooling's own figure (Supply and design point)",
    "temperature": "a case warmer than predicted means a loss or a thermal path worse than taken: go back to the "
    "switching and thermal tests before trusting the margin",
    "braking": "give the link capacitance (Load step, under Starting, heatsink and DC link) or the supply's kind "
    "(Supply and design point)",
}


def _amps(value: float) -> str:
    return f"{written(value, 3)} A"


def _volts(value: float) -> str:
    return f"{written(value, 3)} V"


def _steps(value: float, unit: str) -> str:
    return ", ".join(f"{written(share * value, 3)} {unit}" for share in STEPS)


def _flagged(candidate: dict, motion: dict | None) -> list[tuple[str, dict]]:
    """The checks not passed, of the design point and of the motion, each with the test that
    answers it. A check on the data that leaves the verdict undecided is a switching figure the
    datasheet did not give (a recovery or an output charge): the double pulse measures the
    energy it is part of."""
    # One line a subject: the design point and the motion each check it, at their own instant, and
    # a bench test reads it once. The graver of the two is kept, and the motion's where they are alike.
    kept: dict[tuple[str, str], dict] = {}
    for check in list(candidate.get("checks") or []) + list((motion or {}).get("checks") or []):
        if check.get("level") in ("ok", None):
            continue
        test = TOPIC.get(check.get("topic"))
        if test is None and check.get("topic") == "data" and check.get("level") == "undecided":
            test = "switching"
        if not test:
            continue
        held = kept.get((test, check["topic"]))
        if held is None or GRAVITY.get(check["level"], 0) >= GRAVITY.get(held["level"], 0):
            kept[(test, check["topic"])] = check
    return [(test, check) for (test, _), check in kept.items()]


def _raised(candidate: dict, conditions: dict, motion: dict | None) -> dict[str, list[str]]:
    """Each test asked for, with the doubts it removes in the verdict's own words."""
    result = candidate["result"]
    found: dict[str, list[str]] = {}

    def add(test: str, text: str) -> None:
        if text not in found.setdefault(test, []):
            found[test].append(text)

    for note in result.get("codes") or []:
        for codes, test in BY_CODE:
            if note.get("code") in codes:
                add(test, note["text"])
    for assumed in result.get("assumptions") or []:
        add("thermal_path" if "heatsink" in assumed or "board" in assumed else "temperature", assumed)
    # A figure typed is not a figure measured: its test stays on the plan, and says whose it rests on.
    if conditions.get("l_loop") in ("", None):
        add(
            "overshoot",
            "loop inductance not given: where the overshoot is checked, it is on a usual figure, not your board's",
        )
    else:
        add("overshoot", "the overshoot is worked out on the loop inductance you gave, not yet read on this board")
    if conditions.get("t_dead") in ("", None):
        add("dead_time", "dead time taken by the tool, not measured on the gate driver")
    else:
        add("dead_time", "the dead time is the one you gave, not yet read on the two gates of a leg")
    shared = _shared(conditions)
    if shared > 1:
        add(
            "conduction",
            f"{shared} devices share a switch's current: the share of the one that carries most is taken from the "
            "datasheet's spread, not measured",
        )
    for test, check in _flagged(candidate, motion):
        add(test, check["message"])
    add("temperature", "the total loss and the thermal path are checked together in this one reading")
    return found


def _shared(conditions: dict) -> int:
    """Devices in parallel in each switch, as the conditions give them; one where they do not."""
    try:
        return max(int(float(conditions.get("parallel") or 1)), 1)
    except (TypeError, ValueError):
        return 1


def _rank(test: str, candidate: dict, motion: dict | None, conditions: dict) -> tuple[float, str]:
    """How much the verdict leans on what a test measures, and why, from the verdict itself."""
    mine = [check for found, check in _flagged(candidate, motion) if found == test]
    if any(c.get("level") == "undecided" for c in mine):
        return 3.0, "the verdict is undecided until this is known"
    if mine:
        return 2.0, "the verdict asks a design action that this measurement confirms or clears"
    low, high = candidate["result"].get("tj_range") or (None, None)
    leads = test == "thermal_path" and candidate["result"].get("range_lead") == "mounting"
    if leads and low is not None and high is not None and high - low >= WORTH_SAYING:
        return 1.5, f"it is the largest part of the junction's range ({written(low, 3)} to {written(high, 3)} °C)"
    if test == "temperature":
        return 0.5, "it confirms the others together"
    given = {"overshoot": "l_loop", "dead_time": "t_dead"}.get(test)
    if given and conditions.get(given) not in ("", None):
        return 0.5, "it confirms the figure you gave"
    return 1.0, "the verdict rests on a figure estimated here, not measured"


def _stop_voltage(facts: dict) -> float:
    """V across a switch a test is stopped at: 90% of the rating, or half way from the link to
    the rating where the link is already above that. Always above the link, under the rating."""
    return max(STOP_SHARE * facts["v_max"], 0.5 * (facts["v_dc"] + facts["v_max"]))


def _points(test: str, facts: dict) -> list[str]:
    v, i, f = facts["v_dc"], facts["i_peak"], facts["f_sw"]
    shared = facts.get("parallel", 1)
    whole = f", through the {shared} devices of the switch together" if shared > 1 else ""
    if test in ("switching", "overshoot"):
        return [
            f"link voltage in steps: {_steps(v, 'V')}",
            f"current at the second pulse in steps: {_steps(i, 'A')}{whole}",
            "case at 25 °C, then heated to the case temperature predicted",
        ]
    if test == "gate":
        return [
            f"link at {_volts(v)}, the other switch turned on into {_amps(i)}, in the same steps as the double pulse"
        ]
    if test == "dead_time":
        return [f"no link voltage; the gate driver powered, switching at {written(f / 1000.0, 3)} kHz"]
    if test == "conduction":
        return [
            f"current pulses of under a millisecond in steps: {_steps(i, 'A')}{whole}, no switching, "
            "the case heated to the temperature predicted; never held as direct current",
            *(
                [
                    "the current of each device read on its own, hot: the largest share is what its rating is held against"
                ]
                if shared > 1
                else []
            ),
        ]
    if test == "thermal_path":
        return ["a steady DC loss near the loss predicted for one switch, held until the case stops rising"]
    if test == "braking":
        return [
            "the motion's hardest braking, first at half its speed",
            *(
                ["a trip at speed: the switching stopped at a quarter of the top speed, then higher in steps"]
                if facts.get("trip")
                else []
            ),
        ]
    return [
        f"the design point ({facts['point']}), the link at {_volts(v)}, {written(f / 1000.0, 3)} kHz, "
        "first at half the torque, then held until the case stops rising"
    ]


def _first_two(tests: list[dict[str, Any]], ranks: dict[str, tuple[float, str]]) -> str:
    """Where the bench time is short: the two tests the verdict gains most from, by its own
    ranking, said in the order they are run. The order still holds for what comes before them."""
    if len(tests) <= 2:
        return ""
    two = sorted(tests, key=lambda t: -ranks[t["id"]][0])[:2]
    a, b = (t["title"][0].lower() + t["title"][1:] for t in tests if t in two)
    return (
        f" With bench time for two only, the verdict gains most from {a} and {b}; the tests before them in "
        "the order are what make them safe to run."
    )


def _predicted(test: str, candidate: dict, facts: dict) -> str | None:
    result = candidate["result"]
    if test == "temperature":
        low, high = result.get("tj_range") or (None, None)
        band = (
            f"; junction {written(result['tj_peak'], 3)} °C ({written(low, 3)} to {written(high, 3)} °C)"
            if low is not None and high is not None
            else ""
        )
        case = result.get("t_case")
        said = f"case about {written(case, 3)} °C" if case is not None else "the case temperature is not predicted here"
        return f"{said}, loss {written(result['loss'], 3)} W for the stage{band}"
    if test == "switching":
        return f"switching loss {written(result['switching'], 3)} W for the stage at {written(facts['f_sw'] / 1000.0, 3)} kHz"
    if test == "conduction":
        return f"conduction loss {written(result['conduction'], 3)} W for the stage"
    return None


def _case_stop(candidate: dict, facts: dict) -> str:
    """A case temperature to stop at, always a figure."""
    margin = candidate.get("margin")
    case = candidate["result"].get("t_case")
    if case is None:
        return (
            f"stop if the case passes {written(facts['tj_max'] - CASE_UNDER, 3)} °C, "
            f"{written(CASE_UNDER, 2)} K under the junction's limit: no case temperature is predicted here"
        )
    if margin is None or margin <= 0:
        return f"stop if the case passes the {written(case, 3)} °C predicted: the junction has no margin left to give"
    return (
        f"stop if the case passes {written(case + 0.5 * margin, 3)} °C: about half the junction's margin is then "
        "used, if the loss is as predicted"
    )


def _abort(test: str, candidate: dict, facts: dict) -> list[str]:
    stops = []
    if test == "braking":
        stops.append(
            "stop if the link passes the voltage the braking check above gives as its ceiling; "
            f"never past {_volts(_stop_voltage(facts))}"
        )
    if test in ("switching", "overshoot", "gate", "temperature"):
        stop = _stop_voltage(facts)
        stops.append(
            f"stop if the voltage across a switch reaches {_volts(stop)} "
            f"({round(100 * stop / facts['v_max'])}% of its rating)"
        )
    if test in ("switching", "overshoot", "gate", "conduction"):
        stops.append(f"never above {_amps(facts['i_peak'])}, the design's peak current")
    if test in ("temperature", "thermal_path", "conduction"):
        stops.append(_case_stop(candidate, facts))
    if test == "gate":
        stops.append("stop if the gate of the switch that is off comes within a volt of its threshold")
    return stops


def _hazards(test: str, facts: dict) -> list[str]:
    out = []
    if test not in ("dead_time", "conduction", "thermal_path"):
        out.append(f"the link holds charge at {_volts(facts['v_dc'])}: discharge it and check before touching")
    if test in ("temperature", "thermal_path", "conduction"):
        out.append("hot surfaces: the case and the heatsink stay hot after the power is off")
    if test in ("temperature", "braking"):
        out.append("a turning shaft: guard it, and keep the load clear")
    if test in ("switching", "overshoot", "gate"):
        out.append("a failed switch shorts the link: fuse it, and stand clear of the first pulses")
    return out


def plan(candidate: dict, conditions: dict, facts: dict, motion: dict | None = None) -> dict:
    """The lab plan of one part's verdict. `facts` are the figures of the design the tests are
    run at: v_dc, f_sw, i_peak (of a switch, all its devices together), parallel, v_max, tj_max
    and the design point in words."""
    name = candidate.get("name", "the part")
    if candidate.get("result") is None or candidate.get("level") == "fail":
        return {
            "device": name,
            "tests": [],
            "most": None,
            "lead": f"{name} is ruled out on this design: there is nothing to take to the bench until it passes.",
            "note": "",
        }
    raised = _raised(candidate, conditions, motion)
    ranks = {test: _rank(test, candidate, motion, conditions) for test in raised}
    # A trip at speed that charges the link is read on the link, in the same test as the braking.
    facts = {**facts, "trip": any(c.get("topic") == "trip" for _, c in _flagged(candidate, motion))}
    tests: list[dict[str, Any]] = [
        {
            "id": test,
            "title": TITLE[test],
            "why": ranks[test][1],
            # The same in a word, for a surface with no room for the sentence.
            "rank": RANK[ranks[test][0]],
            "removes": raised[test],
            "points": _points(test, facts),
            "instrument": INSTRUMENT[test],
            "predicted": _predicted(test, candidate, facts),
            "stop": _abort(test, candidate, facts),
            "hazards": _hazards(test, facts),
            "then": CHANGES[test],
        }
        for test in ORDER
        if test in raised
    ]
    most = max(tests, key=lambda t: ranks[t["id"]][0])
    # With nothing flagged, every test confirms an estimate alike: none is named above the others.
    flagged = ranks[most["id"]][0] > 1.0
    title = most["title"][0].lower() + most["title"][1:]
    leans = (
        f"The verdict leans most on {title}: {most['why']}."
        if flagged
        else "The verdict flags none of them above the others: each confirms a figure it estimated."
    )
    return {
        "device": name,
        "tests": tests,
        # The test the verdict leans on most, wherever it stands in the order.
        "most": most["id"] if flagged else None,
        "lead": f"{len(tests)} test{'' if len(tests) == 1 else 's'} for {name}, in the order a board is brought up. "
        f"{leans}{_first_two(tests, ranks) if flagged else ''}",
        "note": "The order is a bring-up's: no test is reached before the ones that make it safe to run. It does not "
        "say that a test left off this list can be skipped: every figure here is an estimate until it is measured.",
    }


def markdown(found: dict) -> list[str]:
    """The plan as a section a technician can follow with the tool closed."""
    lines = ["## Lab plan: what to measure, in order", "", found["lead"], ""]
    for n, test in enumerate(found["tests"], 1):
        lines += [f"### {n}. {test['title']}", "", f"- Why: {test['why']}."]
        lines += [f"- Removes: {text}." for text in test["removes"]]
        lines += [f"- Run at: {text}." for text in test["points"]]
        lines.append(f"- Instrument: {test['instrument']}.")
        if test["predicted"]:
            lines.append(f"- Predicted: {test['predicted']}.")
        lines += [f"- Limit: {text}." for text in test["stop"]]
        lines += [f"- Hazard: {text}." for text in test["hazards"]]
        lines += [f"- Then: {test['then']}.", ""]
    if found["note"]:
        lines += [found["note"], ""]
    return lines
