// @vitest-environment happy-dom
// The Supply block: its door opens on ours; its Modify on the control supplies, each rail proposed
// with its reason and made one of its ways (ours, another circuit, its figures, a bought-in supply);
// a supply of the user's own
// goes to the engine once whole and is said to be theirs, judged with our checks; what the user
// made their own is kept across a reload.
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

import { api } from "../src/api";
import type { PathAnswer, PathPiece, Setup } from "../src/api";
import { wire } from "../src/events";
import { suppliesInDesign } from "../src/link";
import { restore } from "../src/restore";
import { initial, save } from "../src/state";
import { DESIGN, RESULTS } from "../src/steps";
import { app, ui } from "../src/store";
import { freshRailOwn, missingOf, ownInDesign, railOwnOf } from "../src/supplyown";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { board } from "../src/views/design";
import { forgetPath } from "../src/actions/path";
import { supplyUi } from "../src/actions/supplyblock";
import { supplyDoor, supplyModify, supplyRow } from "../src/views/supplyblock";
import { modifying } from "../src/actions/blockacts";
import { viaApi } from "./pathask.quiet";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const asked = api.path as unknown as ReturnType<typeof vi.fn>;
const settle = () => new Promise((r) => setTimeout(r, 0));
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();
const YOURS = "Your figures, judged with our checks.";

const flyback = (more: Partial<PathPiece> = {}): PathPiece => ({
  id: "flyback",
  name: "Flyback from the bus",
  kind: "flyback",
  v_out: 15,
  i_out: 0.11,
  said: "290 to 373 V in, 15 V at 110 mA and 5 V at 340 mA, 0.31 W lost",
  why: "proposed over the common valley-switched flyback: 0.05 W less",
  level: "ok",
  checks: [
    { level: "ok", topic: "input", message: "its input falls to 290 V, against the 70 V the class starts from" },
  ],
  loss: 0.31,
  feeds: ["gate drivers", "relay coil", "current sensing", "3.3 V rail"],
  way: "active_clamp",
  beside: [
    {
      id: "active_clamp",
      name: "active-clamp flyback",
      loss: 0.31,
      volume: 2e-6,
      said: "",
      taken: true,
      proposed: true,
    },
    { id: "clamped", name: "valley-switched flyback", loss: 0.36, volume: 2e-6, said: "0.05 W more", taken: false },
  ],
  ...more,
});

const logic: PathPiece = {
  id: "rail_33",
  name: "Linear regulator to 3.3 V",
  kind: "ldo",
  v_out: 3.3,
  i_out: 0.15,
  said: "5 V to 3.3 V at 150 mA, 0.26 W in it",
  level: "ok",
  checks: [{ level: "ok", topic: "dropout", message: "1.70 V across it, against its 0.5 V dropout" }],
  feeds: ["microcontroller"],
};

const boot: PathPiece = {
  id: "bootstrap",
  name: "Bootstrap, each high side",
  kind: "bootstrap",
  said: "1 µF from the 15 V rail through a diode",
  level: "ok",
  checks: [],
  feeds: ["high-side gate drivers"],
};

const answer = (rails: PathPiece[], level: "ok" | "fail" = "ok"): PathAnswer => ({
  stages: [
    { id: "source", name: "Source", kind: "battery", said: "14 cells in series, 20 Ah" },
    { id: "link", name: "DC link", level: "ok", capacitance: 470e-6, said: "the usual parts", blocks: [] },
    {
      id: "aux",
      name: "Control supplies",
      level,
      gate: "bootstrap",
      said: "a bus over 60 V feeds a flyback with the gate-drive rail and 5 V as its outputs",
      drawn: 2.4,
      loss: 0.6,
      sequence: ["Flyback from the bus starts once the bus passes 70 V"],
      rails,
    },
    { id: "inverter", name: "Inverter", part: "example-mosfet" },
    { id: "motor", name: "Motor" },
  ],
  drawn: { i_rms: 10, i_peak: 20, from: "the design point" },
  link_usual: { precharge: true, contactor: true, fuse: true, sensing: true },
  assumed: [],
  level,
  losses: { link: 0.1, supplies: 1, inverter: 5, motor: 10 },
  efficiency: 0.9,
});

