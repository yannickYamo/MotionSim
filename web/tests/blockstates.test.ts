// @vitest-environment happy-dom
// Each block of the design judged on its own checks (D401): "Undecided" only where the data cannot
// decide, never for "not worked out on this screen yet". The switch on its part's current, voltage
// and junction temperature; the motor on its reach, its current's ripple and its back-EMF; the
// control proposed for the motor, a decision. The door, the chip on the drawing and the answer agree.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { Refused } from "../src/api";
import type { Candidate, Check, Cycle, PathAnswer, Proposal, Setup } from "../src/api";
import { initial } from "../src/state";
import { DESIGN } from "../src/steps";
import { app, pointJudged, res } from "../src/store";
import { controlState, inverterState, motorState } from "../src/views/doorsetup";
import { controlRow, motorRow, switchRow } from "../src/views/blockdoors";
import { doorStates } from "../src/model/input";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const answers = fixture("answers");
const A = { stages: [], drawn: { i_rms: 1, i_peak: 1, from: "" }, link_usual: {}, assumed: [], level: "ok" };
const path = A as unknown as PathAnswer;

/** The fixture's part at the design point, with one check put at a level. */
function judged(topic?: string, level: Check["level"] = "caution"): void {
  const proposal = structuredClone(answers.proposal) as Proposal;
  const c = proposal.candidates.find((x) => x.id === "example-mosfet") as Candidate;
  for (const x of c.checks) if (x.topic === topic) Object.assign(x, { level, message: `${topic} is off` });
  c.level = topic ? level : "ok";
  res.proposal = proposal;
}

const cycleWith = (checks: Check[]): Cycle => ({ ...(answers.cycle as Cycle), checks });

beforeEach(() => {
  app.setup = fixture("setup") as Setup;
  app.state = initial(app.setup);
  app.state.devices = ["example-mosfet"];
  app.state.focus = "example-mosfet";
  app.state.step = DESIGN;
  app.state.reached = DESIGN;
});
afterEach(() => {
  res.proposal = null;
  res.cycle = null;
});

describe("every block judged on its own checks", () => {
  it("asks the part's design point from the design on, not only once the answer is asked", () => {
    // The old gate was the load's step: on the design the switch read "Judged with the answer".
    expect(pointJudged()).toBe(true);
  });

  it("before the motion is run, says what is checked so far: never Passes, never Undecided (D409)", () => {
    judged();
    const rows = [switchRow(path), motorRow(path), controlRow(true)];
    for (const row of rows) {
      expect(row.tone).toBe("soon");
      expect(row.stateWord).not.toBe("Passes");
      expect(row.why).toContain("The motion is run with the answer.");
    }
    expect(rows.map((r) => r.stateWord)).toEqual([
      "Holds at the design point",
      "Reaches the design point",
      "Proposed for this motor",
    ]);
  });

  it("once the motion is followed, gives each of the three its verdict", () => {
    judged();
    res.cycle = cycleWith([]);
    expect(inverterState()).toMatchObject({ tone: "ok", word: "Passes" });
    expect(motorState()).toMatchObject({ tone: "ok", word: "Passes", why: "It follows the motion." });
    expect(controlState(true)).toMatchObject({ tone: "ok", word: "Passes" });
  });

  it("holds a line blank, never Undecided, while the design is worked out", () => {
    expect(switchRow(path).tone).toBe("");
    expect(motorRow(path).tone).toBe("");
    expect(controlRow(false).tone).toBeFalsy();
    judged();
    expect(motorRow(null).tone).toBe("");
  });

  it("gives each check to the block it is of: the motor's ripple is the motor's, not the switch's", () => {
    judged("ripple");
    expect(motorState()!.tone).toBe("caution");
    expect(motorState()!.why).toBe("Ripple is off");
    expect(inverterState()!.tone).toBe("soon");
    judged("temperature", "fail");
    expect(inverterState()!.tone).toBe("fail");
    expect(motorState()!.tone).toBe("soon");
  });

  it("says Undecided only where the data leaves a check open, and why", () => {
    judged("current", "undecided");
    const st = inverterState()!;
    expect(st.word).toBe("Undecided");
    expect(st.why).toBe("Current is off");
  });

  it("over the motion: a fail fails its own block; a caution tints it as the answer's design action, word kept", () => {
    judged();
    res.cycle = cycleWith([{ level: "fail", topic: "motion", message: "the motor cannot follow it" }]);
    expect(motorState()).toMatchObject({ tone: "fail", why: "Over the motion: the motor cannot follow it" });
    expect(inverterState()!.tone).toBe("ok");
    expect(controlState(true)!.tone).toBe("caution");
    res.cycle = cycleWith([{ level: "caution", topic: "ripple", message: "ripple is high at light load" }]);
    // The answer says "Passes · 1 design action": the block says Passes, tinted as a design action.
    expect(motorState()).toMatchObject({
      tone: "caution",
      word: "Passes",
      why: "Over the motion: ripple is high at light load",
    });
    expect(inverterState()!.tone).toBe("ok");
    res.cycle = cycleWith([{ level: "caution", topic: "temperature", message: "Tj reaches 141 °C" }]);
    expect(inverterState()).toMatchObject({
      tone: "caution",
      word: "Passes",
      why: "Over the motion: Tj reaches 141 °C",
    });
    res.cycle = new Refused("the motor cannot reach 9000 rpm", "", "motion");
    expect(motorState()!.tone).toBe("fail");
  });

  it("the chips on the drawing say what the doors say", () => {
    judged("ripple");
    const chips = doorStates();
    const m = motorState()!;
    const inv = inverterState()!;
    expect(chips.motor).toEqual({ level: m.tone, why: m.why, word: m.word });
    expect(chips.inverter).toEqual({ level: inv.tone, why: inv.why, word: inv.word });
  });

  it("a caution over the motion: the chip says Passes in the caution's tint, as the answer does", async () => {
    judged();
    res.cycle = cycleWith([{ level: "caution", topic: "ripple", message: "ripple is high at light load" }]);
    const { chromeMarkup } = await import("../src/model/chrome");
    const states = doorStates();
    expect(states.motor).toMatchObject({ level: "caution", word: "Passes" });
    const html = chromeMarkup({
      level: "board",
      door: null,
      product: "Robot joint",
      doors: ["motor"],
      states,
      hasSchematic: false,
      canSetUp: true,
      onBoard: true,
    });
    expect(html).toContain('<span class="model-state caution">Passes</span>');
    expect(html).not.toContain("Needs a change");
  });
});
