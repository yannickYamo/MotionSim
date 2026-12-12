// @vitest-environment happy-dom
// Every block's door, on the mains (front end included): ours as the selected recommendation card,
// Modify and Import beside it and nothing else (Control's one link to the lab aside); each block's
// Modify opens its own content, no two the same; a change made there is said on the row with what
// it moved, and Keep ours (or Back to ours) puts the block back as proposed. Where a figure came
// from is said in our words, never in the verdict's.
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
import { DESIGN, DEVICE, MOTOR, RESULTS } from "../src/steps";
import { app, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { forgetPath } from "../src/actions/path";
import { board, blocksNow } from "../src/views/design";
import type { BlockId } from "../src/views/blocks";
import { actNow, marks, markLine, provTag, rowWord } from "../src/views/blockacts";
import { wanted } from "../src/model/input";
import { modifying } from "../src/actions/blockacts";
import { byHowMuch } from "../src/views/consequences";
import { viaApi } from "./pathask.quiet";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const asked = api.path as unknown as ReturnType<typeof vi.fn>;
const settle = () => new Promise((r) => setTimeout(r, 0));
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();

const ANSWER: PathAnswer = {
  stages: [
    { id: "source", name: "Source", kind: "mains", said: "230 V mains" },
    { id: "link", name: "DC link", level: "ok", capacitance: 470e-6, said: "the usual parts", blocks: [] },
    {
      id: "aux",
      name: "Control supplies",
      level: "ok",
      rails: [{ name: "Buck to 12 V", kind: "buck", v_out: 12, said: "a buck from the bus", level: "ok", checks: [] }],
    },
    { id: "inverter", name: "Inverter", part: "example-mosfet" },
    { id: "motor", name: "Motor" },
  ],
  drawn: { i_rms: 2, i_peak: 4, from: "the design point" },
  link_usual: { precharge: true, contactor: false, fuse: true, sensing: true },
  assumed: [],
  level: "ok",
  losses: { front_end: 10, link: 0.1, supplies: 1, inverter: 5, motor: 10 },
  efficiency: 0.9,
};

/** A change to each block, made in its Modify: a figure of its own. */
const CHANGE: Partial<Record<BlockId, () => void>> = {
  budget: () => void (app.state.conditions.v_dc = 99),
  front_end: () => void (app.state.conditions.fe_f_khz = "70"),
  switch: () => void (app.state.conditions.f_khz = 33),
  motor: () => void (app.state.motors[app.state.kind].pole_pairs = "9"),
  supply: () => void (app.state.link.fuse = "off"),
  controller: () => void (app.state.controller = { family: "own", own: { core: "m4", fpu: "single", clock_mhz: 80 } }),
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
    supply: "mains",
    devices: ["example-mosfet"],
    added: ["example-mosfet"],
    lead: "example-mosfet",
  });
  // The link is the user's own here: on the mains the path is otherwise asked only once the front
  // end has answered (tests/linkawaited.test.ts), and the front end is never answered here.
  app.state.conditions.link_own = "1";
  viaApi.on = true;
  forgetPath();
  Object.assign(ui, { linkOpen: false, door: null, moved: null });
  board.open = "";
  for (const o of [actNow, marks]) for (const k of Object.keys(o)) delete o[k as keyof typeof o];
  modifying.block = "";
  rail.mockReset();
  asked.mockReset();
  asked.mockResolvedValue(structuredClone(ANSWER));
  wire();
  renderPanel();
  await settle();
  renderPanel(true);
});

/** What Modify opened for a block: its step and what the panel holds under its header. */
function modifyOf(id: BlockId): string {
  if (!$(`#block-${id}`)) press(`#panel [data-block-door="${id}"]`);
  press(`#block-${id} [data-act="modify"]`);
  if (id === "control") return "the lab";
  const head = $("#panel .modify-head")!;
  expect(head.querySelector("[aria-current='true']")!.textContent, id).toBe(head.querySelector("b")!.textContent);
  const body = [...document.querySelectorAll("#panel > *")].filter((e) => !e.matches(".modify-head, #banner"));
  return `${app.state.step}|${body.map((e) => e.textContent).join("")}`;
}

