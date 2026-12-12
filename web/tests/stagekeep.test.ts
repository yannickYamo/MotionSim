// @vitest-environment happy-dom
// Parts for every stage (D292, page of 3 Dec), as the review left it: the dot after a reload, a
// part that cannot be never offered, no rows of an earlier question shown as current, the front
// end's chip while a part of its own is chosen, that part let go with the mains or the
// application, and the stages' parts kept, renamed and let go by Save, Open, restore and Clear.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

interface Pending {
  route: string;
  body: Record<string, unknown>;
  done: (v: unknown) => void;
  fail: (e: unknown) => void;
}
const sent: Pending[] = vi.hoisted(() => []);
const saved: Blob[] = vi.hoisted(() => []);
vi.mock("../src/api/transport", async (original) => {
  const real = await original<typeof import("../src/api/transport")>();
  return {
    ...real,
    send: vi.fn(
      (route: string, body: Record<string, unknown>) =>
        new Promise((done, fail) => {
          if (route === "/api/unit/usual") return done({ unit: structuredClone(USUAL) });
          sent.push({ route, body, done, fail });
        }),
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
    bring: vi.fn(),
    forget: vi.fn(),
    reading: vi.fn(),
  };
  return { ...real, api: { ...api, ...more, mode: () => "server", keeps: () => true } };
});
vi.mock("../src/engine", async (original) => ({
  ...(await original<typeof import("../src/engine")>()),
  schedule: vi.fn(),
}));
vi.mock("../src/actions/reports", async (original) => ({
  ...(await original<typeof import("../src/actions/reports")>()),
  download: vi.fn((blob: Blob) => void saved.push(blob)),
}));

import { api, Refused } from "../src/api";
import type { DeviceSummary, FrontEndAnswer, KeptPart, Setup } from "../src/api";
import { clearEverything, openSetup, saveSetup } from "../src/actions/setup";
import { wire } from "../src/events";
import { firstUse } from "../src/events/first";
import { keptBack, restore, SETUP_VERSION } from "../src/restore";
import { stagePartsRenamed } from "../src/stagekeep";
import { forgetRankings } from "../src/stageparts";
import type { Ranking } from "../src/stageparts";
import { initial, KEY } from "../src/state";
import type { State } from "../src/state";
import { DEVICE } from "../src/steps";
import { app, res, ui } from "../src/store";
import { forgetUnit, takeUnit, usualNow, usualUnit } from "../src/unit/journey";
import type { UnitFile } from "../src/unit/types";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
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
const made = (id: string, name: string, v: number, example = true): DeviceSummary => ({
  ...structuredClone(setup.devices[0]),
  id,
  name: example ? `made-up ${name}` : name,
  v_max: v,
  example,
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
const chipIds = () => all(".stage-chips [data-parts-stage]").map((c) => c.dataset.partsStage);
const dotted = () => all(".stage-chips [data-still-proposed]").map((c) => c.dataset.partsStage);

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
  checks: [],
  ...over,
});

const BOOST: Ranking = {
  class: "1200 V modules",
  duty: "80 kW nearly empty",
  proposed: "example-sic-module",
  parts: [row("example-sic-module"), row("example-sic-1200", { loss: 700 })],
};

/** A drive on the mains, its front end's answer as given. */
function onTheMains(front: FrontEndAnswer): void {
  Object.assign(app.state, {
    supply: "mains",
    devices: ["example"],
    added: ["example"],
    lead: "example",
    application: "example",
    step: DEVICE,
  });
  vi.mocked(api.frontEnd).mockResolvedValue(front);
}

const FRONT = (chosen: "rectifier" | "boost"): FrontEndAnswer => ({
  mains: { v: 230, f: 50, phases: 1 },
  recommended: chosen,
  why: "",
  chosen,
  v_dc: 325,
  v_dc_given: false,
  choices: [
    { id: "rectifier", name: "Rectifier", about: "", shapes: false, returns: false, level: "ok" },
    { id: "boost", name: "Boost PFC", about: "", shapes: true, returns: false, level: "ok" },
  ],
  result: { name: "Rectifier", checks: [], loss: 9, v_dc: 325 } as unknown as FrontEndAnswer["result"],
  lever: null,
});

/** The browser's storage, played by the test: what it holds by key. */
function storage(held: Record<string, string> = {}): void {
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => held[k] ?? null,
    setItem: (k: string, v: string) => void (held[k] = v),
    removeItem: (k: string) => void delete held[k],
  });
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  storage();
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  wire();
  Element.prototype.scrollIntoView = () => undefined;
  app.setup = { ...structuredClone(setup), devices: [...structuredClone(setup.devices), ...DEVICES] };
  app.state = initial(app.setup);
  sent.length = 0;
  saved.length = 0;
  forgetRankings();
  forgetUnit();
  Object.assign(ui, { partsStage: "", stageOwnFor: "", folds: new Map(), reading: null });
  res.frontEnd = null;
  viaApi.on = false;
  forgetPath();
  vi.mocked(api.forget).mockClear();
});

