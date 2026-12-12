// The products modelled in a modelling tool (tools/model3d): each one's file holds every part the
// drawing lights and every point the page places something at, stays small, and takes the place of
// everything drawn by hand for the product, its motor included.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { buildScene } from "../src/model/scene";
import type { SceneInput } from "../src/model/scene";
import { CAR } from "../src/model/assets/car";
import { HAMMER_DRILL } from "../src/model/assets/hammer-drill";
import { QUADCOPTER } from "../src/model/assets/quadcopter";
import { ROBOT_JOINT } from "../src/model/assets/robot-joint";

type Points = Record<string, [number, number, number]>;
const MODELLED: [string, string, Points][] = [
  ["robot", "robot-joint", ROBOT_JOINT],
  ["drone", "quadcopter", QUADCOPTER],
  ["hammer", "hammer-drill", HAMMER_DRILL],
  ["car", "car", CAR],
];

const drive = (product: string): SceneInput => ({
  product,
  motor: { kind: "pmsm", magnets: "surface", poles: 14, outrunner: product === "drone" },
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

interface Node {
  name: string;
  children?: number[];
  mesh?: number;
  translation?: number[];
}

/** A model's nodes, read from its file's own description. */
function nodesOf(id: string): { bytes: number; nodes: Node[]; root: Node } {
  const file = readFileSync(new URL(`../src/model/assets/${id}.glb`, import.meta.url));
  const json = JSON.parse(file.subarray(20, 20 + file.readUInt32LE(12)).toString("utf8")) as {
    nodes: Node[];
    scenes: { nodes: number[] }[];
  };
  return { bytes: file.length, nodes: json.nodes, root: json.nodes[json.scenes[0].nodes[0]] };
}

const hasMesh = (nodes: Node[], n: Node): boolean =>
  n.mesh !== undefined || (n.children ?? []).some((c) => hasMesh(nodes, nodes[c]));

describe("the modelled products", () => {
  for (const [product, id, points] of MODELLED) {
    const scene = buildScene(drive(product));
    const { bytes, nodes, root } = nodesOf(id);
    const parts = new Map((root.children ?? []).map((c) => [nodes[c].name, nodes[c]]));

    it(`${product}: every part the drawing names is in the model, with a mesh`, () => {
      expect(scene.modelled?.id).toBe(id);
      for (const part of Object.keys(scene.modelled?.groups ?? {})) {
        expect(parts.has(part), part).toBe(true);
        expect(hasMesh(nodes, parts.get(part)!), part).toBe(true);
      }
      expect(Object.values(scene.modelled?.groups ?? {})).toContain("motor");
      expect(bytes).toBeLessThan(400_000);
    });

    it(`${product}: the points the page places things at are the model's own`, () => {
      for (const [name, [x, y, z]] of Object.entries(points)) {
        // The file's frame is y up; the model's is z up.
        const t = parts.get(name)?.translation ?? [0, 0, 0];
        const near = (v: number): number => Math.round(v * 100) / 100 + 0;
        expect([t[0], -t[2], t[1]].map(near), name).toEqual([x, y, z].map(near));
      }
    });

    it(`${product}: the model takes the place of every line drawn by hand, the motor's too`, () => {
      const hand = scene.modelled?.hand.lines ?? {};
      const motor = [...scene.built.lines.entries()].filter(([, l]) => l.group === "motor");
      expect(motor.length).toBeGreaterThan(0);
      for (const [key, l] of motor) expect(hand[key], key).toBe(l.xyz.length);
    });
  }
});
