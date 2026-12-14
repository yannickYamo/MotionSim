"""The power path of a drive, from its source to its shaft: what the stages are, why each is
there, and the DC link's own parts judged on the design's figures. The page draws it as the
line on every step; the command line and the MCP tool give the same answer.

The stages come from the request as the drive's steps already hold it: the supply (mains, a
battery or a supply), the front end where it is fed from the mains, the link, the inverter and
its motor. The link's parts are proposed from common practice, read from the design: a product
on the mains limits its inrush and shorts the limiter with a relay; a pack over 60 V (past the
voltage a person may touch) is connected through a precharge and a contactor; under it, through
the pack's own switches, with a soft start only where the inrush passes what they make.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from motionsim import guard
from motionsim import pack as packs
from motionsim.engine.point import OperatingPoint
from motionsim.errors import Refusal
from motionsim.power import auxrail as aux
from motionsim.power import capacitor, link
from motionsim.service.shapes import LEVEL_WORD
from motionsim.service.validate import _conditions, _motor, _number, point
from motionsim.service.workspace import Workspace

SAFE_TOUCH = 60.0  # V DC, the most a person may touch (extra-low voltage)
# Where nothing is known of the source's own resistance: a rectified mains seen through its
# line and its bridge, and a bench or system supply with its cables.
R_MAINS = 1.0
R_SUPPLY = 0.05
MAINS_HIGH = 1.1  # the mains' high line, over its named voltage
# A front end's power factor where it is not worked out: a bridge of diodes alone draws its
# current in peaks; a stage that shapes it draws it with the voltage.
PF = {"rectifier": 0.65, "six_pulse": 0.95}
PF_SHAPED = 0.99
LINK_RIPPLE = 0.02  # the link's peak-to-peak ripple a capacitance is sized for, where none is given
LIFE_H = 20000.0  # h the link's capacitors are asked to last, where no figure is given
T_AIR = 40.0  # °C around them, inside the product

PARTS = ("precharge", "contactor", "fuse", "sensing")
LINK_FIGURES = {
    "precharge_time": ("precharge time", 1e-3, 30.0),
    "precharge_ohm": ("precharge resistance", 1e-3, 1e6),
    "contactor_a": ("contactor rating", 0.1, 1e4),
    "fuse_a": ("fuse rating", 0.1, 1e4),
    "r_wiring": ("wiring resistance", 0.0, 1.0),
}


def _bank_out(b: capacitor.Bank) -> dict:
    proposed = capacitor.best(b.beside) if b.beside else b
    return {
        "said": b.said, "kind": b.can.kind.id, "kind_name": b.can.kind.name, "v_rated": b.can.v_rated,
        "c_each": b.can.c, "series": b.series, "parallel": b.parallel, "capacitance": b.c, "loss": b.loss,
        "t_hot": b.t_hot, "life": b.life, "i_can": b.i_can, "level": LEVEL_WORD[b.level],
        "checks": [{"level": LEVEL_WORD[c.level], "topic": c.topic, "message": c.message, "field": c.field}
                   for c in b.checks],
        "volume": b.volume,
        # Each kind weighed for this link: the one taken, and the one proposed (it passes in the least room).
        "beside": [
            {"id": x.can.kind.id, "name": x.can.kind.name, "loss": x.loss, "volume": x.volume, "said": x.said,
             "taken": x is b, "proposed": x is proposed, "level": LEVEL_WORD[x.level],
             "passes": x.level == guard.Level.ok, "parts": x.series * x.parallel}
            for x in b.beside
        ],
    }  # fmt: skip


def _block(b: link.Block) -> dict:
    return {
        "id": b.id,
        "name": b.name,
        "said": b.said,
        "level": LEVEL_WORD[b.level],
        "figures": b.figures,
        "checks": [
            {"level": LEVEL_WORD[c.level], "topic": c.topic, "message": c.message, "field": c.field} for c in b.checks
        ],
        "assumed": b.assumed,
    }


def _drawn(data: dict, v_dc: float, shaft: float, efficiency: float) -> tuple[float, float, str]:
    """A from the link for good and at the most: as the page gives them from the motion, or the
    design point's where the motion has not been run."""
    given = data.get("drawn") if isinstance(data.get("drawn"), dict) else {}
    p_in = abs(shaft) / max(efficiency, 1e-3)
    i_rms = p_in / v_dc
    if given and given.get("i_rms") not in (None, ""):
        i_rms = _number(given["i_rms"], "current drawn", low=0, high=1e5, field="drawn.i_rms")
        peak = _number(given.get("i_peak") or i_rms, "peak current drawn", low=0, high=1e5, field="drawn.i_peak")
        return i_rms, max(peak, i_rms), "the motion"
    return i_rms, i_rms, "the design point"