// First of the file: the usual unit is not known until a test asks for it.
describe("the dot after a reload", () => {
  it("claims no part proposed until the usual unit is known, and asks for it", async () => {
    expect(usualNow()).toBeNull();
    // A unit restored from the browser, its parts the usual unit's, the usual unit not yet asked.
    app.state.unit = structuredClone(USUAL);
    app.state.application = "unit";
    app.state.step = DEVICE;
    renderPanel();
    expect(chipIds()).toEqual(["boost", "inverter", "aux", "charger"]);
    expect(dotted()).toEqual([]);
    expect($(".stage-chips")!.textContent).not.toContain("the part proposed");
    await flush();
    expect(usualNow()).not.toBeNull();
    expect(dotted()).toEqual(["boost", "inverter", "aux", "charger"]);
  });
});

describe("what a ranking offers", () => {
  it("never offers to use a part that cannot be, such as one the engine does not hold", async () => {
    app.state.unit = await usualUnit();
    app.state.application = "unit";
    app.state.step = DEVICE;
    renderPanel();
    const gone = row("gone", { level: "fail", refused: "No part called gone is here", loss: undefined });
    of("/api/unit/parts")[0].done({ ...BOOST, parts: [...BOOST.parts, gone] });
    await flush();
    const refused = $('[data-stage-part="gone"]')!;
    expect(refused.textContent).toContain("Cannot be: No part called gone is here.");
    expect(refused.querySelector("[data-use-part]")).toBeNull();
    expect($('[data-stage-part="example-sic-1200"] [data-use-part]')).not.toBeNull();
  });

  it("shows no rows of the last ranking as current once the next is refused", async () => {
    app.state.unit = await usualUnit();
    app.state.application = "unit";
    app.state.step = DEVICE;
    renderPanel();
    of("/api/unit/parts")[0].done(BOOST);
    await flush();
    expect($("#panel")!.textContent).toContain("617 W lost");
    // A figure of the unit changed: the stage is ranked again; the last rows stay, dimmed.
    app.state.unit.load.kw = 95;
    renderPanel();
    expect($('[data-stage-list="boost"]')!.classList.contains("is-stale")).toBe(true);
    of("/api/unit/parts")[1].fail(new Refused("This unit cannot be worked out", "Lower the load", ""));
    await flush();
    const list = $('[data-stage-list="boost"]')!;
    expect(list.classList.contains("is-stale")).toBe(false);
    expect(list.textContent).toContain("This unit cannot be worked out. Lower the load.");
    expect(list.textContent).not.toContain("617 W lost");
    expect(list.querySelector("[data-use-part]")).toBeNull();
    expect(list.querySelector('[data-stage-part="example-sic-1200"]')).toBeNull();
  });

  it("shows no rows of the last ranking as current once the next is not worked out", async () => {
    app.state.unit = await usualUnit();
    app.state.application = "unit";
    app.state.step = DEVICE;
    renderPanel();
    of("/api/unit/parts")[0].done(BOOST);
    await flush();
    app.state.unit.load.kw = 95;
    renderPanel();
    of("/api/unit/parts")[1].fail(new Error("the engine stopped"));
    await flush();
    const list = $('[data-stage-list="boost"]')!;
    expect(list.querySelector("[data-stage-retry]")).not.toBeNull();
    expect(list.textContent).not.toContain("617 W lost");
    expect(list.querySelector("[data-use-part]")).toBeNull();
  });
});

