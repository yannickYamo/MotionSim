// @vitest-environment happy-dom
// The lab plan on the page: one row per bench test in the engine's order, the verdict's one
// line naming the test it leans on most, and every word from the server escaped.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { LabPlan, LabTest, Setup } from "../src/api";
import { initial } from "../src/state";
import { app, res } from "../src/store";
import { labLead, labTab } from "../src/views/tabs/lab";

const test = (id: string, title: string, rank: string): LabTest => ({
  id,
  title,
  rank,
  why: "the verdict rests on a figure estimated here",
  removes: ["switching loss <b>estimated</b>"],
  points: ["link voltage in steps: 24 V, 36 V, 48 V"],
  instrument: "a probe",
  predicted: null,
  stop: ["never above 40 A"],
  hazards: ["the link holds charge"],
  then: "give the measured figure",
});
const plan = (): LabPlan => ({
  device: "a <i>part</i>",
  tests: [
    test("dead_time", "Dead time as the board makes it", "estimated"),
    test("gate", "The gate held off", "design action"),
  ],
  most: "gate",
  lead: "2 tests for a part.",
  note: "It does not say that a test can be skipped.",
});

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));

beforeEach(() => {
  app.setup = fixture("setup") as Setup;
  app.state = initial(app.setup);
  app.state.devices = ["example-mosfet"];
  app.state.focus = "example-mosfet";
  res.proposal = fixture("answers").proposal as typeof res.proposal;
});
afterEach(() => {
  res.proposal = null;
  res.lab = null;
});

describe("the lab plan on the page", () => {
  it("is one row per test, numbered in the engine's order, the rank in a word", () => {
    res.lab = plan();
    document.body.innerHTML = labTab();
    const rows = [...document.querySelectorAll('[data-fold^="lab-"] summary')].map((r) => r.textContent);
    expect(rows.length).toBe(2);
    expect(rows[0]).toContain("1. Dead time as the board makes it");
    expect(rows[1]).toContain("2. The gate held off");
    expect(rows[1]).toContain("Design action");
    expect(document.body.textContent).toContain("Never above 40 A");
    expect(document.body.textContent).toContain("can be skipped");
  });
  it("never lets a server word become markup", () => {
    res.lab = plan();
    document.body.innerHTML = labTab() + labLead();
    expect(document.querySelector("[data-fold] b:not(:first-child) b, [data-fold] i")).toBeNull();
    expect(document.body.textContent).toContain("<b>estimated</b>");
  });
  it("says at the bench how many measurements and which one the verdict leans on most", () => {
    res.lab = plan();
    document.body.innerHTML = labLead();
    const lead = document.querySelector(".lab-lead")!;
    expect(lead.textContent).toContain("2 measurements");
    expect(lead.textContent).toContain("leans most on the gate held off");
    expect(lead.querySelector("button[data-lab-plan]")).not.toBeNull();
  });
  it("names the first test where none is flagged, and says nothing with no plan or no test", () => {
    expect(labLead()).toBe("");
    res.lab = { ...plan(), most: null };
    document.body.innerHTML = labLead();
    expect(document.body.textContent).toContain("the first is dead time as the board makes it");
    res.lab = { ...plan(), tests: [], most: null };
    expect(labLead()).toBe("");
  });
});
