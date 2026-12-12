// A unit with an array, through a day: what the sun gives, what the home takes, and what the
// battery and the grid make up between them, in kW over the hours; under it the day in kWh and
// the battery's cycles over a year. Drawn from the answer alone.

import { escape } from "../format";
import type { UnitAnswer, UnitSun } from "./types";

const W = 520;
const H = 220;
const LEFT = 34;
const RIGHT = 14;
const TOP = 24;
const BOTTOM = 28;

type Traces = UnitSun["day"]["traces"];
const SERIES: { key: "pv" | "load" | "battery" | "grid"; name: string }[] = [
  { key: "pv", name: "Sun" },
  { key: "load", name: "Home" },
  { key: "battery", name: "From the battery" },
  { key: "grid", name: "From the grid" },
];

/** A round step for an axis of this span, about five of them. */
function step(span: number): number {
  const raw = span / 5;
  const mag = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= 0.9 * raw) ?? raw;
}

/** The day's chart: each power a line of its own stroke, named under it. */
function chart(t: Traces, said: string): string {
  const shown = SERIES.filter((s) => t[s.key].some((v) => v !== 0));
  const all = shown.flatMap((s) => t[s.key]);
  const by = step(Math.max(...all, 0.1) - Math.min(...all, 0));
  const low = Math.floor(Math.min(...all, 0) / by) * by;
  const high = Math.ceil(Math.max(...all, 0.1) / by) * by;
  const x = (h: number) => LEFT + ((W - LEFT - RIGHT) * h) / 24;
  const y = (kw: number) => TOP + ((H - TOP - BOTTOM) * (high - kw)) / (high - low);
  const lines = shown
    .map((s) => {
      const d = t.hours.map((h, i) => `${i ? "L" : "M"}${x(h).toFixed(1)} ${y(t[s.key][i]).toFixed(1)}`).join("");
      return `<path class="day-line day-${s.key}" d="${d}"/>`;
    })
    .join("");
  let ticks = "";
  for (let v = low; v <= high + 1e-9; v += by)
    ticks +=
      `<path class="day-grid${Math.abs(v) < 1e-9 ? " is-nought" : ""}" d="M${LEFT} ${y(v).toFixed(1)}H${W - RIGHT}"/>` +
      `<text x="${LEFT - 6}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${Number(v.toPrecision(3))}</text>`;
  for (const h of [0, 6, 12, 18, 24]) ticks += `<text x="${x(h)}" y="${H - 8}" text-anchor="middle">${h} h</text>`;
  const keys = shown
    .map(
      (s) =>
        `<span class="day-key"><svg viewBox="0 0 24 8" aria-hidden="true"><path class="day-line day-${s.key}" ` +
        `d="M1 4H23"/></svg>${escape(s.name)}</span>`,
    )
    .join("");
  return (
    `<figure class="unit-chart day-chart"><svg class="day-svg" viewBox="0 0 ${W} ${H}" role="img" ` +
    `aria-label="${escape(said)}"><text class="day-unit" x="${LEFT - 6}" y="${TOP - 12}" text-anchor="end">kW</text>` +
    `${ticks}${lines}</svg><figcaption class="day-keys quiet">${keys}</figcaption></figure>`
  );
}

const kwh = (x: number): string => `${Number(x.toPrecision(3))} kWh`;
const pct = (x: number | null): string => (x === null ? "—" : `${Math.round(100 * x)} %`);

/** The day's section of the answer; nothing for a unit with no array. */
export function unitDay(a: UnitAnswer): string {
  const sun = a.sun;
  if (!sun) return "";
  const d = sun.day;
  const grid = !!a.unit.grid;
  const said =
    `The sun gives ${kwh(d.sun_kwh)} and the home takes ${kwh(d.load_kwh)}` +
    (grid ? `; ${kwh(d.exported_kwh)} go to the grid and ${kwh(d.imported_kwh)} come from it` : "") +
    `; ${kwh(d.lost_kwh)} are lost in the unit`;
  const cells: [string, string][] = [
    ["From the sun", kwh(d.sun_kwh)],
    ["The home takes", kwh(d.load_kwh)],
    ["Covered without the grid", pct(d.self_sufficiency)],
    ...(grid ? ([["To the grid", kwh(d.exported_kwh)]] as [string, string][]) : []),
    ["Lost in the unit", kwh(d.lost_kwh)],
  ];
  const figures = cells
    .map(([label, value]) => `<div class="day-figure"><dt>${label}</dt><dd>${value}</dd></div>`)
    .join("");
  const left =
    d.curtailed_kwh > 0.05 ? ` ${kwh(d.curtailed_kwh)} of the sun's is left unharvested: nothing can take it.` : "";
  const years =
    sun.life.years === null
      ? ""
      : `: the cells' ${sun.life.cycle_life} cycles last ${Math.round(sun.life.years)} years`;
  const into = grid ? "the battery or the grid" : "the battery";
  const below = `; under nought, power goes into ${into}`;
  const held = sun.limits.map((x) => ` ${escape(x.message)}.`).join("");
  return (
    `<section class="unit-section" aria-labelledby="unit-day"><h3 id="unit-day">A day of sun</h3>` +
    `<dl class="day-figures">${figures}</dl>${chart(d.traces, said)}` +
    `<p class="quiet">A clear day at the site${below}.${left}${held} Over a year of such days the battery makes ` +
    `${Math.round(sun.life.cycles)} full cycles${years}, counting cycles only.</p></section>`
  );
}
