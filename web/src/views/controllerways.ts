// What each way of the Controller block's door opens: another family of the library, each saying
// what it changes for this design; the user's own figures; a datasheet of their own, read by code
// with each figure beside its source. Keep opens nothing more.

import { CORES, FPUS, MADE_UP, MADE_UP_FAST, OWN, type ControllerRead } from "../controllerstate";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { app } from "../store";
import { productNamed, unusualFlag } from "./supplies";
import type { Answer, Family, Read, Step } from "./controllerask";

export type Way = "keep" | "another" | "own" | "bring";

/** The step's state on a controller: its tone, and its word, never colour alone. */
export function stepState(step: Step | null): { tone: "ok" | "caution" | "undecided" | ""; word: string } {
  if (!step) return { tone: "", word: "" };
  if (step.stands === "close") return { tone: "undecided", word: "Estimated, check on the chip" };
  if (step.stands === "does not fit")
    return { tone: "caution", word: step.measured ? "Does not fit" : "Estimated not to fit" };
  return { tone: "ok", word: step.measured ? "Fits, measured" : "Estimated to fit, check on the chip" };
}

const ORDER = { fits: 0, close: 1, "does not fit": 2 } as const;
const rank = (f: Family) => (f.step ? ORDER[f.step.stands] : 3);

/** The fit in a word for the table's column: the load beside it says measured or estimated. */
const FIT_WORD = { fits: "Fits", close: "Close", "does not fit": "Does not fit" } as const;

/** A share of the period as the table says it: whole above ten, one decimal under. */
const pct = (x: number): string => {
  const p = 100 * x;
  return p >= 10 ? p.toFixed(0) : p.toFixed(1);
};

/** The step's load as a bar over the period (the range an estimate spans, the limit marked) and
 *  in figures; "" where there is no step. */
function loadCell(step: Step | null): string {
  if (!step) return `<span class="quiet">Not worked out</span>`;
  const at = (x: number) => `${Math.min(100, 100 * x).toFixed(1)}%`;
  const range = step.measured ? `${pct(step.load)} %` : `${pct(step.low)}–${pct(step.high)} %`;
  const over = step.high > 1 ? " is-over" : "";
  const bar =
    `<span class="load-bar tone-${stepState(step).tone}${over}" aria-hidden="true" ` +
    `style="--lo: ${at(step.measured ? 0 : step.low)}; --hi: ${at(step.measured ? step.load : step.high)}; ` +
    `--limit: ${at(step.limit)}"><span></span></span>`;
  const how = step.measured ? ` <span class="quiet load-how">measured</span>` : "";
  return `${bar}<span class="num">${range}</span>${how}`;
}

