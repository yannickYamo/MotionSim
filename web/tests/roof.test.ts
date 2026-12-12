// The house's roof sits on its walls: seen from the side, each roof plane passes through the top
// edge of its long wall, the eaves overhang on the same slope, and the gables stand on the end walls.
import { describe, expect, it } from "vitest";
import { roofOf, shedRoofOf } from "../src/model/products-energy";

const [W, D, WALL, RIDGE] = [9000, 7000, 3000, 5000];

describe("the house's roof", () => {
  const r = roofOf(W, D);
  /** The height of the roof's slope from an eave corner to the ridge, at depth y. */
  const along = (e: number[], y: number) => e[2] + ((RIDGE - e[2]) * (y - e[1])) / (D / 2 - e[1]);

  it("meets each long wall's top edge in its plane", () => {
    expect(along(r[0], 0)).toBeCloseTo(WALL, 6);
    expect(along(r[4], D)).toBeCloseTo(WALL, 6);
  });
  it("has its ridge over the middle at its height, and its gables flush on the end walls", () => {
    expect(r[2]).toEqual([W, D / 2, RIDGE]);
    expect(r[5]).toEqual([0, D / 2, RIDGE]);
    for (const p of r) expect([0, W]).toContain(p[0]);
  });
  it("overhangs only the long walls, below their top", () => {
    for (const p of [r[0], r[1], r[3], r[4]]) {
      expect(Math.min(Math.abs(p[1]), Math.abs(p[1] - D))).toBe(300);
      expect(p[2]).toBeLessThan(WALL);
    }
  });
});

describe("the solar inverter's single-pitch roof", () => {
  const r = shedRoofOf(8000, 6500);
  /** The roof's height at depth y, on the plane through its back and front edges. */
  const at = (y: number) => r[0][2] + ((r[3][2] - r[0][2]) * (y - r[0][1])) / (r[3][1] - r[0][1]);

  it("meets the high back wall's top and the low front wall's top in one plane", () => {
    expect(at(0)).toBeCloseTo(4600, 6);
    expect(at(6500)).toBeCloseTo(3000, 6);
  });
  it("overhangs back and front by 300, flush on the side walls", () => {
    expect(r.map((p) => p[1])).toEqual([-300, -300, 6800, 6800]);
    for (const p of r) expect([0, 8000]).toContain(p[0]);
  });
});
