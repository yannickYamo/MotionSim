// @vitest-environment happy-dom
// A trade-off chart is pressed like the choices over it: a point, or its name, takes its way, the
// radio over it follows, the design is asked again and its figures change; the keyboard moves
// from point to point and takes one with Enter; a point pointed at or focused shows its figures
// on the house's flags.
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
import { initial } from "../src/state";
import { DESIGN, RESULTS } from "../src/steps";
import { app, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { board } from "../src/views/design";
import { forgetPath } from "../src/actions/path";
import { supplyUi } from "../src/actions/supplyblock";
import { modifying } from "../src/actions/blockacts";
import { showFlags } from "../src/views/tradeflag";
import { viaApi } from "./pathask.quiet";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const asked = api.path as unknown as ReturnType<typeof vi.fn>;
const settle = () => new Promise((r) => setTimeout(r, 0));
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);
const press = (s: string) => $<HTMLElement>(s)!.click();

/** The flyback rail made one way or the other: the figures the engine gives for each. */
const flyback = (way: "active_clamp" | "clamped"): PathPiece => ({
  id: "flyback",
  name: "Flyback from the bus",
  kind: "flyback",
  v_out: 15,
  i_out: 0.11,
  said: `290 to 373 V in, 15 V at 110 mA, ${way === "clamped" ? "0.36" : "0.31"} W lost`,
  level: "ok",
  checks: [],
  loss: way === "clamped" ? 0.36 : 0.31,
  feeds: ["gate drivers"],
  way,
  beside: [
    {
      id: "active_clamp",
      name: "active-clamp flyback",
      loss: 0.31,
      volume: 2e-6,
      said: "",
      taken: way === "active_clamp",
      proposed: true,
    },
    { id: "clamped", name: "valley-switched flyback", loss: 0.36, volume: 1e-6, said: "", taken: way === "clamped" },
  ],
});

const answer = (rail: PathPiece): PathAnswer => ({
  stages: [
    { id: "source", name: "Source", kind: "battery", said: "14 cells in series, 20 Ah" },
    { id: "link", name: "DC link", level: "ok", capacitance: 470e-6, said: "the usual parts", blocks: [] },
    { id: "aux", name: "Control supplies", level: "ok", gate: "bootstrap", said: "", loss: rail.loss, rails: [rail] },
    { id: "inverter", name: "Inverter", part: "example-mosfet" },
    { id: "motor", name: "Motor" },
  ],
  drawn: { i_rms: 10, i_peak: 20, from: "the design point" },
  link_usual: { precharge: true, contactor: true, fuse: true, sensing: true },
  assumed: [],
  level: "ok",
  losses: { link: 0.1, supplies: rail.loss ?? 0, inverter: 5, motor: 10 },
  efficiency: 0.9,
});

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
  modifying.block = "supply";
  asked.mockReset();
  asked.mockResolvedValue(answer(flyback("active_clamp")));
  wire();
  renderPanel();
  await settle();
  renderPanel(true);
  press("[data-supply-way='another']");
});

const point = (way: string) => $<SVGGElement>(`svg.tradeoff .trade-point[data-rail-way='${way}']`)!;
const checked = () => $<HTMLInputElement>("input[name='rail-flyback']:checked")!.value;

describe("a trade-off chart's point", () => {
  it("takes its way when pressed: the radio follows, the design is asked again and its figures change", async () => {
    expect(point("active_clamp").classList.contains("is-taken")).toBe(true);
    expect(checked()).toBe("active_clamp");
    expect($(".trade-meaning")!.textContent).toMatch(/^Active-clamp flyback, proposed\./);
    const before = asked.mock.calls.length;
    asked.mockResolvedValue(answer(flyback("clamped")));
    // Pressed by its name, not its dot: the whole point is the target.
    point("clamped")
      .querySelector("text")!
      .dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(app.state.railWays.flyback).toBe("clamped");
    await settle();
    renderPanel(true);
    expect(asked.mock.calls.length).toBeGreaterThan(before);
    // The chart and the radios agree, and the figures are the new way's.
    expect(checked()).toBe("clamped");
    expect(point("clamped").classList.contains("is-taken")).toBe(true);
    expect(point("active_clamp").getAttribute("role")).toBe("button");
    expect($(".trade-meaning")!.textContent).toMatch(
      /^Valley-switched flyback in use\. Active-clamp flyback is proposed\./,
    );
    expect($("#panel")!.textContent).toContain("360 mW lost");
  });

  it("is reached by the arrows and taken by Enter", () => {
    const first = point("active_clamp");
    first.focus();
    // The arrows go along the room axis: the smaller flyback is the first.
    first.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    expect(document.activeElement).toBe(point("clamped"));
    // The chart's one tab stop moved with it (roving tabindex).
    expect(point("clamped").getAttribute("tabindex")).toBe("0");
    expect(first.getAttribute("tabindex")).toBe("-1");
    // Escape puts its flag away where the focus stands (WCAG 1.4.13).
    point("clamped").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(point("clamped").closest("svg")!.querySelector(".trade-cursor")!.getAttribute("visibility")).toBe("hidden");
    point("clamped").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    expect(app.state.railWays.flyback).toBe("clamped");
  });

  it("shows its figures on one flag, clear of its point, the names it covers dimmed", () => {
    const g = point("clamped");
    const lines = JSON.parse(g.getAttribute("data-flag")!) as string[];
    expect(lines).toEqual([
      "Valley-switched flyback",
      "360\u00a0mW lost, 1\u00a0cm³",
      // A long line broken after its comma: the flag kept narrow enough to stand clear.
      "vs proposed: 50\u00a0mW more loss,",
      "2× smaller",
    ]);
    showFlags(g);
    const flag = $("svg.tradeoff .trade-cursor")!;
    expect(flag.getAttribute("visibility")).toBe("inherit");
    expect([...flag.querySelectorAll("text")].map((t) => t.textContent)).toEqual([...lines, "", ""]);
    expect(g.classList.contains("is-on")).toBe(true);
    // Inside the plot, and clear of the point by more than its ring.
    const [fx, fy] = /translate\(([\d.-]+) ([\d.-]+)\)/.exec(flag.getAttribute("transform")!)!.slice(1).map(Number);
    const w = Number(flag.querySelector("rect")!.getAttribute("width"));
    const h = Number(flag.querySelector("rect")!.getAttribute("height"));
    const [px, py] = g.getAttribute("data-at")!.split(" ").map(Number);
    const [bx, by, bw, bh] = $("svg.tradeoff")!.getAttribute("data-box")!.split(" ").map(Number);
    expect(fx >= bx && fy >= by && fx + w <= bx + bw && fy + h <= by + bh).toBe(true);
    const gap = Math.hypot(Math.max(fx - px, 0, px - fx - w), Math.max(fy - py, 0, py - fy - h));
    expect(gap).toBeGreaterThanOrEqual(12);
    // Every other name it stands over is dimmed, and none it does not.
    for (const o of document.querySelectorAll("svg.tradeoff .trade-point")) {
      if (o === g) continue;
      const [nx, ny, nw, nh] = o.getAttribute("data-name")!.split(" ").map(Number);
      const under = fx < nx + nw && nx < fx + w && fy < ny + nh && ny < fy + h;
      expect(o.classList.contains("is-under")).toBe(under);
    }
  });
});
