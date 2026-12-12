// What a change to one block moved downstream, said under that block (7e, Part C): each figure that
// moved from ours, from what to what and by how much, the control's tuning to review where the plant
// moved, and the results on hand that are now stale until they are run again. Built only from what
// the page already holds (the blocks' rows, the path's losses, the motor's figures); nothing new is
// asked of the engine.

import type { PathAnswer } from "../api";
import { escape, watts } from "../format";
import { icon } from "../icons";
import { app } from "../store";
import { ev } from "../eventask";
import { BLOCK_NAMES } from "./blocks";
import type { BlockId, BlockRow } from "./blocks";

/** The design as it stood: each block's row, the path's losses, and the motor's own figures. */
export interface Snap {
  rows: Partial<Record<BlockId, { said: string; chips: Record<string, string> }>>;
  losses: Record<string, number>;
  eff: number | null;
  motor: Record<string, string>;
}

/** The design as last worked out, held for the moment a block is first changed. */
export const settled: { snap: Snap | null } = { snap: null };

const LOSS_NAMES: Record<string, string> = {
  front_end: "Front end's loss",
  link: "DC link's loss",
  supplies: "Supplies' loss",
  inverter: "Power switch's loss",
  motor: "Motor's loss",
};

/** The motor's figures as the page shows them, by their label: its kind first. */
function motorFigures(): Record<string, string> {
  const { state, setup } = app;
  const m = setup.motors[state.kind];
  const out: Record<string, string> = { Kind: m?.label ?? state.kind };
  for (const f of [...(m?.fields ?? []), ...(m?.optional ?? [])]) {
    const v = state.motors[state.kind]?.[f.key];
    if (v !== undefined && v !== "") out[f.label] = String(v);
  }
  return out;
}

/** The design as it stands now, to compare a change with. */
export function snapOf(rows: Partial<Record<BlockId, BlockRow>>, a: PathAnswer | null): Snap {
  const out: Snap["rows"] = {};
  for (const [id, r] of Object.entries(rows) as [BlockId, BlockRow][]) {
    const chips: Record<string, string> = {};
    for (const t of r.takes) chips[t.from] = t.said;
    out[id] = { said: r.said, chips };
  }
  const losses = Object.fromEntries(Object.entries(a?.losses ?? {}).filter(([, w]) => Number.isFinite(w)));
  return { rows: out, losses, eff: a?.efficiency ?? null, motor: motorFigures() };
}

const numberIn = (s: string): number | null => {
  const m = /-?\d+(?:[.,]\d+)?/.exec(s);
  return m ? Number(m[0].replace(",", ".")) : null;
};

/** By how much, where both say one figure in the same words: "+50 %". */
export function byHowMuch(was: string, now: string): string {
  const a = numberIn(was);
  const b = numberIn(now);
  const same = was.replace(/-?\d+(?:[.,]\d+)?/g, "#") === now.replace(/-?\d+(?:[.,]\d+)?/g, "#");
  if (a === null || b === null || !a || !same || was.includes("%") || (was.match(/\d+(?:[.,]\d+)?/g) ?? []).length > 1)
    return "";
  const pct = Math.round(((b - a) / Math.abs(a)) * 100);
  return pct ? `${pct > 0 ? "+" : "−"}${Math.abs(pct)} %` : "";
}

interface Moved {
  what: string;
  was: string;
  now: string;
}

const line = (m: Moved): string => {
  const by = byHowMuch(m.was, m.now);
  return (
    `<li><span class="moved-what">${escape(m.what)}</span> ` +
    `<span class="num">${escape(m.was)} → ${escape(m.now)}</span>${by ? ` <b class="num">${by}</b>` : ""}</li>`
  );
};

/** The motor's own figures that moved, with the electrical frequency where its pole pairs moved
 *  (at the same speed, it moves with them). */
function motorMoved(was: Snap, now: Snap): Moved[] {
  const out: Moved[] = [];
  for (const [k, v] of Object.entries(now.motor)) {
    if (was.motor[k] !== undefined && was.motor[k] !== v) out.push({ what: k, was: was.motor[k], now: v });
  }
  const pp = out.find((m) => /pole pairs/i.test(m.what));
  if (pp && Number(pp.was) > 0) {
    const pct = Math.round((Number(pp.now) / Number(pp.was) - 1) * 100);
    if (pct)
      out.push({
        what: "Electrical frequency, at the same speed",
        was: "",
        now: `${pct > 0 ? "+" : "−"}${Math.abs(pct)} %`,
      });
  }
  return out;
}

