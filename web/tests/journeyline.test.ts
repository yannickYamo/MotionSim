import { describe, expect, it, vi } from "vitest";

const answer = vi.hoisted(() => ({ now: null as null | Record<string, unknown> }));
vi.mock("../src/views/design", () => ({ boardAnswer: () => answer.now }));

import { journeyLine } from "../src/views/journeyline";
import { DESIGN } from "../src/steps";
import { app } from "../src/store";
import { initial } from "../src/state";
import type { Setup } from "../src/api";
import { readFileSync } from "node:fs";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

describe("the tiles under the drawing on the design", () => {
  it("hold their room before the design is worked out, then say its figures in the same places", () => {
    app.state = { ...initial(setup), step: DESIGN };
    const held = journeyLine();
    expect(held.match(/journey-tile/g)).toHaveLength(5);
    expect(held).toContain("Source to shaft");
    expect(held).toContain("…");
    answer.now = { efficiency: 0.9, losses: { inverter: 5, motor: 12, link: 1 } };
    const said = journeyLine();
    expect(said.match(/journey-tile/g)).toHaveLength(4);
    // One loss, one name: the DC link's is its own tile, as the door's sentence names it.
    expect(said).toContain("<dt>Lost in the DC link</dt>");
    expect(said).not.toContain("Lost in the supply");
    expect(said).toContain("90.0 %");
    expect(said).not.toContain("…");
  });
});

describe("a figure an edit moved", () => {
  it("flashes once with its change in its own unit, a share in points, and not on its first figure", async () => {
    const { deltaOf, forgetTiles } = await import("../src/views/journeyline");
    expect(deltaOf("75.9 W", "78.0 W")).toBe("+2.1 W");
    expect(deltaOf("93.4 %", "93.1 %")).toBe("−0.3 pt");
    expect(deltaOf("75.9 W", "75.9 W")).toBe("");
    expect(deltaOf("…", "75.9 W")).toBe("");
    vi.useFakeTimers();
    forgetTiles();
    app.state = { ...initial(setup), step: DESIGN };
    answer.now = { efficiency: 0.9, losses: { inverter: 5, motor: 12, link: 1 } };
    expect(journeyLine()).not.toContain("is-moved");
    // Worked out again: held, then the new figures; the moved ones are lit with their change.
    answer.now = null;
    journeyLine();
    answer.now = { efficiency: 0.9, losses: { inverter: 5, motor: 14.1, link: 1 } };
    const moved = journeyLine();
    expect(moved.match(/is-moved/g)).toHaveLength(1);
    expect(moved).toContain('<span class="tile-delta num">+2.1 W</span>');
    vi.advanceTimersByTime(300);
    expect(journeyLine()).toContain("--flashed: 300ms"); // drawn again mid-flash, it carries on
    vi.advanceTimersByTime(300);
    expect(journeyLine()).not.toContain("is-moved");
    vi.useRealTimers();
  });
});