const lastAsked = (): Record<string, unknown> =>
  asked.mock.calls[asked.mock.calls.length - 1][0] as Record<string, unknown>;

const type = (bind: string, value: string) => {
  const box = $<HTMLInputElement>(`[data-bind='${bind}']`)!;
  box.dispatchEvent(new FocusEvent("focusin", { bubbles: true }));
  box.value = value;
  box.dispatchEvent(new Event("input", { bubbles: true }));
  box.dispatchEvent(new Event("change", { bubbles: true }));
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
  Object.assign(ui, { linkOpen: false, door: "aux", moved: null });
  Object.assign(supplyUi, { rail: "", opened: {} });
  board.open = "supply";
  // The rails are set up under the Supply's Modify, in the design's place.
  modifying.block = "supply";
  asked.mockReset();
  asked.mockResolvedValue(answer([flyback(), logic, boot]));
  wire();
  renderPanel();
  await settle();
  renderPanel(true);
});

describe("the Supply block's door", () => {
  it("opens on ours, and its Modify on the control supplies, each rail proposed with its reason, then the link", () => {
    const door = document.createElement("div");
    door.innerHTML = supplyDoor();
    expect([...door.querySelectorAll<HTMLElement>("[data-block-act]")].map((a) => a.dataset.act)).toEqual([
      "modify",
      "import",
    ]);
    door.innerHTML = supplyModify();
    const heads = [...door.querySelectorAll("h3")].map((h) => h.textContent);
    // What the drive runs from is asked on "What it must do" (D373): the source is not here.
    expect(heads).toEqual(["Control supplies", "The DC link"]);
    // Every rail to open, each with its state in words; the first open, proposed with its reason.
    const rails = [...door.querySelectorAll<HTMLInputElement>("[data-supply-rail]")].map((r) => r.value);
    expect(rails).toEqual(["flyback", "rail_33", "bootstrap"]);
    // A rail that passes says nothing of it: the block's row says every rail holds, once (D403).
    expect(door.querySelector("[data-supply-rail='flyback']")!.closest("label")!.textContent).not.toContain("Passes");
    expect(door.querySelector(".supply-rail-pick")!.closest("fieldset")!.querySelector("legend")!.textContent).toBe(
      "Which rail?",
    );
    // What it gives first, read in order; why it is made so on its own line, "Proposed" said once.
    const lead = door.querySelector(".supply-proposed")!.textContent;
    // Its name is the picked option's, just over it: the line says what it gives, from what.
    expect(lead).toMatch(/^15 V at 110 mA.+ from 290 to 373 V/);
    expect(lead).not.toContain("Proposed");
    expect(door.querySelector(".supply-why-line")!.textContent).toBe(
      "Over the common valley-switched flyback: 50 mW less.",
    );
    // The choice asks its question.
    expect(door.querySelector("[data-rail-ways]")!.closest("fieldset")!.querySelector("legend")!.textContent).toMatch(
      /^How do you want to supply [\d.]+ V\?$/,
    );
    // How the rail is made, as one radio group, ours in force.
    const group = door.querySelector("[data-rail-ways]")!;
    expect(group.getAttribute("role")).toBe("radiogroup");
    const ways = [...group.querySelectorAll<HTMLInputElement>("input[name='supply-way']")];
    expect(ways.map((w) => w.value)).toEqual(["keep", "another", "parts", "own", "bring"]);
    expect(ways.map((w) => w.closest("label")!.textContent)).toEqual([
      "Ours",
      "Another circuit",
      "Its parts",
      "Its figures",
      "A bought-in supply",
    ]);
    expect(ways.find((w) => w.checked)!.value).toBe("keep");
    expect(door.textContent).not.toContain(YOURS);
  });

  it("names what each switching rail is built from on the door, and Change opens that rail's parts", async () => {
    const whole = { taken: true, proposed: true, loss: 0.31, drawn: 2.4, level: "ok" as const, said: "" };
    const builds = [{ id: "integrated", name: "integrated converter", ...whole }];
    const stage = { build: "diode", parts: [] };
    const buck = { ...flyback({ builds, stage }), id: "gate_rail", name: "Buck to 10 V", kind: "buck" };
    asked.mockResolvedValue(answer([flyback({ builds }), buck, logic, boot]));
    modifying.block = "";
    forgetPath();
    renderPanel();
    await settle();
    renderPanel(true);
    // One line for the flyback and the buck; none for the linear regulator or the bootstrap.
    const rows = [...document.querySelectorAll<HTMLElement>("#panel [data-built]")];
    expect(rows.map((r) => r.dataset.built)).toEqual(["flyback", "gate_rail"]);
    expect(rows[0].textContent).toBe("Flyback from the busintegrated converterChange");
    expect(supplyRow().said).toContain("one rail from parts you chose");
    press("[data-supply-parts='gate_rail']");
    expect(modifying.block).toBe("supply");
    expect($<HTMLInputElement>("[data-supply-rail='gate_rail']")!.checked).toBe(true);
    expect($<HTMLInputElement>("[data-supply-way='parts'][data-rail-of='gate_rail']")!.checked).toBe(true);
    expect($(".stage-builds")).not.toBeNull();
  });

  it("gives a high side's supply no way of its own: it follows the gate-drive rail", () => {
    press("[data-supply-rail='bootstrap']");
    expect($("[data-rail-ways]")).toBeNull();
    expect($(".supply-rail")!.textContent).toContain("It follows the gate-drive rail");
    // The logic rail has one way only: no chart, its own voltage and a supply of the user's own.
    press("[data-supply-rail='rail_33']");
    const ways = [...document.querySelectorAll<HTMLInputElement>("input[name='supply-way']")].map((w) => w.value);
    expect(ways).toEqual(["keep", "own", "bring"]);
  });

  it("shows another way's chart, the own figures' boxes and says they are yours", () => {
    press("[data-supply-way='another']");
    expect($("[data-rail-of='flyback'][data-rail-way='clamped']")).not.toBeNull();
    expect($(".supply-rail svg, .supply-rail .tradeoff")).not.toBeNull();
    expect($(".supply-yours")!.textContent).toBe(YOURS);
    press("[data-supply-way='own']");
    expect($("[data-bind='conditions.v_drive']")).not.toBeNull();
    press("[data-supply-rail='rail_33']");
    press("[data-supply-way='own']");
    type("railOwn.logic_v", "1.8");
    renderPanel(true);
    expect(lastAsked().supplies).toEqual({ rail_33: { volts: 1.8 } });
  });

  it("draws the rail's circuit, redrawn at once for the way chosen", () => {
    expect($(".supply-rail .rail-sch")!.dataset.railSch).toBe("active_clamp");
    press("[data-supply-way='another']");
    $<HTMLInputElement>("[data-rail-of='flyback'][data-rail-way='clamped']")!.click();
    renderPanel(true);
    expect($(".supply-rail .rail-sch")!.dataset.railSch).toBe("clamped");
    press("[data-supply-rail='rail_33']");
    expect($(".supply-rail .rail-sch")!.dataset.railSch).toBe("ldo");
  });

  it("offers the usual ways first with why, the unusual folded with their reason, and flags one taken", async () => {
    const odd = flyback();
    odd.beside!.push(
      {
        id: "bad",
        name: "odd flyback",
        loss: 0.5,
        volume: 3e-6,
        said: "does not pass here: too hot",
        taken: false,
        passes: false,
      },
      { id: "big", name: "big flyback", loss: 0.4, volume: 4e-6, said: "0.09 W more", taken: false },
    );
    asked.mockResolvedValue(answer([odd, logic, boot]));
    forgetPath();
    renderPanel(true);
    await settle();
    renderPanel(true);
    press("[data-supply-way='another']");
    const usual = [...document.querySelectorAll<HTMLElement>(".rail-ways[role='radiogroup'] [data-rail-way]")];
    expect(usual.map((u) => u.dataset.railWay)).toEqual(["active_clamp", "clamped"]);
    // What the other circuit gives is the chart's one line over it, never its sentence again (D403).
    expect($(".rail-way")).toBeNull();
    // The line names the proposed way and, where one gives less loss or room, that one; here none does.
    expect($(".trade-meaning")!.textContent).toBe(
      "Active-clamp flyback, proposed. No other way loses less or takes less room.",
    );
    expect($("[data-rail-way='clamped'][data-flag]")!.getAttribute("data-flag")).toMatch(/50\smW more loss/);
    const fold = $<HTMLDetailsElement>(".rail-unusual")!;
    expect(fold.open).toBe(false);
    expect(fold.textContent).toContain("Does not pass here: too hot");
    expect(fold.textContent).toContain("It loses more and takes more room than the active-clamp flyback");
    expect($(".unusual-flag")).toBeNull();
    // Taken anyway: accepted and judged, flagged in one line with the usual way.
    app.state.railWays.flyback = "big";
    renderPanel(true);
    expect($<HTMLDetailsElement>(".rail-unusual")!.open).toBe(true);
    expect($(".unusual-flag")!.textContent).toMatch(
      /^Not usual for .*: it loses more .*; usual is the active-clamp flyback\.$/,
    );
  });

  it("flags a bought-in supply that does not hold here, and still judges it", async () => {
    press("[data-supply-way='bring']");
    const mine = flyback({ own: true, kind: "own", name: "Your supply, 15 V", said: `your supply: ${YOURS}` });
    mine.checks = [
      { level: "caution", topic: "input", message: "Its input starts at 100 V, over the 85 V the bus falls to" },
    ];
    asked.mockResolvedValue(answer([mine, logic, boot]));
    for (const [k, v] of [
      ["v_out", "15"],
      ["amps", "0.3"],
      ["efficiency_pct", "80"],
      ["v_in_min", "100"],
      ["v_in_max", "400"],
    ])
      type(`railOwn.supply.flyback.${k}`, v);
    renderPanel(true);
    await settle();
    renderPanel(true);
    expect($(".supply-rail .rail-sch")!.dataset.railSch).toBe("own");
    expect($(".unusual-flag")!.textContent).toContain(
      "its input starts at 100 V, over the 85 V the bus falls to; usual is ours",
    );
    expect($(".supply-checks")!.textContent).toContain("Its input starts at 100 V");
  });

  it("takes a supply of the user's own once whole, and Keep puts the proposal back, with Undo", async () => {
    press("[data-supply-way='bring']");
    expect($("[data-bind='railOwn.supply.flyback.v_out']")).not.toBeNull();
    expect($(".supply-own-said")!.textContent).toContain("To judge it, give the voltage it gives");
    expect(app.state.railOwn.supply.flyback.use).toBe(true);
    const rating = "its loads draw 110 mA, 37 % of the 300 mA it is rated for";
    const mine = flyback({ own: true, kind: "own", name: "Your supply, 15 V", said: `your supply: ${YOURS}` });
    mine.checks = [{ level: "ok", topic: "rating", message: rating }];
    asked.mockResolvedValue(answer([mine, logic, boot]));
    type("railOwn.supply.flyback.v_out", "15");
    type("railOwn.supply.flyback.amps", "0.3");
    type("railOwn.supply.flyback.efficiency_pct", "80");
    type("railOwn.supply.flyback.v_in_min", "85");
    type("railOwn.supply.flyback.v_in_max", "400");
    // Whole: it goes to the engine in its place, judged there.
    const own = { v_out: 15, amps: 0.3, efficiency: 0.8, v_in_min: 85, v_in_max: 400 };
    renderPanel(true);
    expect(lastAsked().supplies).toEqual({ flyback: { own } });
    renderPanel(true);
    await settle();
    renderPanel(true);
    expect($(".supply-proposed")!.textContent).toContain("Yours:");
    // A check that passes is folded under its count, its figures intact.
    expect($(".supply-rail .checks-passed")!.textContent).toContain(
      "Its loads draw 110 mA, 37 % of the 300 mA it is rated for.",
    );
    expect($(".supply-rail .supply-checks")?.textContent ?? "").not.toContain("Its loads draw");
    expect(supplyRow()).toMatchObject({ own: true, said: "Your supply, bootstrapped high sides" });
    // Keep: the proposal back, said with Undo; Undo takes the user's supply again.
    press("[data-supply-way='keep']");
    expect(app.state.railOwn.supply.flyback.use).toBe(false);
    expect(ui.moved?.what).toBe("Your supply, 15 V: the proposal kept");
    expect(suppliesInDesign(app.state.railWays, app.state.rails, app.state.railOwn)).toEqual({});
    renderPanel(true);
    await settle();
    renderPanel(true);
    press("[data-moved-undo]");
    expect(app.state.railOwn.supply.flyback.use).toBe(true);
  });
});

