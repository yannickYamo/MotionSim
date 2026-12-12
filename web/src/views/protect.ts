// What a drive does to keep its switches and its motor safe, said as yes or no where the
// results rest on it: a gate driver's Miller clamp, a trip that shorts the motor, and the
// voltage a battery reaches at full charge.

import { escape, num } from "../format";
import type { State } from "../state";
import { field } from "./html";

type Conditions = State["conditions"];

/** A cell's voltage at full charge and the one a pack is named by, for each chemistry. */
const CELLS = { "li-ion": [4.2, 3.6], lfp: [3.65, 3.2] } as const;

/** V, a battery's voltage at full charge by its cells' share: 4.2 V a cell over 3.6 for lithium-ion. */
export const charged = (v: number, chemistry: keyof typeof CELLS = "li-ion"): number =>
  Math.round(((v * CELLS[chemistry][0]) / CELLS[chemistry][1]) * 10) / 10;

/** A yes or no of the drive, as a tick: path names the condition it sets. */
function tick(path: string, label: string, on: boolean, help: string): string {
  const id = path.replace(/\./g, "-");
  return (
    `<div class="field tick"><label><input type="checkbox" id="${id}" data-tick="${escape(path)}"` +
    `${on ? " checked" : ""} aria-describedby="${id}-h"/><span>${escape(label)}</span></label>` +
    `<p class="help" id="${id}-h">${escape(help)}</p></div>`
  );
}

/** The battery's voltage at full charge, where the voltage the switches stand is checked. */
export const chargedField = (c: Conditions): string =>
  field(
    "conditions.v_charged",
    "Battery at full charge",
    c.v_charged,
    "V",
    `Empty: ${num(charged(Number(c.v_dc) || 0, c.pack_chemistry), 3)} V, by the cells' own share. ` +
      "The voltage the switches stand is checked here; the loss at the supply above.",
  );

/** Whether the drive's trip shorts the motor through its lower switches. */
export const tripTick = (c: Conditions): string =>
  tick(
    "conditions.trip_short",
    "On a trip, short the motor",
    c.trip_short === "1",
    "The lower switches are turned on where the motor's back-EMF passes the link, so a spinning motor " +
      "charges nothing; the check is then on the current of the short. Unticked, every switch turns off.",
  );

/** Whether the gate driver holds each gate off with a Miller clamp. */
export const clampTick = (c: Conditions): string =>
  tick(
    "conditions.miller_clamp",
    "Gate driver with a Miller clamp",
    c.miller_clamp === "1",
    "It holds each gate off once it is under its threshold, against the other switch's edge. Unticked, " +
      "the tool fits one where the turn-off resistor it chooses would need it, and lists it in what to build.",
  );
