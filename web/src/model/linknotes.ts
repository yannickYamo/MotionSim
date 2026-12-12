// The open door's callouts on the drawing, set by callouts.ts: each link a dot on its part, a
// leader and its words in two lines ("48 V, 33.1 A" over "← budget"), In on the left, Out on the
// right; on a board's door, the detail card's frame, the box round the board and the leader
// between them. A pointer on a callout's words or leader lights the chip in the door, and a press
// opens the other block, as the chip does. Everything here comes and goes on the door's one fade.

import { LINE_H } from "./callouts";
import type { Placed, Pt, Rect } from "./callouts";
import type { Link } from "./links3";
import { LINK_MS } from "./links3";

const NS = "http://www.w3.org/2000/svg";

/** What a pointer on a link does: lights its chip (null: none), or opens the other block. */
export interface NoteHooks {
  hover: (key: string | null) => void;
  press: (link: Link) => void;
}

/** The detail card's frame, the box round the board on the product and the leader between them. */
export interface CardFrame {
  card: Rect;
  ring: Rect;
  leader: Pt[];
}

const el = (name: string, attrs: Record<string, string>): SVGElement => {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  return e;
};

const path = (pts: Pt[]): string => pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("");

/** The overlay the figures and the links' strokes are drawn in, made once per host. */
function layer(host: HTMLElement, hooks: NoteHooks, byKey: Map<string, Link>): SVGSVGElement {
  let svg = host.querySelector<SVGSVGElement>("svg.model-links");
  if (svg) return svg;
  svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "model-links");
  svg.setAttribute("aria-hidden", "true");
  host.append(svg);
  const keyAt = (e: Event) => (e.target as Element).closest?.("[data-link-key]")?.getAttribute("data-link-key");
  svg.addEventListener("pointerover", (e) => hooks.hover(keyAt(e) ?? null));
  svg.addEventListener("pointerout", (e) => {
    const to = e.relatedTarget as Element | null;
    if (!to?.closest?.("svg.model-links [data-link-key]")) hooks.hover(null);
  });
  svg.addEventListener("click", (e) => {
    const link = byKey.get(keyAt(e) ?? "");
    if (!link) return;
    e.stopPropagation();
    hooks.press(link);
  });
  return svg;
}

const links = new WeakMap<HTMLElement, Map<string, Link>>();

/** A figure going: it fades with its link, then goes (at once under reduced motion). */
function leave(g: Element): void {
  if (g.classList.contains("is-leaving")) return;
  g.classList.add("is-leaving");
  g.removeAttribute("data-link-key");
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (still) g.remove();
  else setTimeout(() => g.remove(), LINK_MS);
}

/** A group made once per key and kept while it stays, fading in when new. */
function keep(svg: SVGSVGElement, kept: Map<string, Element>, key: string, cls: string): Element {
  let g = kept.get(key);
  kept.delete(key);
  if (!g) {
    g = el("g", { class: `${cls} is-entering`, "data-link-key": key });
    svg.append(g);
    const shown = g;
    requestAnimationFrame(() => requestAnimationFrame(() => shown.classList.remove("is-entering")));
  }
  return g;
}

/** The card's frame, the box round the board and their leader. */
function drawFrame(g: Element, f: CardFrame): void {
  const r = (b: Rect, cls: string) =>
    el("rect", { class: cls, x: `${b.x}`, y: `${b.y}`, width: `${b.w}`, height: `${b.h}` });
  g.innerHTML = "";
  g.append(r(f.card, "model-inset-card"), r(f.ring, "model-inset-ring"));
  g.append(el("path", { class: "model-inset-leader", d: path(f.leader) }));
}

/** A callout: its leader, its dot, and its lines of words on the side it stands. */
function drawCallout(g: Element, c: Placed): void {
  const end = c.side === "in";
  const b = c.box;
  g.innerHTML = "";
  g.append(
    el("path", { class: "model-link-hit", d: path(c.leader) }),
    el("path", { class: "model-link-leader", d: path(c.leader) }),
    el("circle", { class: "model-link-dot", cx: `${c.dot[0]}`, cy: `${c.dot[1]}`, r: "2.5" }),
    el("rect", { class: "model-link-box", x: `${b.x}`, y: `${b.y}`, width: `${b.w}`, height: `${b.h}` }),
  );
  const text = el("text", { class: "model-link-said", "text-anchor": end ? "end" : "start" });
  const top = b.y + b.h / 2 - ((c.lines.length - 1) * LINE_H) / 2;
  c.lines.forEach((line, i) => {
    const t = el("tspan", { x: `${end ? b.x + b.w : b.x}`, y: `${top + i * LINE_H}` });
    t.textContent = line;
    text.append(t);
  });
  g.append(text);
}

/** Draw the callouts of these links, and the card's frame where a board's door has one; `hot` the
 *  link lit. What is gone fades and goes. */
export function drawNotes(
  host: HTMLElement,
  set: Link[],
  { placed, frame, area, hot }: { placed: Placed[]; frame: CardFrame | null; area: Pt; hot: string | null },
  hooks: NoteHooks,
): void {
  const byKey = links.get(host) ?? new Map<string, Link>();
  links.set(host, byKey);
  byKey.clear();
  for (const l of set) byKey.set(l.key, l);
  const svg = layer(host, hooks, byKey);
  svg.setAttribute("width", String(area[0]));
  svg.setAttribute("height", String(area[1]));
  const kept = new Map<string, Element>();
  for (const g of svg.querySelectorAll(":scope > g[data-link-key]")) kept.set(g.getAttribute("data-link-key")!, g);
  if (frame) drawFrame(keep(svg, kept, "card", "model-inset"), frame);
  for (const c of placed) {
    const g = keep(svg, kept, c.key, "model-link");
    g.classList.toggle("is-hot", hot === c.key);
    g.classList.toggle("is-back", hot !== null && hot !== c.key);
    drawCallout(g, c);
  }
  for (const g of kept.values()) leave(g);
}

/** Light one link's figure (its chip hovered), the others stepped back. */
export function hotNote(host: HTMLElement, hot: string | null): void {
  for (const g of host.querySelectorAll("svg.model-links > g.model-link[data-link-key]")) {
    const key = g.getAttribute("data-link-key");
    g.classList.toggle("is-hot", hot === key);
    g.classList.toggle("is-back", hot !== null && hot !== key);
  }
}