describe("the front end's own part", () => {
  it("keeps the chip once the front end switches nothing, with a way back to the inverter's part", async () => {
    onTheMains(FRONT("rectifier"));
    app.state.conditions.fe_device = "example-sic";
    renderPanel();
    await flush();
    renderPanel(true);
    expect(chipIds()).toEqual(["inverter", "front_end"]);
    press('.stage-chips [data-parts-stage="front_end"]');
    const back = $("[data-inverter-part]")!;
    expect(back.textContent).toBe("Use the inverter's part");
    back.click();
    expect(app.state.conditions.fe_device).toBe("");
    // The front end switches nothing and runs on the inverter's part: its chip goes, and one
    // stage alone is no choice, so the row goes with it; the keyboard is on the heading.
    expect(chipIds()).toEqual([]);
    expect(document.activeElement).toBe($("#panel h2"));
  });

  it("offers the way back wherever the front end has its own part, and not before", async () => {
    onTheMains(FRONT("boost"));
    renderPanel();
    await flush();
    renderPanel(true);
    press('.stage-chips [data-parts-stage="front_end"]');
    expect($("[data-inverter-part]")).toBeNull();
    app.state.conditions.fe_device = "example-sic";
    renderPanel(true);
    expect($("[data-inverter-part]")).not.toBeNull();
  });

  const choose = (bind: string, value: string) => {
    $("#panel")!.insertAdjacentHTML("beforeend", `<input type="radio" data-bind="${bind}" value="${value}" checked>`);
    $(`#panel [data-bind="${bind}"][value="${value}"]`)!.dispatchEvent(new Event("change", { bubbles: true }));
  };

  it("is let go with the front end's circuit, on another supply or count of mains phases", () => {
    onTheMains(FRONT("boost"));
    renderPanel();
    app.state.conditions.fe_device = "example-sic";
    choose("conditions.mains_phases", "3");
    expect(app.state.conditions.fe_device).toBe("");
    app.state.conditions.fe_device = "example-sic";
    choose("supply", "battery");
    expect(app.state.conditions.fe_device).toBe("");
  });

  it("is let go when another application is taken, or the unit", async () => {
    onTheMains(FRONT("boost"));
    app.state.conditions.fe_device = "example-sic";
    ui.firstPick = "example-mosfet";
    firstUse();
    expect(app.state.application).toBe("example-mosfet");
    expect(app.state.conditions.fe_device).toBe("");
    app.state.conditions.fe_device = "example-sic";
    await takeUnit();
    expect(app.state.conditions.fe_device).toBe("");
  });
});

/** A state with the stages' parts set: the unit's slots, the front end's and those brought. */
function withStageParts(over: Partial<UnitFile> = {}): State {
  const state = initial(app.setup);
  state.unit = { ...structuredClone(USUAL), ...over };
  state.application = "unit";
  state.conditions.fe_device = "fe-own";
  state.stageOwn = { boost: ["mine"], charger: ["gone"] };
  return state;
}