describe("the Supply block's row", () => {
  it("says the proposal in a few words, its state with why, and what it takes and gives", () => {
    const row = supplyRow();
    expect(row.said).toBe("Flyback from the bus, bootstrapped high sides");
    expect(row.tone).toBe("ok");
    expect(row.why).toBe("Every rail holds.");
    expect(row.takes).toEqual([
      { from: "budget", said: "2.4 W from the bus" },
      { from: "switch", said: "its gates at 15 V" },
      { from: "controller", said: "150 mA at 3.3 V" },
    ]);
    expect(row.gives).toEqual([
      { to: "controller", said: "3.3 V" },
      { to: "switch", said: "15 V gate drive" },
    ]);
    expect(row.own).toBe(false);
  });

  it("says why it fails: the worst check, with its rail", async () => {
    const failing = flyback({ level: "fail" });
    failing.checks = [{ level: "fail", topic: "rating", message: "its loads draw 220 mA, 200 % of the 110 mA" }];
    asked.mockResolvedValue(answer([failing, logic, boot], "fail"));
    forgetPath();
    renderPanel(true);
    await settle();
    const row = supplyRow();
    expect(row.tone).toBe("fail");
    expect(row.why).toBe("Flyback from the bus: Its loads draw 220 mA, 200 % of the 110 mA.");
  });
});

