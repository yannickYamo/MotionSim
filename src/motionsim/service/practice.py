"""What the drives of an application are usually built with: the supply, the switch, the motor
and the control, each with its reason in a line. Said to the user who chose the application, before
a part is chosen: it is common practice, stated as such, and no part is ruled out by it.

Keyed by the made-up part offered for the application (workspace.USES). Each entry is what
most such products use today; where the made-up part is the less common choice, the line says
which is the common one."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    what: str
    why: str


@dataclass(frozen=True)
class Practice:
    icon: str  # the application's icon on the first screen (Tabler)
    supply: Line
    switch: Line
    motor: Line
    control: Line

    def said(self) -> dict:
        return {
            "icon": self.icon,
            "rows": [
                {"name": name, "what": line.what, "why": line.why}
                for name, line in (
                    ("Supply", self.supply),
                    ("Switch", self.switch),
                    ("Motor", self.motor),
                    ("Control", self.control),
                )
            ],
        }


PRACTICE: dict[str, Practice] = {
    "example": Practice(
        "wash-machine",
        Line(
            "230 V mains, one phase, through a rectifier or a boost PFC",
            "the link sits near 325 V rectified, or 390 V where a PFC stage holds it",
        ),
        Line(
            "600 V IGBT, six in one module",
            "rectified 230 V mains gives a link near 325 V, and the spin's back-EMF rises above it; "
            "at 5 to 16 kHz and a few amperes an IGBT module with its driver is the usual choice",
        ),
        Line(
            "permanent-magnet, direct drive, many poles",
            "no belt, high torque to tumble a wet load, and the field weakened for the spin",
        ),
        Line(
            "field-oriented, speed loop, field weakening",
            "the drum reverses at a few percent of the spin speed, then spins far above the motor's base speed",
        ),
    ),
    "example-mosfet": Practice(
        "robot",
        Line(
            "48 V battery",
            "a legged or wheeled robot carries it, and a joint that brakes gives its energy back to it; an arm on a bench takes the same 48 V from a power supply",
        ),
        Line(
            "100 V silicon MOSFET, six discretes",
            "a 48 V bus, with room for the overshoot and for the energy a braking joint gives back",
        ),
        Line(
            "permanent-magnet servo through a gear",
            "high torque for its mass, and a gear of tens to one brings the motor's speed down to the joint's",
        ),
        Line(
            "field-oriented with an encoder: position, speed and current loops",
            "the joint holds against gravity at standstill and follows a trajectory",
        ),
    ),
    "example-mosfet-40v": Practice(
        "hammer",
        Line(
            "18 V battery pack; 36 V in the heaviest tools",
            "five lithium cells in the handle, 21 V at full charge, which sag under the stall current; "
            "ten cells, 42 V charged, where the tool needs more power",
        ),
        Line(
            "40 V silicon MOSFET of very low on-resistance on 18 V; 60 to 80 V on 36 V",
            "a part is chosen for the pack at full charge, with room for the overshoot, and stall currents "
            "of 100 A and more make conduction the loss",
        ),
        Line(
            "brushless permanent-magnet with Hall sensors",
            "it starts into the work and is loaded near a stall, where a sensor is needed to commutate",
        ),
        Line(
            "torque control on the Hall sensors",
            "the trigger asks a torque; six-step commutation is the common form, field-oriented in newer tools",
        ),
    ),
    "example-mosfet-80v": Practice(
        "drone",
        Line(
            "battery of 6 to 12 cells, 22 to 44 V",
            "the highest voltage the airframe carries keeps the current and the wiring light",
        ),
        Line(
            "80 V silicon MOSFET",
            "a 12-cell battery of 44 V, switched at 48 kHz because the motor's inductance is tens of microhenries",
        ),
        Line(
            "brushless permanent-magnet, surface magnets",
            "the highest power for its mass, at tens of thousands of rpm",
        ),
        Line(
            "sensorless, from the back-EMF",
            "no rotor sensor for the weight and the cost, and the propeller's load is light at the start",
        ),
    ),
    "example-gan": Practice(
        "vacuum-cleaner",
        Line(
            "25 V battery of seven cells",
            "a cordless stick carries it in the handle; its run time is the product",
        ),
        Line(
            "silicon MOSFET of 30 to 60 V in most; GaN where the carrier is pushed high",
            "a 25 V battery of seven cells; a motor at 100 000 rpm has a low inductance and gains from a high carrier",
        ),
        Line(
            "two-pole permanent-magnet at 80 000 to 125 000 rpm",
            "a small fan moves the air only at a very high speed",
        ),
        Line(
            "sensorless, from the back-EMF",
            "no rotor sensor at that speed, and a fan's load is light at the start",
        ),
    ),
    "example-sic": Practice(
        "air-conditioning",
        Line(
            "230 V mains, one phase, rectified to a link near 325 V; a PFC stage in larger units",
            "a unit that draws over a kilowatt for hours shapes its current with a PFC stage, which holds the "
            "link near 390 V: choose it on the supply step to see that",
        ),
        Line(
            "600 V IGBT module in most; 650 V SiC MOSFET where the season's efficiency counts",
            "a link near 325 V from the mains; the compressor runs at part load most of the year, "
            "where a MOSFET's conduction is lower",
        ),
        Line(
            "permanent-magnet with buried magnets, sealed in the compressor",
            "the highest efficiency over a wide speed range, in the refrigerant",
        ),
        Line(
            "sensorless field-oriented, started open loop",
            "sealed in its shell the motor cannot carry a rotor sensor",
        ),
    ),
    "example-sic-module": Practice(
        "car",
        Line(
            "800 V traction battery; 400 V in most cars on the road",
            "the higher voltage halves the current and the charging time for the same power",
        ),
        Line(
            "1200 V SiC MOSFET module on an 800 V battery; 750 V IGBT or SiC on a 400 V one",
            "most of a car's driving is at part load, where SiC loses less than an IGBT, and it switches at "
            "the higher voltage",
        ),
        Line(
            "permanent-magnet with buried magnets in most; induction or wound-rotor in some",
            "the highest torque and efficiency for its size, with a wide range of field weakening",
        ),
        Line(
            "field-oriented torque control with a resolver, deep into field weakening",
            "the pedal asks a torque and the road sets the speed",
        ),
    ),
}