def _source(data: dict, v_dc: float, i_rms: float, i_peak: float) -> tuple[link.Source, dict, list[str]]:
    kind = data.get("supply") or "one-way"
    assumed: list[str] = []
    if kind == "mains":
        from motionsim.service.front_end import mains

        line = mains(data)
        topology = (data.get("front_end") or {}).get("topology") or "rectifier"
        pf = PF.get(topology, PF_SHAPED)
        # The relay and the fuse sit on the mains' side: its current, from the power the link takes.
        each = math.sqrt(3) if line.phases == 3 else 1.0
        to_ac = v_dc / (each * line.v_rms * pf)
        v_max = MAINS_HIGH * math.sqrt(2) * line.v_rms
        assumed += [f"the mains' line and bridge as {R_MAINS:g} Ω", f"a power factor of {pf:g}"]
        said = f"{line.v_rms:g} V mains, {'three phases' if line.phases == 3 else 'one phase'}"
        return (
            link.Source("mains", v_max, R_MAINS, i_rms * to_ac, i_peak * to_ac),
            {"kind": "mains", "said": said},
            assumed,
        )
    if kind == "battery":
        from motionsim.service.motion.follow import _pack

        battery = _pack(data.get("conditions") or {}, v_dc)
        if battery is not None:
            # A short is worst full and warm: the pack's resistance is then its least.
            src = link.Source("battery", battery.v_full, battery.r(1.0), i_rms, i_peak, battery.i_discharge)
            said = f"{battery.series} cells in series, {battery.capacity:g} Ah"
            return src, {"kind": "battery", "said": said}, assumed
        assumed.append(f"a battery of {v_dc:g} V with {1e3 * R_SUPPLY:g} mΩ, its cells not given")
        return (
            link.Source("battery", v_dc, R_SUPPLY, i_rms, i_peak),
            {"kind": "battery", "said": f"{v_dc:g} V battery"},
            assumed,
        )
    assumed.append(f"the supply and its cables as {1e3 * R_SUPPLY:g} mΩ")
    return (
        link.Source("supply", v_dc, R_SUPPLY, i_rms, i_peak),
        {"kind": "supply", "said": f"{v_dc:g} V supply"},
        assumed,
    )


def _parts(given: dict, src: link.Source, c: float) -> tuple[link.Parts, dict]:
    """The link's parts: what the request says, and the rest from common practice, each with
    its reason."""
    figures: dict = {}
    for key, (said, low, high) in LINK_FIGURES.items():
        if given.get(key) not in (None, ""):
            figures[key] = _number(given[key], said, low=low, high=high, field=f"link.{key}")
    if src.kind == "mains":
        usual = dict.fromkeys(PARTS, True)
        why = "a product on the mains limits its inrush with a resistor a relay then shorts"
    elif src.v_max > SAFE_TOUCH:
        usual = dict.fromkeys(PARTS, True)
        why = f"a pack over {SAFE_TOUCH:g} V is connected through a precharge and a contactor"
    else:
        # Under it the pack's own switches connect it; a soft start only where the inrush
        # through them passes what they make.
        inrush = src.v_max / (src.r + link.R_WIRING)
        soft = inrush > link.MAKE * link.rating(link.carried(src))
        usual = {"precharge": soft, "contactor": False, "fuse": True, "sensing": True}
        why = f"under {SAFE_TOUCH:g} V the pack's own switches connect it" + (
            f", with a soft start: {inrush:,.0f} A would flow into {1e6 * c:.0f} µF at once" if soft else ""
        )
    chosen = {k: bool(given[k]) if isinstance(given.get(k), bool) else usual[k] for k in PARTS}
    return link.Parts(**chosen, **figures), {"usual": usual, "why": why}


