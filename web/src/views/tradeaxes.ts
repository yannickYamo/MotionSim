// Where the ways of a trade-off chart stand: its two axes on round steps (charts/scale.ts), from
// nought unless that would put two points on one another, and each point on them, inside the
// house frame (charts/frame.ts) and clear of its edges.

import type { Box, Scale } from "../charts/frame";
import { extend, scale, ticks } from "../charts/scale";

/** One axis: its round ticks, and the stretch it is drawn over (a little beyond its end ticks,
 *  so that no point lands on the frame). */
export interface Axis {
  ticks: number[];
  lo: number;
  hi: number;
}

/** Two points nearer than this, in the drawing's units, would be read as one. */
const APART = 16;
/** How far past its end ticks an axis runs, as a share of its span. */
const PAD = 0.05;

const ended = (t: number[]): Axis => {
  const [a, b] = [t[0], t[t.length - 1]];
  const span = b - a || Math.abs(b) || 1;
  return { ticks: t, lo: a - PAD * span, hi: b + PAD * span };
};

/** Whether values differ enough to be drawn along an axis. */
export const varies = (values: number[]): boolean => {
  const most = Math.max(...values.map(Math.abs));
  return Math.max(...values) - Math.min(...values) > 0.02 * most;
};

/** An axis from nought, or closed in on the values, its first tick saying where it starts. */
function axisOf(values: number[], fromNought: boolean): Axis {
  if (fromNought) return ended(scale(values, 4));
  const [least, most] = [Math.min(...values), Math.max(...values)];
  const span = most - least > 1e-9 * Math.abs(most) ? most - least : Math.abs(most) || 1;
  const [lo, hi] = [Math.max(0, least - 0.25 * span), most + 0.2 * span];
  // A narrow stretch may hold one round tick at four steps: asked for more, it holds two or more.
  const t = [4, 6, 8, 10].map((n) => ticks(lo, hi, n)).find((x) => x.length >= 2);
  if (!t) return ended(scale(values, 4));
  const step = t[1] - t[0];
  extend(t, step, hi);
  extend(t, step, lo, true);
  return ended(t);
}

const along = (a: Axis, from: number, to: number): Scale => {
  return (v: number) => from + ((to - from) * (v - a.lo)) / (a.hi - a.lo);
};

const nearest = (at: { x: number; y: number }[]): number =>
  Math.min(...at.flatMap((p, i) => at.slice(i + 1).map((q) => Math.hypot(p.x - q.x, p.y - q.y))));

/** The two axes and where each point stands on them. Points that stand on one another still
 *  (alike on both) are set apart down the plot by a point's width, their figures in their flags. */
export function place(
  xs: number[],
  ys: number[],
  box: Box,
): { at: { x: number; y: number }[]; across: Axis; up: Axis; sx: Scale; sy: Scale } {
  const lay = (across: Axis, up: Axis) => {
    const sx = along(across, box.x, box.x + box.w);
    const sy = along(up, box.y + box.h, box.y);
    return { at: xs.map((x, i) => ({ x: sx(x), y: sy(ys[i]) })), across, up, sx, sy };
  };
  let out = lay(axisOf(xs, true), axisOf(ys, true));
  if (nearest(out.at) < APART) out = lay(axisOf(xs, !varies(xs)), axisOf(ys, !varies(ys)));
  const foot = box.y + box.h - 8;
  out.at.forEach((p, i) => {
    for (let k = 0; k < 6 && out.at.slice(0, i).some((q) => Math.hypot(p.x - q.x, p.y - q.y) < APART); k++)
      p.y = p.y + APART > foot ? p.y - APART : p.y + APART;
  });
  return out;
}
