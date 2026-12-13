// The rows and doors of four of the design's blocks: the power budget, the power switch, the motor
// and the control. Each row says what is proposed, its state with why, and what it takes and
// gives in figures; each door is proposed with its reason, then the four ways (blocks.ts). The
// inputs inside are 7b's own (doorsetup.ts, path.ts): an entry re-solves the design and says what
// moved, with Undo.

import type { PathAnswer, PathStage } from "../api";
import { escape, sentence, watts } from "../format";
import { icon } from "../icons";
import { motorSet } from "../drive";
import { app, underTest } from "../store";
import { checkList, field } from "./html";
import { REQUIREMENTS } from "../steps";
import { short } from "./pathline";
import { controlSaid, inverterChart, movedNow } from "./path";
import { controlState, inverterState, motorState, stateOf } from "./doorsetup";
import type { PartState } from "./doorsetup";
import { busFields } from "./needssupply";
import { requirementsSaid } from "./requirements";
import { ACCEPTS, actsDoor, dropFor } from "./blockacts";
import { readTable } from "./blockimport";
import type { BlockId, BlockRow } from "./blocks";
import { drawnNow } from "../actions/path";
import { mainsSaid } from "./frontblock";
import { driveWhy, shaftW } from "./whyfigures";

const stageOf = (a: PathAnswer | null, id: string): PathStage | undefined => a?.stages.find((s) => s.id === id);

/** Why such products are usually built so, as the application's card says it: one line. What
 *  they are built with rides on the line's title, and the block's Modify shows it in full. */
function practiceWhy(name: string): { why: string; usual: string } | null {
  const { state, setup } = app;
  const row = setup.devices.find((d) => d.id === state.application)?.practice?.rows.find((r) => r.name === name);
  return row ? { why: `${sentence(row.why)}.`, usual: `Usual: ${sentence(row.what)}.` } : null;
}

/** The bus: its voltage, and the current the motion draws from it (or the design point's). On
 *  the mains the path's `drawn` is the mains' side, for its relay and its fuse (service/path.py):
 *  the link's own is the one the motion drew, else the design point's power over the link. */
function bus(a: PathAnswer | null): { v: number; a: number; peak: number | null } {
  const v = Number(app.state.conditions.v_dc);
  const mains = app.state.supply === "mains";
  const drawn = mains ? drawnNow() : a?.drawn;
  const lost = mains ? (a?.losses?.motor ?? 0) + (a?.losses?.inverter ?? 0) : 0;
  const amps = drawn?.i_rms || (v > 0 ? (shaftW() + lost) / v : 0);
  return { v, a: amps, peak: drawn?.i_peak || null };
}

/** Where the budget's power goes first: the front end on the mains, else the switch. */
const fedBy = (): BlockId => (app.state.supply === "mains" ? "front_end" : "budget");

const kHz = (): string => `${short(Number(app.state.conditions.f_khz))} kHz`;

export function budgetRow(a: PathAnswer | null): BlockRow {
  const b = bus(a);
  const c = app.state.conditions;
  const link = stageOf(a, "link");
  const st = link ? stateOf(link) : null;
  // Mean and peak said once when they round to the same figure.
  const peak = b.peak && short(b.peak) !== short(b.a) ? `, ${short(b.peak)} A peak` : "";
  return {
    said: `${watts(shaftW())} at the shaft · ${short(b.v)} V bus`,
    tone: st?.tone ?? "",
    why: st?.tone === "ok" ? "The bus and its DC link hold." : st?.why && `DC link: ${st.why}`,
    takes: [],
    gives: [
      app.state.supply === "mains"
        ? { to: "front_end", said: mainsSaid() }
        : { to: "switch", said: `${short(b.v)} V, ${short(b.a)} A${peak}` },
      { to: "motor", said: `${short(Number(c.torque))} N·m at ${short(Number(c.rpm))} rpm` },
      { to: "supply", said: `${short(b.v)} V` },
    ],
  };
}

