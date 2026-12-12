// The control supplies under the power path: every rail with what it is built with, and the
// path's efficiency with its losses, the largest first.
import { describe, expect, it } from "vitest";
import type { PathAnswer } from "../src/api";
import { freshRailValues, suppliesInDesign } from "../src/link";
import { movedLine, pathEfficiency, supplies, suppliesFold } from "../src/views/supplies";

const rail = (id: string, name: string, more: object = {}) => ({
  id,
  name,
  kind: "buck",
  v_out: 12,
  said: "36 to 54.6 V in, 12 V at 192 mA, 0.23 W lost at the worst",
  level: "ok" as const,
  checks: [],
  loss: 0.23,
  efficiency: 0.894,
  feeds: ["gate drivers", "5 V rail"],
  parts: [{ id: "inductor", name: "Inductor", said: "330 µH, moulded 8 × 8 × 4", loss: 0.07, volume: 2.6e-7 }],
  ...more,
});

const answer = (more: Partial<PathAnswer> = {}): PathAnswer => ({
  stages: [
    {
      id: "aux",
      name: "Control supplies",
      said: "a bus under 60 V feeds a buck to the gate-drive rail",
      loss: 0.6,
      level: "ok",
      rails: [rail("gate_rail", "Buck to 12 V"), rail("bootstrap", "Bootstrap", { kind: "bootstrap", parts: [] })],
    },
  ],
  drawn: { i_rms: 1, i_peak: 2, from: "" },
  link_usual: { precharge: false, contactor: false, fuse: false, sensing: false },
  assumed: [],
  level: "ok",
  losses: { link: 3.45, supplies: 0.6, inverter: 22.99, motor: 75.93 },
  efficiency: 0.9353,
  ...more,
});

describe("a rail's way chosen on the path", () => {
  it("goes to the engine by the rail's name, and nothing where none is chosen", () => {
    expect(suppliesInDesign({})).toEqual({});
    expect(suppliesInDesign({ gate_rail: "buck", rail_5: "" })).toEqual({ supplies: { gate_rail: { way: "buck" } } });
  });
});

describe("the control supplies under the path", () => {
  it("fold every rail with what it gives, what it is built with and what it feeds", () => {
    const html = supplies(answer());
    expect(html).toContain('data-fold="path-supplies"');
    expect(html).toContain("0.60 W lost in 2 rails");
    expect(html).toContain('data-rail="gate_rail"');
    expect(html).toContain("Inductor: 330 µH, moulded 8 × 8 × 4.");
    expect(html).toContain("Feeds gate drivers, 5 V rail.");
    expect(html).toContain("89 %");
    // A bootstrap gives no power of its own to be efficient with.
    expect(html.split('data-rail="bootstrap"')[1]).not.toContain(" %<");
    expect(html).not.toMatch(/<details[^>]* open/);
  });

  it("say what they draw, the order they come up in and the other ways a rail is made", () => {
    const a = answer();
    const aux = a.stages[0];
    aux.drawn = 2.15;
    aux.sequence = ["Buck to 12 V starts once the bus passes 12.6 V", "5 V follows"];
    aux.rails![0].beside = [
      { id: "buck", name: "synchronous buck", loss: 0.23, volume: 2.6e-7, said: "0.23 W lost", taken: true },
      { id: "three_level", name: "three-level buck", loss: 0.26, volume: 6e-8, said: "0.26 W lost", taken: false },
    ];
    const html = supplies(a);
    expect(html).toContain("2.1 W drawn, 0.60 W lost in 2 rails");
    expect(html).toContain("Coming up: Buck to 12 V starts once the bus passes 12.6 V; 5 V follows.");
    expect(html).toContain("As a three-level buck: 0.26 W lost.");
    aux.rails![0].why = "proposed over the common synchronous buck: about the same loss";
    expect(supplies(a)).toContain("Proposed over the common synchronous buck: about the same loss.");
    // On the path station the ways are a choice, the proposed one marked and first.
    expect(html).toMatch(/<input type="radio"[^>]*data-rail-of="gate_rail" data-rail-way="buck"[^>]* checked/);
    expect(html).not.toContain("Made as a synchronous buck.");
    aux.rails![0].beside[1].proposed = true;
    const picked = supplies(a);
    expect(picked.indexOf('data-rail-way="three_level"')).toBeLessThan(picked.indexOf('data-rail-way="buck"'));
    expect(picked).toContain('data-rail-way="three_level" data-rail-proposed="1"');
    expect(picked).toContain('Three-level buck <span class="quiet">(proposed)</span>');
    // Under the unit's stages they are said, not chosen.
    expect(suppliesFold(aux, "unit-supplies")).toContain("Made as a synchronous buck.");
    // A rail with one way says nothing of ways.
    expect(html.split('data-rail="bootstrap"')[1]).not.toContain("Made as");
  });

  it("are not shown where the path has none", () => {
    expect(supplies(answer({ stages: [] }))).toBe("");
  });

  it("say the path's efficiency once, with its losses from the largest down", () => {
    const html = pathEfficiency(answer());
    expect(html).toContain("93.5 %");
    expect(html).toContain("Lost: motor 76 W, power switch 23 W, DC link 3.5 W, supply 0.60 W.");
    expect(pathEfficiency(answer({ efficiency: null }))).toBe("");
  });
});

describe("what a choice moved", () => {
  const before = { losses: { supplies: 0.64, inverter: 23, motor: 76 }, efficiency: 0.93413 } as unknown as PathAnswer;
  const after = { losses: { supplies: 0.61, inverter: 23, motor: 76 }, efficiency: 0.93416 } as unknown as PathAnswer;

  it("says each loss that changed against what it was, and the path's efficiency, with the undo", () => {
    const line = movedLine("Buck to 10 V as synchronous buck", before, after);
    expect(line).toContain(
      "Buck to 10 V as synchronous buck: supply 0.61 W (was 0.64 W); source to shaft 93.42 % (was 93.41 %).",
    );
    expect(line).toContain('data-moved-undo="1"');
    expect(line).not.toContain("inverter");
  });

  it("holds its place while the new answer is worked out, and says so where nothing moved", () => {
    expect(movedLine("x", before, before)).toContain("working out what moved.");
    expect(movedLine("x", before, { ...before })).toContain("no loss moved.");
  });
});

describe("a buck rail's entered values", () => {
  it("go to the engine in henries and farads beside the way, and nothing where the boxes are empty", () => {
    const rails = freshRailValues();
    expect(suppliesInDesign({}, rails)).toEqual({});
    rails.gate_rail.henry_uh = "220";
    rails.rail_5.farad_uf = "4.7";
    const asked = suppliesInDesign({ gate_rail: "buck" }, rails).supplies!;
    expect(asked.gate_rail.way).toBe("buck");
    expect(asked.gate_rail.henry).toBeCloseTo(220e-6, 12);
    expect(asked.gate_rail.farad).toBeUndefined();
    expect(asked.rail_5.farad).toBeCloseTo(4.7e-6, 12);
    expect(asked.rail_coil).toBeUndefined();
  });
});
