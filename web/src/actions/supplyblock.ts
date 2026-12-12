// The Supply block's presses: which rail of the control supplies is open, and the way it is made
// (kept as proposed, another way from its chart, the user's own figures, or a supply of their own).
// A choice that changes the design re-solves it, and one line says what moved, with Undo.

import { save } from "../state";
import { BUCK_RAILS, suppliesInDesign } from "../link";
import { app, draw, ui } from "../store";
import type { Entered } from "../store";
import { OWN_RAILS, type OwnRail } from "../supplyown";
import { noteEntry, setRailWay } from "./path";

/** The four ways a rail of the supplies is made, as the door offers them. */
export type SupplyWay = "keep" | "another" | "own" | "bring";
export const SUPPLY_WAYS: readonly SupplyWay[] = ["keep", "another", "own", "bring"];

/** What the door remembers that is not the design: the rail open, and a way pressed that has
 *  not yet changed anything (held while the rail stands as it was when pressed). */
export const supplyUi = {
  rail: "",
  opened: {} as Record<string, { way: SupplyWay; at: string }>,
};

const isOwnRail = (rail: string): rail is OwnRail => (OWN_RAILS as readonly string[]).includes(rail);
const isBuck = (rail: string): rail is (typeof BUCK_RAILS)[number] => (BUCK_RAILS as readonly string[]).includes(rail);

/** All that the user set for a rail, as one string: a way pressed is held only while it stands. */
function railSet(rail: string): string {
  const s = app.state;
  return JSON.stringify([
    s.railWays[rail] ?? "",
    isBuck(rail) ? s.rails[rail] : null,
    isOwnRail(rail) ? s.railOwn.supply[rail] : null,
    rail === "rail_33" ? s.railOwn.logic_v : "",
  ]);
}

/** Whether the user's own figures are given for a rail: a buck's values, the logic's voltage. */
function figuresGiven(rail: string): boolean {
  const s = app.state;
  if (isBuck(rail)) return !!(s.rails[rail].henry_uh.trim() || s.rails[rail].farad_uf.trim());
  return rail === "rail_33" && !!s.railOwn.logic_v.trim();
}

/** The way a rail is made now: what the design says, else the way last pressed for it. */
export function wayOf(rail: string): SupplyWay {
  const s = app.state;
  const derived: SupplyWay =
    isOwnRail(rail) && s.railOwn.supply[rail].use
      ? "bring"
      : s.railWays[rail]
        ? "another"
        : figuresGiven(rail)
          ? "own"
          : "keep";
  const open = supplyUi.opened[rail];
  return open && open.at === railSet(rail) ? open.way : derived;
}

/** The design's inputs as they stand, for Undo. */
function snapshot(): Entered {
  const { conditions, motors, supply, supplyOwn, pointOf, motorOwn, kindPicked } = app.state;
  const { railWays, rails, railOwn } = app.state;
  return structuredClone({
    conditions,
    motors,
    supply,
    supplyOwn,
    pointOf,
    motorOwn,
    kindPicked,
    railWays,
    rails,
    railOwn,
  });
}

/** The rail taken the way chosen: Ours clears all the user set for it; a bought-in supply takes their
 *  supply (its way is then not ours to make); any other way leaves their supply aside. */
function apply(rail: string, way: SupplyWay): void {
  const s = app.state;
  if (isOwnRail(rail)) s.railOwn.supply[rail].use = way === "bring";
  if (way !== "keep" && way !== "bring") return;
  if (s.railWays[rail]) {
    const ways = { ...s.railWays };
    delete ways[rail];
    s.railWays = ways;
  }
  if (way !== "keep") return;
  if (isBuck(rail)) s.rails[rail] = { henry_uh: "", farad_uf: "" };
  if (rail === "rail_33") s.railOwn.logic_v = "";
}

const WORDS: Record<SupplyWay, string> = {
  keep: "the proposal kept",
  another: "made another way",
  own: "your own figures",
  bring: "your own supply",
};

const asked = (): string => JSON.stringify(suppliesInDesign(app.state.railWays, app.state.rails, app.state.railOwn));

/** A way pressed for the open rail: the design changed where it asks for something else of the
 *  engine (said, with Undo), the door drawn again with the way's own inputs. */
export function setSupplyWay(el: HTMLElement): void {
  const rail = el.dataset.railOf ?? supplyUi.rail;
  const way = el.dataset.supplyWay as SupplyWay;
  if (!rail || !SUPPLY_WAYS.includes(way)) return;
  if (wayOf(rail) === way) return;
  const was = snapshot();
  const before = asked();
  apply(rail, way);
  supplyUi.opened[rail] = { way, at: railSet(rail) };
  if (asked() !== before) noteEntry(`${el.dataset.railName ?? "The rail"}: ${WORDS[way]}`, was);
  ui.unsaved = !save(app.state);
  draw.panel(true);
  document.querySelector<HTMLElement>(`[data-supply-way="${way}"][data-rail-of="${rail}"]`)?.focus();
}

/** Another rail of the supplies opened in the door. */
export function pickSupplyRail(el: HTMLElement): void {
  const rail = el.dataset.supplyRail;
  if (!rail || supplyUi.rail === rail) return;
  supplyUi.rail = rail;
  draw.panel(true);
  document.querySelector<HTMLElement>(`[data-supply-rail="${rail}"]`)?.focus();
}

/** The presses of the Supply block, for the page's one table of presses. */
export const SUPPLY_PRESSES: [string, (el: HTMLElement) => void][] = [
  ["railWay", setRailWay],
  ["supplyRail", pickSupplyRail],
  ["supplyWay", setSupplyWay],
];
