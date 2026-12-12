// @vitest-environment happy-dom
// The verdict on the results after the UX audit: one vocabulary on every surface, a verdict on
// an assumed drive said to be one until the user sets theirs, one worst-case junction figure,
// and each figure once.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, Proposal, Setup } from "../src/api";
import { goTo } from "../src/actions";
import { setPath } from "../src/boxes";
import { assumedPart, driveAssumed, kindHeld } from "../src/drive";
import { initial } from "../src/state";
import { LOAD, MOTOR, RESULTS, SUPPLY } from "../src/steps";
import { app, res, ui } from "../src/store";
import { verdictShort, verdictToken, verdictWords } from "../src/verdictwords";
import { compareTable } from "../src/views/comparison";
import { barStatus } from "../src/views/rail";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { renderStage } from "../src/views/stage";
import { verdictSaid, wordsOf } from "../src/views/verdictline";
import { worstJunction } from "../src/views/junction";
import { clipped } from "../src/views/comparison";
import { openFinding } from "../src/events/verdictpresses";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "capability", "report"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  return { ...real, api: { ...real.api, ...api, mode: () => "server", keeps: () => true } };
});

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;

/** The part with a design action (a caution on standstill) alone on the page. */
function onePart(id = "example"): Candidate {
  const proposal = structuredClone(answers.proposal) as unknown as Proposal;
  proposal.candidates = proposal.candidates.filter((c) => c.id === id);
  Object.assign(app.state, { devices: [id], added: [id], lead: id, focus: id, step: RESULTS, reached: RESULTS });
  Object.assign(res, { stage: answers.stage.stage, advice: null, proposal, cycle: answers.cycle });
  return proposal.candidates[0];
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  Element.prototype.scrollIntoView = () => undefined;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  res.blocked = res.fault = res.waiting = null;
  res.stale = false;
  res.presets = { key: "k", list: answers.loads.loads as never };
  ui.notes.clear();
});

