// Laying parts into a board's areas. Each part is drawn at its own origin, measured from what it
// draws, and set into its area: in rows across a rectangle, or along a sector of a ring. Where an
// area cannot hold its parts at their size they are drawn smaller, never over its edge, so
// nothing on a board leaves its outline (tests/board-containment.test.ts holds it).

import { Builder } from "./build";
import type { V3 } from "./build";
import { newArt } from "./boardart";
import type { Art } from "./boardart";
import { zonePoint } from "./boardform";
import type { Outline, Zone } from "./boardform";

/** What a part's drawing gives back: its switches' dies, and its named points (where a cable
 *  meets it), in its own frame. */
export interface Drawn {
  dies?: V3[];
  anchors?: Record<string, V3>;
}

/** A part to be laid: drawn at its own origin into `b`, with its copper into `art`. */
export type Item = (b: Builder, art: Art) => Drawn | void;

interface Box {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** A part's footprint: where its lines and its copper reach, drawn once on its own. */
function footprint(item: Item): Box {
  const b = new Builder();
  const art = newArt();
  item(b, art);
  const f: Box = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
  const grow = (x: number, y: number) => {
    f.x0 = Math.min(f.x0, x);
    f.y0 = Math.min(f.y0, y);
    f.x1 = Math.max(f.x1, x);
    f.y1 = Math.max(f.y1, y);
  };
  for (const g of b.out.bounds.values()) {
    grow(g.min[0], g.min[1]);
    grow(g.max[0], g.max[1]);
  }
  for (const p of art.pads) {
    grow(p.x - p.r, p.y - p.r);
    grow(p.x + p.r, p.y + p.r);
  }
  for (const p of art.pours) {
    grow(p.x, p.y);
    grow(p.x + p.w, p.y + p.d);
  }
  return Number.isFinite(f.x0) ? f : { x0: 0, y0: 0, x1: 1, y1: 1 };
}

/** What was laid: the dies and the named points, in the board's frame. */
export interface Laid {
  dies: V3[];
  anchors: Record<string, V3>;
}

/** Where parts are being laid: the builder, the picture (none off the picture's board), the
 *  board's outline, what is given back, and the largest size parts are drawn. */
interface Ctx {
  b: Builder;
  art: Art | null;
  o: Outline;
  out: Laid;
  max: number;
}

/** Draws one part with its frame's corner at (x, y), `k` its size, its copper on the picture. */
function put(c: Ctx, item: Item, f: Box, [x, y]: [number, number], k: number): void {
  const { b, art, out } = c;
  const o: V3 = [x - f.x0 * k, y - f.y0 * k, 0];
  const mine = newArt();
  b.local = { o, k };
  const drawn = item(b, mine) ?? {};
  b.local = { o: [0, 0, 0], k: 1 };
  const at = (p: V3): V3 => [o[0] + k * p[0], o[1] + k * p[1], k * p[2]];
  for (const d of drawn.dies ?? []) out.dies.push(at(d));
  for (const [name, p] of Object.entries(drawn.anchors ?? {})) out.anchors[name] = at(p);
  if (!art) return;
  const xy = (px: number, py: number): [number, number] => [o[0] + k * px, o[1] + k * py];
  for (const s of mine.silk) art.silk.push({ text: s.text, x: xy(s.x, s.y)[0], y: xy(s.x, s.y)[1] });
  for (const p of mine.pads) art.pads.push({ x: xy(p.x, p.y)[0], y: xy(p.x, p.y)[1], r: p.r * k });
  for (const p of mine.pours) art.pours.push({ x: xy(p.x, p.y)[0], y: xy(p.x, p.y)[1], w: p.w * k, d: p.d * k });
}

const GAP = 2;

/** The rows a rectangle's parts fall into at size `k`, or null where they do not fit. */
function rows(fs: Box[], w: number, d: number, k: number): { y: number; x: number[]; h: number }[] | null {
  const out: { y: number; x: number[]; h: number }[] = [];
  let row = { y: 0, x: [] as number[], h: 0, at: 0 };
  for (const f of fs) {
    const [fw, fd] = [(f.x1 - f.x0) * k, (f.y1 - f.y0) * k];
    if (fw > w || fd > d) return null;
    if (row.at + fw > w && row.x.length) {
      out.push(row);
      row = { y: row.y + row.h + GAP * k, x: [], h: 0, at: 0 };
    }
    row.x.push(row.at);
    row.at += fw + GAP * k;
    row.h = Math.max(row.h, fd);
  }
  out.push(row);
  const last = out[out.length - 1];
  return last.y + last.h <= d ? out : null;
}

/** The parts laid in rows across a rectangle, as large as it holds them, the block centred in it. */
function inBox(c: Ctx, z: Extract<Zone, { kind: "box" }>, items: Item[]): void {
  const fs = items.map(footprint);
  let k = c.max;
  let r = rows(fs, z.w, z.d, k);
  while (!r && k > 0.2) r = rows(fs, z.w, z.d, (k *= 0.92));
  if (!r) return;
  const height = r[r.length - 1].y + r[r.length - 1].h;
  let i = 0;
  for (const row of r) {
    const width = row.x.length
      ? row.x[row.x.length - 1] + (fs[i + row.x.length - 1].x1 - fs[i + row.x.length - 1].x0) * k
      : 0;
    for (const x of row.x) {
      const f = fs[i];
      const y = z.y + (z.d - height) / 2 + row.y + (row.h - (f.y1 - f.y0) * k) / 2;
      put(c, items[i], f, [z.x + (z.w - width) / 2 + x, y], k);
      i++;
    }
  }
}

/** An upright box's reach along and across a ring at angle `t`: how much arc and how much radius it takes. */
const across = (w: number, d: number, t: number): [number, number] => [
  Math.abs(w * Math.sin(t)) + Math.abs(d * Math.cos(t)),
  Math.abs(w * Math.cos(t)) + Math.abs(d * Math.sin(t)),
];

/** The most a box takes along and across a sector, wherever in it the box is set. */
function reachIn(z: Extract<Zone, { kind: "arc" }>, w: number, d: number): [number, number] {
  let r: [number, number] = [0, 0];
  for (let i = 0; i <= 6; i++) {
    const t = ((z.a0 + ((z.a1 - z.a0) * i) / 6) * Math.PI) / 180;
    const [a, c] = across(w, d, t);
    r = [Math.max(r[0], a), Math.max(r[1], c)];
  }
  return r;
}

/** The size `k` at which the parts fit `n` rings of the sector, one after another round each. */
function arcFit(z: Extract<Zone, { kind: "arc" }>, sizes: number[][], n: number): number {
  const band = (z.r1 - z.r0) / n;
  let k = 8;
  for (let ring = 0; ring < n; ring++) {
    const mine = sizes.filter((_, i) => i % n === ring).map(([w, d]) => reachIn(z, w, d));
    if (!mine.length) continue;
    const rm = z.r0 + band * (ring + 0.5);
    const span = (Math.abs(z.a1 - z.a0) * Math.PI * rm) / 180;
    const need = mine.reduce((t, [along]) => t + along + GAP, -GAP);
    k = Math.min(k, span / Math.max(need, 1), band / Math.max(...mine.map(([, r]) => r), 1));
  }
  return k;
}

/** The parts laid round a ring's sector, in one ring or more, as large as it holds them. */
function inArc(c: Ctx, z: Extract<Zone, { kind: "arc" }>, items: Item[]): void {
  const fs = items.map(footprint);
  const sizes = fs.map((f) => [f.x1 - f.x0, f.y1 - f.y0]);
  const n = [1, 2, 3].reduce((best, m) => (arcFit(z, sizes, m) > arcFit(z, sizes, best) + 0.05 ? m : best), 1);
  const k = Math.min(c.max, arcFit(z, sizes, n) * 0.96);
  const band = (z.r1 - z.r0) / n;
  for (let ring = 0; ring < n; ring++) {
    const mine = items.map((_, i) => i).filter((i) => i % n === ring);
    const rm = z.r0 + band * (ring + 0.5);
    const span = (Math.abs(z.a1 - z.a0) * Math.PI * rm) / 180;
    const along = mine.map((i) => reachIn(z, sizes[i][0], sizes[i][1])[0] * k);
    let s = (span - along.reduce((t, a) => t + a + GAP * k, -GAP * k)) / 2;
    mine.forEach((i, j) => {
      const u = (s + along[j] / 2) / span;
      const [cx, cy] = zonePoint(c.o, z, u, (rm - z.r0) / (z.r1 - z.r0));
      put(c, items[i], fs[i], [cx - (sizes[i][0] * k) / 2, cy - (sizes[i][1] * k) / 2], k);
      s += along[j] + GAP * k;
    });
  }
}

/** The parts laid into an area of a board; what they give back, in the board's frame. `max` is
 *  the largest they are drawn: 1, their own size, but larger on a cabinet's plates. */
export function lay(b: Builder, art: Art | null, o: Outline, z: Zone, items: Item[], max = 1): Laid {
  const out: Laid = { dies: [], anchors: {} };
  if (!items.length) return out;
  const c: Ctx = { b, art, o, out, max };
  if (z.kind === "box") inBox(c, z, items);
  else inArc(c, z, items);
  return out;
}
