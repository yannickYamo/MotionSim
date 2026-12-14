// The parts the stages hold, as Save, Open and restore carry them: kept apart from the rankings
// so that what restores a page loads nothing of the engine.
import type { State } from "./state";
import { partsRenamed } from "./supplyown";
import type { UnitFile } from "./unit/types";

export const dedupe = (ids: string[]): string[] => [...new Set(ids.filter(Boolean))];

/** Where each of the unit's ranked parts sits in its file. */
export const UNIT_SLOT: Record<string, [keyof UnitFile, string]> = {
  inverter: ["inverter", "device"],
  boost: ["boost", "device"],
  aux: ["aux", "device"],
  aux_low: ["aux", "device_low"],
  charger: ["chargers", "device"],
};

/** The part the usual unit has in a list's slot, where the usual unit is known. */
export function usualSlot(usual: UnitFile | null, list: string): string {
  const [section, key] = UNIT_SLOT[list] ?? [];
  const at = usual && section ? (usual[section] as Record<string, unknown> | null) : null;
  return at && typeof at[key] === "string" ? at[key] : "";
}

/** Every part a stage holds or was brought for: what a setup carries and the browser brings back. */
export function stagePartIds(state: State): string[] {
  const unit = state.unit
    ? Object.values(UNIT_SLOT).map(([section, key]) => {
        const at = state.unit![section] as Record<string, unknown> | null;
        return at && typeof at[key] === "string" ? at[key] : "";
      })
    : [];
  const rails = Object.values(state.railOwn.parts).flatMap((p) => [p.switch, p.rectifier]);
  return dedupe([state.conditions.fe_device, ...unit, ...rails, ...Object.values(state.stageOwn).flat()]);
}

/** The stages' parts under the ids they have now (a setup's parts brought again), and without
 *  those this page does not hold. A part of the unit's this page does not hold goes back to the
 *  usual unit's part for its slot: empty where the usual unit is not known yet, which the engine
 *  reads as the usual unit's part too. */
export function stagePartsRenamed(
  state: State,
  to: (id: string) => string,
  known: Set<string>,
  usual: UnitFile | null = null,
): Partial<State> {
  const keep = (id: string) => (known.has(to(id)) ? to(id) : "");
  const stageOwn = Object.fromEntries(
    Object.entries(state.stageOwn)
      .map(([list, ids]) => [list, dedupe(ids.map(keep))] as const)
      .filter(([, ids]) => ids.length),
  );
  const unit = state.unit ? structuredClone(state.unit) : null;
  if (unit) {
    for (const [list, [section, key]] of Object.entries(UNIT_SLOT)) {
      const at = unit[section] as Record<string, unknown> | null;
      if (at && typeof at[key] === "string" && at[key]) at[key] = keep(at[key]) || usualSlot(usual, list);
    }
  }
  const conditions = { ...state.conditions, fe_device: keep(state.conditions.fe_device) };
  return { stageOwn, unit, conditions, railOwn: partsRenamed(state.railOwn, keep) };
}
