// The Controller block of the design: closed, one row (the controller in use, the state of its
// control step with why, what it takes and gives); open, the door: the made-up controller proposed
// with its reason as ours, then Modify (the library ranked, then own figures) and Import (a datasheet). The step's
// CPU load is measured on the made-up controller and an estimate on any other, said as one.

import "./controller.css";
import { MADE_UP, MADE_UP_FAST, OWN, type ControllerChoice } from "../controllerstate";
import { escape, sentence } from "../format";
import { app } from "../store";
import { controllerAnswer, type Answer, type Family, type Own } from "./controllerask";
import { anotherBody, bringBody, ownBody, stepState, type Way } from "./controllerways";
import { pick, wireController } from "./controllerpress";
import { ACCEPTS, actsDoor, type Ours } from "./blockacts";
import { unitWhy } from "../unit/why";
import { driveWhy, withOwn } from "./whyfigures";

// The shared row of the design view (blocks.ts, the journey's): the same shape, until it is merged.
export type BlockId = "budget" | "switch" | "motor" | "supply" | "controller" | "control";
export interface BlockRow {
  said: string;
  tone?: "ok" | "caution" | "fail" | "undecided" | "";
  why?: string;
  takes: { from: BlockId; said: string }[];
  gives: { to: BlockId; said: string }[];
  own?: boolean;
  /** Whose it is, said beside its name, where the design's own word for it does not stand. */
  word?: string;
}

/** The way the controller in use was chosen, as the door's choice shows it. */
export function wayOf(c: ControllerChoice | undefined): Way {
  if (!c || c.family === MADE_UP) return "keep";
  if (c.family !== OWN) return "another";
  return c.own?.file ? "bring" : "own";
}

const khz = (hz: number) => `${Number((hz / 1000).toPrecision(3))} kHz`;
const mhz = (c: Family | Own) => `${c.clock_mhz} MHz`;

/** The controller in use, in a few words. */
function saidOf(answer: Answer | null): string {
  const c = app.state.controller;
  if (!answer) {
    if (!c || c.family === MADE_UP) return "Made-up controller, 170 MHz Cortex-M4F";
    return c.family === OWN ? (c.own?.name ?? "Your controller") : c.family;
  }
  const chosen = answer.chosen;
  if (chosen.id === MADE_UP) return "Made-up controller, 170 MHz Cortex-M4F";
  if (chosen.id === MADE_UP_FAST) return "Made-up controller, 600 MHz Cortex-M7 class";
  return `${chosen.name}, ${mhz(chosen)} ${chosen.core.split(/,| with| \(/)[0]}`;
}

/** The faster class's row: why it is proposed, and its estimate, said as one. */
const fastWhy = (answer: Answer, said: string): string =>
  `${sentence(answer.proposed.why ?? "")}; on this one, ${said}, check on the chip`;

/** The closed row: the controller in use, its step's state with why, what it takes and gives. */
export function controllerRow(): BlockRow {
  const { answer } = controllerAnswer();
  const step = answer?.chosen.step ?? null;
  const s = stepState(step);
  const scheme = answer?.scheme;
  const own = !!app.state.controller && app.state.controller.family !== MADE_UP;
  return {
    said: saidOf(answer),
    tone: s.tone,
    why: !step
      ? ""
      : answer?.chosen.id === MADE_UP_FAST
        ? fastWhy(answer, step.said)
        : // Measured says so once: the load's own words carry it ("measured, 19.4 % of its period").
          `${s.word.replace(", measured", "")}: CPU load ${step.said}`,
    takes: [
      ...(scheme ? [{ from: "switch" as const, said: khz(scheme.f_sw) }] : []),
      { from: "supply", said: "3.3 V" },
    ],
    gives: scheme ? [{ to: "control", said: `${khz(scheme.f_control)} control rate` }] : [],
    own,
    // Ours is a proposal, said in the place a changed block says whose it is: another can be chosen.
    word: own ? undefined : "proposed",
  };
}

