// The other ways each of the unit's stages could be made, asked on their own once the answer is
// in: they carry no verdict, and the answer does not wait for them. Kept for the unit they were
// worked out for, and drawn only while the page shows that unit.

import { streamed } from "../api/stream";
import { send } from "../api/transport";
import { draw, app } from "../store";
import { unitFinal } from "./journey";
import type { UnitBeside, UnitBesidePoint, UnitJudged, UnitVerdict } from "./types";

export const besideKept: { key: string; found: UnitBeside | null; asking: string; fault: string } = {
  key: "",
  found: null,
  asking: "",
  fault: "",
};

/** The other ways for the unit as it stands: null while they are worked out (or before the
 *  answer is final, when they are not yet asked). */
export function besideNow(): UnitBeside | null {
  const unit = app.state.unit;
  if (!unit || !unitFinal()) return null;
  const key = JSON.stringify(unit);
  if (besideKept.key === key) return besideKept.found;
  if (besideKept.asking !== key) {
    besideKept.asking = key;
    void send<UnitBeside>("/api/unit/beside", unit).then(
      (found) => landed(key, found, ""),
      (e: unknown) => landed(key, { boost: [], inverter: [], charger: [] }, e instanceof Error ? e.message : String(e)),
    );
  }
  return null;
}

function landed(key: string, found: UnitBeside, fault: string): void {
  if (besideKept.asking !== key) return;
  Object.assign(besideKept, { key, found, fault, asking: "" });
  if (JSON.stringify(app.state.unit) === key) draw.panel(true);
}

/** Each charted way judged as the whole unit it makes, for the unit they were judged for: a
 *  way is pressed only once it is judged to pass, so that none reads as passing and fails. */
export const judgedKept: {
  key: string;
  found: UnitJudged | null;
  asking: string;
  fault: string;
  /** While judged: the verdicts so far, and how many ways are judged of how many. */
  sofar: UnitJudged | null;
  done: number;
  of: number;
} = { key: "", found: null, asking: "", fault: "", sofar: null, done: 0, of: 0 };

/** The ways judged for the unit as it stands, asked once its charts are in: while they are
 *  judged, the verdicts so far, each batch as it is done. */
export function judgedNow(): UnitJudged | null {
  const unit = app.state.unit;
  const key = JSON.stringify(unit);
  if (!unit || besideKept.key !== key) return null;
  if (judgedKept.key === key) return judgedKept.found;
  if (judgedKept.asking !== key) {
    Object.assign(judgedKept, { asking: key, sofar: null, done: 0, of: 0 });
    const shown = () => JSON.stringify(app.state.unit) === key && draw.panel(true);
    const done = (found: UnitJudged | null, fault: string) => {
      if (judgedKept.asking !== key) return;
      Object.assign(judgedKept, { key, found, fault, asking: "", sofar: null });
      shown();
    };
    const step = (s: unknown) => {
      const got = s as { judged?: UnitJudged; done?: number; of?: number };
      if (judgedKept.asking !== key || !got.judged) return;
      Object.assign(judgedKept, { sofar: got.judged, done: got.done ?? 0, of: got.of ?? 0 });
      shown();
    };
    void streamed<UnitJudged>("/api/unit/judged", unit, step).then(
      (found) => done(found, ""),
      (e: unknown) => done(null, e instanceof Error ? e.message : String(e)),
    );
  }
  return judgedKept.asking === key ? judgedKept.sofar : null;
}

/** True once every way of the unit as it stands is judged. */
export const judgedAll = (): boolean => judgedKept.key === JSON.stringify(app.state.unit);

/** One stage's verdicts: null while they are judged (or where they could not be). */
export function judgedOf(stage: keyof UnitJudged): (UnitVerdict | null)[] | null {
  return judgedNow()?.[stage] ?? null;
}

/** One stage's points: null while they are worked out. */
export function besideOf(stage: keyof UnitBeside): UnitBesidePoint[] | null {
  return besideNow()?.[stage] ?? null;
}

/** Nothing kept or asked: the page's other ways start again. */
export function forgetBeside(): void {
  Object.assign(besideKept, { key: "", found: null, asking: "", fault: "" });
  Object.assign(judgedKept, { key: "", found: null, asking: "", fault: "", sofar: null, done: 0, of: 0 });
}
