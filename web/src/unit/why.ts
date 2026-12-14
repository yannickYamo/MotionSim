// What a power product's file gives its stages' "so what" (sowhat.ts): every figure a sentence may
// name and every fact it may rest on, from the unit as it stands. Nothing here waits on an answer.

import { counted, soWhat } from "../sowhat";
import type { Known } from "../sowhat";
import { app } from "../store";
import { times, written } from "../views/whyfigures";
import { cellOf, moduleW } from "./kinds";
import { cellsSaid } from "./line";
import type { UnitFile } from "./types";

type Filled = Record<string, string | null>;

const fig = (v: unknown, unit: string): string | null =>
  typeof v === "number" && Number.isFinite(v) && v > 0 ? `${written(v)} ${unit}` : null;

/** A power given in watts, in kW from a thousand up. */
const kw = (w: number): string | null => (w >= 1000 ? fig(w / 1000, "kW") : fig(w, "W"));

/** Hours as a sentence says them: "5.12 hours", or minutes under an hour. */
const hours = (h: number): string | null =>
  !(h > 0) || !Number.isFinite(h) ? null : h < 1 ? `${written(h * 60)} minutes` : `${written(h)} hours`;

/** The pack's voltage (V) and energy (kWh), from its cells. */
export function packOf(u: UnitFile): { v: number; kwh: number } {
  const v = Number(u.pack.series) * (cellOf(u.pack.chemistry)?.v ?? 3.6);
  return { v, kwh: (v * (Number(u.pack.capacity) || 50)) / 1000 };
}

/** The pack and the bus it feeds. */
function packSlots(u: UnitFile): Filled {
  const p = u.pack;
  const { v, kwh } = packOf(u);
  const bus = u.boost?.v_bus ?? v;
  return {
    cells: String(Number(p.series)),
    chem: cellsSaid(p.chemistry),
    kwh: fig(kwh, "kWh"),
    pack_v: fig(v, "V"),
    i_out: fig(p.i_discharge, "A"),
    i_in: fig(p.i_charge, "A"),
    pack_kw: fig((v * Number(p.i_discharge)) / 1000, "kW"),
    bus_v: fig(bus, "V"),
    boost_x: v > 0 ? times(bus / v) : null,
    phases: u.boost ? counted(Number(u.boost.phases) || 1) : null,
    i_full: fig((u.output.rated_kva * 1000) / v, "A"),
    run_h: hours(kwh / u.load.kw),
  };
}

/** The output, its loads, the home and the grid. */
function outputSlots(u: UnitFile): Filled {
  const { output: out, load, home, grid } = u;
  return {
    v_ll: fig(out.v_ll, "V"),
    need_v: fig(out.v_ll * Math.SQRT2, "V"),
    hz: fig(out.f, "Hz"),
    kva: fig(out.rated_kva, "kVA"),
    load_kw: fig(load.kw, "kW"),
    load_kva: fig(load.kw / load.pf, "kVA"),
    pf: load.pf > 0 ? String(Number(load.pf.toPrecision(3))) : null,
    motor_kw: fig(load.motor_kw, "kW"),
    back_kw: fig(load.back_kw, "kW"),
    home_kwh: fig(Number(home?.kwh), "kWh"),
    export_kw: fig(grid?.export_kw, "kW"),
    backup_kw: fig(grid?.backup_kw, "kW"),
    outage_h: hours(Number(grid?.outage_hours)),
  };
}

/** What taps the bus and the pack: the array, the chargers, the 12 V side. */
function tapSlots(u: UnitFile): Filled {
  const { solar: s, chargers: c, aux: a } = u;
  const count = Number(s?.series) * Number(s?.strings);
  const each = moduleW(s?.module);
  const strings = Number(s?.strings);
  return {
    modules: s ? counted(count) : null,
    module_w: fig(each, "W"),
    array_kw: fig((count * each) / 1000, "kW"),
    strings: s ? `${counted(strings)} string${strings === 1 ? "" : "s"}` : null,
    chargers: c ? counted(Number(c.count)) : null,
    charger_kw: fig(c?.kw, "kW"),
    inlet_kw: fig(c?.inlet_kw, "kW"),
    fast_kw: fig(c?.dc_fast_kw, "kW"),
    aux_w: kw(Number(a?.watts)),
    aux_ah: fig(a?.battery_ah, "Ah"),
  };
}

/** The stage that holds the bus, as a sentence names it by the way it is made. */
const DCDC: Record<string, string> = { boost: "boost", dab: "dual active bridge", cllc: "CLLC stage" };
const dcdcKind = (u: UnitFile): string | null => (u.boost ? String(u.boost.kind ?? "boost") : null);

/** What each stage switches at, and the bus stage's name. */
const rateSlots = (u: UnitFile): Filled => ({
  dcdc: DCDC[dcdcKind(u) ?? ""] ?? null,
  inv_khz: fig(Number(u.inverter.f_sw) / 1000, "kHz"),
  boost_khz: fig(Number(u.boost?.f_sw) / 1000, "kHz"),
});

/** Everything known of the unit, for its stages' sentences. */
export function unitKnown(u: UnitFile): Known {
  const fast = (Number(u.chargers?.dc_fast_kw) * 1000) / packOf(u).v;
  return {
    slots: { ...packSlots(u), ...outputSlots(u), ...tapSlots(u), ...rateSlots(u) },
    facts: {
      grid: u.grid ? "yes" : "no",
      motor: u.load.motor_kw ? "yes" : "no",
      back: u.load.back_kw ? "yes" : "no",
      boost: u.boost ? "yes" : "no",
      dcdc: dcdcKind(u),
      fast: u.chargers ? (fast > Number(u.pack.i_charge) ? "cells" : "inlet") : null,
    },
    waiting: false,
  };
}

/** A stage's "so what" on the unit as it stands, as HTML; null where the product has none for it. */
export const unitWhy = (u: UnitFile, stage: string): string | null =>
  soWhat(app.setup.so_what?.[u.application ?? "unit"]?.[stage], unitKnown(u));
