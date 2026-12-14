// @vitest-environment happy-dom
// Start from your board: the fourth way in shown where a board can be read; a board read
// (a recorded answer of the engine for our made-up 48 V drive and mains drive) said block by block,
// each "found on your board" with Not this, the motor and control proposed; an application picked
// puts every found block in the design, marked; a block's own Import takes a board file and its part
// alone; and the board drawn in the product, its found parts in their blocks' groups, on the board.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mode = vi.hoisted(() => ({ now: "server" }));
vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const never = () => new Promise(() => undefined);
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "path", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(never)]));
  return {
    ...real,
    api: {
      ...api,
      board: vi.fn(),
      frontEnd: vi.fn(never),
      requirements: vi.fn(never),
      mode: () => mode.now,
      keeps: () => true,
    },
  };
});
vi.mock("../src/engine", async (original) => ({
  ...(await original<typeof import("../src/engine")>()),
  schedule: vi.fn(),
}));

import { api } from "../src/api";
import type { DeviceSummary, Setup } from "../src/api";
import { takeBoard } from "../src/actions/boardfirst";
import { board, forgetBoard } from "../src/board/reading";
import { drawnBoard, notThis } from "../src/board/found";
import type { BoardRead } from "../src/board/types";
import { wire } from "../src/events";
import { onChange } from "../src/events/choosing";
import { buildScene } from "../src/model/scene";
import { doorStates, sceneInput } from "../src/model/input";
import { initial } from "../src/state";
import { APPLICATION, DESIGN } from "../src/steps";
import { app, res, ui } from "../src/store";
import { ACCEPTS, actNow, backToOurs, dropFor, marks, rowWord } from "../src/views/blockacts";
import type { BlockId, DriveBlock } from "../src/views/blocks";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { board as doors } from "../src/views/design";

const json = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = json("setup") as Setup;
const products = json("products") as { devices: DeviceSummary[] };
const DC = json("board-drive48") as BoardRead;
const MAINS = json("board-mains") as BoardRead;
const boardMock = api.board as unknown as ReturnType<typeof vi.fn>;
const USES: Record<string, string> = {
  example: "washing machine",
  "example-mosfet": "robot joint",
  "example-mosfet-40v": "power tool",
  "example-mosfet-80v": "drone propulsion",
  "example-gan": "vacuum cleaner",
  "example-sic": "air conditioner",
  "example-sic-module": "electric car",
};

const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();
const flush = () => new Promise((r) => setTimeout(r, 0));
const file = (name: string) => new File(["(kicad_pcb (version 20241229))"], name);

/** A board read through the first screen's drop, its recorded answer given back. */
async function bring(answer: BoardRead): Promise<void> {
  boardMock.mockResolvedValueOnce(structuredClone(answer));
  press('[data-way="board"]');
  const input = $<HTMLInputElement>("[data-board-first]")!;
  Object.defineProperty(input, "files", { value: [file(answer.name)], configurable: true });
  onChange({ target: input } as unknown as Event);
  for (let k = 0; k < 5 && !board.answer; k++) await flush();
  renderPanel(true);
}

beforeEach(() => {
  mode.now = "server";
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("fetch", () => new Promise(() => undefined));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  Element.prototype.scrollIntoView = () => undefined;
  const devices = products.devices.map((d) => ({
    ...(setup.devices.find((x) => x.id === d.id) ?? {}),
    ...d,
    name: `Made-up ${d.v_max} V ${d.technology}`,
    example: true,
    use: USES[d.id],
    practice: { ...d.practice!, rows: d.practice!.rows.map((r) => ({ ...r, why: "such drives have it" })) },
  }));
  app.setup = { ...structuredClone(setup), devices: devices };
  app.state = initial(app.setup);
  Object.assign(app.state, { step: APPLICATION, devices: [], added: [], application: "" });
  Object.assign(ui, { firstRun: true, firstPick: "", tiles: false, way: "app", preview: "", partFirst: null });
  res.suggestion = null;
  forgetBoard();
  notThis.clear();
  for (const k of Object.keys(marks)) delete marks[k as BlockId];
  for (const k of Object.keys(actNow)) delete actNow[k as BlockId];
  boardMock.mockReset();
  wire();
  renderPanel();
});

