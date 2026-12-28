# MotionSim

**MotionSim is an open-source simulator for motor drives and power converters.** You can compare components, estimate losses and temperatures under load, and test control algorithms before building hardware.

[![ci](https://github.com/yannickYamo/MotionSim/actions/workflows/ci.yml/badge.svg)](https://github.com/yannickYamo/MotionSim/actions/workflows/ci.yml)

MotionSim is for engineers who design motor drives, from robot joints and drones to appliances and electric cars, and who need to choose the power transistor, the motor and the control before building hardware. It is the open-source tool to design the whole drive in one model, from what the switch loses and how hot it runs to the control code for the microcontroller. Unlike a manufacturer's calculator, it compares parts from every manufacturer on your own application, and unlike a circuit simulator, it builds each model from the datasheet and shows where every figure comes from.

[Try it in your browser](https://yannickyamo.github.io/MotionSim/). It runs entirely in the page, with no install and no account.

![The design for an electric car: the car drawn cut away to its battery pack, inverter and drive unit, the power switch opened on its board with what goes in and what comes out, and each block of the design in a row beside it](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/page.png)

## Everything in one place

A drive is usually designed in pieces: a loss calculator from each semiconductor manufacturer, a circuit simulator for the stage, a control toolbox for the loop, and a spreadsheet to hold them together. Each tool makes its own assumptions, and the spreadsheet has to keep them consistent by hand.

MotionSim is one tool and one simulation, from the circuit to the code:

- **Start from the application.** Choose what you are building and see what its drives are built with, and why.
- **Choose the part.** Take the switch we propose, or bring any manufacturer's transistor, modelled from its own datasheet and compared on your duty.
- **Match the motor and the supply.** Proposed for the application and sized to the part: seven kinds of motor, a battery, a DC supply or the mains with its front end.
- **Run the real load.** The application's own duty, from start-up until the heatsink is warm.
- **Find the best control.** The scheme the application calls for, out of twenty-four, tuned for your motor, simulated switch by switch and compared on what it costs the power stage.
- **Take it to the bench.** A lab plan with every verdict: the tests that matter, in bring-up order.
- **Export the code.** The control law as C, checked against the simulation, for your microcontroller.

Change one figure and every result is worked out again from the same model.

## The infrastructure

One engine carries a design from the datasheet to the microcontroller, each layer feeding the next.

| Layer | What it does |
|---|---|
| **Device models** | Built from the part's own datasheet, each value with its page. IGBT, silicon, SiC and GaN, from any manufacturer, on the same terms. |
| **Loss and thermal engine** | Conduction, switching and junction temperature, solved together, through the application's real duty from start-up until the heatsink is warm. |
| **Front end** | The stage between the mains and the DC link, chosen for the design and counted in its losses. |
| **Control lab** | Twenty-four control schemes, tuned for your motor and simulated switch by switch. |
| **Export** | The control law as C, proved against the simulation, for the microcontroller you pick. |

It runs in the browser, on your own machine for your own datasheets, from a terminal, or driven by a coding agent.

![How MotionSim is put together: what you bring goes through a reader and checks into a device model; the engine takes that with your motor and load and gives the results](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/architecture.svg)

## The journey

You start by choosing what you are building. A drive: a robot joint, a drone, a power tool, a washing machine, a vacuum cleaner, an air conditioner or an electric car. Or a power unit: a battery power unit, a home battery, a solar inverter or a portable power station. Each opens on a drawing of the product itself, cut away to the motor and the board that drives it.

![Six of the applications as MotionSim draws them: a robot joint cut away on its motor and board, a drone, a washing machine, a power tool, a battery power unit with its racks and charger posts, and a portable power station with its folding solar panel](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/applications.png)

MotionSim then proposes the whole design and walks it with you in four steps, with the product drawn beside them.

1. **Application.** What you are building and what such products are built with: the supply, the switch, the motor and the control, each with its reason.
2. **What it must do.** The duty in the application's own terms: the mass and top speed of a car, the torque and speed of a joint.
3. **The design.** One row for each block: power budget, power switch, motor, supply, controller and control. Open a block and its part lights in the drawing, with what goes into it and what comes out. Take what is proposed, modify it, or import your own part from its datasheet.
4. **The answer.** Passes, ruled out, or undecided on this data, with the load margin, what limits the design and what to change.

![The answer for the electric car: the part passes, it would carry 2.14 times this load with the motor's current limit coming first, and under it the control lab, the bench rehearsal and the Design Pack](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/answer.png)

From the answer, open the control lab on the scheme chosen for the application, close the loop and take the code. The bench rehearsal runs your first bench day in simulation and says what would fail there, before you build. The Design Pack is everything to build and test the design, in one zip: the datasheet, the parts with their reasons, the magnetics, the board's requirements, the bench plan and the control code.

### One design, start to finish

*A 1200 V SiC module, an eight-pole interior-magnet motor, an 800 V battery: can it drive an electric car, and what is the best way to control it?* The part is made up; every figure and graph below is the tool's own.

**1. The verdict.** The design passes. At 4,500 rpm and 156 N·m, the six switches dissipate 325 W, including 200 W in switching losses. The hottest junction is 80 °C, at standstill, and the part would carry 2.14 times this load.

**2. The drive cycle.** The route runs through town, along a main road, up a hill and back through town. The Motion tab plots junction temperature, which peaks at 74 °C, and marks the largest temperature swing. Regenerative braking returns 3.74 MJ to the battery. Select the graph to open it full screen.

![The junction temperature full screen: sixteen minutes of town, main road, a hill and town again, the start and the worst swing marked](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/motion.png)

**3. One switching edge.** Press a spike on the loss chart and both edges open under it as an oscilloscope would show them. At turn-off 120 A is cut off, the voltage overshoots to 889 V on an 800 V link, then rings out. The turn-on sits above it, with di/dt, dv/dt and the energy of each.

![A turn-off through time, full screen: the drain current falling from 120 A as the drain-source voltage rises, overshoots to 889 V and rings, against the 1200 V rating](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/event.png)

**4. The control.** The control lab opens on torque control with least current and field weakening, tuned for this design, and runs it switch by switch. It passes with 62.9° of phase margin, and points at the switching loss: a discontinuous modulation would take away a third of the commutations.

![The control lab: the scheme as a block diagram from the command to the motor, the verdict of the run with its loss, phase margin, distortion and junction temperature, and the three phase currents](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/control.png)

**5. A better scheme.** The Compare schemes tab sets the alternatives side by side on the same test. Pick the traction scheme with the clamp placed for least switching loss and run again: 221 W in place of 325 W, the switching loss close to halved at 103 W and the junction 3.4 K cooler, with the torque ripple going from 3.36 N·m to 5.99 N·m.

**6. The loop, in frequency.** The Laplace lens gives the same loop its Bode plot, margins, step and poles: 62.9° of phase margin, 10.1 dB of gain margin, a 2.25 kHz bandwidth.

![The Laplace lens on the current loop: a 2.25 kHz bandwidth, 62.9° of phase margin, 10.1 dB of gain margin and a 1.00 kHz crossover, the Bode plot with its margins marked, and the step it predicts](https://raw.githubusercontent.com/yannickYamo/MotionSim/main/docs/images/laplace.png)

**7. The code.** Export the scheme as C, with a test that replays the run on your own machine and checks it against the simulation.

## Outcomes

- **A drive that starts right.** The supply, switch, motor and control your application calls for, proposed before you choose a part.
- **A part chosen on your own duty.** Up to five parts, from any manufacturers, side by side.
- **Traceable figures.** Every figure opens on its equation and its datasheet page. Where the datasheet cannot settle it, you are told what to measure.
- **Less time in the lab.** A lab plan with every verdict: what to measure first and why, at which points, with what instrument, and when to stop.
- **Thermal trouble found before the prototype.** The hottest moment of the real duty, and the life that cycling leaves.
- **The whole drive.** The front end, the tuned control and the C that runs it, from the same design.

## Built for AI agents

MotionSim runs an MCP server beside the page. Connect Claude Code, or any MCP client, and your agent works on the same design you see:

```
claude mcp add --transport http motionsim http://localhost:4310/mcp --header "Authorization: Bearer <code>"
```

- **Reads the design.** The design, the results, the scheme's blocks and gains, the loop margins and the traces of the last run.
- **Changes it.** Chooses a part, changes a figure, switches the scheme, retunes a gain, runs a test or a sweep, exports the report and the C.
- **Shows every change.** Each change appears on your page as it happens, with **Undo**, and is listed in the agent's activity.

Ask it to review the design, to tune the current loop for more phase margin, or to find the lowest-loss scheme. The server runs on your machine only. With no page at all, `motionsim agent` prints the guide for driving MotionSim from a terminal. See [docs/MCP.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/MCP.md).

## Your own parts

The live page takes the few figures you type from a datasheet. To have the PDF read for you, and to open the control lab, run MotionSim on your own machine:

```
uvx --from git+https://github.com/yannickYamo/MotionSim motionsim serve
```

The datasheet is read by a language model you choose, with your own key, or by one you host. Your files are sent only to that model.

From a terminal, with no datasheet and no key:

```
motionsim simulate example --vdc 400 --irms 10 --m 0.9 --pf 0.85 --fsw 8000 --tsink 60
```

```
made-up 600 V IGBT (Si IGBT)
  switch   conduction    4.606 W
           turn-on       1.192 W
           turn-off      0.952 W
  diode    conduction    1.078 W
           recovery      0.385 W
  power-stage loss       49.27 W
  efficiency             98.50 %
  Tj switch  average      82.8 °C   peak   87.6 °C
  Tj diode   average      78.3 °C   peak   80.6 °C
  T case                  64.9 °C
  margin to Tj max        41.2 °C
  hottest junction        78.3 to 108.8 °C across the thermal assumptions
    - heating between chips computed for a generic module, construction not given: 0.21 K/W (0.00 to 0.68) from each other chip
  data support        interpolated
```

[docs/GUIDE.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/GUIDE.md) has Docker, pip, every command, and how a coding agent drives it.

## How it compares

| | Manufacturers' web tools | Circuit simulators | MotionSim |
|---|---|---|---|
| Parts | One manufacturer's | Any, if you build the model | Any manufacturer's, from its datasheet |
| What you give | An operating point | A circuit | An application, or your own part, motor and load |
| Where the model comes from | Not shown | Entered by hand | Each value with its datasheet page |
| Assumptions and gaps | Not shown | Not shown | Listed in each result |
| Comparing parts | Within one manufacturer | Model by model | Any manufacturers, side by side |
| Accuracy | Calibrated on the manufacturer's own measurements | As good as your model | See below |

## How far to trust it

MotionSim is early and exploratory. The manufacturers' tools and the circuit simulators are ahead on accuracy. Against one manufacturer's simulator on one part, total loss came out 5 to 13% high. Against four published reference designs, loss came out low (10 to 31% on one board) and a board with no heatsink ran up to about twice as warm as measured. Losses use the datasheet's typical values, so a part at the edge of its spread runs hotter than shown.

[docs/VALIDATION.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/VALIDATION.md) has every check, including the ones that fail. [docs/LIMITS.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/LIMITS.md) says what it does not do.

## More

- [docs/GUIDE.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/GUIDE.md): every step, every result, install, the command line and coding agents.
- [docs/CASE_STUDY.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/CASE_STUDY.md): four real datasheets from four manufacturers, from PDF to verdict.
- [docs/DESIGN_DECISIONS.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/DESIGN_DECISIONS.md): the problems it starts from and the trade-offs taken.
- [docs/CONTROL.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/CONTROL.md), [docs/EXPORT_C.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/EXPORT_C.md), [docs/MCP.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/MCP.md), [docs/BOARD.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/BOARD.md), [docs/THERMAL_MODEL.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/THERMAL_MODEL.md): the control lab, the C export, coding agents, board files and the thermal model.
- [docs/ROADMAP.md](https://github.com/yannickYamo/MotionSim/blob/main/docs/ROADMAP.md), [CHANGELOG.md](https://github.com/yannickYamo/MotionSim/blob/main/CHANGELOG.md), [CONTRIBUTING.md](https://github.com/yannickYamo/MotionSim/blob/main/CONTRIBUTING.md), [SECURITY.md](https://github.com/yannickYamo/MotionSim/blob/main/SECURITY.md), [THIRD_PARTY.md](https://github.com/yannickYamo/MotionSim/blob/main/THIRD_PARTY.md), [CITATION.cff](https://github.com/yannickYamo/MotionSim/blob/main/CITATION.cff).

Device data comes only from datasheets you supply. Datasheets are their manufacturers' property: none is distributed here, and no manufacturer's internal data or models are used.

## Author

MotionSim is designed and maintained by Yannick Maurice.

## Disclaimer

MotionSim is an exploratory engineering aid. Its results are estimates built from datasheet values, stated assumptions and simplified models, and they can be wrong.

Do not rely on it alone to design, size or approve hardware. Power electronics can start fires, destroy equipment and injure or kill. Check every result against the manufacturer's data, verify by measurement on real hardware, and follow the safety standards that apply to your product. The authors and contributors accept no responsibility for any design error, damage, injury or loss arising from use of this software. See [DISCLAIMER.md](https://github.com/yannickYamo/MotionSim/blob/main/DISCLAIMER.md).

## Licence

Apache-2.0, which provides the software as is, without warranty and without liability.
