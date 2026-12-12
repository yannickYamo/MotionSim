// A trade-off chart answers the pointer and the keyboard as the event plots do: the point pointed
// at or focused lifts and shows its figures on one flag in the house's look (charts/flag.ts): its
// name, its loss and room, then how it stands against the proposed way. The flag is set clear of
// the point and of the other points, inside the plot (control/bodenotes.ts weighs the places), and
// the names it would cover are dimmed while it shows. The arrow keys move from point to point
// along the room axis, Home and End to the ends; Enter or Space takes a point (events/keys.ts). A
// point taken keeps the focus through the redraw.

import { FLAG_H, flagWidth } from "../charts/flag";
import type { Box } from "../charts/frame";
import { cost } from "../control/bodenotes";

const POINT = "svg.tradeoff .trade-point";
/** A line of the flag, from baseline to baseline, and the room over its first and under its last. */
const LINE = 15;
const PAD = 4;

const numbers = (s: string | null): number[] => (s ?? "").split(" ").map(Number);
const boxOf = (s: string | null): Box => {
  const [x, y, w, h] = numbers(s);
  return { x, y, w, h };
};
const overlap = (a: Box, b: Box): boolean => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/** Hide a chart's flag, and let its points and names rest. */
function hide(svg: Element | null): void {
  if (!svg) return;
  svg.querySelector(".trade-cursor")?.setAttribute("visibility", "hidden");
  svg.querySelectorAll(".trade-point.is-on, .trade-point.is-under").forEach((g) => {
    g.classList.remove("is-on", "is-under");
  });
}

/** Where the flag goes: of the places round the point, inside the plot, the one that covers no
 *  point (its own kept clear by a ring) and no name, by the house's cost (bodenotes.ts) with a
 *  little room round each, as near the point as that allows. */
function flagPlace(at: [number, number], size: { w: number; h: number }, plot: Box, dots: Box[], names: Box[]): Box {
  const own = { x: at[0] - 12, y: at[1] - 12, w: 24, h: 24 };
  let [best, least] = [{ x: at[0] + 14, y: at[1] - size.h - 8, ...size }, Infinity];
  // Far enough round to find a clear place on a crowded plot; the nearness keeps it by its point.
  for (let dy = -size.h - 120; dy <= 120; dy += 4) {
    for (let dx = -size.w - 160; dx <= 160; dx += 4) {
      const box = { x: at[0] + dx, y: at[1] + dy, ...size };
      if (overlap(box, own)) continue;
      const near = Math.hypot(
        Math.max(box.x - at[0], 0, at[0] - box.x - box.w),
        Math.max(box.y - at[1], 0, at[1] - box.y - box.h),
      );
      const c = cost(box, { plot, curves: [], uprights: [], taken: [...dots, ...names] }, 4) + near;
      if (c < least) [best, least] = [box, c];
    }
  }
  return best;
}

/** Show a point's flag, and dim the names under it. */
export function showFlags(g: Element): void {
  const svg = g.closest("svg.tradeoff");
  const flag = svg?.querySelector(".trade-cursor");
  if (!svg || !flag) return;
  hide(svg);
  let lines: string[] = [];
  try {
    lines = JSON.parse(g.getAttribute("data-flag") ?? "[]") as string[];
  } catch {
    return;
  }
  const [x, y] = numbers(g.getAttribute("data-at"));
  const others = [...svg.querySelectorAll(".trade-point")].filter((o) => o !== g);
  const dots = others.map((o) => {
    const [ox, oy] = numbers(o.getAttribute("data-at"));
    return { x: ox - 8, y: oy - 8, w: 16, h: 16 };
  });
  const names = others.map((o) => boxOf(o.getAttribute("data-name")));
  const size = { w: Math.max(...lines.map(flagWidth)), h: lines.length * LINE + 2 * PAD - (LINE - FLAG_H) };
  // The flag may rise over the plot's top margin and into its right one (never over the axes'
  // figures nor the loss axis's title) when the plot itself has no clear place.
  const plot = boxOf(svg.getAttribute("data-box"));
  const vw = numbers(svg.getAttribute("viewBox"))[2] || plot.x + plot.w;
  const room = { x: plot.x, y: 2, w: vw - plot.x - 2, h: plot.y + plot.h - 2 };
  const title = { x: 0, y: 0, w: plot.x + 90, h: plot.y - 4 };
  const at = flagPlace([x, y], size, room, dots, [...names, title]);
  flag.setAttribute("transform", `translate(${at.x.toFixed(1)} ${at.y.toFixed(1)})`);
  flag.querySelector("rect")?.setAttribute("width", size.w.toFixed(1));
  flag.querySelector("rect")?.setAttribute("height", size.h.toFixed(1));
  [...flag.querySelectorAll("text")].forEach((t, k) => {
    t.textContent = lines[k] ?? "";
  });
  others.forEach((o, k) => o.classList.toggle("is-under", overlap(at, names[k])));
  flag.setAttribute("visibility", "inherit");
  g.classList.add("is-on");
}

