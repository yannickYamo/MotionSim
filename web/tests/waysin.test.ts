// @vitest-environment happy-dom
// The first screen's ways in: three equal presses, each saying its outcome and,
// where a model is asked, that it uses the user's key; the product drawn beside them, the tile
// under the pointer previewed; a part brought first ranked against the applications it suits, then
// locked in as the user's part with straight to the answer; and Describe it's draft (a recorded
// reply of the chat) built into "What it must do", each figure tagged with where it came from.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const never = () => new Promise(() => undefined);
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "path", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(never)]));
  return {
    ...real,
    api: { ...api, frontEnd: vi.fn(never), requirements: vi.fn(never), mode: () => "server", keeps: () => true },
  };
});
vi.mock("../src/engine", async (original) => ({
  ...(await original<typeof import("../src/engine")>()),
  schedule: vi.fn(),
}));

import type { DeviceSummary, Requirement, Setup } from "../src/api";
import { wire } from "../src/events";
import { previewTile } from "../src/events/first";
import { previewApp, wanted } from "../src/model/input";
import { renderStage } from "../src/views/stage";
import { initial } from "../src/state";
import { APPLICATION, DESIGN, REQUIREMENTS } from "../src/steps";
import { app, res, ui } from "../src/store";
import { rowWord } from "../src/views/blockacts";
import { likelyApps } from "../src/views/partfirst";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { reqAsked } from "../src/engine/requirements";
import { requirementsPanel } from "../src/views/requirements";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const UNITS = JSON.parse(readFileSync("tests/fixtures/units-usual.json", "utf8")) as Record<string, unknown>;
const products = JSON.parse(readFileSync("tests/fixtures/products.json", "utf8")) as { devices: DeviceSummary[] };
const recorded = readFileSync("tests/fixtures/describe-washer.json", "utf8");
const USES: Record<string, string> = {
  example: "washing machine",
  "example-mosfet": "robot joint",
  "example-mosfet-40v": "power tool",
  "example-mosfet-80v": "drone propulsion",
  "example-gan": "vacuum cleaner",
  "example-sic": "air conditioner",
  "example-sic-module": "electric car",
};
/** A part of the user's own, read from its file: a 650 V SiC MOSFET of 25 A. */
const MINE = {
  ...setup.devices[0],
  ...products.devices[5],
  id: "mine",
  name: "My SiC switch",
  example: false,
  practice: null,
  use: null,
};

const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();
const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  // Nothing leaves the page here: what the server would answer is given where a test needs it, and
  // each unit's usual file as the engine gives it.
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (!String(url).includes("unit/usual")) return new Promise(() => undefined);
    const id = (JSON.parse(init!.body as string) as { application: string }).application;
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ unit: UNITS[id] }) });
  });
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  Element.prototype.scrollIntoView = () => undefined;
  // The products' made-up parts as the page's setup gives them: a name, a use and a practice card.
  const devices = products.devices.map((d) => ({
    ...(setup.devices.find((x) => x.id === d.id) ?? {}),
    ...d,
    name: `Made-up ${d.v_max} V ${d.technology}`,
    example: true,
    use: USES[d.id],
    practice: { ...d.practice!, rows: d.practice!.rows.map((r) => ({ ...r, why: "such drives have it" })) },
  }));
  app.setup = { ...structuredClone(setup), devices: [...devices, structuredClone(MINE)] as DeviceSummary[] };
  app.state = initial(app.setup);
  Object.assign(app.state, { step: APPLICATION, devices: [], added: [], application: "" });
  Object.assign(ui, { firstRun: true, firstPick: "", tiles: false, way: "app", preview: "", partFirst: null });
  Object.assign(ui, { draft: null, draftSaid: "", draftWords: "", drafting: false, drafted: [] });
  res.suggestion = null;
  wire();
  renderPanel();
});

