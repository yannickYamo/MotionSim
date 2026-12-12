// The lab plan: the bench tests the verdict asks for, in the order a board is brought up. Each is one
// row (what to measure, and in a word why it comes where it does) with its operating points, instrument,
// prediction, limits and hazards one press away. The order is the engine's; nothing here says
// a test can be left out.

import type { LabPlan, LabTest } from "../../api";
import { escape, sentence } from "../../format";
import { focused, res, verdictOf } from "../../store";
import { recRow, whenAnswered } from "../html";
import { notReady } from "./ready";

const said = (label: string, text: string): string => `<b>${label}</b> ${escape(sentence(text))}.`;

function testRow(test: LabTest, n: number): string {
  const lines = [
    said("Why", test.why),
    ...test.removes.map((t) => said("Removes", t)),
    ...test.points.map((t) => said("Run at", t)),
    said("Instrument", test.instrument),
    ...(test.predicted ? [said("Predicted", test.predicted)] : []),
    ...test.stop.map((t) => said("Limit", t)),
    ...test.hazards.map((t) => said("Hazard", t)),
    said("Then", test.then),
  ];
  return recRow(`lab-${test.id}`, `${n}. ${escape(test.title)}`, escape(sentence(test.rank)), lines);
}

/** The plan in one line at the bench's place: how many tests, and the one the verdict leans on most.
 *  With several parts on the page it names the one the plan is for. */
export function labLead(): string {
  const plan = res.lab;
  if (!plan || !("tests" in plan) || !plan.tests.length) return "";
  // A design the motion rules out has nothing to take to the bench yet.
  const followed = focused();
  if (followed && verdictOf(followed).level === "fail") return "";
  const see = `<button type="button" class="link" data-lab-plan>See the lab plan</button>`;
  const most = plan.tests.find((t) => t.id === plan.most);
  const lower = (title: string): string => title[0].toLowerCase() + title.slice(1);
  const which = most
    ? `the verdict leans most on ${escape(lower(most.title))}`
    : `the first is ${escape(lower(plan.tests[0].title))}`;
  const count = `${plan.tests.length} measurement${plan.tests.length === 1 ? "" : "s"}`;
  const whose = (res.proposal?.candidates.length ?? 1) > 1 ? ` for ${escape(plan.device)}` : "";
  return `<p class="quiet small lab-lead"><b>The lab plan.</b> ${count}${whose}; ${which}. ${see}</p>`;
}

export function labTab(): string {
  if (!focused()?.result) return notReady();
  return whenAnswered<LabPlan>("labplan", res.lab, "Putting the bench tests in order.", (plan) => {
    if (!plan.tests.length) return `<p class="quiet">${escape(sentence(plan.lead))}</p>`;
    const about =
      `<p class="quiet">In the order a board is brought up. Each row opens on its points, instrument, ` +
      `prediction and limits. The saved report (.md) carries the same plan for the bench.</p>`;
    const note = `<p class="quiet small">${escape(plan.note)}</p>`;
    return `${about}\n${plan.tests.map((t, k) => testRow(t, k + 1)).join("")}${note}`;
  });
}
