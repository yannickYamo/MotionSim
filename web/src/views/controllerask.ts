// The Controller block's two questions to the engine: what the made-up controller and each family
// of the library are for this design (POST /api/controller), and what a datasheet says of an
// unknown controller, read by code (POST /api/controller/read). The answer for the design as it
// stands is kept; a new one is asked when the design or the controller chosen moves.

import { send } from "../api/transport";
import { Refused } from "../api";
import { designOfPage } from "../control/entry";
import { loadComing } from "../engine/loads";
import { got, Line } from "../requests";
import { draw } from "../store";
import { MADE_UP_FAST, proposal } from "../controllerstate";
import type { ControllerJudged } from "../judgedcontroller";

/** The step's time against its period: measured on the made-up controller, else an estimate. */
export interface Step {
  measured: boolean;
  load: number;
  low: number;
  high: number;
  stands: "fits" | "close" | "does not fit";
  limit: number;
  said: string;
}

export interface Target {
  family: string;
  template: boolean;
  toolchain: string;
  flags: string[];
  fixed_point: boolean;
  said: string;
}

/** A family of the library, or the made-up controller, as this design sees it. */
export interface Family {
  id: string;
  name: string;
  core: string;
  core_id: string;
  fpu: string;
  clock_mhz: number;
  pwm: string;
  dead_time: boolean;
  adc: string;
  adc_sync: string;
  runs: string;
  toolchain: string;
  rate_khz: [number, number];
  implication: string;
  step: Step | null;
  changes: string[];
  target: Target;
  why?: string;
  pwm_bits?: number;
}

/** The user's own controller, as its figures say it. */
export interface Own {
  id: "own";
  name: string;
  core: string;
  core_id: string;
  fpu: string;
  clock_mhz: number;
  pwm_ns: number;
  pwm_bits: number | null;
  adc_bits: number | null;
  adc_msps: number | null;
  step: Step | null;
  target: Target;
}

export interface Answer {
  proposed: Family;
  chosen: Family | Own;
  library: Family[];
  scheme: { id: string; label: string; f_control: number; f_sw: number } | null;
}

/** A field read from a datasheet: its value beside its page and line, or why it was not found. */
export interface Field {
  value: string | number | boolean | null;
  page: number | null;
  line: string | null;
  said?: string;
}

export interface Read {
  file: string;
  pages: number;
  pages_read: number;
  fields: Record<string, Field>;
  own: Record<string, string | number> | null;
  missing: string[];
  said: string;
}

const held = {
  key: "",
  answer: null as Answer | null,
  refused: "",
  asked: new Line(),
};

/** The answer for the design as it stands, or null while it is on its way (asked here, once). */
export function controllerAnswer(): { answer: Answer | null; refused: string } {
  // Asked on the design's own load: while that is on its way, what is held stands.
  if (loadComing()) return { answer: held.answer, refused: held.refused };
  const { key, body } = designOfPage();
  if (key !== held.key) {
    held.key = key;
    held.refused = "";
    void ask(key, body);
  }
  return { answer: held.key === key ? held.answer : null, refused: held.refused };
}

async function ask(key: string, body: Record<string, unknown>): Promise<void> {
  try {
    const answer = await held.asked.ask((stop) => send<Answer>("/api/controller", body, stop), { key });
    if (!got(answer) || held.key !== key) return;
    held.answer = answer;
    proposal.fast = answer.proposed.id === MADE_UP_FAST;
  } catch (e) {
    if (held.key !== key) return;
    held.answer = null;
    held.refused = e instanceof Refused ? `${e.reason}: ${e.fix}` : String((e as Error)?.message ?? e);
  }
  draw.panel(true);
}

/** Forget the answer kept: the next drawing asks again. For a test, and after a reset. */
export function forgetController(): void {
  held.asked.letGo();
  Object.assign(held, { key: "", answer: null, refused: "" });
}

/** A datasheet's bytes, in base64, in pieces small enough for the browser to take. */
export function base64Of(bytes: Uint8Array): string {
  let out = "";
  const piece = 0x8000;
  for (let k = 0; k < bytes.length; k += piece) out += String.fromCharCode(...bytes.subarray(k, k + piece));
  return btoa(out);
}

/** A datasheet read by code: each field beside its page and line. */
export async function readDatasheet(file: File): Promise<Read> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  return send<Read>("/api/controller/read", { name: file.name, base64: base64Of(bytes) });
}

/** The controller's state as the answer and the drawing say it, where its step is judged: the
 *  same word as its block's, so the verdict, the block and the drawing never disagree. */
export function controllerJudged(): ControllerJudged | null {
  const step = controllerAnswer().answer?.chosen.step;
  if (!step) return null;
  const level = step.stands === "does not fit" ? "caution" : step.stands === "close" ? "undecided" : "ok";
  return { level, why: `CPU load ${step.said}` };
}
