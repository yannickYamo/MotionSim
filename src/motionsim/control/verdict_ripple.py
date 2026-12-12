"""The ripple: the phase current's distortion and its peak-to-peak ripple, the torque ripple,
and what brings either down on the scheme at hand (a carrier, a predictive controller, direct
torque control, a switching frequency that follows a ripple limit)."""

from __future__ import annotations

from motionsim.control.verdict_finding import (
    GOOD,
    IMPROVE,
    Advice,
    Grade,
    _block,
    _finding,
    _lever,
    _n,
    _num,
    _pc,
    _per_khz,
)

# Distortion of the phase current: 5% total demand distortion is the limit IEEE 519-2014 sets
# for the weakest supply (Table 2, Isc/IL < 20), borrowed here as the usual mark for a motor's
# current; a ripple of 20 to 40% of the peak current is the range inductors and switching
# frequencies are chosen for, so past 40% the ripple is large.
THD_GOOD, THD_POOR = 0.05, 0.10
RIPPLE_SHARE_HIGH = 0.40
# Torque ripple: a few percent of the mean for a servo, 10% at most for a smooth drive.
TORQUE_RIPPLE_GOOD, TORQUE_RIPPLE_POOR = 0.05, 0.10


def _ripple_lever(q: dict, what: str) -> tuple[dict | None, str | None]:
    """What brings a scheme's ripple down, `what` being "current" or "torque", in the words of
    its kind: a carrier, a predictive controller, direct torque control."""
    switching = _num((q.get("loss") or {}).get("switching"))
    per = _per_khz(switching, q)
    per_khz = f" (switching loss about {per})" if per else ""
    predictive, direct = _block(q, kind="fcs_mpc"), _block(q, kind="dtc")
    frequency = _block(q, kind="variable_frequency")
    if frequency and (frequency.get("params") or {}).get("mode") not in (None, "fixed"):
        # The carrier's period is set by the ripple limit, not by the design's f_sw.
        return (
            _lever(frequency, "ripple_limit", "lower"),
            "the switching frequency follows the ripple limit: a lower limit switches faster where the ripple "
            f"asks it, for less ripple and more switching loss{per_khz}",
        )
    if direct:
        if what == "torque":
            return (
                _lever(direct, "torque_band", "lower"),
                "the torque ripple is about the torque band's width: a narrower band holds it closer, at more "
                "commutations",
            )
        return (
            _lever(direct, "flux_band", "lower"),
            "a narrower flux band holds the current closer to its sine, at more commutations",
        )
    if predictive:
        if (_num((predictive.get("params") or {}).get("weight")) or 0.0) > 0:
            return (
                _lever(predictive, "weight", "lower"),
                "a lower weight on commutations lets it switch more, for less ripple",
            )
        fs, fc = _num(q.get("f_sw")), _num(q.get("f_control"))
        rate = f"{_n(fc / fs, 2)} times " if fs and fc else ""
        return (
            {"kind": "design", "param": "f_sw"},
            f"the predictive controller samples at {rate}the design's f_sw: a higher f_sw samples it faster, and "
            f"its ripple falls about as 1/f_sw{per_khz}",
        )
    if what == "torque":
        return {"kind": "design", "param": "f_sw"}, f"the carrier's ripple falls as 1/f_sw{per_khz}"
    return (
        {"kind": "design", "param": "f_sw"},
        f"ripple falls as 1/f_sw: a higher switching frequency on the design's conditions{per_khz}",
    )


def _ripple(q: dict) -> list[dict]:
    ripple = q.get("ripple")
    if not ripple:
        return []
    out = []
    thd, pp, peak = _num(ripple.get("thd")), _num(ripple.get("pp")), _num(ripple.get("fundamental"))
    if thd is not None:
        said = f"current THD {_pc(thd)}"
        # A ripple a millionth of the current is the arithmetic's, of a run that switches nothing.
        if pp is not None and peak and pp > 1e-6 * abs(peak):
            said += f", ripple {_n(pp)} A peak to peak ({_pc(pp / peak)} of the {_n(peak)} A peak)"
        high = thd > THD_GOOD or (pp is not None and peak and pp / peak > RIPPLE_SHARE_HIGH)
        if high:
            lever, expect = _ripple_lever(q, "current")
            out.append(
                _finding(
                    "thd",
                    "ripple",
                    Grade(IMPROVE, 2 if thd > THD_POOR else 1),
                    said,
                    Advice(lever, expect),
                    head=f"the current's distortion is {_pc(thd)}",
                )
            )
        else:
            out.append(
                _finding("thd", "ripple", Grade(GOOD, 0), said, head=f"the current is close to a sine ({_pc(thd)} THD)")
            )
    torque_pp, torque = _num(ripple.get("torque_pp")), _num(ripple.get("torque_mean"))
    if torque_pp is not None and torque and abs(torque) > 1e-9:
        share = torque_pp / abs(torque)
        said = f"torque ripple {_n(torque_pp)} N·m peak to peak, {_pc(share)} of the {_n(abs(torque))} N·m made"
        if share > TORQUE_RIPPLE_POOR:
            lever, expect = _ripple_lever(q, "torque")
            out.append(
                _finding(
                    "torque_ripple",
                    "ripple",
                    Grade(IMPROVE, 1),
                    said,
                    Advice(lever, expect),
                    head=f"the torque ripples {_pc(share)}",
                )
            )
        elif share <= TORQUE_RIPPLE_GOOD:
            out.append(
                _finding("torque_ripple", "ripple", Grade(GOOD, 0), said, head=f"the torque ripples only {_pc(share)}")
            )
    return out
