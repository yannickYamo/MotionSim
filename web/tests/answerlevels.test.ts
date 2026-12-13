// @vitest-environment happy-dom
// The answer at the user's pace: the verdict in a box tinted by its state with its word, its
// reason and one figure; its reason and what changes it a press under it; every tab a press
// further. Then the journey's end: the bench, its failing tests first with their fixes, and the
// Design Pack, what it holds and for whom, taken in one press.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BenchFail, BenchPlan, BenchTest, Setup } from "../src/api";
import { api } from "../src/api";
import { openLevel } from "../src/events/verdictpresses";
import { initial } from "../src/state";
import { app, res, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { loadResults } from "../src/views/resultsload";

// The engine is not asked here: what a level shows is drawn from the answers already in.
vi.mock("../src/engine/deep", () => ({ deep: () => Promise.resolve() }));

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const shown = (el: Element | null) => !!el && !el.closest("[hidden]");

beforeEach(async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.spyOn(api, "cooling").mockReturnValue(new Promise(() => {}));
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(app.state, {
    devices: ["example"],
    added: ["example"],
    lead: "example",
    reached: 7,
    focus: "example",
    step: 7,
    tab: "proposal",
  });
  const proposal = structuredClone(answers.proposal) as { candidates: { id: string }[] };
  proposal.candidates = proposal.candidates.filter((c) => c.id === "example");
  Object.assign(res, { stage: answers.stage.stage, advice: answers.stage.advice, proposal, cycle: answers.cycle });
  res.presets = { key: "k", list: answers.loads.loads as never };
  res.blocked = res.fault = res.waiting = null;
  res.bench = null;
  res.benchWas = null;
  res.stale = false;
  ui.answerLevel = 0;
  await loadResults();
});

describe("the answer, level by level", () => {
  it("shows at level 0 the verdict, its reason and one figure, and nothing deeper", () => {
    renderPanel();
    const box = $("#panel .verdict-head.answer-box")!;
    expect(box).not.toBeNull();
    const figures = [...document.querySelectorAll("#panel .figure")].filter(shown);
    expect(figures).toHaveLength(1);
    expect(box.contains(figures[0])).toBe(true);
    expect(box.querySelector(".first-line")!.textContent.trim().length).toBeGreaterThan(0);
    expect($("#answer-depth")!.hidden).toBe(true);
    expect(shown($("#panel [role=tablist]"))).toBe(false);
    const press = box.querySelector<HTMLButtonElement>("[data-answer-level='1']")!;
    expect(press.getAttribute("aria-expanded")).toBe("false");
    expect(press.getAttribute("aria-controls")).toBe("answer-depth");
  });

  it("opens the reason and what changes it at level 1, then every tab at level 2, and shuts back", () => {
    renderPanel();
    openLevel($("[data-answer-level='1']")!);
    expect($("#answer-depth")!.hidden).toBe(false);
    expect(shown($("#tab-body .key-figures"))).toBe(true);
    expect(shown($("#panel [role=tablist]"))).toBe(false);
    // The figure the verdict rests on is said once: the two under it are the others.
    const values = [...document.querySelectorAll("#panel .figure")].filter(shown).map((f) => f.textContent);
    expect(new Set(values).size).toBe(values.length);
    openLevel($("#answer-depth [data-answer-level='2']")!);
    expect(shown($("#panel [role=tablist]"))).toBe(true);
    expect([...document.querySelectorAll("[role=tab]")].map((t) => t.textContent)).toEqual([
      "Verdict",
      "Losses",
      "Motion",
      "Limits",
    ]);
    openLevel($("[data-answer-level='1']")!);
    expect(ui.answerLevel).toBe(0);
    expect($("#answer-depth")!.hidden).toBe(true);
  });

  it("is read at the deepest level on any tab but the verdict's", () => {
    app.state.tab = "limits";
    renderPanel();
    expect($("#answer-depth")!.hidden).toBe(false);
    expect(shown($("#panel [role=tablist]"))).toBe(true);
  });
});

describe("states never in colour alone", () => {
  it("tints the verdict's box by its state and says its word", () => {
    renderPanel();
    const box = $("#panel .verdict-head.answer-box")!;
    expect([...box.classList].some((c) => /^state-(ok|caution|fail|undecided)$/.test(c))).toBe(true);
    expect(box.querySelector(".v-word")!.textContent).toMatch(/Passes|Needs a change|Undecided|Ruled out/);
  });

  it("gives every check row on the answer its tint and its word", () => {
    renderPanel();
    const rows = [...document.querySelectorAll("#panel .finding, #panel .checks li")];
    expect(rows.length).toBeGreaterThan(0);
    for (const row of rows) {
      expect(row.className).toMatch(/state-row state-(ok|caution|fail|undecided)/);
      expect(row.querySelector(".state-word")!.textContent).toMatch(/^(Passes|Caution|Fails|Undecided)$/);
    }
  });
});

