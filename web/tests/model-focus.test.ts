// @vitest-environment happy-dom
// A block of the design in focus on the product: which parts it lights, where the camera goes, and
// how the flat drawing paints it; and every product drawn clean, its board seated inside it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { buildScene } from "../src/model/scene";
import type { SceneInput, SceneModel } from "../src/model/scene";
import type { BoardInput } from "../src/model/board";
import { blockAnchor, blockFrame, blockGroups, blockLit } from "../src/model/focus";
import type { BlockId } from "../src/model/focus";
import { NEON, inkOf } from "../src/model/palette";
import { mount } from "../src/model/rendersvg";
import { linkOf } from "../src/model/links3";
import { asBlocks } from "../src/model/blockmap";

const board = (over: Partial<BoardInput> = {}): BoardInput => ({
  stages: [{ id: "source" }, { id: "link" }, { id: "inverter", switches: 6 }],
  caps: 4,
  pkg: "to247",
  positions: 1,
  sink: true,
  aux: true,
  out: { ways: 3, words: "U V W" },
  inputGroup: "source_in",
  ...over,
});

const drive = (product: string, poles = 48, outrunner = false): SceneInput => ({
  product,
  motor: { kind: "pmsm", magnets: "surface", poles, outrunner },
  board: board(),
  doors: ["source", "link", "inverter", "aux", "control", "motor"],
});

const unit = (product: string, modules = 15): SceneInput => ({
  product,
  motor: null,
  board: board({
    stages: [
      { id: "input" },
      { id: "solar", switches: 2, magnet: "choke", inlet: 2 },
      { id: "link" },
      { id: "inverter", switches: 4, magnet: "filter" },
    ],
    inputGroup: "pack_in",
    out: { ways: 3, words: "L N PE" },
  }),
  energy: { modules, kwh: 10, chargers: 2, solar: true, grid: true },
  doors: ["solar", "pack", "inverter", "aux", "control"],
});

const ALL: SceneInput[] = [
  drive("wash-machine"),
  drive("robot", 10),
  drive("hammer", 4),
  drive("drone", 14, true),
  drive("vacuum-cleaner", 4),
  drive("air-conditioning", 6),
  drive("car", 8),
  unit("home_battery"),
  unit("string_inverter"),
  unit("unit"),
  unit("power_station", 2),
];

/** Every point of a group's lines. */
const points = (s: SceneModel, group: string): number[][] =>
  [...s.built.lines.values()]
    .filter((l) => l.group === group)
    .flatMap((l) => Array.from({ length: l.xyz.length / 3 }, (_, i) => l.xyz.slice(i * 3, i * 3 + 3)));