@dataclass(frozen=True)
class _Ripple:
    """The currents the link's capacitors carry: the inverter's at its switching frequency, and
    the rectified mains' at twice the line's."""

    i_hf: float  # A rms, on the motion's rms: what heats a can
    i_hf_peak: float  # A rms, at the motion's peak: what the capacitance is sized for
    slow: float  # A rms at twice the mains' frequency; nought off the mains


def _bank(data: dict, given: dict, ripple: _Ripple, op: OperatingPoint, src: link.Source,
          c_front: float | None) -> tuple[float, capacitor.Bank, list[str]]:  # fmt: skip
    """The link's capacitance and the bank of cans that holds it. Given, the capacitance is the
    request's and the bank is the cans that make it up; else it holds the ripple to LINK_RIPPLE at
    the switching frequency (a charge of I/(4 f) a period) and whatever the front end needs for
    its own ripple, and the bank grows past it until its cans carry their current."""
    assumed = ["the link's capacitors by kind, with the usual figures of the kind"]
    if data.get("c_link") not in (None, ""):
        c_needed = _number(data["c_link"], "DC-link capacitance", low=1e-9, field="c_link")
    else:
        c_needed = max(ripple.i_hf_peak / (4 * op.f_sw * LINK_RIPPLE * op.v_dc), c_front or 0.0, 10e-6)
    life = given.get("life_h")
    t_air = given.get("t_air")
    if life in (None, ""):
        assumed.append(f"the link's capacitors asked to last {LIFE_H:,.0f} h")
    if t_air in (None, ""):
        assumed.append(f"{T_AIR:g} °C around the link's capacitors")
    duty = capacitor.Duty(
        src.v_max, c_needed, ripple.i_hf, ripple.slow,
        T_AIR if t_air in (None, "") else _number(t_air, "air around the capacitors", low=-40, high=125,
                                                   field="link.t_air"),
        LIFE_H if life in (None, "") else _number(life, "capacitor life", low=1, high=1e7, field="link.life_h"),
    )  # fmt: skip
    kind = given.get("kind")
    if kind not in (None, "") and not isinstance(kind, str):
        raise Refusal("the link's capacitors are asked for by their kind's name", field="link.kind")
    b = capacitor.chosen(duty, kind or "")
    if kind and b.can.kind.id != kind:
        assumed.append(f"{kind} capacitors are not made for this bus: the proposed kind is taken")
    c = c_needed if data.get("c_link") not in (None, "") else b.c
    return c, b, assumed


def _front(data: dict, ws: Workspace) -> tuple[dict | None, float, float | None]:
    """On the mains, the front end the design has (or the one proposed), its loss and level, and
    what it asks of the link: its current at twice the mains frequency and its capacitance."""
    from motionsim.service.front_end import front_end

    try:
        found = front_end(data, ws)
    except Refusal:
        return None, 0.0, None
    r = found["result"]
    stage = {"topology": found["chosen"], "recommended": found["recommended"], "name_of": r["name"],
             "loss": r["loss"], "efficiency": r["efficiency"], "power_factor": r["power_factor"],
             "level": r["level"], "v_dc": r["v_dc"]}  # fmt: skip
    i = r.get("inductor")
    if i and "said" in i:  # built and judged with the stage: its loss is in the stage's, its checks in its level
        stage["inductor"] = i
    capacitor_ = r["capacitor"]
    return stage, capacitor_["slow"] or 0.0, capacitor_["capacitance"]


