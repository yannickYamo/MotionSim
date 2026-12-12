// Start from a part: once a part is on the first screen with no
// application chosen, the products it suits are ranked by its voltage class against each one's
// DC link, then its current and technology, each with one line why; "None, just this part" goes on
// with the part alone. What the part rules out is said with why, never refused. The links are read
// from what the page holds: a drive's practice card (its supply, the mains rectified) and a unit's
// usual file (its bus, or the peak of the line it makes). Nothing is asked of the engine.

import type { DeviceSummary } from "../api";
import { escape, ratio, sentence } from "../format";
import { icon } from "../icons";
import { app, draw, ui } from "../store";
import { madeUpName, ratingOf } from "./device";
import { UNIT_APPS, usualNow, usualUnit } from "../unit/journey";

/** A product the part suits, and why in one line. */
export interface Likely {
  id: string;
  name: string;
  why: string;
}

/** A product the part does not suit, and why in a few words. */
export interface Ruled {
  name: string;
  why: string;
}

/** A product as the ranking weighs it: its name, the DC links it runs on (V), and its own part. */
interface Product {
  id: string;
  name: string;
  links: number[];
  own: DeviceSummary | undefined;
}

/** The usual derating: a link at most this share of the part's rating. */
const DERATE = 0.8;
/** Far over-rated: a part over twice the class its link needs, above the low-voltage floor, whose
 *  cheapest classes (to 100 V) serve any battery under them. */
const OVER = 2;
const FLOOR = 100;

const rating = (d: DeviceSummary): string => `${d.v_max} V, ${d.i_nominal} A ${d.technology}`;
const device = (id: unknown) => app.setup.devices.find((d) => d.id === id);

/** A drive's links, from its practice card's supply: the voltages it names, the mains' rectified to
 *  their peak, and a PFC's link where the card names one. */
function driveLinks(d: DeviceSummary): number[] {
  const said = d.practice?.rows.find((r) => r.name === "Supply")?.what ?? "";
  // "48 V", and both ends of "22 to 44 V".
  const volts = [...said.matchAll(/(\d+(?:\.\d+)?)(?: to (\d+(?:\.\d+)?))? ?V\b/g)].flatMap((m) =>
    [m[1], m[2]].filter(Boolean).map(Number),
  );
  if (d.practice?.source !== "mains") return volts;
  return [...volts.map((v) => Math.round(v * Math.SQRT2)), ...(/PFC/.test(said) ? [390] : [])];
}

/** Every product to weigh: the drives, and the units whose usual file has come (asked here). */
function products(): Product[] {
  const drives = app.setup.devices
    .filter((d) => d.practice && d.use && !d.stage_part)
    .map((d) => ({ id: d.id, name: sentence(d.use ?? d.name), links: driveLinks(d), own: d }));
  const units = UNIT_APPS.flatMap((a) => {
    const u = usualNow(a.id);
    if (!u) {
      void usualUnit(a.id).then(
        () => ui.way === "part" && draw.panel(true),
        () => undefined,
      );
      return [];
    }
    // An inverter making a line needs a bus over its peak; a boost holds its own.
    const bus = Math.max(Number(u.boost?.v_bus) || 0, Math.round(u.output.v_ll * Math.SQRT2));
    return [{ id: a.id, name: a.name, links: [bus], own: device(u.inverter.device) }];
  });
  return [...drives, ...units];
}

/** How well the part's class fits a link: null where it cannot stand it or is far over-rated for
 *  it, else how far its rating is from the class the link needs (0 the closest). */
function fitOn(part: DeviceSummary, link: number): number | null {
  const need = link / DERATE;
  if (part.v_max < need) return null;
  if (part.v_max > OVER * need && part.v_max > FLOOR) return null;
  return Math.log(part.v_max / need);
}

/** Why a part does not fit a product's links: under them, or far over-rated for them. */
const ruledWhy = (part: DeviceSummary, links: number[]): string =>
  links.every((v) => part.v_max < v / DERATE) ? "its voltage is under their link's" : "far over-rated for their link";

