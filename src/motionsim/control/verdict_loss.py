"""The device loss: how it splits between conduction and switching, with the lever that takes
the switching share down on the scheme at hand, and the rate a scheme with no carrier switches
at against the design's."""

from __future__ import annotations

from motionsim.control.verdict_finding import (
    GOOD,
    IMPROVE,
    TRANSIENT_TESTS,
    Advice,
    Grade,
    _block,
    _finding,
    _hz,
    _lever,
    _n,
    _num,
    _pc,
    _per_khz,
)

# The split of the device loss: past half in switching, the switching frequency or the
# modulation is the first lever. A discontinuous modulation leaves each leg unswitched for a
# third of the turn: a third fewer commutations, up to half the switching loss where the
# clamp is at the current's peak (Hava, Kerkman and Lipo, IEEE TPEL 1998).
SWITCHING_HIGH = 0.5
DPWM_SAVES = 1.0 / 3.0


# The predictive scheme's own switching frequency against the design's: past 1.5 times it
# costs switching loss for ripple the design did not ask for.
MPC_FAST = 1.5


def _switching_advice(q: dict, sw: float, per: str) -> Advice:
    """What takes the switching loss down, in the words of the scheme's kind: direct torque
    control's band, a predictive controller's weight, a discontinuous modulation, or f_sw."""
    modulator, predictive, direct = _block(q, kind="modulator"), _block(q, kind="fcs_mpc"), _block(q, kind="dtc")
    pwm = str(modulator["params"].get("pwm", "")) if modulator else ""
    if direct:
        return Advice(
            _lever(direct, "torque_band", "raise"),
            "direct torque control switches as often as its torque band makes it: a wider band, fewer "
            "commutations and more torque ripple" + (f" ({per})" if per else ""),
        )
    if predictive:
        return Advice(
            _lever(predictive, "weight", "raise"),
            "a weight on commutations trades a little ripple for fewer of them",
        )
    if modulator and not pwm.startswith("discontinuous"):
        return Advice(
            _lever(modulator, "pwm", "set", "discontinuous"),
            f"a discontinuous modulation: a third fewer commutations, switching loss toward "
            f"{_n(sw * (1.0 - DPWM_SAVES), 2)} W, at some more ripple",
        )
    return Advice({"kind": "design", "param": "f_sw"}, "switching loss scales with f_sw" + (f": {per}" if per else ""))


def _loss(q: dict) -> list[dict]:
    loss = q.get("loss") or {}
    total, cond, sw = _num(loss.get("total")), _num(loss.get("conduction")), _num(loss.get("switching"))
    if not total or cond is None or sw is None:
        return []
    share = sw / total
    per = _per_khz(sw, q)
    # A test that moves the drive is costed over the whole run: its loss is that run's mean,
    # light where the drive coasts, and its junction peaks where the drive was pushed.
    over = " over the run" if q.get("test") in TRANSIENT_TESTS else ""
    said = f"device loss {_n(total)} W{over}: {_pc(cond / total)} conduction, {_pc(share)} switching"
    head = f"the devices lose {_n(total)} W{over}, {_pc(share)} of it in switching"
    if share <= SWITCHING_HIGH:
        if per:
            said += f" ({per})"
        return [_finding("loss_split", "losses", Grade(GOOD, 0), said, head=head)]
    return [_finding("loss_split", "losses", Grade(IMPROVE, 1), said, _switching_advice(q, sw, per), head=head)]


def _predictive(q: dict) -> list[dict]:
    block, direct = _block(q, kind="fcs_mpc"), _block(q, kind="dtc")
    f_mean, fsw = _num(q.get("f_switch_mean")), _num(q.get("f_sw"))
    if not (block or direct) or not f_mean or not fsw:
        return []
    who = "the predictive controller" if block else "direct torque control"
    said = f"{who} switches at {_hz(f_mean)} on average, against the design's {_hz(fsw)}"
    head = f"{who} switches at {_hz(f_mean)}"
    if f_mean > MPC_FAST * fsw:
        lever = _lever(block, "weight", "raise") if block else _lever(direct, "torque_band", "raise")
        expect = (
            "a weight on commutations brings the switching frequency, and its loss, down"
            if block
            else "a wider torque band brings the switching frequency, and its loss, down, at more torque ripple"
        )
        return [_finding("mpc_rate", "losses", Grade(IMPROVE, 1), said, Advice(lever, expect), head=head)]
    return [_finding("mpc_rate", "losses", Grade(GOOD, 0), said, head=head)]
