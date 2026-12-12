// The battery power unit drawn as its power path, in the standard symbols: the cells, each
// converter a square parted by a diagonal with what it takes and what it gives (= for DC, ~
// for AC), the bus between them, and the outlets. It is the result: power runs along the
// wires the way it flows, each converter warms towards orange as its junction heats, and its
// loss is written beside it. A stage that fails or asks for a change carries its icon and word.

import { escape } from "../format";
import { icon } from "../icons";
import type { UnitAnswer, UnitFile, UnitStage } from "./types";

const W = 760;
const H = 330;
const BUS_Y = 150;
const SIZE = 64;

/** How far a stage's junction has come towards its rating, from the air's temperature: 0 to 1. */
function warmth(s: UnitStage | undefined, air: number): number {
  if (!s?.tj_peak || !s.tj_max) return 0;
  return Math.max(0, Math.min(1, (s.tj_peak - air) / (s.tj_max - air)));
}

/** A converter: a square parted by a diagonal, what it takes at top left, what it gives at
 *  bottom right. */
function converter(x: number, y: number, ends: string, s: UnitStage | undefined, air: number, id = ""): string {
  const [from, to] = ends;
  // The chargers do not run while the unit delivers: drawn cold, their figures said "charging".
  const heat = s?.id === "charger" ? 0 : warmth(s, air);
  const mark = (t: string, cx: number, cy: number) =>
    t === "~"
      ? `<path class="mark" d="M${cx - 9} ${cy} q4.5 -7 9 0 t9 0"/>`
      : `<path class="mark" d="M${cx - 9} ${cy - 3}h18M${cx - 9} ${cy + 3}h18"/>`;
  return (
    `<g class="stage-block" data-stage="${s?.id ?? id}" style="--heat:${heat.toFixed(3)}">` +
    `<rect class="heat" x="${x - 6}" y="${y - 6}" width="${SIZE + 12}" height="${SIZE + 12}" rx="10"/>` +
    `<rect class="body" x="${x}" y="${y}" width="${SIZE}" height="${SIZE}" rx="2"/>` +
    `<path class="mark" d="M${x + SIZE} ${y}L${x} ${y + SIZE}"/>` +
    mark(from, x + 18, y + 18) +
    mark(to, x + SIZE - 18, y + SIZE - 18) +
    `</g>`
  );
}

/** The words a stage short of a pass carries on the drawing, as well as its colour. */
const MARK: Record<string, string> = { fail: " · ruled out", caution: " · needs a change" };

/** What is written under a stage: its name, and its loss where it is worked out. */
function label(x: number, y: number, name: string, s: UnitStage | undefined, extra = ""): string {
  const lost =
    s?.id === "charger" && s.efficiency
      ? `${(100 * s.efficiency).toFixed(1)} % charging`
      : s && s.loss > 0
        ? `${Math.round(s.loss)} W lost`
        : extra;
  // A bus too low is the bus's, drawn on it, not the cells'.
  const own = s?.checks.filter((c) => c.topic !== "bus") ?? [];
  const level = own.some((c) => c.level === "fail") ? "fail" : own.some((c) => c.level === "caution") ? "caution" : "";
  const off = level ? ` ${level}` : "";
  return (
    // A stage short of a pass says so in words beside its colour.
    `<text class="name${off}" x="${x}" y="${y}" text-anchor="middle">${escape(name)}${MARK[level] ?? ""}</text>` +
    (lost ? `<text class="figure-sm" x="${x}" y="${y + 16}" text-anchor="middle">${escape(lost)}</text>` : "")
  );
}

/** The cells: a battery's plates, long and short, three cells drawn for many. */
function battery(x: number, y: number): string {
  const plates = [0, 14, 28]
    .map((d) => `<path class="mark" d="M${x + d} ${y - 18}v36M${x + d + 7} ${y - 10}v20"/>`)
    .join("");
  return `<g class="cells">${plates}</g>`;
}

/** A wire, with power running along it the way it flows while the unit runs. */
const wire = (d: string, flows = true) => `<path class="wire${flows ? " flows" : ""}" d="${d}"/>`;

/** The bus stage named as it is made: a boost, or bridges taken from its chart. */
const busStageName = (kind?: unknown) => (kind === "dab" ? "DAB" : kind === "cllc" ? "CLLC" : "boost");

/** The whole unit on one plate: from its answer once it has one, else from its file alone,
 *  each stage drawn cold and unjudged. */
