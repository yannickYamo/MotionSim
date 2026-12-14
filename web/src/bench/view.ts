// The bench day twinned, at the head of the lab plan: what would fail on this bench and the one
// press that clears it, the bench's few figures that matter (set in place), and each test in the
// order it is run with its trace as the scope will show it beside the ideal, its band, its stops
// and the firmware's mode. The script of the run is one press away. Drawn with the lab's charts.

import type { BenchFail, BenchItem, BenchPlan, BenchStop, BenchTest, BenchTrace } from "../api";
import { escape, sentence, sig } from "../format";
import { timePlot } from "../control/plots";
import { icon } from "../icons";
import { res } from "../store";
import { recRow, waiting, whenAnswered } from "../views/html";
import "./bench.css";

/** The figures of each kind the page lets the user set: the few a bench day turns on. */
export const KEY: Record<string, string[]> = {
  supply: ["i_limit", "r_out"],
  battery: ["i_max"],
  dyno: ["torque", "speed_bw", "torque_rise"],
  eload: ["slew", "i_max"],
  grid: ["va"],
  mains: ["va"],
  vprobe: ["bw"],
  iprobe: ["range", "delay"],
  scope: ["bw", "rate"],
};

const cap = (s: string): string => s[0].toUpperCase() + s.slice(1);

/** The press that clears a failure: the figure set, in the fix's own words. */
export function fixPress(f: BenchFail): string {
  if (!f.set) return `${escape(sentence(f.fix))}.`;
  const [[key, value]] = Object.entries(f.set);
  return `<button type="button" class="link" data-bench-use="${escape(key)}=${value}">${escape(cap(f.fix))}</button>`;
}

/** One figure, set in place: shown in its own unit, sent in SI. */
function figureBox(item: BenchItem, name: string): string {
  const f = item.figures.find((x) => x.name === name);
  if (!f) return "";
  const key = `${item.id}.${f.name}`;
  const shown = Number(sig(f.value / f.factor, 4));
  const own = f.given ? ` <span class="quiet">(yours)</span>` : "";
  return (
    `<label class="bench-figure">${escape(f.label)} <input type="number" inputmode="decimal" step="any" min="0" ` +
    `data-bench-figure="${escape(key)}" data-factor="${f.factor}" value="${shown}" aria-label="${escape(
      `${item.name}, ${f.label}, ${f.shown}`,
    )}"><span class="unit">${escape(f.shown)}</span>${own}</label>`
  );
}

/** The bench, one line an item, its figures that matter set in place. */
export function equipmentLines(items: BenchItem[]): string {
  const rows = items.map((it) => {
    const boxes = (KEY[it.kind] ?? []).map((n) => figureBox(it, n)).join("");
    return `<li><b>${escape(cap(it.name))}</b> <span class="quiet">${escape(it.use)}</span> ${boxes}</li>`;
  });
  return `<ul class="plain small bench-items">${rows.join("")}</ul>`;
}

/** The trace as the scope shows it, beside the ideal, between its band's edges. */
export function traceChart(tr: BenchTrace, title: string): string {
  const t = [...tr.t, ...tr.scope_t];
  const { svg } = timePlot({
    title,
    yLabel: `${tr.quantity}, ${tr.unit}`,
    t: tr.t,
    traces: [
      { name: "band, low", values: tr.low, t: tr.low_t, cls: "s4" },
      { name: "band, high", values: tr.high, t: tr.high_t, cls: "s4" },
      { name: "ideal", values: tr.ideal, t: tr.t, cls: "s3" },
      { name: "as the scope shows it", values: tr.scope, t: tr.scope_t, cls: "s1" },
    ],
    from: Math.min(...t),
    to: Math.max(...t),
  });
  const key =
    `<span class="key line s1"></span> as the scope shows it, peak ${sig(tr.scope_peak)} ${escape(tr.unit)} · ` +
    `<span class="key line s3"></span> ideal, peak ${sig(tr.ideal_peak)} ${escape(tr.unit)} · ` +
    `<span class="key line s4"></span> band: ${escape(tr.band_from)}`;
  return `<figure class="bench-chart">${svg}<figcaption class="quiet small series-legend">${key}</figcaption></figure>`;
}

