// @vitest-environment happy-dom
// The design's blocks: six rows in their set order, each a door that opens on three actions
// (Keep ours, Modify, Import), in any order, from the board, from what another block takes or
// gives, or from anywhere on the page; an entry says what it moved, the blocks it moved pulse.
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

const rail = vi.fn();
vi.mock("../src/control/entry", async (original) => ({
  ...(await original<typeof import("../src/control/entry")>()),
  fromRail: () => rail(),
}));

import { api } from "../src/api";
import type { PathAnswer, Setup } from "../src/api";
import { wire } from "../src/events";
import { initial } from "../src/state";
import { DESIGN, RESULTS } from "../src/steps";
import { app, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { forgetPath } from "../src/actions/path";
import { openPart } from "../src/views/doors";
import { actNow, marks } from "../src/views/blockacts";
import { modifying } from "../src/actions/blockacts";
import { DEVICE, MOTOR } from "../src/steps";
import { board } from "../src/views/design";
import { viaApi } from "./pathask.quiet";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const asked = api.path as unknown as ReturnType<typeof vi.fn>;
const settle = () => new Promise((r) => setTimeout(r, 0));
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();
const open = () => [...document.querySelectorAll<HTMLElement>("#panel .block.is-open")].map((e) => e.dataset.block);
const door = (id: string) => press(`#panel [data-block-door="${id}"]`);
const act = (id: string, a: string) => press(`#panel [data-block-act="${id}"][data-act="${a}"]`);

const PATH_ANSWER: PathAnswer = {
  stages: [
    { id: "source", name: "Source", kind: "battery", said: "14 cells in series, 20 Ah" },
    { id: "link", name: "DC link", level: "ok", capacitance: 470e-6, said: "the usual parts", blocks: [] },
    {
      id: "aux",
      name: "Control supplies",
      level: "caution",
      rails: [
        {
          name: "Buck to 12 V",
          kind: "buck",
          v_out: 12,
          said: "a buck from the bus",
          level: "caution",
          checks: [{ level: "caution", topic: "ripple", message: "its ripple is near the driver's limit" }],
        },
      ],
    },
    {
      id: "inverter",
      name: "Inverter",
      part: "example-mosfet",
      at: [10e3, 20e3, 40e3].map((f_sw, k) => ({
        name: `${f_sw / 1e3} kHz`,
        f_sw,
        loss: 95 + 5 * k,
        volume: 8,
        taken: false,
        parts: 1,
      })),
    },
    { id: "motor", name: "Motor" },
  ],
  drawn: { i_rms: 10, i_peak: 20, from: "the design point" },
  link_usual: { precharge: true, contactor: true, fuse: true, sensing: true },
  assumed: [],
  level: "caution",
  losses: { link: 0.1, supplies: 1, inverter: 5, motor: 10 },
  efficiency: 0.9,
};

beforeEach(async () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  Element.prototype.scrollIntoView = () => undefined;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(app.state, {
    step: DESIGN,
    reached: RESULTS,
    supply: "battery",
    devices: ["example-mosfet"],
    added: ["example-mosfet"],
    lead: "example-mosfet",
  });
  viaApi.on = true;
  forgetPath();
  Object.assign(ui, { linkOpen: false, door: null, moved: null });
  board.open = "";
  for (const o of [actNow, marks]) for (const k of Object.keys(o)) delete o[k as keyof typeof o];
  modifying.block = "";
  rail.mockReset();
  asked.mockReset();
  asked.mockResolvedValue(structuredClone(PATH_ANSWER));
  wire();
  renderPanel();
  await settle();
  renderPanel(true);
});

