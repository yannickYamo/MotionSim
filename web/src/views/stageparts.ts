// The Parts step for every stage that switches, and each stage's parts on the answer. A chip row
// repeats the line's stages with switches, a dot on each whose part is still the one proposed.
// A stage other than the drive's inverter shows its class and the duty it is ranked on, the parts
// ranked there (the proposed first, at most five) with their loss and hottest junction as
// figures, and "Use this part" on each. No verdict and no level colour here (D270): the answer
// judges the parts chosen, and there each stage's ranking is shown again with its levels.

import { api } from "../api";
import { escape, sentence, watts } from "../format";
import { icon } from "../icons";
import { DEVICE } from "../steps";
import { app, focused, ui } from "../store";
import { chipNow, chips, LIST_NAME, listView, ownFor, stillProposed } from "../stageparts";
import type { ListView, RankedPart, StageChip } from "../stageparts";
import { verdictMarkup, verdictShort, verdictWords } from "../verdictwords";
import { dropZone, howToRead, lastOutcome } from "./device";
import { waiting } from "./html";
import { nextButton } from "./rail";
import { answerFolds, partsPress } from "./partspress";
import { typedForm } from "./typed";
import { verdictFinal } from "./verdictline";

/** The chips of the Parts step: each stage with switches, the one shown pressed, a dot on each
 *  whose part is still the one proposed. */
export function stageChips(): string {
  const all = chips();
  // One stage alone is no choice: the Modify's tabs already name it.
  if (all.length < 2) return "";
  const on = chipNow();
  const chip = (c: StageChip) => {
    const here = c.id === on.id;
    const proposed = stillProposed(c);
    const dot = proposed
      ? `<span class="stage-dot" aria-hidden="true"></span><span class="sr-only">, the part proposed</span>`
      : "";
    return (
      `<button type="button" data-parts-stage="${c.id}" class="${here ? "is-on" : ""}"` +
      `${here ? ' aria-current="true"' : ""}${proposed ? " data-still-proposed" : ""}>` +
      `${escape(c.name)}${dot}</button>`
    );
  };
  return `<nav class="segmented stage-chips" aria-label="Stages with switches">${all.map(chip).join("")}</nav>`;
}

/** A part's name without "made-up", as a made-up part is called by its class. */
const named = (r: Pick<RankedPart, "name">): string => r.name.replace(/^made-up /, "");

/** Whether a part is one of the made-up parts (none is a real part). */
const madeUp = (id: string): boolean | null => {
  const d = app.setup.devices.find((x) => x.id === id);
  return d ? !!d.example : null;
};

/** A part's figures on the stage's duty: what it loses and its hottest junction; or why it
 *  cannot be, as the front end's presses say it. */
function figures(r: RankedPart): string {
  if (r.refused) return `<p class="small stage-part-figures">Cannot be: ${escape(sentence(r.refused))}.</p>`;
  const lost = r.loss !== undefined ? `${watts(r.loss)} lost` : "";
  const hot =
    r.tj_peak !== undefined && r.tj_peak !== null
      ? `hottest junction ${Math.round(r.tj_peak)} °C${r.tj_max ? ` of ${Math.round(r.tj_max)} °C` : ""}`
      : "";
  const said = [lost, hot].filter(Boolean).join(" · ");
  return said ? `<p class="small stage-part-figures">${escape(said)}</p>` : "";
}

/** The level a part has on the stage's duty, in the one vocabulary: on the answer only. */
function level(r: RankedPart): string {
  const actions = (r.checks ?? []).filter((c) => c.level === "caution").length;
  const words = verdictShort(verdictWords({ level: r.level, actions, refused: !!r.refused }));
  return `<span class="stage-part-level">${verdictMarkup(words)}</span>`;
}

/** One part of a stage: its name and what it is to this design, its figures, its class note,
 *  and the press to use it (on the Parts step), or its level (on the answer). */
function row(r: RankedPart, v: ListView, judged: boolean): string {
  const using = r.id === v.inUse;
  const tags = [
    r.id === v.proposed ? `<span class="tag recommended">Proposed</span>` : "",
    using ? `<span class="tag in-use">In use</span>` : "",
    { true: `<span class="tag">not a real part</span>`, false: `<span class="tag">Your part</span>`, null: "" }[
      String(madeUp(r.id)) as "true" | "false" | "null"
    ],
  ].join("");
  const note = r.note ? `<p class="quiet small stage-part-note">${escape(sentence(r.note))}.</p>` : "";
  // A part that cannot be is never offered to use.
  const use =
    judged || using || r.refused
      ? ""
      : `<button type="button" class="ghost stage-use" data-use-part="${escape(r.id)}" ` +
        `data-for-stage="${v.list}">Use this part<span class="sr-only">: ${escape(named(r))}</span></button>`;
  return (
    `<li class="stage-part${using ? " is-in-use" : ""}" data-stage-part="${escape(r.id)}" tabindex="-1"` +
    `${using ? ' aria-current="true"' : ""}><div class="stage-part-head"><span class="stage-part-name">` +
    `${escape(named(r))}</span>${tags}</div>${judged ? level(r) : ""}${figures(r)}${note}${use}</li>`
  );
}

/** The part in use, as the page knows it before the ranking has come: its name alone. */
function inUseAlone(v: ListView): RankedPart | null {
  if (!v.inUse) return null;
  const d = app.setup.devices.find((x) => x.id === v.inUse);
  return {
    id: v.inUse,
    name: d?.name ?? v.inUse,
    technology: d?.technology ?? "",
    v_max: d?.v_max ?? 0,
    current: true,
    note: null,
    level: "undecided",
  };
}

