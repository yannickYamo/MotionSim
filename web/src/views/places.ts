// The journey's end, two places after the answer: the bench (the tests that would fail on it
// lit first, each with its fix one press away) and the Design Pack (what it holds, what each
// part is for and who works from it, and the one press that takes it). Each is a place the
// product model can bring the keyboard to: a heading, and focusable as a whole.

import { searching } from "../engine/searching";
import { drivePackRequest, packSaid } from "../actions/designpack";
import type { BenchPlan, BenchTest } from "../api";
import { equipmentLines, fixPress, testRow } from "../bench/view";
import { deep } from "../engine/deep";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { app, res, ui } from "../store";
import { waiting, whenAnswered } from "./html";
import { stateRow } from "./statebox";
import { labLead } from "./tabs/lab";

const WAIT = "Rehearsing your first bench day.";
const READY = "Finds what would fail on your first bench day.";
const QUEUED = "The bench day runs once the load margin is found.";

/** A test whose every failure is cleared by a figure of the bench (a probe's bandwidth, a
 *  supply's limit): the bench is to be set, the design is not at fault. */
const setFirst = (t: BenchTest): boolean => t.fails.length > 0 && t.fails.every((f) => f.set !== null);

/** One test of the bench day as a row tinted by its state: one the bench is to be set for first
 *  (each setting one press), one that fails (its fix in one press), a pass, or why the twin could
 *  not run it; why, one press further. `n` is its place in the order it is run. */
function benchRow(t: BenchTest, n: number): string {
  const title = `${n}. ${t.title}`;
  if (t.untwinned) {
    const why = sentence(t.untwinned.replace(/^not twinned:\s*/i, ""));
    return stateRow("undecided", title, `${escape(why)}.`, "Not twinned");
  }
  if (!t.fails.length) return stateRow("ok", title, "Passes on this bench.");
  const fixes = t.fails.map((f) => fixPress(f)).join(" ");
  const why = t.fails.map((f) => `${escape(sentence(f.said))}.`).join(" ");
  const fold = `<details class="bench-why"><summary>Why</summary><p>${why}</p></details>`;
  return setFirst(t)
    ? stateRow("caution", title, fixes, "Set first", fold)
    : stateRow("fail", title, fixes, "Fails", fold);
}

/** The tests that would fail first, lit, each with its fix; the rest, in the order they are
 *  run, counted and one press away. */
export function benchRows(plan: BenchPlan): string {
  const order = plan.tests.map((t, k) => ({ t, n: k + 1 }));
  const lit = order.filter(({ t }) => t.fails.length || t.untwinned);
  const passing = order.filter(({ t }) => !t.fails.length && !t.untwinned);
  const rows = lit.map(({ t, n }) => benchRow(t, n)).join("");
  const rest = passing.length
    ? `<details class="more" data-fold="bench-passing"><summary>${icon("circle-check")}` +
      `${passing.length} ${passing.length === 1 ? "test passes" : "tests pass"} on this bench</summary>` +
      `<ul class="state-rows bench-rows">${passing.map(({ t, n }) => benchRow(t, n)).join("")}</ul></details>`
    : "";
  return `<ul class="state-rows bench-rows">${rows}</ul>${rest}`;
}

/** The bench day in a line: how many of its tests would fail on this bench, and how many ask
 *  only that the bench be set first. */
function benchLeadOf(plan: BenchPlan): string {
  const n = plan.tests.length;
  const set = plan.tests.filter(setFirst).length;
  const failing = plan.tests.filter((t) => t.fails.length && !setFirst(t)).length;
  // A test fails where the bench falls short of it (a probe, a supply, a load), never the design:
  // said so, beside a verdict that the design holds.
  const fails = failing ? `${failing} of ${n} bench tests ask more than your bench has: each has its fix.` : "";
  const needs =
    set === 1 ? "needs your bench set first: its setting is below" : "need your bench set first: each setting is below";
  const sets = set ? `${failing ? `${set} more` : `${set} of ${n} bench tests`} ${needs}.` : "";
  const said = failing || set ? [fails, sets].filter(Boolean).join(" ") : `All ${n} bench tests pass on this bench.`;
  return `<p class="place-lead" data-key="bench-lead">${said}</p>`;
}