describe("start from your board", () => {
  it("is the fourth way where a board can be read, and not on the browser's own engine", () => {
    expect($('[data-way="board"] .way-said')!.textContent).toContain("KiCad or IPC-2581");
    expect($(".ways-in")!.classList.contains("is-four")).toBe(true);
    mode.now = "browser";
    renderPanel(true);
    expect($('[data-way="board"]')).toBeNull();
  });

  it("offers the drop and our own boards, one press each", () => {
    press('[data-way="board"]');
    expect($<HTMLInputElement>("[data-board-first]")!.accept).toContain(".kicad_pcb");
    const ours = [...document.querySelectorAll<HTMLElement>("[data-board-example]")].map((b) => b.dataset.boardExample);
    expect(ours).toEqual(["drive_48v.kicad_pcb", "drive_mains.xml"]);
  });

  it("says what was found block by block, with Not this, and what is proposed", async () => {
    await bring(DC);
    expect(boardMock).toHaveBeenCalledOnce();
    const rows = [...document.querySelectorAll<HTMLElement>(".found-rows li")];
    const tag = (id: string) => $(`[data-found="${id}"] .prov`)!.textContent;
    expect(tag("switch")).toBe("found on your board");
    expect(tag("controller")).toBe("found on your board");
    // The 48 V board has no mains input: its front end is proposed.
    expect(tag("front_end")).toBe("proposed");
    expect(rows.at(-2)!.textContent).toContain("Motor");
    expect(rows.at(-1)!.textContent).toContain("Control");
    expect($('[data-found="budget"] .found-said')!.textContent).toContain("226 µF");
    press('[data-board-not="controller"]');
    expect(tag("controller")).toBe("proposed");
    expect($('[data-board-not="controller"]')!.textContent).toBe("Take it");
  });

  it("ranks the applications its switches' voltage suits", async () => {
    await bring(DC);
    const apps = [...document.querySelectorAll<HTMLElement>("[data-board-app]")].map((b) => b.dataset.boardApp);
    // A 100 V board suits the low-voltage drives, never the mains' or the car's.
    expect(apps.length).toBeGreaterThan(0);
    expect(apps).not.toContain("example");
    expect(apps).not.toContain("example-sic-module");
  });

  it("puts every found block in the design once an application is picked, each marked", async () => {
    await bring(MAINS);
    press('[data-board-app="example"]');
    expect(app.state.step).toBe(DESIGN);
    expect(app.state.application).toBe("example");
    for (const id of ["budget", "front_end", "switch", "supply", "controller"] as BlockId[])
      expect(rowWord(id), id).toBe("found on your board");
    expect(rowWord("motor")).toBe("");
    expect(app.state.sink.c_link_uf).toBe("476");
    expect([app.state.supply, app.state.conditions.front_end]).toEqual(["mains", "rectifier"]);
    // The switch's figures are not on a board: said as needed, ours used.
    expect(marks.switch!.figures!.find((f) => f.prov === "needed")).toBeTruthy();
    // Not this, later: the block goes back to ours.
    expect(backToOurs("budget")).toBe(true);
    expect(rowWord("budget")).toBe("");
  });
});

