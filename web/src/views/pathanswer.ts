// The power path on the answer: the answer judges the whole design, the path with it. Its line
// is drawn with each block's mark above the findings, and each finding of the path is said as
// the drive's are, prefixed "Power path ·", its fix one press from where it is changed.
// Among several parts the path is the link's: said once above them, for every part on it.

import { pathNow } from "../actions/path";
import { Refused } from "../api";
import type { Candidate, LinkCheck, PathAnswer } from "../api";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { LINK_PARTS } from "../link";
import { SUPPLY } from "../steps";
import { res, underTest } from "../store";
import { verdictMarkup, verdictWords } from "../verdictwords";
import { solved } from "./frontend";
import { levelClass, NOTE_TOPICS, splitFinding } from "./html";
import { stateClass, stateOf, stateRow, stateWord } from "./statebox";
import type { StateLevel } from "./statebox";

/** A finding that asks a change of the design, as the drive's are told apart from notes. */
const isAction = (c: LinkCheck): boolean => c.level === "fail" || (c.level !== "ok" && !NOTE_TOPICS.has(c.topic));

/** One finding of the path, with the press to where it is changed: a link part's row, the
 *  link's capacitance, the front end on the supply step; none where nothing on the page does. */
export interface PathFinding {
  check: LinkCheck;
  /** The press's attributes, or "" for a finding nothing on the page changes. */
  go: string;
  /** What the press says. */
  label: string;
}

/** What the path asks of the answer for a part: nothing (not the design's part, or no part
 *  yet), worked out still, not worked out (the engine was not reached), refused (it cannot be
 *  built), or its answer and findings. */
export type PathVerdict =
  null | "asking" | "unworked" | { refused: Refused } | { answer: PathAnswer; findings: PathFinding[] };

type Judged = { answer: PathAnswer; findings: PathFinding[] };
const judged = (v: PathVerdict): v is Judged => !!v && typeof v === "object" && "answer" in v;

/** The press to a part of the link on the power path step. */
const toPart = (target: string): Pick<PathFinding, "go" | "label"> => ({
  go: `data-to-path-part="${escape(target)}"`,
  label: "Go to the part",
});

/** The front end is chosen, and its frequency set, on the supply step. */
const TO_FRONT: Pick<PathFinding, "go" | "label"> = {
  go: `data-step="${SUPPLY}" data-open-fold="front-end"`,
  label: "Change the front end",
};

/** Nothing on the page changes it: said, with no press. */
const NOWHERE: Pick<PathFinding, "go" | "label"> = { go: "", label: "" };

/** The place a figure of the path is given, from the field the engine names: a part of the
 *  link (its rating, its time), the precharge resistance, the link's capacitance. */
export function pathTargetOf(field: string | null | undefined): string {
  const name = (field ?? "").replace(/^(link|sink)\./, "");
  const part = LINK_PARTS.find((p) => name === p || name.startsWith(`${p}_`));
  if (part) return part;
  if (name === "c_link" || name === "c_link_uf") return "capacitance";
  return "";
}

function findingsOf(a: PathAnswer): PathFinding[] {
  const out: PathFinding[] = [];
  const add = (checks: LinkCheck[] | undefined, to: Pick<PathFinding, "go" | "label">) =>
    (checks ?? []).filter((c) => c.level !== "ok").forEach((check) => out.push({ check, ...to }));
  for (const s of a.stages) {
    if (s.id === "link") {
      for (const b of s.blocks ?? []) add(b.checks, toPart(b.id));
      add(s.bank?.checks, toPart("capacitance"));
    }
    // The inductor follows the front end chosen and its frequency, both on the supply step.
    if (s.id === "front_end") add(s.inductor?.checks, TO_FRONT);
    // The control supplies follow the part and the supply: no box of their own.
    if (s.id === "aux") for (const r of s.rails ?? []) add(r.checks, NOWHERE);
  }
  return out;
}

/** Among several parts, each part's verdict is the drive's, and the path is said once above them. */
export const comparing = (): boolean => (res.proposal?.candidates.length ?? 0) > 1;

/** The path's part of the answer for candidate c: only the design's own part has a path. */
export function pathVerdict(c: Candidate): PathVerdict {
  if (c.id !== underTest()) return null;
  const view = pathNow();
  if (!view) return null;
  // An answer that could not be had is never judged on the one before it.
  if (view.fault) return "unworked";
  if (view.asking) return "asking";
  const { answer } = view;
  if (answer instanceof Refused) return { refused: answer };
  if (!answer) return "unworked";
  return { answer, findings: findingsOf(answer) };
}

/** The path's refusal, where the path cannot be built as it stands. */
export function pathRefusal(c: Candidate): Refused | null {
  const v = pathVerdict(c);
  return v && typeof v === "object" && "refused" in v ? v.refused : null;
}

/** The path's answer and findings, where it was worked out. */
export function pathJudged(c: Candidate): Judged | null {
  const v = pathVerdict(c);
  return judged(v) ? v : null;
}

/** The front end's own checks short of a pass, beside the path's: they count in the verdict
 *  (as the design run counts the front end's level), and the line under it can name them. */
function frontEndOwn(): PathFinding[] {
  const a = solved();
  return (a?.result.checks ?? []).filter((x) => x.level !== "ok").map((check) => ({ check, ...TO_FRONT }));
}

/** The path's findings counted as the drive's are: fails, design actions and notes. The level
 *  is the path's own, as the engine gives it: the link, the front end and the supplies. */
export function pathCounts(c: Candidate): { level: string; fails: number; actions: number; notes: number } {
  const v = pathJudged(c);
  const list = v ? v.findings.map((f) => f.check) : [];
  return {
    level: v?.answer.level ?? "ok",
    fails: list.filter((x) => x.level === "fail").length,
    actions: list.filter((x) => x.level !== "fail" && isAction(x)).length,
    notes: list.filter((x) => x.level !== "fail" && !isAction(x)).length,
  };
}