describe("a block lights its own part", () => {
  const washer = buildScene(drive("wash-machine"));

  it("maps the six blocks onto the washing machine's parts", () => {
    expect(blockGroups(washer, "motor")).toEqual(["motor"]);
    expect(blockGroups(washer, "switch")).toEqual(["link", "inverter"]);
    expect(blockGroups(washer, "controller")).toEqual(["control"]);
    expect(blockGroups(washer, "control")).toEqual(["control", "motor"]);
    // The supply is the control supply: never the source it is fed from, which is the budget's.
    expect(blockGroups(washer, "supply")).toEqual(expect.arrayContaining(["aux"]));
    expect(blockGroups(washer, "supply")).not.toContain("source_in");
    // The budget is the bus: the supply's entry and the DC link, never the whole board.
    expect(blockGroups(washer, "budget")).toEqual(["source_in", "link"]);
  });

  it("lights a block's own cables, and the supply's lead only where its source is drawn", () => {
    expect(blockLit(washer, "motor")).toContain("motor");
    expect(blockLit(washer, "switch")).not.toContain("source");
    expect(blockLit(washer, "budget")).not.toContain("motor");
    // The budget's own cable is the supply's lead to the board; the washer draws no source for it to
    // come from, and a lead lit to nowhere would end in the air.
    expect(washer.cables.some((c) => c.door === "source")).toBe(true);
    expect(blockLit(washer, "budget")).not.toContain("source");
  });

  it("frames a part on the board with the whole board round it, and the motor alone", () => {
    expect(blockFrame(washer, "controller")).toEqual({ groups: ["board"], pad: 0.5 });
    expect(blockFrame(washer, "motor").groups).toEqual(["motor"]);
    expect(blockFrame(washer, "control").groups).toEqual(["motor", "board"]);
  });

  it("gives a unit no motor: motor lights nothing, and its loop is the inverter", () => {
    const home = buildScene(unit("home_battery"));
    expect(blockLit(home, "motor")).toEqual([]);
    expect(blockAnchor(home, "motor")).toBeNull();
    expect(blockGroups(home, "control")).toEqual(["control", "inverter"]);
    // Each stage is its own block: the array's and the inverter light their own part alone.
    expect(blockGroups(home, "solar")).toEqual(["solar"]);
    expect(blockGroups(home, "inverter")).toEqual(["inverter"]);
  });

  it("finds an anchor for every block a product has", () => {
    const drive: BlockId[] = ["budget", "switch", "motor", "supply", "controller", "control"];
    const unit: BlockId[] = ["battery", "inverter", "controller", "control"];
    for (const input of ALL) {
      const s = buildScene(input);
      for (const id of input.energy ? unit : drive) {
        const a = blockAnchor(s, id);
        if (id === "motor" && !input.motor) continue;
        expect(a, `${input.product} ${id}`).not.toBeNull();
        expect(a!.top[2]).toBeGreaterThanOrEqual(a!.mid[2]);
      }
    }
  });
});

describe("the flat drawing paints a block in focus", () => {
  afterEach(() => vi.unstubAllGlobals());

  const mounted = (input: SceneInput) => {
    const host = document.createElement("div");
    document.body.append(host);
    const s = buildScene(input);
    return { s, host, m: mount(host, s) };
  };
  /** The drawn lines: every path with a shape, the link (drawn only when asked) aside. */
  const strokes = (host: HTMLElement) =>
    [...host.querySelectorAll<SVGPathElement>("path")].filter((p) => p.getAttribute("d"));

  it("draws no cable at rest: the product reads without its harness", () => {
    const { host, m } = mounted(drive("wash-machine"));
    m.paint([], {}, false);
    const cables = [...host.querySelectorAll<SVGPathElement>("path[stroke-width='2']")];
    expect(cables.length).toBeGreaterThan(0);
    for (const c of cables) expect(c.style.display).toBe("none");
  });

  it("lights the motor in the power neon, steps the rest back, and shows only the motor's cable", () => {
    const { s, host, m } = mounted(drive("wash-machine"));
    m.paint(blockLit(s, "motor"), {}, false, true);
    const all = strokes(host);
    const lit = all.filter((p) => p.getAttribute("stroke") === NEON.power);
    const stepped = new Set(["shell", "board", "grid", "tub", "crease", "part"].map((g) => inkOf(g, "dim")));
    const dim = all.filter((p) => stepped.has(p.getAttribute("stroke") ?? ""));
    expect(lit.length).toBeGreaterThan(0);
    expect(dim.length).toBeGreaterThan(lit.length);
    // Stepped back, never a ghost: the product's outline keeps at least half its light over the ground.
    const lum = (hex: string) => parseInt(hex.slice(1, 3), 16);
    expect(lum(inkOf("shell", "dim")) - 0x14).toBeGreaterThan((lum(inkOf("shell", null)) - 0x14) / 2);
    const cables = [...host.querySelectorAll<SVGPathElement>("path[stroke-width='2']")];
    expect(cables.filter((c) => c.style.display !== "none")).toHaveLength(1);
  });

  it("draws a chip's link along its way, arrowhead where it arrives, and takes it away", () => {
    const { s, host, m } = mounted(drive("wash-machine"));
    const link = linkOf(asBlocks(s), { block: "switch", other: "motor", way: "out", said: "20 kHz" })!;
    m.links([link]);
    const drawn = [...host.querySelectorAll("[data-link-key]")];
    // The run (board, then the harness to each motor) and its arrowhead.
    expect(drawn.length).toBeGreaterThanOrEqual(2);
    expect(drawn[0].getAttribute("d")).toMatch(/^M[-\d.]+ [-\d.]+(L[-\d.]+ [-\d.]+){2,}$/);
    m.links([]);
    expect(host.querySelectorAll("[data-link-key]")).toHaveLength(0);
  });

  it("built again, takes up where the last drawing stood, then eases on (the sweep's cut at the answer)", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    const first = mounted(drive("wash-machine"));
    const f = blockFrame(first.s, "motor");
    void first.m.camera.go(f.groups, f.pad, 0);
    void first.m.open(1, 0);
    const was = first.m.trace();
    // A block came (the control supply): the scene is built again with one more door.
    const again = mounted({ ...drive("wash-machine"), board: board({ aux: false }) });
    const fresh = again.m.trace().camera;
    again.m.resume(was);
    const now = again.m.trace();
    expect(now.camera.zoom).toBeCloseTo(was.camera.zoom, 9);
    expect(now.camera.target).toEqual(was.camera.target);
    expect(now.camera.zoom).not.toBeCloseTo(fresh.zoom, 3);
    expect([now.lift, now.open]).toEqual([was.lift, was.open]);
  });

  it("opens a stack over the same frames as the lift stands still (the sweep's opening that jumped at the end)", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: false }));
    vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"] });
    try {
      const { m } = mounted(drive("drone", 14, true));
      void m.lift(0, 420);
      void m.open(1, 420);
      vi.advanceTimersByTime(210);
      const half = m.trace().open;
      expect(half).toBeGreaterThan(0.05);
      expect(half).toBeLessThan(0.95);
    } finally {
      vi.useRealTimers();
    }
  });

  it("jumps to the part at once under reduced motion", async () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    const { s, host, m } = mounted(drive("wash-machine"));
    const root = host.querySelector("svg > g")!;
    const before = root.getAttribute("transform");
    const f = blockFrame(s, "motor");
    const moved = m.camera.go(f.groups, f.pad, 420);
    expect(root.getAttribute("transform")).not.toBe(before);
    await moved;
  });
});

