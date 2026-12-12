// The door's one motion: its links and the lit block's glow over 240 ms on one strong
// ease-out with no overshoot; another door mid-motion retargets each line from where it stands,
// never a snap or a replay; under reduced motion, an instant change.
import { describe, expect, it } from "vitest";
import { LINK_MS, Toward, easeUi } from "../src/model/linkdraw3";

describe("the door's one motion", () => {
  it("is 200-300 ms on cubic-bezier(0.23, 1, 0.32, 1): rising, never past its end", () => {
    expect(LINK_MS).toBeGreaterThanOrEqual(200);
    expect(LINK_MS).toBeLessThanOrEqual(300);
    let was = 0;
    for (let t = 0; t <= 1.0001; t += 0.01) {
      const e = easeUi(t);
      expect(e).toBeGreaterThanOrEqual(was - 1e-9);
      expect(e).toBeLessThanOrEqual(1);
      was = e;
    }
    expect(easeUi(0)).toBe(0);
    expect(easeUi(1)).toBe(1);
    // A strong ease-out: most of the way in the first third.
    expect(easeUi(1 / 3)).toBeGreaterThan(0.8);
  });

  it("retargets from where it stands when another door opens mid-motion", () => {
    const k = new Toward();
    k.aim(1, 0, false);
    k.step(LINK_MS / 4);
    const mid = k.k;
    expect(mid).toBeGreaterThan(0);
    expect(mid).toBeLessThan(1);
    // Closed mid-way: it goes back from `mid`, never jumping to 1 or to 0 first.
    k.aim(0, LINK_MS / 4, false);
    k.step(LINK_MS / 4 + 1);
    expect(k.k).toBeLessThanOrEqual(mid);
    expect(k.k).toBeGreaterThan(mid * 0.9);
    k.step(LINK_MS / 4 + LINK_MS);
    expect(k.k).toBe(0);
  });

  it("does not replay a line already drawn when the same door is set again", () => {
    const k = new Toward();
    k.aim(1, 0, true);
    k.aim(1, 100, false);
    expect(k.step(110)).toBe(false);
    expect(k.k).toBe(1);
  });

  it("changes at once under reduced motion", () => {
    const k = new Toward();
    k.aim(1, 0, true);
    expect(k.k).toBe(1);
    expect(k.step(0)).toBe(false);
  });
});