export function budgetDoor(a: PathAnswer | null): string {
  const asked = requirementsSaid();
  const b = bus(a);
  const ours = {
    what: `${watts(shaftW())} at the shaft, on a ${short(b.v)} V bus`,
    why: `${asked ? `From ${asked}: it` : "It"} sets the switch's class and the bus.`,
    soWhat: driveWhy("budget", a),
  };
  const said = {
    modify: "Set the bus and its DC-link capacitance, with the power it carries and its checks.",
    import: ACCEPTS.budget.said,
  };
  const body = actsDoor("budget", ours, said, { keep: "", import: dropFor("budget") });
  return body + (a ? movedNow(a) : "");
}

/** The power the budget carries, read from the design as worked out: at the shaft, the peak the
 *  bus gives, and the switch's voltage class over the bus. Figures, not boxes: what it must do sets them. */
function carried(a: PathAnswer | null): string {
  const b = bus(a);
  const part = app.setup.devices.find((d) => d.id === underTest());
  const row = (name: string, value: string) => `<div><dt>${name}</dt><dd>${value}</dd></div>`;
  const peak = b.peak && b.v ? row("Peak from the bus", `${watts(b.v * b.peak)} · ${short(b.peak)} A`) : "";
  const margin =
    part && b.v
      ? row("Switch class over the bus", `${short(part.v_max)} V on ${short(b.v)} V · ${short(part.v_max / b.v)}×`)
      : "";
  return (
    `<dl class="budget-carried">${row("At the shaft", watts(shaftW()))}` +
    `${row("From the bus", `${short(b.a)} A`)}${peak}${margin}</dl>`
  );
}

/** The power budget's Modify: the power stage's own figures and nothing else. The
 *  bus and where it comes from, its DC-link capacitance proposed for it, the power it carries, and
 *  the link's checks under them. The load and its motion stay where they are asked: What it must do. */
export function budgetModify(a: PathAnswer | null): string {
  const { conditions, sink } = app.state;
  const link = stageOf(a, "link");
  // The figure proposed is the box's placeholder: empty, the box shows it; typed, the user's holds (D403).
  const uf = link?.capacitance ? short(link.capacitance * 1e6) : "";
  const cap = field(
    "sink.c_link_uf",
    "DC-link capacitance",
    sink.c_link_uf,
    "µF",
    "Proposed for the bus; type to change.",
    uf ? `placeholder="${uf}" ` : "",
  );
  const checks = link
    ? [...(link.blocks ?? []).flatMap((x) => x.checks), ...(link.bank?.checks ?? [])].map((x) => ({
        ...x,
        field: x.field ?? undefined,
      }))
    : [];
  const asked =
    `<p class="small quiet">The load and its motion: <button type="button" class="link" ` +
    `data-step="${REQUIREMENTS}">What it must do</button></p>`;
  return (
    `<section class="budget-modify" aria-labelledby="budget-bus-h"><h3 id="budget-bus-h">The bus</h3>` +
    `<div class="fields">${busFields(conditions)}${cap}</div>` +
    `<h3>The power it carries</h3>${carried(a)}${asked}` +
    (checks.length ? `<h3>Its checks</h3>${checkList(checks)}` : "") +
    `</section>`
  );
}

/** How many switches the bridge has, from the motor's kind, and how many share each. */
function switches(): number {
  const kind = app.state.kind;
  const n = kind === "dc" || kind === "dc_series" ? 4 : kind === "stepper" ? 8 : 6;
  return n * (Number(app.state.conditions.parallel) || 1);
}

/** A block's row state from its own judgement: its line held (blank) until it is judged. */
const rowState = (st: PartState | null): Pick<BlockRow, "tone" | "why" | "stateWord"> =>
  st ? { tone: st.tone, why: st.why, stateWord: st.word } : { tone: "" };

