// @vitest-environment happy-dom
// Parts for every stage (D292, page of 3 Dec): a chip row of the stages with switches on the
// Parts step, each stage's parts ranked on its own duty with figures and no verdict, "Use this
// part" kept where the answer reads it, one's own part joining a stage's ranking, the line's
// blocks pressing to their stage, and on the answer each stage's parts with their levels once
// final. Kept by Save, Open and restore.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

interface Pending {
  route: string;
  body: Record<string, unknown>;
  done: (v: unknown) => void;
}
const sent: Pending[] = vi.hoisted(() => []);
vi.mock("../src/api/transport", async (original) => {
  const real = await original<typeof import("../src/api/transport")>();
  return {
    ...real,
    send: vi.fn(
      (route: string, body: Record<string, unknown>) =>
        new Promise((done) => {
          if (route === "/api/unit/usual") return done({ unit: structuredClone(USUAL) });
          sent.push({ route, body, done });
        }),
    ),
  };
});
// The unit's answer is streamed: here it comes as `send` gives it, its steps let go.
vi.mock("../src/api/stream", async (original) => {
  const real = await original<typeof import("../src/api/stream")>();
  const transport = await import("../src/api/transport");
  return {
    ...real,
    streamed: vi.fn((route: string, body: unknown, _onStep: unknown, signal?: AbortSignal) =>
      transport.send(route, body, signal),
    ),
  };
});
vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "path", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  const more = {
    frontEnd: vi.fn(() => new Promise(() => undefined)),
    addDevice: vi.fn(),
    setup: vi.fn(),
  };
  return { ...real, api: { ...api, ...more, mode: () => "server", keeps: () => true } };
});
vi.mock("../src/engine", async (original) => ({
  ...(await original<typeof import("../src/engine")>()),
  schedule: vi.fn(),
}));

import { api } from "../src/api";
import type { DeviceSummary, FrontEndAnswer, Setup } from "../src/api";
import { addPart } from "../src/actions/parts";
import { designFile } from "../src/designfile";
import { wire } from "../src/events";
import { fromSetupFile, SETUP_VERSION } from "../src/restore";
import { forgetRankings } from "../src/stageparts";
import type { Ranking } from "../src/stageparts";
import { initial, request } from "../src/state";
import { DEVICE, DESIGN, RESULTS } from "../src/steps";
import { app, res, ui } from "../src/store";
import { forgetUnit, held, usualUnit } from "../src/unit/journey";
import type { UnitAnswer, UnitFile } from "../src/unit/types";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { board } from "../src/views/design";
import { forgetPath } from "../src/actions/path";
import { viaApi } from "./pathask.quiet";

const USUAL: UnitFile = vi.hoisted(() => ({
  pack: { chemistry: "lfp", series: 128, capacity: 1000, i_discharge: 400, i_charge: 200, absorber: "resistor" },
  output: { v_ll: 400, f: 50, rated_kva: 100 },
  load: { kw: 80, pf: 0.8, motor_kw: 15, back_kw: 20, unbalance: 100 },
  air: { rated: 40, hot: 50, sink_minutes: 5 },
  cells_cold: 0,
  inverter: { device: "example-sic-module" },
  boost: { device: "example-sic-module", v_bus: 800, phases: 2 },
  aux: { watts: 1500, device: "example-sic-1200", device_low: "example-mosfet-40v", parallel_low: 8, battery_ah: 100 },
  chargers: { count: 2, kw: 7.4, inlet_kw: 14.8, dc_fast_kw: 150, device: "example-sic" },
}));

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const made = (id: string, name: string, v: number): DeviceSummary => ({
  ...structuredClone(setup.devices[0]),
  id,
  name: `made-up ${name}`,
  v_max: v,
  example: true,
});
const DEVICES = [
  made("example-sic-module", "1200 V SiC module", 1200),
  made("example-sic", "650 V SiC MOSFET", 650),
  made("example-sic-1200", "1200 V SiC MOSFET", 1200),
  made("example-mosfet-40v", "40 V MOSFET", 40),
];

const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const all = (s: string) => [...document.querySelectorAll<HTMLElement>(s)];
const press = (s: string) => $<HTMLElement>(s)!.click();
const flush = () => new Promise((r) => setTimeout(r, 0));
const of = (route: string) => sent.filter((p) => p.route === route);