/** Each other block's row, and the figures it takes, that moved. */
function rowsMoved(id: BlockId, was: Snap, now: Snap): Moved[] {
  const out: Moved[] = [];
  for (const [b, r] of Object.entries(now.rows) as [BlockId, NonNullable<Snap["rows"][BlockId]>][]) {
    const w = was.rows[b];
    if (!w) continue;
    if (b !== id && w.said && r.said && w.said !== r.said) out.push({ what: BLOCK_NAMES[b], was: w.said, now: r.said });
    for (const [from, said] of Object.entries(r.chips)) {
      const before = w.chips[from];
      const what = `${BLOCK_NAMES[b]} takes, from the ${BLOCK_NAMES[from as BlockId].toLowerCase()}`;
      if (before !== undefined && before !== said) out.push({ what, was: before, now: said });
    }
  }
  return out;
}

/** What moved downstream: the rows and chips, each stage's loss, and source to shaft. */
function downstream(id: BlockId, was: Snap, now: Snap): Moved[] {
  const out = rowsMoved(id, was, now);
  for (const [k, w] of Object.entries(now.losses)) {
    const before = was.losses[k];
    if (before !== undefined && Math.abs(before - w) >= 0.05)
      out.push({ what: LOSS_NAMES[k] ?? k, was: watts(before), now: watts(w) });
  }
  if (was.eff != null && now.eff != null && Math.abs(was.eff - now.eff) >= 0.0005) {
    const pct = (e: number) => `${(e * 100).toFixed(1)} %`;
    out.push({ what: "Source to shaft", was: pct(was.eff), now: pct(now.eff) });
  }
  return out;
}

/** Whether a change to this block moves the plant the control is tuned on. */
const movesPlant = (id: BlockId): boolean => ["budget", "front_end", "switch", "motor"].includes(id);

/** The results on hand that this change leaves stale until they are run again. */
function staleNow(id: BlockId): string[] {
  if (!movesPlant(id)) return [];
  const out: string[] = [];
  if (ev.answer) out.push("The switching event: stale, worked out again on the answer");
  return out;
}

const SHOWN = 6;

/** The list under a changed block: what moved since ours, by how much, and what is now stale. */
export function consequences(id: BlockId, was: Snap | undefined, now: Snap, asking: boolean, control: boolean): string {
  if (!was) return "";
  if (asking) return `<p class="block-since small quiet" role="status">Working out what this moved…</p>`;
  const own = id === "motor" ? motorMoved(was, now) : [];
  const moved = [...own, ...downstream(id, was, now)];
  const items = moved
    .slice(0, SHOWN)
    .map((m) =>
      m.was
        ? line(m)
        : `<li><span class="moved-what">${escape(m.what)}</span> <b class="num">${escape(m.now)}</b></li>`,
    );
  // Nothing of the figures moved, only the tuning to review: said in one line, not a list.
  const review = control && movesPlant(id);
  if (!moved.length && review && !staleNow(id).length)
    return (
      `<p class="block-since small" role="status">Moved: control tuning, review ` +
      `<button type="button" class="link" data-control-rail>in the lab${icon("arrow-right")}</button></p>`
    );
  if (moved.length > SHOWN) items.push(`<li class="quiet">and ${moved.length - SHOWN} more, on their rows</li>`);
  if (review) {
    items.push(
      `<li><span class="moved-what">Control tuning</span> review ` +
        `<button type="button" class="link" data-control-rail>in the lab${icon("arrow-right")}</button></li>`,
    );
  }
  for (const s of staleNow(id)) items.push(`<li class="is-stale-said">${escape(s)}</li>`);
  if (!items.length) return `<p class="block-since small quiet" role="status">Nothing downstream moved.</p>`;
  return (
    `<div class="block-since" role="status"><p class="small">What this moved, since ours</p>` +
    `<ul class="small">${items.join("")}</ul></div>`
  );
}