def path(data: dict, ws: Workspace, builds: bool = False) -> dict:
    """The power path of the drive the request describes, its link's parts judged. `builds`: with
    each switching rail of the control supplies, the builds its power stage could have."""
    from motionsim.drivers import at_speed_and_torque

    motor = _motor(data["motor"])
    op = _conditions(data["conditions"], motor, data.get("supply"))
    rpm, torque = point(data["conditions"])
    key = data.get("device") or (data.get("devices") or [None])[0]
    if not key:
        raise Refusal("no device chosen", "pick a part for the inverter")
    device = ws.device(key)
    from motionsim.service.verdict.common import _gate

    op = _gate(device, op, motor, data["conditions"]).op
    at = at_speed_and_torque(device, motor, rpm, torque, op)
    shaft = rpm * math.pi / 30 * torque
    efficiency = at.result.p_out / max(at.result.p_out + at.result.p_inverter, 1e-9) if at.result.p_out else 1.0
    i_rms, i_peak, from_ = _drawn(data, op.v_dc, at.result.p_out or shaft, efficiency)
    src, source, assumed = _source(data, op.v_dc, i_rms, i_peak)
    told = data.get("link")
    given: dict = told if isinstance(told, dict) else {}
    front, slow, c_front = _front(data, ws) if src.kind == "mains" else (None, 0.0, None)
    front = (front or {}) if src.kind == "mains" else None
    if front and "inductor" in front:
        assumed.append(
            "the front end's inductor on the usual cores and materials by their class figures, "
            "proposed on the way that takes least room"
        )
    # The capacitor current heats on the motion's rms: the point's, scaled to what the motion draws
    # for good (a can's hot spot follows over minutes, not over a peak).
    i_point = abs(shaft) / max(efficiency, 1e-3) / op.v_dc
    scale = (lambda i: max(1.0, i / i_point)) if i_point > 0 else (lambda i: 1.0)
    i_hf = (at.capacitor_rms or 0.0) * scale(i_rms)
    # The ripple on the link is held at the motion's peak.
    i_hf_peak = (at.capacitor_rms or 0.0) * scale(i_peak)
    ripple = _Ripple(i_hf, i_hf_peak, slow)
    c, bank, bank_assumed = _bank(data, given, ripple, op, src, c_front)
    assumed += bank_assumed
    # The precharge resistance the drive's own field holds (the motion's inrush reads it too):
    # one figure in one place. Nought is no resistor.
    if data.get("precharge") not in (None, "") and "precharge_ohm" not in given:
        ohm = _number(data["precharge"], "precharge resistance", low=0, field="precharge")
        given = given | ({"precharge": False} if ohm == 0 else {"precharge_ohm": ohm})
    parts, usual = _parts(given, src, c)
    blocks = link.judged(src, c, parts)
    closer = next((b for b in blocks if b.id == "contactor"), None)
    bus = _Bus(_sagged(data, op.v_dc, src), closer, c if src.kind == "mains" else 0.0)
    aux_stage, aux_assumed = _aux(device, op, at, src, (data, ws, builds), bus)
    assumed += aux_assumed
    link_level = max([b.level for b in blocks] + [bank.level])
    worst = max([link_level, guard.Level[aux_stage["level"]]] + ([guard.Level[front["level"]]] if front else []))
    asked = _LinkAsked(data, given, src, c_front, ripple)
    beside = _inverter_beside(_Drive(device, motor, (rpm, torque), op), at, bank, asked)
    stages = _line(data, source, front) + [
        _link_stage(c, bank, blocks, usual["why"]),
        aux_stage,
        {"id": "inverter", "name": "Inverter", "part": key, "at": beside},
        {"id": "motor", "name": "Motor", "kind": data["motor"].get("type")},
    ]
    for b in blocks:
        assumed += b.assumed
    return _answer(stages, at, shaft) | {
        "drawn": {"i_rms": src.i_rms, "i_peak": src.i_peak, "from": from_},
        "link_usual": usual["usual"],
        "assumed": assumed,
        "level": LEVEL_WORD[worst],
    }


def _line(data: dict, source: dict, front: dict | None) -> list[dict]:
    """The stages ahead of the link: the source, and on the mains the front end."""
    stages = [{"id": "source", "name": "Source", **source}]
    if front is not None:
        topology = (data.get("front_end") or {}).get("topology") or None
        stages.append({"id": "front_end", "name": "Front end", "topology": topology, **front})
    return stages


# The inverter's switching frequency, beside the one taken: half of it and twice it.
BESIDE_F = (0.5, 2.0)


@dataclass(frozen=True)
class _Drive:
    """The inverter's part on its motor at the point judged."""

    device: Any
    motor: Any
    point: tuple[float, float]  # rpm, N·m
    op: OperatingPoint


