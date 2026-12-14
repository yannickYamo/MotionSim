// The ways a stage can be made, drawn against each other: what each loses against the room its
// passives take, lower and further left being better. Drawn in the house style of every graph
// (charts/frame.ts: the frame, the dotted grid, the ticks and the axis names; the names set by
// their points clear of everything and tied to them by a leader, as on the Bode and event plots,
// control/bodenotes.ts; a flag of figures at the point pointed at or focused, charts/flag.ts).
// The way taken is the filled point; the proposed one is ringed and named once. A point, or its
// name, is pressed like the choice beside it. One short line over it says what the choice comes
// to; each way's own figures are in its flag (tradeflag.ts).

import { FULL, frame } from "../charts/frame";
import type { Box } from "../charts/frame";
import { placeNote } from "../control/bodenotes";
import type { Note } from "../control/bodenotes";
import { eng, escape, sentence, tied } from "../format";
import { place, varies } from "./tradeaxes";

export interface TradePoint {
  id: string;
  name: string;
  loss: number; // W
  volume: number; // m³
  taken: boolean;
  proposed?: boolean;
  /** How many parts it is built with, where they are counted. */
  parts?: number;
  /** Judged as the whole it makes, it does not pass: why. */
  fails?: string;
  /** Not yet judged as the whole it makes: drawn, not pressed. */
  judging?: boolean;
  /** Its own figure on another axis (a switching frequency), drawn along where the room is alike for all. */
  x?: number;
}

/** What a chart may be told beyond its points: the passives its room is of, and why the
 *  proposed way is proposed, where that is known. */
export interface TradeSaid {
  /** The passives whose room the chart weighs, as a sentence names them: "the link's capacitors". */
  passives?: string;
  /** Why the proposed way is proposed, in a few words. */
  why?: string;
  /** The points are of a design no longer on the page: only the way in use is named. */
  stale?: boolean;
  /** The way proposed, where it is not one of the points drawn. */
  proposedOff?: string;
  /** What the points differ by beside loss, where their room does not differ: the axis drawn instead. */
  across?: { name: string; unit: string };
}

const { view, box: BOX } = FULL;

/** A figure to three places at most, with no trailing noughts. */
const short = (x: number): string => String(Number(x.toPrecision(x >= 100 ? 3 : 2)));

/** The room's unit for these points: mm³ under a cubic centimetre, cm³ from it up. */
function roomUnit(most: number): { unit: string; per: number } {
  return most < 1e-6 ? { unit: "mm³", per: 1e9 } : { unit: "cm³", per: 1e6 };
}

/** What the ways are weighed on, under the chart, and that cost is not scored. */
function dimensions(byOwn: boolean): string {
  const better = byOwn ? "Lower is better." : "Lower and further left is better.";
  return `<p class="small quiet trade-dims">${better} Cost is not scored.</p>`;
}

/** A loss told apart from another: to two figures, its prefix chosen for the figure as shown
 *  (0.9996 W is "1.0 W", never "1000 mW"). */
const watts = (w: number): string => eng(w, "W", 2);

/** Whether another way takes about the room the one in use takes. */
const sameRoom = (q: TradePoint, t: TradePoint): boolean =>
  !(t.volume > 0) || Math.abs((q.volume - t.volume) / t.volume) < 0.02;

/** How much more or less room another way takes: as a ratio ("3.9× larger", "2.0× smaller"), or
 *  under half as much again as a share ("4 % larger"), never "1× larger". */
function roomRatio(q: TradePoint, t: TradePoint): string {
  const r = q.volume / t.volume;
  const k = r >= 1 ? r : 1 / r;
  const by = k < 1.5 ? `${Math.round((k - 1) * 100)}\u00a0%` : `${Number(k.toPrecision(2))}×`;
  return `${by} ${r >= 1 ? "larger" : "smaller"}`;
}

/** What one way gives against another: its loss, then its room where that differs. */
function lossAgainst(q: TradePoint, t: TradePoint): string {
  const dw = q.loss - t.loss;
  const same = Math.abs(dw) < 0.005 * Math.max(t.loss, 1e-9);
  const lost = same ? "the same loss" : `${watts(Math.abs(dw))} ${dw < 0 ? "less" : "more"} loss`;
  // A way with no passives says so plainly: nothing to place, never "no room of passives".
  if (!(q.volume > 0)) return `${lost} and no passives to place`;
  return sameRoom(q, t) ? lost : `${lost}, ${roomRatio(q, t)}`;
}

/** A way named by its kind alone ("Dual active bridge"): the rest of its name is in its figures. */
const head = (p: TradePoint): string => sentence(p.name).split(",")[0];

/** The other way most worth weighing against the one in use: the one that loses least, where it
 *  loses less; else the one that takes least room, where it takes less. */
function alternative(points: TradePoint[], t: TradePoint): { q: TradePoint; by: string } | null {
  const others = points.filter((x) => x !== t && !x.judging && !x.fails);
  if (!others.length) return null;
  const least = others.reduce((a, b) => (b.loss < a.loss ? b : a));
  if (least.loss < t.loss * 0.995) return { q: least, by: "Least loss" };
  const small = others.reduce((a, b) => (b.volume < a.volume ? b : a));
  return small.volume < t.volume * 0.98 ? { q: small, by: "Least room" } : null;
}