/** The points of a chart in their order along its room axis, then up its loss axis. */
function inOrder(svg: Element): HTMLElement[] {
  const all = [...svg.querySelectorAll<HTMLElement>(".trade-point[tabindex]")];
  const at = (g: Element) => numbers(g.getAttribute("data-at"));
  return all.sort((a, b) => at(a)[0] - at(b)[0] || at(b)[1] - at(a)[1]);
}

/** An arrow, Home or End on a point moves to another point of its chart. */
function movePoint(e: KeyboardEvent): boolean {
  const g = (e.target as Element | null)?.closest?.(POINT);
  const svg = g?.closest("svg.tradeoff");
  if (!g || !svg) return false;
  const all = inOrder(svg);
  const k = all.indexOf(g as HTMLElement);
  const to =
    e.key === "ArrowRight" || e.key === "ArrowDown"
      ? Math.min(k + 1, all.length - 1)
      : e.key === "ArrowLeft" || e.key === "ArrowUp"
        ? Math.max(k - 1, 0)
        : e.key === "Home"
          ? 0
          : e.key === "End"
            ? all.length - 1
            : null;
  if (to === null) return false;
  e.preventDefault();
  // The chart's one tab stop moves with the keyboard (roving tabindex).
  all.forEach((p, i) => p.setAttribute("tabindex", i === to ? "0" : "-1"));
  all[to]?.focus();
  return true;
}

/** What a point is pressed by, as a selector: its own data, none of its drawing's. */
function pressOf(g: Element): string {
  const own = [...g.attributes].filter(
    (a) => a.name.startsWith("data-") && a.name !== "data-at" && a.name !== "data-flag",
  );
  return own.map((a) => `[${a.name}="${CSS.escape(a.value)}"]`).join("");
}

/** A point pressed: once the chart is drawn again, the focus is given back to the same way. */
function keepFocus(e: Event): void {
  const g = (e.target as Element | null)?.closest?.(`${POINT}[role="button"]`);
  if (!g) return;
  const sel = pressOf(g);
  if (!sel) return;
  const back = () => {
    const now = document.activeElement;
    if (now && now !== document.body && now.isConnected) return;
    document.querySelector<HTMLElement>(`${POINT}${sel}`)?.focus();
  };
  for (const ms of [0, 250, 1000]) setTimeout(back, ms);
}

let wired = false;

/** Listen once, on the document: a chart drawn again answers as the one before it did. */
export function wireTradeFlags(): void {
  if (wired || typeof document === "undefined") return;
  wired = true;
  const point = (e: Event) => (e.target as Element | null)?.closest?.(POINT) ?? null;
  document.addEventListener("pointerover", (e) => {
    // A touch does not raise the flag (as on the other plots, DESIGN "Charts"): a tap takes the way.
    const g = e.pointerType === "touch" ? null : point(e);
    if (g) showFlags(g);
  });
  document.addEventListener("pointerout", (e) => {
    const g = point(e);
    if (!g || g.contains(e.relatedTarget as Node | null)) return;
    const held = document.activeElement?.closest?.(POINT);
    if (held && held.closest("svg") === g.closest("svg")) showFlags(held);
    else hide(g.closest("svg"));
  });
  document.addEventListener("focusin", (e) => {
    const g = point(e);
    if (g) showFlags(g);
  });
  document.addEventListener("focusout", (e) => {
    const g = point(e);
    if (g && !g.closest("svg")?.contains(e.relatedTarget as Node | null)) hide(g.closest("svg"));
  });
  document.addEventListener("keydown", (e) => {
    // Escape puts the flag away without moving the pointer or the focus (WCAG 1.4.13).
    if (e.key === "Escape") hide((e.target as Element | null)?.closest?.("svg.tradeoff") ?? null);
    else movePoint(e);
  });
  document.addEventListener("click", keepFocus, true);
}