describe("every block's door", () => {
  it("offers why ours in one line, then Modify and Import, and no other press (D402)", () => {
    const ids = blocksNow();
    expect(ids).toEqual(["budget", "front_end", "switch", "motor", "supply", "controller", "control"]);
    for (const id of ids) {
      press(`#panel [data-block-door="${id}"]`);
      const door = $(`#block-${id}`)!;
      const acts = [...door.querySelectorAll<HTMLElement>(".block-acts button")];
      expect(
        acts.map((a) => a.dataset.act),
        id,
      ).toEqual(["modify", "import"]);
      const ours = [...door.querySelectorAll(".block-ours p")].map((p) => p.textContent);
      expect(ours, id).toHaveLength(1);
      expect(ours.every(Boolean), id).toBe(true);
      // No fourth way: the old four ways' words are gone from every door.
      expect(door.textContent, id).not.toMatch(/Another way|Own figures|Bring your own/);
      const lab = door.querySelectorAll("[data-control-rail]").length;
      expect(lab, id).toBe(0);
    }
  });

  it("opens each block's own Modify, no two the same, Done its way back", () => {
    const seen = new Map<string, BlockId>();
    for (const id of blocksNow()) {
      const got = modifyOf(id);
      expect(seen.get(got), `${id} opens what ${seen.get(got)} opens`).toBeUndefined();
      seen.set(got, id);
      if (id === "control") expect(rail).toHaveBeenCalledOnce();
      else {
        // Done is the one way out, at the panel's foot where every step's way on stands: the one
        // primary press, no step bar's Next or Back beside it.
        const primaries = [...document.querySelectorAll("#panel .primary")];
        expect(primaries.length, id).toBe(1);
        expect(primaries[0].matches("#panel > .actions > [data-modify-done]"), id).toBe(true);
        expect($("#panel .actions [data-step]"), id).toBeNull();
        press("#panel [data-modify-done]");
      }
      expect(app.state.step, id).toBe(DESIGN);
    }
    expect(seen.size).toBe(7);
  });

  it("opens Modify at its head whatever the list was scrolled to: the panel on a desk, the page on a phone", () => {
    const panel = $("#panel")!;
    panel.scrollTop = 400;
    modifyOf("supply");
    expect(panel.scrollTop).toBe(0);
    press("#panel [data-modify-done]");
    const to = vi.fn();
    vi.stubGlobal("scrollTo", to);
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    modifyOf("controller");
    expect(to).toHaveBeenCalledWith({ top: 0, behavior: "instant" });
  });

  it("shows in each Modify only that block's own figures, never another step's inputs", () => {
    // What belongs to other steps: the application, the load and its motion, the requirements,
    // what the product runs from, the motor's kind, and the whole design's file.
    const OTHERS: [string, BlockId[]][] = [
      ["[data-change-application]", []],
      ['input[name="load-kind"]', []],
      ["[data-drop-mission]", []],
      ["[data-req]", []],
      ['input[name="supply-kind"]', []],
      ["[data-save-design]", []],
      ['input[name="kind"]', ["motor"]],
    ];
    app.state.application = "example-mosfet";
    app.setup.devices.find((d) => d.id === "example-mosfet")!.use = "robot joint";
    renderPanel(true);
    const ON: Partial<Record<BlockId, number>> = { switch: DEVICE, motor: MOTOR };
    for (const id of blocksNow().filter((b) => b !== "control")) {
      modifyOf(id);
      // Only the switch and the motor have a step of their own; every other Modify is the design's.
      expect(app.state.step, id).toBe(ON[id] ?? DESIGN);
      for (const [sel, own] of OTHERS)
        if (!own.includes(id)) expect($(`#panel ${sel}`), `${id}'s Modify holds ${sel}`).toBeNull();
      press("#panel [data-modify-done]");
    }
    // The budget's is the power stage's own: the bus, its capacitance, the power it carries, on the design.
    modifyOf("budget");
    expect(app.state.step).toBe(DESIGN);
    expect($('#panel [data-bind="conditions.v_dc"]')).not.toBeNull();
    expect($('#panel [data-bind="sink.c_link_uf"]')).not.toBeNull();
    expect($("#panel .budget-carried")!.textContent).toContain("At the shaft");
  });

  it("says a change on its row with what it moved, and Back to ours restores the block as proposed", async () => {
    for (const [id, change] of Object.entries(CHANGE) as [BlockId, () => void][]) {
      const was = JSON.stringify(app.state);
      modifyOf(id);
      change();
      press("#panel [data-modify-done]");
      await settle();
      renderPanel(true);
      expect($(`#panel [data-block="${id}"] .block-mark`)!.textContent, id).toContain("Modified");
      expect($(`#panel [data-block="${id}"] .block-since`), id).not.toBeNull();
      if (!$(`#block-${id}`)) press(`#panel [data-block-door="${id}"]`);
      expect($(`#block-${id} .block-ours`), id).toBeNull();
      $(`#panel [data-block="${id}"] [data-block-ours]`)!.click();
      const now = JSON.parse(JSON.stringify(app.state)) as Record<string, unknown>;
      const before = JSON.parse(was) as Record<string, unknown>;
      // The steps visited on the way are the walk's, not the block's.
      const differ = Object.keys(now).filter(
        (k) => k !== "visited" && JSON.stringify(now[k]) !== JSON.stringify(before[k]),
      );
      expect(differ, id).toEqual([]);
      expect($(`#panel [data-block="${id}"] .block-mark`), id).toBeNull();
      expect($(`#block-${id} .block-ours`), id).not.toBeNull();
    }
  });

  it("says where an imported figure came from in our words, a needed one with ours used", () => {
    marks.motor = {
      how: "imported",
      file: "motor.yaml",
      ours: "[]",
      figures: [
        { label: "Pole pairs", value: "6", prov: "file" },
        { label: "Phase resistance", value: "0.2", prov: "needed" },
      ],
    };
    const line = document.createElement("div");
    line.innerHTML = markLine("motor");
    expect(line.textContent).toContain("From your file, motor.yaml");
    expect(line.textContent).toContain("Pole pairs: 6 from your file");
    expect(line.textContent).toContain("Phase resistance, ours used: 0.2 needed");
    const words = (["file", "board", "proposed", "needed"] as const).map((p) => provTag(p).replace(/<[^>]+>/g, ""));
    expect(words).toEqual(["from your file", "found on your board", "proposed", "needed"]);
    for (const w of words) expect(w).not.toMatch(/Passes|Undecided|Needs a change|Ruled out/);
  });

  it("says by how much a figure moved only where both say one figure in the same words", () => {
    expect(byHowMuch("4 pole pairs", "6 pole pairs")).toBe("+50 %");
    expect(byHowMuch("5.00 W", "4.00 W")).toBe("−20 %");
    expect(byHowMuch("48 V, 10 A", "60 V, 10 A")).toBe("");
    expect(byHowMuch("92.9 %", "91.0 %")).toBe("");
  });
});

