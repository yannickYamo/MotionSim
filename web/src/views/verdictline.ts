// The verdict at the head of the results, over every tab: what the results are opened for,
// said first, in the one vocabulary of verdictwords.ts. Under it, what the verdict is on (an
// assumed drive, until the user has set or confirmed one) and the one thing to act on first.

import type { Candidate, Check } from "../api";
import { assumedPart } from "../drive";
import { tick } from "../elapsed";
import { escape, num, sentence, tied } from "../format";
import { icon } from "../icons";
import { LOAD, MOTOR } from "../steps";
import { app, focused, pending, res, verdictOf } from "../store";
import { verdictMarkup, verdictText, verdictWords } from "../verdictwords";
import type { VerdictPart, VerdictWords } from "../verdictwords";
import { frontEndActions } from "./frontend";
import { isAction, splitFinding, toFigure } from "./html";
import { thumb } from "./thumb";

/** What the motion asks of the design short of failing it, beyond what the design point already
 *  says: a braking energy the supply cannot take, a current past a rating on the way. A topic
 *  the design point raises is said once, there. */
export function motionCautions(c: Candidate): Check[] {
  const cycle = res.cycle;
  if (verdictOf(c).motion !== "followed" || !cycle || !("checks" in cycle)) return [];
  const raised = new Set(c.checks.filter((x) => x.level !== "ok").map((x) => x.topic));
  return cycle.checks.filter((x) => x.level !== "ok" && x.level !== "fail" && isAction(x) && !raised.has(x.topic));
}

/** What a verdict comes to, counted: the design actions (the motion's own fail and its
 *  cautions among them) and the notes. */
export function counted(c: Candidate): { actions: number; notes: number } {
  const motion = (verdictOf(c).why ? 1 : 0) + motionCautions(c).length;
  return {
    actions: c.checks.filter(isAction).length + motion + frontEndActions(),
    notes: c.checks.filter((x) => x.level !== "ok" && !isAction(x)).length,
  };
}

/** A part's verdict in the one vocabulary: its level as the motion left it, and its counts. */
export function wordsOf(c: Candidate): VerdictWords {
  const v = verdictOf(c);
  const { actions, notes } = counted(c);
  return verdictWords({ level: v.level, actions, notes, refused: v.motion === "refused" });
}

/** Where a verdict holds, said after it where it is not the whole motion: a fail over the
 *  motion, one at the design point, or a verdict of the design point alone. */
export function whereOf(c: Candidate): VerdictPart[] {
  const v = verdictOf(c);
  if (v.why) return [{ text: "over the motion", tone: "ink-2" }];
  if (c.level === "fail") return [{ text: "at the design point", tone: "ink-2" }];
  if (v.motion === "unworked") return [{ text: "at the design point", tone: "ink-2" }];
  return [];
}

/** The part that says the drive, or the motor or the load alone, is the page's and not the
 *  user's, while it is. */
function assumedSaid(): VerdictPart[] {
  const what = assumedPart(app.state);
  return what ? [{ text: `on an assumed ${what}`, tone: "ink-2" }] : [];
}

/** This verdict is not yet of the user's design: a made-up part on a drive of which the motor,
 *  the load or both are still the page's. It is an example's verdict, and is said to be one
 *  until the part is theirs or the whole drive is: confirming the load alone does not make a
 *  pass on an assumed motor theirs. A design ruled out is never softened: it leads in its own word. */
export function isExample(c: Candidate): boolean {
  const part = app.setup.devices.find((d) => d.id === c.id);
  return !!part?.example && assumedPart(app.state) !== null && wordsOf(c).state !== "ruled-out";
}

/** The verdict as it is said everywhere a part's verdict is said in words: the headline, the
 *  screen reader, the strip on a phone. */
export function verdictSaid(c: Candidate): string {
  const extra = [...whereOf(c), ...assumedSaid()];
  return (isExample(c) ? "Example: " : "") + verdictText(wordsOf(c), extra);
}

/** The verdict of one part in a few words: "Passes · 1 design action · 2 notes". */
export function headlineOf(only: Candidate): string {
  return verdictText(wordsOf(only), whereOf(only));
}

/** The figures of what is assumed: the motor and its point, the load, or both. */
function assumedFigures(what: "drive" | "motor" | "load"): string {
  const { state, setup } = app;
  const k = state.conditions;
  const motor = setup.motors[state.kind]?.label ?? state.kind;
  const preset = res.presets?.list.find((p) => p.id === state.loadKind)?.label;
  const load = (preset ?? res.suggestion?.data?.application?.label ?? "").toLowerCase();
  const said: string[] = [];
  if (what !== "load") said.push(`Motor ${num(k.v_dc)} V ${escape(motor)}`, `${num(k.rpm)} rpm, ${num(k.torque)} N·m`);
  if (what !== "motor" && load) said.push(`${escape(said.length ? load : sentence(load))} load`);
  return said.join(" · ") || "The load";
}

/** The drive the verdict is on, while part of it is assumed: the motor and its point, the load
 *  or both in one line of figures, said to be assumed, with the one press to set your own. */
function assumedRow(): string {
  const what = assumedPart(app.state);
  if (!what) return "";
  const go =
    `<button type="button" class="ghost set-drive" data-step="${what === "load" ? LOAD : MOTOR}">` +
    `Set your ${what}${icon("arrow-right")}</button>`;
  const how = what === "load" ? "" : ", sized to the part";
  return `<div class="assumed-row"><p>${tied(assumedFigures(what))}: <b>assumed</b>${how}.</p>${go}</div>`;
}