const row = (id: string, over: Partial<Ranking["parts"][number]> = {}): Ranking["parts"][number] => ({
  id,
  name: DEVICES.find((d) => d.id === id)?.name ?? id,
  technology: "SiC MOSFET",
  v_max: 1200,
  current: false,
  note: null,
  level: "ok",
  loss: 617,
  efficiency: 0.99,
  tj_peak: 91,
  tj_max: 175,
  checks: [{ level: "ok", topic: "temperature", message: "fine" }],
  ...over,
});

/** The boost's ranking: the module proposed, two others, one that cannot be. */
const BOOST: Ranking = {
  class: "1200 V modules",
  duty: "80 kW nearly empty, cells at 0 °C, 50 °C air",
  proposed: "example-sic-module",
  parts: [
    row("example-sic-module"),
    row("example-sic-1200", { note: "a discrete part, where such a stage uses a module", loss: 700, tj_peak: 140 }),
    row("example-sic", { level: "fail", refused: "the boost's switches run away thermally", loss: undefined }),
  ],
};

async function takeUnit(): Promise<void> {
  app.state.unit = await usualUnit();
  app.state.application = "unit";
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  wire();
  Element.prototype.scrollIntoView = () => undefined;
  app.setup = { ...structuredClone(setup), devices: [...structuredClone(setup.devices), ...DEVICES] };
  app.state = initial(app.setup);
  sent.length = 0;
  forgetRankings();
  forgetUnit();
  Object.assign(ui, { partsStage: "", stageOwnFor: "", folds: new Map(), reading: null });
  res.frontEnd = null;
  viaApi.on = false;
  forgetPath();
});

