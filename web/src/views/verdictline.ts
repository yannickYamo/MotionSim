// The verdict at the head of the results, over every tab: what the results are opened for,
// said first, in the one vocabulary of verdictwords.ts. Under it, what the verdict is on (an
// assumed drive, until the user has set or confirmed one) and the one thing to act on first.

import { landing } from "./landing";
import { Refused } from "../api";
import type { Candidate, Check } from "../api";
import { assumedPart } from "../drive";
import { tick } from "../elapsed";
import { escape, ratio, sentence } from "../format";
import { icon } from "../icons";
import { app, focused, pending, res, underTest, verdictOf } from "../store";
import { verdictMarkup, verdictText, verdictWords } from "../verdictwords";
import type { VerdictPart, VerdictWords } from "../verdictwords";
import { frontEndActions } from "./frontend";
import { isAction, splitFinding, toFigure } from "./html";
import { comparing, pathCounts, pathFirst, pathRefusal, pathRefusalSaid, pathVerdict } from "./pathanswer";
import type { PathFinding } from "./pathanswer";
import { assumedRow } from "./assumed";
import { thumb } from "./thumb";
import { levelPress } from "./answerlevel";
import { nextAction } from "./nextaction";
import { askedSaid } from "./restson";
import { judgedController } from "../judgedcontroller";
import { proposalNow } from "../engine/proposed";

/** The Controller block's state where it is not a pass: counted and said with the verdict. */
const controllerOff = (withPath: boolean) => {
  const c = withPath ? judgedController.now() : null;
  return c && c.level !== "ok" ? c : null;
};

/** What the motion asks of the design short of failing it, beyond what the design point already
 *  says: a braking energy the supply cannot take, a current past a rating on the way. A topic
 *  the design point raises is said once, there. */
export function motionCautions(c: Candidate): Check[] {
  const cycle = res.cycle;
  if (verdictOf(c).motion !== "followed" || !cycle || !("checks" in cycle)) return [];
  const raised = new Set(c.checks.filter((x) => x.level !== "ok").map((x) => x.topic));
  return cycle.checks.filter((x) => x.level !== "ok" && x.level !== "fail" && isAction(x) && !raised.has(x.topic));
}

/** The load margin of the part under test, where it is under the usual load: what it carries,
 *  and what limits it (no load of the kind at all, where none passes). The margin is worked out
 *  on the full motion, as the verdict is: a design that does not carry its usual load does not
 *  pass, whatever its checks say on their own. Null where it is one or more, still being found,
 *  left open by the data, or not asked for (a load or a mission of the user's own). */
export function marginShort(c: Candidate): string | null {
  const { state } = app;
  if (c.id !== underTest() || state.loadTouched || state.mission) return null;
  const answer = proposalNow()?.answer;
  if (!answer) return null;
  if (answer instanceof Refused)
    return /^no load can be proposed/i.test(answer.reason) ? null : "no load of this kind passes on this design";
  if (answer.scale >= 1) return null;
  const usual = `the usual ${answer.label.toLowerCase()} load`;
  return `it carries up to ${ratio(answer.scale)}× ${usual}, limited by ${answer.binding.words}`;
}

/** What a verdict comes to, counted: the design actions (the motion's own fail and its
 *  cautions among them) and the notes. */
export function counted(c: Candidate, withPath = !comparing()): { actions: number; notes: number } {
  const motion = (verdictOf(c).why ? 1 : 0) + motionCautions(c).length;
  // Among several parts the path is the link's, said once above them: not counted in each.
  const path = withPath ? pathCounts(c) : { fails: 0, actions: 0, notes: 0 };
  return {
    actions:
      c.checks.filter(isAction).length +
      motion +
      frontEndActions() +
      path.fails +
      path.actions +
      (controllerOff(withPath)?.level === "caution" ? 1 : 0),
    notes: c.checks.filter((x) => x.level !== "ok" && !isAction(x)).length + path.notes,
  };
}

