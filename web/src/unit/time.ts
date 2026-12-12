// The unit through time, a press away: the bus stage holding its bus through a step to the full
// load from a nearly empty, cold pack, the output through a step of its load and a motor
// started across the line, the 12 V supply through a step of its load and a charger starting
// into a nearly empty pack. Drawn with the page's own chart helpers.

import { send } from "../api/transport";
import { escape } from "../format";
import { FULL } from "../charts/frame";
import { timePlot } from "../control/plots";
import type { UnitControl, UnitFile, UnitRun } from "./types";
import { timeKept as kept } from "./journey";
import { app } from "../store";

const SPIN = `<span class="spinner" aria-hidden="true"></span>`;
const pct = (x: unknown) => (typeof x === "number" ? `${Math.round(100 * x)} %` : "—");
const secs = (x: unknown): string => {
  if (typeof x !== "number") return "—";
  if (x < 1e-3) return "under a millisecond";
  return x < 0.01 ? `${(1e3 * x).toFixed(1)} ms` : x < 0.1 ? `${(1e3 * x).toFixed(0)} ms` : `${x.toFixed(2)} s`;
};

/** One run's first trace on its own axes (its first two, where they share a unit), with a
 *  sentence of its figures under it. */
function chart(run: UnitRun, title: string, under: string, both = false): string {
  const t = run.traces.t;
  const [n, y] = [run.traces.names, run.traces.y];
  const traces = [{ name: n[0], values: y[0], cls: "s1" }];
  if (both) traces.push({ name: n[1], values: y[1], cls: "s2" });
  const { svg } = timePlot({
    title,
    yLabel: both ? run.traces.units[0] : `${n[0]}, ${run.traces.units[0]}`,
    t,
    traces,
    from: t[0],
    to: t[t.length - 1],
  });
  return `<figure class="unit-chart">${svg}<figcaption class="quiet">${escape(under)}</figcaption></figure>`;
}

/** The 12 V supply's and a charger's runs, where the unit has them. */
function ownCharts(ran: UnitControl): string[] {
  const parts: string[] = [];
  for (const [what, title] of [
    [ran.aux, "The 12 V side"],
    [ran.charger, "A charger"],
  ] as const) {
    if (what && "refused" in what) {
      parts.push(`<p class="fault">${title} does not hold through time: ${escape(what.refused)}</p>`);
    }
  }
  if (ran.aux && !("refused" in ran.aux)) {
    const f = ran.aux.figures;
    parts.push(
      chart(
        ran.aux,
        "The 12 V side through a step of its load",
        `Held at ${f.v_ref} V: it dips ${pct(f.dip)} and settles in ${secs(f.settle)}.`,
      ),
    );
  }
  if (ran.charger && !("refused" in ran.charger)) {
    const f = ran.charger.figures;
    parts.push(
      chart(
        ran.charger,
        "A charger starting into a nearly empty pack",
        `It charges at ${Number(f.i_final).toFixed(1)} A, held there in ${secs(f.i_settle)}.`,
      ),
    );
  }
  return parts;
}

/** Every stage at once on the one bus: the fight over it, the bus beside the output it makes. */
function togetherChart(run: UnitRun): string {
  const f = run.figures;
  const back = typeof f.settle === "number" ? ` and is back within 1 % in ${secs(f.settle)}` : "";
  const held = f.ok
    ? "; every stage stays within its limits"
    : "; a stage leaves its limits: the answer says which, with its fix";
  return chart(
    run,
    "Every stage at once on the one bus",
    `The bus, drawn solid, dips to ${Number(f.v_min).toFixed(0)} V${back}; the output's line voltage is dashed` +
      `${held}.`,
    true,
  );
}

/** What the output's two halves of the bus do through the run, on three-level legs. */
const halves = (n: UnitControl["inverter"]["neutral"]): string =>
  n
    ? ` Its two halves of the bus stay within ${n.most.toFixed(1)} V of their share on average ` +
      `(${n.band.toFixed(0)} V allowed)${n.balanced ? "" : ", and do not come back"}.`
    : "";

/** Ask for every stage's run and draw them where the press was. */
export async function throughTime(unit: UnitFile): Promise<void> {
  const host = document.querySelector<HTMLElement>("#unit-time");
  if (!host) return;
  const key = JSON.stringify(unit);
  // While they run, an empty frame of the charts' own size holds each one's place.
  const svg = `<svg class="chart" viewBox="${FULL.view}" aria-hidden="true"></svg>`;
  const empty = `<figure class="unit-chart">${svg}</figure>`;
  const held = [true, unit.boost, true, unit.aux, unit.chargers].map((s) => (s ? empty : "")).join("");
  host.innerHTML =
    `<p class="waiting" role="status">${SPIN}Running each stage through time.</p>` +
    `<div class="unit-charts">${held}</div>`;
  try {
    const ran = await send<UnitControl>("/api/unit/control", unit);
    const parts: string[] = ran.together ? [togetherChart(ran.together)] : [];
    if (ran.boost) {
      const f = ran.boost.figures;
      parts.push(
        chart(
          ran.boost,
          "The bus through a step to the full load",
          `Held at ${f.v_ref} V: it dips to ${Number(f.v_min).toFixed(0)} V and settles in ${secs(f.settle)}; ` +
            `the pack gives ${Number(f.i_peak).toFixed(0)} A at most.`,
        ),
      );
    }
    const g = ran.inverter.figures;
    const motor =
      g.started === null ? "" : g.started ? ` The motor runs up in ${secs(g.start_time)}.` : " The motor stalls.";
    parts.push(
      chart(
        ran.inverter,
        "The output through a step and a motor's start",
        `The deepest dip is ${pct(g.dip)}, back within 5 % in ${secs(g.recover)}; the current is held at ` +
          `${Number(g.i_limit).toFixed(0)} A.${motor}${halves(ran.inverter.neutral)}`,
      ),
    );
    parts.push(...ownCharts(ran));
    put(key, `<div class="unit-charts">${parts.join("")}</div>`);
  } catch (e) {
    put(key, `<p class="fault" role="alert">${escape(e instanceof Error ? e.message : String(e))}</p>`);
  }
}

/** A run kept for the unit it was run for, and drawn only while the page shows that unit: a run
 *  of a unit changed since never writes into the newer answer. */
function put(key: string, html: string): void {
  Object.assign(kept, { key, html });
  const now = document.querySelector<HTMLElement>("#unit-time");
  if (now && JSON.stringify(app.state.unit) === key) now.innerHTML = html;
}
