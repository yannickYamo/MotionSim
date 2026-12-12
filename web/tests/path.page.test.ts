// @vitest-environment happy-dom
// The design: its six blocks from the power budget to the control, the DC link's parts in the
// supply's door, each part put in or taken out by a visible press,
// and nothing on it said as a verdict.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  const more = { path: vi.fn(), frontEnd: vi.fn(() => new Promise(() => undefined)) };
  return { ...real, api: { ...api, ...more, mode: () => "server", keeps: () => true } };
});

vi.mock("../src/engine", async (original) => ({
  ...(await original<typeof import("../src/engine")>()),
  schedule: vi.fn(),
}));

import { api, Refused } from "../src/api";
import type { LinkBlock, PathAnswer, Setup } from "../src/api";
import { wire } from "../src/events";
import { initial } from "../src/state";
import { DESIGN, RESULTS } from "../src/steps";
import { app, res, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { forgetPath } from "../src/actions/path";
import { board } from "../src/views/design";
import { modifying } from "../src/actions/blockacts";
import { viaApi } from "./pathask.quiet";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const asked = api.path as unknown as ReturnType<typeof vi.fn>;
const settle = () => new Promise((r) => setTimeout(r, 0));
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();

const block = (id: LinkBlock["id"], name: string, level: LinkBlock["level"], said: string): LinkBlock => ({
  id,
  name,
  said,
  level,
  figures: id === "precharge" ? { t95: 0.3, ohm: 1.2 } : { rating: 40 },
  checks: [{ level, topic: "current", message: `${name.toLowerCase()} checked here`, field: `link.${id}` }],
  assumed: [],
});

function answer(over: Partial<PathAnswer> = {}): PathAnswer {
  return {
    stages: [
      { id: "source", name: "Source", kind: "battery", said: "14 cells in series, 20 Ah" },
      {
        id: "link",
        name: "DC link",
        level: "fail",
        capacitance: 470e-6,
        said: "a pack over 60 V is connected through a precharge and a contactor",
        blocks: [
          block("precharge", "Precharge", "ok", "1.2 Ω charges 470 µF to 95 % in 300 ms"),
          block("contactor", "Contactor", "fail", "40 A: it carries 52 A for good"),
          block("fuse", "Fuse", "caution", "63 A at 58 V DC; a short draws 9,000 A"),
          block("sensing", "Current sensing", "ok", "±120 A full scale"),
        ],
      },
      { id: "inverter", name: "Inverter", part: "example-mosfet" },
      { id: "motor", name: "Motor", kind: "pmsm" },
    ],
    drawn: { i_rms: 52, i_peak: 80, from: "the design point" },
    link_usual: { precharge: true, contactor: true, fuse: true, sensing: true },
    assumed: ["a battery of 58 V with 50 mΩ, its cells not given", "the precharge's time"],
    level: "fail",
    ...over,
  };
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  Element.prototype.scrollIntoView = () => undefined;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(app.state, {
    step: DESIGN,
    supply: "battery",
    devices: ["example-mosfet"],
    added: ["example-mosfet"],
    lead: "example-mosfet",
  });
  viaApi.on = true;
  forgetPath();
  ui.linkOpen = false;
  board.open = "";
  modifying.block = "";
  asked.mockReset();
  asked.mockResolvedValue(answer());
});

const names = () => [...document.querySelectorAll("#panel .blocks .path-name")].map((e) => e.textContent);
const SIX = ["Power budget", "Power switch", "Motor", "Supply", "Controller", "Control"];