/** The worse of the drive's level and its power path's, as `design run` has it: the path's
 *  level is the engine's, of the link, the front end and the supplies. A part of it that fails
 *  fails the design; any check of it the data leaves open leaves the answer open. */
function levelWithPath(c: Candidate, level: string, withPath: boolean): string {
  if (!withPath) return level;
  const path = pathCounts(c).level;
  if (path === "fail") return "fail";
  const open = path === "undecided" || controllerOff(withPath)?.level === "undecided";
  if (open && level !== "fail") return "undecided";
  return level;
}

/** Whether the verdict on a part is final, and so may be said in its words anywhere: its
 *  answer in, its motion followed, and its power path worked out (where the path is part of
 *  its verdict: the design's part, alone). A path refused is said as a refusal, with no word. */
export function verdictFinal(c: Candidate | null | undefined, withPath = !comparing()): c is Candidate {
  if (!c?.result || pending() || res.blocked || res.fault) return false;
  if (verdictOf(c).motion === "pending") return false;
  if (!withPath) return true;
  const v = pathVerdict(c);
  return v !== "asking" && v !== "unworked" && !pathRefusal(c);
}

/** A part's verdict in the one vocabulary: its level as the motion and its power path left it,
 *  and its counts. Among several parts, and in a table of what is compared, it is the drive's
 *  alone: the path is the link's, said once. */
