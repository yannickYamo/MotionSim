"""The front end of a drive fed from the mains, for the page and the command line: which
stage suits the design, what each of them loses there, and the checks on the one chosen."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from motionsim import front_end as fe
from motionsim import guard
from motionsim.control import front_end as fe_control
from motionsim.control import three_level_loops as levels
from motionsim.drivers import at_speed_and_torque
from motionsim.engine.limits import hottest
from motionsim.engine.point import ThermalRunaway
from motionsim.errors import Refusal
from motionsim.motor import Unreachable
from motionsim.package.materials import family
from motionsim.recommend import choose_gate_drive
from motionsim.service import stageclass
from motionsim.service.shapes import _checks, level_of
from motionsim.service.validate import _conditions, _motor, _number, point
from motionsim.service.verdict.common import _gate, _sound, _switched, _unreachable
from motionsim.service.workspace import MADE_UP, Workspace
from motionsim.text import written

# Under this power drawn from the mains, the limits on its harmonics ask nothing of most
# equipment (IEC 61000-3-2: 75 W), and a rectifier alone is the stage to have.
NO_SHAPING_UNDER = 75.0
# A stage is "as good" within this share of the least loss: the simpler one is then taken.
AS_GOOD = 0.10
# The link is held this far over what the motor needs, so the current loop keeps its room.
ROOM = 1.05
ORDER = ("rectifier", "boost", "interleaved", "totem_pole", "six_pulse", "vienna", "active", "t_type")
# Stages shown among the choices and worked out in full where they are asked for, never the one
# recommended: three levels' twelve switches and a link in two halves are the builder's choice,
# not one the loss alone makes.
ON_REQUEST = frozenset({"t_type"})
# A T-type front end asked for is taken through a step from STEP_FROM of its link's power to all
# of it, then braking at BRAKING of it, its control on the link's two halves (`held_through`).
STEP_FROM, BRAKING = 0.2, 0.5
# The link where none is given: what holds its ripple to this share at the mains' frequency
# (as the drive's control sizes it, service/control/linking.py).
LINK_RIPPLE = 0.05
# Its controller runs once a switching period, up to this rate.
MOST_RATE = 100e3


def mains(data: dict) -> fe.Mains:
    """The mains as the page or a file gives it: its voltage, its frequency, its phases. A
    frequency left out is 50 Hz; one given is held to 15 to 1000 Hz, so 0 Hz is refused and
    never taken for the default."""
    given = data.get("mains") or {}
    phases = given.get("phases") or 1
    if str(phases) not in ("1", "3"):
        raise Refusal(f"a mains has one phase or three, and {phases} was given", field="mains.phases")
    hertz = 50 if given.get("f") in ("", None) else given["f"]
    return fe.Mains(
        _number(given.get("v"), "mains voltage", low=20, high=1000, field="mains.v"),
        _number(hertz, "mains frequency", low=15, high=1000, field="mains.f", unit="Hz"),
        int(phases),
    )


def returns(data: dict) -> bool:
    """Whether the front end a request names gives braking energy back to the mains."""
    kind = fe.TOPOLOGIES.get((data.get("front_end") or {}).get("topology") or "")
    return kind is not None and kind.returns


def _settings(data: dict) -> dict:
    given = data.get("front_end") or {}

    def number(key: str, name: str, low: float, high: float) -> float | None:
        value = given.get(key)
        return None if value in (None, "") else _number(value, name, low=low, high=high, field=f"front_end.{key}")

    c_link = data.get("c_link")
    return {
        "topology": given.get("topology") or None,
        "f_sw": number("f_sw", "front end's switching frequency", 1e3, 1e7),
        "v_dc": number("v_dc", "DC-link voltage", 1, 2000),
        "device": given.get("device") or None,
        "capacitance": _number(c_link, "DC-link capacitance", low=1e-9, field="c_link") if c_link else None,
    }


class _Design:
    """The inverter's side of a request: what it draws from the link at a link voltage."""

    def __init__(self, data: dict, workspace: Workspace) -> None:
        self.motor = _motor(data["motor"])
        self.base = _conditions(data["conditions"] | {"v_dc": data["conditions"].get("v_dc") or 100}, self.motor)
        self.rpm, self.torque = point(data["conditions"])
        self.conditions = data["conditions"]
        self.device = workspace.device(data["device"])
        self._found: dict[float, tuple] = {}

    def at(self, v_dc: float):
        """The motor's point on a link of v_dc: the inverter's conditions there, what the
        stage and the motor draw from the link (W), and the point itself."""
        if v_dc not in self._found:
            op = replace(self.base, v_dc=v_dc)
            _switched(self.motor, op, self.conditions)
            op = _gate(self.device, op, self.motor, self.conditions).op
            try:
                found = at_speed_and_torque(self.device, self.motor, self.rpm, self.torque, op)
            except Unreachable as exc:
                raise _unreachable(exc, op) from None
            _sound(found.result)
            drawn = found.stage.p_shaft + found.stage.p_motor_loss + found.result.p_inverter
            self._found[v_dc] = (op, max(drawn, 0.0), found)
        return self._found[v_dc]

    def need(self, v_dc: float, room: float = ROOM) -> float | None:
        """The least link voltage the motor's point can be made from, V, from how far the
        stage is modulated at v_dc, with `room` over it; None where the stage does not say."""
        op, _, found = self.at(v_dc)
        index = next((value for label, value, _ in found.stage.summary if label == "modulation index"), None)
        if not index:
            return None
        return float(v_dc * index / op.pwm.max_modulation_index * room)

    def _used(self, v_dc: float) -> float | None:
        """What the stage uses of a link of v_dc to make the point, V."""
        op, _, found = self.at(v_dc)
        index = next((value for label, value, _ in found.stage.summary if label == "modulation index"), None)
        return float(v_dc * index / op.pwm.max_modulation_index) if index else None

    def least(self, v_dc: float) -> float | None:
        """The link voltage under which this point is no longer made as it is at v_dc, V: what
        the stage uses of the link, with no room. None where the point is held by weakening
        the field (on a link twice as high it would use more than this link gives): a link a
        little lower weakens the field a little more, and nothing is lost that this figure
        could say."""
        try:
            used, ample = self._used(v_dc), self._used(2.0 * v_dc)
        except (Refusal, ThermalRunaway):
            return None
        if used is None or ample is None or ample > v_dc:
            return None
        return used