export function switchRow(a: PathAnswer | null): BlockRow {
  const part = app.setup.devices.find((d) => d.id === underTest());
  const b = bus(a);
  return {
    said: `${part?.name ?? "No part yet"} · ${kHz()}`,
    ...rowState(a ? inverterState() : null),
    takes: [{ from: fedBy(), said: `${short(b.v)} V, ${short(b.a)} A` }],
    gives: [
      { to: "motor", said: kHz() },
      { to: "supply", said: `${switches()} gates to drive` },
      { to: "control", said: kHz() },
    ],
    own: !!part && !part.example,
  };
}

export function switchDoor(a: PathAnswer | null): string {
  const usual = practiceWhy("Switch");
  const part = app.setup.devices.find((d) => d.id === underTest())?.name ?? "the part ranked first";
  const said = {
    modify: "Its part, its figures and its switching frequency.",
    import: ACCEPTS.switch.said,
  };
  // The trade-off is the door's own detail: one line says the frequency, the chart under it.
  const trade = a ? inverterChart(a) : "";
  const chart = trade
    ? `<details class="more block-khz" data-fold="switch-khz"><summary>Switching frequency: ${kHz()}, ` +
      `against loss and room</summary>${trade}</details>`
    : "";
  const why = usual?.why ?? "Proposed for the budget: its voltage class and its current.";
  const ours = { what: `${part} at ${kHz()}`, why, usual: usual?.usual, soWhat: driveWhy("switch", a) };
  const body = actsDoor("switch", ours, said, { keep: chart, import: dropFor("switch") });
  return body + (a ? movedNow(a) : "");
}

/** The hardest point the motor holds, in a few words. */
const point = (): string => {
  const c = app.state.conditions;
  return `${short(Number(c.rpm))} rpm, ${short(Number(c.torque))} N·m`;
};

export function motorRow(a: PathAnswer | null = null): BlockRow {
  const { state, setup } = app;
  const pairs = Number(state.motors[state.kind]?.pole_pairs) || 0;
  return {
    said: `${setup.motors[state.kind]?.label ?? state.kind} · ${point()}`,
    ...rowState(a ? motorState() : null),
    takes: [
      { from: "budget", said: watts(shaftW()) },
      { from: "switch", said: kHz() },
    ],
    gives: pairs ? [{ to: "control", said: `${pairs} pole pairs` }] : [],
    own: motorSet(state),
  };
}

export function motorDoor(a: PathAnswer | null): string {
  const usual = practiceWhy("Motor");
  const { state, setup } = app;
  const said = {
    modify: "Compare the kinds of motor, then set its figures, with the checks under them.",
    import: ACCEPTS.motor.said,
  };
  const what = `${setup.motors[state.kind]?.label ?? state.kind}, sized for ${point()}`;
  const why = usual?.why ?? "Proposed for the load, sized to the part.";
  const ours = { what, why, usual: usual?.usual, soWhat: driveWhy("motor", a) };
  const body = { keep: "", import: dropFor("motor", readTable("motor")) };
  return actsDoor("motor", ours, said, body) + (a ? movedNow(a) : "");
}

export function controlRow(judged = true): BlockRow {
  // Proposed for the motor's kind, a decision: judged once the design is worked out, its line held before.
  return {
    said: controlSaid(),
    ...rowState(controlState(judged)),
    takes: [
      { from: "controller", said: "its timers and ADC" },
      { from: "switch", said: kHz() },
    ],
    gives: [],
  };
}

/** The lab's press: the control is set up, compared and exported there. */
const lab = (words: string): string =>
  `<p class="door-more"><button type="button" class="link" data-control-rail>${escape(words)}` +
  `${icon("arrow-right")}</button></p>`;

export function controlDoor(a: PathAnswer | null): string {
  const usual = practiceWhy("Control");
  const why = usual?.why ?? "Proposed for the load this product carries.";
  const said = {
    modify: "Compare schemes in the control lab, then tune its gains and limits against the plant.",
    import: ACCEPTS.control.said,
  };
  const ours = { what: controlSaid(), why, usual: usual?.usual, soWhat: driveWhy("control", a) };
  // Modify opens the lab itself: no second way to it in the door (D402).
  return actsDoor("control", ours, said, { keep: "", import: lab("Bring your C to the lab") });
}
