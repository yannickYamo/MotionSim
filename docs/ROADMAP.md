# Roadmap

## What works today

- A MOSFET, SiC or GaN transistor typed in from six datasheet figures, or an IGBT and its diode from the figures printed hot, becomes a device model, on the page or from the command line, with no key.
- A datasheet PDF becomes a device model: IGBT, silicon MOSFET, SiC MOSFET or GaN, discrete or module, with or without built-in drivers. Your own double-pulse measurements can replace its switching energy.
- Seven kinds of motor, each from its catalogue figures, braking included where the machine can brake.
- A load and its motion, or a mission profile from a file, with junction and heatsink temperature followed through time, the way the drive starts the motor, and braking energy turned into a DC-link voltage.
- Cooling as a heatsink at a known temperature, a heatsink in air, or no heatsink: parts standing free, or soldered to one board and warming each other.
- Losses, junction temperatures, plain-language checks, a speed-torque map, a rough indicator of life under thermal cycling, and starting values for gate resistors, dead time, modulation and heatsink.
- What to build around the device: heatsink, link capacitor and its ripple current, gate drive, protection. And the question turned round: what a device can drive, and how much heavier the load could be.
- Up to five devices, loads or motors side by side, or one setting at two to five values, with each one's margin, every loss and temperature of its hottest switch position, and the test conditions its switching loss rests on; a setup saved to a file; a report.
- All of it from a local page and from the command line, where one file runs every step and a guide tells a coding agent how to drive it. The result as a report in Markdown or as a PDF.
- The local page started with one command, `docker compose up` or `motionsim serve`, with the datasheet reader's key set under Settings and a small store on the machine for what is kept.
- The control lab, on the local page and from `motionsim control`: the control loop of a permanent-magnet motor simulated in time, from 18 schemes of swappable blocks tuned for the design, through seven tests, a window of the design's own motion among them, with each run's loss, ripple and junction temperature from the tool's own loss and thermal model; each loop's Bode plot, margins and poles beside it; and 23 explorations ready to sweep. A run holds the device's pulsed rating to the overshoot its own loop made, and sets a sensorless scheme's speeds beside its observer's floor, with an open-loop hand-back to take a reversal through standstill.
- A drive judged from its battery: the cells, capacity and BMS limits, the motion's peak at 10 % charge with the motor followed on the voltage it sags to, braking into a full or freezing pack, and the time one charge runs the motion.
- A battery power unit, from `motionsim unit` (it joins the page's own steps next): the pack, a two-way boost holding the bus, an inverter making its own three-phase AC through its filter, a 12 V supply and the chargers (a totem-pole PFC and a dual active bridge each, sharing one AC point, and a DC fast inlet), worked out together into one answer: the power it holds, for how long, how long it takes to charge and what it meets first. Seven places the stages meet are judged: power coming back, a motor started across the line, the voltage the bus makes, heat over time (10 s to an hour), an unbalanced load, charging (running while plugged in among it), and the 12 V battery. The boost's and the inverter's controllers run through time and leave as C, replayed against their simulation.
- A drive fed from the mains: its front end (a rectifier, a boost, an interleaved boost or a totem-pole stage on one phase; a six-pulse rectifier, a Vienna rectifier or an active front end on three), one recommended for the design with its reason and any other a press away, with its loss, inductor, capacitor current, power factor and harmonics against the limit. In the control lab its control runs on the same DC link as the motor's, tied by the power the motor is about to draw, and both leave as C, each replayed against its simulation.
- A board's own design file (KiCad or IPC-2581) read on the local page for the switching loop's inductances, resistance and decoupling capacitance, each with the range it is believed in.

## Next

MotionSim is becoming the whole design layer for power hardware: the drive decided, proved in a digital twin, its firmware written and its bench tests predicted, and all of it handed to the tools that draw the board and run the lab. The steps are ordered by what each needs first.

### The design you hand over

1. **The Drive Pack.** One file holds the whole drive: a datasheet of the drive itself at your duty (power, efficiency, losses, hottest junction, margin, run time, each as minimum, typical and maximum across the part's spread, the cooling, the supply's state and the motor's tolerance), the power stage decided (switch, gate drive, dead time, link capacitor, sensing, protection), the control decided (scheme, gains, margins, start-up, faults), the firmware, the bench plan and what every figure rests on. One press from the result, one command, one agent call; any reviewer re-runs it and gets the same figures.
2. **What the board must be.** The figures a board's designer, or a board-design agent, cannot work out alone: the largest power-loop inductance the switching edge allows, the gate loop and its resistors, decoupling and bulk capacitance with each capacitor's ripple, copper or heatsink for the junction target, trace widths, creepage and clearance for the link voltage, the shunt and its amplifier, and the microcontroller's timers and pins. Given as a requirements file, a KiCad sheet of the power stage with its values, KiCad design rules, and a module for board-as-code languages.
3. **The board, checked.** The layout that comes back, from any tool, is judged against those requirements, and the drive is judged again on the board's own parasitics. ODB++ joins KiCad and IPC-2581.
4. **Bring what you already have.** Semiconductor makers' PLECS thermal description files read as device models beside the datasheet route, and written from a datasheet-built model; the chip-to-chip coupling matrix read where a module's file gives it. The drive exported as an FMU (FMI 3.0) for Simulink, PLECS and any FMI host.

### The board works the first time it is powered

5. **The firmware project.** Not only the control law: the whole first firmware for your microcontroller, with the PWM timer and its dead time, the ADC triggered where the scheme samples, the trip levels from the design, a state machine with the safe state for each fault, and bring-up modes that match the bench plan one to one. Templates for the most used chips need no language model.
6. **The firmware against the twin.** The compiled firmware, not the engine's law, run against the simulated inverter, motor, load and battery through a model of the timer, ADC and PWM, with faults injected (an open switch, a frozen encoder, an overcurrent, the pack's cut-off, braking into a full pack), and each reaction judged.
7. **Your own controller in the loop.** Your own control code compiled and run against the same twin, judged beside the scheme MotionSim tuned.
8. **On a development board.** The firmware on the real chip, exchanging each carrier period with the twin on your machine, with its interrupt load and jitter measured; then a live link to the running board, its variables and gains beside the twin's.
9. **Fixed point.** The control exported in fixed point for chips without floating point, replayed at the word lengths chosen.

### The lab confirms in a day

10. **Every test with its predicted answer.** Each test in the bench plan carries the waveforms it should show and the band they should fall in (turn-off overshoot and ringing, the current loop's step, start-up, heating), with scalar checks beside them, written in an open format any scope tool or test-data platform reads.
11. **Measured beside predicted.** Your captures imported, aligned and judged test by test: inside the band, outside it, and why. Each test outside its band names the figure it implies (the loop's inductance, the gate's internal resistance, the switching energies, the board's path to the air, the motor's resistance and flux), and the design is judged again on it.
12. **Test-data platforms.** The plan and its bands sent to the platform the team already records tests in, and the measurements brought back from it, with a watched folder for teams with none.
13. **Every design starts calibrated.** What each bench day measured is kept with the board and the part, so the next design on them starts from it, with the decisions behind each design kept beside it.

### The model, further

14. **Accuracy, shown.** Four published reference designs are compared today ([VALIDATION.md](VALIDATION.md), Level D): two measured stage losses, and the measured case temperature of three boards in still air, a six-step 54 V stage and two GaN motor boards. Their largest error is the path from a board to the air, taken from a datasheet's junction-to-air figure: up to two to four times the measured rise, always on the hot side. Next: that path worked out from a board's layers and copper; a published board measured on a heatsink of known resistance; the switching estimate from charge against a double-pulse measurement. The vendors' own calculators at the same points are not done: none publishes its result where it can be cited.
15. **The control lab, held to a measured drive.** A held design point already ends on the settled result ([VALIDATION.md](VALIDATION.md)). Next: a run compared with a measured drive's phase currents, where a public record of one, with the motor's figures and the drive's settings, can be found and cited.
16. **Paralleled devices.** Switches in parallel sharing current by their on-resistance and temperature spread, with the heat rebalancing between them.
17. **Three-level inverters.** Neutral-point clamped and T-type stages, with each position's losses, the neutral point's balance and their modulation, in the engine, the control lab and the C.
18. **Liquid cooling.** A cold plate with its coolant, flow and inlet temperature, and the coolant warming along the plate.
19. **Motors from their flux maps.** A motor's flux linkage against its currents and angle, as finite-element tools give it, used by the engine, the control lab (least current, field weakening, least voltage) and the C.
20. **The control lab for other motors.** Induction first (rotor-flux field-oriented control), then block-commutated brushless. Then six-step and overmodulation, and a position loop.
21. **The switched model in frequency.** The loop's frequency response measured on the switched simulation by injection, beside the linearised Bode plot.
22. **Maker SPICE models in the switching event.** A manufacturer's device model in place of the one built from charges, where one is given.
23. **The model, further.** Copper layers and spacing on a board, for cooling. A braking resistor, iron loss that follows the flux, saturation curves instead of one figure.
24. **The board reader, held to more.** A figure from a board set beside a field solver's and a measured ringing frequency; copper of other nets; coupling between legs.
25. **The reader and typing in, further.** Switching energy typed in where the datasheet tabulates it; quantities spread over several figures, curves drawn against gate voltage, and the figures of scanned datasheets.
26. **The page, further.** The datasheet's own page shown beside what was read from it; the printed report laid out by the tool; the Markdown report carrying what is compared on screen; a setting drawn as a curve against its values.
27. **Speed, shown.** The same drive solved in MotionSim and in a general circuit simulator, and the time each took, published.

### The whole power path

28. **The mains front end, further.** The link's voltage fed back into the motor's run (today the motor is run on a steady link and the link on what it drew); a mains as flags on the command line (a design file carries one today); the inductor's core loss; start-up from an uncharged link; a braking chopper.
29. **DC to DC, further.** The phase-shifted full bridge and the LLC beside the dual active bridge; the dual active bridge run with more than one phase shift, which widens its range of soft turn-ons.
30. **Magnetics.** Inductors and transformers proposed and judged: core, turns, gap, saturation, core and copper loss with temperature.
31. **An inverter making its own AC, further.** Split-phase outputs; the output's distortion; loads between a phase and a neutral, with the fourth leg or transformer that makes the neutral.
32. **The system on a bus, further.** Each stage's input and output impedance and the margin where they meet; a generator alongside, feeding the output; the pack's own temperature followed through a day; units other than a battery power unit placed from their application.
33. **The twin on a real-time box.** The inverter, motor and load exported as an FMU and as C for the real-time simulators teams already own.

Each stage of the power path arrives with everything above: its own pack, board requirements, firmware, twin test and bench plan.

### For agents

Every step above is a tool on the MCP server as it lands, with the pack's and the requirements' formats published as resources, and a remote mode with a token per client so another agent, such as a board-design agent, can call MotionSim as its power-stage check.

## Not planned

- Drawing schematics or routing boards. MotionSim gives the requirements and checks the board that comes back.
- A free-form circuit editor. Topologies are the application's; one of your own is plain data sent to the engine.
- A built-in device database. You bring the datasheets.
- A free-form editor for control diagrams. The control lab's schemes are fixed wirings whose blocks can be swapped and set; a scheme of your own is plain data sent to the engine.
- Real-time hardware of our own. The twin exports to the real-time simulators teams already have.
- A store for test data. Measurements stay in the team's own platform or folder.
- The control lab and the board reader on the hosted page. All calculation of both is done by the engine on your own machine.
- A database server. What is kept is one SQLite file in your own folder.
- Reading STEP for parasitics: it holds shapes and no nets.

[LIMITS.md](LIMITS.md) lists what the present version leaves out.