@dataclass(frozen=True)
class _LinkAsked:
    """What the link's bank is proposed from."""

    data: dict
    given: dict
    src: link.Source
    c_front: float | None
    ripple: _Ripple


def _beside_point(f_sw: float, at, bank: capacitor.Bank, taken: bool) -> dict:
    return {
        "name": f"at {f_sw / 1e3:g} kHz", "f_sw": f_sw, "loss": at.result.p_inverter + at.stage.p_motor_loss,
        "volume": bank.volume, "taken": taken, "parts": 6 + bank.series * bank.parallel,
    }  # fmt: skip


def _inverter_beside(drive: _Drive, at, bank: capacitor.Bank, asked: _LinkAsked) -> list[dict]:
    """The inverter at the frequency it switches at, beside half of it and twice it: what the
    inverter and the motor lose together (a faster bridge loses more in its switches and leaves
    the motor less ripple to heat on), against the room of the link's capacitors proposed again
    for that frequency's ripple. A frequency the part cannot run at here is left out."""
    from motionsim.drivers import at_speed_and_torque
    from motionsim.engine.point import ThermalRunaway

    found = [_beside_point(drive.op.f_sw, at, bank, True)]
    for times in BESIDE_F:
        op = replace(drive.op, f_sw=times * drive.op.f_sw)
        try:
            other = at_speed_and_torque(drive.device, drive.motor, *drive.point, op)
            share = (other.capacitor_rms or 0.0) / max(at.capacitor_rms or 0.0, 1e-12)
            r = asked.ripple
            ripple = _Ripple(share * r.i_hf, share * r.i_hf_peak, r.slow)
            _, cans, _ = _bank(asked.data, asked.given, ripple, op, asked.src, asked.c_front)
        except (Refusal, ThermalRunaway):
            continue
        found.append(_beside_point(op.f_sw, other, cans, False))
    return sorted(found, key=lambda p: p["f_sw"])


def _link_stage(c: float, bank: capacitor.Bank, blocks: list[link.Block], why: str) -> dict:
    level = max([b.level for b in blocks] + [bank.level])
    return {"id": "link", "name": "DC link", "level": LEVEL_WORD[level], "capacitance": c, "said": why,
            "bank": _bank_out(bank), "blocks": [_block(b) for b in blocks]}  # fmt: skip


def _answer(stages: list[dict], at, shaft: float) -> dict:
    """The path with what it loses from the source to the shaft at the point judged: every
    stage's loss, the supplies' with them."""
    by = {s["id"]: s for s in stages}
    losses = {
        **({"front_end": by["front_end"]["loss"]} if "loss" in by.get("front_end", {}) else {}),
        "link": float(by["link"]["bank"]["loss"]), "supplies": by["aux"]["drawn"],
        "inverter": at.result.p_inverter, "motor": at.stage.p_motor_loss,
    }  # fmt: skip
    return {
        "stages": stages,
        "losses": losses,
        "efficiency": shaft / (shaft + sum(losses.values())) if shaft > 0 else None,
        "soc_low": packs.LOW,
    }


@dataclass(frozen=True)
class _Bus:
    """What the supplies meet on the bus: how low a pack sags, what connects the source, and the
    link's store on the mains."""

    v_low: float | None
    closer: link.Block | None
    store: float


# The share of an electrical period a scheme holds a high side on without switching.
HELD = {"discontinuous": 1 / 6, "discontinuous-high": 1 / 3}


def _held_on(op, found) -> float:
    """s a high side stays on with no refresh at the point judged: nought under a scheme that
    switches every period, and without end where a holding scheme meets a motor at rest."""
    share = HELD.get(op.pwm.value, 0.0)
    if not share:
        return 0.0
    f_out = abs(found.stage.f_out)
    return share / f_out if f_out > 0 else math.inf