describe("the design's blocks", () => {
  it("are six presses in their set order, none open at first", () => {
    const presses = [...document.querySelectorAll<HTMLElement>("#panel .blocks .block-press")];
    expect(presses.map((p) => p.closest<HTMLElement>("li")!.dataset.block)).toEqual([
      "budget",
      "switch",
      "motor",
      "supply",
      "controller",
      "control",
    ]);
    expect(presses.map((p) => p.querySelector(".path-name")!.textContent)).toEqual([
      "Power budget",
      "Power switch",
      "Motor",
      "Supply",
      "Controller",
      "Control",
    ]);
    expect(presses.every((p) => p.tagName === "BUTTON" && p.getAttribute("aria-expanded") === "false")).toBe(true);
    // A row's proposal keeps one line: a long part name whole on its title.
    const said = presses.map((p) => p.querySelector<HTMLElement>(".path-class")!);
    const named = said.filter((x) => x.title);
    expect(named.length).toBeGreaterThan(3);
    expect(named.every((x) => x.title === x.textContent)).toBe(true);
    expect(open()).toEqual([]);
  });

  it("say what each takes and gives on one line, each a press named as it reads that opens the other block", () => {
    // The switch's frequency trade-off is its door's own detail, folded under one line.
    door("switch");
    const khz = $("#panel [data-block='switch'] details.block-khz");
    expect(khz).not.toBeNull();
    expect(khz!.hasAttribute("open")).toBe(false);
    expect(khz!.querySelector("summary")!.textContent).toMatch(/^Switching frequency: /);
    door("switch");
    // Closed, a door is its one row: what it takes and gives is said once it is open.
    expect($("#panel [data-block='switch'] .block-flow")).toBeNull();
    // Undecided is never "not worked out yet" (D401): with no check the data leaves open, no door says it.
    expect(document.querySelectorAll("#panel .door.tone-undecided").length).toBe(0);
    door("switch");
    const flow = $("#panel [data-block='switch'] .block-flow")!;
    expect([...flow.querySelectorAll(".block-flow-head")].map((h) => h.textContent)).toEqual(["In", "Out"]);
    const chips = [...flow.querySelectorAll<HTMLElement>("[data-block-go]")];
    // Its name is what it shows (no label over it); the whole sentence is on its title.
    expect(chips.every((c) => !c.hasAttribute("aria-label"))).toBe(true);
    expect(chips[0].textContent).toMatch(/← budget$/);
    expect(chips[0].title).toContain("from the power budget");
    expect(chips.some((c) => c.title.includes("to the motor"))).toBe(true);
    press("#panel [data-block='switch'] [data-block-go='budget']");
    expect(open()).toEqual(["budget"]);
    expect(document.activeElement).toBe($("#panel [data-block-door='budget']"));
  });

  it("mark the open block on the page without making the whole page a block's press", () => {
    door("switch");
    expect(document.body.hasAttribute("data-block-door")).toBe(false);
    expect(document.body.dataset.block).toBe("switch");
    expect($("#panel [data-block-door='switch']")!.getAttribute("aria-controls")).toBe("block-switch");
  });

  it("open each block's door on why ours, then Modify and Import as two buttons, in any order", () => {
    door("motor");
    expect(open()).toEqual(["motor"]);
    const acts = [...document.querySelectorAll<HTMLElement>("#block-motor [data-block-act]")];
    expect(acts.map((a) => a.dataset.act)).toEqual(["modify", "import"]);
    // Each button is its name alone; where it leads is on its title, never a paragraph.
    expect(acts.map((a) => a.textContent)).toEqual(["Modify", "Import"]);
    expect(acts[0].title).not.toBe("");
    // Ours: what, then why, a line each.
    // The budget's why says what it is worked out from, once, with no doubled stop.
    door("budget");
    expect($("#block-budget .ours-why")!.textContent).not.toContain("..");
    door("motor");
    // What is proposed is the row's own line: the door says why, once (D402).
    const ours = [...document.querySelectorAll("#block-motor .block-ours p")];
    expect(ours).toHaveLength(1);
    expect(ours[0].textContent).not.toBe("");
    // Import opens its drop zone in the door, saying what it takes.
    act("motor", "import");
    expect($("#block-motor .block-drop")!.textContent).toContain("motor file");
    // Modify opens the motor's full panel under one header, Done its one way out.
    act("motor", "modify");
    expect(app.state.step).toBe(MOTOR);
    expect($("#panel .modify-head")!.textContent).toContain("Motor");
    // Modify leads with the choice: the kinds of motor straight under the title, no lead paragraph.
    expect($("#panel h2")!.nextElementSibling!.matches("fieldset.kinds")).toBe(true);
    expect($("#panel .lead")).toBeNull();
    press("#panel [data-modify-done]");
    expect(app.state.step).toBe(DESIGN);
    // The power switch's Modify is its parts, then its switching frequency.
    door("switch");
    act("switch", "modify");
    expect(app.state.step).toBe(DEVICE);
    expect($("#panel .modify-figures [data-bind='conditions.f_khz']")).not.toBeNull();
    expect($("#panel h2")!.textContent).toBe("Its part");
    expect($("#panel .lead")).toBeNull();
    press("#panel [data-modify-done]");
    // The budget's, in place: the bus as its own figures, never the loads.
    door("budget");
    act("budget", "modify");
    expect(app.state.step).toBe(DESIGN);
    expect($("#panel .budget-modify [data-bind='conditions.v_dc']")).not.toBeNull();
    press("#panel [data-modify-done]");
    // The supply's Modify is in place: the control supplies' rails and the DC link.
    door("supply");
    act("supply", "modify");
    expect($("#panel .modify-body")!.textContent.replace(/\u00a0/g, " ")).toContain("Buck to 12 V");
    // The rails to pick first; why they are made so folded after the rail open.
    const rails = $("#panel [data-supply-rails]")!;
    expect(rails.firstElementChild!.matches("fieldset.way-ask")).toBe(true);
    expect(rails.firstElementChild!.querySelector(".supply-rail-pick")).not.toBeNull();
    expect(rails.lastElementChild!.matches("details.supply-why")).toBe(true);
    expect($("#panel .modify-body #link-parts")).not.toBeNull();
    press("#panel [data-modify-done]");
    expect(open()).toEqual(["supply"]);
    // Pressed again, a door shuts.
    door("supply");
    expect(open()).toEqual([]);
  });

  it("tint each block with its state's word and why, the motor's from its stage on the path", () => {
    const supply = $("#panel [data-block='supply']")!;
    expect(supply.classList.contains("tone-caution")).toBe(true);
    expect(supply.querySelector(".door-word")!.textContent).toBe("Needs a change");
    expect(supply.querySelector(".door-why")!.textContent).toContain("Its ripple is near the driver's limit");
    // The budget's bus is held by the DC link, whose state it says.
    expect($("#panel [data-block='budget']")!.classList.contains("tone-ok")).toBe(true);
    // The motor is judged on its own checks once its part is judged at the design point: until then
    // its line is held blank, never Undecided (D401). The control says it is proposed, not that it
    // passes: its verdict waits on the motion (D409).
    expect($("#panel [data-block='motor'] .door-state")!.classList.contains("is-held")).toBe(true);
    expect($("#panel [data-block='control'] .door-word")!.textContent).toBe("Proposed for this motor");
    expect($("#panel [data-block='control']")!.classList.contains("tone-soon")).toBe(true);
    expect($("#panel [data-block='switch'] .door-word")).not.toBeNull();
  });

  it("open the control lab from the control's door by Modify, its one way in (D402)", () => {
    door("control");
    expect([...document.querySelectorAll("#block-control [data-control-rail]")].length).toBe(0);
    act("control", "modify");
    expect(rail).toHaveBeenCalledOnce();
  });

  it("say under a block changed what it moved downstream and by how much, and Back to ours puts it back", async () => {
    door("budget");
    act("budget", "modify");
    const was = app.state.conditions.v_dc;
    app.state.conditions.v_dc = 60;
    const lossier = { ...PATH_ANSWER.losses, inverter: 7 };
    asked.mockResolvedValue({ ...structuredClone(PATH_ANSWER), losses: lossier, efficiency: 0.88 });
    press("#panel [data-modify-done]");
    await settle();
    renderPanel(true);
    // Said on its row: modified, with the way back.
    expect($("#panel [data-block='budget'] .block-mark")!.textContent).toContain("Modified");
    // What it moved: each figure from what to what, and by how much.
    const since = $("#panel [data-block='budget'] .block-since")!.textContent;
    expect(since).toContain("Power switch's loss");
    expect(since).toContain("5.00 W → 7.00 W");
    expect(since).toContain("+40 %");
    expect(since).toContain("Source to shaft");
    expect(since).toContain("Control tuning");
    // The chips it gave a new figure are lit once, where they are said: in the door that takes them.
    door("switch");
    expect(document.querySelectorAll("#panel .block-go.is-fresh").length).toBeGreaterThan(0);
    door("budget");
    // Ours is no longer said as in force; Back to ours, on the mark line, puts it back and the list goes.
    expect($("#block-budget .block-ours")).toBeNull();
    const back = $("#panel [data-block='budget'] [data-block-ours]")!;
    expect(back.textContent).toContain("Back to ours");
    back.click();
    expect(app.state.conditions.v_dc).toBe(was);
    expect($("#panel [data-block='budget'] .block-mark")).toBeNull();
    expect($("#panel [data-block='budget'] .block-since")).toBeNull();
  });
});