/** The one line under the headline: the first thing to act on, with its why and fix one press
 *  away; or what the verdict rests on where there is nothing to act on. */
function firstLine(c: Candidate): string {
  const v = verdictOf(c);
  const line = (tone: string, mark: string, text: string, fold = "", end = "") =>
    `<p class="first-line ${tone}">${icon(mark)}<span>${text}</span>` +
    (end ||
      (fold
        ? `<button type="button" class="link" data-open-finding="${escape(fold)}">Why, and how to fix it</button>`
        : "")) +
    `</p>`;
  // The way to a finding is offered only where the finding opens: one said whole in its line does not.
  const opens = (x: Check, fold: string) => (splitFinding(sentence(x.message))[1] || x.field ? fold : undefined);
  // A finding that opens is named here and said whole where it opens, so it is said once; one
  // with nothing more to open is said here in its one sentence.
  const said = (x: Check, fold?: string) => {
    const [first] = splitFinding(sentence(x.message));
    return `<b>${escape(sentence(x.topic))}</b>${fold ? "" : ` ${escape(first)}`}`;
  };
  if (v.why) return line("fail", "circle-x", `<b>Over the motion</b> ${escape(sentence(v.why))}`);
  const failed = c.checks.findIndex((x) => x.level === "fail");
  if (failed >= 0) {
    const fold = opens(c.checks[failed], `fails-${c.id}-0`);
    return line("fail", "circle-x", said(c.checks[failed], fold), fold);
  }
  if (c.level === "fail" && c.problem) return line("fail", "circle-x", escape(sentence(c.problem)));
  // Undecided: the check the data leaves open, why, and the box whose figure would decide it.
  // A note on the data counts here: the passes beside it are not a verdict.
  const open = c.checks.find((x) => x.level === "undecided");
  if (open && wordsOf(c).state === "undecided") {
    const [why] = splitFinding(sentence(open.message));
    const group = isAction(open) ? "acts" : "notes";
    const k = c.checks
      .filter((x) => x.level !== "fail" && x.level !== "ok" && isAction(x) === isAction(open))
      .indexOf(open);
    const box = toFigure(open).trim();
    return line(
      "undecided",
      "help-circle",
      `<b>${escape(sentence(open.topic))}</b> ${escape(why)}`,
      `${group}-${c.id}-${k}`,
      box,
    );
  }
  const actions = c.checks.filter((x) => x.level !== "fail" && isAction(x));
  if (actions.length) {
    const fold = opens(actions[0], `acts-${c.id}-0`);
    return line("caution", "alert-triangle", said(actions[0], fold), fold);
  }
  if (v.motion === "unworked")
    return line("quiet", "info-circle", "The motion was not worked out: this verdict is of the design point alone.");
  const [asked] = motionCautions(c);
  if (asked) {
    const [what] = splitFinding(sentence(asked.message));
    return line("caution", "alert-triangle", `<b>Over the motion</b> ${escape(what)}`);
  }
  if (v.motion === "followed") return line("quiet", "circle-check", "Holds over the whole motion.");
  return line("quiet", "circle-check", "Every check passes at the design point.");
}

/** The first verdict of the visit comes in just after the glows on the drawing; once. */
let verdictShown = false;

/** The place the verdict takes, held at its size from the first answer to the last, so that
 *  nothing under it moves when the verdict comes. */
const head = (inner: string, assumed: string, under: string) =>
  `<div class="verdict-head">${thumb()}${inner}${assumed}${under}</div>`;

/** While the answer is on its way: no verdict word (a verdict that could still change is not
 *  given), the time it has taken so far, and the lines under it held at their size. */
let workingSince = 0;

function working(said: string): string {
  workingSince ||= Date.now();
  const at = res.staleSince || workingSince;
  tick();
  const line =
    `<p class="verdict-line working" role="status"><span>${said}</span>` +
    `<span class="since-quiet"> · <span class="since" data-since="${at}">0 s</span></span></p>`;
  return head(line, assumedRow(), `<p class="first-line skeleton-line" aria-hidden="true"><span></span></p>`);
}

/** The headline: nothing while there is no part, a working state while the answer is on its
 *  way, and the verdict once it is final. */
export function verdictHead(): string {
  const proposal = res.proposal;
  if (!app.state.devices.length || res.fault || res.blocked) return "";
  if (pending() || !proposal) return working("Working out the verdict");
  if (!proposal.candidates.length) return "";
  const single = proposal.candidates.length === 1;
  const top = proposal.candidates[0];
  const shown = focused() ?? top;
  if (shown.result && verdictOf(shown).motion === "pending") return working("Following the motion for the verdict");
  // Among several parts the headline is the design the page shows: the drawing, the tabs and
  // the lab plan are all of that part, and the ranking's own sentence opens the Verdict tab.
  workingSince = 0;
  const w = wordsOf(shown);
  const extra = [...whereOf(shown), ...assumedSaid()];
  const enters = verdictShown ? "" : " enters";
  verdictShown = true;
  // An example's verdict says so before its word, and its pass is not drawn in the pass colour.
  const example = isExample(shown);
  const whose = [example ? "Example" : "", single ? "" : escape(shown.name)].filter(Boolean).join(" · ");
  const name = whose ? `<span class="v-name">${whose}: </span>` : "";
  const cls = `verdict-line ${w.tone}${example ? " is-example" : ""}${enters}`;
  const line = `<p class="${cls}">${verdictMarkup(w, extra, "v-said", name)}</p>`;
  return head(line, assumedRow(), firstLine(shown));
}
