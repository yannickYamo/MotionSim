// @vitest-environment happy-dom
// The battery power unit walked as a drive is: its tile among the drives, its practice card with
// its power path, its line with the boost a press away, its parts said as made up, its duty under
// the one switch, and its answer asked on the answer step and only there, said in the one
// vocabulary once final. Kept and restored with the page.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

interface Pending {
  done: (v: unknown) => void;
  fail: (e: Error) => void;
  signal?: AbortSignal;
}
const asked: string[] = vi.hoisted(() => []);
const reply: {
  unit: ((v: unknown) => void) | null;
  step: ((s: unknown) => void) | null;
  all: Pending[];
  control: Pending[];
  beside: Pending[];
  judged: Pending[];
  bank: Pending[];
  judgedStep?: (s: unknown) => void;
} = vi.hoisted(() => ({
  unit: null,
  step: null,
  all: [],
  control: [],
  beside: [],
  judged: [],
  bank: [],
}));
vi.mock("../src/api/transport", async (original) => {
  const real = await original<typeof import("../src/api/transport")>();
  const waiting = (into: Pending[], signal?: AbortSignal) =>
    new Promise((done, fail) => into.push({ done, fail, signal }));
  return {
    ...real,
    send: vi.fn((route: string, _body: unknown, signal?: AbortSignal) => {
      asked.push(route);
      if (route === "/api/unit/usual") return Promise.resolve({ unit: structuredClone(USUAL) });
      if (route === "/api/unit/control") return waiting(reply.control);
      if (route === "/api/unit/beside") return waiting(reply.beside);
      if (route === "/api/unit/judged") return waiting(reply.judged);
      if (route === "/api/unit/bank") return waiting(reply.bank);
      if (route === "/api/unit") {
        const p = waiting(reply.all, signal);
        reply.unit = reply.all.at(-1)!.done;
        return p;
      }
      return new Promise(() => undefined);
    }),
  };
});
// The unit's answer is streamed: its steps go to whoever the test hands them to, and the answer
// comes as `send` gives it.
vi.mock("../src/api/stream", async (original) => {
  const real = await original<typeof import("../src/api/stream")>();
  const transport = await import("../src/api/transport");
  return {
    ...real,
    streamed: vi.fn((route: string, body: unknown, onStep: (s: unknown) => void, signal?: AbortSignal) => {
      if (route === "/api/unit") reply.step = onStep;
      else reply.judgedStep = onStep;
      return transport.send(route, body, signal);
    }),
  };
});
vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = [
    "stage",
    "proposal",
    "cycle",
    "suggest",
    "loads",
    "fit",
    "map",
    "recommend",
    "path",
    "frontEnd",
    "requirements",
  ];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  return { ...real, api: { ...api, mode: () => "server", keeps: () => true } };
});

import { api, type Setup } from "../src/api";
import { fromSetupFile, SETUP_VERSION } from "../src/restore";
import { exported } from "../src/unit/views";
import { actionsOf } from "../src/unit/answer";
import { wire } from "../src/events";
import { schedule } from "../src/engine";
import { initial, save } from "../src/state";
import { restore } from "../src/restore";
import { APPLICATION, DEVICE, LOAD, MOTOR, DESIGN, REQUIREMENTS, RESULTS, SUPPLY } from "../src/steps";
import { goTo } from "../src/actions";
import { board } from "../src/views/design";
import { app, ui } from "../src/store";
import { forgetUnit, timeKept } from "../src/unit/journey";
import type { UnitAnswer, UnitFile } from "../src/unit/types";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { renderRail } from "../src/views/rail";

const USUAL: UnitFile = vi.hoisted(() => ({
  pack: { chemistry: "lfp", series: 128, capacity: 1000, i_discharge: 400, i_charge: 200, absorber: "resistor" },
  output: { v_ll: 400, f: 50, rated_kva: 100 },
  load: { kw: 80, pf: 0.8, motor_kw: 15, back_kw: 20, unbalance: 100 },
  air: { rated: 40, hot: 50, sink_minutes: 5 },
  cells_cold: 0,
  inverter: { device: "example-sic-module" },
  boost: { device: "example-sic-module", v_bus: 800, phases: 2 },
  aux: {
    watts: 1500,
    device: "example-sic-module",
    device_low: "example-mosfet-40v",
    parallel_low: 8,
    battery_ah: 100,
  },
  chargers: { count: 2, kw: 7.4, inlet_kw: 14.8, dc_fast_kw: 150, device: "example-sic" },
}));

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const store = new Map<string, string>();

const stage = (id: string, level: "ok" | "caution" | "fail" = "ok") => ({
  id,
  name: id,
  part: "a part",
  loss: 100,
  efficiency: 0.99,
  tj_peak: 90,
  tj_max: 175,
  said: "",
  level,
  checks: level === "ok" ? [] : [{ level, topic: "current", message: "over its rating" }],
});

