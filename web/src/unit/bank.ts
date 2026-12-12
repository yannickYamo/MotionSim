// The fix for stages that fight on their one bus: the least larger bank of bus capacitors with
// which every stage holds, asked once the answer says a stage leaves its limits there, and taken
// in one press beside that finding (D340).

import { send } from "../api/transport";
import { escape, sentence } from "../format";
import { app, draw } from "../store";
import { unitFinal } from "./journey";
import type { Interaction, UnitAnswer } from "./types";

interface Fix {
  take: Record<string, Record<string, unknown>>;
  said: string;
}

export const bankKept: { key: string; fix: Fix | null; asking: string; fault: string } = {
  key: "",
  fix: null,
  asking: "",
  fault: "",
};

/** The fix for the unit as it stands, asked once its answer is final; undefined while asked. */
function bankNow(): Fix | null | undefined {
  const unit = app.state.unit;
  if (!unit || !unitFinal()) return undefined;
  const key = JSON.stringify(unit);
  if (bankKept.key === key) return bankKept.fix;
  if (bankKept.asking !== key) {
    bankKept.asking = key;
    const done = (fix: Fix | null, fault: string) => {
      if (bankKept.asking !== key) return;
      Object.assign(bankKept, { key, fix, fault, asking: "" });
      if (JSON.stringify(app.state.unit) === key) draw.panel(true);
    };
    void send<{ fix: Fix | null }>("/api/unit/bank", unit).then(
      (r) => done(r.fix, ""),
      (e: unknown) => done(null, e instanceof Error ? e.message : String(e)),
    );
  }
  return undefined;
}

/** The finding the bank's fix and what it moved are said under: the stages on one bus where
 *  it is not held or there is no short margin, else the bus holding still (D341). */
export function bankHome(a: UnitAnswer): string {
  const of = (id: string) => a.interactions.find((x) => x.id === id);
  const together = of("together");
  const still = of("still");
  if (together && (together.level === "fail" || !still || still.level === "ok")) return "together";
  return still ? "still" : "";
}

/** Under that finding, where the bus does not hold: the bank that holds it, with the press that
 *  takes it; while it is looked for, one line in its place. */
export function bankFix(x: Interaction, a: UnitAnswer): string {
  const short = x.id === "together" ? x.level === "fail" : x.level !== "ok";
  if (x.id !== bankHome(a) || !short) return "";
  const fix = bankNow();
  const line = (inner: string) => `<span class="unit-fix" role="status">${inner}</span>`;
  if (fix === undefined) return line(" Looking for bus capacitors that hold it.");
  if (!fix) {
    const why = bankKept.fault ? `: ${escape(bankKept.fault)}` : "";
    return line(
      ` No bank of bus capacitors up to four times this one holds it${why}; a bus stage that does is on its chart.`,
    );
  }
  return line(
    ` ${escape(sentence(fix.said))} hold it. <button type="button" class="link" data-unit-bank="1">Take them` +
      `<span class="sr-only">: ${escape(fix.said)}</span></button>`,
  );
}

/** The fix as it stands, for the press that takes it. */
export const bankTake = (): Fix | null => (bankKept.key === JSON.stringify(app.state.unit) ? bankKept.fix : null);

export function forgetBank(): void {
  Object.assign(bankKept, { key: "", fix: null, asking: "", fault: "" });
}
