// The open door's links on the stage: which chips the door has, which one is lit, and drawing
// them on the model (linkdraw3.ts, rendersvg.ts) with their callouts over it (callouts.ts,
// linknotes.ts); a door whose block is on the board shows the board again in a detail card
// (inset3.ts), its callouts' dots on the parts in it. Kept by view.ts, which says when the stage
// is the product's own framing, where they are drawn.

import type { V3 } from "./build";
import type { SceneModel } from "./scene";
import type { Model3 } from "./model3";
import { areaOf } from "./model3";
import { chipKey, linksOf } from "./links3";
import type { Chip, Link } from "./links3";
import { blockGroups } from "./focus";
import type { BlockId } from "./focus";
import {
  CARD_GAIN,
  CARD_ROOM,
  boxOf,
  cardGain,
  cardLeader,
  linesOf,
  placeCallouts,
  placeCard,
  stageColumns,
} from "./callouts";
import type { Anchor, Pt, Rect } from "./callouts";
import { drawNotes, hotNote } from "./linknotes";
import type { CardFrame } from "./linknotes";

const now: { chips: Chip[]; hot: string | null } = { chips: [], hot: null };

/** The open door's chips; true where they changed (and are to be drawn again). */
export function setChips(chips: Chip[]): boolean {
  const same = JSON.stringify(chips) === JSON.stringify(now.chips);
  now.chips = chips;
  if (!chips.some((c) => chipKey(c) === now.hot)) now.hot = null;
  return !same;
}

/** One link lit on the model and its figure, the others stepped back (null: none). */
export function lightLink(m: Model3 | null, key: string | null): void {
  if (key === now.hot) return;
  now.hot = key;
  m?.hotLink(key);
  const host = document.getElementById("model");
  if (host) hotNote(host, key);
}

/** Where the links are drawn: the host, its model and scene, whether the stage shows them now,
 *  whether they stand already drawn, and the pixels its top's words cover. */
export interface Stage {
  host: HTMLElement;
  m: Model3 | null;
  s: SceneModel | null;
  on: boolean;
  instant: boolean;
  top: number;
}

/** A column's width: two lines of a callout's words ("390 V, 2.41 A" over "← front end"). */
const COL_W = 96;

/** A callout line's width as drawn (500 12.5px Funnel Sans), where the page can measure it. */
let pen: CanvasRenderingContext2D | null | undefined;
function measure(): ((t: string) => number) | undefined {
  if (pen === undefined) {
    pen = document.createElement("canvas").getContext?.("2d") ?? null;
    if (pen) pen.font = '500 12.5px "Funnel Sans", sans-serif';
  }
  const p = pen;
  return p ? (t) => p.measureText(t).width : undefined;
}

/** The board's parts a door's card shows: the board and what is on it, where the door's block is
 *  on the board (never the motor's or the loop's door, whose parts are seen on the product). */
function cardGroups(s: SceneModel, block: BlockId | undefined): string[] | null {
  if (!block || block === "motor" || block === "control") return null;
  if (!blockGroups(s, block).some((g) => s.boardGroups.includes(g))) return null;
  const groups = s.boardGroups.filter((g) => s.built.bounds.has(g));
  return groups.length ? groups : null;
}

/** The box a set of groups is seen in on the stage. */
function seen(m: Model3, s: SceneModel, groups: string[]): Rect {
  const pts: Pt[] = [];
  for (const g of groups) {
    const b = s.built.bounds.get(g);
    if (!b) continue;
    for (let i = 0; i < 8; i++)
      pts.push(m.project([i & 1 ? b.max[0] : b.min[0], i & 2 ? b.max[1] : b.min[1], i & 4 ? b.max[2] : b.min[2]]));
  }
  return boxOf(pts);
}

/** The block's name over its part, in the host's pixels (it is set by a transform). */
function nameBox(host: HTMLElement): Rect | null {
  const el = host.querySelector<HTMLElement>(".model-focus:not(.is-leaving)");
  if (!el?.offsetWidth) return null;
  const [a, b] = [el.getBoundingClientRect(), host.getBoundingClientRect()];
  return { x: a.left - b.left, y: a.top - b.top, w: a.width, h: a.height };
}

/** The box round both, a few pixels clear of each. */
function grown(a: Rect, b: Rect): Rect {
  const x = Math.min(a.x, b.x - 6),
    y = Math.min(a.y, b.y - 6);
  return { x, y, w: Math.max(a.x + a.w, b.x + b.w + 6) - x, h: Math.max(a.y + a.h, b.y + b.h + 6) - y };
}

