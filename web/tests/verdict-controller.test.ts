// The answer's verdict and the design's blocks never disagree: a Controller block whose step does not
// fit counts as a design action and is named after the verdict's word; one close to the limit leaves
// the answer undecided.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, Proposal, Setup } from "../src/api";
import { initial } from "../src/state";
import { RESULTS } from "../src/steps";
import { app, res } from "../src/store";

const judged = vi.hoisted(() => ({ now: null as null | { level: "ok" | "caution" | "undecided"; why: string } }));
vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  return { ...real, api: { ...real.api, mode: () => "server", keeps: () => true } };
});

import { verdictSaid, wordsOf } from "../src/views/verdictline";
import { judgedController } from "../src/judgedcontroller";

judgedController.now = () => judged.now;

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;

function onePart(id = "example"): Candidate {
  const proposal = structuredClone(answers.proposal) as unknown as Proposal;
  proposal.candidates = proposal.candidates.filter((c) => c.id === id);
  Object.assign(app.state, { devices: [id], added: [id], lead: id, focus: id, step: RESULTS, reached: RESULTS });
  Object.assign(res, { stage: answers.stage.stage, advice: null, proposal, cycle: answers.cycle });
  return proposal.candidates[0];
}

beforeEach(() => {
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  res.blocked = res.fault = res.waiting = null;
  judged.now = null;
});

describe("the verdict beside the Controller block", () => {
  it("counts a controller that does not fit and names it; one close to the limit leaves it undecided", () => {
    const c = onePart();
    const before = wordsOf(c);
    judged.now = { level: "ok", why: "CPU load measured, 19.4 % of its period" };
    expect(verdictSaid(c)).not.toContain("controller");
    judged.now = { level: "caution", why: "CPU load measured, 94.6 % of its period: does not fit" };
    const after = wordsOf(c);
    expect(after.text).not.toBe(before.text);
    expect(verdictSaid(c)).toContain("the controller: CPU load measured, 94.6 % of its period: does not fit");
    judged.now = { level: "undecided", why: "CPU load estimated 70 % to 90 % of its period" };
    expect(wordsOf(c).state).toBe("undecided");
  });
});
