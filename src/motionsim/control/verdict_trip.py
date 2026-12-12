"""A trip at speed: the current the motor carried in its safe state, whether it generated back
into the DC link, how soon the drive's check saw the fault that tripped it, and how far a load
on a free shaft fell once the drive let go."""

from __future__ import annotations

import math

from motionsim.control.verdict_finding import GOOD, IMPROVE, Advice, Grade, _finding, _ms, _n, _num
from motionsim.text import written

# The topics a trip's verdict keeps, the run being the stage in its safe state (verdict.findings).
TRIP_TOPICS = ("trip", "thermal")
# A link current under this share of the design current, on average after a trip, is the winding's
# own stored energy going back, not the motor generating into the link.
LINK_FED = 0.05


def _trip(q: dict) -> list[dict]:
    """What a trip at speed did: the current the motor carried and where it settled, the braking
    torque, and whether the motor generated back into the DC link."""
    trip = q.get("trip")
    if not trip:
        return []
    rpm, bridge = _num(trip.get("rpm")) or 0.0, _num(trip.get("bridge_rpm")) or math.inf
    states, peak = trip.get("states") or [], _num(trip.get("i_peak")) or 0.0
    motor, short = _num(trip.get("i_motor")), _num(trip.get("i_short")) or 0.0
    brake, link_mean = _num(trip.get("brake_settled")) or 0.0, _num(trip.get("link_mean")) or 0.0
    design_current = _num(trip.get("i_design")) or max(short, 1e-9)
    at = f"at {written(abs(rpm), 3)} rpm"
    out: list[dict] = []
    fed = "off" in states and abs(rpm) > bridge and link_mean > LINK_FED * design_current
    seen = _trip_seen(trip, at)
    if seen is not None:
        out.append(seen)
    if fed:
        out.append(_trip_link(trip, at, bridge, brake))
    fall = _trip_fall(trip, states)
    if fall is not None:
        out.append(fall)
    if motor and peak > motor:
        lever = {"kind": "test", "param": "safe"} if abs(rpm) < bridge and "short" in states else None
        out.append(
            _finding(
                "trip_peak",
                "trip",
                Grade(IMPROVE, 2),
                f"after the trip {at} a phase carried {_n(peak)} A, {_n(peak / motor, 2)}× the motor's limit, before "
                f"settling at {_n(trip.get('i_settled') or 0.0)} A",
                Advice(
                    lever,
                    "the short's first swing can reach about twice where it settles, near the magnet's flux over Ld; "
                    "past the motor's rating it risks demagnetising the magnets"
                    + ("; below that speed, switched off, the current dies instead" if lever else ""),
                ),
                head=f"the trip's current swings to {_n(peak / motor, 2)}× the motor's limit",
            )
        )
    if not out:
        if states == ["off"]:
            died = _num(trip.get("died"))
            said = (
                f"tripped {at} and switched off: the currents died"
                + (f" within {_ms(died)}" if died is not None else "")
                + ", and the motor makes no torque"
            )
        else:
            how = "shorted" if states == ["short"] else "shorted, then switched off as the speed allowed"
            said = (
                f"tripped {at} and {how}: the current settled at {_n(trip.get('i_settled') or 0.0)} A after a "
                f"swing to {_n(peak)} A, braking at {_n(brake)} N·m, and nothing went back into the link"
            )
        out.append(_finding("trip", "trip", Grade(GOOD, 0), said))
    return out


def _trip_seen(trip: dict, at: str) -> dict | None:
    """A frozen encoder: how soon the drive's check saw it and how far the rotor turned unseen, or,
    under the speed where the back-EMF stands clear of the stage's own errors, that it never did."""
    if trip.get("cause") == "open_switch":
        return _trip_open(trip, at)
    if trip.get("cause") != "encoder":
        return None
    floor = _num(trip.get("seen_floor_rpm")) or 0.0
    seen = _num(trip.get("seen"))
    if seen is None:
        return _finding(
            "trip_unseen",
            "trip",
            Grade(IMPROVE, 3),
            f"the encoder froze {at}, under the {written(floor, 3)} rpm where the back-EMF stands clear of the "
            "stage's own voltage errors: the drive's check never saw it, and the controller went on driving a "
            "current fixed where the encoder stopped while the rotor turned on",
            Advice(
                None,
                "at low speed and at standstill a frozen encoder is seen only by a second sensor, or by a signal "
                "injected for the rotor's saliency to answer",
            ),
            head=f"a frozen encoder goes unseen {at}",
        )
    turned = _num(trip.get("seen_deg")) or 0.0
    return _finding(
        "trip_seen",
        "trip",
        Grade(GOOD, 0),
        f"the encoder froze {at}; the drive's check saw it {_ms(seen)} later, the rotor having turned "
        f"{written(turned, 3)}° electrical unseen, and tripped; it judges above {written(floor, 3)} rpm",
    )