# The most a mains of one phase is usually asked for, A a line: over it a drive is fed from three.
ONE_PHASE_MOST = 32.0


# What each stage is built with, counted: its switches and diodes and its inductors (the link's
# capacitors are every stage's, and are not counted). A Vienna rectifier's three two-way
# switches are two transistors each, and so are a T-type leg's inner ones.
PARTS = {
    "rectifier": 4, "boost": 7, "interleaved": 10, "totem_pole": 5, "six_pulse": 7, "vienna": 15, "active": 9,
    "t_type": 15,
}  # fmt: skip
# Beside the frequency a stage switches at, these multiples of it are worked out too.
BESIDE_F = (0.5, 2.0)


def _frequencies(design: _Design, line: fe.Mains, chosen: dict, device, settings: dict) -> list[dict]:
    """The chosen stage at half and at twice its switching frequency, beside what it is at: what
    each loses, the room its inductors take, and whether it passes. Nothing for diodes alone."""
    solved: fe.FrontEnd = chosen["_solved"]
    if not solved.f_sw:
        return []
    kind = fe.TOPOLOGIES[chosen["id"]]
    found = [{"f_sw": solved.f_sw, "loss": chosen["loss"], "volume": chosen["volume"], "level": chosen["level"],
              "taken": True}]  # fmt: skip
    for times in BESIDE_F:
        other = _one(design, line, kind, device, settings | {"f_sw": times * solved.f_sw})
        if "refused" not in other:
            found.append({"f_sw": times * solved.f_sw, "loss": other["loss"], "volume": other["volume"],
                          "level": other["level"], "taken": False})  # fmt: skip
    return sorted(found, key=lambda x: x["f_sw"])