describe("the unit's parts, a chip a stage", () => {
  it("repeats the line's stages with switches, each with its dot while its part is the proposed one", async () => {
    await takeUnit();
    app.state.step = DEVICE;
    renderPanel();
    const chips = all(".stage-chips [data-parts-stage]");
    expect(chips.map((c) => c.dataset.partsStage)).toEqual(["boost", "inverter", "aux", "charger"]);
    expect(chips.map((c) => c.textContent.replace(", the part proposed", ""))).toEqual([
      "Boost",
      "AC inverter",
      "12 V supply",
      "Chargers",
    ]);
    expect(chips.every((c) => c.hasAttribute("data-still-proposed"))).toBe(true);
    // The first stage is open, and only its ranking is asked, on its own duty.
    expect($(".stage-chips .is-on")!.dataset.partsStage).toBe("boost");
    expect(of("/api/unit/parts").map((p) => p.body.stage)).toEqual(["boost"]);
    expect(of("/api/unit/parts")[0].body.devices).toBeUndefined();
    // Before the ranking comes, the part in use is said, as made up.
    expect($("#panel .unit-parts")!.textContent).toContain("not a real part");
    expect($("#panel .waiting")).not.toBeNull();
  });

  it("ranks the stage's parts with their figures, the class and the duty, and no verdict", async () => {
    await takeUnit();
    app.state.step = DEVICE;
    renderPanel();
    of("/api/unit/parts")[0].done(BOOST);
    await flush();
    expect($("[data-stage-class]")!.textContent).toBe(
      "Built with 1200 V modules, ranked on 80 kW nearly empty, cells at 0 °C, 50 °C air.",
    );
    const rows = all('[data-stage-parts="boost"] [data-stage-part]');
    expect(rows.map((r) => r.dataset.stagePart)).toEqual(["example-sic-module", "example-sic-1200", "example-sic"]);
    const first = rows[0];
    expect(first.getAttribute("aria-current")).toBe("true");
    expect(first.textContent).toContain("Proposed");
    expect(first.textContent).toContain("In use");
    expect(first.textContent).toContain("617 W lost · hottest junction 91 °C of 175 °C");
    expect(first.querySelector("[data-use-part]")).toBeNull();
    expect(rows[1].textContent).toContain("A discrete part, where such a stage uses a module.");
    expect(rows[2].textContent).toContain("Cannot be: The boost's switches run away thermally.");
    // D270: no verdict word and no level colour before the answer.
    expect($("#panel [data-state]")).toBeNull();
    expect($("#panel")!.textContent).not.toMatch(/Passes|Ruled out|Needs a change/);
    // Each part but the one in use can be used; one that cannot be is never offered.
    expect(rows.map((r) => !!r.querySelector("[data-use-part]"))).toEqual([false, true, false]);
  });

  it("keeps the part used in the unit's file, asks nothing until the answer, and drops the dot", async () => {
    await takeUnit();
    app.state.step = DEVICE;
    renderPanel();
    of("/api/unit/parts")[0].done(BOOST);
    await flush();
    press('[data-use-part="example-sic-1200"]');
    expect(app.state.unit!.boost!.device).toBe("example-sic-1200");
    expect(app.state.unitOwn).toBe(true);
    // The ranking is the stage's figures, whatever part is in it: not asked again; nor the answer.
    expect(of("/api/unit/parts")).toHaveLength(1);
    expect(of("/api/unit")).toHaveLength(0);
    expect($('[data-stage-part="example-sic-1200"]')!.getAttribute("aria-current")).toBe("true");
    expect($('.stage-chips [data-parts-stage="boost"]')!.hasAttribute("data-still-proposed")).toBe(false);
    // The answer is then asked with the part chosen.
    app.state.step = RESULTS;
    renderPanel();
    expect((of("/api/unit")[0].body as unknown as UnitFile).boost!.device).toBe("example-sic-1200");
  });

  it("shows the 12 V supply's two sides under its one chip, each ranked", async () => {
    await takeUnit();
    app.state.step = DEVICE;
    renderPanel();
    press('.stage-chips [data-parts-stage="aux"]');
    expect(all("[data-stage-list]").map((s) => s.dataset.stageList)).toEqual(["aux", "aux_low"]);
    expect(of("/api/unit/parts").map((p) => p.body.stage)).toEqual(["boost", "aux", "aux_low"]);
    expect($(".stage-chips .is-on")!.getAttribute("aria-current")).toBe("true");
    expect(document.activeElement).toBe($('.stage-chips [data-parts-stage="aux"]'));
  });

  it("presses from the power switch's stages to the same stage on Parts", async () => {
    await takeUnit();
    app.state.step = DESIGN;
    app.state.reached = DESIGN;
    board.open = "switch";
    renderPanel();
    press('#panel #block-switch .path-line [data-parts-stage="charger"]');
    expect(app.state.step).toBe(DEVICE);
    expect($(".stage-chips .is-on")!.dataset.partsStage).toBe("charger");
    expect($("#panel h2")!.textContent).toBe("Chargers");
  });

  it("brings one's own part through the same import, and ranks it on the stage beside the proposed", async () => {
    await takeUnit();
    app.state.step = DEVICE;
    renderPanel();
    of("/api/unit/parts")[0].done(BOOST);
    await flush();
    press('[data-stage-own="boost"]');
    // The drive's own ways: the drop and the typed figures.
    expect($("#stage-own-boost #drop")).not.toBeNull();
    expect($("#stage-own-boost details.typed")).not.toBeNull();
    const mine = { ...made("mine", "", 1200), name: "Your 1200 V module", example: false };
    vi.mocked(api.addDevice).mockResolvedValue({ device: mine });
    vi.mocked(api.setup).mockResolvedValue({ ...app.setup, devices: [...app.setup.devices, mine] });
    await addPart(new File(["device"], "mine.device.yaml"));
    expect(app.state.stageOwn).toEqual({ boost: ["mine"] });
    // The drive's parts are not touched.
    expect(app.state.devices).toEqual([]);
    const again = of("/api/unit/parts").at(-1)!;
    expect(again.body.devices).toEqual(["mine", "example-sic-module", "example-sic-1200", "example-sic"]);
    again.done({ ...BOOST, parts: [row("mine", { loss: 500 }), ...BOOST.parts] });
    await flush();
    const ranked = $('[data-stage-part="mine"]')!;
    expect(ranked.textContent).toContain("Your part");
    press('[data-use-part="mine"]');
    expect(app.state.unit!.boost!.device).toBe("mine");
  });
});

