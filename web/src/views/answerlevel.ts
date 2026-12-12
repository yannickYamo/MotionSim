// The answer read at the user's pace: the verdict and one figure first (level 0), a press for
// its reason and the change that fixes it (level 1), another for every tab (level 2). Nothing is
// taken off the page: what is deeper is kept, unseen, until it is asked for.

import { icon } from "../icons";
import { app, ui } from "../store";
import "./answer.css";

export type Level = 0 | 1 | 2;

/** How deep the answer stands: a tab other than the verdict's is read at the deepest level. */
export const answerLevel = (): Level => (app.state.tab !== "proposal" ? 2 : ui.answerLevel);

/** Open the answer to a level at least; never shut it by a press elsewhere. */
export function openTo(level: Level): void {
  if (ui.answerLevel < level) ui.answerLevel = level;
}

const WORDS: Record<1 | 2, [string, string]> = {
  1: ["Why, and what changes it", "Hide the reason"],
  2: ["Losses, motion and limits", "Hide the tabs"],
};

/** The press that opens the next level, or shuts the one it opened. */
export function levelPress(level: 1 | 2, controls: string): string {
  const open = answerLevel() >= level;
  // A tab other than the verdict's holds the answer open: the tabs are not hidden under it.
  if (level === 2 && open && app.state.tab !== "proposal") return "";
  const [show, hide] = WORDS[level];
  return (
    `<button type="button" class="level-press" data-answer-level="${level}" aria-expanded="${open}" ` +
    `aria-controls="${controls}">${open ? hide : show}${icon("chevron-down")}</button>`
  );
}

/** The level a press asks for: its own, or the one under it where it is open already. */
export function pressLevel(level: 1 | 2): Level {
  return answerLevel() >= level ? ((level - 1) as Level) : level;
}

/** Whether an element of the given level is shown now. */
export const shownAt = (level: Level): string => (answerLevel() >= level ? "" : " hidden");
