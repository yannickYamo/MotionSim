// Nothing leaves its board, and no board leaves its product. For each of the eleven products,
// over the designs that change its board (its stages, its switches and how they are packaged, its
// capacitors, its supplies), every line drawn on a board lies on that board's outline (inside the
// rectangle, on the disc, off a ring's hole), every area lies on its board, and the boards lie
// inside the housing that holds them, at their real size.
import { describe, expect, it } from "vitest";
import { Builder } from "../src/model/build";
import { buildBoard } from "../src/model/board";
import type { BoardInput, StageSpec } from "../src/model/board";
import { newArt } from "../src/model/boardart";
import { onBoard, zoneEdge } from "../src/model/boardform";
import type { BoardForm, Role, Zone } from "../src/model/boardform";
import { buildScene, productOf } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import type { PkgClass } from "../src/model/packages";

const DRIVES = ["wash-machine", "robot", "hammer", "drone", "vacuum-cleaner", "air-conditioning", "car"];
const UNITS = ["unit", "home_battery", "string_inverter", "power_station"];
const PKGS: PkgClass[] = ["module", "to247", "to220", "d2pak", "smd"];

const driveStages = (switches: number, mains: boolean): StageSpec[] => [
  { id: "source" },
  ...(mains ? [{ id: "front_end", switches: 1, magnet: "choke" as const }] : []),
  { id: "link" },
  { id: "inverter", switches },
];

const unitStages = (all: boolean, three: boolean): StageSpec[] => [
  { id: "input" },
  ...(all
    ? [
        { id: "solar", switches: 2, magnet: "choke" as const, inlet: 6, inletWords: "PV" },
        { id: "charger", switches: 4, magnet: "choke" as const, inlet: 3, inletWords: "AC" },
        { id: "boost", switches: 8, magnet: "transformer" as const },
      ]
    : []),
  { id: "link" },
  { id: "inverter", switches: three ? 6 : 4, magnet: "filter" as const },
];

/** The designs each product is drawn for: every packaging, the fewest and most capacitors, with
 *  and without the supplies, its stages as few and as many as it can have. */
function designs(product: string): SceneInput[] {
  const unit = UNITS.includes(product);
  const out: SceneInput[] = [];
  const sets = unit
    ? [unitStages(false, false), unitStages(true, true)]
    : [driveStages(6, false), driveStages(6, true), driveStages(4, false), driveStages(8, true)];
  for (const stages of sets)
    for (const pkg of PKGS)
      for (const caps of [2, 8]) {
        const board: BoardInput = {
          stages,
          caps,
          pkg,
          positions: pkg === "module" ? 6 : 1,
          sink: caps === 8,
          aux: caps === 2 || unit,
          out: unit ? { ways: 4, words: "L1 L2 L3 N" } : { ways: 3, words: "U V W" },
          inputGroup: unit ? "pack_in" : "source_in",
        };
        out.push({
          product,
          motor: unit ? null : { kind: "pmsm", magnets: "surface", poles: 8, outrunner: product === "drone" },
          board,
          doors: [],
          energy: unit ? { modules: 15, kwh: 10, chargers: 2, solar: true, grid: true } : undefined,
        });
      }
  return out;
}

const formOf = (input: SceneInput): BoardForm => productOf(new Builder(), input).board;

const zonesOf = (form: BoardForm): [Role, Zone][] =>
  Object.entries(form.zones).flatMap(([r, z]) =>
    (Array.isArray(z) ? z : [z]).map((zz): [Role, Zone] => [r as Role, zz]),
  );

/** Each point drawn on the boards that lies on none of them, as `group (x, y)`. */
function offBoard(input: SceneInput, form: BoardForm): string[] {
  const b = new Builder();
  buildBoard(b, input.board, form, newArt());
  const out: string[] = [];
  for (const l of b.out.lines.values())
    for (let i = 0; i < l.xyz.length; i += 3) {
      const [x, y, z] = [l.xyz[i], l.xyz[i + 1], l.xyz[i + 2]];
      const on = form.panels.some((p) => z >= p.at[2] - 12 && onBoard(p.outline, x - p.at[0], y - p.at[1], -0.3));
      if (!on) out.push(`${l.group} (${x.toFixed(1)}, ${y.toFixed(1)})`);
    }
  return [...new Set(out)];
}

describe("every part on its board, every board in its product", () => {
  for (const product of [...DRIVES, ...UNITS]) {
    it(`${product}: each area on its board`, () => {
      const form = formOf(designs(product)[0]);
      for (const [role, z] of zonesOf(form)) {
        const panel = form.panels.find((p) => p.roles.includes(role)) ?? form.panels.find((p) => p.art)!;
        const off = zoneEdge(panel.outline, z).filter(([x, y]) => !onBoard(panel.outline, x, y, -0.01));
        expect(off, `${role} leaves its board`).toEqual([]);
      }
    });

    it(`${product}: nothing drawn off its board, for every design`, () => {
      for (const input of designs(product)) {
        const form = formOf(input);
        const off = offBoard(input, form);
        const what = `${input.board.pkg}, ${input.board.caps} caps, ${input.board.stages.map((s) => s.id).join("+")}`;
        expect(off.slice(0, 5), what).toEqual([]);
      }
    }, 20_000);

    it(`${product}: its boards at their real size, inside the housing that holds them`, () => {
      for (const input of designs(product)) {
        const s = buildScene(input);
        expect(s.board.scale).toBe(1);
        const { at, size } = formOf(input).enclosure;
        for (const g of s.boardGroups) {
          const bb = s.built.bounds.get(g);
          if (!bb) continue;
          for (let k = 0; k < 3; k++) {
            expect(bb.min[k], `${g} below its housing on ${"xyz"[k]}`).toBeGreaterThanOrEqual(at[k] - 0.5);
            expect(bb.max[k], `${g} beyond its housing on ${"xyz"[k]}`).toBeLessThanOrEqual(at[k] + size[k] + 0.5);
          }
        }
      }
      // Every design of the product built whole: seconds each, more with the suite's workers beside it.
    }, 20_000);
  }
});

describe("each product its own board, built from the design", () => {
  it("no two products are built on the same board: outline, size, boards and how they face", () => {
    const signature = (product: string) => {
      const f = formOf(designs(product)[0]);
      return JSON.stringify([f.facing, f.panels.map((p) => [p.outline, p.at[2]])]);
    };
    const all = [...DRIVES, ...UNITS].map(signature);
    expect(new Set(all).size).toBe(all.length);
  });

  it("changing a stage changes the board: a front end is drawn only when the path has one", () => {
    for (const product of DRIVES) {
      const [plain, mains] = designs(product).filter((d) => d.board.pkg === "smd" && d.board.caps === 2);
      expect(buildScene(plain).built.bounds.has("front_end"), product).toBe(false);
      expect(buildScene(mains).built.bounds.has("front_end"), product).toBe(true);
    }
  });

  it("more capacitors draw more of the link", () => {
    for (const product of [...DRIVES, ...UNITS]) {
      const [few, many] = designs(product)
        .filter((d) => d.board.pkg === "smd")
        .slice(0, 2);
      const count = (s: ReturnType<typeof buildScene>) =>
        [...s.built.lines.values()].filter((l) => l.group === "link").reduce((n, l) => n + l.xyz.length, 0);
      expect(count(buildScene(many)), product).toBeGreaterThan(count(buildScene(few)));
    }
  });
});