def _one(design: _Design, line: fe.Mains, kind: fe.Topology, device, settings: dict) -> dict:
    """One stage on this design, solved, with its checks: or the reason it cannot be."""
    out = {"id": kind.id, "name": kind.name, "about": kind.about, "shapes": kind.shapes, "returns": kind.returns}
    try:
        v_dc = fe.link_voltage(line, kind.id) if not kind.shapes or settings["v_dc"] is None else settings["v_dc"]
        op, drawn, found = design.at(v_dc)
        op = replace(op, t_sink=found.result.t_sink or op.t_sink)
        if kind.shapes and (op.v_drive is None or op.rg_on is None or op.rg_off is None):
            # The inverter's part set no gate drive (its switching energies are measured): a
            # front-end switch that switches from its charges is given one chosen for it, at the
            # mains' peak current, as any stage's part is.
            i_peak = math.sqrt(2) * drawn / (line.v_rms * (math.sqrt(3) if line.phases == 3 else 1.0))
            op = choose_gate_drive(device, op, max(i_peak, 1e-3)).op
        solved = fe.solve(
            device if kind.shapes else None, line, kind.id, drawn, op,
            fe.Chosen(v_dc if kind.shapes else None, settings["f_sw"], settings["capacitance"]),
        )  # fmt: skip
    except (Refusal, ThermalRunaway) as exc:
        return out | {"refused": str(exc), "level": "fail"}
    checks = _checked(solved, device, line)
    return out | {
        "v_dc": v_dc,
        "loss": solved.p_loss,
        "efficiency": solved.efficiency,
        "power_factor": solved.power_factor,
        "within_limit": solved.within_limit,
        "level": level_of(checks),
        "volume": sum(w.volume for w in solved.wound),
        "parts": PARTS.get(kind.id, 0),
        "_solved": solved,
        "_checks": checks,
        "_inverter": found,
    }


def _harmonics_check(solved: fe.FrontEnd) -> guard.Check | None:
    if solved.within_limit is None:
        return guard.Check(
            guard.Level.ok if solved.thd < 0.05 else guard.Level.caution,
            "mains current",
            f"{written(solved.i_line, 3)} A a line is over the 16 A that IEC 61000-3-2 covers: the limit on "
            f"harmonics then depends on how strong the mains is at the place (IEC 61000-3-12); "
            f"the current's distortion is {solved.thd:.0%}",
        )
    if solved.within_limit:
        shaped = "shaped to a sine" if not solved.harmonics else f"distortion {solved.thd:.0%}"
        return guard.Check(guard.Level.ok, "mains current", f"within the harmonic limits of IEC 61000-3-2 ({shaped})")
    # The lowest harmonic over its limit: the one a real mains softens least.
    worst = next(h for h in solved.harmonics if h.limit and h.current > h.limit)
    return guard.Check(
        guard.Level.caution,
        "mains current",
        f"harmonic {worst.order} is {written(worst.current, 3)} A against the {worst.limit:.2f} A that "
        f"IEC 61000-3-2 (class A) allows, at a power factor of {solved.power_factor:.2f}: "
        "a stage that shapes the current brings it within",
    )


def _checked(solved: fe.FrontEnd, device, line: fe.Mains) -> list[dict]:
    checks: list[guard.Check] = []
    if solved.stage is not None and solved.op is not None:
        half = solved.op.v_dc < solved.v_dc - 1
        for check in guard.voltage_checks(device, solved.op, solved.stage, 0.8):
            # The engine's words are an inverter's: here the voltage is the link's, or half of it.
            said = str(check.message).replace("supply", "half the link" if half else "the link", 1)
            if solved.topology == "t_type":
                # Its switches commutate half the link and its outer ones stand the whole of it.
                said = str(check.message).replace(f"supply at full charge, {solved.op.v_top:g} V,", "the link", 1)
            checks.append(replace(check, message=said))
        checks.append(guard.temperature_check(device, solved.op, solved.stage, 25.0))
        checks.append(guard.data_check(solved.stage))
    harmonics = _harmonics_check(solved)
    if harmonics is not None:
        checks.append(harmonics)
    for w in solved.wound:
        checks += [replace(c, message=f"the {w.name}: {c.message}") for c in w.checks if c.level != guard.Level.ok]
    if line.phases == 1 and solved.i_line > ONE_PHASE_MOST:
        checks.append(
            guard.Check(
                guard.Level.caution,
                "mains",
                f"{written(solved.i_line, 3)} A is drawn from one phase, where a mains of one phase gives up to "
                f"about {ONE_PHASE_MOST:g} A: a drive of this power is fed from three phases",
            )
        )
    return _checks(checks)


