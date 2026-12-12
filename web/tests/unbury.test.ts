// @vitest-environment happy-dom
// The answer unburied: each key figure opens its analysis, one next action stands under the
// verdict chosen from the checks, and the Design Pack says what it holds and how far its firmware
// is taken. Every press is one the page already had.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, Setup } from "../src/api";
import { api } from "../src/api";
import { wire } from "../src/events";
import { initial } from "../src/state";
import { app, res, ui } from "../src/store";
import { nextAction } from "../src/views/nextaction";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { loadResults } from "../src/views/resultsload";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;
const $ = (s: string) => document.querySelector<HTMLElement>(s);

let wired = false;

beforeEach(async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("fetch", () => new Promise(() => undefined));
  vi.spyOn(api, "cooling").mockReturnValue(new Promise(() => {}));
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  if (!wired) wire();
  wired = true;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(app.state, { devices: ["example"], added: ["example"], lead: "example", reached: 7, focus: "example" });
  Object.assign(app.state, { step: 7, tab: "proposal" });
  const proposal = structuredClone(answers.proposal) as { candidates: { id: string }[] };
  proposal.candidates = proposal.candidates.filter((c) => c.id === "example");
  Object.assign(res, { stage: answers.stage.stage, advice: answers.stage.advice, proposal, cycle: answers.cycle });
  Object.assign(res, { grid: answers.map, capable: answers.capability, fit: answers.fit });
  res.presets = { key: "k", list: answers.loads.loads as never };
  res.blocked = res.fault = res.waiting = null;
  res.stale = false;
  ui.notes.clear();
  await loadResults();
});

const shown = () => (res.proposal as unknown as { candidates: Candidate[] }).candidates[0];

describe("the answer's key figures", () => {
  it("open their analysis: the loss by period, the junction's temperature, each a press to its tab", () => {
    renderPanel();
    const opens = [...document.querySelectorAll<HTMLElement>("#panel .readout .figure-open")];
    const tabs = opens.map((b) => b.dataset.tab);
    expect(tabs).toContain("losses");
    expect(tabs).toContain("motion");
    // The loss opens the losses tab.
    opens.find((b) => b.dataset.tab === "losses")!.click();
    expect(app.state.tab).toBe("losses");
  });

  it("do not open the tab they are on", () => {
    // The junction heads the answer on every tab: on the motion's own, it does not open it again.
    renderPanel();
    expect($('#panel .hero-figure .figure-open[data-tab="motion"]')).not.toBeNull();
    app.state.tab = "motion";
    renderPanel();
    expect($('#panel .hero-figure .figure-open[data-tab="motion"]')).toBeNull();
  });
});

describe("the one next action under the verdict", () => {
  const withChecks = (checks: Candidate["checks"], level: Candidate["level"] = "caution"): Candidate => ({
    ...shown(),
    level,
    checks,
  });

  it("is the box of the figure the first change is about, a fail before a caution", () => {
    const c = withChecks([
      { level: "caution", topic: "temperature", message: "Hot: near its rating." },
      { level: "fail", topic: "voltage", message: "Overshoot above the rating: slow the edge.", field: "rg_on" },
    ]);
    const next = nextAction(c);
    expect(next).toContain('data-to-figure="rg_on"');
    expect(next).toContain("voltage");
  });

  it("is the switching event for an overshoot with no box, the temperature for heat", () => {
    expect(
      nextAction(withChecks([{ level: "caution", topic: "voltage", message: "Overshoot near its rating." }])),
    ).toContain("data-event-show");
    expect(nextAction(withChecks([{ level: "caution", topic: "temperature", message: "Hot." }]))).toContain(
      'data-tab="motion"',
    );
  });

  it("is none where every check passes: the foot's primary is the one way to the lab", () => {
    expect(nextAction(withChecks([], "ok"))).toBe("");
    Object.assign(shown(), { level: "ok", checks: [] });
    renderPanel();
    expect($("#panel .verdict-head .next-action")).toBeNull();
    expect([...document.querySelectorAll("#panel [data-control-rail]")].map((e) => e.className)).toEqual(["primary"]);
  });
});

describe("the Design Pack card", () => {
  it("names what it holds without a press, and how far its firmware is taken", () => {
    renderPanel();
    const lead = $("#pack-place-lead")!.textContent;
    for (const name of ["Datasheet", "Parts", "Board", "Bench", "Control", "Provenance"]) expect(lead).toContain(name);
    const firmware = $("#pack-place .pack-firmware")!.textContent;
    expect(firmware).toMatch(/generated.*checked in simulation.*run on the emulated target/);
    expect(firmware).toContain("no real board yet");
  });
});
