// Applications picked one after another in one session: each takes its own motor and design point,
// whatever was held before and however often the application changed. The engine's suggestions for
// the robot joint, the washing machine and the air conditioner (tests/fixtures/suggest-apps.json)
// are captured from it, not written here. The air conditioner's motor has buried magnets (Ld, Lq);
// the washer's and the joint's one inductance L, which the last motor's Ld once stood in for.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { Setup, Suggest } from "../src/api";
import { settle } from "../src/follow";
import { initial } from "../src/state";
import { app, ui } from "../src/store";

const fixture = (name: string) => JSON.parse(readFileSync(new URL(`./fixtures/${name}.json`, import.meta.url), "utf8"));
const setup = fixture("setup") as Setup;
const suits = fixture("suggest-apps") as Record<string, Suggest>;
const ID = { joint: "example-mosfet", washer: "example", ac: "example-sic" } as const;
type Name = keyof typeof ID;

beforeEach(() => {
  app.setup = setup;
  app.state = initial(setup);
  ui.notes.clear();
});

/** The application picked: its motor and point, as the page settles them. */
function pick(name: Name) {
  settle(app.state, setup, suits[ID[name]]);
  const s = app.state;
  return { kind: s.kind, motor: structuredClone(s.motors[s.kind]), conditions: structuredClone(s.conditions) };
}

describe("an application picked after others in one session", () => {
  it("has its own motor and point on every visit: joint, washer, air conditioner, washer, joint", () => {
    const order: Name[] = ["joint", "washer", "ac", "washer", "joint", "ac", "joint", "washer"];
    const first = new Map<Name, ReturnType<typeof pick>>();
    for (const [i, name] of order.entries()) {
      const got = pick(name);
      const own = suits[ID[name]].motors.pmsm.values;
      // The engine's own figures for this application's motor, nothing else of the last one.
      expect(got.kind, `${i} ${name}`).toBe("pmsm");
      expect(got.motor, `${i} ${name}`).toEqual(own);
      if (first.has(name)) expect(got, `${i} ${name} again`).toEqual(first.get(name));
      else first.set(name, got);
    }
  });
});