export function wordsOf(c: Candidate, withPath = !comparing()): VerdictWords {
  const v = verdictOf(c);
  const { actions, notes } = counted(c, withPath);
  const level = levelWithPath(c, v.level, withPath);
  const needsChange = marginShort(c) !== null;
  return verdictWords({ level, actions, notes, needsChange, refused: v.motion === "refused" });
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
  // Once what the product must do is kept, the answer rests on it, said in the product's words.
  const asked = askedSaid();
  if (asked.length) return asked;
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

/** The controller, named where its block is not a pass. */
function controllerPart(): VerdictPart[] {
  const off = controllerOff(!comparing());
  return off ? [{ text: `the controller: ${off.why}`, tone: off.level }] : [];
}

/** What the verdict rests on, said after its word: where it holds, what of the drive is
 *  assumed, and that the part is an example's (never dropped while it is). */
const restsOn = (c: Candidate): VerdictPart[] => [
  ...whereOf(c),
  ...controllerPart(),
  ...assumedSaid(),
  ...(isExample(c) && !askedSaid().length ? [{ text: "example part", tone: "ink-2" as const }] : []),
];

/** The verdict as it is said everywhere a part's verdict is said in words after the part's
 *  name: the headline, the screen reader, the report. */
export function verdictSaid(c: Candidate): string {
  return verdictText(wordsOf(c), restsOn(c));
}

/** The part's own name as the headline leads with it: "Made-up 600 V IGBT". */
export const partName = (c: Candidate): string => c.name.charAt(0).toUpperCase() + c.name.slice(1);

/** The verdict of one part in a few words: "Passes · 1 design action · 2 notes". */
export function headlineOf(only: Candidate): string {
  return verdictText(wordsOf(only), whereOf(only));
}

const FIRST_TONE = {
  fail: ["fail", "circle-x"],
  undecided: ["undecided", "help-circle"],
  action: ["caution", "alert-triangle"],
} as const;

/** A finding of the power path (or of the front end) as the line under the headline says it,
 *  in the headline's tone, with the press to where it is changed; null where there is none. */
function pathFirstLine(c: Candidate, want: keyof typeof FIRST_TONE): string | null {
  const f: PathFinding | null = pathFirst(c, want);
  if (!f) return null;
  const [tone, mark] = FIRST_TONE[want];
  const [what] = splitFinding(sentence(f.check.message));
  const go = f.go ? `<button type="button" class="link" ${f.go}>${escape(f.label)}</button>` : "";
  const whose = f.go.includes("front-end") ? "Front end" : "Power path";
  return (
    `<p class="first-line ${tone}">${icon(mark)}` +
    `<span><b>${whose} · ${escape(sentence(f.check.topic))}</b> ${escape(what)}</span>${go}</p>`
  );
}

/** The one line under the headline: the first thing to act on, with its why and fix one press
 *  away; or what the verdict rests on where there is nothing to act on. */
const line = (tone: string, mark: string, text: string, fold = "", end = "") =>
  `<p class="first-line ${tone}">${icon(mark)}<span>${text}</span>` +
  (end ||
    (fold
      ? `<button type="button" class="link" data-open-finding="${escape(fold)}">Why, and how to fix it</button>`
      : "")) +
  `</p>`;

/** Undecided: the check the data leaves open, why, and the box whose figure would decide it;
 *  the drive's first, else the power path's. A note on the data counts here: the passes
 *  beside it are not a verdict. */
function undecidedLine(c: Candidate): string | null {
  if (wordsOf(c).state !== "undecided") return null;
  const open = c.checks.find((x) => x.level === "undecided");
  if (!open) return pathFirstLine(c, "undecided");
  const [why] = splitFinding(sentence(open.message));
  const group = isAction(open) ? "acts" : "notes";
  const k = c.checks
    .filter((x) => x.level !== "fail" && x.level !== "ok" && isAction(x) === isAction(open))
    .indexOf(open);
  const box = toFigure(open).trim();
  const text = `<b>${escape(sentence(open.topic))}</b> ${escape(why)}`;
  return line("undecided", "help-circle", text, `${group}-${c.id}-${k}`, box);
}

function firstLine(c: Candidate): string {
  const v = verdictOf(c);
  // The way to a finding is offered only where the finding opens: one said whole in its line does not.
  const opens = (x: Check, fold: string) => (splitFinding(sentence(x.message))[1] || x.field ? fold : undefined);
  // A finding that opens is named here and said whole where it opens, so it is said once; one
  // with nothing more to open is said here in its one sentence.
  const said = (x: Check, fold?: string) => {
    const [first] = splitFinding(sentence(x.message));
    return `<b>${escape(sentence(x.topic))}</b>${fold ? "" : ` ${escape(first)}`}`;
  };
  // The engine's reason opens with its topic ("Motion: ..."), which the bold words already say.
  const over = v.why?.replace(/^motion:\s*/i, "");
  if (over) return line("fail", "circle-x", `<b>Over the motion</b> ${escape(sentence(over))}`);
  const failed = c.checks.findIndex((x) => x.level === "fail");
  if (failed >= 0) {
    const fold = opens(c.checks[failed], `fails-${c.id}-0`);
    return line("fail", "circle-x", said(c.checks[failed], fold), fold);
  }
  if (c.level === "fail" && c.problem) return line("fail", "circle-x", escape(sentence(c.problem)));
  const path = pathFirstLine(c, "fail");
  if (path) return path;
  const open = undecidedLine(c);
  if (open) return open;
  const actions = c.checks.filter((x) => x.level !== "fail" && isAction(x));
  if (actions.length) {
    const fold = opens(actions[0], `acts-${c.id}-0`);
    return line("caution", "alert-triangle", said(actions[0], fold), fold);
  }
  // A design action of the path or the front end: the headline counted it, and says it here.
  const acted = pathFirstLine(c, "action");
  if (acted) return acted;
  if (v.motion === "unworked")
    return line("quiet", "info-circle", "The motion was not worked out: this verdict is of the design point alone.");
  // Nothing else to act on, and the usual load not carried: that is what the change is for.
  const short = marginShort(c);
  if (short) return line("caution", "alert-triangle", `<b>Load margin</b> ${escape(sentence(short))}`);
  const [asked] = motionCautions(c);
  if (asked) {
    const [what] = splitFinding(sentence(asked.message));
    // Its fix is said whole with the reason: one press there, as for any action.
    return line("caution", "alert-triangle", `<b>Over the motion</b> ${escape(what)}`, `motion-${c.id}`);
  }
  if (v.motion === "followed") return line("quiet", "circle-check", "Holds over the whole motion.");
  return line("quiet", "circle-check", "Every check passes at the design point.");
}

/** The place the verdict takes, held at its size from the first answer to the last, so that
 *  nothing under it moves when the verdict comes. */
const head = (inner: string, assumed: string, under: string, tone = "") =>
  `<div class="verdict-head${tone ? ` answer-box state-${tone}` : ""}">${thumb()}${inner}${assumed}${under}</div>`;

/** The one figure's place and the press under it, held while the answer is worked out: the
 *  figure's own shape, unseen (its name, its figure, its two lines and the press to its analysis),
 *  so the box is as tall before the verdict as with it, at every width. */
// A next action's line is not held: a pass has none (the foot leads on to the lab).
const HELD =
  '<dl class="key-figures hero-figure is-held" aria-hidden="true"><div class="readout"><dt>&nbsp;</dt>' +
  '<dd><span class="figure">&nbsp;</span><span class="note">&nbsp;</span>' +
  '<button type="button" class="link figure-open" disabled>&nbsp;</button></dd></div></dl>' +
  '<div class="level-held" aria-hidden="true"></div>';

/** While the answer is on its way: no verdict word (a verdict that could still change is not
 *  given), the time it has taken so far, and the lines under it held at their size. */
let workingSince = 0;

/** The verdict's shape before it comes: the part named and what it rests on. */
interface Shape {
  name: string;
  rests: VerdictPart[];
}

const shapeOf = (c: Candidate): Shape => ({ name: partName(c), rests: restsOn(c) });

/** Before any answer: the part under test as the setup names it, and what is known it rests on. */
function draftShape(): Shape | undefined {
  const { focus, devices } = app.state;
  const id = focus && devices.includes(focus) ? focus : devices[0];
  const d = app.setup.devices.find((x) => x.id === id);
  if (!d) return undefined;
  const example = !!d.example && assumedPart(app.state) !== null && !askedSaid().length;
  const name = d.name.charAt(0).toUpperCase() + d.name.slice(1);
  return { name, rests: [...assumedSaid(), ...(example ? [{ text: "example part", tone: "ink-2" as const }] : [])] };
}

/** The verdict's three stages while it is worked out, each ticked as it comes in: the design
 *  point, the motion followed, the power path (the link's, said once, where several parts are
 *  compared). The one under way is in ink; a long answer says how far it has come. */
function stagesSaid(c: Candidate | undefined): string {
  const point = !!c?.result && !pending();
  const motion = point && verdictOf(c).motion !== "pending";
  const path = comparing() || (point && pathVerdict(c) !== "asking");
  const list: [string, boolean][] = [
    ["Design point", point],
    ["Motion", motion],
    ["Power path", path],
  ];
  const on = list.findIndex(([, done]) => !done);
  const one = ([name, done]: [string, boolean], k: number) =>
    `<span class="v-stage${done ? " is-done" : k === on ? " is-on" : ""}">${done ? icon("check") : ""}` +
    `${name}${done ? '<span class="sr-only"> done</span>' : ""}</span>`;
  return list.map(one).join('<span class="v-sep"> · </span>');
}

/** When the verdict last came after it was worked out: its box scales in, once, over BOX_MS. */
let cameAt = 0;
const BOX_MS = 250;

/** The class the verdict's box carries while it comes in, with how far in it is said to the style
 *  sheet (`--landed-box`), so a box drawn again mid-entrance carries on from where it was. */
function boxEnters(): string {
  const since = Date.now() - cameAt;
  if (since >= BOX_MS) return "";
  if (typeof document !== "undefined") document.documentElement.style.setProperty("--landed-box", `${since}ms`);
  return " box-enters";
}

function working(said: string, shown?: Shape, c?: Candidate): string {
  workingSince ||= Date.now();
  const at = res.staleSince || workingSince;
  tick();
  const since = `<span class="since-quiet"> · <span class="since" data-since="${at}">0 s</span></span>`;
  if (!shown) {
    const line = `<p class="verdict-line working" role="status"><span>${said}</span>${since}</p>`;
    return head(line, "", `<p class="first-line skeleton-line" aria-hidden="true"><span></span></p>${HELD}`, "working");
  }
  // Shaped as the verdict will be: the part named, its word's place held, what it rests on; what
  // is being worked out is said where the reason will be. Nothing moves when the word comes.
  const name = `<span class="v-name">${escape(shown.name)}: </span>`;
  const rests = shown.rests
    .map((p) => `<span class="v-sep"> · </span><span class="v-tail tone-${p.tone}">${escape(p.text)}</span>`)
    .join("");
  const line =
    `<p class="verdict-line is-held"><span class="v-said">${icon("rotate-clockwise")}${name}` +
    `<span class="v-word word-held" aria-hidden="true"></span>${rests}</span></p>`;
  const under =
    `<p class="first-line working-said" role="status">${icon("rotate-clockwise")}` +
    `<span><span class="sr-only">${said}: </span>${stagesSaid(c)}</span>${since}</p>`;
  return head(line, "", `${under}${HELD}`, "working");
}

/** What the verdict still waits on, said while it does: the motion, then the power path. */
function waitingFor(shown: Candidate): string | null {
  if (shown.result && verdictOf(shown).motion === "pending") return "Following the motion for the verdict";
  // The answer covers the power path too: no verdict is given before the path is worked out.
  if (!comparing() && pathVerdict(shown) === "asking") return "Working out the power path for the verdict";
  return null;
}

/** The power path could not be worked out (the engine was not reached): no verdict word, the
 *  answer said to be open, and asked again on the next change. Or the path cannot be built:
 *  said as a refusal is, with the way to what it names. */
function pathHead(shown: Candidate): string | null {
  if (comparing()) return null;
  if (pathVerdict(shown) === "unworked") {
    const line =
      `<p class="verdict-line working path-unworked" role="status"><span>${icon("help-circle")}` +
      `The power path was not worked out: no verdict until it is. Asked again on the next change.</span></p>`;
    return head(line, assumedRow(), "");
  }
  const refused = pathRefusal(shown);
  return refused ? head("", assumedRow(), pathRefusalSaid(refused)) : null;
}

/** The box's tint: its state's, an example's pass marked as one. */
const toneOf = (tone: string, example: boolean): string => (example && tone === "ok" ? "ok is-example" : tone);

/** The headline: nothing while there is no part, a working state while the answer is on its
 *  way, and the verdict once it is final, as a box tinted by its state with its word, its
 *  reason, `figure` (the one figure it rests on) and the press to read why. */
export function verdictHead(figure = ""): string {
  const proposal = res.proposal;
  if (!app.state.devices.length || res.fault || res.blocked) return "";
  if (pending() || !proposal) return working("Working out the verdict", draftShape());
  if (!proposal.candidates.length) return "";
  const top = proposal.candidates[0];
  const shown = focused() ?? top;
  const wait = waitingFor(shown);
  if (wait) return working(wait, shapeOf(shown), shown);
  const path = pathHead(shown);
  if (path) return path;
  // Among several parts the headline is the design the page shows: the drawing, the tabs and
  // the lab plan are all of that part, and the ranking's own sentence opens the Verdict tab.
  // Come after it was worked out (the first answer, or one after an edit): the box comes in.
  if (workingSince) cameAt = Date.now();
  workingSince = 0;
  const w = wordsOf(shown);
  const enters = landing("verdict"); // the first verdict of the visit comes in, once
  // The headline names what passed, the part; an example's says so under its word, and its pass
  // is not drawn in the pass colour.
  const example = isExample(shown);
  const name = `<span class="v-name">${escape(partName(shown))}: </span>`;
  const cls = `verdict-line ${w.tone}${example ? " is-example" : ""}${enters}`;
  const line = `<p class="${cls}">${verdictMarkup(w, restsOn(shown), "v-said", name)}</p>`;
  const next = comparing() ? "" : nextAction(shown);
  const under = `${firstLine(shown)}${figure}${next}${levelPress(1, "answer-depth")}`;
  return head(line, "", under, `${toneOf(w.tone, example)}${boxEnters()}`);
}