describe("every product is drawn clean, its board seated in it", () => {
  it("builds all eleven, with the board inside the product's own outline", () => {
    for (const input of ALL) {
      const s = buildScene(input);
      const shell = s.built.bounds.get("shell")!;
      const b = s.built.bounds.get("board")!;
      for (let k = 0; k < 3; k++) {
        expect(b.min[k], `${input.product} board axis ${k}`).toBeGreaterThanOrEqual(shell.min[k] - 1);
        expect(b.max[k], `${input.product} board axis ${k}`).toBeLessThanOrEqual(shell.max[k] + 1);
      }
    }
  });

  it("bolts the washing machine's direct drive to its tub's back, below the worktop", () => {
    const s = buildScene(drive("wash-machine"));
    const motor = s.built.bounds.get("motor")!;
    const tub = s.built.bounds.get("tub")!;
    // Behind the tub, and meeting its back (its shaft runs on into the drum).
    expect(motor.min[1]).toBeLessThan(tub.min[1]);
    expect(motor.max[1]).toBeGreaterThan(tub.min[1]);
    expect(tub.min[1] - motor.min[1]).toBeLessThan(80);
    // The board sits low in the machine, under the tub, not on top of it.
    expect(s.built.bounds.get("board")!.max[2]).toBeLessThan(tub.min[2]);
  });

  it("keeps the roof's modules on the roof, and the drone and the station free of stray lines", () => {
    const home = buildScene(unit("home_battery", 24));
    for (const [x, , z] of points(home, "solar_array")) {
      expect(x).toBeGreaterThanOrEqual(-300);
      expect(x).toBeLessThanOrEqual(9300);
      expect(z).toBeLessThanOrEqual(5100);
    }
    const drone = buildScene(drive("drone", 14, true));
    expect(Math.min(...points(drone, "shell").map((p) => p[2]))).toBeGreaterThanOrEqual(-40);
    const station = buildScene(unit("power_station", 2));
    expect(Math.max(...points(station, "solar_array").map((p) => p[0]))).toBeLessThanOrEqual(500);
  });
});