export function unitPlate(a: UnitAnswer | null, file?: UnitFile): string {
  const u = a?.unit ?? file!;
  const by = new Map((a?.stages ?? []).map((s) => [s.id, s]));
  const air = u.air.rated;
  const hasBoost = !!u.boost;
  const xs = { cells: 70, boost: 220, inv: 430, out: 640 };
  const top = BUS_Y - SIZE / 2;
  const parts: string[] = [];
  // The cells, and the boost or the wire that stands for it.
  parts.push(battery(xs.cells, BUS_Y));
  const energy = a ? `${a.figures.energy_kwh.toFixed(0)} kWh` : `${String(u.pack.capacity)} Ah`;
  parts.push(label(xs.cells + 14, BUS_Y + 44, "battery", by.get("pack"), energy));
  if (hasBoost) {
    parts.push(wire(`M${xs.cells + 36} ${BUS_Y}H${xs.boost}`));
    parts.push(converter(xs.boost, top, "==", by.get("boost"), air, "boost"));
    parts.push(label(xs.boost + SIZE / 2, top + SIZE + 22, busStageName(u.boost?.kind), by.get("boost")));
    parts.push(wire(`M${xs.boost + SIZE} ${BUS_Y}H${xs.inv}`));
  } else {
    parts.push(wire(`M${xs.cells + 36} ${BUS_Y}H${xs.inv}`));
  }
  // The bus, named with what it is held at.
  const busX = hasBoost ? (xs.boost + SIZE + xs.inv) / 2 : (xs.cells + 36 + xs.inv) / 2;
  const low = !!a?.interactions.some((x) => x.id === "bus" && x.level === "fail");
  const busV = u.boost ? `${u.boost.v_bus} V bus` : low ? "the pack's voltage: too low" : "the pack's voltage";
  parts.push(
    `<text class="tag${low ? " fail" : ""}" x="${busX}" y="${BUS_Y - 10}" text-anchor="middle">${escape(busV)}</text>`,
  );
  // The inverter and the outlets.
  parts.push(converter(xs.inv, top, "=~", by.get("inverter"), air, "inverter"));
  parts.push(label(xs.inv + SIZE / 2, top + SIZE + 22, "inverter", by.get("inverter")));
  parts.push(wire(`M${xs.inv + SIZE} ${BUS_Y}H${xs.out}`));
  parts.push(
    `<g class="outlet"><circle cx="${xs.out + 18}" cy="${BUS_Y}" r="18"/>` +
      `<path class="mark" d="M${xs.out + 9} ${BUS_Y} q4.5 -7 9 0 t9 0"/></g>`,
  );
  parts.push(
    label(
      xs.out + 18,
      BUS_Y + 44,
      `${u.output.v_ll} V ${u.output.f} Hz`,
      undefined,
      `${a?.figures.kw ?? u.load.kw} kW`,
    ),
  );
  parts.push(...tapsOf(u, a, by, hasBoost));
  return (
    `<svg class="schematic unit-drawing" viewBox="0 0 ${W} ${H}" role="img" aria-label="${escape(drawn(u))}">` +
    parts.join("") +
    `</svg>`
  );
}

/** The drawing in words. */
function drawn(u: UnitFile): string {
  const tapped = [u.solar ? "the solar array" : "", u.aux ? "the 12 V supply" : "", u.chargers ? "the chargers" : ""];
  const also = tapped.filter(Boolean).join(" and ");
  return (
    `The unit's power path: the battery, ${u.boost ? `a boost holding the bus at ${u.boost.v_bus} V, ` : ""}` +
    `the inverter making ${u.output.v_ll} V at ${u.output.f} Hz${also ? `, ${also}` : ""}.`
  );
}

/** What taps the run: the array onto the bus, the 12 V supply off it, and the chargers into the cells. */
function tapsOf(u: UnitFile, a: UnitAnswer | null, by: Map<string, UnitStage>, hasBoost: boolean): string[] {
  const parts: string[] = [];
  const air = u.air.rated;
  const cells = 70;
  // The array, through its own stage, onto the bus from above.
  if (u.solar && (!a || by.get("solar"))) {
    const x = 368;
    const modules = Number(u.solar.series) * Number(u.solar.strings);
    parts.push(
      `<g class="sun" transform="translate(${x - 26} 42)"><circle class="mark" r="7"/><path class="mark" ` +
        `d="M0-14v-4M0 18v-4M-18 0h4M14 0h4M-12.7-12.7l2.8 2.8M9.9 9.9l2.8 2.8M-12.7 12.7l2.8-2.8M9.9-9.9l2.8-2.8"/>` +
        `</g>`,
    );
    parts.push(converter(x, 10, "==", by.get("solar"), air, "solar"));
    parts.push(wire(`M${x + SIZE / 2} ${10 + SIZE}V${BUS_Y}`));
    parts.push(label(x + SIZE + 60, 36, `${modules} modules`, by.get("solar")));
  }
  // The 12 V supply, off the bus.
  if (u.aux && (!a || by.get("aux"))) {
    const x = hasBoost ? 330 : 300;
    parts.push(wire(`M${x + SIZE / 2} ${BUS_Y}V${BUS_Y + 70}`));
    parts.push(converter(x, BUS_Y + 70, "==", by.get("aux"), air, "aux"));
    parts.push(label(x + SIZE + 46, BUS_Y + 106, "12 V supply", by.get("aux")));
  }
  // The chargers, from the AC point into the cells, and the DC fast inlet.
  if (u.chargers && (!a || by.get("charger"))) {
    parts.push(converter(cells - 24, 10, "~=", by.get("charger"), air, "charger"));
    parts.push(wire(`M${cells + 8} ${10 + SIZE}V${BUS_Y - 18}`, false));
    parts.push(label(cells + 110, 36, `${u.chargers.count} chargers`, by.get("charger")));
  }
  return parts;
}

/** A stage's status where it is not a pass: its icon and its word, never colour alone. */
export const stageMark = (s: UnitStage): string =>
  s.level === "ok"
    ? ""
    : `<span class="tone-${s.level}">${icon(s.level === "fail" ? "circle-x" : "alert-triangle")}${s.level}</span>`;