describe("a board's blocks in the design", () => {
  it("says found on your board once per door, the figures it found folded under their count", async () => {
    await bring(DC);
    press(`[data-board-app="${document.querySelector<HTMLElement>("[data-board-app]")!.dataset.boardApp}"]`);
    for (const id of ["budget", "switch", "supply", "controller"] as BlockId[]) {
      doors.open = id;
      renderPanel(true);
      const door = $(`#panel [data-block="${id}"]`)!;
      expect((door.textContent.match(/found on your board/gi) ?? []).length, id).toBe(1);
      expect(door.querySelector(".block-found > summary")!.textContent, id).toMatch(/^\d+ found on it$/);
    }
    // What a board cannot give stays in view, said as needed.
    doors.open = "switch";
    renderPanel(true);
    expect($('#panel [data-block="switch"] .block-mark > .block-figs')!.textContent).toContain("needed");
  });

  it("gives the switch's chip on the drawing the state its door says", async () => {
    await bring(DC);
    press(`[data-board-app="${document.querySelector<HTMLElement>("[data-board-app]")!.dataset.boardApp}"]`);
    const proposal = json("answers").proposal;
    // Another part was worked out while the part under test was not: the door says Undecided.
    res.proposal = {
      ...proposal,
      candidates: proposal.candidates.map((c: { id: string }) => ({ ...c, id: `other-${c.id}` })),
    };
    expect(doorStates().inverter).toBeUndefined();
  });
});

describe("a board brought to a block's Import", () => {
  it("is taken by every block that imports, and gives that block alone its part", async () => {
    for (const id of Object.keys(ACCEPTS) as DriveBlock[]) {
      if (!ACCEPTS[id].input) continue;
      const d = document.createElement("div");
      d.innerHTML = dropFor(id);
      expect(d.querySelector("input")!.accept, id).toContain(".kicad_pcb");
      expect(d.textContent, id).toContain("IPC-2581");
    }
    Object.assign(app.state, { application: "example", devices: ["example"], lead: "example", step: DESIGN });
    boardMock.mockResolvedValueOnce(structuredClone(DC));
    takeBoard(file("drive_48v.kicad_pcb"), "budget");
    for (let k = 0; k < 5 && !board.answer; k++) await flush();
    const d = document.createElement("div");
    d.innerHTML = dropFor("budget");
    expect(d.querySelector("caption")!.textContent).toBe("Found on drive_48v.kicad_pcb");
    $("#panel")!.innerHTML = d.innerHTML;
    press('[data-board-use-block="budget"]');
    expect(rowWord("budget")).toBe("found on your board");
    expect(rowWord("switch")).toBe("");
  });
});

describe("the board drawn", () => {
  it("replaces the proposed board in the product, its found parts lit in their blocks' groups", async () => {
    await bring(DC);
    const drawn = drawnBoard()!;
    expect(drawn.parts.length).toBe(38);
    const input = sceneInput()!;
    expect(input.fromFile).toBe(drawn);
    const scene = buildScene(input);
    const bounds = scene.built.bounds;
    const plate = bounds.get("board")!;
    // The switches in the inverter's group, the controller in the control's, the link's capacitors in the link's.
    for (const g of ["inverter", "control", "link", "aux"]) expect(bounds.has(g), g).toBe(true);
    expect(scene.dies.inverter).toHaveLength(6);
    // Each part where it is on the board: the controller's place across the plate is its place on the file's board.
    const u4 = drawn.parts.find((p) => p.ref === "U4")!;
    const ctl = bounds.get("control")!;
    for (const [k, along, size] of [
      [0, u4.x + u4.w / 2, drawn.outline.w],
      [1, u4.y + u4.d / 2, drawn.outline.d],
    ] as const) {
      const span = plate.max[k] - plate.min[k];
      const placed = Math.abs((ctl.min[k] + ctl.max[k]) / 2 - plate.min[k]) / span;
      expect(Math.min(placed, 1 - placed)).toBeCloseTo(Math.min(along / size, 1 - along / size), 1);
    }
    // Every part on the board's plate.
    for (const g of ["inverter", "control", "link", "aux"]) {
      const b = bounds.get(g)!;
      for (const k of [0, 1]) {
        expect(b.min[k], g).toBeGreaterThanOrEqual(plate.min[k] - 1e-6);
        expect(b.max[k], g).toBeLessThanOrEqual(plate.max[k] + 1e-6);
      }
    }
  });
});