describe("the one verdict vocabulary", () => {
  it("maps every state to one word, one colour and one icon", () => {
    const cases: [Parameters<typeof verdictWords>[0], string, string][] = [
      [{ level: "ok" }, "Passes", "ok"],
      [{ level: "caution", actions: 1 }, "Passes · 1 design action", "ok"],
      [{ level: "caution", notes: 2 }, "Passes · 2 notes", "ok"],
      [{ level: "caution", actions: 2, notes: 1 }, "Passes · 2 design actions · 1 note", "ok"],
      [{ level: "caution", needsChange: true }, "Needs a change", "caution"],
      [{ level: "undecided", actions: 1 }, "Undecided on this data", "undecided"],
      [{ level: "fail", actions: 3 }, "Ruled out", "fail"],
      [{ level: "ok", refused: true }, "Ruled out", "fail"],
    ];
    for (const [input, text, tone] of cases) {
      const w = verdictWords(input);
      expect(w.text).toBe(text);
      expect(w.tone, text).toBe(tone);
    }
    // Notes never colour the verdict; design actions are counted in caution, after the word.
    const w = verdictWords({ level: "caution", actions: 1, notes: 2 });
    expect(w.tail.map((p) => p.tone)).toEqual(["caution", "ink-2"]);
    expect(verdictToken(w)).toBe("Passes · 1 action");
    expect(verdictShort(verdictWords({ level: "caution", notes: 2 })).text).toBe("Passes");
  });

  it("is the same string on the headline, the screen reader, the phone strip, the report and the table", async () => {
    const c = onePart();
    app.state.tab = "proposal";
    renderPanel();
    renderStage();
    const said = verdictSaid(c);
    expect(said).toBe("Passes · 1 design action · on an assumed drive · example part");
    // The headline names the part before it.
    const headline = document.querySelector("#panel .verdict-head .verdict-line")!.textContent;
    expect(headline).toBe(`${c.name.charAt(0).toUpperCase()}${c.name.slice(1)}: ${said}`);
    // Drawn in the colour of a pass, its count in the colour of a caution.
    const line = document.querySelector("#panel .verdict-line")!;
    expect(line.classList.contains("ok")).toBe(true);
    expect(line.querySelector(".tone-caution")!.textContent).toBe("1 design action");
    expect(document.querySelector("#announce")!.textContent).toBe(`${c.name}: ${said}.`);
    expect(document.querySelector("#verdict-strip .v-word")!.textContent).toBe("Passes");
    expect(document.querySelector("#verdict-strip")!.textContent).toContain(wordsOf(c).text);
    expect(barStatus()).toMatch(/^Passes · 1 action · \d+ °C · /);
    const { reportPage } = await import("../src/views/report");
    expect(reportPage(c, c.result!)).toContain(said);
    app.state.compare = "devices";
    const table = new DOMParser().parseFromString(compareTable(), "text/html").body;
    expect(table.querySelector("td .verdict")!.textContent).toBe("Passes · 1 action");
    // Nowhere does the old vocabulary come back.
    const all = document.body.textContent + table.textContent;
    expect(all).not.toMatch(/Cautions|with cautions|Passes every check/);
  });

  it("carries the lit drawing beside the headline, for a phone's first screen, hidden from a reader", () => {
    onePart();
    renderPanel();
    renderStage();
    const thumb = document.querySelector("#panel .verdict-head .verdict-thumb")!;
    expect(thumb.getAttribute("aria-hidden")).toBe("true");
    expect(thumb.getAttribute("tabindex")).toBe("-1");
    // The same drawing as the plate's, lit by the same answer.
    const plate = document.querySelector("#plate svg.schematic")!;
    expect(thumb.querySelector("svg.schematic")!.outerHTML).toBe(plate.outerHTML.replace(/\sid="[^"]*"/g, ""));
    expect(thumb.querySelector("[id]")).toBeNull();
  });

  it("puts the first design action under the headline, with its why and fix one press away", () => {
    const c = onePart();
    renderPanel();
    const first = document.querySelector("#panel .verdict-head .first-line")!;
    expect(first.classList.contains("caution")).toBe(true);
    expect(first.textContent).toContain(c.checks.find((x) => x.level === "caution")!.topic.slice(1));
    expect(first.querySelector("[data-open-finding]")!.getAttribute("data-open-finding")).toBe("acts-example-0");
  });

  it("leads with a caution of the motion, and counts it, where the design point asks nothing", () => {
    const c = onePart();
    c.checks = c.checks.map((x) => ({ ...x, level: "ok" }));
    c.level = "ok";
    const cycle = structuredClone(answers.cycle) as { checks: { level: string; topic: string; message: string }[] };
    cycle.checks = [
      { level: "ok", topic: "temperature", message: "junction peaks at 62 °C" },
      { level: "caution", topic: "braking", message: "braking returns 17.7 J to the DC link: it needs 12700 µF" },
    ];
    res.cycle = cycle as never;
    renderPanel();
    const head = document.querySelector("#panel .verdict-head")!;
    const first = head.querySelector(".first-line")!;
    expect(first.classList.contains("caution")).toBe(true);
    expect(first.textContent).toContain("Over the motion");
    expect(first.textContent).toContain("Over the motion Braking returns 17.7 J to the DC link");
    expect(first.textContent).not.toContain("Holds over the whole motion");
    expect(head.querySelector(".verdict-line")!.textContent).toContain("1 design action");
    // The tab lists what the headline counts, and does not say the motion holds.
    const tab = document.querySelector("#panel")!.textContent ?? "";
    expect(tab).toContain("Over the motion. Braking returns 17.7 J to the DC link");
    expect(tab).not.toContain("Holds over the whole motion");
    // Its fix is one press away, as any action's: the press lands on the caution said whole.
    openFinding(first.querySelector<HTMLElement>("[data-open-finding]")!.dataset.openFinding!);
    expect(document.activeElement!.textContent).toContain("it needs 12700 µF");
  });

  it("lists a motion's caution beside its failing check, as the headline counts both", () => {
    const c = onePart();
    c.checks = c.checks.map((x) => ({ ...x, level: "ok" }));
    c.level = "ok";
    const cycle = structuredClone(answers.cycle) as { checks: { level: string; topic: string; message: string }[] };
    cycle.checks = [
      { level: "fail", topic: "temperature", message: "junction peaks at 190 °C, above the 175 °C rating" },
      { level: "caution", topic: "braking", message: "braking returns 17.7 J to the DC link: it needs 12700 µF" },
    ];
    res.cycle = cycle as never;
    renderPanel();
    const tab = document.querySelector("#panel")!.textContent ?? "";
    expect(tab).toContain("junction peaks at 190 °C");
    expect(tab).toContain("Over the motion. Braking returns 17.7 J to the DC link");
  });

  it("cuts a reason for a table cell at a word, to 60 characters at most", () => {
    const long = "Trip at 1400 rpm: back-EMF 455 V is above the 325 V link and the diodes charge it past its rating";
    expect(clipped(long).length).toBeLessThanOrEqual(60);
    expect(clipped(long).endsWith("…")).toBe(true);
    expect(clipped("Trip 455 V > 325 V")).toBe("Trip 455 V > 325 V");
  });
});

describe("an undecided verdict", () => {
  it("says next to the headline which check is open and the box to fill, and counts no pass as done", () => {
    const c = onePart();
    // A part typed with its gate charge left out: every other check passes, one rests open.
    c.level = "undecided";
    c.checks = [
      ...c.checks.filter((x) => x.level === "ok"),
      ...c.checks.filter((x) => x.level !== "ok").map((x) => ({ ...x, level: "ok" as const })),
      {
        topic: "data",
        level: "undecided",
        // As the engine words it (guard.left_out_checks) for a typed MOSFET with no recovery charge.
        message:
          "recovery charge: the body diode's recovery loss is left out: the datasheet gives no recovery charge. " +
          "In a hard-switched bridge it is often the largest loss of a silicon MOSFET: the loss and the " +
          "temperature shown are too low by it, so this data cannot say whether the design passes. Give the " +
          "figure to decide",
        field: "q_rr",
        device: c.id,
      },
    ];
    renderPanel();
    expect(document.querySelector("#panel .verdict-line")!.textContent).toContain("Undecided");
    const first = document.querySelector("#panel .first-line")!;
    expect(first.textContent).not.toContain("Every check passes");
    expect(first.textContent).toContain("Data");
    expect(first.textContent).toContain("recovery loss is left out");
    expect(first.querySelector('[data-to-figure="q_rr"]')!.textContent).toBe("Add the datasheet figure");
    app.state.tab = "proposal";
    renderPanel();
    const passed = document.querySelector(`#panel details[data-fold="passed-${c.id}"] summary`)!.textContent;
    const ok = c.checks.filter((x) => x.level === "ok").length;
    expect(passed).toContain(`${ok} of ${ok + 1} checks pass`);
    expect(passed).toContain("1 undecided");
  });
});

describe("a verdict on an assumed drive", () => {
  it("says so until a figure is changed, however many steps were opened", () => {
    onePart();
    for (const step of [MOTOR, SUPPLY, LOAD, RESULTS]) goTo(step);
    expect(driveAssumed(app.state)).toBe(true);
    res.cycle = answers.cycle as never;
    renderPanel();
    expect(document.querySelector("#panel .verdict-line")!.textContent).toContain("on an assumed drive");
    const row = document.querySelector("#panel .assumed-row")!;
    expect(row.textContent).toContain("assumed");
    expect(row.querySelector(`[data-step="${MOTOR}"]`)!.textContent).toBe("Set your drive");
    // Step 4 does not call the default "your duty" for having been opened.
    goTo(LOAD);
    expect(document.querySelector("#panel .lead")!.textContent).toMatch(/^Assumed duty/);
    expect(document.querySelector("#panel [data-use-load]")).not.toBeNull();
  });
  it("stays assumed when a supply or point figure is typed back into its box", () => {
    onePart();
    for (const step of [MOTOR, SUPPLY, LOAD, RESULTS]) goTo(step);
    res.cycle = answers.cycle as never;
    // The same figures typed over themselves: the supply's voltage and the design point's speed.
    setPath("conditions.v_dc", String(app.state.conditions.v_dc));
    setPath("conditions.rpm", String(app.state.conditions.rpm));
    expect(assumedPart(app.state)).toBe("drive");
    renderPanel();
    expect(document.querySelector("#panel .verdict-line")!.textContent).toContain("on an assumed drive");
    // The kind is still held where it is: a part that suits another kind does not move it.
    expect(kindHeld(app.state)).toBe(true);
  });
  it("is the user's drive once both the motor and the load are theirs, and says which is not", () => {
    onePart();
    // A figure of the point typed (the same 20 kHz over itself, a speed) makes nothing theirs.
    app.state.pointOf = { [app.state.kind]: { rpm: 1200 } };
    expect(assumedPart(app.state)).toBe("drive");
    app.state.pointOf = {};
    app.state.loadTouched = true; // what Use this load does
    expect(assumedPart(app.state)).toBe("motor");
    app.state.loadTouched = false;
    app.state.kindPicked = true;
    expect(assumedPart(app.state)).toBe("load");
    expect(driveAssumed(app.state)).toBe(true);
    app.state.loadTouched = true;
    expect(assumedPart(app.state)).toBe(null);
    expect(driveAssumed(app.state)).toBe(false);
    app.state.kindPicked = false;
    app.state.loadTouched = false;
  });
});

describe("the junction", () => {
  it("is one figure, the worst of the design point, standstill and the motion, with where it occurs", () => {
    const c = onePart();
    const w = worstJunction(c)!;
    const cases = [c.result!.tj_peak, c.stall_tj!, (answers.cycle as { summary: { peak: number } }).summary.peak];
    expect(w.value).toBeCloseTo(Math.max(...cases), 6);
    expect(w.cases.map((x) => x.where)).toEqual(["at the design point", "at standstill", "through the motion"]);
    renderPanel();
    // The figure the verdict rests on heads the answer; the two others say why, under it.
    const figures = [...document.querySelectorAll("#panel .key-figures .readout")];
    const label = (f: Element) => (f.querySelector("dt .has-tip") ?? f.querySelector("dt"))!.firstChild!.textContent;
    expect(document.querySelectorAll("#panel .verdict-head .hero-figure .readout").length).toBe(1);
    const labels = figures.map(label);
    expect(labels).toHaveLength(3);
    expect(labels).toEqual(expect.arrayContaining(["Loss", "Tj max"]));
    expect(labels.some((l) => /^(Load margin|Efficiency)$/.test(l ?? ""))).toBe(true);
    const tj = figures.find((f) => label(f) === "Tj max")!;
    expect(tj.querySelector(".note")!.textContent).toContain(w.where);
    // Once per screen: no value of the key figures is said twice in the panel's face.
    const values = figures.map((f) => f.querySelector(".figure")!.textContent);
    expect(new Set(values).size).toBe(values.length);
  });
  it("hides the strip under the drawing on the results, where the key figures say the same", () => {
    const css = readFileSync("src/style.css", "utf8");
    expect(css).toMatch(/body\[data-at="7"\] #readouts \{\s*display: none;/);
  });
});

describe("the compare table in the results panel", () => {
  it("fits three parts without sliding in the panel of a 1280 px screen (467 px)", () => {
    // Measured in a browser at 1280 × 900: the table's frame is 467 px wide.
    const css = readFileSync("src/style.css", "utf8");
    const narrow = new RegExp(
      String.raw`@container \(max-width: (\d+)px\) \{\s*#compare-table table\.data\.wide \{\s*` +
        String.raw`min-width: calc\((\d+)px \+ var\(--cols, 2\) \* (\d+)px \+ (\d+)px\);`,
    ).exec(css);
    expect(narrow).not.toBeNull();
    const [, below, names, each, add] = narrow!.map(Number);
    expect(below).toBeGreaterThanOrEqual(467);
    expect(names + 3 * each + add).toBeLessThanOrEqual(467);
    // The container is the table's frame, so the rule follows the panel and not the screen.
    expect(css).toMatch(/#compare-table \{\s*container-type: inline-size;/);
  });
});

describe("the loss bar's switching parts", () => {
  /** OKLab ×100 of a #rrggbb colour (Björn Ottosson's matrices). */
  const oklab = (hex: string): number[] => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
    const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
    const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
    return [
      0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
    ].map((x) => x * 100);
  };
  const deltaE = (a: string, b: string) => Math.hypot(...oklab(a).map((x, k) => x - oklab(b)[k]));
  it("are told apart by full colour vision: adjacent parts at least 15 ΔE apart", () => {
    const css = readFileSync("src/style.css", "utf8");
    const token = (name: string) => new RegExp(`--${name}: (#[0-9a-f]{6});`).exec(css)![1];
    const [on, off, rr] = [token("orange"), token("sw-off"), token("sw-rr")];
    expect(deltaE(on, off)).toBeGreaterThanOrEqual(15);
    expect(deltaE(off, rr)).toBeGreaterThanOrEqual(15);
    expect(css).toMatch(/\.lb-seg\.sw\.b,\n\.key\.sw\.b \{\n {2}fill: var\(--sw-off\)/);
  });
});
