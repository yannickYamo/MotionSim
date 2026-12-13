// A power unit's blocks on the design (the four energy products): the same order as a drive's, with
// no motor. The power budget is what the outlets and the battery must give; the power switch is
// the unit's stages on its bus (its line, the stages that can be taken out, each stage's parts);
// the supply is its control supply, the 12 V side off the bus (the battery is the budget's source);
// then the controller and the control, which the
// unit exports as C with its answer.

import { escape, sentence } from "../format";
import { DEVICE } from "../steps";
import { app } from "../store";
import { held, unitFinal } from "../unit/journey";
import { absorberChoice, boostChoice, dutyFields } from "../unit/fields";
import { mainRun, taps, unitLine } from "../unit/line";
import type { UnitAnswer, UnitFile } from "../unit/types";
import { packOf, unitWhy } from "../unit/why";
import { fullSetup } from "./blocks";
import { actsDoor } from "./blockacts";
import type { BlockId, BlockRow } from "./blocks";
import { controllerDoor, controllerRow } from "./controller";

export const unitBlocks = (): BlockId[] => ["budget", "switch", "supply", "controller", "control"];

const short = (v: number): string => String(Number(v.toPrecision(3)));

const answer = (): UnitAnswer | null => (unitFinal() ? held.answer : null);

/** The worst of the stages the block holds, with its reason. */
function stateOf(ids: string[]): Pick<BlockRow, "tone" | "why" | "stateWord"> {
  // A unit's stages are judged together, with its answer: until then the row says so (D409),
  // never a blank line; a block the answer holds no stage of has no state to say.
  if (!answer()) return { tone: "soon", stateWord: "Judged with the answer" };
  const stages = (answer()?.stages ?? []).filter((s) => ids.includes(s.id));
  const rank = ["ok", "undecided", "caution", "fail"];
  const worst = [...stages].sort((x, y) => rank.indexOf(y.level) - rank.indexOf(x.level))[0];
  if (!worst) return {};
  const why = worst.level === "ok" ? "Every stage holds." : worst.said;
  return { tone: worst.level, why };
}

const busV = (u: UnitFile): number => u.boost?.v_bus ?? Number(u.pack.series) * 3.6;

export function unitRows(): Partial<Record<BlockId, BlockRow>> {
  const u = app.state.unit!;
  const stages = [...mainRun(u), ...taps(u)].map((b) => b.id).filter((id) => id !== "pack" && id !== "aux");
  return {
    budget: {
      said: `${short(u.output.rated_kva)} kVA at ${short(u.output.v_ll)} V · ${short(packOf(u).kwh)} kWh`,
      ...stateOf(["pack"]),
      takes: [],
      gives: [
        { to: "switch", said: `${short(u.output.rated_kva)} kVA` },
        ...(u.aux ? [{ to: "supply" as BlockId, said: `${short(busV(u))} V bus` }] : []),
      ],
    },
    switch: {
      said: mainRun(u)
        .filter((b) => b.id !== "pack")
        .map((b) => b.name)
        .join(" → "),
      ...stateOf(stages),
      takes: [{ from: "budget", said: `${short(u.output.rated_kva)} kVA` }],
      gives: [{ to: "controller", said: `${stages.length} stages to control` }],
    },
    supply: {
      said: u.aux ? "12 V side off the bus, for the control" : "no 12 V side",
      ...stateOf(["aux"]),
      takes: u.aux ? [{ from: "budget", said: `${short(busV(u))} V bus` }] : [],
      gives: [],
    },
    controller: controllerRow(),
    control: {
      said: "Its controllers, exported as C with the answer",
      takes: [{ from: "controller", said: "its timers and ADC" }],
      gives: [],
    },
  };
}

const said = (words: string): string => `<p class="small door-said">${escape(words)}</p>`;

/** A unit's block in the three actions: ours (its row, and why), Modify opening its figures in
 *  place (unitModify), what Import takes. */
function unitActs(id: BlockId, why: string, keep: string, take: string): string {
  const said = { modify: "Compare and set its figures here, filled with ours, nothing folded.", import: take };
  const [first, ...rest] = stageWhys(id);
  const ours = { what: unitRows()[id]?.said ?? "Proposed for this product", why, soWhat: first };
  const others = rest.length ? `<div class="stage-whys small">${rest.map((r) => `<p>${r}</p>`).join("")}</div>` : "";
  return actsDoor(id, ours, said, { keep: keep + others, import: take ? keepImport(take) : "" });
}

/** The stages each block holds, as the unit's line names them. */
const HOLDS: Partial<Record<BlockId, string[]>> = {
  budget: ["pack", "loads"],
  switch: ["boost", "inverter", "solar", "charger", "resistor"],
  supply: ["aux"],
};

/** Each stage the block holds on this unit, named, with its "so what" (or its line's own reason):
 *  the first is said over the door's actions, the others under them. */
function stageWhys(id: BlockId): string[] {
  const u = app.state.unit!;
  return [...mainRun(u), ...taps(u)]
    .filter((b) => HOLDS[id]?.includes(b.id))
    .map((b) => `<b>${escape(b.name)}.</b> ${unitWhy(u, b.id) ?? escape(`${sentence(b.why)}.`)}`);
}

const keepImport = (take: string): string => `${said(take)}${fullSetup(DEVICE, "Each stage's parts")}`;

/** What Modify shows in place for a unit's block: comparing its parts first, then its figures. */
export function unitModify(id: BlockId): string {
  const u = app.state.unit!;
  if (id === "budget")
    return (
      `<form class="unit-form" novalidate>${dutyFields("loads", u)}</form>` +
      `<form class="unit-form" novalidate>${dutyFields("battery", u)}</form>`
    );
  if (id === "switch")
    return (
      fullSetup(DEVICE, "Compare each stage's parts") +
      `<fieldset class="unit-group unit-shape"><legend>Which stages can go?</legend>` +
      `${boostChoice(u)}${absorberChoice(u)}</fieldset>${unitLine(u, answer())}`
    );
  if (id === "supply") return fullSetup(DEVICE, "Compare its 12 V side's parts");
  return "";
}

const TAKE = "A part of your own for a stage, in its own file.";

export function unitDoor(id: BlockId): string {
  const u = app.state.unit!;
  if (id === "budget")
    return unitActs(
      id,
      "What its outlets and loads draw, proposed for this product, and the battery that gives it.",
      "",
      TAKE,
    );
  if (id === "switch")
    return unitActs(id, "Its stages in line, each proposed on its own duty.", unitLine(u, answer()), TAKE);
  if (id === "supply") {
    const why = u.aux
      ? "Its control supply: the 12 V side off the bus, for the controller."
      : "No 12 V side: this unit has no control supply of its own drawn.";
    return unitActs(id, why, "", "");
  }
  if (id === "controller") return controllerDoor();
  return said("The unit's controllers are written as C with its answer, each stage's loop with its figures.");
}
