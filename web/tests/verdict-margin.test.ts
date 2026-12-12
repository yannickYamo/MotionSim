// The verdict and the load margin under it never disagree: a part that carries less than the usual
// load of its application does not pass, and the line under the word says why.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, LoadProposal, Proposal, Setup } from "../src/api";
import { initial } from "../src/state";
import { RESULTS } from "../src/steps";
import { app, res } from "../src/store";

const margin = vi.hoisted((): { answer: unknown } => ({ answer: null }));
vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  return { ...real, api: { ...real.api, mode: () => "server", keeps: () => true } };
});
vi.mock("../src/engine/proposed", async (original) => {
  const real = await original<typeof import("../src/engine/proposed")>();
  const now = () =>
    margin.answer === null ? null : { key: "", application: "drum", at: 0, probes: [], answer: margin.answer };
  return { ...real, proposalNow: now };
});

import { Refused } from "../src/api";
import { marginShort, wordsOf } from "../src/views/verdictline";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;

function onePart(): Candidate {
  const proposal = structuredClone(answers.proposal) as unknown as Proposal;
  const id = proposal.candidates[0].id;
  proposal.candidates = proposal.candidates.filter((c) => c.id === id);
  Object.assign(app.state, { devices: [id], added: [id], lead: id, focus: id, step: RESULTS, reached: RESULTS });
  Object.assign(res, { stage: answers.stage.stage, advice: null, proposal, cycle: answers.cycle });
  return proposal.candidates[0];
}

const carried = (scale: number): LoadProposal =>
  ({
    application: "drum",
    label: "Washing machine",
    scale,
    open: false,
    binding: { limit: "braking", words: "the braking check", check: "braking", level: "fail", scale: scale * 1.02 },
    figures: { tj_peak: 80, tj_top: 85, tj_max: 150 },
  }) as unknown as LoadProposal;

beforeEach(() => {
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  res.blocked = res.fault = res.waiting = null;
  margin.answer = null;
});

describe("the verdict beside the load margin", () => {
  it("passes at one or more times the usual load, and needs a change under it", () => {
    const c = onePart();
    expect(wordsOf(c).word).toBe("Passes");
    margin.answer = carried(1.47);
    expect(wordsOf(c).word).toBe("Passes");
    expect(marginShort(c)).toBeNull();
    margin.answer = carried(0.791);
    expect(wordsOf(c).word).toBe("Needs a change");
    expect(marginShort(c)).toBe("it carries up to 0.791× the usual washing machine load, limited by the braking check");
    // No load of the kind at all is a margin under one; one the data leaves open is not.
    margin.answer = new Refused("no load of this kind passes on this design, even at 0.05 times the usual one", "", "");
    expect(wordsOf(c).word).toBe("Needs a change");
    margin.answer = new Refused("no load can be proposed while the data leaves this design undecided", "", "");
    expect(wordsOf(c).word).toBe("Passes");
  });

  it("says nothing of a margin on a load of the user's own", () => {
    const c = onePart();
    margin.answer = carried(0.791);
    app.state.loadTouched = true;
    expect(marginShort(c)).toBeNull();
    expect(wordsOf(c).word).toBe("Passes");
  });
});