/** What the choice means, in one short line: the way in use and the one proposed, then the one
 *  other way most worth weighing. Every other way's figures are in its flag. */
export function meaning(points: TradePoint[], said: TradeSaid = {}): string {
  const t = points.find((p) => p.taken);
  if (!t) return "";
  const p = points.find((x) => x.proposed);
  const off = said.proposedOff ? ` ${said.proposedOff} is proposed.` : "";
  const lead = p === t ? `${head(t)}, proposed.` : `${head(t)} in use.${p ? ` ${head(p)} is proposed.` : off}`;
  const alt = alternative(points, t);
  const rest = said.stale
    ? ""
    : alt
      ? ` ${alt.by}: ${head(alt.q)}, ${lossAgainst(alt.q, t)}.`
      : points.length > 1
        ? " No other way loses less or takes less room."
        : "";
  // A figure and its unit are kept on one line.
  return `<p class="small trade-meaning">${tied(escape(sentence(lead + rest)))}</p>`;
}

/** A chart's place, held at its size while its points are worked out. */
export function tradeHeld(what: string): string {
  return (
    `<svg class="chart tradeoff is-held" viewBox="${view}" aria-hidden="true"></svg>` +
    `<p class="small trade-meaning" aria-hidden="true">&nbsp;</p>` +
    `<p class="small quiet trade-dims waiting" role="status">Working out ${escape(what)}.</p>`
  );
}

/** What else is known of a way, for the last line of its flag: why it fails, that it is being
 *  judged, or that it is the way in use. */
function besides(p: TradePoint, base: TradePoint | undefined): string {
  if (p.fails) return `fails the unit: ${p.fails}`;
  if (p.judging) return "being judged as the whole unit";
  return p.taken && !p.proposed && base !== p ? "in use" : "";
}

/** A point's flag, a line each: its name, its loss and room (and parts, where counted), then
 *  how it stands against the proposed way (or the one in use, where none proposed is drawn),
 *  then what else is known of it. */
function flagLines(p: TradePoint, points: TradePoint[], room: { unit: string; per: number }, why = ""): string[] {
  const parts = p.parts ? `, ${p.parts} parts` : "";
  const own = `${watts(p.loss)} lost, ${short(p.volume * room.per)} ${room.unit}${parts}`;
  const base = points.find((x) => x.proposed) ?? points.find((x) => x.taken);
  const self = p.proposed ? `proposed${why ? `: ${why}` : ""}` : "in use";
  const versus = !base || base === p ? self : `vs ${base.proposed ? "proposed" : "in use"}: ${lossAgainst(p, base)}`;
  // A figure and its unit kept on one line; the name is said as it is written.
  return [sentence(p.name), ...[own, versus, besides(p, base)].filter(Boolean).map(tied)];
}

/** A flag's lines kept narrow enough to find a clear place on a crowded plot: a long one broken
 *  after its comma, or else at a space, the figure and its unit kept together (tied). */
const FLAG_CHARS = 30;
function narrow(lines: string[]): string[] {
  return lines.flatMap((line) => {
    if (line.length <= FLAG_CHARS) return [line];
    const comma = line.lastIndexOf(", ", FLAG_CHARS);
    const at = comma > 0 ? comma + 1 : line.lastIndexOf(" ", FLAG_CHARS);
    // No word left alone on a line of its own ("start"): a short end stays with its line.
    return at > 0 && line.length - at > 10 ? [line.slice(0, at), ...narrow([line.slice(at + 1)])] : [line];
  });
}

/** A point's dot box, kept clear of every name. */
const dotBox = (at: { x: number; y: number }): Box => ({ x: at.x - 8, y: at.y - 8, w: 16, h: 16 });

/** The name a point goes by on the plot: its way alone, the rest in its flag. */
const wordsOf = (p: TradePoint): string =>
  `${head(p)}${p.proposed ? " (proposed)" : ""}${p.fails ? ", fails the unit" : ""}`;

/** One point: a leader to its name, a ring larger than it to press it by (28 units across), its
 *  dot and its name; its figures on its label for the keyboard, on its flag for the eye. */