describe("what the user made their own of the supplies", () => {
  it("goes to the engine only once whole and taken, and says what is still missing", () => {
    const own = freshRailOwn();
    Object.assign(own.supply.rail_5, { v_out: "5", amps: "1", efficiency_pct: "" });
    expect(ownInDesign(own)).toEqual({});
    own.supply.rail_5.use = true;
    expect(missingOf(own.supply.rail_5)).toBe("its efficiency (30 to 100 %)");
    own.supply.rail_5.efficiency_pct = "90";
    expect(ownInDesign(own)).toEqual({ rail_5: { own: { v_out: 5, amps: 1, efficiency: 0.9 } } });
    own.supply.rail_5.v_in_min = "9";
    expect(missingOf(own.supply.rail_5)).toContain("both ends of its input range");
    // Its way and values are not ours to make once it stands in the rail's place.
    own.supply.rail_5.v_in_min = "";
    const asked = suppliesInDesign({ rail_5: "buck" }, undefined, own);
    expect(asked).toEqual({ supplies: { rail_5: { own: { v_out: 5, amps: 1, efficiency: 0.9 } } } });
  });

  it("is kept across a reload, and a page kept before it existed starts fresh", () => {
    const kept = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
      removeItem: (k: string) => void kept.delete(k),
    });
    app.state.railOwn.logic_v = "2.5";
    Object.assign(app.state.railOwn.supply.gate_rail, { use: true, v_out: "12", amps: "0.5", efficiency_pct: "85" });
    expect(save(app.state)).toBe(true);
    const back = restore(setup);
    expect(back.railOwn).toEqual(app.state.railOwn);
    expect(railOwnOf(undefined)).toEqual(freshRailOwn());
    expect(railOwnOf({ supply: { gate_rail: { use: "yes", v_out: 12 } } })).toEqual(freshRailOwn());
  });
});
