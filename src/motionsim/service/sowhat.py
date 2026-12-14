"""The "so what" of each block of each application, said in the block's open door: what the choice
decides, what makes it good and what would make it bad, in two or three sentences of the
application's own.

The text is a template. A figure is a named slot ({bus_v}, {i_peak}), filled by the page from the
design as it stands and its answer, never typed here. A sentence that is true only of some designs
names the facts that make it true (`when`); a block's text describes a choice (`holds`: this part,
this kind of motor, this scheme), and once the design has left that choice the page says the
block's generic reason in its place. SLOTS and FACTS are everything the page can fill and tell.

Keyed as PRACTICE is, by the made-up part offered for the application; the four power products
are keyed by their own names, each block a stage of the unit's line."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from motionsim.service.sowhat_units import UNITS


@dataclass(frozen=True)
class Said:
    """One sentence, and the facts of the design it is true on (each a value, or several)."""

    text: str
    when: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Block:
    lines: tuple[Said, ...]
    holds: dict[str, str | tuple[str, ...]] = field(default_factory=dict)

    def said(self) -> dict:
        return {
            "holds": {k: list(v) if isinstance(v, tuple) else [v] for k, v in self.holds.items()},
            "lines": [{"text": s.text, "when": s.when} for s in self.lines],
        }


def _b(*lines: str | tuple[str, dict[str, str]], **holds: str | tuple[str, ...]) -> Block:
    return Block(tuple(Said(x) if isinstance(x, str) else Said(*x) for x in lines), holds)


# The figures the page fills, from a drive's design and its answer, then from a unit's file.
SLOTS = frozenset(
    [
        "shaft_w",
        "torque",
        "rpm",
        "bus_v",
        "khz",
        "f_el",
        "poles",
        "l_motor",
        "i_limit",
        "cells",
        "cell_cut",
        "v_charged",
        "v_class",
        "class_x",
        "i_peak",
        "loss_w",
        "cond_w",
        "sw_w",
        "lead_share",
        "emf_v",
        "mains_w",
        "fe_loss",
        "pf",
        "supply_w",
        "gate_v",
        "control_khz",
        "cpu_load",
        "steps_turn",
        "req.wash",
        "req.torque",
        "chem",
        "kwh",
        "pack_v",
        "i_out",
        "i_in",
        "pack_kw",
        "need_v",
        "v_ll",
        "hz",
        "kva",
        "load_kw",
        "load_kva",
        "motor_kw",
        "back_kw",
        "run_h",
        "home_kwh",
        "export_kw",
        "backup_kw",
        "outage_h",
        "modules",
        "module_w",
        "array_kw",
        "strings",
        "chargers",
        "charger_kw",
        "inlet_kw",
        "fast_kw",
        "aux_w",
        "aux_ah",
        "boost_x",
        "phases",
        "i_full",
        "inv_khz",
        "boost_khz",
        "dcdc",
        "stage_out",
        "stage_w",
        "stage_more",
        "stage_tj",
    ]
)
# What the page tells of a design, and the values each can take ("" where any value is one).
FACTS: dict[str, tuple[str, ...]] = {
    "part": ("ours", "other"),
    "kind": (),
    "magnets": ("surface", "interior"),
    "supply": ("battery", "mains", "dc"),
    "front": ("pfc", "rectifier"),
    "lead": ("conduction", "switching", "even"),
    "emf": ("above", "below"),
    "touch": ("safe", "not"),
    "sixty": ("tight", "roomy"),
    "traction": ("high", "low"),
    "pwm": ("continuous", "clamped"),
    "gate": ("bootstrap", "isolated"),
    "rail": (),
    "scheme": (),
    "controller": ("standard", "fast", "other"),
    "grid": ("yes", "no"),
    "motor": ("yes", "no"),
    "back": ("yes", "no"),
    "fast": ("cells", "inlet"),
    "boost": ("yes", "no"),
    "dcdc": ("boost", "dab", "cllc"),
    "stage": ("integrated", "diode", "sync"),
    "built": ("class", "parts"),
}

_CONDUCTION, _SWITCHING, _EVEN = {"lead": "conduction"}, {"lead": "switching"}, {"lead": "even"}
_BOOTSTRAP, _ISOLATED = {"gate": "bootstrap"}, {"gate": "isolated"}
_PFC, _RECTIFIER = {"front": "pfc"}, {"front": "rectifier"}
_SENSORLESS = "sensorless_emf"

DRIVES: dict[str, dict[str, Block]] = {
    "example-gan": {
        "budget": _b(
            "{shaft_w} from {cells} cells means about {i_peak} peak in the motor on a {bus_v} bus.",
            (
                "That low voltage is what makes the current, not the switching, the cost: every milliohm in the "
                "switch and the wiring is run time lost.",
                _CONDUCTION,
            ),
            ("Every watt lost in the switch and the wiring is run time lost.", _SWITCHING),
            ("Every watt lost in the switch and the wiring is run time lost.", _EVEN),
            "One more cell would cut the current by about {cell_cut} but adds a cell to the handle.",
            supply="battery",
        ),
        "switch": _b(
            "A {v_class} GaN part on a {bus_v} bus.",
            "At {rpm} the motor's inductance is so low that a slow carrier leaves a rough current, and GaN switches "
            "at {khz} for {sw_w}, a little over half of what an 80 V silicon part pays.",
            "It is the dearer choice: at this carrier silicon still does the job, and GaN earns its price as the "
            "carrier climbs.",
            part="ours",
        ),
        "motor": _b(
            "{poles}-pole permanent-magnet at {rpm} and {torque}.",
            "Suction comes from tip speed, so a fan this small has to spin this fast.",
            "The price is a {f_el} electrical frequency, which is what forces the fast carrier and the fast control "
            "loop.",
            kind="pmsm",
            magnets="surface",
        ),
        "supply": _b(
            "The gates, the sensing and the controller take {supply_w} straight from the {bus_v} battery, for the "
            "whole of the run time.",
            (
                "The high sides are bootstrapped from the {gate_v} rail, which costs almost nothing and holds because "
                "the motor never stands still under load.",
                _BOOTSTRAP,
            ),
            ("Each high side has its own isolated bias: more parts, and it holds at any duty.", _ISOLATED),
            "What would make it bad is the gates coming up before the logic: the rails are brought up in order.",
            supply="battery",
        ),
        "controller": _b(
            "The current turns at {f_el}, so the control has only {steps_turn} steps in each turn of it.",
            "It runs every carrier period, {control_khz}, and that takes {cpu_load} of the processor.",
            "A slower chip would force a slower loop, and the estimator would lose the rotor at full speed.",
            controller="standard",
        ),
        "control": _b(
            "Sensorless, from the back-EMF.",
            "No sensor survives or fits at this speed, and a fan is light at the start, so the blind start is short.",
            "The risk is a blocked inlet: the load changes suddenly, and the estimator must hold through it.",
            scheme=_SENSORLESS,
        ),
    },
    "example": {
        "budget": _b(
            (
                "The drum needs {torque} at {rpm} in the spin, about {shaft_w}, from a {bus_v} link held by its PFC "
                "stage.",
                _PFC,
            ),
            (
                "The drum needs {torque} at {rpm} in the spin, about {shaft_w}, from a {bus_v} rectified mains link.",
                _RECTIFIER,
            ),
            "At that voltage the current is only {i_peak} peak, so the switches lose only {loss_w}.",
            (
                "The budget is set by voltage: the spin's back-EMF climbs to {emf_v}, above the link, and that "
                "decides the {v_class} class.",
                {"emf": "above"},
            ),
            (
                "The budget is set by voltage: the link and its overshoot, not the current, decide the {v_class} "
                "class.",
                {"emf": "below"},
            ),
            supply="mains",
        ),
        "front_end": _b(
            (
                "It shapes the mains current to a power factor of {pf} and holds the link at {bus_v}, which leaves "
                "the spin less field to weaken.",
                _PFC,
            ),
            ("It costs {fe_loss} and an inductor, in a machine sold on its price.", _PFC),
            (
                "A rectifier and a capacitor: the cheapest front end, with the link left to follow the mains near "
                "{bus_v}.",
                _RECTIFIER,
            ),
            (
                "It draws its current in short peaks, at a power factor of {pf}; a PFC stage would shape it and "
                "hold the link higher for the spin.",
                _RECTIFIER,
            ),
            supply="mains",
        ),
        "switch": _b(
            "A {v_class} IGBT module with six switches and their driver in one package.",
            (
                "At {i_peak} and {khz} its loss is small and split evenly between conduction and switching, and one "
                "module is the cheapest board.",
                _EVEN,
            ),
            (
                "At {i_peak} and {khz} its loss is small, about {lead_share} of it conduction, and one module is the "
                "cheapest board.",
                _CONDUCTION,
            ),
            (
                "At {i_peak} and {khz} its loss is small, about {lead_share} of it switching, and one module is the "
                "cheapest board.",
                _SWITCHING,
            ),
            "A MOSFET would lose less at light load, which matters little in a product that runs an hour a day.",
            part="ours",
        ),
        "motor": _b(
            "Direct-drive permanent-magnet with {poles} poles.",
            "Many poles give the torque to tumble a wet load with no belt or gearbox to wear or make noise.",
            (
                "The cost is a spin far above base speed: the field must be weakened, and if control is lost there "
                "the motor's voltage exceeds the link.",
                {"emf": "above"},
            ),
            (
                "At this spin speed its voltage stays under the link, so no field is weakened and a lost control "
                "does the switches no harm.",
                {"emf": "below"},
            ),
            kind="pmsm",
            magnets="surface",
        ),
        "supply": _b(
            "A flyback steps the {bus_v} link down to {gate_v} for the gates and the relay and to the logic's "
            "rails: {supply_w}, whenever the machine is awake.",
            (
                "The high sides are bootstrapped, the fewest parts on a board built to a price; each is charged "
                "again whenever its leg switches.",
                _BOOTSTRAP,
            ),
            ("Each high side has its own isolated bias: more parts, and it holds at any duty.", _ISOLATED),
            supply="mains",
            rail="flyback",
        ),
        "controller": _b(
            "The control step runs at {control_khz} and takes {cpu_load} of the processor, so a chip of the common "
            "class is enough for a washer.",
            "What it must have is a break input that stops the stage in hardware, for the spin, where the motor's "
            "voltage can pass the link.",
            controller="standard",
        ),
        "control": _b(
            "Field-oriented with a speed loop and field weakening.",
            "The same drive must reverse the drum gently at {req.wash} and hold {rpm} with an unbalanced load.",
            (
                "Weakening is what reaches the spin; its limit is what protects the switches if the mains drops "
                "mid-spin.",
                {"emf": "above"},
            ),
            scheme=("foc_servo", "foc_high_speed"),
        ),
    },
    "example-mosfet": {
        "budget": _b(
            "{torque} at {rpm} is {shaft_w} at the motor from a {bus_v} bus, so {i_peak} peak.",
            ("Staying under 60 V keeps the robot touch-safe, and the price is that current.", {"touch": "safe"}),
            (
                "Conduction is about {lead_share} of the {loss_w} lost, and the bus must also absorb what a braking "
                "joint returns.",
                _CONDUCTION,
            ),
            ("The bus must also absorb what a braking joint returns.", _SWITCHING),
            ("The bus must also absorb what a braking joint returns.", _EVEN),
            supply="battery",
        ),
        "switch": _b(
            "{v_class} silicon MOSFETs, six discretes.",
            "{class_x} the bus voltage leaves room for the overshoot at {i_peak} and for the bus rising when the "
            "joint brakes.",
            (
                "A 60 V part would conduct better but leaves almost no margin over the {v_charged} of a full battery.",
                {"sixty": "tight"},
            ),
            part="ours",
        ),
        "motor": _b(
            "Permanent-magnet servo through a gear.",
            "It gives the most torque for its mass, and the gear trades the motor's {rpm} for the joint's "
            "{req.torque}.",
            "The gear also multiplies the rotor's inertia at the joint, which limits how fast the arm can reverse.",
            kind="pmsm",
            magnets="surface",
        ),
        "supply": _b(
            "{supply_w} from the {bus_v} bus feeds the gates at {gate_v}, the encoder and the controller.",
            "The bus rises when the joint brakes, so the first converter is sized for the bus at its highest, not "
            "at its nominal.",
            (
                "Bootstrapped high sides hold here because the stage keeps switching while the joint stands still.",
                _BOOTSTRAP,
            ),
            ("Each high side has its own isolated bias: more parts, and it holds at any duty.", _ISOLATED),
            supply="battery",
        ),
        "controller": _b(
            "The joint's stiffness is the current loop's speed, so the step runs every carrier period, "
            "{control_khz}, and takes {cpu_load} of the processor.",
            "The room left is what the trajectory and the link to the robot's main computer run in; a chip with "
            "none makes a joint that lags its command.",
            controller="standard",
        ),
        "control": _b(
            "Field-oriented with an encoder: position, speed and current loops.",
            "The joint holds a load against gravity at standstill, which a sensorless scheme cannot do.",
            "Stiffness comes from the current loop's bandwidth, so the {khz} carrier sets how firm the joint feels.",
            scheme=("servo_joint", "foc_servo"),
        ),
    },
    "example-mosfet-40v": {
        "budget": _b(
            "{cells} cells give {bus_v} nominal and {v_charged} charged, and the pack sags under load.",
            "{torque} at {rpm} already takes {i_peak} peak, and a jammed bit is held at the motor's {i_limit} limit.",
            "The whole budget is current: the tool's power is what the pack and the switches can carry without "
            "overheating in the hand.",
            supply="battery",
        ),
        "switch": _b(
            "A {v_class} silicon MOSFET of very low on-resistance.",
            (
                "Conduction is about {lead_share} of the {loss_w} lost, so on-resistance is the figure that "
                "matters, and {v_class} on a {v_charged} pack leaves room for the overshoot at stall current.",
                _CONDUCTION,
            ),
            ("{v_class} on a {v_charged} pack leaves room for the overshoot at stall current.", _SWITCHING),
            ("{v_class} on a {v_charged} pack leaves room for the overshoot at stall current.", _EVEN),
            "A higher voltage class would only add resistance.",
            part="ours",
        ),
        "motor": _b(
            "Brushless permanent-magnet with Hall sensors.",
            "It starts straight into the work and runs near a stall, where there is no back-EMF to read.",
            "The sensors add three wires and a board, the price of a start that never fails.",
            kind="pmsm",
            magnets="surface",
        ),
        "supply": _b(
            "The pack sags at a stall and the gates still need their full {gate_v}, so the supply is sized for the "
            "pack at its lowest.",
            "It takes {supply_w}, nothing beside the motor; a gate driven low at stall current is how a tool's "
            "switches burn.",
            ("The high sides are bootstrapped: the fewest parts in a handle with no room.", _BOOTSTRAP),
            ("Each high side has its own isolated bias: more parts, and it holds at any duty.", _ISOLATED),
            supply="battery",
        ),
        "controller": _b(
            "Torque control on the Hall sensors is light work: {cpu_load} of the processor at {control_khz}.",
            "What matters is its break input, which cuts the current in hardware within a period when the bit jams, "
            "before the code has seen it.",
            controller="standard",
        ),
        "control": _b(
            "Torque control on the Hall sensors.",
            "The trigger asks a torque and the work sets the speed.",
            "The current limit is the real design choice: it decides both the tool's punch and whether the pack and "
            "the switches survive a jammed bit.",
            scheme="foc_torque",
        ),
    },
    "example-mosfet-80v": {
        "budget": _b(
            "{cells} cells give {bus_v}: the highest voltage the airframe carries, to keep current and wire weight "
            "down.",
            "{torque} at {rpm} is about {shaft_w} per motor at {i_peak} peak.",
            "Every watt lost is flight time, and every gram of heatsink is payload.",
            supply="battery",
        ),
        "switch": _b(
            "{v_class} silicon MOSFETs at {khz}.",
            "The motor's inductance is only {l_motor}, so a slow carrier would leave a rough current and hot magnets.",
            (
                "The fast carrier makes switching about {lead_share} of the {loss_w} lost, which is the case for GaN "
                "if weight allows the cost.",
                _SWITCHING,
            ),
            (
                "The fast carrier makes switching as large as conduction in the {loss_w} lost, which is the case for "
                "GaN if weight allows the cost.",
                _EVEN,
            ),
            (
                "Even so, conduction is about {lead_share} of the {loss_w} lost, so on-resistance still counts for "
                "more than switching speed.",
                _CONDUCTION,
            ),
            part="ours",
        ),
        "motor": _b(
            "Brushless permanent-magnet with surface magnets and {poles} poles.",
            "It gives the highest power for its mass.",
            "The low inductance that makes it light is also what demands the fast carrier and a fast current loop.",
            kind="pmsm",
            magnets="surface",
        ),
        "supply": _b(
            "Each motor's drive takes {supply_w} from the {bus_v} battery for its gates, its sensing and its "
            "controller: flight time, like every other watt.",
            ("The high sides are bootstrapped, because every part here is weight.", _BOOTSTRAP),
            (
                "Each high side has its own isolated bias: more parts and more weight, and it holds at any duty.",
                _ISOLATED,
            ),
            "The battery falls through the flight, so the gates' {gate_v} must hold with the pack nearly empty.",
            supply="battery",
        ),
        "controller": _b(
            "At {f_el} electrical the sensorless loop runs every carrier period, {control_khz}, and takes "
            "{cpu_load} of the processor.",
            "A chip that cannot finish its step in a period delays the thrust, and the airframe's stability rests "
            "on how fast thrust follows the command.",
            controller="standard",
        ),
        "control": _b(
            "Sensorless, from the back-EMF.",
            "No sensor to weigh or fail, and a propeller is light at the start.",
            "What matters in flight is how fast thrust follows the command, so the loop's bandwidth is a "
            "flight-stability figure, not only an efficiency one.",
            scheme=_SENSORLESS,
        ),
    },
    "example-sic": {
        "budget": _b(
            "The compressor takes {torque} at {rpm}, about {shaft_w}, from a {bus_v} link at {i_peak} peak.",
            "It runs for hours at part load, so seasonal efficiency counts more than the peak.",
            (
                "Drawing {mains_w} from the mains for hours, it shapes its current with a PFC stage, which holds the "
                "link at {bus_v}.",
                _PFC,
            ),
            (
                "A unit that draws this from the mains for hours is usually given a PFC stage, which would lift the "
                "link and hold it.",
                _RECTIFIER,
            ),
            supply="mains",
        ),
        "front_end": _b(
            (
                "The compressor draws {mains_w} for hours, so its mains current is shaped, here to a power factor "
                "of {pf}.",
                _PFC,
            ),
            (
                "It holds the link at {bus_v} whatever the mains does, and its {fe_loss} counts in the season's "
                "efficiency beside the inverter's {loss_w}.",
                _PFC,
            ),
            (
                "A rectifier and a capacitor: nothing switches, and the link follows the mains near {bus_v}.",
                _RECTIFIER,
            ),
            (
                "Its current comes in short peaks, at a power factor of {pf}, which a unit running for hours is "
                "usually not allowed.",
                _RECTIFIER,
            ),
            supply="mains",
        ),
        "switch": _b(
            "A {v_class} SiC MOSFET where most units use a 600 V IGBT module.",
            "At part load a MOSFET conducts with no fixed voltage drop, so it loses less across the season.",
            (
                "Here switching is {sw_w} of the {loss_w} lost, so the carrier frequency is the lever: lower it and "
                "the loss falls, at the price of noise.",
                _SWITCHING,
            ),
            (
                "Here conduction is {cond_w} of the {loss_w} lost, so on-resistance is the lever, more than the "
                "carrier frequency.",
                _CONDUCTION,
            ),
            (
                "Here the {loss_w} lost is split evenly between conduction and switching, so the carrier frequency "
                "and on-resistance count alike.",
                _EVEN,
            ),
            part="ours",
        ),
        "motor": _b(
            "Permanent-magnet with buried magnets, sealed in the compressor.",
            "It gives the best efficiency over the wide speed range a variable-speed unit uses.",
            "Sealed in refrigerant it can carry no sensor and cannot be serviced, so it must be protected from "
            "demagnetising at a hot stall.",
            kind="pmsm",
            magnets="interior",
        ),
        "supply": _b(
            "A flyback off the {bus_v} link makes {gate_v} for the gates and the relay and the logic's rails: "
            "{supply_w}, drawn for every hour the unit runs.",
            (
                "Each high side has its own isolated bias with a negative turn-off voltage, which a fast switch "
                "needs to stay off through its own edges.",
                _ISOLATED,
            ),
            (
                "The high sides are bootstrapped: the fewest parts, with no negative voltage to hold a fast switch "
                "off.",
                _BOOTSTRAP,
            ),
            supply="mains",
            rail="flyback",
        ),
        "controller": _b(
            "The compressor runs for hours at a steady speed, so its loop gains nothing from hurry: it runs at "
            "{control_khz}.",
            "The faster class is here for the arithmetic of a buried-magnet motor run with no sensor, which takes "
            "about {cpu_load} of its period.",
            controller="fast",
        ),
        "control": _b(
            "Sensorless field-oriented, started open loop.",
            "The start is the weak point: the compressor may start against pressure, and a failed start must be "
            "detected and retried.",
            "Once running, the estimator holds from low speed to the top.",
            scheme=_SENSORLESS,
        ),
    },
    "example-sic-module": {
        "budget": _b(
            "{torque} at {rpm} is {shaft_w} from a battery of {bus_v}, at {i_peak} peak.",
            (
                "{bus_v} halves the current of a 400 V car for the same power, which halves the cable and speeds "
                "charging.",
                {"traction": "high"},
            ),
            ("The price is a {v_class} switch class and more demanding insulation.", {"traction": "high"}),
            (
                "At {bus_v} the current is twice that of an 800 V car for the same power: a heavier cable and "
                "slower charging, for a lower switch class and easier insulation.",
                {"traction": "low"},
            ),
            supply="battery",
        ),
        "switch": _b(
            "A {v_class} SiC module.",
            "Most driving is at part load, where SiC loses far less than an IGBT, and that is range.",
            (
                "Switching is {sw_w} of the {loss_w} lost, so the modulation scheme is worth as much as the part: "
                "clamping the legs cuts it by about half.",
                {"lead": "switching", "pwm": "continuous"},
            ),
            (
                "The {loss_w} lost is split evenly between conduction and switching, so the modulation scheme still "
                "counts: clamping the legs cuts the switching by about half.",
                {"lead": "even", "pwm": "continuous"},
            ),
            (
                "Conduction is {cond_w} of the {loss_w} lost, so the part's on-resistance is worth more than the "
                "modulation scheme.",
                {"lead": "conduction", "pwm": "continuous"},
            ),
            (
                "The legs are clamped in turn, which cuts the switching by about half: it is {sw_w} of the "
                "{loss_w} lost.",
                {"pwm": "clamped"},
            ),
            part="ours",
        ),
        "motor": _b(
            "Permanent-magnet with buried magnets and {poles} poles.",
            "It gives the highest torque and efficiency for its size, with a wide field-weakening range for "
            "motorway speed.",
            "The magnets keep generating when the inverter is off, which makes a fault at speed the case the design "
            "must survive.",
            kind="pmsm",
            magnets="interior",
        ),
        "supply": _b(
            "The control supplies come off the {bus_v} battery through a flyback, {supply_w} in all.",
            (
                "Each high side has its own isolated bias, which a module at this voltage needs: its gate is held "
                "off with a negative voltage.",
                _ISOLATED,
            ),
            (
                "The high sides are bootstrapped: the fewest parts, with no negative voltage to hold the gates off.",
                _BOOTSTRAP,
            ),
            "A drive that loses this supply at speed loses control of a motor that is still generating, so it is "
            "the one supply that must hold through a fault.",
            supply="battery",
            rail="flyback",
        ),
        "controller": _b(
            "Torque control deep in field weakening runs every carrier period, {control_khz}, and takes {cpu_load} "
            "of the processor.",
            "In a car the controller is also a safety part: its break input opens the stage in hardware, without "
            "waiting for the code.",
            controller="standard",
        ),
        "control": _b(
            "Field-oriented torque control with a resolver, deep into field weakening.",
            "The pedal asks a torque and the road sets the speed.",
            "Torque accuracy at high speed depends on knowing the rotor angle well, hence the resolver.",
            scheme="foc_torque",
        ),
    },
}

_INTEGRATED, _DIODE, _SYNC = {"stage": "integrated"}, {"stage": "diode"}, {"stage": "sync"}
_HOT = "What would make it bad is a part too small for what it blocks or too hot on its copper: here the hottest settles at {stage_tj}."
# A choice inside a block, by what is chosen for: how a switching rail's power stage is built.
CHOICES: dict[str, dict[str, Block]] = {
    "supply_stage": {
        "buck": _b(
            "How this rail's power stage is built decides who chooses its switches: an integrated converter brings "
            "its own, a controller lets you pick the MOSFET and what rectifies beside it.",
            (
                "At {stage_out} it loses {stage_w} as one part with its switches inside, which is hard to beat at "
                "this current and is why it is proposed.",
                _INTEGRATED,
            ),
            (
                "With a MOSFET and a diode it loses {stage_w}, {stage_more} the integrated converter: the diode's "
                "drop is paid for the whole of the off-time, which costs most where the output is low.",
                _DIODE,
            ),
            (
                "With two MOSFETs it loses {stage_w}, {stage_more} the integrated converter: no diode's drop, for "
                "two gates to drive at every edge and a dead time between them.",
                _SYNC,
            ),
            (_HOT, _DIODE),
            (_HOT, _SYNC),
        ),
        "flyback": _b(
            "How the flyback's power stage is built decides who chooses its switch: an integrated converter brings "
            "its own, a controller lets you pick the primary MOSFET and what rectifies each output.",
            (
                "For {stage_out} it loses {stage_w} as one part with its switch inside, which is hard to beat at a "
                "few watts and is why it is proposed.",
                _INTEGRATED,
            ),
            (
                "With a MOSFET and a diode on each output it loses {stage_w}, {stage_more} the integrated "
                "converter: the switch turns on in a valley of its ringing, so what its own output charge holds "
                "there is what each period costs.",
                _DIODE,
            ),
            (
                "With a MOSFET on each output in a diode's place it loses {stage_w}, {stage_more} the integrated "
                "converter: the outputs keep the drop a diode would take, for a gate to drive on each.",
                _SYNC,
            ),
            (
                "Its switch has to stand the input, the voltage reflected from the outputs and the clamp's spike "
                "together; here the hottest part settles at {stage_tj}.",
                _DIODE,
            ),
            (
                "Its switch has to stand the input, the voltage reflected from the outputs and the clamp's spike "
                "together; here the hottest part settles at {stage_tj}.",
                _SYNC,
            ),
        ),
        # Over the rails on the Supply's door: what each is built from, with Change beside it.
        "rails": _b(
            "What each switching rail is built from is yours to change: an integrated converter brings its "
            "switches, a controller takes the MOSFET and the rectifier you pick.",
            (
                "Each is an integrated converter now, the fewest parts for what these rails carry.",
                {"built": "class"},
            ),
            (
                "The rails built from parts you chose lose {stage_w} between them, each part judged with its "
                "rail's checks.",
                {"built": "parts"},
            ),
        ),
    },
}

SO_WHAT: dict[str, dict[str, Block]] = {
    **DRIVES,
    **CHOICES,
    **{k: {b: _b(*lines) for b, lines in v.items()} for k, v in UNITS.items()},
}

_SLOT = re.compile(r"\{([a-z0-9_.]+)\}")


def slots_of(text: str) -> list[str]:
    """The slots a sentence names."""
    return _SLOT.findall(text)


def said() -> dict:
    """The text as the page is given it, with its setup: every application's blocks."""
    return {key: {block: b.said() for block, b in blocks.items()} for key, blocks in SO_WHAT.items()}