describe("a part's set-up opened from anywhere", () => {
  it("goes to the design with that part's block open and the keyboard on it", () => {
    app.state.step = RESULTS;
    openPart("motor");
    expect(app.state.step).toBe(DESIGN);
    expect(open()).toEqual(["motor"]);
    expect(document.activeElement).toBe($("#panel [data-block-door='motor']"));
    openPart("link");
    expect($("#panel .modify-head")!.textContent).toContain("Supply");
    expect($("#link-parts")).not.toBeNull();
    press("#panel [data-modify-done]");
    openPart("inverter");
    expect(open()).toEqual(["switch"]);
  });

  it("opens the control's block for the control, its way on to the lab its Modify", () => {
    openPart("control");
    expect(open()).toEqual(["control"]);
    expect($('#block-control [data-block-act="control"][data-act="modify"]')).not.toBeNull();
  });
});

describe("the power budget's Out to the switch", () => {
  it("says the current once where its mean and its peak are the same figure", async () => {
    const { budgetRow } = await import("../src/views/blockdoors");
    const toSwitch = (a: PathAnswer) => budgetRow(a).gives.find((g) => g.to === "switch")!.said;
    expect(toSwitch(PATH_ANSWER)).toMatch(/, 10 A, 20 A peak$/);
    const flat = { ...PATH_ANSWER, drawn: { i_rms: 33.1, i_peak: 33.1, from: "the design point" } };
    expect(toSwitch(flat)).toMatch(/V, 33\.1 A$/);
  });
});
