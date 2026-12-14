// A power product's blocks on the design (the four energy products), in the order its power
// flows: the solar array with its tracking stage, the battery, the chargers into it, the DC/DC
// stage that holds the bus, the DC bus, the AC inverter, its filter with the home and grid or the
// outlets, the 12 V side, then the controller and the control. A product has only the blocks its
// file has stages for. Each row says what the block is made as, its state, and what it takes from
// and gives the blocks beside it; the battery and the array are judged at once on their own
// figures (unit/sources.ts), every stage with the unit's answer.

import { sentence } from "../format";
import { app } from "../store";
import { cellsSaid } from "../unit/line";
import { held, unitFinal } from "../unit/journey";
import { moduleOf } from "../unit/kinds";
import { sourcesNow } from "../unit/sources";
import type { UnitAnswer, UnitFile } from "../unit/types";
import { packOf } from "../unit/why";
import { UNIT_BLOCKS } from "./blocks";
import type { BlockId, BlockRow } from "./blocks";
import { controllerRow } from "./controller";

export const short = (v: number): string => String(Number(v.toPrecision(3)));

/** The answer for the unit as it stands, once it is final. */
export const unitAnswer = (): UnitAnswer | null => (unitFinal() ? held.answer : null);

/** The bus's voltage: what the DC/DC stage holds it at, else the pack's own. */
export const busV = (u: UnitFile): number => u.boost?.v_bus ?? packOf(u).v;

/** How the stage between the battery and the bus is made, in a word or two. */
export const DCDC_KIND: Record<string, string> = { boost: "Boost", dab: "Dual active bridge", cllc: "CLLC" };
export const dcdcKind = (u: UnitFile): string => DCDC_KIND[String(u.boost?.kind ?? "boost")] ?? "Boost";

/** The blocks this product has, in their order. */
export function unitBlocks(): BlockId[] {
  const u = app.state.unit;
  const has: Partial<Record<BlockId, boolean>> = { solar: !!u?.solar, charger: !!u?.chargers, dcdc: !!u?.boost };
  return UNIT_BLOCKS.filter((b) => (b === "aux" ? !!u?.aux : (has[b] ?? true)));
}

/** The answer's stages and the places they meet that each block is judged by. */
export const JUDGED_BY: Partial<Record<BlockId, { stages: string[]; meets: string[] }>> = {
  solar: { stages: ["solar"], meets: [] },
  battery: { stages: ["pack"], meets: [] },
  charger: { stages: ["charger"], meets: [] },
  dcdc: { stages: ["boost"], meets: [] },
  bus: { stages: [], meets: ["bus", "still", "together"] },
  inverter: { stages: ["inverter"], meets: ["heat"] },
  output: { stages: [], meets: ["backup", "grid_current", "switch_over", "start", "back"] },
  aux: { stages: ["aux"], meets: [] },
};

/** The bus's and the filter's own parts as the answer built them: judged in their blocks. */
export const BUILT: Partial<Record<BlockId, string[]>> = {
  bus: ["bus_capacitor"],
  output: ["filter_inductor", "filter_capacitor"],
};

type State = Pick<BlockRow, "tone" | "why" | "stateWord">;
const RANK = ["ok", "undecided", "caution", "fail"];

/** A block's state from the answer: the worst of its stages and of the places it meets the
 *  others, with that one's reason. Until the answer the row says so, never a blank line. */
function judged(id: BlockId): State {
  const a = unitAnswer();
  if (!a) return { tone: "soon", stateWord: "Judged with the answer" };
  const by = JUDGED_BY[id];
  const built = a.stages.flatMap((s) => s.passives ?? []).filter((p) => BUILT[id]?.includes(p.id));
  const found = [
    ...a.stages.filter((s) => by?.stages.includes(s.id)).map((s) => ({ level: s.level, said: s.said })),
    ...built.map((p) => ({ level: p.level, said: `${p.name}: ${p.said}` })),
    ...a.interactions.filter((x) => by?.meets.includes(x.id)).map((x) => ({ level: x.level, said: x.said })),
  ];
  const worst = [...found].sort((x, y) => RANK.indexOf(y.level) - RANK.indexOf(x.level))[0];
  if (!worst) return {};
  return { tone: worst.level, why: worst.level === "ok" ? "Every check holds." : worst.said };
}

/** A source's state: the answer's once there is one; before it, its own checks' (a pass on those
 *  says what it rests on, since its stage is judged with the answer). */
function sourceState(id: "battery" | "solar", u: UnitFile): State {
  if (unitAnswer()) return judged(id);
  const { found } = sourcesNow(u);
  const own = id === "battery" ? found?.pack : found?.solar;
  // Until they are in the row holds its line; a change keeps the last found until the new lands.
  // The line is as long as the one that comes, so a narrow row keeps its height when it does.
  if (!own) return { tone: "soon", stateWord: "Checking its own figures", why: "Judged whole with the answer." };
  if (own.refused) return { tone: "fail", why: `${sentence(own.refused)}.` };
  if (own.level === "ok")
    return { tone: "soon", stateWord: "Holds on its own figures", why: "Judged whole with the answer." };
  const worst = own.checks.find((c) => c.level === own.level);
  return { tone: own.level, why: worst ? `${sentence(worst.message)}.` : "" };
}

