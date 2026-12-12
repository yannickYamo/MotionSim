// @vitest-environment happy-dom
// Every figure the design's doors show is written as an engineer writes it (D403): no power of ten
// with an e (1.67e+03 Ω is 1.67 kΩ), no 0.0126 A (12.6 mA), and every comparison chart names both
// its axes with their units and puts a unit on every tick.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { LinkBlock, PathAnswer, PathPiece, Setup } from "../src/api";
import { initial } from "../src/state";
import { app } from "../src/store";
import { inverterChart, linkParts } from "../src/views/path";
import { supplyRails } from "../src/views/supplyrails";
import { tidyUnits } from "../src/views/html";

/** As the engine writes them with Python's .3g: the washer's precharge and a sensing step. */
const blocks: LinkBlock[] = [
  {
    id: "precharge",
    name: "Precharge",
    said: "1.67e+03 Ω charges 600 µF to 95 % in 300 ms; 0.0126 A at first and 0.894 J lost in the resistor",
    level: "ok",
    figures: { ohm: 1668, t95: 0.3 },
    checks: [],
    assumed: [],
  },
  {
    id: "sensing",
    name: "Current sensing",
    said: "±0.577 A full scale; one step of a 12-bit converter is 0.000282 A",
    level: "ok",
    figures: {},
    checks: [],
    assumed: [],
  },
];
const kinds = [
  { id: "polymer", name: "aluminium hybrid polymer", loss: 3.9, volume: 6.4e-6, said: "", taken: true, proposed: true },
  { id: "electrolytic", name: "aluminium electrolytic", loss: 2.2, volume: 25e-6, said: "", taken: false },
];
const buck: PathPiece = {
  id: "gate_rail",
  name: "Buck to 10 V",
  kind: "buck",
  v_out: 10,
  i_out: 0.192,
  said: "44.8 to 54.6 V in, 10 V at 0.192 A, 0.26 W lost at the worst",
  why: "proposed: the common way, and no other scores better here",
  level: "ok",
  checks: [{ level: "ok", topic: "ripple", message: "4 mV of ripple on 10 V, against 1 % of it" }],
  beside: [
    { id: "buck", name: "synchronous buck", loss: 0.26, volume: 64e-9, said: "", taken: true, proposed: true },
    { id: "three", name: "three-level buck", loss: 0.29, volume: 257e-9, said: "", taken: false },
  ],
};
const answer: PathAnswer = {
  stages: [
    { id: "source", name: "Source", kind: "battery" },
    {
      id: "link",
      name: "DC link",
      level: "ok",
      capacitance: 600e-6,
      said: "a precharge of 1.67e+03 Ω limits the inrush",
      blocks,
      bank: { said: "4 × 150 µF 80 V aluminium hybrid polymer: 600 µF", level: "ok", checks: [], beside: kinds },
    },
    {
      id: "inverter",
      name: "Inverter",
      at: [10e3, 20e3, 40e3].map((f_sw, k) => ({
        name: `${f_sw}`,
        f_sw,
        loss: 20 + k,
        volume: 20e-6 * (3 - k),
        taken: k === 1,
        parts: 6,
      })),
    },
  ],
  drawn: { i_rms: 1, i_peak: 2, from: "" },
  link_usual: { precharge: true, contactor: false, fuse: false, sensing: true },
  assumed: [],
  level: "ok",
};

/** The words a person sees: text outside the SVG titles and the closed folds' hidden boxes alike. */
function shown(html: string): HTMLElement {
  const el = document.createElement("div");
  el.innerHTML = html;
  el.querySelectorAll("title").forEach((t) => t.remove());
  return el;
}

beforeEach(() => {
  app.setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
  app.state = initial(app.setup);
});

describe("the figures in the design's doors", () => {
  it("are never written with an e, and a small current is in milliamps", () => {
    const html = linkParts(answer) + supplyRails({ rails: [buck], said: "a buck", drawn: 1, loss: 0.3 });
    const text = shown(html).textContent;
    expect(text).not.toMatch(/\d(\.\d+)?e[+-]?\d/i);
    expect(text).toContain("1.67 kΩ");
    expect(text).toContain("12.6 mA");
    expect(text).toContain("282 µA");
    expect(text).not.toMatch(/\b0\.0\d* (A|W|J)\b/);
  });

  it("are tidied as the engine's .3g writes them", () => {
    expect(tidyUnits("1.67e+03 Ω")).toBe("1.67 kΩ");
    expect(tidyUnits("0.0126 A")).toBe("12.6 mA");
    expect(tidyUnits("a 1.2e-05 F part")).toBe("a 12 µF part");
    expect(tidyUnits("1,670 Ω")).toBe("1.67 kΩ");
    expect(tidyUnits("3.3 V at 1.5 A")).toBe("3.3 V at 1.5 A");
  });

  it("chart, on every door that has one, both axes named with their unit and every tick with its unit", () => {
    const charts = [linkParts(answer), inverterChart(answer), supplyRails({ rails: [buck] })]
      .map((h) => shown(h))
      .flatMap((el) => [...el.querySelectorAll("svg.tradeoff")]);
    expect(charts.length).toBeGreaterThanOrEqual(2);
    for (const svg of charts) {
      // Drawn as every graph is: the axes named with their unit, the ticks bare figures.
      const titles = [...svg.querySelectorAll(".axis")].map((t) => t.textContent);
      expect(titles).toHaveLength(2);
      expect(titles.every((t) => /, (W|mm³|cm³|kHz)$/.test(t))).toBe(true);
      const ticks = [...svg.querySelectorAll(".tick")].map((t) => t.textContent);
      expect(ticks.length).toBeGreaterThanOrEqual(4);
      expect(ticks.every((t) => /^[\d.]+$/.test(t))).toBe(true);
      // The proposed way is named once.
      expect(svg.textContent.match(/\(proposed\)/g)?.length ?? 0).toBeLessThanOrEqual(1);
      // A line over it says what the choice comes to.
      expect(svg.previousElementSibling?.matches(".trade-meaning")).toBe(true);
    }
  });

  it("say what a box left empty stands for, once: proposed, never 'Empty: …, assumed'", () => {
    const text = shown(linkParts(answer)).textContent;
    expect(text).not.toMatch(/Empty: .*assumed/);
    expect(text).toContain("Proposed: 600 µF. Enter yours to hold it.");
  });
});