/** The core in a few words for its column: "Arm Cortex-M7"; the whole of it is in the row's detail. */
const coreShort = (core: string): string =>
  core
    .split(/,| with| \(| plus/)[0]
    .replace(/^(32-bit )?Arm /, "")
    .replace(/^(dual )Arm /, "$1");

/** The family's PWM resolution at the switching frequency, said once: the proposal's own figure,
 *  else the one in what the family changes. */
function pwmOf(f: Family): string {
  if (f.pwm_bits) return `${f.pwm_bits.toFixed(1)}-bit PWM at the switching frequency`;
  return f.changes.find((c) => /-bit PWM/.test(c)) ?? "";
}

/** Which rows are open on their detail, kept between drawings. */
export const opened = new Set<string>();

/** A row opened or shut on its detail, in place: nothing else is drawn again. */
export function toggleMore(el: HTMLElement): void {
  const id = el.dataset.controllerMore ?? "";
  const open = !opened.has(id);
  if (open) opened.add(id);
  else opened.delete(id);
  el.setAttribute("aria-expanded", String(open));
  const row = document.getElementById(el.getAttribute("aria-controls") ?? "");
  if (row) row.hidden = !open;
}

/** A row's detail, one line per figure: the core in full, the PWM, the converters, the C export,
 *  and anything else it changes for this design. */
function detailOf(f: Family): string {
  const known = (c: string) => /^CPU load|-bit PWM|^C export/.test(c);
  const lines: [string, string][] = [
    ["Core", f.core],
    ["PWM", pwmOf(f)],
    ["Converters", [f.adc, f.adc_sync].filter(Boolean).join("; ")],
    ["C export", f.target?.said ?? ""],
    ...f.changes.filter((c) => !known(c)).map((c): [string, string] => ["Here", c]),
  ];
  const items = lines.filter(([, v]) => v).map(([k, v]) => `<dt>${escape(k)}</dt><dd>${escape(sentence(v))}</dd>`);
  return `<dl class="controller-spec">${items.join("")}</dl>`;
}

/** One family as a row of the table: its name (the press that takes it), its core and clock, its
 *  step's load against the period, its fit; its detail a press further, in a row under it. */
function familyRow(f: Family, on: boolean, ours = false): string {
  const s = stepState(f.step);
  const fit = f.step ? `<span class="controller-state tone-${s.tone}">${FIT_WORD[f.step.stands]}</span>` : "";
  const more = `controller-more-${f.id.replace(/[^\w-]/g, "_")}`;
  const open = opened.has(f.id);
  const tag = ours ? `<span class="quiet small ours-tag">ours</span>` : "";
  return (
    `<tr class="controller-family${on ? " is-on" : ""}"><th scope="row">` +
    `<button type="button" data-controller-family="${escape(f.id)}" aria-pressed="${on}" title="${escape(s.word)}">` +
    `<span class="controller-name">${escape(f.name)}</span>${tag}</button></th>` +
    `<td class="controller-core">${escape(coreShort(f.core))}</td><td class="num">${f.clock_mhz}</td>` +
    `<td class="controller-load">${loadCell(f.step)}</td><td>${fit}</td>` +
    `<td><button type="button" class="controller-more-press" data-controller-more="${escape(f.id)}" ` +
    `aria-expanded="${open}" aria-controls="${more}" aria-label="${escape(f.name)}: its figures">` +
    `${icon("chevron-down")}</button></td></tr>` +
    `<tr class="controller-detail" id="${more}"${open ? "" : " hidden"}><td colspan="6">${detailOf(f)}</td></tr>`
  );
}

/** The library as a table, ranked for this design. */
function table(rows: string, label: string): string {
  return (
    `<div class="scroll-x"><table class="data controller-table"><caption class="sr-only">${escape(label)}</caption>` +
    `<thead><tr><th scope="col">Controller</th><th scope="col" class="controller-core">Core</th>` +
    `<th scope="col" class="num">MHz</th><th scope="col">CPU load</th><th scope="col">Fits</th>` +
    `<th scope="col"><span class="sr-only">Its figures</span></th></tr></thead><tbody>${rows}</tbody></table></div>`
  );
}

/** Another family, as a table: ours first (the made-up controller the step is measured on), then
 *  those that fit this design, ranked; those whose control step does not fit folded under them as
 *  unusual here, and a family taken anyway flagged in one line beside the usual one. */
export function anotherBody(answer: Answer | null): string {
  if (!answer) return "";
  const chosen = answer.chosen.id;
  const sorted = [...answer.library].sort((a, b) => rank(a) - rank(b));
  const odd = (f: Family) => f.step?.stands === "does not fit";
  const usual = sorted.filter((f) => !odd(f));
  const rest = sorted.filter(odd);
  const taken = rest.find((f) => f.id === chosen);
  const p = answer.proposed;
  const oursOn = chosen === p?.id || chosen === MADE_UP || chosen === MADE_UP_FAST;
  const ours = p ? familyRow({ ...p, id: MADE_UP }, oursOn, true) : "";
  const rows = usual.map((f) => familyRow(f, f.id === chosen)).join("");
  const fold = rest.length
    ? `<details class="more other-kinds controller-unusual"${taken ? " open" : ""}><summary>` +
      `${rest.length} do not fit ${escape(productNamed())}'s control step</summary>` +
      `${table(rest.map((f) => familyRow(f, f.id === chosen)).join(""), "Families whose control step does not fit")}` +
      `</details>`
    : "";
  const flag = taken
    ? unusualFlag(`${stepState(taken.step).word.toLowerCase()} for its control step`, usual[0]?.name ?? "ours")
    : "";
  const rate = answer.scheme ? ` at ${Number((answer.scheme.f_control / 1000).toPrecision(3))} kHz` : "";
  return (
    `<p class="small door-said">CPU load of the control step${rate}: measured on ours, estimated on the others ` +
    `(check those on the chip).</p>` +
    `${table(ours + rows, "The controller library, ranked for this design")}${flag}${fold}`
  );
}

/** A box of the user's own figures. */
function box(key: string, label: string, value: string, unit: string, help = ""): string {
  const id = `controller-own-${key}`;
  return (
    `<div class="field"><label for="${id}">${escape(label)}</label><span class="control">` +
    `<input id="${id}" data-controller-own="${key}" inputmode="decimal" autocomplete="off" value="${escape(value)}"/>` +
    (unit ? `<span class="unit">${escape(unit)}</span>` : "") +
    `</span>${help ? `<p class="help">${escape(help)}</p>` : ""}</div>`
  );
}

function choice(key: string, label: string, options: [string, string][], now: string): string {
  const id = `controller-own-${key}`;
  const items = options.map(
    ([v, w]) => `<option value="${escape(v)}"${v === now ? " selected" : ""}>${escape(w)}</option>`,
  );
  return (
    `<div class="field"><label for="${id}">${escape(label)}</label><span class="control">` +
    `<select id="${id}" data-controller-own="${key}">${items.join("")}</select></span></div>`
  );
}

const text = (v: number | undefined | null): string => (v === undefined || v === null ? "" : String(v));

/** The figures the own boxes start from: the user's, else the controller in use. */
function startingOwn(answer: Answer | null, typed: Partial<ControllerRead> | null): Partial<ControllerRead> {
  if (typed) return typed;
  const own = app.state.controller?.own;
  if (own) return own;
  const c = answer?.chosen;
  return {
    core: c?.core_id ?? "m4",
    fpu: (c?.fpu as ControllerRead["fpu"]) ?? "single",
    clock_mhz: c?.clock_mhz ?? 170,
  };
}

/** The user's own figures: the few the step and the PWM are judged from. */
export function ownBody(answer: Answer | null, typed: Partial<ControllerRead> | null): string {
  const o = startingOwn(answer, typed);
  const fpus: [string, string][] = FPUS.map((f) => [f, f === "none" ? "None" : `${f[0].toUpperCase()}${f.slice(1)}`]);
  const open = typed || app.state.controller?.family === OWN ? " open" : "";
  return (
    `<details class="more controller-own"${open}><summary>Your own controller</summary><div class="fields">` +
    `<div class="field"><label for="controller-own-name">Name</label><span class="control">` +
    `<input id="controller-own-name" data-controller-own="name" autocomplete="off" value="${escape(o.name ?? "")}"/>` +
    `</span></div>` +
    choice("core", "Core", CORES, o.core ?? "m4") +
    choice("fpu", "FPU", fpus, o.fpu ?? "single") +
    box("clock_mhz", "Clock", text(o.clock_mhz), "MHz") +
    box("pwm_ns", "PWM resolution", text(o.pwm_ns), "ns", "Empty: one clock.") +
    box("adc_bits", "Converter resolution", text(o.adc_bits), "bits") +
    box("adc_msps", "Converter speed", text(o.adc_msps), "Msps") +
    `</div><p class="door-more">` +
    `<button type="button" class="ghost" data-controller-use="own">Use these figures</button></p></details>`
  );
}

const WORDS: Record<string, string> = {
  name: "Name",
  core: "Core",
  fpu: "FPU",
  clock_mhz: "Clock",
  pwm_ns: "PWM resolution",
  dead_time: "Dead time",
  adc_bits: "Converter resolution",
  adc_msps: "Converter speed",
  adc_sync: "Conversion started by the PWM",
};
const UNITS: Record<string, string> = { clock_mhz: "MHz", pwm_ns: "ns", adc_bits: "bits", adc_msps: "Msps" };
const coreSaid = (v: unknown) => CORES.find(([id]) => id === v)?.[1] ?? String(v);

function valueSaid(key: string, v: Read["fields"][string]["value"]): string {
  if (v === null) return "Not found";
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (key === "core") return coreSaid(v);
  return `${v}${UNITS[key] ? ` ${UNITS[key]}` : ""}`;
}

/** What a datasheet said, each field beside its source. */
function readTable(read: Read): string {
  const rows = Object.entries(read.fields).map(([key, f]) => {
    const source =
      f.page !== null && f.line !== null
        ? `p. ${f.page}: <q>${escape(f.line)}</q>`
        : `<span class="quiet">${escape(f.said ?? "")}</span>`;
    const read = escape(valueSaid(key, f.value));
    return `<tr><th scope="row">${escape(WORDS[key] ?? key)}</th><td>${read}</td><td>${source}</td></tr>`;
  });
  return (
    `<table class="controller-read">` +
    `<caption class="small door-said">${escape(read.file)}: ${escape(read.said)}.</caption>` +
    `<thead><tr><th scope="col">Field</th><th scope="col">Read</th><th scope="col">From</th></tr></thead>` +
    `<tbody>${rows.join("")}</tbody></table>`
  );
}

/** A datasheet of the user's own: the file, then what was read with its sources. */
export function bringBody(read: Read | null, reading: string, failed: string): string {
  const file =
    `<p class="door-more"><label class="controller-file">Its datasheet (PDF) ` +
    `<input type="file" accept="application/pdf,.pdf" data-controller-read/></label></p>`;
  if (reading) return `${file}<p class="small door-said" role="status">Reading ${escape(reading)}…</p>`;
  if (failed) return `${file}<p class="small door-said" role="status">${escape(failed)}</p>`;
  if (!read)
    return `${file}<p class="small door-said">Read by code, each figure shown beside the line it came from.</p>`;
  const missing = read.own
    ? ""
    : `<p class="small door-said">Its core and clock were not found: give them under Modify.</p>`;
  return (
    file +
    readTable(read) +
    missing +
    `<p class="door-more">` +
    `<button type="button" class="ghost" data-controller-use="read"${read.own ? "" : " disabled"}>` +
    `Use what was read</button> ` +
    `<button type="button" class="link" data-controller-edit-read>Change a figure</button></p>`
  );
}