/** The array at its best, as its row and its links say it. */
function arraySaid(u: UnitFile): { said: string; gives: string } {
  const s = u.solar!;
  const count = Number(s.series) * Number(s.strings);
  const kind = moduleOf(s.module);
  const found = sourcesNow(u).found?.solar?.figures;
  const kw = found?.kw ?? (count * (kind?.w ?? 0)) / 1000;
  return {
    said: `${count} × ${kind?.w ?? ""} W ${kind?.name ?? "modules"} · ${short(kw)} kW`,
    gives: found ? `${short(found.kw)} kW at ${short(found.v_mp)} V` : `${short(kw)} kW`,
  };
}

/** What the loads take, on the output's side of the inverter. */
const outSaid = (u: UnitFile): string => `${short(u.output.v_ll)} V, ${short(u.output.f)} Hz`;

/** The rows of the sources and of what fills the pack. */
function sourceRows(u: UnitFile): Partial<Record<BlockId, BlockRow>> {
  const pack = packOf(u);
  const next: BlockId = u.boost ? "dcdc" : "bus";
  const amps = (u.load.kw * 1000) / pack.v;
  const rows: Partial<Record<BlockId, BlockRow>> = {
    battery: {
      said:
        `${Number(u.pack.series)} ${cellsSaid(u.pack.chemistry)} cells · ` +
        `${short(pack.v)} V · ${short(pack.kwh)} kWh`,
      ...sourceState("battery", u),
      takes: u.chargers ? [{ from: "charger", said: `${u.chargers.count} × ${short(Number(u.chargers.kw))} kW` }] : [],
      gives: [{ to: next, said: `${short(pack.v)} V, ${short(amps)} A` }],
    },
  };
  if (u.solar) {
    const array = arraySaid(u);
    rows.solar = { said: array.said, ...sourceState("solar", u), takes: [], gives: [{ to: "bus", said: array.gives }] };
  }
  if (u.chargers)
    rows.charger = {
      said:
        `${u.chargers.count} × ${short(Number(u.chargers.kw))} kW ` +
        `from a ${short(Number(u.chargers.inlet_kw))} kW AC point`,
      ...judged("charger"),
      takes: [],
      gives: [{ to: "battery", said: `${short(u.chargers.count * Number(u.chargers.kw))} kW` }],
    };
  return rows;
}

/** The rows of the stages on the bus, from the battery's side to the outlets. */
function stageRows(u: UnitFile): Partial<Record<BlockId, BlockRow>> {
  const pack = packOf(u);
  const bus = `${short(busV(u))} V`;
  const rows: Partial<Record<BlockId, BlockRow>> = {
    bus: {
      said: u.boost ? `Held at ${bus}` : `The pack's own voltage, about ${bus}`,
      ...judged("bus"),
      takes: [
        { from: u.boost ? "dcdc" : "battery", said: bus },
        ...(u.solar ? [{ from: "solar" as BlockId, said: arraySaid(u).gives }] : []),
      ],
      gives: [{ to: "inverter", said: bus }, ...(u.aux ? [{ to: "aux" as BlockId, said: bus }] : [])],
    },
    inverter: {
      said: `${outSaid(u)} · ${short(u.output.rated_kva)} kVA · ${short(Number(u.inverter.f_sw) / 1000)} kHz`,
      ...judged("inverter"),
      takes: [{ from: "bus", said: bus }],
      gives: [{ to: "output", said: outSaid(u) }],
    },
    output: {
      said: `${short(u.load.kw)} kW at a power factor of ${short(u.load.pf)}`,
      ...judged("output"),
      takes: [{ from: "inverter", said: `${short(u.output.rated_kva)} kVA` }],
      gives: [],
    },
  };
  if (u.boost)
    rows.dcdc = {
      said: `${dcdcKind(u)} · ${short(pack.v)} V to ${bus} · ${short(Number(u.boost.f_sw) / 1000)} kHz`,
      ...judged("dcdc"),
      takes: [{ from: "battery", said: `${short(pack.v)} V` }],
      gives: [{ to: "bus", said: bus }],
    };
  if (u.aux)
    rows.aux = {
      said: `${short(Number(u.aux.watts))} W off the bus, with a ${short(Number(u.aux.battery_ah))} Ah 12 V battery`,
      ...judged("aux"),
      takes: [{ from: "bus", said: bus }],
      gives: [{ to: "controller", said: "12 V" }],
    };
  return rows;
}

export function unitRows(): Partial<Record<BlockId, BlockRow>> {
  const u = app.state.unit!;
  const khz = `${short(Number(u.inverter.f_sw) / 1000)} kHz`;
  return {
    ...sourceRows(u),
    ...stageRows(u),
    controller: {
      ...controllerRow(),
      takes: [{ from: "inverter", said: khz }, ...(u.aux ? [{ from: "aux" as BlockId, said: "12 V" }] : [])],
      gives: [{ to: "control", said: "its timers and ADC" }],
    },
    control: {
      said: "Its controllers, exported as C with the answer",
      takes: [{ from: "controller", said: "its timers and ADC" }],
      gives: [],
    },
  };
}

/** Each block's verdict once the answer is in, as its row says it: none before, and none for a
 *  block nothing judges (the control). */
export function unitTones(): Record<string, string> {
  if (!unitAnswer()) return {};
  return Object.fromEntries(Object.entries(unitRows()).map(([id, row]) => [id, row.tone ?? ""]));
}
