// @vitest-environment happy-dom
// One figure, one way of saying it: the headline is of the design the page shows, the Limits
// tab gives the gate drive and the capacitor the motion asks for, and a part says where its
// model came from.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, Cycle, Setup } from "../src/api";
import { api } from "../src/api";
import { initial } from "../src/state";
import { app, res, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { reviewBlock } from "../src/views/review";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.spyOn(api, "cooling").mockReturnValue(new Promise(() => {}));
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(ui, { firstRun: false, yourPart: false, recommend: false, review: null });
  res.proposal = structuredClone(answers.proposal) as unknown as typeof res.proposal;
  res.cycle = structuredClone(answers.cycle) as never;
  res.advised = structuredClone(answers.recommend.items) as never;
  const ids = res.proposal!.candidates.map((c) => c.id);
  Object.assign(app.state, { step: 4, reached: 4, tab: "proposal", devices: ids, added: ids, lead: ids[0] });
});

const text = (selector: string) => document.querySelector(selector)?.textContent?.replace(/\s+/g, " ") ?? "";

describe("the headline among several parts", () => {
  it("is of the design the page shows, by name, and not of the first in the ranking", () => {
    const [first, second] = res.proposal!.candidates;
    Object.assign(app.state, { focus: second.id, focusPicked: true });
    renderPanel();
    expect(text("#panel .verdict-line")).toContain(`${second.name}: `);
    expect(text("#panel .verdict-line")).not.toContain(`${first.name}: `);
    Object.assign(app.state, { focus: first.id });
    renderPanel(true);
    expect(text("#panel .verdict-line")).toContain(`${first.name}: `);
  });
});

describe("the Limits tab's starting values", () => {
  const onLimits = (change: (c: Candidate, m: Cycle) => void) => {
    const c = res.proposal!.candidates[0];
    Object.assign(app.state, { devices: [c.id], added: [c.id], focus: c.id, tab: "limits" });
    res.proposal!.candidates = [c];
    change(c, res.cycle as unknown as Cycle);
    renderPanel();
    return text("#tab-body");
  };
  it("gives the turn-off resistor and the dead time the motion was judged with, where they are larger", () => {
    const said = onLimits((c, m) => {
      c.gate = { ...c.gate, kind: "chosen", rg_on: 8.2, rg_off: 47, v_drive: 12 };
      m.gate = { rg_off: 59, t_dead: 4.6e-7 };
    });
    expect(said).toContain("8.2 Ω on, 59 Ω off");
    expect(said).toContain("Sized for the motion's peak current");
    expect(said).not.toContain("47 Ω off");
  });
  it("keeps the design point's own where the motion asks no more", () => {
    const said = onLimits((c, m) => {
      c.gate = { ...c.gate, kind: "chosen", rg_on: 8.2, rg_off: 47, v_drive: 12 };
      m.gate = { rg_off: 47, t_dead: 3.8e-7 };
    });
    expect(said).toContain("8.2 Ω on, 47 Ω off");
    expect(said).not.toContain("Sized for the motion's peak current");
  });
  it("asks no link capacitance for the braking of a drive on a battery", () => {
    const braking = "to take the braking energy";
    expect(onLimits((_, m) => (m.summary.c_needed = 0.014))).toContain(braking);
    app.state.supply = "battery";
    expect(onLimits((_, m) => (m.summary.c_needed = 0.014))).not.toContain(braking);
  });
  it("says the peak current the checks hold against the ratings, with this part in the stage", () => {
    const said = onLimits((c) => {
      c.i_peak = 1.67;
      c.link = { capacitor_rms: 0.5, ripple_pp: 0.1 };
    });
    expect(said).toContain("A switch turns off up to 1.72 A");
  });
});

describe("what a part's model rests on", () => {
  const open = (id: string) => {
    ui.review = { id, data: { reading: null, conduction: null } as never, failed: "" };
    return reviewBlock();
  };
  it("says a typed part was typed in, and a made-up one is made up", () => {
    const made = app.setup.devices.find((d) => d.example)!;
    expect(open(made.id)).toContain("This is a made-up part");
    app.state.typedOf = { [made.id]: { kind: "mosfet" } };
    expect(open(made.id)).toContain("typed in from a few datasheet figures");
    expect(open(made.id)).not.toContain("came as a device file");
  });
});
