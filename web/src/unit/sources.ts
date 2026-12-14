// A power product's sources judged at once, apart from its answer (/api/unit/sources): the pack
// as its cells make it and the array as its strings make it, each with its checks, and every
// other kind in its place with the same counts. Asked for the unit as it stands whenever its
// design is drawn; what was found for the unit before stays in view until the new one lands.

import { send } from "../api/transport";
import { app, draw } from "../store";
import type { Level, UnitFile } from "./types";

export interface SourceCheck {
  level: Level;
  topic: string;
  message: string;
}

interface Judged {
  level: Level;
  checks: SourceCheck[];
  /** Why it could not be judged at all (an array with no stage's bus to feed). */
  refused?: string;
}

export interface PackFound extends Judged {
  figures: { v_nominal: number; v_full: number; v_cut: number; kwh: number; milliohm: number; cycles: number };
  /** Each kind of cell in the pack's place: its voltage and energy with these cells, and its level. */
  options: { id: string; v: number; kwh: number; level: Level; why: string }[];
}

export interface ArrayFound extends Judged {
  figures?: {
    modules: number;
    kw: number;
    v_mp: number;
    i_mp: number;
    v_oc: number;
    v_oc_cold: number;
    t_cold: number;
  };
  /** Each module in the strings' place: its power and coldest voltage with these counts, and its level. */
  options: { id: string; kw: number; v_oc_cold: number; level: Level; why: string }[];
}

export interface Sources {
  pack: PackFound;
  solar: ArrayFound | null;
}

const kept: { key: string; found: Sources | null; asking: string; fault: string } = {
  key: "",
  found: null,
  asking: "",
  fault: "",
};

/** The sources as last found, whether they are this unit's (else an earlier one's, shown stale
 *  while the new ones are worked out), and why none came. Asks for the unit as it stands. */
export function sourcesNow(unit: UnitFile): { found: Sources | null; fresh: boolean; fault: string } {
  const key = JSON.stringify(unit);
  if (kept.key !== key && kept.asking !== key) {
    kept.asking = key;
    const done = (found: Sources | null, fault: string) => {
      if (kept.asking !== key) return;
      Object.assign(kept, { key, found: found ?? kept.found, fault, asking: "" });
      if (JSON.stringify(app.state.unit) !== key) return;
      draw.panel(true);
      draw.stage();
    };
    void send<Sources>("/api/unit/sources", unit).then(
      (r) => done(r, ""),
      (e: unknown) => done(null, e instanceof Error ? e.message : String(e)),
    );
  }
  const fresh = kept.key === key;
  return { found: kept.found, fresh: fresh && !kept.fault, fault: fresh ? kept.fault : "" };
}

/** Nothing found is kept: another product, or a start over. */
export function forgetSources(): void {
  Object.assign(kept, { key: "", found: null, asking: "", fault: "" });
}