function benchDrawn(plan: BenchPlan): string {
  const more =
    `<p class="place-presses" data-key="bench-presses">` +
    `<button type="button" class="ghost" data-bench-script>${icon("download")}` +
    `Take the bench script</button></p>${labLead()}`;
  // Each test in full (its trace beside the ideal, its stops, the firmware's mode) and the
  // bench's own figures, set in place: one press away, in the order the tests are run.
  const full =
    `<details class="more" data-fold="bench-full">` +
    `<summary>${icon("list-details")}Your bench's figures, and each test in full</summary>` +
    `<p class="quiet small">${escape(sentence(plan.lead))}</p>` +
    `${equipmentLines(plan.equipment)}${plan.tests.map((t, k) => testRow(t, k + 1)).join("")}` +
    `<p class="quiet small">${escape(plan.note)}</p></details>`;
  // Closed when it comes, whatever it found: its lead already says what fails, and a fold that opened
  // itself would widen the card across the row and move everything under it, long after the press.
  return (
    `${benchLeadOf(plan)}<details class="place-more" data-fold="bench-day">` +
    `<summary>The bench day</summary>${benchRows(plan)}${more}${full}</details>`
  );
}

/** How long the bench day took last time on this machine, to say how far this one has come. */
const TOOK = "motionsim.benchMs";
// Before any run on this computer, the time the washing machine's bench day took on a desktop
// (13 to 20 s measured): an order of size, replaced by this computer's own after its first run.
const TYPICAL_MS = 20000;
const tookBefore = (): number => Number(localStorage.getItem(TOOK)) || TYPICAL_MS;
let timed = 0;

/** The bench day once it has come: how long it took, kept for the next run's progress. */
function noteTook(): void {
  const t0 = res.started.get("benchplan");
  if (!t0 || t0 === timed) return;
  timed = t0;
  localStorage.setItem(TOOK, String(Math.max(1000, Date.now() - t0)));
}

/** The bench day on its way: the seconds so far and, from the last run here (else a typical run), the time it takes,
 *  a bar filling towards it. The lab and the Design Pack beside it never wait for it. */
function benchWaiting(): string {
  if (searching.on) return `<p class="quiet" data-key="bench-queued">${QUEUED}</p>`;
  const t0 = res.started.get("benchplan") ?? Date.now();
  const ms = tookBefore();
  const gone = Date.now() - t0;
  const pct = Math.min(95, Math.round((100 * gone) / ms));
  const about = `about ${Math.max(1, Math.round(ms / 1000))}\u00a0s`;
  return (
    `${waiting(`${WAIT} It takes ${about}; so far`, t0)}` +
    `<div class="bench-progress" role="progressbar" aria-label="The bench day" aria-valuemin="0" ` +
    `aria-valuemax="100" aria-valuenow="${pct}"><span style="--from: ${pct}%; --left: ${Math.max(0, ms - gone)}ms">` +
    `</span></div>`
  );
}

function benchBody(): string {
  if (!answered()) return `<p class="quiet">The bench plan comes with the answer.</p>`;
  if (res.bench && !res.loading.has("benchplan")) noteTook();
  const was = res.benchWas;
  if (was && (res.loading.has("benchplan") || res.bench === null)) {
    // The last bench day stands in the stale tone, in its own shape: a waiting line above it would
    // move its lead and everything under the card while the new one is worked out.
    return `<div class="is-stale" aria-busy="true">${benchDrawn(was)}</div>`;
  }
  // Not yet asked for (the card not yet reached): said as it is, never as running.
  if (res.bench === null && !res.loading.has("benchplan") && !ui.benchWanted)
    return `<p class="quiet">${READY} About ${Math.max(1, Math.round(tookBefore() / 1000))} s.</p>`;
  if (res.loading.has("benchplan") || res.bench === null) return benchWaiting();
  return whenAnswered<BenchPlan>("benchplan", res.bench, WAIT, benchDrawn);
}

const answered = () => app.state.devices.length > 0 && !!res.proposal?.candidates.length;

/** The bench: what to measure, the tests that would fail on it first. */
export function benchPlace(): string {
  return (
    `<section id="bench-place" class="place bench-place" tabindex="-1" aria-labelledby="bench-place-head">` +
    `<h3 id="bench-place-head">${icon("heart-rate-monitor")}Bench rehearsal</h3>${benchBody()}</section>`
  );
}

