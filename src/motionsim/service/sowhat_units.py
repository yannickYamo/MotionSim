"""The "so what" of each stage of the four power products, as sowhat.py holds a drive's blocks:
templates whose figures the page fills from the unit's file. A stage is said only where the unit
has it (a stage that holds the bus, chargers, a 12 V side, a bus resistor), and that stage by the
way it is made ({dcdc}: a boost, a dual active bridge, a CLLC stage); the bus the stages meet on,
the controller that times them and the control that holds them are said for every product."""

from __future__ import annotations

Lines = tuple[str | tuple[str, dict[str, str]], ...]

_GRID, _ISLAND = {"grid": "yes"}, {"grid": "no"}
_MOTOR, _NO_MOTOR = {"motor": "yes"}, {"motor": "no"}
_BOOST, _NO_BOOST = {"boost": "yes"}, {"boost": "no"}

# The bus's capacitors, the same on every product: what they carry, and how the stages meet.
_BANK: Lines = (
    "Its capacitors carry the ripple of every stage at once, and that current, more than the voltage, is what "
    "ages them.",
    "Each stage sees the others through it as a load that pushes back, which is why they are judged run together.",
)
# The stage that holds the bus made of bridges: what the transformer and the second bridge change.
_DAB = (
    "It isolates the pack through a transformer whose turns take the step, and sets the power by the shift "
    "between its two bridges: twice the switches, turned on softly over part of its load.",
    {"dcdc": "dab"},
)
_CLLC = (
    "It isolates the pack through a transformer tuned with its capacitors, and holds the bus by its switching "
    "frequency: twice the switches, turned on softly.",
    {"dcdc": "cllc"},
)
_IS_BOOST = {"dcdc": "boost"}
_ROOM = "What makes it good is room: every loop finishes inside its period, with the protection answered first."

