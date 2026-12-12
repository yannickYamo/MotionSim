// The battery behind a drive's link: its cells, capacity and BMS limits, judged through the
// motion once its capacity is given (motionsim.pack on the engine's side).

import type { State } from "../state";
import { field, fold, select } from "./html";

type Conditions = State["conditions"];

/** The battery behind the link, judged through the motion once its capacity is given: whether
 *  it still gives the peak nearly empty, what its BMS allows, braking into it full or freezing,
 *  and how long one charge lasts. */
export function batteryFold(c: Conditions): string {
  const chemistry = select(
    "conditions.pack_chemistry",
    "Cells",
    c.pack_chemistry,
    [
      ["li-ion", "Lithium-ion, 3.6 V a cell"],
      ["lfp", "Lithium iron phosphate, 3.2 V a cell"],
    ],
    "Sets the voltage at full charge and the curve the pack empties along.",
  );
  const capacity = field(
    "conditions.pack_capacity",
    "Capacity",
    c.pack_capacity,
    "Ah",
    "Of the whole pack. Given, the pack is judged through the motion; empty, it is a voltage alone.",
  );
  const out = field(
    "conditions.pack_i_discharge",
    "Most it gives",
    c.pack_i_discharge,
    "A",
    "Its BMS's limit. Empty: none.",
  );
  const back = field(
    "conditions.pack_i_charge",
    "Most it takes",
    c.pack_i_charge,
    "A",
    "Its BMS's charging limit. Empty: what keeps its cells under their top voltage.",
  );
  const temperature = field(
    "conditions.pack_temperature",
    "Cells at",
    c.pack_temperature,
    "°C",
    "Empty: 25. Cold cells give less and take no charge at or below 0 °C.",
  );
  const absorber = select("conditions.pack_absorber", "Braking it cannot take", c.pack_absorber, [
    ["", "Nothing else takes it"],
    ["resistor", "A braking resistor"],
    ["brakes", "The product's own brakes"],
  ]);
  const given = c.pack_capacity.trim() !== "";
  const face = given
    ? `${c.pack_capacity} Ah, judged through the motion`
    : "a voltage alone until its capacity is given";
  const body = `<div class="fields">${chemistry + capacity + out + back + temperature + absorber}</div>`;
  const holds = [
    "pack_chemistry",
    "pack_capacity",
    "pack_i_discharge",
    "pack_i_charge",
    "pack_temperature",
    "pack_absorber",
  ];
  return fold("battery", "battery-charging", "Battery", face, body, holds);
}
