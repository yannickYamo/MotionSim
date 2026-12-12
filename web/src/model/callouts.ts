// The open door's callouts, as a service manual sets them: each link a dot on its part, a leader,
// and its words in a column, the links coming in on the left and those going out on the right,
// stacked in the order of their dots so no two leaders cross. A board's door draws its board
// again in a detail card (inset3.ts), placed once per product where it covers the least of the
// drawing and never the board itself, with a box round the board on the product and one leader
// to the card. Geometry alone: points in, boxes and polylines out.

export type Pt = [number, number];

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** A callout to set: its key, its way, where its dot is and its lines of words. */
export interface Anchor {
  key: string;
  way: "in" | "out";
  at: Pt;
  lines: string[];
}

/** A callout set: its dot, its words' box, the side its words stand on, and its leader. */
export interface Placed {
  key: string;
  dot: Pt;
  box: Rect;
  side: "in" | "out";
  leader: Pt[];
  lines: string[];
}

/** A callout's words: its figure in as many lines as its column needs, then the way and the other
 *  block ("48 V, 33.1 A" over "← budget"). */
export const LINE_H = 15;
const PAD = 4;
const GAP = 6;
/** An average figure's width at the callouts' size (500 12.5px Funnel Sans), for wrapping. */
const CHAR_W = 6.2;

const tall = (a: Anchor): number => a.lines.length * LINE_H + PAD * 2;

/** A chip's words as a callout's lines: the figure wrapped to the column, its way on the last. */
export function linesOf(said: string, width: number, measure = (t: string) => t.length * CHAR_W): string[] {
  const cut = Math.max(said.lastIndexOf(" ← "), said.lastIndexOf(" → "));
  const [figure, way] = cut > 0 ? [said.slice(0, cut), said.slice(cut + 1)] : [said, ""];
  const lines: string[] = [];
  // A number and its unit go together ("4200 rpm", "2.05 N·m"): a line breaks between words, never there.
  const words = figure.split(" ").reduce<string[]>((w, word) => {
    const prev = w.at(-1);
    if (prev !== undefined && /\d[.,%]?$/.test(prev) && !/^\d/.test(word)) w[w.length - 1] = `${prev} ${word}`;
    else w.push(word);
    return w;
  }, []);
  for (const word of words) {
    const last = lines.at(-1);
    if (last !== undefined && measure(`${last} ${word}`) <= width) lines[lines.length - 1] += ` ${word}`;
    else lines.push(word);
  }
  return way ? [...lines, way] : lines;
}

const meets = (a: Rect, b: Rect): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

const overlap = (a: Rect, b: Rect): number =>
  Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) *
  Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