def _stands_the_link(part, least: float, line: fe.Mains) -> None:
    """A drive whose part is rated under the lowest link this mains makes is not fed from it
    by any of these stages: such drives take their DC from an isolated supply or a battery,
    and no stage is proposed for them."""
    rated = part.ratings.v_max
    if rated >= least:
        return
    raise Refusal(
        f"the part under test is rated {written(rated, 3)} V, and a mains of {written(line.v_rms, 3)} V makes a "
        f"link of {written(least, 3)} V or more: no stage here feeds this drive from it",
        "a DC supply or a battery, as drives of this voltage have behind an isolated supply",
        "supply",
    )


def _usual_with(choice: dict, device) -> bool:
    """Whether a stage is one such a part is built into. A totem-pole stage in continuous
    conduction is built with silicon carbide or gallium nitride; with a silicon part the
    reverse recovery of its diode rules it out in practice, whatever the loss worked out."""
    return choice["id"] != "totem_pole" or family(device.technology) in ("sic", "gan")


def _recommend(choices: list[dict], drawn: float, braking: bool, device) -> tuple[str, str]:
    """The stage for this design and the reason, in a sentence. Among the stages that shape
    the current and pass their checks: the one that gives braking energy back where the
    motion brakes, else the least loss, the simpler one where two are as good."""
    choices = [c for c in choices if c["id"] not in ON_REQUEST]
    by_id = {c["id"]: c for c in choices}
    plain = next(c for c in choices if not c["shapes"])
    if "refused" not in plain and not braking:
        if drawn < NO_SHAPING_UNDER:
            return plain["id"], (
                f"Under {NO_SHAPING_UNDER:g} W drawn from the mains, nothing has to shape the current: "
                "a rectifier is enough."
            )
        if plain["within_limit"]:
            return plain["id"], (
                "A rectifier alone stays within the harmonic limits at this power, with the least loss "
                "and the fewest parts: nothing has to shape the current."
            )
    passing = [c for c in choices if c["shapes"] and c["level"] != "fail"]
    # A stage this part is not built into is recommended only where no other passes.
    fit = [c for c in passing if _usual_with(c, device)] or passing
    if not fit:
        shaping = [c for c in choices if c["shapes"] and "refused" not in c] or [plain]
        best = min(shaping, key=lambda c: c.get("loss", float("inf")))
        return best["id"], "No stage passes its checks with this part: this one comes nearest."
    if braking and any(c["returns"] for c in fit):
        best = min((c for c in fit if c["returns"]), key=lambda c: c["loss"])
        return best["id"], "The motion brakes, and this stage gives that energy back to the mains."
    least = min(c["loss"] for c in fit)
    best = next(c for c in sorted(fit, key=lambda c: ORDER.index(c["id"])) if c["loss"] <= least * (1 + AS_GOOD))
    others = [c for c in fit if c is not best]
    if not others:
        return best["id"], "The one stage that shapes the current and passes its checks with this part."
    rival = min(others, key=lambda c: c["loss"])
    lead = f"{written(best['loss'], 3)} W lost against {written(rival['loss'], 3)} W for {_lower(rival['name'])}"
    if best["loss"] > least * (1 + 1e-9):
        return best["id"], f"As good as the least loss, with fewer parts: {lead}."
    reason = f"The least loss of the stages that shape the current: {lead}."
    recovery = by_id.get("totem_pole")
    if best["id"] == "totem_pole" and family(device.technology) in ("sic", "gan"):
        reason += " This part's reverse recovery is small enough for it."
    elif best["id"] == "boost" and recovery is not None and recovery.get("loss", 0) > best["loss"]:
        reason += " This part's reverse recovery costs a totem-pole stage more than a bridge does."
    return best["id"], reason


