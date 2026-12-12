// What an answer rests on once what the product must do is kept: the product in the user's words
// and its first figures ("on your washing machine: 8 kg dry, 1400 rpm"), in place of an assumed
// drive and an example part. Read from what the requirements step holds; after a reload, asked
// once for the kept figures (the step's own request), so the answer says the same before and after.

import { figure, reqAsked, requirementsApp, requirementsNow } from "../engine/requirements";
import { DESIGN } from "../steps";
import { app } from "../store";
import type { VerdictPart } from "../verdictwords";

/** The last said for the product on the page: an answer asked again later (a load found, the
 *  figures sent anew) never takes the kept requirements back to "assumed" while it is on its way. */
const last = { product: "", said: [] as VerdictPart[] };

/** The product and its first two requirements, said after the verdict's word; none until kept. */
export function askedSaid(): VerdictPart[] {
  // Kept: the walk went on from the requirements to the design.
  if (!app.state.visited?.includes(DESIGN)) return [];
  const product = app.state.application || requirementsApp();
  const a = reqAsked.answer ?? requirementsNow();
  if (a?.requirements.length && a.application === requirementsApp()) {
    const name = a.label.split(",")[0].trim().toLowerCase();
    const figures = a.requirements
      .slice(0, 2)
      .map((r) => `${figure(r.value, 4)} ${r.unit}`)
      .join(", ");
    Object.assign(last, { product, said: [{ text: `on your ${name}: ${figures}`, tone: "ink-2" }] });
  }
  return last.product === product ? last.said : [];
}