UNITS: dict[str, dict[str, Lines]] = {
    "unit": {
        "pack": (
            "{cells} {chem} cells make about {pack_v} and hold {kwh}: {run_h} at the {load_kw} the loads take.",
            "It gives up to {i_out}, about {pack_kw}, which is what carries a motor's start.",
            "Cold or full it takes back less than its {i_in}, and that is when power coming back needs somewhere "
            "else to go.",
        ),
        "boost": (
            "The pack sits near {pack_v} and falls as it empties, and {v_ll} line to line needs {need_v} on the bus "
            "at the least.",
            "The {dcdc} holds {bus_v} whatever the charge, so the inverter never runs short of voltage.",
            ("Every kilowatt-hour the unit delivers passes through it, so its loss is paid on all of them.", _IS_BOOST),
            _DAB,
            _CLLC,
        ),
        "inverter": (
            "It makes {v_ll}, {hz} three-phase for the outlets, rated {kva}.",
            (
                "The rating must cover more than the {load_kw} drawn: at a power factor of {pf} the loads take "
                "{load_kva}, and a {motor_kw} motor started across the line asks several times its own rating for "
                "a moment.",
                _MOTOR,
            ),
            (
                "The rating must cover more than the {load_kw} drawn: at a power factor of {pf} the loads take "
                "{load_kva}.",
                _NO_MOTOR,
            ),
            "What would make it bad is one heavily loaded phase, which heats one leg while the rating looks unused.",
        ),
        "loads": (
            "{load_kw} at a power factor of {pf} is what the unit is sized to run.",
            ("The {motor_kw} motor started across the line sets the surge the inverter must carry.", _MOTOR),
            ("Its power factor counts as much as its kilowatts, since the inverter is rated in kVA.", _NO_MOTOR),
            (
                "The {back_kw} coming back from the loads sets what the pack, or the bus resistor, must take.",
                {"back": "yes"},
            ),
        ),
        "charger": (
            "{chargers} chargers of {charger_kw} share a {inlet_kw} AC point: slow, and found on any site.",
            (
                "The {fast_kw} DC fast inlet goes straight onto the pack, where the cells' {i_in}, not the inlet, "
                "decides how fast it fills.",
                {"fast": "cells"},
            ),
            (
                "The {fast_kw} DC fast inlet goes straight onto the pack, inside the {i_in} the cells accept.",
                {"fast": "inlet"},
            ),
            "Cold cells accept less still, so a winter fill takes longer than the figures on the inlet say.",
        ),
        "aux": (
            "{aux_w} off the bus runs the unit's own fans and controller.",
            "Its {aux_ah} 12 V battery is what wakes the unit after it has stood asleep, so the sleep drain decides "
            "how long it can be left.",
            "If this supply fails, every other stage is blind.",
        ),
        "resistor": (
            "When the loads send power back and the cells are cold or full, the bus has nowhere to put it and rises.",
            ("The resistor burns that power, up to the {back_kw} the loads return.", {"back": "yes"}),
            "Without it the unit trips off in the middle of a braking load.",
        ),
        "bus": (
            ("Every stage meets on one bus, which the {dcdc} holds at {bus_v}.", _BOOST),
            ("Every stage meets on the pack's own voltage, about {pack_v}, which falls as it empties.", _NO_BOOST),
            *_BANK,
        ),
        "controller": (
            (
                "One controller times the inverter's legs at {inv_khz} and the {dcdc}'s at {boost_khz}, and reads "
                "each stage's current in step with its own carrier.",
                _BOOST,
            ),
            (
                "One controller times the inverter's legs at {inv_khz} and reads their currents in step with the "
                "carrier.",
                _NO_BOOST,
            ),
            _ROOM,
            "A chip with too few timers makes two stages share one, and then neither is sampled at its quiet instant.",
        ),
        "control": (
            "The inverter holds {v_ll} at {hz} by itself, a voltage loop round a current loop, since no grid stands "
            "behind it.",
            (
                "The {dcdc}'s loop holds the bus at {bus_v} while the load steps: slower than the inverter's current "
                "loop, faster than the load.",
                _BOOST,
            ),
            (
                "The bus is the pack's own voltage, about {pack_v}, so the loop rides its fall as the pack empties.",
                _NO_BOOST,
            ),
            (
                "The {motor_kw} motor started across the line is the test: the voltage must hold through its surge.",
                _MOTOR,
            ),
            (
                "A load switched on at once is the test: the voltage dips little and comes back without ringing.",
                _NO_MOTOR,
            ),
        ),
    },
    "home_battery": {
        "pack": (
            "{cells} {chem} cells make about {pack_v} and hold {kwh}, against the {home_kwh} the home takes in a day.",
            "It moves the roof's noon surplus to the evening, and gives up to {i_out}, about {pack_kw}.",
            "What wears it is cycling: a full cycle a day is what its life is counted in.",
        ),
        "boost": (
            "The pack sits near {pack_v}; a {v_ll} grid needs {need_v} and more on the bus.",
            "The {dcdc} holds {bus_v}, {boost_x} the pack's voltage, and carries the battery's power both ways: out "
            "in the evening, in when the roof gives more than the home takes.",
            ("A step that steep costs efficiency, and it is paid twice on every stored kilowatt-hour.", _IS_BOOST),
            _DAB,
            _CLLC,
        ),
        "inverter": (
            "{kva} on the grid at {v_ll}, {hz}.",
            (
                "It sets how much the home draws from sun and battery at once, and how much it may send out: up to "
                "{export_kw}.",
                _GRID,
            ),
            (
                "With the grid gone it carries the {backup_kw} of backup loads alone, holding the voltage itself: "
                "the harder duty.",
                _GRID,
            ),
            ("No grid stands behind it, so it alone holds the voltage for every load.", _ISLAND),
        ),
        "loads": (
            "The home takes {home_kwh} a day, up to {load_kw} at once.",
            ("What the roof gives beyond that goes to the pack, then to the grid, up to {export_kw}.", _GRID),
            ("Through a cut, {backup_kw} of backup loads run for {outage_h} on what the pack holds.", _GRID),
            ("With no grid, what the sun does not give comes from the pack.", _ISLAND),
        ),
        "solar": (
            "{modules} modules of {module_w} in {strings}: {array_kw} at their best.",
            "Their own stage holds the array at the voltage it gives most at, and steps that up to the {bus_v} bus.",
            "The string's length is the risk: on the coldest morning its voltage must stay under what the stage "
            "stands, and on the hottest day above what it needs to track.",
        ),
        "bus": (
            ("Array, battery and inverter meet on one {bus_v} bus, above the {need_v} a {v_ll} grid needs.", _BOOST),
            (
                "Array and inverter meet on the pack's own voltage, about {pack_v}, which falls as it empties, and "
                "a {v_ll} grid needs {need_v}.",
                _NO_BOOST,
            ),
            *_BANK,
        ),
        "controller": (
            (
                "One controller runs three stages on one bus: the inverter at {inv_khz}, the battery's {dcdc} at "
                "{boost_khz} and the array's tracker.",
                _BOOST,
            ),
            (
                "One controller runs the inverter at {inv_khz} and the array's tracker on the pack's own voltage.",
                _NO_BOOST,
            ),
            (
                "It also watches the grid every cycle, to follow its voltage and to see within a cycle when it is gone.",
                _GRID,
            ),
            ("No grid sets the frequency, so its own clock makes the {hz} every load runs on.", _ISLAND),
            _ROOM,
        ),
        "control": (
            (
                "The inverter follows the grid: it sets the current it sends at {v_ll}, {hz}, and the grid holds the voltage.",
                _GRID,
            ),
            ("The inverter makes {v_ll} at {hz} by itself, a voltage loop round a current loop.", _ISLAND),
            (
                "With the grid gone it turns to holding the voltage itself for the {backup_kw} of backup loads, and "
                "that change is the hard moment.",
                _GRID,
            ),
            ("No grid stands behind it, so a load switched on is held by this loop alone.", _ISLAND),
            (
                "The {dcdc} holds the bus at {bus_v} between them, while the tracker keeps the array at the voltage "
                "it gives most at.",
                _BOOST,
            ),
            (
                "The bus is the pack's own {pack_v}, so the tracker alone keeps the array at the voltage it gives "
                "most at.",
                _NO_BOOST,
            ),
        ),
    },
    "string_inverter": {
        "pack": (
            "{cells} {chem} cells make about {pack_v} and hold {kwh}, against {home_kwh} a day for the site.",
            "It takes up to {i_in} from the array at noon and gives up to {i_out} in the evening.",
            "A pack small beside the array fills early, and the rest of the day's sun goes to the grid or is "
            "turned away.",
        ),
        "boost": (
            "It lifts the pack's {pack_v} to the {bus_v} bus the array and the inverter share.",
            "The battery's power crosses it both ways, in at noon and out in the evening, so its loss is paid twice "
            "on every stored kilowatt-hour.",
            ("It runs in {phases} phases to share the current and smooth what the cells see.", _IS_BOOST),
            _DAB,
            _CLLC,
        ),
        "inverter": (
            "{kva} on the grid at {v_ll}, {hz}: it must pass the array's {array_kw} at noon and the site's "
            "{load_kw} peak.",
            ("What it may send out is held to {export_kw}; sun beyond that is stored or turned away.", _GRID),
            ("With the grid gone it carries {backup_kw} of backup loads alone.", _GRID),
            ("No grid stands behind it, so it alone holds the voltage for every load.", _ISLAND),
        ),
        "loads": (
            "The site takes {home_kwh} a day, up to {load_kw} at once.",
            ("The array feeds it first, then the pack, then the grid, up to {export_kw} sent out.", _GRID),
            ("Through a cut, {backup_kw} of backup loads run for {outage_h} on what the pack holds.", _GRID),
            ("With no grid, what the sun does not give comes from the pack.", _ISLAND),
        ),
        "solar": (
            "{modules} modules of {module_w} in {strings}: {array_kw} at their best, the source the product is built around.",
            "Its tracking stage holds each string at the voltage it gives most at and steps it up to the {bus_v} bus.",
            "The string's length is the risk: on the coldest morning its voltage must stay under what the stage "
            "stands, and on the hottest day above what it needs to track.",
        ),
        "bus": (
            "The array's {array_kw} and the battery meet the inverter on one {bus_v} bus.",
            *_BANK,
        ),
        "controller": (
            (
                "One controller runs the array's tracker, the battery's stage at {boost_khz} and the inverter at "
                "{inv_khz}, all on the {bus_v} bus.",
                _BOOST,
            ),
            (
                "One controller runs the array's tracker and the inverter at {inv_khz}, on the pack's own {pack_v}.",
                _NO_BOOST,
            ),
            "The tracker is the slow loop and the inverter's current the fast one, each sampled in step with its own "
            "carrier.",
            "What makes it good is room in the period for all of them at noon, when every stage runs at once.",
        ),
        "control": (
            (
                "The inverter sends the array's power into the grid as a current at {v_ll}, {hz}, held to {export_kw} sent out.",
                _GRID,
            ),
            ("The inverter makes {v_ll} at {hz} by itself for the site's loads.", _ISLAND),
            (
                "The tracker moves each string to the voltage it gives most at, and the battery's stage takes or "
                "gives what keeps the bus at {bus_v}.",
                _BOOST,
            ),
            (
                "The tracker moves each string to the voltage it gives most at, and the pack itself takes or gives "
                "the difference, at about {pack_v}.",
                _NO_BOOST,
            ),
            (
                "When the grid is cut it must stop feeding it at once, then hold the voltage for the {backup_kw} of "
                "backup loads.",
                _GRID,
            ),
            ("With no grid, the bus loop alone balances sun, pack and load from one moment to the next.", _ISLAND),
        ),
    },
    "power_station": {
        "pack": (
            "{cells} {chem} cells make only {pack_v} and hold {kwh}: {run_h} at {load_kw}.",
            "At that voltage the {kva} outlet draws about {i_full} from the cells, against the {i_out} they give.",
            "Current, not energy, is what a larger outlet would run out of first.",
        ),
        "boost": (
            "{pack_v} must become {bus_v} for a {v_ll} outlet: a step of {boost_x}.",
            ("It runs in {phases} phases to share the cells' current.", _IS_BOOST),
            _DAB,
            _CLLC,
            "Its loss comes straight out of a small pack, so its efficiency is run time.",
        ),
        "inverter": (
            "{kva} at {v_ll}, {hz}: a household outlet's worth.",
            "No grid stands behind it, so it alone holds the voltage when a load switches on.",
            "Its limit is the surge: a tool or a compressor asks several times its rating to start.",
        ),
        "loads": (
            "{load_kw} at a power factor of {pf} is what the outlet is sized to run.",
            "There is no grid behind it: what the sun does not give comes from the pack.",
            "A load larger than this empties the pack sooner than its {run_h}, before it trips anything.",
        ),
        "solar": (
            "{modules} panels of {module_w} in series, {array_kw} at their best, on the station's solar input.",
            "Its stage holds the panels at the voltage they give most at, and steps that up to the {bus_v} bus.",
            "Against {kwh} in the pack, {array_kw} of panels decides how many hours of sun a refill takes.",
        ),
        "bus": (
            ("{bus_v} made from a {pack_v} pack: a small bus, which a load plugged in pulls down at once.", _BOOST),
            (
                "The outlet's stage sits on the pack's own {pack_v}, which a load plugged in pulls down at once.",
                _NO_BOOST,
            ),
            *_BANK,
        ),
        "controller": (
            (
                "A small controller times the {dcdc} at {boost_khz}, the inverter at {inv_khz} and the solar "
                "input's tracker.",
                _BOOST,
            ),
            ("A small controller times the inverter at {inv_khz} and the solar input's tracker.", _NO_BOOST),
            "The loops are few and the power small, so what counts is that protection answers first when a load is "
            "plugged in.",
            "A chip too slow to end a short circuit at the outlet within one carrier period is what would make it bad.",
        ),
        "control": (
            "The inverter makes {v_ll} at {hz} by itself, a voltage loop round a current loop, with no grid behind it.",
            (
                "The {dcdc} holds {bus_v} from only {pack_v}, so a load switched on pulls hard on the cells and the "
                "bus loop must answer before the voltage dips.",
                _BOOST,
            ),
            (
                "The bus is the pack's own {pack_v}, so a load switched on pulls straight on the cells and the "
                "voltage dips with them.",
                _NO_BOOST,
            ),
            "A tool or a compressor starting is the test: the surge is held by limiting the current, not by tripping.",
        ),
    },
}
