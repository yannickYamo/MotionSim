// @vitest-environment happy-dom
// The bench day twinned on the page: the answer first (how many fail, the first one's fix in one
// press), the bench's figures set in place in their shown unit and sent in SI, each test's trace
// as the scope shows it beside the ideal and its band, and every word from the server escaped.
import { afterEach, describe, expect, it } from "vitest";
import type { BenchFail, BenchPlan, BenchTest } from "../src/api";
import { benchSet } from "../src/bench/set";
import { benchFigure, useBenchFix } from "../src/bench/presses";
import { benchSection, equipmentLines, fixPress, traceChart } from "../src/bench/view";
import { res } from "../src/store";

const fail: BenchFail = {
  test: "no_load",
  item: "supply",
  figure: "i_limit",
  have: 50,
  needed: 56.1,
  said: "the supply current-limits at the start: its limit is 50 A, the start asks <b>56.1 A</b>",
  fix: "set the bench supply's current limit to 60 A",
  set: { "supply.i_limit": 60 },
};
const test = (id: string, fails: BenchFail[]): BenchTest => ({
  id,
  stage: "drive",
  title: `The ${id}`,
  mode: { id: "full", said: "the full drive" },
  setup: { equipment: ["supply"], settings: ["the supply at 48 V"], connections: ["the probe on the phase"] },
  trace: {
    quantity: "Voltage",
    unit: "V",
    band_from: "loop inductance ±30%",
    t: [0, 1e-6, 2e-6],
    ideal: [0, 78.5, 48],
    scope_t: [0, 1e-6, 2e-6],
    scope: [0, 75.3, 48],
    low_t: [0, 2e-6],
    low: [0, 45],
    high_t: [0, 2e-6],
    high: [0, 85],
    ideal_peak: 78.5,
    scope_peak: 75.3,
  },
  points: [],
  stops: [{ instrument: "scope", measure: "peak", limit: 90, unit: "V", said: "stop if the peak passes 90 V" }],
  fails,
});
const plan = (): BenchPlan => ({
  equipment: [
    {
      id: "supply",
      kind: "supply",
      name: "bench supply",
      use: "feeds the link",
      figures: [
        { name: "i_limit", label: "current limit", value: 50, unit: "A", shown: "A", factor: 1, given: false },
        { name: "r_out", label: "output resistance", value: 0.02, unit: "Ω", shown: "mΩ", factor: 0.001, given: true },
      ],
    },
  ],
  tests: [test("double_pulse", []), test("no_load", [fail])],
  fails: [fail],
  lead: "The rehearsal ran the bench day's 2 tests on this bench: 1 would fail there, first The no_load.",
  note: "Twinned, not measured.",
});

afterEach(() => {
  res.bench = res.benchWas = null;
  for (const k of Object.keys(benchSet)) delete benchSet[k];
  document.body.innerHTML = "";
});

describe("the bench day on the page", () => {
  it("leads with what fails and its fix in one press, then the tests in order", () => {
    res.bench = plan();
    const html = benchSection();
    expect(html.indexOf("1 would fail there")).toBeLessThan(html.indexOf("1. The double_pulse"));
    expect(html.indexOf("1. The double_pulse")).toBeLessThan(html.indexOf("2. The no_load"));
    expect(html).toContain('data-bench-use="supply.i_limit=60"');
    expect(html).toContain("data-bench-script");
    expect(html).toContain("fails on this bench (1)");
    expect(html).toContain("passes on this bench");
    expect(html).toContain("<b>Stop</b> if the peak passes 90 V.");
    // What the server says is shown as words, never as markup.
    expect(html).not.toContain("<b>56.1 A</b>");
  });

  it("draws the trace as the scope shows it beside the ideal, between its band's edges", () => {
    const html = traceChart(plan().tests[0].trace!, "Double pulse");
    expect(html).toContain("<svg");
    expect(html).toContain("as the scope shows it, peak 75.3 V");
    expect(html).toContain("ideal, peak 78.5 V");
    expect(html).toContain("band: loop inductance ±30%");
  });

  it("shows each figure in its own unit and marks the user's own", () => {
    const html = equipmentLines(plan().equipment);
    expect(html).toContain('data-bench-figure="supply.r_out" data-factor="0.001" value="20"');
    expect(html).toContain("(yours)");
  });

  it("a test the twin could not run says so, and is not said to pass", () => {
    res.bench = { ...plan(), tests: [{ ...test("load_step", []), trace: null, untwinned: "no speed command" }] };
    const row = benchSection();
    expect(row).toContain("not twinned");
    expect(row).not.toContain("passes on this bench");
    expect(row).not.toContain("<b>Set</b>");
  });

  it("a test whose simulation could not be made shows why and what its equipment fails, and never passes", () => {
    const settings = ["not twinned: the switch does not switch here", "raise the gate drive", "the link at 48 V"];
    const pulse = { ...test("double_pulse", []), trace: null, untwinned: "the switch does not switch here" };
    const short = { ...pulse, setup: { ...pulse.setup, settings }, fails: [{ ...fail, test: "double_pulse" }] };
    for (const one of [{ ...pulse, setup: { ...pulse.setup, settings } }, short]) {
      res.bench = { ...plan(), tests: [one], fails: one.fails };
      const row = benchSection();
      expect(row).toContain("not twinned");
      expect(row).toContain("<b>Not twinned.</b> The switch does not switch here. Raise the gate drive");
      expect(row).not.toMatch(/passes on this bench|is-fail/);
      expect(row.includes("<b>Fails.</b>")).toBe(one.fails.length > 0);
    }
  });

  it("a fix without a lever is said, not pressed", () => {
    expect(fixPress({ ...fail, set: null })).not.toContain("<button");
  });

  it("a fix pressed and a figure typed are set in SI and ask the plan again", () => {
    res.bench = plan();
    const press = document.createElement("button");
    press.dataset.benchUse = "supply.i_limit=60";
    useBenchFix(press);
    expect(benchSet["supply.i_limit"]).toBe(60);
    expect(res.bench).toBeNull();

    const box = document.createElement("input");
    box.dataset.benchFigure = "supply.r_out";
    box.dataset.factor = "0.001";
    box.value = "5";
    benchFigure(box);
    expect(benchSet["supply.r_out"]).toBeCloseTo(0.005);
    box.value = "-1";
    benchFigure(box);
    expect(benchSet["supply.r_out"]).toBeCloseTo(0.005);
  });

  it("keeps the last bench day in place, marked stale, while it runs again on a figure just set", () => {
    res.bench = plan();
    const before = benchSection();
    const press = document.createElement("button");
    press.dataset.benchUse = "supply.i_limit=60";
    useBenchFix(press);
    const during = benchSection();
    expect(during).toContain('class="bench is-stale" aria-busy="true"');
    expect(during).toContain("Rehearsing your first bench day.");
    expect(during).toContain('data-bench-figure="supply.i_limit"'); // the box in hand is still there
    expect(before).not.toContain("is-stale");
  });
});