const fail: BenchFail = {
  test: "no_load",
  item: "supply",
  figure: "i_limit",
  have: 50,
  needed: 56.1,
  said: "the supply current-limits at the start",
  fix: "set the bench supply's current limit to 60 A",
  set: { "supply.i_limit": 60 },
};
const test = (id: string, fails: BenchFail[]): BenchTest => ({
  id,
  stage: "drive",
  title: `The ${id}`,
  mode: { id: "full", said: "the full drive" },
  setup: { equipment: ["supply"], settings: [], connections: [] },
  trace: null,
  points: [],
  stops: [],
  fails,
});
const plan = (): BenchPlan => ({
  equipment: [],
  tests: [test("double_pulse", []), test("dead_time", []), test("no_load", [fail])],
  fails: [fail],
  lead: "1 of 3 tests would fail on this bench",
  note: "Twinned.",
});

describe("the bench's place", () => {
  it("is a place with a heading the keyboard can be brought to", () => {
    renderPanel();
    const place = $("#bench-place")!;
    expect(place.tabIndex).toBe(-1);
    expect(place.querySelector("h3")!.textContent).toBe("Bench rehearsal");
  });

  it("says what runs while the day is on its way, and promises no time for it", () => {
    ui.benchWanted = true;
    res.loading.add("benchplan");
    renderPanel();
    const said = $("#bench-place .waiting")!.textContent;
    expect(said).toContain("Rehearsing your first bench day: its tests run in simulation, side by side.");
    expect(said).not.toMatch(/takes|about/i);
    res.loading.delete("benchplan");
    ui.benchWanted = false;
  });

  it("lists the tests the bench is to be set for first, each setting in one press, then the rest in order", () => {
    res.bench = plan();
    renderPanel();
    const lit = [...document.querySelectorAll("#bench-place [data-fold='bench-day'] > .bench-rows > li")];
    expect(lit.map((r) => r.querySelector("b")!.textContent)).toEqual(["3. The no_load"]);
    // Every failure of the test is cleared by a figure of the bench: a caution, not a fail.
    expect(lit[0].classList.contains("state-caution")).toBe(true);
    expect(lit[0].querySelector(".state-word")!.textContent).toBe("Set first");
    expect(lit[0].querySelector(".bench-why summary")!.textContent).toBe("Why");
    expect(lit[0].querySelector<HTMLElement>("[data-bench-use]")!.dataset.benchUse).toBe("supply.i_limit=60");
    expect($("#bench-place .place-lead")!.textContent).toBe(
      "1 of 3 bench tests needs your bench set first: its setting is below.",
    );
    // The rest, in the order they are run, one press away.
    const rest = $("#bench-place details[data-fold='bench-passing']")!;
    expect(rest.querySelector("summary")!.textContent).toBe("2 tests pass on this bench");
    const passing = [...rest.querySelectorAll(".bench-rows > li")];
    expect(passing.map((r) => r.querySelector("b")!.textContent)).toEqual(["1. The double_pulse", "2. The dead_time"]);
    expect(passing[0].querySelector(".state-word")!.textContent).toBe("Passes");
  });

  it("says a failure the bench cannot clear as one, beside those it can", () => {
    const chain: BenchFail = { ...fail, test: "dead_time", figure: "bw", set: null, fix: "measure at the pins" };
    res.bench = {
      ...plan(),
      tests: [test("double_pulse", [fail]), test("dead_time", [chain]), test("stall", [fail]), test("no_load", [])],
    };
    renderPanel();
    const lit = [...document.querySelectorAll("#bench-place [data-fold='bench-day'] > .bench-rows > li")];
    expect(lit.map((r) => r.querySelector(".state-word")!.textContent)).toEqual(["Set first", "Fails", "Set first"]);
    expect(lit[1].classList.contains("state-fail")).toBe(true);
    expect(lit[1].textContent).toContain("Measure at the pins.");
    expect($("#bench-place .place-lead")!.textContent).toBe(
      "1 of 4 bench tests ask more than your bench has: each has its fix. 2 more need your bench set first: " +
        "each setting is below.",
    );
  });
});

describe("the Design Pack's place", () => {
  it("lists what the pack holds, what each is for and for whom, with the one press that takes it", () => {
    renderPanel();
    const place = $("#pack-place")!;
    expect(place.tabIndex).toBe(-1);
    expect(place.querySelector("h3")!.textContent).toBe("Design Pack");
    const cards = [...place.querySelectorAll(".pack-list > .pack-row")];
    expect(cards.map((c) => c.querySelector("b")!.textContent)).toEqual([
      "Datasheet",
      "Parts",
      "Magnetics",
      "Board",
      "Bench",
      "Control",
      "Provenance",
    ]);
    for (const c of cards) {
      expect(c.querySelector(".pack-what")!.textContent.length).toBeGreaterThan(10);
      expect(c.querySelector(".pack-who")!.textContent).toMatch(/designer|technician|engineer|Reviewer/);
    }
    const who = cards.map((c) => c.querySelector(".pack-who")!.textContent);
    for (const role of ["Board designer", "Bench technician", "Firmware engineer"]) expect(who).toContain(role);
    const take = place.querySelectorAll("[data-design-pack]");
    expect(take).toHaveLength(1);
    expect(take[0].textContent).toBe("Take the Design Pack");
    // Not a small word in the export row.
    expect($("#panel .results-actions [data-design-pack]")).toBeNull();
  });
});