/** The box round points. */
export function boxOf(pts: Pt[]): Rect {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const [x, y] = [Math.min(...xs), Math.min(...ys)];
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

/** The words of one side stacked in a column in their dots' order, each as near its dot's height
 *  as the others and the column allow, clear of what must not be covered (the block's name). */
function stack(anchors: Anchor[], col: Rect, avoid: Rect[]): Rect[] {
  const ys: number[] = [];
  let next = col.y;
  for (const a of anchors) {
    let y = Math.max(a.at[1] - tall(a) / 2, next);
    for (const r of avoid) if (meets({ x: col.x, y, w: col.w, h: tall(a) }, r)) y = Math.max(y, r.y + r.h + GAP);
    ys.push(y);
    next = y + tall(a) + GAP;
  }
  // Past the column's foot: the stack pushed back up, keeping its order and its gaps.
  let end = col.y + col.h;
  for (let i = ys.length - 1; i >= 0; i--) {
    ys[i] = Math.max(col.y, Math.min(ys[i], end - tall(anchors[i])));
    end = ys[i] - GAP;
  }
  // More than the column holds: stacked down from its top, past its foot, never over each other.
  if (ys.some((y, i) => i && y < ys[i - 1] + tall(anchors[i - 1]) + GAP))
    ys.forEach((_, i) => (ys[i] = i ? ys[i - 1] + tall(anchors[i - 1]) + GAP : col.y));
  return ys.map((y, i) => ({ x: col.x, y, w: col.w, h: tall(anchors[i]) }));
}

/** One side's callouts set in this order, each leader from its dot to the near edge of its words. */
function sideOf(order: Anchor[], col: Rect, side: "in" | "out", avoid: Rect[]): Placed[] {
  const boxes = stack(order, col, avoid);
  return order.map((a, i) => {
    const b = boxes[i];
    const edge: Pt = [side === "in" ? b.x + b.w + 3 : b.x - 3, b.y + b.h / 2];
    return { key: a.key, dot: a.at, box: b, side, leader: [a.at, edge], lines: a.lines };
  });
}

/** Every callout set: In on the left column, Out on the right, in their dots' order; two leaders
 *  that would cross (dots close together) trade places, which uncrosses them. */
export function placeCallouts(anchors: Anchor[], cols: { in: Rect; out: Rect }, avoid: Rect[] = []): Placed[] {
  return (["in", "out"] as const).flatMap((side) => {
    const order = anchors.filter((a) => a.way === side).sort((a, b) => a.at[1] - b.at[1]);
    let placed = sideOf(order, cols[side], side, avoid);
    for (let tries = 0; tries < order.length * order.length; tries++) {
      const pair = crossing(placed);
      if (!pair) break;
      [order[pair[0]], order[pair[1]]] = [order[pair[1]], order[pair[0]]];
      placed = sideOf(order, cols[side], side, avoid);
    }
    return placed;
  });
}

/** The first two callouts whose leaders cross, by their places, or null. */
function crossing(placed: Placed[]): [number, number] | null {
  for (let i = 0; i < placed.length; i++)
    for (let j = i + 1; j < placed.length; j++) if (crosses(placed[i].leader, placed[j].leader)) return [i, j];
  return null;
}

/** Whether two segments cross (touching ends do not count). */
export function crosses(a: Pt[], b: Pt[]): boolean {
  const d = (p: Pt, q: Pt, r: Pt) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  const [p1, p2, p3, p4] = [a[0], a[1], b[0], b[1]];
  return d(p3, p4, p1) * d(p3, p4, p2) < 0 && d(p1, p2, p3) * d(p1, p2, p4) < 0;
}

/** The stage's two columns with no card: just outside the product's box (`product`), on the
 *  stage's edges where it reaches them, under its top words. */
export function stageColumns(area: Pt, top: number, colW: number, product: Rect): { in: Rect; out: Rect } {
  const h = area[1] - top - 8;
  const left = Math.max(8, product.x - 12 - colW);
  const right = Math.min(area[0] - 8 - colW, product.x + product.w + 12);
  return { in: { x: left, y: top, w: colW, h }, out: { x: right, y: top, w: colW, h } };
}

/** The detail card: its box on the stage, the board's view in its middle and its two columns. */
export interface Card {
  card: Rect;
  view: Rect;
  cols: { in: Rect; out: Rect };
}

/** The card's size for the stage: wide on a desktop's stage, the stage's width on a phone's. */
function cardSize(area: Pt, top: number, colW: number): { w: number; h: number } {
  const narrow = area[0] <= 560;
  const w = narrow ? area[0] - 16 : Math.min(Math.round(area[0] * 0.62), 460);
  // On a phone's small stage the card takes most of it: its callouts need the height.
  const h = Math.min(Math.round((area[1] - top) * (narrow ? 0.64 : 0.5)), narrow ? 260 : 300);
  return { w: Math.max(w, colW * 2 + 80), h };
}

/** How much larger than the stage a card draws its board, where the stage has the room. */
export const CARD_AIM = 3;

/** The card sized to its board (`board` its box on the stage): the board CARD_AIM times as large
 *  between the In and Out columns, and no ground left over round it; within the stage. */
function boardCard(area: Pt, top: number, colW: number, board: Rect): { w: number; h: number } {
  const k = CARD_AIM * (1 + CARD_ROOM * 2);
  const sides = (colW + 10) * 2;
  const w = Math.min(Math.round(board.w * k) + sides, area[0] - 16);
  // Never shorter than its columns need for a door's callouts.
  const h = Math.min(Math.max(Math.round(board.h * k) + 12, 160), Math.round((area[1] - top) * 0.6));
  return { w: Math.max(w, colW * 2 + 80), h };
}

/** The card set where it covers least of the drawing (`ink`, points sampled along the product's
 *  lines as seen on the stage), never over the board's box (`ring`) where any place keeps it clear:
 *  of a few places along the stage's edges and corners, the emptiest. */
export function placeCard(area: Pt, top: number, colW: number, ring: Rect, ink: Pt[], board?: Rect): Card {
  const base = board ? boardCard(area, top, colW, board) : cardSize(area, top, colW);
  const inside = (r: Rect) =>
    ink.reduce((n, p) => n + (p[0] >= r.x && p[0] <= r.x + r.w && p[1] >= r.y && p[1] <= r.y + r.h ? 1 : 0), 0);
  const placesOf = (w: number, h: number) => {
    const [x0, x1, y0, y1] = [8, area[0] - 8 - w, top, area[1] - 8 - h];
    const at = (a: number, b: number, k: number) => Math.round(a + (b - a) * k);
    return [0, 0.5, 1].flatMap((i) => [0, 0.5, 1].map((j) => ({ x: at(x0, x1, i), y: at(y0, y1, j), w, h })));
  };
  // The largest card that clears the drawing somewhere (a hundredth of its ink at most), else the
  // smaller one where it covers least; never smaller, or its columns leave the board no room.
  // Chosen from the drawing alone, so every door of a product has the same card.
  const least = colW * 2 + 80;
  // A card sized to its board is made smaller in its board's room only: its columns keep their width.
  const sides = board ? (colW + 10) * 2 : 0;
  const sizes = [1, 0.86].map((k) => ({
    w: Math.max(least, Math.round(sides + (base.w - sides) * k)),
    h: Math.max(140, Math.round(base.h * k)),
  }));
  const clear = (z: { w: number; h: number }) => Math.min(...placesOf(z.w, z.h).map(inside));
  const { w, h } = sizes.find((z) => clear(z) <= ink.length / 100) ?? sizes[sizes.length - 1];
  const score = (r: Rect) => overlap(r, ring) * 1e3 + inside(r);
  const card = placesOf(w, h).reduce((best, r) => (score(r) < score(best) ? r : best));
  const inner = colW + 10;
  const view = { x: card.x + inner, y: card.y + 6, w: card.w - inner * 2, h: card.h - 12 };
  const col = (x: number) => ({ x, y: card.y + 6, w: colW, h: card.h - 12 });
  return { card, view, cols: { in: col(card.x + 6), out: col(card.x + card.w - 6 - colW) } };
}

/** How much larger the card would draw the board than the stage does (`ring` the board's box on
 *  the stage, `view` the card's room for it, `room` the margin the card keeps round the board). */
export function cardGain(view: Rect, ring: Rect, room: number): number {
  return Math.min(view.w / ring.w, view.h / ring.h) / (1 + room * 2);
}

/** The margin a card keeps round its board, a share of the board's size on each side. */
export const CARD_ROOM = 0.08;

/** A card is shown only where it draws the board this much larger than the stage already does. */
export const CARD_GAIN = 1.5;

/** The leader from the box round the board to its card: between their nearest edges. */
export function cardLeader(ring: Rect, card: Rect): Pt[] {
  const mid = (r: Rect): Pt => [r.x + r.w / 2, r.y + r.h / 2];
  const clip = (r: Rect, from: Pt, to: Pt): Pt => {
    const [dx, dy] = [to[0] - from[0], to[1] - from[1]];
    const t = Math.min(Math.abs(r.w / 2 / (dx || 1e-9)), Math.abs(r.h / 2 / (dy || 1e-9)));
    return [from[0] + dx * t, from[1] + dy * t];
  };
  const [a, b] = [mid(ring), mid(card)];
  return [clip(ring, a, b), clip(card, b, a)];
}