describe("the unit's answer, stage by stage", () => {
  const stage = (id: string, level: "ok" | "caution" = "ok") => ({
    id,
    name: id,
    part: "a part",
    loss: 100,
    efficiency: 0.99,
    tj_peak: 90,
    tj_max: 175,
    said: "",
    level,
    checks: level === "ok" ? [] : [{ level, topic: "temperature" as const, message: "warm" }],
  });
  const answer = (unit: UnitFile): UnitAnswer => ({
    outcome: "passes",
    level: "caution",
    said: "80 kW",
    first: null,
    figures: {
      kw: 80,
      v_ll: 400,
      hours: 4,
      efficiency: 0.97,
      held_kw: 100,
      rated_kw: 80,
      charge_hours: null,
      fast_hours: null,
      energy_kwh: 400,
      plugged_hours: null,
      endless_kw: null,
      spells: [],
    },
    interactions: [],
    stages: [stage("pack"), stage("boost", "caution"), stage("inverter")],
    unit,
  });

  it("lists each stage's inductors and transformer with what they lose, rise and take", async () => {
    await takeUnit();
    app.state.step = RESULTS;
    renderPanel();
    const wound = (id: string, name: string, count: number, volume: number) => ({
      id,
      name,
      count,
      loss: 319.4,
      volume,
      rise: 54.6,
      core: "3 × C19/25/85/35",
      material: "iron-based amorphous, cut core",
      said: "",
      level: "ok" as const,
    });
    const a = answer(structuredClone(app.state.unit!));
    a.stages[1] = { ...a.stages[1], passives: [wound("inductor", "inductors", 2, 3.355e-3)] };
    a.stages[2] = { ...a.stages[2], passives: [wound("transformer", "transformer", 1, 22e-6)] };
    of("/api/unit")[0].done(a);
    await flush();
    const table = $(".unit-passives")!;
    expect(table.getAttribute("aria-labelledby")).toBe("unit-passives-h");
    expect($("#unit-passives-h")!.textContent).toBe("Inductors, transformers and capacitors");
    const rows = [...table.querySelectorAll("tbody tr")].map((r) => [...r.children].map((c) => c.textContent));
    expect(rows).toEqual([
      ["Boost: 2 × inductors", "3 × C19/25/85/35, iron-based amorphous, cut core", "319 W", "55 K", "3.4 L"],
      ["AC inverter: transformer", "3 × C19/25/85/35, iron-based amorphous, cut core", "319 W", "55 K", "22 cm³"],
    ]);
  });

  it("shows no table of wound parts where the answer lists none", async () => {
    await takeUnit();
    app.state.step = RESULTS;
    renderPanel();
    of("/api/unit")[0].done(answer(structuredClone(app.state.unit!)));
    await flush();
    expect($(".unit-stages")).not.toBeNull();
    expect($(".unit-passives")).toBeNull();
  });

  it("presses each stage's finding to its chip, and folds its parts with levels once final", async () => {
    await takeUnit();
    app.state.step = RESULTS;
    renderPanel();
    // While the answer is worked out, nothing of a stage's parts is asked.
    expect($('[data-fold="stage-parts-boost"]')).toBeNull();
    of("/api/unit")[0].done(answer(structuredClone(app.state.unit!)));
    await flush();
    expect($('.unit-findings [data-parts-stage="boost"]')).not.toBeNull();
    const fold = $<HTMLDetailsElement>('[data-fold="stage-parts-boost"]')!;
    expect(fold.textContent).toContain("Parts on this stage");
    expect(of("/api/unit/parts")).toHaveLength(0);
    fold.open = true;
    fold.dispatchEvent(new Event("toggle"));
    await flush();
    expect(of("/api/unit/parts").map((p) => p.body.stage)).toEqual(["boost"]);
    of("/api/unit/parts")[0].done(BOOST);
    await flush();
    const rows = all('[data-fold="stage-parts-boost"] [data-stage-part]');
    expect(rows.map((r) => r.querySelector("[data-state]")?.getAttribute("data-state"))).toEqual([
      "pass",
      "pass",
      "ruled-out",
    ]);
    expect($('[data-fold="stage-parts-boost"] [data-use-part]')).toBeNull();
    press('.unit-findings [data-parts-stage="boost"]');
    expect(app.state.step).toBe(DEVICE);
    expect($(".stage-chips .is-on")!.dataset.partsStage).toBe("boost");
    // A change makes the answer not final: the levels go until it is again.
    press('[data-use-part="example-sic-1200"]');
    app.state.step = RESULTS;
    renderPanel();
    expect($("#panel .verdict-line.is-held")).not.toBeNull();
    // The last answer's folds stay in their place, stale and not pressed, until the new one lands.
    expect($('[data-fold="stage-parts-boost"]')!.closest("#unit-depth[inert]")).not.toBeNull();
    expect(held.asking).toBe(true);
  });
});

