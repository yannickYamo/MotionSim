// A state on the answer, never colour alone: the whole row or box is tinted by its state, and
// carries its word and its reason. One set of words for every row of the answer: a check, a
// stage of the power path, a test on the bench.

import { escape } from "../format";
import { icon } from "../icons";

export type StateLevel = "ok" | "caution" | "undecided" | "fail";

/** The word of each state, said beside its tint. */
export const STATE_WORD: Record<StateLevel, string> = {
  ok: "Passes",
  caution: "Caution",
  undecided: "Undecided",
  fail: "Fails",
};

const MARK: Record<StateLevel, string> = {
  ok: "circle-check",
  caution: "alert-triangle",
  undecided: "help-circle",
  fail: "circle-x",
};

/** A level as one of the four states: anything else asks for a look, as a caution does. */
export const stateOf = (level: string | undefined): StateLevel =>
  level === "ok" || level === "fail" || level === "undecided" ? level : "caution";

/** The state's mark and word, as the head of a row. `word` replaces the state's own word. */
export function stateWord(level: string | undefined, word = ""): string {
  const s = stateOf(level);
  return `<span class="state-word">${icon(MARK[s])}${escape(word || STATE_WORD[s])}</span>`;
}

/** The class that tints a whole row or box by its state. */
export const stateClass = (level: string | undefined): string => `state-row state-${stateOf(level)}`;

/** One row: tinted by its state, its word, what it is of, and its reason (markup, escaped). */
export function stateRow(level: string | undefined, title: string, reason: string, word = "", extra = ""): string {
  const what = title ? `<b>${escape(title)}</b> ` : "";
  const said = `<span class="state-said">${what}${reason}</span>`;
  return `<li class="${stateClass(level)}">${stateWord(level, word)}${said}${extra}</li>`;
}