/** The first finding of the path (or of the front end) at a level, for the line under the
 *  headline: one that fails, one the data leaves open, or a design action. */
export function pathFirst(c: Candidate, want: "fail" | "undecided" | "action"): PathFinding | null {
  const v = pathJudged(c);
  const list = [...(v?.findings ?? []), ...frontEndOwn()];
  const fits = (x: LinkCheck) =>
    want === "action" ? x.level !== "fail" && x.level !== "undecided" && isAction(x) : x.level === want;
  return list.find((f) => fits(f.check)) ?? null;
}

/** The press to where a finding is changed, or nothing where nothing on the page changes it. */
export const pathPress = (f: PathFinding, cls = "link to-path"): string =>
  f.go ? ` <button type="button" class="${cls}" ${f.go}>${icon("arrow-left")}${escape(f.label)}</button>` : "";

/** The path's findings one line each, as the drive's are, prefixed "Power path ·". */
export function pathFindingList(list: PathFinding[], id: string): string {
  if (!list.length) return "";
  const row = (f: PathFinding, k: number) => {
    const c = f.check;
    const [line, rest] = splitFinding(sentence(c.message));
    const said = `<b>Power path · ${escape(sentence(c.topic))}</b> ${escape(line)}`;
    const head = `${stateWord(c.level)}<span class="f-line">${said}</span><span class="f-more">How to fix it</span>`;
    const body = `<p>${rest ? `${escape(sentence(rest))}.` : ""}${pathPress(f)}</p>`;
    return (
      `<li class="finding ${levelClass(c.level)} ${stateClass(c.level)}">` +
      `<details data-fold="${escape(`${id}-${k}`)}">` +
      `<summary class="f-head">${head}</summary>${body}</details></li>`
    );
  };
  return `<ul class="findings">${list.map(row).join("")}</ul>`;
}

/** A refusal of the path: why it cannot be built, what would change that, and the press to
 *  the figure or part it names. */
export function pathRefusalSaid(r: Refused): string {
  const target = pathTargetOf(r.field);
  const go = target ? pathPress({ check: { level: "fail", topic: "", message: "" }, ...toPart(target) }) : "";
  const fix = r.fix ? ` ${escape(sentence(r.fix))}.` : "";
  return (
    `<div class="refusal path-refusal" role="status">${icon("ban")}<div>` +
    `<p><b>The power path cannot be built as it stands.</b> ${escape(sentence(r.message))}.${fix}${go}</p>` +
    `</div></div>`
  );
}

/** The stages of the path the answer judges (the link, the front end, the control supplies),
 *  each as a row tinted by its state, with its word and its reason: its first finding, or that
 *  every check of it passes. The model on the left draws the stages; this says their verdicts. */
export function pathStates(c: Candidate): string {
  const v = pathJudged(c);
  if (!v) return "";
  const judgedStages = v.answer.stages.filter((s) => s.level);
  if (!judgedStages.length) return "";
  const rows = judgedStages.map((s) => {
    const first = stageChecks(s).find((x) => x.level === s.level && x.level !== "ok");
    const reason = first ? escape(splitFinding(sentence(first.message))[0]) : "Every check of it passes.";
    return stateRow(s.level, s.name, reason, STAGE_WORD[stateOf(s.level)]);
  });
  const face = judgedStages.map((s) => `${s.name} ${STAGE_WORD[stateOf(s.level)].toLowerCase()}`).join(" · ");
  const open = v.answer.level !== "ok" ? " open" : "";
  return (
    `<details class="more path-states" id="path-answer" data-fold="path-states"${open}>` +
    `<summary>${icon("route")}Power path, stage by stage<span class="quiet">${escape(face)}</span></summary>` +
    `<ul class="state-rows">${rows.join("")}</ul></details>`
  );
}

/** A stage's own words for its state, as the path has always said them. */
const STAGE_WORD: Record<StateLevel, string> = {
  ok: "Passes",
  caution: "Needs a change",
  undecided: "Undecided",
  fail: "Ruled out",
};

/** Every check of a stage, its pieces' included. */
function stageChecks(s: PathAnswer["stages"][number]): LinkCheck[] {
  const pieces = [
    ...(s.blocks ?? []),
    ...(s.bank ? [s.bank] : []),
    ...(s.inductor ? [s.inductor] : []),
    ...(s.rails ?? []),
  ];
  return pieces.flatMap((p) => p.checks ?? []);
}

/** Among several parts: the path's verdict once, above them, said to be the link's and to hold
 *  for every part on it. The parts' own verdicts and their order stay the drive's. */
export function pathAboveParts(c: Candidate | undefined): string {
  if (!c) return "";
  const v = pathVerdict(c);
  const head = `<h3>Power path</h3>`;
  if (!v) return "";
  const section = (inner: string) => `<section class="path-answer">${head}${inner}</section>`;
  if (v === "asking") return section(`<p class="quiet">Working out the power path.</p>`);
  if (v === "unworked")
    return section(
      `<p class="quiet path-fault">The power path was not worked out. Asked again on the next change.</p>`,
    );
  if ("refused" in v) return section(pathRefusalSaid(v.refused));
  const { level, actions, notes } = pathCounts(c);
  const words = verdictWords({ level, actions, notes });
  // Its line is the design's own, drawn on the power path step: here, its verdict and findings.
  const whose = `<span class="quiet small"> · for every part on it</span>`;
  return section(
    `<p class="path-verdict">${verdictMarkup(words)}${whose}</p>${pathFindingList(v.findings, "path-above")}`,
  );
}