def _lower(name: str) -> str:
    """A stage's name inside a sentence: "a boost PFC", "an active front end"."""
    words = name[0].lower() + name[1:]
    return ("an " if words[0] in "aeiou" else "a ") + words


def _wound(solved: fe.FrontEnd) -> dict:
    """The inductor as it is built: its design, what it loses and reaches, its checks."""
    if not solved.wound:
        return {}
    w = solved.wound[0]
    return {
        "said": w.said, "loss": w.loss, "volume": w.volume, "level": w.level.name, **w.figures,
        "checks": [{"level": c.level.name, "topic": c.topic, "message": c.message, "field": c.field} for c in w.checks],
    }  # fmt: skip


def _detail(choice: dict, device, tj_max: float) -> dict:
    solved: fe.FrontEnd = choice["_solved"]
    stage = solved.stage
    inductor = solved.inductor
    return {
        "topology": solved.topology,
        "name": choice["name"],
        "v_dc": solved.v_dc,
        "f_sw": solved.f_sw,
        "p_link": solved.p_link,
        "p_in": solved.p_in,
        "loss": solved.p_loss,
        "loss_switches": solved.p_switches,
        "loss_diodes": solved.p_diodes,
        "loss_wound": solved.p_wound,
        "efficiency": solved.efficiency,
        "i_line": solved.i_line,
        "power_factor": solved.power_factor,
        "thd": solved.thd,
        "within_limit": solved.within_limit,
        "harmonics": [{"order": h.order, "current": h.current, "limit": h.limit} for h in solved.harmonics[:8]],
        "tj_peak": None if stage is None else hottest(stage),
        "tj_max": tj_max,
        "positions": 0 if stage is None else sum(r.count for r in stage.roles),
        "roles": []
        if stage is None
        else [
            {
                "name": r.name,
                "count": r.count,
                "conduction": r.switch.conduction + r.switch.dead_time + r.diode.conduction,
                "switching": r.switch.turn_on + r.switch.turn_off + r.switch.recovery + r.diode.recovery,
                "tj_peak": max(r.tj_switch_peak, r.tj_diode_peak),
            }
            for r in stage.roles
        ],
        "inductor": None
        if inductor is None
        else {
            "henry": inductor.henry,
            "count": inductor.count,
            "i_peak": inductor.i_peak,
            "i_rms": inductor.i_rms,
            "ripple": inductor.ripple,
        }
        | _wound(solved),
        "capacitor": {
            "rms": solved.cap_rms,
            "slow": solved.cap_slow,
            "capacitance": solved.capacitance,
            "sized": solved.capacitance_sized,
            "v_ripple": solved.v_ripple,
        },
        "notes": solved.notes,
        "checks": choice["_checks"],
        "level": choice["level"],
        "device": device.part_number,
    }


def _lever(design: _Design, line: fe.Mains, chosen: dict, device, settings: dict) -> dict | None:
    """What holding the link only as high as the motor needs would save in both stages, where
    the chosen stage sets its link and the motor needs less than it holds."""
    kind = fe.TOPOLOGIES[chosen["id"]]
    if not kind.shapes or "refused" in chosen:
        return None
    try:
        need = design.need(chosen["v_dc"])
        if need is None:
            return None
        lower = fe.link_voltage(line, kind.id, need=need)
        if lower > chosen["v_dc"] - 5:
            return None
        again = _one(design, line, kind, device, settings | {"v_dc": lower})
    except (Refusal, ThermalRunaway):
        return None
    if "refused" in again or again["level"] == "fail":
        return None
    now = chosen["loss"] + chosen["_inverter"].result.p_inverter
    then = again["loss"] + again["_inverter"].result.p_inverter
    if now - then < 0.01 * now:
        return None
    return {"v_dc": lower, "need": need, "saves": now - then, "loss": then, "from": chosen["v_dc"]}