describe("the stages' parts, kept with the page", () => {
  it("sends a unit's part the page does not hold back to the usual unit's, on restore", async () => {
    await usualUnit();
    const state = withStageParts({ boost: { ...USUAL.boost!, device: "gone" } });
    storage({ [KEY]: JSON.stringify(state) });
    const back = restore(app.setup);
    expect(back.unit!.boost!.device).toBe("example-sic-module");
    expect(back.unit!.aux!.device).toBe("example-sic-1200");
    expect(back.conditions.fe_device).toBe("");
    expect(back.stageOwn).toEqual({});
  });

  it("brings a stage's own parts back after a reload, and lets go of those it cannot", async () => {
    await usualUnit();
    const state = withStageParts({
      boost: { ...USUAL.boost!, device: "gone" },
      aux: { ...USUAL.aux!, device: "mine" },
    });
    const part = (id: string): KeptPart => ({ id, route: "/api/device", body: { name: `${id}.yaml`, text: id } });
    const brought: string[] = [];
    const engine = {
      bring: vi.fn((p: KeptPart) => Promise.resolve(void brought.push(p.id))),
      setup: vi.fn(() =>
        Promise.resolve({ ...app.setup, devices: [...app.setup.devices, made("mine", "Mine", 1200, false)] }),
      ),
      save: vi.fn(),
    };
    await keptBack(state, app.setup, [part("mine"), part("other")], engine);
    expect(brought).toEqual(["mine"]);
    expect(state.unit!.aux!.device).toBe("mine");
    expect(state.unit!.boost!.device).toBe("example-sic-module");
    expect(state.stageOwn).toEqual({ boost: ["mine"] });
    expect(state.conditions.fe_device).toBe("");
    expect(engine.save).toHaveBeenCalledWith(state);
  });

  it("renames the stages' parts brought again, the unit's slots among them", async () => {
    await usualUnit();
    const state = withStageParts({
      boost: { ...USUAL.boost!, device: "mine" },
      aux: { ...USUAL.aux!, device: "gone" },
    });
    const to = (id: string) => (id === "mine" ? "mine-2" : id);
    const known = new Set([...app.setup.devices.map((d) => d.id), "mine-2"]);
    const next = stagePartsRenamed(state, to, known, usualNow());
    expect(next.unit!.boost!.device).toBe("mine-2");
    expect(next.unit!.aux!.device).toBe("example-sic-1200");
    expect(next.unit!.aux!.device_low).toBe("example-mosfet-40v");
    expect(next.stageOwn).toEqual({ boost: ["mine-2"] });
    expect(next.conditions!.fe_device).toBe("");
    // Where the usual unit is not known, the slot is left empty: the engine takes the usual's part.
    expect(stagePartsRenamed(state, to, known).unit!.aux!.device).toBe("");
  });

  it("opens a setup with the stages' parts under the ids they are brought again under", async () => {
    await usualUnit();
    const state = withStageParts({ boost: { ...USUAL.boost!, device: "mine" } });
    const parts = [{ id: "mine", route: "/api/device", body: { name: "mine.device.yaml", text: "mine" } }];
    const file = new File([JSON.stringify({ app: "MotionSim", setup: SETUP_VERSION, state, parts })], "s.json");
    vi.mocked(api.bring).mockResolvedValue({ device: made("mine-2", "Mine", 1200, false) });
    vi.mocked(api.setup).mockResolvedValue({
      ...app.setup,
      devices: [...app.setup.devices, made("mine-2", "Mine", 1200, false)],
    });
    await openSetup(file);
    expect(app.state.unit!.boost!.device).toBe("mine-2");
    expect(app.state.stageOwn).toEqual({ boost: ["mine-2"] });
    expect(app.state.conditions.fe_device).toBe("");
  });

  it("saves the stages' parts in the setup, each carried once", async () => {
    app.state = withStageParts();
    app.state.added = ["example"];
    vi.mocked(api.reading).mockImplementation((id: string) =>
      Promise.resolve({ file: { name: `${id}.yaml`, text: id } } as never),
    );
    await saveSetup();
    const written = JSON.parse(await saved[0].text()) as { parts: { id: string }[]; state: State };
    expect(written.parts.map((p) => p.id).sort()).toEqual(
      [
        "example",
        "fe-own",
        "example-sic-module",
        "example-sic-1200",
        "example-mosfet-40v",
        "example-sic",
        "mine",
        "gone",
      ].sort(),
    );
    expect(written.state.stageOwn).toEqual({ boost: ["mine"], charger: ["gone"] });
  });

  it("forgets the parts only a stage holds when everything is cleared", () => {
    app.state = withStageParts();
    app.state.added = ["example"];
    clearEverything();
    const forgotten = vi.mocked(api.forget).mock.calls.map(([id]) => id);
    expect(forgotten).toEqual(expect.arrayContaining(["example", "fe-own", "mine", "gone"]));
    expect(app.state.stageOwn).toEqual({});
  });
});