function answer(over: Partial<UnitAnswer> = {}): UnitAnswer {
  return {
    outcome: "passes",
    level: "ok",
    said: "80 kW at 400 V for 4.6 h on one charge",
    first: null,
    figures: {
      kw: 80,
      v_ll: 400,
      hours: 4.6,
      efficiency: 0.968,
      held_kw: 100,
      rated_kw: 80,
      charge_hours: 28.3,
      fast_hours: 4.5,
      energy_kwh: 400,
      plugged_hours: null,
      endless_kw: 14,
      spells: [],
    },
    interactions: [
      { id: "bus", title: "The voltage the bus makes", level: "ok", said: "held" },
      { id: "heat", title: "Heat in hot air", level: "ok", said: "held" },
    ],
    stages: ["pack", "boost", "inverter", "aux", "charger"].map((id) => stage(id)),
    unit: structuredClone(USUAL),
    ...over,
  };
}

const $ = <T extends HTMLElement = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $(s)!.click();
const flush = () => new Promise((done) => setTimeout(done, 0));
const change = (s: string) => {
  const el = $<HTMLInputElement>(s)!;
  el.checked = true;
  el.dispatchEvent(new Event("change", { bubbles: true }));
};

beforeEach(() => {
  board.open = "";
  asked.length = 0;
  reply.unit = null;
  reply.all.length = 0;
  reply.control.length = 0;
  reply.beside.length = 0;
  reply.judged.length = 0;
  reply.bank.length = 0;
  exported.said = exported.key = "";
  timeKept.key = timeKept.html = "";
  store.clear();
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => store.set(k, v),
    removeItem: (k: string) => store.delete(k),
  });
  Element.prototype.scrollIntoView = () => undefined;
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  wire();
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(ui, { firstRun: true, firstPick: "", tiles: false, yourPart: false });
  forgetUnit();
  app.state.step = APPLICATION;
  renderPanel();
  renderRail();
});

/** From the tile to the unit's power path: two presses. */
/** The design, its power switch's door open: where a unit's stages are taken out and put back. */
function toSwitch(): void {
  board.open = "switch";
  goTo(DESIGN);
}

async function take(): Promise<void> {
  press('[data-first-app="unit"]');
  await flush();
  press("[data-unit-use]");
  await flush();
}

