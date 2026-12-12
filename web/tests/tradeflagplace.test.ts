// @vitest-environment happy-dom
// A point's flag stands where it hides nothing it should not: no other point and no other name, as
// the house places every note (bodenotes.ts cost); the washer's six front ends (the
// totem-pole's flag covered "Rectifier and capacitor").
import { describe, expect, it } from "vitest";
import { tradeoff } from "../src/views/tradeoff";
import type { TradePoint } from "../src/views/tradeoff";
import { showFlags } from "../src/views/tradeflag";

const washer: TradePoint[] = [
  { id: "rect", name: "rectifier and capacitor", loss: 2.8, volume: 0, taken: false },
  { id: "boost", name: "boost PFC", loss: 12, volume: 74e-6, taken: true, proposed: true },
  { id: "inter", name: "interleaved boost PFC", loss: 15, volume: 112e-6, taken: false },
  { id: "totem", name: "totem-pole PFC", loss: 10, volume: 74e-6, taken: false },
  { id: "f10", name: "at 10 kHz", loss: 13, volume: 127e-6, taken: false },
  { id: "f40", name: "at 40 kHz", loss: 13, volume: 43e-6, taken: false },
];
const nums = (s: string | null) => (s ?? "").split(" ").map(Number);

describe("a point's flag", () => {
  it("covers no other point on the washer's six ways, and a name only where nothing is clear", () => {
    document.body.innerHTML = tradeoff(washer, "x", () => "");
    const points = [...document.querySelectorAll(".trade-point")];
    for (const g of points) {
      showFlags(g);
      const flag = document.querySelector(".trade-cursor")!;
      const [fx, fy] = /translate\(([\d.-]+) ([\d.-]+)\)/.exec(flag.getAttribute("transform")!)!.slice(1).map(Number);
      const w = Number(flag.querySelector("rect")!.getAttribute("width"));
      const h = Number(flag.querySelector("rect")!.getAttribute("height"));
      for (const o of points) {
        if (o === g) continue;
        const [nx, ny, nw, nh] = nums(o.getAttribute("data-name"));
        const [px, py] = nums(o.getAttribute("data-at"));
        const name = fx < nx + nw && nx < fx + w && fy < ny + nh && ny < fy + h;
        const dot = px + 6 > fx && px - 6 < fx + w && py + 6 > fy && py - 6 < fy + h;
        const where = `${g.getAttribute("data-at")} over ${o.getAttribute("data-name")}`;
        expect(dot, where).toBe(false);
        // A name is covered only where the plot has no clear place (the rectifier's tall flag in its
        // crowded corner), and then it is dimmed; the totem-pole's flag covers none.
        if (name) expect(o.classList.contains("is-under"), where).toBe(true);
        if (g.getAttribute("aria-label")?.includes("Totem-pole")) expect(name, where).toBe(false);
      }
    }
  });
});