/** Points along the product's lines as seen on the stage: about 3,000, sampled evenly. */
function inkOf(m: Model3, s: SceneModel): Pt[] {
  const all = [...s.built.lines.values()].filter((l) => l.lod === 0);
  const n = all.reduce((k, l) => k + l.xyz.length / 3, 0);
  const every = Math.max(1, Math.round(n / 3000));
  const pts: Pt[] = [];
  let i = 0;
  for (const l of all)
    for (let k = 0; k < l.xyz.length; k += 3)
      if (i++ % every === 0) pts.push(m.project([l.xyz[k], l.xyz[k + 1], l.xyz[k + 2]]));
  return pts;
}

/** Whether a model point lies on the board (in its groups' box, with a little room). */
function onBoard(s: SceneModel, groups: string[], p: V3): boolean {
  const boxes = groups.map((g) => s.built.bounds.get(g)!);
  return [0, 1, 2].every((k) => {
    const [lo, hi] = [Math.min(...boxes.map((b) => b.min[k])), Math.max(...boxes.map((b) => b.max[k]))];
    const room = (hi - lo) * 0.05 + 1e-6;
    return p[k] >= lo - room && p[k] <= hi + room;
  });
}

/** The card for a board's door, set on the model, and its frame; none takes it away. */
function setCard(stage: Stage, groups: string[] | null): { frame: CardFrame; cols: { in: Rect; out: Rect } } | null {
  const { m, s, host, top } = stage;
  if (!m || !s) return null;
  if (!groups) {
    m.inset(null, null, null);
    return null;
  }
  const ring = seen(m, s, groups);
  let pad = { x: ring.x - 6, y: ring.y - 6, w: ring.w + 12, h: ring.h + 12 };
  // The block's name over its part goes inside the box at its head, never across its line.
  const name = nameBox(host);
  if (name) pad = grown(pad, name);
  const [area, ink] = [areaOf(host), inkOf(m, s)];
  // Where the stage already draws the board about as large as the stage's card would, no card: its
  // links go on the drawing, as a motor's do. Where it does not, the card is sized to the board.
  if (cardGain(placeCard(area, top, COL_W, pad, ink).view, ring, CARD_ROOM) < CARD_GAIN) {
    m.inset(null, null, null);
    return null;
  }
  // A frame only round a board drawn in it: the flat drawing (a software GL's) has no inset, and
  // an empty frame with its callouts at its edges is worse than callouts on the drawing.
  const placed = placeCard(area, top, COL_W, pad, ink, ring);
  if (!m.inset(groups, placed.card, placed.view)) return null;
  return { frame: { card: placed.card, ring: pad, leader: cardLeader(pad, placed.card) }, cols: placed.cols };
}

/** Draw the door's links where the stage shows them, else take them away. */
export function drawStageLinks(
  stage: Stage,
  hooks: { linkHover: ((key: string | null) => void) | null; linkPress: ((link: Link) => void) | null },
): void {
  const { host, m, s, on, instant, top } = stage;
  if (!m || !s) return;
  const set = on ? linksOf(s, now.chips) : [];
  m.links(set, instant);
  m.hotLink(now.hot);
  const groups = set.length ? cardGroups(s, now.chips[0]?.block) : null;
  const card = setCard(stage, groups);
  const area = areaOf(host);
  // Each dot on the open block's own end of its link: in the card where it lies on the board.
  const anchors: Anchor[] = set.map((l) => {
    const way = l.key.split(":")[1] === "in" ? "in" : "out";
    const inCard = card && groups && onBoard(s, groups, l.near) ? m.projectInset(l.near) : null;
    return { key: l.key, way, at: inCard ?? m.project(l.near), lines: linesOf(l.said, COL_W, measure()) };
  });
  const name = nameBox(host);
  const avoid: Rect[] = name ? [name] : [];
  const cols =
    card?.cols ?? stageColumns(area, top, COL_W, seen(m, s, s.view.length ? s.view : [...s.built.bounds.keys()]));
  const placed = placeCallouts(anchors, cols, avoid);
  drawNotes(
    host,
    set,
    { placed, frame: card?.frame ?? null, area, hot: now.hot },
    {
      hover: (key) => hooks.linkHover?.(key),
      press: (link) => hooks.linkPress?.(link),
    },
  );
}