describe("a drive's front end on the mains", () => {
  const FRONT: FrontEndAnswer = {
    mains: { v: 230, f: 50, phases: 1 },
    recommended: "boost",
    why: "",
    chosen: "boost",
    v_dc: 390,
    v_dc_given: false,
    choices: [
      { id: "rectifier", name: "Rectifier", about: "", shapes: false, returns: false, level: "ok" },
      { id: "boost", name: "Boost PFC", about: "", shapes: true, returns: false, level: "ok" },
    ],
    result: { name: "Boost PFC", checks: [], loss: 9, v_dc: 390 } as unknown as FrontEndAnswer["result"],
    lever: null,
  };

  function onTheMains(): void {
    Object.assign(app.state, {
      supply: "mains",
      devices: ["example"],
      added: ["example"],
      lead: "example",
      application: "example",
      step: DEVICE,
    });
    vi.mocked(api.frontEnd).mockResolvedValue(FRONT);
  }

  it("adds the front end's chip once its circuit switches, and keeps the inverter's step as it was", async () => {
    onTheMains();
    renderPanel();
    await flush();
    renderPanel(true);
    expect(all(".stage-chips [data-parts-stage]").map((c) => c.dataset.partsStage)).toEqual(["inverter", "front_end"]);
    // The inverter's step under its chip is today's, its hooks kept.
    expect($("#panel h2")!.textContent).toBe("The device you want to test");
    expect($('#panel input[data-device="example"]')).not.toBeNull();
    expect($('.stage-chips [data-parts-stage="inverter"]')!.hasAttribute("data-still-proposed")).toBe(true);
    press('.stage-chips [data-parts-stage="front_end"]');
    const asked = of("/api/front-end/parts")[0];
    expect(asked.body.device).toBe("example");
    // Until one is chosen, the front end runs on the inverter's part, as before.
    expect((asked.body.front_end as Record<string, unknown>).device).toBeNull();
    asked.done({
      topology: "boost",
      switches: true,
      class: "650 V discrete parts",
      proposed: "example-sic",
      parts: [row("example-sic"), row("example", { note: "a module, where such a stage uses discrete parts" })],
    });
    await flush();
    expect($('[data-stage-part="example"]')!.getAttribute("aria-current")).toBe("true");
    expect($('[data-stage-part="example-sic"]')!.textContent).toContain("Proposed");
    // The proposal is known, and the part in use is not it: no dot.
    expect($('.stage-chips [data-parts-stage="front_end"]')!.hasAttribute("data-still-proposed")).toBe(false);
    press('[data-use-part="example-sic"]');
    expect(app.state.conditions.fe_device).toBe("example-sic");
    // The answer's front end and path are asked with it.
    expect((request(app.state) as { front_end: { device: string } }).front_end.device).toBe("example-sic");
    expect(designFile(app.state, new Set(["example", "example-sic"]), "example")).toContain('device: "example-sic"');
  });
});

describe("kept with the page", () => {
  it("carries the stages' parts through a setup file, and drops one this page does not hold on restore", () => {
    const state = initial(app.setup);
    state.conditions.fe_device = "example-sic";
    state.stageOwn = { boost: ["example-sic-1200"], charger: ["gone"] };
    const opened = fromSetupFile({ app: "MotionSim", setup: SETUP_VERSION, state }, app.setup)!;
    expect(opened.conditions.fe_device).toBe("example-sic");
    expect(opened.stageOwn).toEqual({ boost: ["example-sic-1200"], charger: ["gone"] });
    state.conditions.fe_device = "gone";
    vi.stubGlobal("localStorage", {
      getItem: () => JSON.stringify({ ...state, walk: 2 }),
      setItem: () => undefined,
      removeItem: () => undefined,
    });
    return import("../src/restore").then(({ restore }) => {
      const back = restore(app.setup);
      expect(back.conditions.fe_device).toBe("");
      expect(back.stageOwn).toEqual({ boost: ["example-sic-1200"] });
    });
  });
});