/** The products the part suits, nearest first (at most four), and those it rules out, with why. */
export function likelyApps(part: DeviceSummary): { likely: Likely[]; out: Ruled[] } {
  const scored = products().map((p) => {
    const fits = p.links.map((v) => fitOn(part, v)).filter((f): f is number => f !== null);
    const tech = p.own && part.technology !== p.own.technology ? 0.25 : 0;
    const amps = p.own ? 0.5 * Math.abs(Math.log(part.i_nominal / p.own.i_nominal || 1)) : 0;
    return { p, d: fits.length ? Math.min(...fits) + amps + tech : null };
  });
  const likely = scored
    .filter((s): s is { p: Product; d: number } => s.d !== null)
    .sort((a, b) => a.d - b.d)
    .slice(0, 4)
    .map(({ p }) => ({ id: p.id, name: p.name, why: whyOf(part, p) }));
  const out = scored.filter((s) => s.d === null).map((s) => ({ name: s.p.name, why: ruledWhy(part, s.p.links) }));
  return { likely, out };
}

/** One line why a product suits the part: its link, and the part ours is built on beside yours. */
function whyOf(part: DeviceSummary, p: Product): string {
  const fit = p.links.filter((v) => fitOn(part, v) !== null).map(ratio);
  const link = `${fit.join(" or ")} V link`;
  const own = p.own ? rating(p.own) : "";
  if (own === rating(part)) return `${link} · yours is its class`;
  return own ? `${link} · ours: ${own}` : link;
}

/** The part brought on the first screen's "Start from a part", until it is given its application. */
export function partAlone(): DeviceSummary | undefined {
  const { state, setup } = app;
  const before = ui.partFirst;
  if (!before || ui.way !== "part") return undefined;
  // The newest part brought since the press: a part on the page before it is not this one.
  const id = [...state.added].reverse().find((d) => !before.includes(d) && state.devices.includes(d));
  return setup.devices.find((d) => d.id === id);
}

/** The card under the ways in: the applications the part suits, or the part alone. */
export function partFirstCard(): string {
  const part = partAlone();
  if (!part) return "";
  const { likely, out } = likelyApps(part);
  const row = (l: Likely) =>
    `<li><button type="button" class="part-app" data-part-app="${escape(l.id)}">` +
    `<b>${escape(l.name)}</b><span class="small quiet">${escape(l.why)}</span></button></li>`;
  const none =
    `<li><button type="button" class="part-app" data-part-app="">` +
    `<b>None, just this part</b><span class="small quiet">A drive sized from the part: the bus from its ` +
    `rating's class, the power from its current.</span></button></li>`;
  // What it rules out, grouped by why: one line each.
  const whys = [...new Set(out.map((r) => r.why))];
  const ruled = whys
    .map((why) => {
      const names = out.filter((r) => r.why === why).map((r) => r.name.toLowerCase());
      return `<p class="small quiet part-ruled">Not for ${escape(names.join(", "))}: ${escape(why)}.</p>`;
    })
    .join("");
  return (
    `<section class="part-first" aria-labelledby="part-first-h"><h3 id="part-first-h" tabindex="-1">` +
    `${icon("cpu")}What is ${escape(part.name)} for?</h3><p class="small">Ranked from its class. Pick one: ` +
    `your part stays, and what it must do is proposed around it next.</p>` +
    `<ul class="part-apps">${likely.map(row).join("")}${none}</ul>${ruled}</section>`
  );
}

/** Or one of ours: the made-up parts in a short list, one press each, which brings it and ranks it. */
export function oursList(spare: DeviceSummary[]): string {
  if (!spare.length) return "";
  // By voltage, low to high: the list reads as a scale.
  const scale = [...spare].sort((a, b) => a.v_max - b.v_max || a.i_nominal - b.i_nominal);
  const row = (d: DeviceSummary) =>
    `<li><button type="button" class="part-app" data-example="${escape(d.id)}">` +
    `<b>${madeUpName(d)}</b><span class="small quiet">${ratingOf(d)}</span></button></li>`;
  return (
    `<section class="part-ours" aria-labelledby="part-ours-h"><h3 id="part-ours-h">Or start from one of ours</h3>` +
    `<ul class="part-apps">${scale.map(row).join("")}</ul></section>`
  );
}