def _trip_open(trip: dict, at: str) -> dict:
    """Leg a's high switch failed open: how soon the drive's check of the phase currents' means saw
    it, or that it never did within the test."""
    seen, turns = _num(trip.get("seen")), _num(trip.get("seen_turns"))
    if seen is None:
        return _finding(
            "trip_unseen",
            "trip",
            Grade(IMPROVE, 3),
            f"leg a's high switch failed open {at}, and within the test the drive's check never saw it: phase a "
            "carried no current into the motor, the other two carrying it instead",
            Advice(
                {"kind": "test", "param": "duration"},
                "the check reads a whole electrical turn of each phase current; a longer test, or more current, gives it "
                "one to read",
            ),
            head=f"an open switch goes unseen {at}",
        )
    return _finding(
        "trip_seen",
        "trip",
        Grade(GOOD, 0),
        f"leg a's high switch failed open {at}; the drive's check saw it {_ms(seen)} later, "
        f"{written(turns or 0.0, 2)} of an electrical turn, from phase a's current meaning away from nought, and "
        "tripped",
    )


def _trip_link(trip: dict, at: str, bridge: float, brake: float) -> dict:
    """The motor generating into the DC link once switched off above the bridge speed: what the
    supply does with it, a battery taking it back, any other leaving the capacitor to charge until
    the bridge stops conducting, against the device's rating."""
    energy = _num(trip.get("link_energy")) or 0.0
    settles, rating = _num(trip.get("v_link_settles")), _num(trip.get("v_rating"))
    severity, where = 3, ""
    if trip.get("supply") == "battery":
        where = "; the battery takes it back as charge"
        severity = 2
    elif settles is not None:
        where = f"; with nothing to take it back, the link charges toward {written(settles, 3)} V"
        if rating is not None and settles > rating:
            where += f", past the device's {written(rating, 3)} V rating"
        elif rating is not None:
            where += f", within the device's {written(rating, 3)} V rating"
    return _finding(
        "trip_link",
        "trip",
        Grade(IMPROVE, severity),
        f"switched off {at}, above the {written(bridge, 3)} rpm where the magnet's voltage passes the DC "
        f"link's, the motor generated back into the link: up to {_n(trip.get('link_peak') or 0.0)} A, "
        f"{_n(energy)} J over the test, braking at {_n(brake)} N·m" + where,
        Advice(
            {"kind": "test", "param": "safe"},
            "shorted, the winding keeps its current to itself and the link takes none",
        ),
        head=f"switched off {at}, the motor charges the DC link",
    )


HELD_DEG = 360.0 / 4096.0  # °, one count of a 12-bit encoder
CAUGHT_DEG = 1.0  # °, at the load: a fall under this with the winding shorted leaves nothing to change


def _trip_fall(trip: dict, states: list) -> dict | None:
    """On a free shaft, how far what the motor turns fell once the drive let go, and the lever that
    shortens it: the short, where the gates were off; the brake's delay, where it was shorted."""
    fall = _num(trip.get("fall_deg"))
    # Less than one count of a 12-bit encoder at the load: the load was held, nothing fell.
    if fall is None or abs(fall) < HELD_DEG:
        return None
    peak = _num(trip.get("fall_peak_rpm")) or 0.0
    delay = _num(trip.get("brake_delay"))
    caught = (
        f"before the holding brake bit {_ms(delay)} after the trip" if delay is not None else "with no brake to hold it"
    )
    shorted = "short" in states
    said = f"once the drive let go, the load fell {written(fall, 3)}° {caught}, the motor reaching {_n(peak)} rpm" + (
        ", the shorted winding braking it" if shorted else ", nothing braking it"
    )
    if shorted and abs(fall) < CAUGHT_DEG:
        return _finding(
            "trip_fall", "trip", Grade(GOOD, 0), said, head=f"the load is caught within {written(fall, 3)}°"
        )
    lever = {"kind": "test", "param": "brake_delay" if shorted else "safe"}
    advice = (
        "a brake that bites sooner shortens the fall"
        if shorted
        else "shorted, the winding brakes the fall in proportion to its speed until the brake bites"
    )
    return _finding(
        "trip_fall",
        "trip",
        Grade(IMPROVE, 1 if shorted else 2),
        said,
        Advice(lever, advice),
        head=f"the load falls {written(fall, 3)}°",
    )