/** The class line: what such a stage is built with, and the duty it is ranked on. */
function classLine(v: ListView, lead: boolean): string {
  const b = v.base;
  const cls = lead ? "lead stage-class" : "small stage-class";
  // Asked first, the line is not known yet: its place is kept, so the list under it stays put.
  if (!b?.class) return v.asking ? `<p class="${cls}" aria-hidden="true">Ranked on this stage's duty …</p>` : "";
  const duty = b.duty ? `, ranked on ${b.duty}` : ", ranked on this stage's own duty";
  return `<p class="${cls}" data-stage-class>Built with ${escape(b.class)}${escape(duty)}.</p>`;
}

/** What stands in for the ranking while it is worked out, or why none came. */
function rankingState(v: ListView): string {
  if (v.refused) {
    const fix = v.refused.fix ? ` ${escape(sentence(v.refused.fix))}.` : "";
    return `<p class="fix" role="status">${escape(sentence(v.refused.message))}.${fix}</p>`;
  }
  if (v.fault)
    return (
      `<p class="quiet small path-fault" role="status">Not worked out: ${escape(sentence(v.fault))}. ` +
      `<button type="button" class="link" data-stage-retry>Try again</button></p>`
    );
  return v.asking ? waiting("Ranking the parts on this stage's own duty.") : "";
}

/** The ways to bring a part of one's own, as the drive's Parts step offers them. */
function ownWays(list: string): string {
  const local = api.mode() === "browser";
  const canRead = !local && app.setup.can_read;
  // The drop is no next action here: the step's own Next is.
  const drop = dropZone(canRead, local).replace(" is-next", "");
  return (
    `<div class="stage-own" id="stage-own-${list}">${lastOutcome()}${drop}${typedForm()}` +
    `${howToRead(canRead, local)}</div>`
  );
}

/** The press that opens the ways to bring a part of one's own for a list, and the ways once open. */
export function tryOwn(list: string): string {
  const open = ui.stageOwnFor === list;
  const ways = app.setup.can_read && api.mode() !== "browser" ? "its datasheet or figures" : "its figures or file";
  const press =
    `<button type="button" class="ghost stage-own-press" data-stage-own="${list}" aria-expanded="${open}"` +
    `${open ? ` aria-controls="stage-own-${list}"` : ""}>${icon("upload")}Try your own part` +
    `<span class="quiet">${ways}</span></button>`;
  return press + (open ? ownWays(list) : "");
}

/** The way back from the front end's own part to the inverter's, wherever one is chosen. */
function inverterPart(list: string): string {
  if (list !== "front_end" || !app.state.conditions.fe_device) return "";
  return `<p><button type="button" class="ghost stage-back" data-inverter-part>Use the inverter's part</button></p>`;
}

/** One ranked list: its class, its parts, and the way to bring one's own. */
function listBlock(list: string, single: boolean, judged: boolean): string {
  const v = listView(list);
  const alone = !v.rows.length ? inUseAlone(v) : null;
  const rows = (v.rows.length ? v.rows : alone ? [alone] : []).map((r) => row(r, v, judged)).join("");
  const head = single ? "" : `<h3>${escape(LIST_NAME[list] ?? list)}</h3>`;
  const busy = v.asking && v.rows.length ? ' aria-busy="true"' : "";
  // Asked again: the last rows stay, dimmed. Asked first: the room the ranking will take is held.
  const state = v.asking ? (v.rows.length ? " is-stale" : " is-ranking") : "";
  return (
    `<section class="stage-list${state}" data-stage-list="${list}"${busy}>` +
    `${head}${classLine(v, single && !judged)}` +
    (rows ? `<ol class="stage-parts unit-parts" data-stage-parts="${list}">${rows}</ol>` : "") +
    rankingState(v) +
    (judged ? "" : inverterPart(list) + tryOwn(list)) +
    `</section>`
  );
}

/** The Parts step on a stage other than the drive's inverter. */
export function stagePanel(foot = ""): string {
  const chip = chipNow();
  const single = chip.lists.length === 1;
  const lead = single
    ? ""
    : `<p class="lead">The 12 V supply's two sides: its bus side off the bus, and its 12 V side.</p>`;
  const lists = chip.lists.map((list) => listBlock(list, single, false)).join("");
  return (
    `${stageChips()}<h2 tabindex="-1">${escape(chip.name)}</h2>${lead}` +
    `<div class="stage-lists">${lists}</div>${foot}${nextButton(DEVICE)}`
  );
}

/** The press from the answer (a stage's finding, its fold) to the stage on the Parts step. */
export { partsPress };

/** The drive's answer: its front end's parts, where it switches, behind the verdict's gate. */
answerFolds.frontEnd = () => {
  const front = chips().find((c) => c.id === "front_end");
  return front ? `<div class="stage-folds">${stageFold(front, verdictFinal(focused()))}</div>` : "";
};

/** A stage's parts on the answer, under a fold: the same ranking with each part's level, once
 *  the answer is final; nothing is asked until the fold is opened. */
export function stageFold(chip: StageChip, final: boolean): string {
  const id = `stage-parts-${chip.id}`;
  const open = ui.folds.get(id) === true;
  const body = !open
    ? ""
    : final
      ? chip.lists.map((list) => listBlock(list, chip.lists.length === 1, true)).join("") +
        `<p>${partsPress(chip.id, chip.name).trim()}</p>`
      : `<p class="quiet">Shown once the answer is final.</p>`;
  const own = chip.lists.some((l) => ownFor(l).length) ? " · with your parts" : "";
  return (
    `<details class="more stage-fold" data-fold="${id}"${open ? " open" : ""}><summary>${icon("cpu")}` +
    `${escape(chip.name)}<span class="quiet">Parts on this stage${own}</span></summary>${body}</details>`
  );
}