def front_end(data: dict, workspace: Workspace) -> dict:
    """The stages that can feed this design from its mains, each solved at the design point;
    the one recommended and why; and the one chosen (front_end.topology, else the one
    recommended) in full, with its checks.

    data is a design point's request with `mains` {v, f, phases} and, where given,
    `front_end` {topology, f_sw, v_dc, device}, `c_link` and `brakes` (the motion gives
    energy back).
    """
    line = mains(data)
    settings = _settings(data)
    design = _Design(data, workspace)
    device = workspace.device(settings["device"]) if settings["device"] else design.device
    kinds = [fe.TOPOLOGIES[i] for i in ORDER if fe.TOPOLOGIES[i].phases == line.phases]
    if settings["topology"] is not None and settings["topology"] not in {k.id for k in kinds}:
        many = "three phases" if line.phases == 3 else "one phase"
        raise Refusal(
            f"there is no front end called {settings['topology']} for a mains of {many}",
            "one of " + ", ".join(k.id for k in kinds),
            "front_end.topology",
        )
    choices = [_one(design, line, kind, device, settings) for kind in kinds]
    usual = [c for c in choices if c["id"] not in ON_REQUEST]
    solved = [c for c in usual if "refused" not in c]
    if not solved:
        raise Refusal(usual[-1]["refused"], field="mains.v")
    _stands_the_link(design.device, min(c["v_dc"] for c in solved), line)
    drawn = max(c["_solved"].p_link for c in solved)
    recommended, why = _recommend(choices, drawn, bool(data.get("brakes")), device)
    chosen = next(c for c in choices if c["id"] == (settings["topology"] or recommended))
    if "refused" in chosen:
        raise Refusal(chosen["refused"], "another front end, or another part for it", "front_end.topology")
    lever = _lever(design, line, chosen, device, settings)
    held = {"control": held_through(chosen["_solved"], line)} if chosen["id"] == "t_type" else {}
    return held | {
        "mains": {"v": line.v_rms, "f": line.f, "phases": line.phases},
        "recommended": recommended,
        "why": why,
        "chosen": chosen["id"],
        "v_dc": chosen["v_dc"],
        "v_dc_given": settings["v_dc"] is not None and fe.TOPOLOGIES[chosen["id"]].shapes,
        "choices": [{k: v for k, v in c.items() if not k.startswith("_")} for c in choices],
        "result": _detail(chosen, device, device.ratings.tj_max),
        "lever": lever,
        "frequencies": _frequencies(design, line, chosen, device, settings),
    }


MOST_PARTS = 5  # parts compared on one stage at once, as on the inverter's