describe("the ways in", () => {
  it("are four equal presses, each with its outcome in one line, the key said by the body that asks a model", () => {
    const ways = [...document.querySelectorAll<HTMLElement>("#panel .ways-in [data-way]")];
    expect(ways.map((w) => w.dataset.way)).toEqual(["app", "part", "describe", "board"]);
    expect(ways.map((w) => w.getAttribute("aria-pressed"))).toEqual(["true", "false", "false", "false"]);
    // One line each: an outcome, not a paragraph.
    for (const w of ways) {
      const said = w.querySelector(".way-said")!.textContent;
      expect(said.length, w.dataset.way).toBeGreaterThan(15);
      expect(said.length, w.dataset.way).toBeLessThanOrEqual(45);
    }
    // The first screen's question is what is shown: on a phone the empty drawing waits.
    expect(document.body.hasAttribute("data-asking")).toBe(true);
    // The application's tiles are the body by default: the common way costs no press.
    expect(document.querySelectorAll("#panel .way-body [data-first-app]").length).toBeGreaterThan(5);
    press('[data-way="describe"]');
    expect($("#panel #describe-box")).not.toBeNull();
    expect($("#panel .describe-go")!.textContent).toContain("Uses your API key");
    expect(document.body.hasAttribute("data-asking")).toBe(false);
    expect($("#panel [data-first-app]")).toBeNull();
  });

  it("draw the product beside them: the tile under the pointer, else the last one used, else the first", () => {
    expect(wanted()).toBe(true);
    expect(previewApp()).toBe("example");
    const tile = $<HTMLElement>('#panel [data-first-app="example-mosfet-80v"]')!;
    previewTile({ target: tile } as unknown as Event);
    expect(previewApp()).toBe("example-mosfet-80v");
    // Away from the tiles, the calm default again: the last application used.
    app.state.application = "example-gan";
    previewTile({ target: $("#panel h2")! } as unknown as Event);
    expect(previewApp()).toBe("example-gan");
  });
});

describe("3b's last rows", () => {
  it("the application chosen: each practice row one line, its why folded under it, nothing lost", () => {
    press('[data-first-app="example"]');
    const rows = [...document.querySelectorAll<HTMLDetailsElement>("#panel .practice details.practice-row")];
    const card = app.setup.devices.find((d) => d.id === "example")!.practice!.rows;
    expect(rows.length).toBe(card.length);
    rows.forEach((row, k) => {
      expect(row.open).toBe(false);
      // The one line: the block and what is usual; the why is the fold's body, never the summary's.
      expect(row.querySelector("summary .practice-name")!.textContent).toBe(card[k].name);
      expect(row.querySelector("summary .practice-why")).toBeNull();
      expect(row.querySelector(":scope > .practice-why")!.textContent.toLowerCase()).toContain(card[k].why);
    });
  });

  it("on a phone the application chosen and what it must do keep the product as a strip of about 160 px", () => {
    const css = readFileSync("src/style.css", "utf8");
    const at = css.indexOf('body[data-at="1"] .plate-box {');
    expect(at).toBeGreaterThan(0);
    expect(css.lastIndexOf("@media (max-width: 600px)", at)).toBeGreaterThan(css.lastIndexOf("}\n}", at));
    const rule = css.slice(at, css.indexOf("}", at));
    expect(rule).toMatch(/height:\s*160px/);
    expect(css.slice(css.lastIndexOf("@media", at), at)).toContain(
      'body[data-at="0"]:has(#panel .practice) .plate-box',
    );
  });

  it("the part's Add waits at the table's foot until a figure is typed (the phone's paste box)", () => {
    press('[data-way="part"]');
    const bar = () => $("#panel .quick-actions")!;
    expect(bar().hasAttribute("data-held")).toBe(true);
    const box = $<HTMLInputElement>("#panel .quick input[data-typed]")!;
    box.value = "100";
    box.dispatchEvent(new Event("input", { bubbles: true }));
    expect(bar().hasAttribute("data-held")).toBe(false);
    box.value = "";
    box.dispatchEvent(new Event("input", { bubbles: true }));
    expect(bar().hasAttribute("data-held")).toBe(true);
    // A row pasted holds too, and the panel drawn again keeps the press riding.
    ui.pasted = "VDS 100 V";
    renderPanel(true);
    expect(bar().hasAttribute("data-held")).toBe(false);
  });
});

