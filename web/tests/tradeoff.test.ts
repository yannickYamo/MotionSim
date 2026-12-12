// The ways a stage can be made, drawn as what each loses against its room.
import { describe, expect, it } from "vitest";
import { linkRequest, freshLink } from "../src/link";
import { tradeoff } from "../src/views/tradeoff";
import type { TradePoint } from "../src/views/tradeoff";
import { eng } from "../src/format";
import { tidyUnits } from "../src/views/html";
import { FULL } from "../src/charts/frame";
import { noteWidth } from "../src/control/bodenotes";

const nb = (t: string) => t.replace(/\u00a0/g, " ");

const ways = [
  { id: "three_level", name: "three-level buck", loss: 0.26, volume: 64e-9, taken: true, proposed: true },
  { id: "buck", name: "synchronous buck", loss: 0.23, volume: 257e-9, taken: false },
];
const press = (p: { id: string }) => `data-rail-way="${p.id}"`;

/** Each point's dot and its name's box, as drawn: a name's width at the plot notes' 7 units a letter. */
const drawn = (svg: string) =>
  [...svg.matchAll(/<g class="trade-point[^"]*"[^>]*>([\s\S]*?)<\/g>/g)].map((m) => {
    const g = m[1];
    const [, cx, cy] = /<circle class="trade-dot" cx="([\d.]+)" cy="([\d.]+)" r="5"\/>/.exec(g)!;
    const [, x, y, words] = /<text class="mark-label" x="([\d.-]+)" y="([\d.-]+)">([^<]+)<\/text>/.exec(g)!;
    const w = noteWidth(words.replace(/&#39;/g, "'"));
    return { dot: [Number(cx), Number(cy)], box: { x0: +x - 4, x1: +x - 4 + w, y0: +y - 12, y1: +y + 4 }, words };
  });
const flagOf = (svg: string, way: string): string[] => {
  const m = new RegExp(`data-rail-way="${way}"[^>]*data-flag="([^"]+)"`).exec(svg)!;
  return JSON.parse(m[1].replace(/&quot;/g, '"').replace(/&#39;/g, "'")) as string[];
};
const { box: PLOT } = FULL;

describe("the trade-off chart", () => {
  it("draws a point a way in the house frame, the taken one filled, the proposed one said, each pressed", () => {
    const svg = tradeoff(ways, "Buck to 12 V", press);
    expect(svg).toContain('<svg class="chart tradeoff" viewBox="0 0 540 272" role="group"');
    expect(svg).toContain('aria-label="Buck to 12 V: what each way loses against the room its passives take"');
    expect(svg.match(/class="trade-point/g)).toHaveLength(2);
    // The way not taken is a button drawn in the chart; the one taken is reached by the keyboard
    // too, said to be in use; the proposed one is ringed. Each says its figures.
    expect(svg).toMatch(/data-rail-way="buck" role="button" aria-label="Take Synchronous buck: 230.mW lost, 257.mm³/);
    const taken = '<g class="trade-point is-taken is-proposed" data-rail-way="three_level" role="img"';
    expect(svg).toContain(`${taken} aria-label="In use: Three-level buck`);
    // One tab stop a chart, on the way in use; the arrows walk the rest (roving tabindex).
    expect(svg.match(/tabindex="0"/g)).toHaveLength(1);
    expect(svg.match(/tabindex="-1"/g)).toHaveLength(1);
    expect(svg.match(/class="trade-proposed"/g)).toHaveLength(1);
    expect(svg).toContain("Three-level buck (proposed)</text>");
    // Each name is tied to its point by the plots' leader; one flag of the house's, hidden till asked.
    expect(svg.match(/class="plot-leader"/g)).toHaveLength(2);
    expect(svg.match(/class="trade-cursor plot-flag" visibility="hidden" aria-hidden="true"/g)).toHaveLength(1);
    // Its lines: the way's name, its loss and room, then how it stands against the proposed way.
    expect(flagOf(svg, "buck").map(nb)).toEqual([
      "Synchronous buck",
      "230 mW lost, 257 mm³",
      "vs proposed: 30 mW less loss, 4× larger",
    ]);
    expect(flagOf(svg, "three_level").map(nb)).toEqual(["Three-level buck", "260 mW lost, 64 mm³", "proposed"]);
    // A hit ring 28 units across round each dot: a whole target.
    expect(svg.match(/class="trade-hit" cx="[\d.]+" cy="[\d.]+" r="14"/g)).toHaveLength(2);
  });

  it("puts less loss lower and less room further left, on the house's grid from nought", () => {
    const svg = tradeoff(ways, "x", press);
    const at = drawn(svg).map((d) => d.dot);
    expect(at[0][0]).toBeLessThan(at[1][0]); // 64 mm³ left of 257 mm³
    expect(at[0][1]).toBeLessThan(at[1][1]); // 0.26 W above 0.23 W
    // Both axes named with their unit, as every graph names them; the ticks bare figures on the grid.
    expect(svg).toContain(">Room of passives, mm³</text>");
    expect(svg).toContain(">Loss, W</text>");
    expect(svg).toContain('class="grid"');
    const ticks = [...svg.matchAll(/class="tick"[^>]*>([^<]+)</g)].map((m) => m[1]);
    expect(ticks.length).toBeGreaterThanOrEqual(6);
    expect(ticks).toContain("0");
    // Every point stands inside the plot, clear of its frame.
    for (const [x, y] of at) {
      expect(x).toBeGreaterThan(PLOT.x + 5);
      expect(x).toBeLessThan(PLOT.x + PLOT.w - 5);
      expect(y).toBeGreaterThan(PLOT.y + 5);
      expect(y).toBeLessThan(PLOT.y + PLOT.h - 5);
    }
  });

  it("says a large bank's room in cubic centimetres", () => {
    const banks = [
      { id: "snap_in", name: "snap-in", loss: 12, volume: 0.37e-3, taken: true },
      { id: "film", name: "film", loss: 2, volume: 5.9e-3, taken: false },
    ];
    expect(tradeoff(banks, "x", press)).toContain("Room of passives, cm³");
  });

  it("is not drawn for one way, or where nothing is lost", () => {
    expect(tradeoff(ways.slice(0, 1), "x", press)).toBe("");
    expect(
      tradeoff(
        ways.map((w) => ({ ...w, loss: 0 })),
        "x",
        press,
      ),
    ).toBe("");
  });
});

describe("the link's kind of capacitor", () => {
  it("is asked for by name where the user chose one, and left to the proposal otherwise", () => {
    expect(linkRequest(freshLink())).toEqual({});
    expect(linkRequest({ ...freshLink(), kind: "film" })).toEqual({ kind: "film" });
  });
});

describe("what the ways are weighed on", () => {
  it("is said under the chart: lower and further left is better, cost not scored; the parts in each flag", () => {
    const counted = [
      { ...ways[0], parts: 7 },
      { ...ways[1], parts: 4 },
    ];
    const html = tradeoff(counted, "x", press);
    expect(html).toContain("Lower and further left is better. Cost is not scored.");
    expect(nb(flagOf(html, "buck")[1])).toBe("230 mW lost, 257 mm³, 4 parts");
  });
});

const near = (svg: string) => drawn(svg).map((d) => d.dot);

describe("the inverter's frequencies, close together", () => {
  // As the washing machine's: the room does not move with the frequency, the loss a little.
  const at = [
    { id: "8", name: "8 kHz", loss: 21.9, volume: 33e-6, taken: false },
    { id: "16", name: "16 kHz", loss: 23.9, volume: 33e-6, taken: true, proposed: true },
    { id: "32", name: "32 kHz", loss: 28.1, volume: 33e-6, taken: false },
  ];
  const khz = (p: { id: string }) => `data-rail-way="${p.id}"`;

  it("never stand on one another, and less loss is still lower", () => {
    const c = near(tradeoff(at, "x", khz));
    for (let i = 0; i < c.length; i++)
      for (let j = i + 1; j < c.length; j++)
        expect(Math.hypot(c[i][0] - c[j][0], c[i][1] - c[j][1])).toBeGreaterThanOrEqual(16);
    expect(c[0][1]).toBeGreaterThan(c[1][1]);
    expect(c[1][1]).toBeGreaterThan(c[2][1]);
  });

  it("are each reached by the keyboard, their figures on their flags", () => {
    const svg = tradeoff(at, "x", khz);
    expect(svg.match(/tabindex="0"/g)).toHaveLength(1);
    expect(svg.match(/tabindex="-1"/g)).toHaveLength(2);
    expect(flagOf(svg, "8").map(nb)).toEqual(["8 kHz", "22 W lost, 33 cm³", "vs proposed: 2.0 W less loss"]);
    expect(svg).not.toContain("<title>");
  });

  it("say in one short line the proposed way and the one other way most worth weighing", () => {
    const svg = nb(tradeoff(at, "x", khz, { passives: "the link's capacitors", why: "where drives usually start" }));
    expect(svg).toContain('<p class="small trade-meaning">16 kHz, proposed. Least loss: 8 kHz, 2.0 W less loss.</p>');
    // Why it is proposed is in the proposed point's flag, not the line.
    expect(nb(flagOf(svg, "16")[2])).toBe("proposed: where drives usually start");
    // The line is read first: it stands over the chart.
    expect(svg.indexOf("trade-meaning")).toBeLessThan(svg.indexOf("<svg"));
    // Another frequency taken: the proposed one is named, and the room said where it moves.
    const moved = at.map((p) => ({ ...p, taken: p.id === "32", volume: p.id === "32" ? 20e-6 : p.volume }));
    expect(nb(tradeoff(moved, "x", () => ""))).toContain(
      "32 kHz in use. 16 kHz is proposed. Least loss: 8 kHz, 6.2 W less loss, 1.6× larger.",
    );
    // Where nothing loses less, the way that takes least room; where none does either, it says so.
    const least = [
      { id: "a", name: "a", loss: 1, volume: 2e-6, taken: true, proposed: true },
      { id: "b", name: "b", loss: 1.2, volume: 1e-6, taken: false },
    ];
    expect(nb(tradeoff(least, "x", () => ""))).toContain("A, proposed. Least room: B, 200 mW more loss, 2× smaller.");
    const none = least.map((p) => ({ ...p, volume: p.id === "b" ? 3e-6 : p.volume }));
    expect(nb(tradeoff(none, "x", () => ""))).toContain("A, proposed. No other way loses less or takes less room.");
  });
});

describe("the chart's names (placed as every graph places its notes)", () => {
  const cases: TradePoint[][] = [
    [
      { id: "polymer", name: "aluminium hybrid polymer", loss: 0.38, volume: 6.4e-6, taken: true, proposed: true },
      { id: "film", name: "polypropylene film", loss: 0.05, volume: 256e-6, taken: false },
    ],
    [
      { id: "polymer", name: "aluminium hybrid polymer", loss: 0.38, volume: 25e-6, taken: true, proposed: true },
      { id: "elco", name: "aluminium electrolytic", loss: 0.2, volume: 60e-6, taken: false },
    ],
    // The washer's front end, six ways (3b row 23).
    [
      { id: "rect", name: "rectifier and capacitor", loss: 2.8, volume: 0, taken: false },
      { id: "boost", name: "boost PFC", loss: 12, volume: 74e-6, taken: true, proposed: true },
      { id: "inter", name: "interleaved boost PFC", loss: 15, volume: 112e-6, taken: false },
      { id: "totem", name: "totem-pole PFC", loss: 10, volume: 74e-6, taken: false },
      { id: "f10", name: "at 10 kHz", loss: 13, volume: 127e-6, taken: false },
      { id: "f40", name: "at 40 kHz", loss: 13, volume: 43e-6, taken: false },
    ],
  ];

  it("never put a name over a point, its own among them, or over another name, and keep each inside the plot", () => {
    for (const points of cases) {
      const d = drawn(tradeoff(points, "x", () => ""));
      expect(d).toHaveLength(points.length);
      for (const { box } of d) {
        expect(box.x0).toBeGreaterThanOrEqual(PLOT.x);
        expect(box.x1).toBeLessThanOrEqual(PLOT.x + PLOT.w);
        expect(box.y0).toBeGreaterThanOrEqual(PLOT.y);
        expect(box.y1).toBeLessThanOrEqual(PLOT.y + PLOT.h);
        for (const { dot } of d) {
          const covers = dot[0] + 5 > box.x0 && dot[0] - 5 < box.x1 && dot[1] + 5 > box.y0 && dot[1] - 5 < box.y1;
          expect(covers, JSON.stringify({ box, dot })).toBe(false);
        }
      }
      for (let i = 0; i < d.length; i++)
        for (let j = i + 1; j < d.length; j++) {
          const [a, b] = [d[i].box, d[j].box];
          expect(a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1, `${d[i].words} on ${d[j].words}`).toBe(
            false,
          );
        }
    }
  });

  it("set each name nearer its own point than any other (the interleaved PFC by its own dot)", () => {
    for (const points of cases) {
      const d = drawn(tradeoff(points, "x", () => ""));
      // By the name's middle: a name centred over another point reads as that point's.
      const apart = (p: number[], b: { x0: number; x1: number; y0: number; y1: number }) =>
        Math.hypot(p[0] - (b.x0 + b.x1) / 2, p[1] - (b.y0 + b.y1) / 2);
      for (const n of d)
        for (const o of d)
          if (o !== n) expect(apart(n.dot, n.box), `${n.words} by ${o.words}`).toBeLessThan(apart(o.dot, n.box));
    }
  });

  it("say a way that takes no room as such, never Infinity×", () => {
    const svg = nb(tradeoff(cases[2], "x", () => ""));
    expect(svg).not.toMatch(/Infinity|NaN/);
    expect(svg).toContain("Least loss: Rectifier and capacitor, 9.2 W less loss and no passives to place.");
  });

  it("draw loss against the switching frequency where the room is alike at each", () => {
    const at = [8, 16, 32].map((k, i) => ({
      id: String(k),
      x: k,
      name: `${k} kHz`,
      loss: 22 + 2 * i,
      volume: 33e-6,
      taken: k === 16,
    }));
    const svg = tradeoff(at, "x", () => "", { across: { name: "Switching frequency", unit: "kHz" } });
    expect(svg).toContain(">Switching frequency, kHz</text>");
    const x = near(svg).map((c) => c[0]);
    expect(x[0]).toBeLessThan(x[1]);
    expect(x[1]).toBeLessThan(x[2]);
    expect(svg).toContain("Lower is better.");
  });

  it("choose the prefix for the figure as shown: 999 mW, then 1.0 W", () => {
    expect(eng(0.999, "W")).toBe("999 mW");
    expect(eng(0.9996, "W", 2)).toBe("1.0 W");
    expect(tidyUnits("1000 mW less")).toBe("1.00 W less");
    expect(tidyUnits("999 mW less")).toBe("999 mW less");
    expect(tidyUnits("0.0126 A")).toBe("12.6 mA");
  });
});