/** The map's points: efficiency at each speed and torque, with its band. */
function pointsTable(test: BenchTest): string {
  const rows = test.points.map(
    (p) =>
      `<tr><td>${sig(p.rpm)} rpm</td><td>${sig(p.torque)} N·m</td>` +
      `<td>${sig(100 * p.efficiency)} %</td><td>${sig(100 * p.low)} to ${sig(100 * p.high)} %</td></tr>`,
  );
  return (
    `<table class="bench-points small"><thead><tr><th>Speed</th><th>Torque</th><th>Efficiency</th>` +
    `<th>Band</th></tr></thead><tbody>${rows.join("")}</tbody></table>`
  );
}

const said = (label: string, text: string): string => `<b>${label}</b> ${escape(sentence(text))}.`;

/** A stop as the bench reads it: "Stop if …" said once, whatever the engine's words begin with. */
function stopLine(s: BenchStop): string {
  const rest = s.said.replace(/^stop\s+/i, "");
  return rest === s.said ? said("Stop:", s.said) : `<b>Stop</b> ${escape(rest)}.`;
}

/** One test as a row: its status in a word, and opened, everything the bench needs of it. A test
 *  the twin could not run is never said to pass: its word is "not twinned", whatever its equipment. */
export function testRow(test: BenchTest, n: number): string {
  const failed = test.fails.map((f) => `<b>Fails.</b> ${escape(sentence(f.said))}. ${fixPress(f)}`);
  // A test the twin could not run: why, what would let it be twinned, and what its equipment
  // fails on the set-up alone.
  const why = test.setup.settings.map((s) => escape(sentence(s.replace(/^not twinned:\s*/i, "")))).join(". ");
  if (test.untwinned) {
    const lines = [`<b>Not twinned.</b> ${why}.`, ...failed];
    return recRow(`bench-${test.id}`, `${n}. ${escape(test.title)}`, "not twinned", lines);
  }
  const lines = [
    ...failed,
    ...(test.trace ? [traceChart(test.trace, test.title)] : []),
    ...(test.points.length ? [pointsTable(test)] : []),
    said("Firmware", test.mode.id ? `${test.mode.id}: ${test.mode.said}` : test.mode.said),
    ...test.setup.settings.map((s) => said("Set", s)),
    ...test.setup.connections.map((s) => said("Connect", s)),
    ...test.stops.map(stopLine),
  ];
  const word = test.fails.length ? `fails on this bench (${test.fails.length})` : "passes on this bench";
  return recRow(`bench-${test.id}`, `${n}. ${escape(test.title)}`, word, lines, test.fails.length ? " is-fail" : "");
}

/** The answer first: how many would fail, and the first one's fix in one press. */
export function benchLead(plan: BenchPlan): string {
  const first = plan.fails[0];
  const act = first ? `<p class="small"><b>First:</b> ${escape(sentence(first.said))}. ${fixPress(first)}</p>` : "";
  const press = `${icon("download")}Take the bench script`;
  const take = `<p><button type="button" class="ghost" data-bench-script>${press}</button></p>`;
  return `<p><b>${escape(plan.lead)}</b></p>${act}${take}`;
}

const WORDS = "Rehearsing your first bench day.";

/** The bench day drawn; `stale` while it runs again on a figure just set (its last plan kept in
 *  place, marked stale, with the wait above it). */
function drawn(plan: BenchPlan, stale = ""): string {
  const rows = plan.tests.map((t, k) => testRow(t, k + 1)).join("");
  const head = `<h4 class="bench-head">The bench day, twinned on your bench</h4>`;
  const note = `<p class="quiet small">${escape(plan.note)}</p>`;
  const cls = stale ? ' class="bench is-stale" aria-busy="true"' : ' class="bench"';
  return `<div${cls}>${head}${stale}${benchLead(plan)}${equipmentLines(plan.equipment)}${rows}${note}</div>`;
}

export function benchSection(): string {
  const was = res.benchWas;
  if (was && (res.loading.has("benchplan") || res.bench === null)) {
    return drawn(was, waiting(WORDS, res.started.get("benchplan")));
  }
  return whenAnswered<BenchPlan>("benchplan", res.bench, WORDS, (plan) => drawn(plan));
}
