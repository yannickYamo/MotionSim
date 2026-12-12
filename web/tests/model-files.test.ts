// The products modelled in a modelling tool (tools/model3d): each model's file holds the parts the
// product names, each part with its meshes, and the points the product places its board and its
// cables at; the file stays small enough to fetch with the drawing.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { PLAIN_DRIVE } from "../src/model/assets/plain-drive";
import { VACUUM_CLEANER } from "../src/model/assets/vacuum-cleaner";
import { WASHING_MACHINE } from "../src/model/assets/washing-machine";

interface Node {
  name: string;
  children?: number[];
  mesh?: number;
  translation?: [number, number, number];
}

/** A model's nodes, read from its file's first chunk (glTF binary: a header, then its JSON). */
function nodesOf(id: string): { nodes: Node[]; bytes: number } {
  const file = readFileSync(new URL(`../src/model/assets/${id}.glb`, import.meta.url));
  expect(file.toString("latin1", 0, 4)).toBe("glTF");
  const json = JSON.parse(file.toString("utf8", 20, 20 + file.readUInt32LE(12))) as { nodes: Node[] };
  return { nodes: json.nodes, bytes: file.length };
}

/** The root's parts by name: each with whether a mesh hangs under it, and where it stands. */
function partsOf(nodes: Node[]): Map<string, { meshed: boolean; at: number[] }> {
  const kids = new Set(nodes.flatMap((n) => n.children ?? []));
  const root = nodes.find((n, i) => !kids.has(i) && n.children?.length);
  const meshed = (n: Node): boolean => n.mesh !== undefined || (n.children ?? []).some((c) => meshed(nodes[c]));
  // The file is y up; the model's frame is z up, y from its back to its front.
  const at = (n: Node): number[] => {
    const [x, y, z] = n.translation ?? [0, 0, 0];
    return [x, -z, y].map((v) => Math.round(v * 1000) / 1000);
  };
  return new Map((root?.children ?? []).map((c) => [nodes[c].name, { meshed: meshed(nodes[c]), at: at(nodes[c]) }]));
}

const drive = (product: string): SceneInput => ({
  product,
  motor: { kind: "pmsm", magnets: "surface", poles: 48, outrunner: false },
  board: {
    stages: [{ id: "source" }, { id: "link" }, { id: "inverter", switches: 6 }],
    caps: 2,
    pkg: "module",
    positions: 6,
    sink: true,
    aux: true,
    out: { ways: 3, words: "U V W" },
    inputGroup: "source_in",
  },
  doors: ["source", "link", "inverter", "aux", "control", "motor"],
});

/** Each modelled product: the application it is drawn for, its named points, and the parts a
 *  person must find in it. */
const MODELS = [
  {
    product: "wash-machine",
    points: WASHING_MACHINE,
    parts: ["cabinet", "door", "tub", "drum", "counterweight", "motor", "suspension", "drive_tray", "fascia"],
  },
  {
    product: "vacuum-cleaner",
    points: VACUUM_CLEANER,
    parts: ["housing", "handle", "battery", "bin", "cyclone", "filter", "motor", "impeller", "wand", "floor_head"],
  },
  {
    // An application with no product of its own.
    product: "",
    points: PLAIN_DRIVE,
    parts: ["heatsink", "fans", "fan_guards", "cover", "terminals", "glands", "motor", "motor_core", "cables"],
  },
];

describe("the products modelled in a modelling tool", () => {
  for (const m of MODELS) {
    const name = m.product || "no product of its own";
    const scene = buildScene(drive(m.product));
    const spec = scene.modelled!;
    const { nodes, bytes } = nodesOf(spec.id);
    const parts = partsOf(nodes);

    it(`${name}: every part the product names is in its file, with a mesh under it`, () => {
      for (const part of [...Object.keys(spec.groups), ...m.parts]) {
        expect(parts.get(part)?.meshed, part).toBe(true);
      }
    });

    it(`${name}: its motor is drawn as the motor's group, so the Motor door lights it`, () => {
      const group = (part: string): string => spec.groups[part] ?? part;
      expect([...parts.keys()].map(group)).toContain("motor");
      expect(scene.doorGroups.motor).toContain("motor");
    });

    it(`${name}: the points the page reads are the file's own`, () => {
      for (const [point, at] of Object.entries(m.points)) expect(parts.get(point)?.at, point).toEqual(at);
    });

    it(`${name}: the board sits at the model's anchor and the cables end on its terminals`, () => {
      const ends = Object.values(m.points).map((p) => p.join());
      for (const c of scene.cables) expect(ends, c.door).toContain(c.z.join());
      // The anchor is the board's corner, or its centre where the board is a disc.
      const off = Math.hypot(...scene.board.origin.map((v, k) => v - m.points.board_anchor[k]));
      expect(off).toBeLessThanOrEqual(Math.hypot(...scene.board.size) / 2 + 1);
    });

    it(`${name}: what was drawn by hand is counted, to be taken out where the model is drawn`, () => {
      expect(spec.hand.solids).toBeGreaterThan(0);
      expect(spec.hand.groups).toContain("shell");
      // The motor drawn by hand is the product's own, so it leaves with it.
      expect(spec.hand.groups).toContain("motor");
    });

    it(`${name}: the file is under 400 kB`, () => {
      expect(bytes).toBeLessThan(400_000);
    });
  }
});
