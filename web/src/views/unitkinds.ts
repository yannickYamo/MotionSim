// The kinds a power product's sources are chosen among, in their blocks' doors: every kind of
// cell in the battery's and every module in the array's, each a press with its own figures, what
// it comes to here with the counts as they stand, and one line on what it is good and bad at.
// A kind the pack or the string as it stands rules out says so on its line, with why on its title.

import { escape } from "../format";
import { icon } from "../icons";
import { cellKinds, moduleKinds } from "../unit/kinds";
import { sourcesNow } from "../unit/sources";
import type { Level, UnitFile } from "../unit/types";
import { STATE_ICON } from "../verdictwords";

const short = (v: number): string => String(Number(v.toPrecision(3)));

interface Kind {
  id: string;
  name: string;
  trait: string;
  /** Its own figures, and what it comes to here with the counts as they stand. */
  own: string;
  here: string;
  level?: Level;
  why?: string;
}

const HERE: Partial<Record<Level, string>> = { fail: "Ruled out here", caution: "Needs a change here" };

/** One kind: its name with its figures, its line, and its mark where it does not pass here. */
function kindRow(choice: string, k: Kind, now: string): string {
  const off = k.level && HERE[k.level];
  const why = escape(k.why ?? "");
  const mark = off
    ? `<span class="kind-mark tone-${k.level}" title="${why}">${icon(STATE_ICON[k.level!])}${off}</span>`
    : "";
  return (
    `<label class="unit-kind"><input type="radio" name="${choice}" value="${escape(k.id)}"` +
    `${k.id === now ? " checked" : ""} data-unit-choice="${choice}"/>` +
    `<span class="kind-head"><span class="kind-name">${escape(k.name)}</span>` +
    `${mark || `<span class="kind-figures">${escape(k.here)}</span>`}</span>` +
    `<span class="kind-trait"><span class="kind-figures">${escape(k.own)}.</span> ${escape(k.trait)}</span></label>`
  );
}

const list = (choice: string, legend: string, kinds: Kind[], now: string): string =>
  `<fieldset class="unit-kinds" data-unit-kinds="${choice}"><legend>${escape(legend)}</legend>` +
  `${kinds.map((k) => kindRow(choice, k, now)).join("")}</fieldset>`;

/** Every kind of cell, each with the pack these cells in series would make of it. */
export function cellChoice(u: UnitFile): string {
  const found = sourcesNow(u).found?.pack.options ?? [];
  const series = Number(u.pack.series);
  const kinds = cellKinds().map((c): Kind => {
    const here = found.find((o) => o.id === c.id);
    const kwh = (series * c.v * (Number(u.pack.capacity) || 0)) / 1000;
    return {
      ...c,
      own: `${short(c.v)} V a cell, ${short(c.cycles)} cycles`,
      here: `${series} make ${short(series * c.v)} V · ${short(kwh)} kWh`,
      level: here?.level,
      why: here?.why,
    };
  });
  return list("pack.chemistry", "Cells", kinds, String(u.pack.chemistry));
}

/** Every module, each with the array these strings would make of it. */
export function moduleChoice(u: UnitFile): string {
  const s = u.solar;
  if (!s) return "";
  const found = sourcesNow(u).found?.solar?.options ?? [];
  const count = Number(s.series) * Number(s.strings);
  const kinds = moduleKinds().map((m): Kind => {
    const here = found.find((o) => o.id === m.id);
    const cold = here ? `, ${short(here.v_oc_cold)} V a string cold` : "";
    return {
      ...m,
      own: `${m.w} W, ${short(m.v_oc)} V open${cold}`,
      here: `${count} make ${short((count * m.w) / 1000)} kW`,
      level: here?.level,
      why: here?.why,
    };
  });
  return list("solar.module", "Modules", kinds, String(s.module));
}
