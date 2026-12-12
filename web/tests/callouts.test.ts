import { describe, expect, it } from "vitest";
import {
  CARD_GAIN,
  CARD_ROOM,
  cardGain,
  cardLeader,
  crosses,
  linesOf,
  placeCallouts,
  placeCard,
  stageColumns,
} from "../src/model/callouts";
import type { Anchor, Rect } from "../src/model/callouts";

const cols = stageColumns([700, 560], 40, 96, { x: 200, y: 40, w: 300, h: 500 });
const at = (key: string, way: "in" | "out", x: number, y: number): Anchor => ({
  key,
  way,
  at: [x, y],
  lines: linesOf(`20 kHz ${way === "in" ? "←" : "→"} ${key}`, 96),
});
const meets = (a: Rect, b: Rect) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

describe("the door's callouts", () => {
  it("says a chip's words in lines: the figure wrapped to its column, the way and the block last", () => {
    expect(linesOf("48 V, 33.1 A ← budget", 96)).toEqual(["48 V, 33.1 A", "← budget"]);
    // Never a number broken from its unit.
    expect(linesOf("2.05 N·m at 4200 rpm → motor", 96)).toEqual(["2.05 N·m at", "4200 rpm", "→ motor"]);
    const long = linesOf("4.74 N·m at 3000 rpm → motor", 96);
    expect(long.at(-1)).toBe("→ motor");
    expect(long.slice(0, -1).join(" ")).toBe("4.74 N·m at 3000 rpm");
    expect(long.length).toBeGreaterThan(2);
  });

  it("sets In on the left and Out on the right, outside the product, each leader from its dot to its words", () => {
    const placed = placeCallouts([at("budget", "in", 330, 300), at("motor", "out", 360, 280)], cols);
    const [inn, out] = [placed.find((p) => p.side === "in")!, placed.find((p) => p.side === "out")!];
    expect(inn.box.x + inn.box.w).toBeLessThanOrEqual(200);
    expect(out.box.x).toBeGreaterThanOrEqual(500);
    for (const p of placed) {
      expect(p.leader[0]).toEqual(p.dot);
      // The leader ends at its words' near edge, never in the air.
      const end = p.leader.at(-1)!;
      expect(Math.abs(end[0] - (p.side === "in" ? p.box.x + p.box.w : p.box.x))).toBeLessThanOrEqual(3);
      expect(end[1]).toBeGreaterThanOrEqual(p.box.y);
      expect(end[1]).toBeLessThanOrEqual(p.box.y + p.box.h);
    }
  });

  it("stacks a side's words in their dots' order with no overlap and no leaders crossing", () => {
    const anchors = [
      at("a", "out", 340, 300),
      at("b", "out", 350, 302),
      at("c", "out", 345, 298),
      at("d", "out", 360, 520),
      at("e", "in", 330, 300),
      at("f", "in", 320, 310),
    ];
    const placed = placeCallouts(anchors, cols);
    for (const a of placed)
      for (const b of placed) {
        if (a === b) continue;
        expect(meets(a.box, b.box), `${a.key} ${b.key}`).toBe(false);
        expect(crosses(a.leader, b.leader), `${a.key} ${b.key}`).toBe(false);
      }
    // Pushed back up from the column's foot, still inside it.
    for (const p of placed) expect(p.box.y + p.box.h).toBeLessThanOrEqual(cols.out.y + cols.out.h);
  });

  it("keeps the words off the block's name", () => {
    const name = { x: 520, y: 290, w: 120, h: 26 };
    const [p] = placeCallouts([at("motor", "out", 360, 300)], cols, [name]);
    expect(meets(p.box, name)).toBe(false);
  });
});

describe("the detail card", () => {
  const area: [number, number] = [736, 560];
  const ring = { x: 200, y: 330, w: 80, h: 80 };

  // The drawing's ink: a product low and to the left, the right half of the stage empty.
  const ink: [number, number][] = [];
  for (let x = 40; x < 380; x += 10) for (let y = 200; y < 550; y += 10) ink.push([x, y]);

  it("sits where it covers least of the drawing, never on the board's box", () => {
    const { card, view, cols: c } = placeCard(area, 40, 96, ring, ink);
    expect(meets(card, ring)).toBe(false);
    // On the empty side, against the stage's right edge.
    expect(card.x + card.w).toBe(area[0] - 8);
    // Inside the stage, under its top words.
    expect(card.x).toBeGreaterThanOrEqual(8);
    expect(card.y).toBeGreaterThanOrEqual(40);
    expect(card.x + card.w).toBeLessThanOrEqual(area[0] - 8);
    expect(card.y + card.h).toBeLessThanOrEqual(area[1] - 8);
    // Its view between its two columns, In on the left.
    expect(c.in.x + c.in.w).toBeLessThanOrEqual(view.x);
    expect(c.out.x).toBeGreaterThanOrEqual(view.x + view.w);
  });

  it("is made smaller where the full card would cover the product, and then covers none of it", () => {
    // A product over the left two fifths of the stage, top to bottom: no full card is clear of it.
    const wide: [number, number][] = [];
    for (let x = 20; x < 300; x += 10) for (let y = 40; y < 552; y += 10) wide.push([x, y]);
    const { card } = placeCard(area, 40, 96, ring, wide);
    const full = placeCard(area, 40, 96, ring, []).card;
    expect(card.w).toBeLessThan(full.w);
    const under = wide.filter(([x, y]) => x >= card.x && x <= card.x + card.w && y >= card.y && y <= card.y + card.h);
    expect(under.length).toBeLessThanOrEqual(wide.length / 100);
  });

  it("is shown only where it draws the board well larger than the stage already does", () => {
    const view = { x: 0, y: 0, w: 244, h: 276 };
    // A small board on the stage (a washer's, about 100 by 75 px): the card draws it twice as large.
    expect(cardGain(view, { x: 0, y: 0, w: 100, h: 75 }, CARD_ROOM)).toBeGreaterThanOrEqual(CARD_GAIN);
    // A board the stage already draws large (a joint's actuator board, 166 by 150 px): no card.
    expect(cardGain(view, { x: 0, y: 0, w: 166, h: 150 }, CARD_ROOM)).toBeLessThan(CARD_GAIN);
  });

  it("is sized to its board: the board drawn 2.5 to 3 times as large between its columns", () => {
    // A washer's board on a desktop's stage, about 95 by 60 px, the product to the left.
    const board = { x: 180, y: 420, w: 95, h: 60 };
    const { view } = placeCard(area, 40, 96, board, ink, board);
    const gain = cardGain(view, board, CARD_ROOM);
    expect(gain).toBeGreaterThanOrEqual(2.5);
    expect(gain).toBeLessThanOrEqual(3);
    // No ground left over: the view is the board's own shape, give or take a pixel.
    expect(Math.abs(view.w / view.h - board.w / board.h)).toBeLessThan(0.1);
  });

  it("is the same card for every door of a product: one place per product", () => {
    expect(placeCard(area, 40, 96, ring, ink).card).toEqual(placeCard(area, 40, 96, ring, ink).card);
  });

  it("is tied to the board's box by one leader between their edges", () => {
    const { card } = placeCard(area, 40, 96, ring, []);
    const [a, b] = cardLeader(ring, card);
    const on = (p: number[], r: Rect) =>
      p[0] >= r.x - 0.5 && p[0] <= r.x + r.w + 0.5 && p[1] >= r.y - 0.5 && p[1] <= r.y + r.h + 0.5;
    expect(on(a, ring)).toBe(true);
    expect(on(b, card)).toBe(true);
  });
});
