// An application's common practice, block by block: each row one line (the block, what such
// products use), the why folded under it, so the card reads at a glance and loses nothing. One
// list for the drives' card (views/firstrun.ts) and the energy unit's (unit/line.ts).

import { escape, sentence } from "../format";

/** One block of the practice: its name, what is usual, and why. */
interface PracticeRow {
  name: string;
  what: string;
  why: string;
}

/** The practice as a list of folds: the summary is the row's one line, the why its body. */
export function practiceList(rows: PracticeRow[], extra = ""): string {
  const row = (r: PracticeRow) =>
    `<details class="practice-row"><summary><span class="practice-name">${escape(r.name)}</span>` +
    `<span class="practice-what">${escape(sentence(r.what))}</span></summary>` +
    `<p class="practice-why">${escape(sentence(r.why).replace(/\.?$/, "."))}</p></details>`;
  return `<div class="practice${extra ? ` ${extra}` : ""}">${rows.map(row).join("")}</div>`;
}