describe("start from a part", () => {
  const bring = () => {
    press('[data-way="part"]');
    app.state.added = ["mine"];
    // The application's own made-up part is on the page beside it: the part brought replaces it.
    app.state.devices = ["example", "mine"];
    renderPanel(true);
  };

  it("leads with the datasheet, its key said, ours one press each; no product drawn before a part", () => {
    app.setup.can_read = false;
    press('[data-way="part"]');
    const drop = $("#panel #drop")!.textContent;
    expect(drop.indexOf("datasheet (PDF)")).toBeLessThan(drop.indexOf("double-pulse"));
    // No key: said beside the drop, with the one press to set it.
    expect($("#panel .key-missing")!.textContent).toContain("needs your API key");
    expect($("#panel .key-missing [data-settings]")).not.toBeNull();
    // Before a part is read the drawing is the power stage's schematic, nothing of any product.
    expect(previewApp()).toBe("");
    expect(wanted()).toBe(false);
    // Ours read as a scale, low voltage to high.
    const volts = [...document.querySelectorAll("#panel .part-ours b")].map((b) =>
      Number(/(\d+) V/.exec(b.textContent ?? "")?.[1]),
    );
    expect(volts).toEqual([...volts].sort((a, b) => a - b));
    // One of ours, one press: brought, and ranked at once.
    const ours = $<HTMLElement>("#panel .part-ours [data-example]")!;
    const id = ours.dataset.example!;
    ours.click();
    expect(app.state.added).toContain(id);
    expect($("#panel .part-first")).not.toBeNull();
    app.setup.can_read = true;
  });

  it("ranks by the voltage class each product's link needs, units included, never the reverse", async () => {
    likelyApps(MINE); // asks for the units' usual files
    await flush();
    await flush();
    const part = (id: string) => products.devices.find((d) => d.id === id)!;
    const ranked = (id: string) => likelyApps(part(id)).likely.map((l) => l.id);
    // The table: a 40 V part is a battery tool's or a drone's, never a car's or the mains'.
    expect(ranked("example-mosfet-40v")).toEqual(expect.arrayContaining(["example-mosfet-40v", "example-mosfet-80v"]));
    // 650 V: the mains products and the 400 V class; 1200 V: the 800 V car and the 800 V units.
    expect(ranked("example-sic")).toEqual(expect.arrayContaining(["example-sic", "example", "power_station"]));
    expect(ranked("example-sic-module")).toEqual(
      expect.arrayContaining(["example-sic-module", "unit", "home_battery", "string_inverter"]),
    );
    const never: [string, string[]][] = [
      ["example-mosfet-40v", ["example", "example-sic", "example-sic-module", "unit"]],
      ["example-sic", ["example-mosfet-40v", "example-mosfet", "unit", "string_inverter"]],
      ["example-sic-module", ["example", "example-sic", "power_station", "example-mosfet"]],
    ];
    for (const [id, not] of never) for (const n of not) expect(ranked(id), `${id} ranked for ${n}`).not.toContain(n);
    // What it rules out says why: a 1200 V part is far over-rated for the mains' link.
    const out = likelyApps(part("example-sic-module")).out;
    expect(out.find((r) => r.name === "Washing machine")!.why).toBe("far over-rated for their link");
    expect(likelyApps(part("example-mosfet-40v")).out.find((r) => r.name === "Electric car")!.why).toBe(
      "its voltage is under their link's",
    );
    // Each why one line, volts as a datasheet prints them: no "22.0 V", no "a 80 V".
    for (const id of ["example-mosfet-40v", "example-mosfet", "example-sic", "example-sic-module"])
      for (const l of likelyApps(part(id)).likely) expect(l.why, `${id} for ${l.id}`).not.toMatch(/\d\.0\b|\ba \d/);
  });

  it("ranks the applications its class suits, each with why, and offers the part alone", () => {
    const { likely, out } = likelyApps(MINE);
    // A 650 V SiC part: the air conditioner's and the washer's drives first, never the 40 V tool's.
    expect(likely[0].id).toBe("example-sic");
    expect(likely.map((l) => l.id)).toContain("example");
    expect(out.map((d) => d.name)).toContain("Power tool");
    bring();
    const rows = [...document.querySelectorAll<HTMLElement>("#panel .part-apps [data-part-app]")];
    expect(rows.map((r) => r.dataset.partApp)).toEqual([...likely.map((l) => l.id), ""]);
    expect(rows.at(-1)!.textContent).toContain("None, just this part");
    expect(rows[0].textContent).toContain("yours is its class");
    // One line each, volts as printed: no "a 80 V", no "48.0 V".
    for (const r of rows.slice(0, -1)) expect(r.querySelector(".quiet")!.textContent).not.toMatch(/\d\.0 V|\ba \d/);
    // The drawing is the part's schematic: its class drawn, its rating beside it.
    expect(previewApp()).toBe("");
    expect(wanted()).toBe(false);
    renderStage();
    expect($("#plate svg.schematic")!.textContent).toContain("650 V");
    // An application ranked for it, under the pointer or the keyboard, is previewed as the first
    // screen's tiles are, by the same press; away from the ranking, the schematic again.
    previewTile({ target: rows[0] } as unknown as Event);
    expect(previewApp()).toBe("example-sic");
    expect(wanted()).toBe(true);
    previewTile({ target: $("#panel h2")! } as unknown as Event);
    expect(previewApp()).toBe("");
    // A list drawn under a pointer still where it pressed is not hovered; a move over it is.
    const ptr = (type: string, x: number) => ({ type, target: rows[0], clientX: x, clientY: 5 }) as unknown as Event;
    previewTile(ptr("pointerdown", 5));
    previewTile(ptr("pointerover", 5));
    expect(previewApp()).toBe("");
    previewTile(ptr("pointermove", 6));
    expect(previewApp()).toBe("example-sic");
  });

  it("locks the part in as the user's, keeps no other, and goes on to what it must do, then the design", () => {
    bring();
    press('#panel [data-part-app="example-sic"]');
    expect(app.state.application).toBe("example-sic");
    expect(app.state.devices).toEqual(["mine"]);
    // Never straight to the answer: what it must do, the part shown kept.
    expect(app.state.step).toBe(REQUIREMENTS);
    expect(document.querySelector("#panel .part-locked")!.textContent).toContain("Your part, kept");
    // Kept, the design opens walked from its first block, the power budget; the next is its row's press.
    press(`#panel .actions [data-step="${DESIGN}"]`);
    expect(app.state.step).toBe(DESIGN);
    expect(document.querySelector("#block-budget")).not.toBeNull();
    expect(document.querySelector("#panel .door-next")).toBeNull();
    press("#panel [data-block-door='switch']");
    expect(document.querySelector("#block-budget")).toBeNull();
    expect(
      document.querySelector("#panel [aria-expanded='true']")!.closest<HTMLElement>("[data-block]")!.dataset.block,
    ).not.toBe("budget");
    expect(rowWord("switch")).toBe("your part");
    // Asked for from the first screen: no note that figures moved under the user.
    expect(ui.firstApp).toBe("mine");
  });

  it("puts the part in a unit's inverter stage when a unit is picked, the other stages proposed", async () => {
    bring();
    await flush();
    await flush();
    renderPanel(true);
    press('#panel [data-part-app="power_station"]');
    for (let k = 0; k < 6; k++) await flush();
    const u = app.state.unit!;
    const usual = UNITS.power_station as typeof u;
    expect(u.inverter.device).toBe("mine");
    expect(app.state.stageOwn.inverter).toContain("mine");
    // Every other stage as proposed.
    expect(u.boost?.device).toBe(usual.boost?.device);
    expect(u.aux?.device).toBe(usual.aux?.device);
    expect(rowWord("switch")).toBe("your part");
  });

  it("goes on with the part alone, no application", () => {
    bring();
    press('#panel [data-part-app=""]');
    expect(app.state.application).toBe("");
    expect(app.state.step).toBe(REQUIREMENTS);
  });
});