function pointOf(
  p: TradePoint,
  at: { x: number; y: number },
  name: Note,
  attrs: string,
  lines: string[],
  stop: boolean,
): string {
  const kind = `${p.taken ? " is-taken" : ""}${p.fails ? " is-failing" : ""}${p.judging ? " is-judging" : ""}`;
  const said = `${lines[0]}: ${lines.slice(1).join("; ")}`;
  // Every point is reached by the keyboard. One that can be taken is a button; the one in use,
  // and one that cannot be taken (failing, or being judged), is drawn only, its figures said.
  const role =
    attrs && !p.taken
      ? ` role="button" aria-label="Take ${escape(said)}"`
      : ` role="img" aria-label="${p.taken ? "In use: " : ""}${escape(said)}"`;
  const [cx, cy] = [at.x.toFixed(1), at.y.toFixed(1)];
  const [a, b] = name.leader;
  const d = `M${a[0].toFixed(1)} ${a[1].toFixed(1)}L${b[0].toFixed(1)} ${b[1].toFixed(1)}`;
  const leader = `<path class="plot-leader" d="${d}"/>`;
  // Where its name stands, for the flag to keep clear of (or dim) while it shows.
  const spot = [name.box.x, name.box.y, name.box.w, name.box.h].map((v) => v.toFixed(1)).join(" ");
  const ring = p.proposed ? `<circle class="trade-proposed" cx="${cx}" cy="${cy}" r="9"/>` : "";
  return (
    `<g class="trade-point${kind}${p.proposed ? " is-proposed" : ""}"${attrs ? ` ${attrs}` : ""}${role} ` +
    `tabindex="${stop ? 0 : -1}" data-at="${cx} ${cy}" data-name="${spot}" ` +
    `data-flag="${escape(JSON.stringify(narrow(lines)))}">${leader}` +
    `<circle class="trade-hit" cx="${cx}" cy="${cy}" r="14"/>${ring}` +
    `<circle class="trade-dot" cx="${cx}" cy="${cy}" r="5"/>` +
    `<text class="mark-label" x="${(name.box.x + 4).toFixed(1)}" y="${(name.box.y + 12).toFixed(1)}">` +
    `${escape(wordsOf(p))}</text></g>`
  );
}

/** The flag a point's figures are shown on, in the house's look (charts/flag.ts): its ground,
 *  a square by its first line, and four lines, made once with the drawing and moved to the
 *  point pointed at or focused (tradeflag.ts). */
const cursor = (): string =>
  `<g class="trade-cursor plot-flag" visibility="hidden" aria-hidden="true"><rect rx="2"/>` +
  `<rect class="plot-sw trade-sw" x="6" y="7" width="6" height="6" rx="1"/>` +
  [0, 1, 2, 3, 4, 5]
    .map((k) => `<text${k ? "" : ' class="trade-flag-name"'} x="17" y="${15 + 15 * k}"></text>`)
    .join("") +
  `</g>`;

/** The chart, or nothing where there is one way only. `press` gives a point the attributes its
 *  choice is pressed by; `said` what the line over it can say beyond the points. */
export function tradeoff(
  points: TradePoint[],
  what: string,
  press: (p: TradePoint) => string,
  said: TradeSaid = {},
): string {
  if (points.length < 2) return "";
  const most = { loss: Math.max(...points.map((p) => p.loss)), room: Math.max(...points.map((p) => p.volume)) };
  if (!(most.loss > 0) || !(most.room > 0)) return "";
  // Along the room, unless it is alike for every way and they differ by a figure of their own.
  const byOwn = !!said.across && !varies(points.map((p) => p.volume)) && points.every((p) => p.x !== undefined);
  const room = roomUnit(most.room);
  const { unit, per } = byOwn ? { unit: said.across!.unit, per: 1 } : room;
  const xs = points.map((p) => (byOwn ? p.x! : p.volume * per));
  const laid = place(
    xs,
    points.map((p) => p.loss),
    BOX,
  );
  const named = said.passives ?? "its passives";
  const xName = byOwn ? said.across!.name : `Room of ${named.replace(/^its /, "")}`;
  const axes = frame(
    { box: BOX, sx: laid.sx, sy: laid.sy },
    laid.across.ticks,
    laid.up.ticks,
    `${xName}, ${unit}`,
    "Loss, W",
  );
  // Each name by its own point (nearer it than any other), clear of every point and of the names
  // before it, tied by a leader.
  const taken: Box[] = laid.at.map(dotBox);
  const names = points.map((p, i) => {
    const marks = laid.at.map((a): [number, number] => [a.x, a.y]);
    const note = placeNote(marks[i], wordsOf(p), { plot: BOX, curves: [], uprights: [], taken, marks }, 7);
    taken.push(note.box);
    return note;
  });
  const pressed = points.map(press);
  const buttons = points.some((p, i) => pressed[i] && !p.taken);
  // One tab stop a chart (the way in use, else the first); the arrows walk its points (roving).
  const stop = Math.max(
    0,
    points.findIndex((p) => p.taken),
  );
  const dots = points
    .map((p, i) => pointOf(p, laid.at[i], names[i], pressed[i], flagLines(p, points, room, said.why), i === stop))
    .join("");
  // The line that says what the choice comes to stands over the chart: read first, then shown.
  return (
    `${meaning(points, said)}<svg class="chart tradeoff" viewBox="${view}" role="${buttons ? "group" : "img"}" ` +
    `data-box="${BOX.x} ${BOX.y} ${BOX.w} ${BOX.h}" ` +
    `aria-label="${escape(what)}: what each way loses against the room ${escape(named)} take">` +
    `${axes}${dots}${cursor()}</svg>${dimensions(byOwn)}`
  );
}