describe("the battery power unit on the walk", () => {
  it("is a tile among the drives, and its card gives each stage with a reason", async () => {
    expect($('.app-tiles [data-first-app="unit"]')!.textContent).toBe("Battery power unit");
    press('[data-first-app="unit"]');
    await flush();
    const rows = [...document.querySelectorAll("#panel .practice-name")].map((x) => x.textContent);
    // The power path's chain is the design's to draw: the card gives each stage and why.
    expect(rows).not.toContain("Power path");
    expect(rows).toEqual(expect.arrayContaining(["Battery", "Boost", "AC inverter", "Chargers", "12 V supply"]));
    // Nothing is worked out before the answer step: only the usual files were asked, once for
    // each product walked as a unit, with the tiles.
    expect(asked).toEqual(Array(4).fill("/api/unit/usual"));
    expect(app.state.unit).toBeNull();
  });

  it("takes the design to what it must do, then its blocks as its power flows, the boost a press", async () => {
    await take();
    expect(app.state.step).toBe(REQUIREMENTS);
    expect(app.state.application).toBe("unit");
    expect(app.state.unitOwn).toBe(false);
    press("#panel .actions .primary");
    expect(app.state.step).toBe(DESIGN);
    // Its blocks are its own, in the order its power flows: no motor among them.
    const rows = () => [...document.querySelectorAll<HTMLElement>("#panel .blocks > li")];
    const blocks = () => rows().map((b) => b.dataset.block);
    const all = ["battery", "charger", "dcdc", "bus", "inverter", "output", "aux", "controller", "control"];
    expect(blocks()).toEqual(all);
    press('#panel [data-block-door="bus"]');
    // On the design's step nothing is judged.
    expect($("#panel .path-level")).toBeNull();
    expect($("#panel select")).toBeNull();
    // Its stages taken out under the bus's Modify: out, and in again as it was.
    press('#block-bus [data-act="modify"]');
    expect($("#panel .modify-head")!.textContent).toContain("DC bus");
    change('input[name="boost"][value="off"]');
    expect(app.state.unit!.boost).toBeNull();
    expect(app.state.unitOwn).toBe(true);
    change('input[name="boost"][value="on"]');
    expect(app.state.unit!.boost).toEqual(USUAL.boost);
    expect(asked).not.toContain("/api/unit");
    // Out again and Done: the stage's block is gone and the bus says it was modified; ours puts
    // the boost back, and its block with it.
    change('input[name="boost"][value="off"]');
    press("#panel [data-modify-done]");
    expect(blocks()).toEqual(all.filter((b) => b !== "dcdc"));
    expect($('#panel [data-block="bus"] .block-mark')!.textContent).toContain("Modified");
    press('#panel [data-block="bus"] [data-block-ours]');
    expect(app.state.unit!.boost).toEqual(USUAL.boost);
    expect(blocks()).toEqual(all);
  });

  it("says each stage's part as made up, and sets its duty under the one switch, nothing of a drive's", async () => {
    // The stage's part is one of the made-up parts the engine holds (D292): said as made up.
    app.setup.devices.push({ ...structuredClone(setup.devices[0]), id: "example-sic-module", example: true });
    await take();
    goTo(DEVICE);
    expect($("#panel .unit-parts")!.textContent).toContain("not a real part");
    goTo(MOTOR);
    const sections = [...document.querySelectorAll(".duty-switch button")].map((b) => b.textContent);
    expect(sections).toEqual(["Loads", "Battery", "Air"]);
    expect($('[data-bind^="motors."]')).toBeNull();
    expect($("#unit-load-kw")).not.toBeNull();
    press(`[data-duty="${SUPPLY}"]`);
    expect($("#unit-pack-series")).not.toBeNull();
    expect($("#unit-aux-battery_ah")).not.toBeNull();
    press(`[data-duty="${LOAD}"]`);
    expect($("#unit-cells_cold-cells_cold")).not.toBeNull();
    expect(asked).not.toContain("/api/unit");
  });

  it("is answered on the answer step only, with no verdict word until the answer is final", async () => {
    await take();
    goTo(MOTOR);
    press(`[data-step="${RESULTS}"]`);
    expect(asked.filter((r) => r === "/api/unit")).toHaveLength(1);
    expect($("#panel [data-state]")).toBeNull();
    expect($("#verdict-strip")!.textContent).toBe("Working out…");
    expect($("#verdict-strip [data-state]")).toBeNull();
    expect($("#panel .working-said")!.textContent).toContain("Working out the whole unit");
    reply.unit!(answer());
    await flush();
    const line = $("#panel .verdict-line")!;
    expect(line.textContent).toContain("example parts");
    expect(line.querySelector("[data-state]")!.getAttribute("data-state")).toBe("pass");
    expect($("#verdict-strip")!.textContent).toContain("Passes");
    // The line carries each stage's mark on the answer.
    expect(document.querySelectorAll("#panel .path-answer .path-level").length).toBeGreaterThanOrEqual(3);
    // Opened again, it is not asked again.
    goTo(LOAD);
    press(`[data-step="${RESULTS}"]`);
    expect(asked.filter((r) => r === "/api/unit")).toHaveLength(1);
  });

  it("asks each stage's other ways once the answer is in, holding their places, then draws them", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    expect(asked).not.toContain("/api/unit/beside");
    reply.unit!(answer());
    await flush();
    // Asked once the answer is final; meanwhile each chart's place is held, at its size.
    expect(asked.filter((r) => r === "/api/unit/beside")).toHaveLength(1);
    expect(document.querySelectorAll("#panel .tradeoff.is-held")).toHaveLength(3);
    const point = (name: string, f_sw: number, loss: number, taken = false) => ({
      name, f_sw, loss, volume: 8e-3 - loss * 1e-6, taken, parts: 12, part: "a module",
    }); // prettier-ignore
    const bus = { kind: "cllc", device: "a-module", f_sw: 50000, bridges: 2 };
    reply.beside[0].done({
      boost: [
        point("boost", 50e3, 873, true),
        { ...point("boost", 25e3, 563), kind: "boost", take: { boost: { kind: "boost", f_sw: 25000, phases: 2 } } },
        { ...point("CLLC", 89e3, 1250), kind: "cllc", bridges: 2, take: { boost: bus } },
      ],
      inverter: [
        point("two-level", 16e3, 958, true),
        { ...point("two-level", 32e3, 1275), kind: "two", take: { inverter: { legs: "two", f_sw: 32000 } } },
        { ...point("T-type", 16e3, 609), kind: "t_type", take: { inverter: { legs: "t_type", f_sw: 16000 } } },
        point("NPC", 16e3, 700),
      ],
      charger: [
        point("dual active bridge", 100e3, 342, true),
        { ...point("CLLC", 100e3, 223), kind: "cllc", take: { chargers: { kind: "cllc", bridge_f_sw: 100e3 } } },
        point("CLLC", 50e3, 400),
      ],
    });
    await flush();
    expect(document.querySelectorAll("#panel .tradeoff.is-held")).toHaveLength(0);
    expect(document.querySelectorAll("#panel svg.tradeoff")).toHaveLength(3);
    // Drawn, but no way is pressed until it is judged as the whole unit it makes.
    expect(asked.filter((r) => r === "/api/unit/judged")).toHaveLength(1);
    expect(document.querySelectorAll("#panel [data-unit-take]")).toHaveLength(0);
    expect(document.querySelectorAll("#panel .trade-point.is-judging")).toHaveLength(5);
    const ok = { level: "ok", why: "" };
    // A first batch judged: its ways are pressed at once, the line counts how far it has gone.
    reply.judgedStep!({ judged: { boost: [null, ok, null], inverter: [], charger: [] }, done: 4, of: 5 });
    await flush();
    expect(document.querySelectorAll("#panel [data-unit-take]")).toHaveLength(1);
    expect($("#panel .trade-judged")!.textContent).toBe("Judging each way as the whole unit: 4 of 5");
    // The CLLC bridges hold only with more bus capacitors: offered with them (D344).
    const fix = { take: { inverter: { bus_bank: 4 } }, said: "bus capacitors of 1645 µF, 4 times the 411 µF now" };
    reply.judged[0].done({
      boost: [null, ok, { ...ok, fix }],
      inverter: [null, ok, ok, null],
      charger: [null, { level: "fail", why: "Power coming back: the transformer saturates" }, null],
    });
    await flush();
    expect(document.querySelectorAll("#panel .trade-point.is-judging")).toHaveLength(0);
    // A way that fails the unit says so, with why, and is not pressed.
    const failing = $("#panel .trade-point.is-failing")!;
    expect(failing.textContent).toContain("fails the unit");
    expect(failing.getAttribute("aria-label")).toContain("the transformer saturates");
    // Reached by the keyboard for its figures, drawn only: never a press.
    expect(failing.getAttribute("role")).toBe("img");
    const pressable = [...document.querySelectorAll<SVGGElement>("#panel .trade-point")].filter(
      (p) => p.dataset.unitTake !== undefined,
    );
    // Every way that can be taken is a press; the taken ones, and a way that cannot be, are not.
    expect(pressable.map((p) => `${p.dataset.takeOf} ${p.dataset.unitTake}`)).toEqual([
      "boost 1",
      "boost 2",
      "inverter 1",
      "inverter 2",
    ]);
    // Each way's whole name is said with its figures on its point (its flag and its label).
    const said = [...document.querySelectorAll("#panel .trade-point")]
      .map((p) => p.getAttribute("aria-label"))
      .join(" ");
    expect(said).toContain("T-type legs at 16 kHz, a module");
    expect(said).toContain("NPC, a module, compared");
    expect(said).toContain("CLLC, two bridges at 89 kHz, a module");
    expect(said).toContain("CLLC at 50 kHz, compared");
    // Each is a button drawn in the chart, reached and pressed by the keyboard.
    // One tab stop a chart, the arrows walk the rest (roving tabindex).
    expect(pressable.every((p) => p.getAttribute("role") === "button" && p.hasAttribute("tabindex"))).toBe(true);
    // Taking the bridges sets the bus stage as the point says, and Undo puts it back.
    // The page's own document cannot focus a drawn point, so the point is said to hold the focus.
    const held = vi.spyOn(document, "activeElement", "get").mockReturnValue(pressable[1]);
    pressable[1].dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    held.mockRestore();
    await flush();

    expect(app.state.unit!.boost).toMatchObject(bus);
    expect(ui.unitMoved).toMatchObject({
      what: `CLLC, two bridges at 89 kHz, a module, with ${fix.said}`,
      stage: "boost",
    });
    expect(app.state.unit!.inverter).toMatchObject({ bus_bank: 4 });
    // While it is worked out the panel keeps its height, and lets it go when the answer lands.
    expect($("#panel")!.style.minHeight).toMatch(/px$/);
    reply.unit!(answer({ unit: structuredClone(app.state.unit!) }));
    await flush();
    expect($("#panel")!.style.minHeight).toBe("");
    // The last chart stays, dimmed and not pressed, until the new unit's ways come.
    expect($("#panel .trade-was svg.tradeoff")).not.toBeNull();
    expect($("#panel .trade-was [data-unit-take]")).toBeNull();
    // Its line names the way now in use, not the one the chart was worked out for.
    expect($("#panel .trade-was")!.textContent).toMatch(/CLLC[^.]* in use\./);
    expect($("#panel .trade-was")!.textContent).not.toMatch(/Boost[^.]* in use\./);
    expect($("#panel h4.unit-sub")!.textContent).toBe("The CLLC bridges, against other ways of making it");
    // The keyboard goes on from Undo, drawn with the answer, beside what moved.
    expect(document.activeElement?.matches("[data-unit-khz-undo]")).toBe(true);
    press("#panel [data-unit-khz-undo]");
    expect(app.state.unit!.boost!.kind).toBeUndefined();
    expect(app.state.unit!.boost!.f_sw).toBeUndefined();
    expect(app.state.unit!.inverter).not.toHaveProperty("bus_bank");
  });

  it("fills its key figures as each is found, in the places held for them, with no verdict word", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    const figured = "#panel .hero-figure :is(dd, dt), #panel .key-figures :is(dd, dt)";
    const places = () => [...document.querySelectorAll(figured)];
    const before = places().length;
    reply.step!({ figures: { kw: 80, v_ll: 400, hours: 4.6, efficiency: 0.9666, rated_kw: 80 } });
    // The one figure in the verdict's box, the others a press under it.
    const runs = $("#panel .verdict-head .hero-figure")!;
    const figures = $("#panel .key-figures")!;
    expect(runs.textContent).toMatch(/4\.60\s+h/);
    expect(figures.textContent).toMatch(/96\.7\s+%/);
    expect(runs.getAttribute("aria-hidden")).toBeNull();
    expect(figures.getAttribute("aria-hidden")).toBeNull();
    reply.step!({ figures: { kw: 80, v_ll: 400, hours: 4.6, efficiency: 0.9666, rated_kw: 80, held_kw: 128.9 } });
    expect($("#panel .key-figures")!.textContent).toMatch(/80\s+kW/);
    // The same places, still working, and nothing in the panel judges yet.
    expect(places().length).toBe(before);
    expect($("#panel .verdict-line.is-held")).not.toBeNull();
    expect($("#panel [data-state]")).toBeNull();
    expect($("#verdict-strip")!.textContent).toBe("Working out…");
    expect($("#panel")!.textContent).not.toMatch(/pass|fail|caution|not held/i);
    reply.unit!(answer());
    await flush();
    expect($("#panel .verdict-line [data-state]")).not.toBeNull();
  });

  it("puts what fails first, each said with its stage, its fix one press from the box", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    const failing = answer({
      level: "fail",
      outcome: "ruled-out",
      interactions: [
        { id: "heat", title: "Heat in hot air", level: "ok", said: "held" },
        { id: "bus", title: "The voltage the bus makes", level: "fail", said: "too low at the cut-off" },
      ],
      stages: [stage("pack"), stage("inverter", "caution")],
    });
    reply.unit!(failing);
    await flush();
    expect($("#panel .verdict-line [data-state]")!.getAttribute("data-state")).toBe("ruled-out");
    const first = $("#panel .unit-findings .unit-finding")!;
    expect(first.dataset.level).toBe("fail");
    const own = [...document.querySelectorAll("#panel .unit-section b")].map((b) => b.textContent);
    expect(own).toContain("AC inverter · Current");
    press('#panel .unit-finding [data-unit-go="boost.v_bus"]');
    expect(app.state.step).toBe(DESIGN);
    expect(document.activeElement?.id).toBe("unit-boost-v_bus");
  });

  it("says how the stages fight on one bus, and takes the bank that holds it in one press", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    const said = "every stage run at once: the bus falls to 418 V, and the inverter leaves its limits";
    reply.unit!(
      answer({
        level: "fail",
        outcome: "does not pass",
        interactions: [{ id: "together", title: "The stages on one bus", level: "fail", said }],
      }),
    );
    await flush();
    const finding = () =>
      [...document.querySelectorAll<HTMLElement>("#panel .unit-finding")].find((li) =>
        li.textContent.includes("The stages on one bus"),
      )!;
    expect(finding().textContent).toContain("Looking for bus capacitors that hold it.");
    expect(asked.filter((r) => r === "/api/unit/bank")).toHaveLength(1);
    const take_ = { inverter: { bus_bank: 1.5 } };
    reply.bank[0].done({ fix: { take: take_, said: "bus capacitors of 617 µF, 1.5 times the 411 µF now" } });
    await flush();
    expect(finding().textContent).toContain("Bus capacitors of 617 µF, 1.5 times the 411 µF now hold it.");
    press("#panel [data-unit-bank]");
    await flush();
    expect((app.state.unit as unknown as UnitFile).inverter).toMatchObject({ bus_bank: 1.5 });
    // Worked out again; once in, what it moved is said under the finding, with the way back.
    const held = {
      id: "together",
      title: "The stages on one bus",
      level: "ok" as const,
      said: "the bus dips to 650 V",
    };
    const unit = { ...structuredClone(USUAL), inverter: { ...USUAL.inverter, bus_bank: 1.5 } };
    reply.unit!(answer({ unit, interactions: [held] }));
    await flush();
    const moved = [...document.querySelectorAll("#panel .unit-finding")].find((li) =>
      li.textContent.includes("The stages on one bus"),
    );
    expect(moved?.querySelector("[data-unit-khz-undo]")).toBeTruthy();
    press("#panel [data-unit-khz-undo]");
    expect((app.state.unit as unknown as UnitFile).inverter).not.toHaveProperty("bus_bank");
  });

  it("offers the bank under the bus holding still where that is short and the stages hold", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    const together = { id: "together", title: "The stages on one bus", level: "ok" as const, said: "held" };
    const still = {
      id: "still",
      title: "The bus holding still",
      level: "caution" as const,
      said: "0.42 from swinging",
    };
    reply.unit!(answer({ level: "caution", outcome: "passes with a caution", interactions: [together, still] }));
    await flush();
    const li = [...document.querySelectorAll<HTMLElement>("#panel .unit-finding")];
    const of = (t: string) => li.find((x) => x.textContent.includes(t))!.textContent;
    expect(of("The bus holding still")).toContain("Looking for bus capacitors that hold it.");
    expect(of("The stages on one bus")).not.toContain("Looking for");
  });

  it("is kept and restored with the page, saved and opened as a design is", async () => {
    await take();
    toSwitch();
    change('input[name="boost"][value="off"]');
    save(app.state);
    const back = restore(app.setup);
    expect(back.unit!.boost).toBeNull();
    expect(back.unit!.pack.series).toBe(128);
    expect(back.unitOwn).toBe(true);
    // The setup file the top bar saves holds the state whole; opened, the unit comes back.
    const file = JSON.parse(JSON.stringify({ app: "MotionSim", setup: SETUP_VERSION, state: app.state }));
    const opened = fromSetupFile(file, app.setup)!;
    expect(opened.unit).toEqual(app.state.unit);
    expect(opened.unitOwn).toBe(true);
    // A drive's report cannot take the unit: its answer step offers none.
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    expect($("#panel [data-report]")).toBeNull();
    expect($("#panel [data-report-md]")).toBeNull();
  });

  it("is put away by a drive taken from the applications, pressed for, and stays away when restored", async () => {
    await take();
    press(`[data-step="${APPLICATION}"]`);
    press("[data-first-pick-back]");
    const drive = [...document.querySelectorAll<HTMLElement>("[data-first-app]")].find(
      (t) => t.dataset.firstApp !== "unit",
    )!;
    const rows = [{ name: "Switch", what: "a switch", why: "the reason" }];
    app.setup.devices.find((d) => d.id === drive.dataset.firstApp)!.practice = { icon: "car", rows, source: "battery" };
    drive.click();
    expect($("#panel .practice-path")).toBeNull();
    press("[data-first-use]");
    expect(app.state.unit).toBeNull();
    expect(app.state.application).toBe(drive.dataset.firstApp);
    const back = restore(app.setup);
    expect(back.unit).toBeNull();
    expect(back.application).not.toBe("unit");
  });

  it("is put away by a part brought first and given its application, and the drive's parts are reached", async () => {
    await take();
    press(`[data-step="${APPLICATION}"]`);
    press("[data-first-pick-back]");
    press('[data-way="part"]');
    expect($("#panel #drop")).not.toBeNull();
    // A made-up part brought under Start from a part, then taken alone.
    const part = app.setup.devices.find((d) => d.example)!.id;
    app.state.added = [...app.state.added, part];
    app.state.devices = [...app.state.devices, part];
    renderPanel(true);
    press('#panel [data-part-app=""]');
    expect(app.state.unit).toBeNull();
    expect(app.state.application).not.toBe("unit");
    expect(app.state.devices).toEqual([part]);
    save(app.state);
    expect(restore(app.setup).application).not.toBe("unit");
    ui.way = "app";
  });

  it("works nothing out of a drive while the unit is on, on any step", async () => {
    await take();
    const drive = Object.values(api).filter((f) => vi.isMockFunction(f));
    drive.forEach((f) => vi.mocked(f).mockClear());
    goTo(DEVICE);
    goTo(MOTOR);
    press(`[data-duty="${SUPPLY}"]`);
    press(`[data-duty="${LOAD}"]`);
    press(`[data-step="${RESULTS}"]`);
    goTo(MOTOR);
    const kw = $<HTMLInputElement>("#unit-load-kw")!;
    kw.value = "70";
    kw.dispatchEvent(new Event("input", { bubbles: true }));
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    await new Promise((done) => setTimeout(done, 700));
    expect(drive.length).toBeGreaterThan(5);
    for (const f of drive) expect(f).not.toHaveBeenCalled();
    // Nor is the page marked as waiting for one, even where a drive's rework is asked.
    schedule();
    await new Promise((done) => setTimeout(done, 400));
    expect(document.body.hasAttribute("data-stale")).toBe(false);
  });

  it("shows no old verdict after an edit on the duty: the new one is worked out, the rest held stale", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    expect($("#panel .verdict-line [data-state]")).not.toBeNull();
    goTo(MOTOR);
    const kw = $<HTMLInputElement>("#unit-load-kw")!;
    kw.value = "90";
    kw.dispatchEvent(new Event("input", { bubbles: true }));
    press(`[data-step="${RESULTS}"]`);
    expect(asked.filter((r) => r === "/api/unit")).toHaveLength(2);
    expect($("#panel .verdict-line [data-state]")).toBeNull();
    expect($("#panel .hero-figure")!.textContent).not.toContain("4.6 h");
    expect($("#panel .verdict-line.is-held")).not.toBeNull();
    // What was under the box stays in its place, said stale and busy, so nothing under it moves.
    const depth = $("#unit-depth")!;
    expect(depth.classList.contains("is-stale")).toBe(true);
    expect(depth.getAttribute("aria-busy")).toBe("true");
    expect(depth.hasAttribute("inert")).toBe(true);
    expect(depth.querySelector(".answer-pending")).toBeNull();
  });

  it("drops an answer superseded by an edit, and shows only the newer one", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    const old = reply.all[0];
    goTo(MOTOR);
    const kw = $<HTMLInputElement>("#unit-load-kw")!;
    kw.value = "90";
    kw.dispatchEvent(new Event("input", { bubbles: true }));
    press(`[data-step="${RESULTS}"]`);
    expect(reply.all).toHaveLength(2);
    expect(old.signal!.aborted).toBe(true);
    old.done(answer({ said: "the old unit's answer" }));
    await flush();
    expect($("#panel .verdict-line [data-state]")).toBeNull();
    expect($("#panel")!.textContent).not.toContain("the old unit's answer");
    reply.all[1].done(answer({ said: "the new unit's answer" }));
    await flush();
    expect($("#panel")!.textContent).toContain("The new unit's answer");
  });

  it("says a transport error with a retry, and the retry brings the answer", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.all[0].fail(new Error("the engine did not answer"));
    await flush();
    expect($("#panel .fault")!.textContent).toContain("The engine did not answer");
    press("[data-unit-retry]");
    expect(asked.filter((r) => r === "/api/unit")).toHaveLength(2);
    expect($("#panel .verdict-line.is-held")).not.toBeNull();
    reply.all[1].done(answer());
    await flush();
    expect($("#panel .fault")).toBeNull();
    expect($("#panel .verdict-line [data-state]")!.getAttribute("data-state")).toBe("pass");
  });

  it("keeps counting the seconds after Back and forward while it works, asking once", async () => {
    // A ticker of an earlier test, on real time, stops by itself once nothing is counted.
    await new Promise((done) => setTimeout(done, 1100));
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "Date"] });
    try {
      await take();
      press(`[data-step="${RESULTS}"]`);
      vi.advanceTimersByTime(2000);
      goTo(LOAD);
      // Nothing counted on the duty: the ticker stops.
      vi.advanceTimersByTime(2000);
      press(`[data-step="${RESULTS}"]`);
      const count = () => $("#panel .working-said [data-since]")!.textContent;
      const at = count();
      vi.advanceTimersByTime(3000);
      expect(count()).not.toBe(at);
      expect(count()).toBe("7 s");
      expect(asked.filter((r) => r === "/api/unit")).toHaveLength(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("never reads a caution as a plain pass, wherever the caution is", async () => {
    const onStage = answer({
      level: "caution",
      stages: [
        stage("pack"),
        { ...stage("boost"), level: "caution", checks: [{ level: "caution", topic: "temperature", message: "warm" }] },
      ],
    });
    expect(actionsOf(onStage)).toBe(1);
    // Found only nearly empty, cold, in hot air: the unit still has one action.
    const worstOnly = answer({ level: "caution", cases: [{ name: "worst", level: "caution" }] });
    expect(actionsOf(worstOnly)).toBe(1);
    expect(actionsOf(answer({ level: "caution" }))).toBe(1);
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(worstOnly);
    await flush();
    const line = $("#panel .verdict-line")!.textContent;
    expect(line).toContain("Passes");
    expect(line).toContain("1 design action");
    expect($("#verdict-strip")!.textContent).toContain("1 design action");
  });

  it("says the usual unit is assumed as a drive is, until a figure is the user's", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    expect($("#panel .verdict-line")!.textContent).toContain("on an assumed unit");
    expect($("#panel .assumed-row")!.textContent).toContain("assumed");
    expect($("#announce")!.textContent).toMatch(/^Battery power unit: Passes · on an assumed unit · example parts/);
    toSwitch();
    change('input[name="boost"][value="off"]');
    change('input[name="boost"][value="on"]');
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    expect($("#panel .verdict-line")!.textContent).not.toContain("assumed");
    expect($("#panel .assumed-row")).toBeNull();
    expect($("#panel .verdict-line")!.textContent).not.toContain("example parts");
  });

  it.each([
    ["pack", "current", "pack.i_discharge"],
    ["pack", "power back", "pack.i_charge"],
    ["pack", "bus", "boost.v_bus"],
    ["pack", "voltage", "pack.series"],
    ["inverter", "temperature", "air.hot"],
    ["aux", "watts", "aux.watts"],
  ])("sends the fix of the %s's %s to %s", async (id, topic, box) => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    const checks = [{ level: "caution" as const, topic, message: "asks a change" }];
    reply.unit!(answer({ level: "caution", stages: [{ ...stage(id), level: "caution", checks }] }));
    await flush();
    const go = $(`#panel .unit-finding [data-unit-go]`)!;
    expect(go.dataset.unitGo).toBe(box);
    // The press names its finding to a screen reader.
    expect(go.querySelector(".sr-only")!.textContent).toContain(topic === "power back" ? "Power back" : "·");
  });

  it("draws each stage through time: all at once on the bus, then each on its own", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    press("[data-unit-time]");
    await vi.waitFor(() => expect(reply.control).toHaveLength(1));
    // Each stage's place is held at its chart's size while they run.
    expect(document.querySelectorAll("#unit-time .unit-chart")).toHaveLength(5);
    const run = (figures: Record<string, number | boolean>) => ({
      figures,
      traces: {
        t: [0, 1e-3, 2e-3],
        y: [
          [1, 2, 3],
          [1, 1, 1],
        ],
        names: ["a", "b"],
        units: ["V", "A"],
      },
    });
    const neutral = { swing: 42, most: 14.8, band: 30, balanced: true };
    reply.control[0].done({
      together: run({ v_ref: 800, v_min: 583, settle: 8.9e-3, ok: true }),
      boost: run({ v_ref: 800, v_min: 785, settle: 2e-4, i_peak: 267 }),
      inverter: { ...run({ dip: 0.27, recover: 0.01, started: true, start_time: 0.3, i_limit: 300 }), neutral },
      aux: run({ v_ref: 14, dip: 0.007, settle: 0 }),
      charger: run({ i_final: 15.84, i_settle: 1e-4 }),
    });
    await flush();
    const shown = $("#unit-time")!.textContent;
    expect(document.querySelectorAll("#unit-time .unit-chart svg")).toHaveLength(5);
    expect(shown).toContain(
      "The bus, drawn solid, dips to 583 V and is back within 1 % in 8.9 ms; the output's line voltage is dashed; " +
        "every stage stays within its limits.",
    );
    expect(shown).toContain("Held at 14 V: it dips 1 % and settles in under a millisecond.");
    expect(shown).toContain("It charges at 15.8 A, held there in under a millisecond.");
    expect(shown).toContain("within 14.8 V of their share");
  });

  it("says a stage's run does not hold beside the others that do", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    press("[data-unit-time]");
    await vi.waitFor(() => expect(reply.control).toHaveLength(1));
    const run = {
      figures: { v_ref: 800, v_min: 785, settle: 2e-4, i_peak: 267 },
      traces: { t: [0, 1e-3], y: [[1, 2]], names: ["a"], units: ["V"] },
    };
    reply.control[0].done({
      boost: run,
      inverter: { ...run, figures: { dip: 0.27, recover: 0.01, started: true, start_time: 0.3, i_limit: 300 } },
      charger: { refused: "it runs away" },
    });
    await flush();
    expect(document.querySelectorAll("#unit-time .unit-chart svg")).toHaveLength(2);
    expect($("#unit-time")!.textContent).toContain("A charger does not hold through time: it runs away");
  });

  it("offers the Design Pack on the final answer, asked for the unit on the page, its wait shown", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    // The pack's place, as a drive's: its press kept in its place, not to be pressed, until the answer is final.
    expect($<HTMLButtonElement>("#pack-place [data-design-pack]")!.disabled).toBe(true);
    expect($("#bench-place")).toBeNull(); // the page asks no bench plan of a unit
    reply.unit!(answer());
    await flush();
    const pack = $<HTMLButtonElement>("#pack-place [data-design-pack]")!;
    expect(pack.disabled).toBe(false);
    expect(pack.textContent).toBe("Take the Design Pack");
    expect(pack.classList.contains("ghost")).toBe(true); // the export's own press stays the one primary
    expect(document.querySelectorAll("#panel [data-design-pack]")).toHaveLength(1);
    press("#pack-place [data-design-pack]");
    expect(asked.at(-1)).toBe("/api/pack");
    const send = (await import("../src/api/transport")).send as unknown as ReturnType<typeof vi.fn>;
    expect(send.mock.calls.at(-1)![1]).toEqual({ unit: app.state.unit });
    // The wait is said inside the press, held at its width.
    await vi.waitFor(() => expect(pack.textContent).toMatch(/^Making the pack, \d+ s$/), { timeout: 2000 });
    expect(pack.style.minWidth).toMatch(/px$/);
    expect(pack.getAttribute("aria-busy")).toBe("true");
  });

  it("never writes a run through time, or the export's line, into a newer answer", async () => {
    await take();
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    press("[data-unit-time]");
    await vi.waitFor(() => expect(reply.control).toHaveLength(1));
    exported.key = JSON.stringify(app.state.unit);
    exported.said = "Saved the controllers.";
    toSwitch();
    change('input[name="boost"][value="off"]');
    press(`[data-step="${RESULTS}"]`);
    reply.unit!(answer());
    await flush();
    expect($("#unit-exported")!.textContent).toBe("");
    // The old run fails, then a second old run lands: neither is written under the new answer.
    reply.control[0].fail(new Error("the old run failed"));
    await flush();
    expect($("#unit-time")!.textContent).not.toContain("old run");
    expect($("#unit-time [data-unit-time]")).not.toBeNull();
  });
});