def _aux(device, op, found, src: link.Source, asked: tuple[dict, Workspace, bool], bus: _Bus) -> tuple[dict, list[str]]:
    """The supplies of the drive's control side, from the bus, judged. A rail's part may be one the
    workspace holds by name; where the builds are asked for, each switching rail carries those
    its power stage could have beside the one taken."""
    data, ws, builds = asked
    v_low = bus.v_low
    # A relay on the mains is held by the drive's own supplies; a pack's contactor by its management.
    coil = aux.RELAY_COIL if bus.closer and src.kind == "mains" else 0.0

    v_on = op.v_drive or (15.0 if aux.kind_of(device) in ("igbt", "sic") else 12.0)
    v_off = op.v_drive_off if op.v_drive_off is not None else (-4.0 if aux.kind_of(device) == "sic" else 0.0)
    q_g, guessed = aux.gate_charge(device, v_on, v_off)
    index = next((v for label, v, _ in found.stage.summary if label == "modulation index"), None)
    m = (index or 0.0) / op.pwm.max_modulation_index
    duty = min(0.5 + 0.5 * m, 1.0 - op.t_min_pulse * op.f_sw - op.t_dead * op.f_sw)
    positions = sum(r.count for r in found.stage.roles)
    if src.kind == "mains":
        lo, hi = 0.9 * src.v_max / aux_high(), src.v_max
        lo = max(lo, op.v_dc if (data.get("front_end") or {}).get("topology") not in (None, "rectifier") else lo)
    else:
        lo = v_low if v_low is not None else (0.75 * src.v_max if src.kind == "battery" else 0.95 * op.v_dc)
        hi = src.v_max
    d = aux.Drive(
        aux.kind_of(device), (device.ratings.i_nominal or 0.0) if device.package.topology.positions > 1 else 0.0, q_g, v_on, v_off, op.f_sw, positions,
        max(positions // 2, 1), duty, _held_on(op, found), lo, hi, coil=coil, store=bus.store,
    )  # fmt: skip
    how = aux.entered(data.get("supplies"), ws.device)
    t = aux.tree(d, entered=how)
    assumed = list(t.assumed) + (["the gate charge, from the part's class"] if guessed else [])
    stage = supplies_of(t)
    if builds:
        from motionsim.power import auxparts

        beside = auxparts.builds(lambda h: aux.tree(d, entered=h), how, t)
        for rail in stage["rails"]:
            if rail["id"] in beside:
                rail["builds"] = [b | {"level": LEVEL_WORD[b["level"]]} for b in beside[rail["id"]]]
    return stage, assumed


def supplies_of(t: aux.Tree) -> dict:
    """A tree of control supplies as the page reads it: each rail, what they lose and draw."""
    rails = [
        {"id": r.id, "name": r.name, "kind": r.kind, "said": r.said, "v_out": r.v_out, "i_out": r.i_out,
         "loss": r.loss, "tj": r.tj, "efficiency": r.efficiency, "feeds": r.feeds, "level": LEVEL_WORD[r.level],
         "checks": [{"level": LEVEL_WORD[c.level], "topic": c.topic, "message": c.message, "field": c.field}
                    for c in r.checks],
         "parts": [{"id": p.id, "name": p.name, "said": p.said, "loss": p.loss, "volume": p.volume} for p in r.parts],
         "figures": r.figures, "volume": r.volume, "way": r.way, "why": r.why,
         "beside": [{"id": c.id, "name": c.name, "loss": c.loss, "volume": c.volume, "said": c.said, "taken": c.taken, "proposed": c.proposed, "score": c.score, "passes": c.passes, "parts": c.parts}
                    for c in r.beside]}
        | ({"own": True} if r.own is not None else {})
        | ({"stage": r.stage} if r.stage is not None else {})
        for r in t.rails
    ]  # fmt: skip
    return {"id": "aux", "name": "Control supplies", "said": t.why, "gate": t.gate, "loss": t.loss,
            "drawn": t.drawn, "level": LEVEL_WORD[t.level], "rails": rails, "sequence": t.sequence}  # fmt: skip


def _sagged(data: dict, v_dc: float, src: link.Source) -> float | None:
    """V a pack gives nearly empty under the drive's peak: where the supplies' input falls to."""
    if src.kind != "battery":
        return None
    from motionsim.service.motion.follow import _pack

    battery = _pack(data.get("conditions") or {}, v_dc)
    if battery is None:
        return None
    return battery.terminal(v_dc * src.i_peak, packs.LOW) or battery.v_cut


def aux_high() -> float:
    """The mains' high line over its low: the bus's range on a rectifier alone."""
    return MAINS_HIGH / 0.9