describe("under Modify", () => {
  it("lists every block on its rail, the control included: seven on the mains, six on a DC supply", () => {
    const listed = () =>
      [...document.querySelectorAll<HTMLElement>("#panel .modify-rail button")].map((b) => b.dataset.modifyTo);
    modifyOf("motor");
    expect(listed()).toEqual(["budget", "front_end", "switch", "motor", "supply", "controller", "control"]);
    press("#panel [data-modify-done]");
    app.state.supply = "one-way";
    renderPanel(true);
    modifyOf("motor");
    expect(listed()).toEqual(["budget", "switch", "motor", "supply", "controller", "control"]);
    // The control's press on the rail opens the lab, as its Modify does.
    rail.mockReset();
    press('#panel [data-modify-to="control"]');
    expect(rail).toHaveBeenCalled();
  });

  it("keeps the product drawn beside a block's own step, never the old step's part and its next step", () => {
    modifyOf("motor");
    expect(app.state.step).toBe(MOTOR);
    expect(wanted()).toBe(true);
    const page = document.body.textContent ?? "";
    expect(page).not.toMatch(/Supply and point|Device under test|Losses appear once/);
    expect($("#readouts")!.textContent).toContain("Source to shaft");
  });

  it("says one word for a changed block, on its row and on the line under it", async () => {
    modifyOf("switch");
    app.state.conditions.f_khz = 33;
    press("#panel [data-modify-done]");
    await settle();
    renderPanel(true);
    expect($('#panel [data-block="switch"] .block-own')!.textContent).toBe("modified");
    expect($('#panel [data-block="switch"] .block-mark')!.textContent).toContain("Modified");
    expect([...document.querySelectorAll("#panel .block-own")].map((e) => e.textContent)).not.toContain("your own");
    marks.motor = { how: "imported", file: "motor.yaml", ours: "[]" };
    expect(rowWord("motor")).toBe("from your file");
    expect(rowWord("budget")).toBe("");
    expect(rowWord("budget", true)).toBe("modified");
  });
});

describe("the drawing's strip of blocks and places", () => {
  it("wraps where its presses do not fit, so none is cut by its edge, and gives the drawing its height", () => {
    const css = readFileSync("src/model/model.css", "utf8");
    const rule = /\.model-doors \{([^}]*)\}/.exec(css.slice(css.indexOf("no press is")))![1];
    expect(rule).toContain("flex-wrap: wrap");
    expect(rule).toContain("min-height: 56px");
    expect(rule).not.toMatch(/overflow-x|^\s*height:/m);
    expect(css).toContain("inset: 0 0 var(--strip, 56px)");
    // Measured in the browser at 1440 and 390 by the walk's checks (scripts/checks.mjs, cutChips).
    expect(readFileSync("scripts/checks.mjs", "utf8")).toContain("a press of the drawing's strip cut by its edge");
  });
});