def parts(data: dict, workspace: Workspace) -> dict:
    """The front end's switch, chosen as the inverter's is: the parts given (`front_end.devices`,
    or every made-up part the workspace holds where none are), each solved on the chosen stage at
    this design's point, ranked by what they lose among those that pass. The one proposed is the
    first that passes with nothing to put right. A rectifier switches nothing and has no part."""
    line = mains(data)
    settings = _settings(data)
    design = _Design(data, workspace)
    given = (data.get("front_end") or {}).get("devices") or []
    keys = list(dict.fromkeys(given))[:MOST_PARTS] if given else [k for k in MADE_UP if k in workspace.paths()]
    topology = settings["topology"] or front_end(data, workspace)["chosen"]
    kind = fe.TOPOLOGIES[topology]
    if not kind.shapes:
        return {"topology": topology, "switches": False, "parts": [], "proposed": None}
    rows = []
    solved_once: list = []
    devices = {key: workspace.device(key) for key in keys}
    # The part in use: the one chosen, else the inverter's own, which the front end runs on
    # until another is chosen (the proposal is then offered, not put in).
    in_use = settings["device"] or data.get("device")
    # What each switch blocks: the link, or half of it on three levels (the Vienna rectifier).
    v_link = (settings["v_dc"] or fe.link_voltage(line, topology)) / (2 if topology == "vienna" else 1)
    for key, device in devices.items():
        row = {"id": key, "name": f"{device.vendor} {device.part_number}", "technology": device.technology,
               "v_max": device.ratings.v_max, "current": key == in_use}  # fmt: skip
        if float(device.ratings.v_max) < v_link:
            # A part rated under the link cannot be put there: said, not worked out.
            said = f"Rated {float(device.ratings.v_max):g} V, under the {v_link:.0f} V this stage switches"
            rows.append(row | {"level": "fail", "refused": said})
            continue
        one = _one(design, line, kind, device, settings)
        row["level"] = one["level"]
        if "refused" in one:
            rows.append(row | {"refused": one["refused"]})
            continue
        solved_once.append(one)
        detail = _detail(one, device, device.ratings.tj_max)
        rows.append(row | {"loss": one["loss"], "efficiency": one["efficiency"], "tj_peak": detail.get("tj_peak"),
                           "tj_max": device.ratings.tj_max, "checks": one["_checks"]})  # fmt: skip
    # The class such a stage is built with: its link, and the mains' peak current at what it draws.
    p_in = solved_once[0]["_solved"].p_in if solved_once else 0.0
    i_peak = math.sqrt(2) * p_in / (line.v_rms * (math.sqrt(3) if line.phases == 3 else 1.0))
    kind_of = stageclass.of(v_link, i_peak)
    for row in rows:
        row["note"] = kind_of.note(devices[row["id"]])
    # By level, then the stage's own class first, then by loss. The one proposed is the best that
    # passes, which the order puts in the class first; another class only where none of it passes.
    order = {"ok": 0, "caution": 1, "undecided": 2, "fail": 3}
    rows.sort(
        key=lambda r: (order.get(str(r["level"]), 3), "refused" in r, r["note"] is not None, r.get("loss") or 0.0)
    )
    passing = [r for r in rows if r["level"] == "ok" and "refused" not in r]
    proposed = passing[0]["id"] if passing else None
    return {"topology": topology, "switches": True, "class": kind_of.said(), "parts": rows, "proposed": proposed}


def held_through(solved: fe.FrontEnd, line: fe.Mains) -> dict:
    """A T-type front end's control through time: its current and link loops tuned for the
    power it feeds and the link it has (sized for LINK_RIPPLE where none is given), the bus's
    two halves held by its neutral-point balance, through a step from STEP_FROM of that power
    to all of it and then braking at BRAKING of it."""
    p, v_dc = max(solved.p_link, 1.0), solved.v_dc
    c = solved.capacitance or p / (2.0 * math.pi * line.f * v_dc * v_dc * LINK_RIPPLE) / 4.0
    assert solved.inductor is not None and solved.f_sw is not None
    stage = fe_control.Stage(p, solved.inductor.henry, c, True)
    g = levels.t_type_tuned(fe_control.tuned(line, stage, v_dc, min(solved.f_sw, MOST_RATE)), 2 * c)
    draw = fe_control.Draw(
        np.array([0.0, 0.02, 0.1, 0.12, 0.2]), p * np.array([STEP_FROM, 1.0, 1.0, -BRAKING, -BRAKING])
    )
    ran = levels.t_type_through(line, g, levels.Halves(v_dc, 2 * c), draw)
    link, n = ran.link, ran.neutral
    return {
        "capacitance": c, "c_sized": not solved.capacitance, "v_ref": link.v_ref, "v_min": link.v_min,
        "v_max": link.v_max, "ripple": link.ripple, "thd": link.thd, "i_peak": link.i_peak,
        "p_back": float(link.p_in[-1]), "collapsed": link.collapsed,
        "neutral": {
            "swing": n.swing, "peak": n.peak, "most": n.most, "band": n.band, "back": n.back,
            "balanced": ran.balanced, "limit": g.np_limit,
        },
    }  # fmt: skip