describe("the design", () => {
  it("draws its six blocks from the budget to the control; why the link has its parts is the supply's", async () => {
    renderPanel();
    expect($("#panel h2")!.textContent).toBe("The design");
    await settle();
    // Every block a door into its set-up, the control closing the run.
    expect(names()).toEqual(SIX);
    expect($("#panel [data-block='budget'] .path-class")!.textContent).toContain("V bus");
    expect($("#panel .path-why")).toBeNull();
    // What was taken, folded behind its count, one figure a line.
    const assumed = $("#panel details.path-assumed")!;
    expect(assumed.querySelector("summary")!.textContent).toBe("2 figures assumed");
    expect([...assumed.querySelectorAll("li")].map((li) => li.textContent)).toContain("the precharge's time");
    // The next action is the answer.
    const next = $<HTMLButtonElement>("#panel .actions .primary")!;
    expect(next.textContent.trim()).toBe("See the answer");
    expect(next.dataset.step).toBe(String(RESULTS));
  });

  it("asks with the design, its part, the link's capacitance and precharge as the motion takes them", () => {
    Object.assign(app.state.sink, { c_link_uf: "470", precharge: "2.2" });
    renderPanel();
    const body = asked.mock.calls[0][0] as Record<string, unknown>;
    expect(body.device).toBe("example-mosfet");
    expect(body.supply).toBe("battery");
    expect(body.c_link).toBeCloseTo(470e-6, 12);
    expect(body.precharge).toBe(2.2);
    expect(body.link).toEqual({});
    expect(body).toHaveProperty("motor");
    expect(body).toHaveProperty("conditions");
  });

  it("draws the link's parts under the supply's Modify, each a row with its line and checks", async () => {
    wire();
    renderPanel();
    await settle();
    expect($("#panel .link-parts")).toBeNull();
    press("#panel [data-block-door='supply']");
    press("#block-supply [data-act='modify']");
    expect($("#link-parts")).not.toBeNull();
    const rows = [...document.querySelectorAll<HTMLElement>("#panel .link-parts > li")];
    expect(rows.map((r) => r.dataset.linkRow)).toEqual(["precharge", "contactor", "fuse", "sensing"]);
    const contactor = rows[1];
    // One line (D403): its name, its figures with their units, its state; the rest folded.
    const line = contactor.querySelector(".link-part-head")!;
    expect(line.querySelector(".link-part-name")!.textContent).toBe("Contactor");
    expect(line.querySelector(".link-part-said")!.textContent).toBe("40 A: it carries 52 A for good");
    expect(line.querySelector(".state-word")).not.toBeNull();
    // No In and Out scaffolding: the press that takes it out is one, in its fold.
    expect(contactor.querySelector("[role=radiogroup]")).toBeNull();
    expect(contactor.querySelectorAll("[data-link-part]")).toHaveLength(1);
    // Its figures, folded until asked for; empty, each says the figure proposed in its place.
    const fold = contactor.querySelector<HTMLDetailsElement>("details[data-fold='link-contactor']")!;
    expect(fold.open).toBe(false);
    expect(fold.querySelector("[data-bind='link.contactor_a']")).not.toBeNull();
    expect(fold.querySelector("[data-link-set='off']")).not.toBeNull();
    expect(fold.textContent).toContain("Proposed: 40 A. Enter yours to hold it.");
    // The precharge's fold holds the same precharge resistance as the load step, by the same key.
    const precharge = rows[0].querySelector("details[data-fold='link-precharge']")!;
    expect(precharge.querySelector("[data-bind='link.precharge_time']")).not.toBeNull();
    expect(precharge.querySelector("label[for='f-sink-precharge']")!.textContent).toBe("Precharge resistance");
    expect(precharge.textContent).toContain("Proposed: 1.2 Ω. Enter yours to hold it.");
  });

  it("takes a part out and puts it back by its press, keeps it in the design, and asks again", async () => {
    wire();
    ui.linkOpen = true;
    board.open = "supply";
    modifying.block = "supply";
    renderPanel();
    await settle();
    asked.mockResolvedValue(answer({ link_usual: { precharge: true, contactor: true, fuse: true, sensing: true } }));
    // Why the link has its parts, said over them in the supply's block.
    expect($("#panel .modify-body .link-why")!.textContent).toBe(
      "A pack over 60 V is connected through a precharge and a contactor.",
    );
    press("#panel [data-link-part='fuse'][data-link-set='off']");
    expect(app.state.link.fuse).toBe("off");
    expect((asked.mock.calls.at(-1)![0] as { link: unknown }).link).toEqual({ fuse: false });
    press("#panel [data-link-part='fuse'][data-link-set='on']");
    expect(app.state.link.fuse).toBe("on");
    expect((asked.mock.calls.at(-1)![0] as { link: unknown }).link).toEqual({ fuse: true });
  });

  it("says a part left out as not fitted, with no state of its own, and the press that fits it", async () => {
    wire();
    ui.linkOpen = true;
    board.open = "supply";
    modifying.block = "supply";
    app.state.link.sensing = "off";
    const blocks = answer().stages[1].blocks!.filter((b) => b.id !== "sensing");
    const stages = answer().stages.map((s) => (s.id === "link" ? { ...s, blocks } : s));
    asked.mockResolvedValue(answer({ stages }));
    renderPanel();
    await settle();
    const row = $("#panel [data-link-row='sensing']")!;
    expect(row.querySelector(".link-part-said")!.textContent).toMatch(/^Not fitted/);
    expect(row.querySelector(".state-word")).toBeNull();
    expect(row.querySelector("[data-link-set='on']")!.textContent).toBe("Fit it");
  });

  it("gives no state before the path is worked out, then tints each judged block with its word and why", async () => {
    asked.mockReturnValue(new Promise(() => undefined));
    renderPanel();
    const before = $("#panel")!.textContent;
    for (const word of ["Passes", "Needs a change", "Ruled out", "Undecided"]) expect(before).not.toContain(word);
    expect($("#panel .verdict-line, #panel .verdict-head")).toBeNull();
    asked.mockResolvedValue(answer());
    forgetPath();
    renderPanel(true);
    await settle();
    renderPanel(true);
    const budget = $("#panel [data-block='budget']")!;
    // The budget's bus is held by the DC link: it takes the link's state, said in words with the worst
    // finding: never colour alone.
    expect(budget.classList.contains("tone-fail")).toBe(true);
    expect(budget.querySelector(".door-word")!.textContent).toBe("Ruled out");
    expect(budget.querySelector(".door-why")!.textContent).toBe("DC link: Contactor checked here");
    // Every block reads the same: the motor says its state too, judged on the path or not yet.
    expect($("#panel [data-block='motor'] .door-word")).not.toBeNull();
  });

  it("draws the front end on the mains, and says a refusal with the path from before kept under it", async () => {
    app.state.supply = "mains";
    // The link typed: the path is not held for the front end's answer (tests/linkawaited.test.ts).
    app.state.conditions.link_own = "1";
    const stages = [answer().stages[0], { id: "front_end" as const, name: "Front end" }, ...answer().stages.slice(1)];
    asked.mockResolvedValue(answer({ stages }));
    renderPanel();
    await settle();
    // The front end is a block of its own, between the budget and the switch; the supply's door
    // no longer holds the source.
    expect(names()).toEqual([SIX[0], "Front end", ...SIX.slice(1)]);
    wire();
    press("#panel [data-block-door='supply']");
    expect($("#block-supply .supply-source")).toBeNull();
    press("#panel [data-block-door='front_end']");
    expect($("#block-front_end")).not.toBeNull();
    asked.mockRejectedValue(new Refused("the precharge resistor has to be more than none", "", "link.precharge_ohm"));
    app.state.link.precharge_time = "0.0001";
    renderPanel(true);
    await settle();
    const refusal = $("#panel .path-refusal")!;
    expect(refusal.textContent).toContain("The precharge resistor has to be more than none");
    // Its press goes to the part it names, on this step.
    expect(refusal.querySelector<HTMLElement>("[data-to-path-part]")!.dataset.toPathPart).toBe("precharge");
    expect(names()).toEqual([SIX[0], "Front end", ...SIX.slice(1)]);
  });

  it("keeps the last line in view while a part is set, never one of another supply", async () => {
    wire();
    ui.linkOpen = true;
    board.open = "supply";
    modifying.block = "supply";
    renderPanel();
    await settle();
    asked.mockReturnValue(new Promise(() => undefined));
    press("#panel [data-link-part='fuse'][data-link-set='off']");
    expect($("#panel .link-parts")).not.toBeNull();
    press("#panel [data-modify-done]");
    app.state.supply = "mains";
    renderPanel(true);
    // Before the new design is worked out every block holds its place on the board, the front end
    // come in after the budget.
    expect(names()).toEqual([SIX[0], "Front end", ...SIX.slice(1)]);
    expect($("#panel .link-parts")).toBeNull();
  });

  it("dims the path from before, marks it busy and says so while the next is worked out", async () => {
    wire();
    ui.linkOpen = true;
    board.open = "supply";
    modifying.block = "supply";
    renderPanel();
    await settle();
    expect($("#panel .modify-body")!.hasAttribute("aria-busy")).toBe(false);
    asked.mockReturnValue(new Promise(() => undefined));
    press("#panel [data-link-part='fuse'][data-link-set='off']");
    const section = $("#panel .modify-body")!;
    expect(section.getAttribute("aria-busy")).toBe("true");
    expect(section.classList.contains("is-stale")).toBe(true);
    expect(section.querySelector(".waiting")!.textContent).toBe("Working out");
    expect(section.querySelectorAll(".link-parts > li").length).toBe(4);
  });

  it("keeps no answer it could not get: said as not worked out, and asked again later", async () => {
    asked.mockRejectedValue(new TypeError("Failed to fetch"));
    renderPanel();
    await settle();
    expect($("#panel .path-fault")!.textContent).toContain("Not worked out");
    expect($("#panel .fix")).toBeNull();
    expect(asked).toHaveBeenCalledTimes(1);
    renderPanel(true);
    expect(asked).toHaveBeenCalledTimes(1);
    const now = Date.now();
    vi.spyOn(Date, "now").mockReturnValue(now + 5000);
    asked.mockResolvedValue(answer());
    renderPanel(true);
    expect(asked).toHaveBeenCalledTimes(2);
    await settle();
    vi.restoreAllMocks();
    expect($("#panel .path-fault")).toBeNull();
    expect($("#panel .path-assumed")).not.toBeNull();
  });

  it("says nothing of an assumed load: what it must do was kept the step before", async () => {
    renderPanel();
    await settle();
    expect($("#panel .assumed-row")).toBeNull();
    expect($("#panel")!.textContent).not.toMatch(/sized to the part|Set your drive/);
  });

  it("forgets the path on a reset: nothing of the design before is drawn", async () => {
    renderPanel();
    await settle();
    expect(res.path).not.toBeNull();
    const { applyState } = await import("../src/actions/setup");
    applyState(initial(setup));
    expect(res.path).toBeNull();
  });

  it("is not asked of an application just taken until its own supply and motor have come", async () => {
    // The application's figures are still to come: the path is drawn as the design stands, said
    // to be worked out, and nothing is asked of the figures that stood before.
    ui.firstApp = "example-mosfet";
    res.suggestion = null;
    renderPanel();
    await settle();
    expect(asked).not.toHaveBeenCalled();
    expect($("#panel .power-path")!.getAttribute("aria-busy")).toBe("true");
    // They have come: it is asked once, of them.
    res.suggestion = { id: "example-mosfet", data: {} as never };
    ui.firstApp = "";
    renderPanel();
    await settle();
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it("draws the inverter's frequency as a chart of points, each pressed to take it, with the undo", async () => {
    const at = [
      { name: "at 8 kHz", f_sw: 8000, loss: 20, volume: 2e-6, taken: false, parts: 8 },
      { name: "at 16 kHz", f_sw: 16000, loss: 24, volume: 2e-6, taken: true, parts: 8 },
      { name: "at 32 kHz", f_sw: 32000, loss: 33, volume: 1e-6, taken: false, parts: 7 },
    ];
    const a = answer();
    a.stages = a.stages.map((s) => (s.id === "inverter" ? { ...s, at } : s));
    asked.mockResolvedValue(a);
    app.state.conditions.f_khz = 16;
    wire();
    renderPanel();
    await settle();
    // The chart is in the power switch's door, opened from its block.
    press("#panel [data-block-door='switch']");
    const points = () => [...document.querySelectorAll<HTMLElement>("#panel .path-inverter [data-inv-khz]")];
    expect(points().map((p) => p.dataset.invKhz)).toEqual(["8", "16", "32"]);
    expect($("#panel .path-inverter h3")!.textContent).toBe("Inverter");
    points()[2].dispatchEvent(new MouseEvent("click", { bubbles: true }));
    await settle();
    expect(app.state.conditions.f_khz).toBe(32);
    expect(ui.moved?.what).toBe("The inverter at 32 kHz");
    press("#panel [data-moved-undo]");
    expect(app.state.conditions.f_khz).toBe(16);
  });

  it("draws no chart for the inverter where its frequency stands alone", async () => {
    renderPanel();
    await settle();
    expect($("#panel .path-inverter")).toBeNull();
  });

  it("draws the line without the link's parts while there is no part for the inverter", () => {
    Object.assign(app.state, { devices: [], added: [], lead: "" });
    renderPanel();
    expect(asked).not.toHaveBeenCalled();
    expect($("#panel [data-block='switch'] .path-class")!.textContent).toContain("No part yet");
    expect($("#panel .path-why")!.textContent).toContain("once there is a part for the power switch");
  });
});

describe("the link's figures and parts, beyond the step", () => {
  it("flag a bad figure on the power path step, and work the answer out again when they change", async () => {
    const { stepOfPath } = await import("../src/boxes");
    const { inputsNow } = await import("../src/store");
    expect(stepOfPath("link.fuse_a")).toBe(DESIGN);
    const before = inputsNow();
    app.state.link.fuse = "off";
    expect(inputsNow()).not.toBe(before);
    // Shared with the session as part of the design, never kept as this tab's own view.
    const { VIEW } = await import("../src/session/sync");
    expect(VIEW).not.toContain("link");
  });
});