describe("describe it", () => {
  it("drafts from the chat, tags each figure, and Build it fills What it must do", async () => {
    const fetched = vi.fn((_url: string, init?: RequestInit) =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(JSON.parse(recorded) as unknown), init }),
    );
    vi.stubGlobal("fetch", fetched);
    press('[data-way="describe"]');
    ui.draftWords = "A washing machine with an 8 kg drum that spins at 1400 rpm.";
    press("[data-describe-go]");
    await flush();
    await flush();
    const sent = JSON.parse(fetched.mock.calls[0][1]!.body as string) as Record<string, unknown>;
    expect(sent).toEqual({ message: ui.draftWords, draft: true });
    const rows = [...document.querySelectorAll<HTMLElement>("#panel .draft-rows li")];
    expect(rows.map((r) => r.querySelector(".prov")!.textContent)).toEqual([
      "from your words",
      "from your words",
      "proposed",
      "proposed",
    ]);
    expect(rows[0].textContent).toContain('"an 8 kg drum"');
    // The drawing is the power stage, filled in with what the draft names: its motor's stage.
    expect(wanted()).toBe(false);
    renderStage();
    expect($("#plate svg.schematic")!.getAttribute("aria-label")).toContain("Three-phase inverter");
    press("[data-draft-build]");
    expect(app.state.application).toBe("example");
    expect(app.state.requirements).toEqual({ "drum.load": 8, "drum.spin": 1400 });
    expect(app.state.step).toBe(REQUIREMENTS);
    // On What it must do: the said figures tagged as the user's words, the rest proposed.
    const req = (key: string, entered: boolean): Requirement => ({
      id: key,
      key,
      label: key,
      unit: "",
      proposed: 1,
      value: 1,
      entered,
      low: 0,
      high: 2,
      why: "x",
      moves: "load",
    });
    reqAsked.answer = {
      application: "drum",
      label: "Washer",
      requirements: [req("drum.load", true), req("drum.wash", false)],
    };
    vi.spyOn(await import("../src/engine/requirements"), "requirementsNow").mockReturnValue(reqAsked.answer);
    const d = document.createElement("div");
    d.innerHTML = requirementsPanel();
    expect([...d.querySelectorAll(".prov")].map((p) => p.textContent)).toEqual(["from your words", "proposed"]);
  });

  it("names no product where the draft named none, and offers the applications", async () => {
    const none = { draft: { product: null, label: null, why: "", requirements: [] }, reply: "" };
    vi.stubGlobal("fetch", () => Promise.resolve({ ok: true, json: () => Promise.resolve(none) }));
    press('[data-way="describe"]');
    ui.draftWords = "A toaster";
    press("[data-describe-go]");
    await flush();
    await flush();
    expect($("#panel .draft")!.textContent).toContain("No product of ours was named");
    expect($("#panel [data-draft-build]")).toBeNull();
    expect($('#panel .draft [data-way="app"]')).not.toBeNull();
  });
});
