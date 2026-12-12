// What the drive runs from, asked once: the kind of supply and the mains' voltage on "What it must
// do", beside the hottest air; and the bus on the power budget's door, which says where it is chosen.

import { escape, num } from "../format";
import type { State } from "../state";
import { REQUIREMENTS } from "../steps";
import { app } from "../store";
import { field, segmented } from "./html";
import { suitPress, supplyKind } from "./supply";

type Conditions = State["conditions"];

/** What the product runs from, on "What it must do", with the hottest air it works in: the kind
 *  of supply, and beside it the mains' voltage and phases. `mainsRow` is the application's own
 *  Mains requirement, already drawn: the mains' voltage wherever it can hold it (one phase), so the
 *  voltage is one box, never two. */
export function needsSupply(mainsRow: string): string {
  const c = app.state.conditions;
  const air = field("conditions.t_ambient", "Hottest air", c.t_ambient, "°C", "The hottest air the drive works in.");
  if (app.state.supply !== "mains") return `${supplyKind()}<div class="fields">${mainsRow}${air}</div>`;
  const phases = segmented("conditions.mains_phases", "How many phases?", c.mains_phases, [
    ["1", "One phase"],
    ["3", "Three phases"],
  ]);
  const line = c.mains_phases === "3" ? "Line to line." : "";
  const own = field("conditions.mains_v", "Mains voltage", c.mains_v, "V", line);
  const volts = mainsRow && c.mains_phases !== "3" ? mainsRow : own;
  return `${supplyKind()}<div class="fields">${volts}${phases}${air}</div>`;
}

/** The bus on the power budget's door: the DC supply's voltage, or on the mains the link the
 *  front end holds. What it runs from is chosen once, on "What it must do". */
export function busFields(c: Conditions): string {
  const { state } = app;
  const runs =
    state.supply === "mains"
      ? `Runs from ${c.mains_phases === "3" ? "a three-phase" : "a one-phase"} ${num(Number(c.mains_v) || 230)} V mains`
      : `Runs from ${state.supply === "battery" ? "a battery" : "a DC power supply"}`;
  const change = `<button type="button" class="link" data-step="${REQUIREMENTS}">Change it in What it must do</button>`;
  const said = `<p class="small door-said wide">${escape(runs)}. ${change}</p>`;
  if (state.supply !== "mains")
    return `${said}${field("conditions.v_dc", "Supply voltage", c.v_dc, "V")}${suitPress(c)}`;
  const help = c.link_own ? "As you typed it." : "What the front end holds. Type another to hold that.";
  return `${said}${field("conditions.v_dc", "DC-link voltage", c.v_dc, "V", help)}`;
}