/** What the pack holds, each for whom: the words of the pack's own README, in short. */
const PACK: [string, string, string][] = [
  ["Datasheet", "Each figure's least, typical and most over the corners.", "Reviewer"],
  ["Parts", "The parts decided, with their reasons.", "Board designer"],
  ["Magnetics", "Each wound part as it is built.", "Board designer"],
  ["Board", "Each stage's requirements and a KiCad sheet.", "Board designer"],
  ["Bench", "The tests in order, their stops, the run script.", "Bench technician"],
  ["Control", "The C, a firmware template, its replay.", "Firmware engineer"],
  ["Provenance", "Inputs, assumptions, sources, checksums.", "Reviewer"],
];

/** How far its firmware is taken, each stage said for what it is: written by the tool, held to the
 *  lab's run by its replay, and run on the board emulated here only from the lab's own press. */
const FIRMWARE =
  `<p class="pack-firmware small"><b>Firmware:</b> generated, checked in simulation, run on the emulated ` +
  `target; no real board yet.</p>`;

/** A part of the pack named in its lead, ticked in its turn once the pack is saved. */
const part = ([name]: (typeof PACK)[number], k: number) => `<span class="pack-part" style="--i: ${k}">${name}</span>`;

const row = ([name, what, who]: (typeof PACK)[number]) =>
  `<li class="pack-row"><b>${name}</b><span class="pack-what">${what}</span><span class="pack-who">${who}</span></li>`;

/** The Design Pack: what it holds, a row each, and the one press that takes it, once the verdict
 *  is final. `request`: what the pack is asked for (the drive on the page, else the unit); `firmware`:
 *  whether it holds a drive's control, said with how far it is taken (a unit's holds none). */
export function packPlace(
  final: boolean,
  request: unknown = final ? drivePackRequest(app.state) : null,
  firmware = true,
): string {
  const press =
    `<button type="button" class="ghost pack-take" data-design-pack${final ? "" : " disabled"} ` +
    `aria-describedby="pack-place-lead">${icon("download")}<span class="design-pack-words">Take the Design Pack` +
    `</span></button>`;
  // While the verdict is worked out the press waits, and says so on a line of its own that keeps
  // its place after: nothing under the pack moves when the verdict comes.
  const lead =
    `<p id="pack-place-lead" class="place-lead">Build and test from one zip: ${PACK.map(part).join(" · ")}.` +
    `<span class="sr-only">${final ? "" : " Ready once the verdict is."}</span></p>`;
  // Its words stay once the verdict is final, unseen: in a card too narrow for them beside the
  // press they take a line of their own, and the line going would move all under the card.
  const done = final ? " is-done" : "";
  const ready = `<span class="pack-ready quiet small${done}" aria-hidden="true">Ready once the verdict is.</span>`;
  return (
    `<section id="pack-place" class="place pack-place" tabindex="-1" aria-labelledby="pack-place-head">` +
    `<h3 id="pack-place-head">${icon("clipboard")}Design Pack</h3>${lead}` +
    `<p class="pack-row">${press}${ready}</p>${packSaid(request)}` +
    (firmware ? FIRMWARE : "") +
    `<details class="place-more"><summary>What it holds</summary>` +
    `<ul class="pack-list">${PACK.map(row).join("")}</ul></details></section>`
  );
}

/** The bench day is worked out while its place is in view: never before the answer is drawn,
 *  and never for a page that is not looked at that far. The place drawn again is watched anew. */
let watcher: IntersectionObserver | null = null;
let watched: Element | null = null;
export function watchBench(): void {
  const el = document.querySelector("#bench-place");
  if (el === watched || typeof IntersectionObserver === "undefined") return;
  watcher?.disconnect();
  watched = el;
  if (!el) {
    ui.benchWanted = false;
    return;
  }
  watcher = new IntersectionObserver((entries) => {
    const seen = entries.some((e) => e.isIntersecting);
    if (seen === ui.benchWanted) return;
    ui.benchWanted = seen;
    if (seen) void deep();
  });
  watcher.observe(el);
}