/** A controller's few figures, as the door states them. */
function spec(c: Family | Own, pwmBits: number | null | undefined): string {
  const bits = pwmBits ? `${pwmBits.toFixed(1)} bits at the switching frequency` : "";
  const rows: [string, string][] =
    "pwm" in c
      ? [
          ["Core", `${c.core}, ${c.clock_mhz} MHz`],
          ["PWM", [bits, c.pwm].filter(Boolean).join("; ")],
          ["Converters", `${c.adc}; ${c.adc_sync}`],
        ]
      : [
          ["Core", `${c.core}, ${c.clock_mhz} MHz, ${c.fpu === "none" ? "no FPU" : `${c.fpu}-precision FPU`}`],
          ["PWM", bits || `${c.pwm_ns} ns steps`],
        ];
  const step = c.step;
  if (step) rows.push(["CPU load", `${stepState(step).word}: ${step.said}`]);
  rows.push(["C export", c.target.said]);
  const items = rows.map(([k, v]) => `<dt>${escape(k)}</dt><dd>${escape(v)}</dd>`);
  // Folded under the door's two lines: the figures stay one press away.
  return (
    `<details class="more controller-figures" data-fold="controller-figures"><summary>Its figures</summary>` +
    `<dl class="controller-spec">${items.join("")}</dl></details>`
  );
}

/** What ours is, and why: the door's two lines (its core is in its figures). */
function oursOf(answer: Answer | null, refused: string): Ours {
  if (!answer) return { what: "The controller for this design", why: refused || "Working out the controller…" };
  const p = answer.proposed;
  const why = `${sentence(p.why ?? "Fits this design with margin")}.`;
  // The faster class is proposed for a reason of this design's: said after the application's.
  const own = p.id === MADE_UP_FAST ? why : "";
  // A power product's controller says its own "so what", from the unit's file.
  const { unit } = app.state;
  const soWhat = unit ? unitWhy(unit, "controller") : driveWhy("controller", null);
  return { what: `${p.name}, ${p.clock_mhz} MHz`, why, soWhat: withOwn(soWhat, own) };
}

/** Under ours: the controller in use and its figures (the made-up one proposed, or the one chosen). */
function lead(answer: Answer | null, refused: string): string {
  if (!answer)
    return refused
      ? `<p class="small door-said" role="status">${escape(refused)}</p>`
      : `<p class="small door-said" role="status">Working out the controller for this design…</p>`;
  const p = answer.proposed;
  const chosen = answer.chosen;
  if (chosen.id === MADE_UP || chosen.id === MADE_UP_FAST) return spec(p, p.pwm_bits);
  const pwm = "pwm_bits" in chosen ? chosen.pwm_bits : null;
  const means = "implication" in chosen ? `${sentence(chosen.implication)}.` : "";
  return `<p class="small door-said">In use: <b>${escape(chosen.name)}</b>. ${escape(means)}</p>${spec(chosen, pwm)}`;
}

/** What moved with the last choice, with Undo, while the choice still stands. */
function moved(): string {
  const m = pick.moved;
  if (!m || JSON.stringify(app.state.controller ?? null) !== m.now) return "";
  const back = `<button type="button" class="link" data-controller-undo>Undo</button>`;
  return `<p class="small door-said" role="status">${escape(m.what)} ${back}</p>`;
}

/** The door's body: the proposal with its reason and its figures, then the three actions. */
export function controllerDoor(): string {
  wireController();
  const { answer, refused } = controllerAnswer();
  const said = {
    modify: "Compare the controller library ranked for this design, then set a controller's own figures.",
    import: ACCEPTS.controller.said,
  };
  const body = { keep: lead(answer, refused), import: bringBody(pick.read, pick.reading, pick.failed) };
  const door = actsDoor("controller", oursOf(answer, refused), said, body, moved());
  return `<div class="controller-door" data-controller-door>${door}</div>`;
}

/** Modify's panel: the library ranked for this design, then a controller of the user's own figures. */
export function controllerModify(): string {
  wireController();
  const { answer } = controllerAnswer();
  return `<div class="controller-door" data-controller-door>${anotherBody(answer)}${ownBody(answer, pick.typed)}</div>`;
}
