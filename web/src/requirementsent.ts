// What the product must do, as every request that builds its load sends it.

import { api } from "./api";
import type { Suggest } from "./api";
import { once } from "./guard";
import type { State } from "./state";

/** The requirements entered, as a request sends them: none entered, none sent, and the engine
 *  builds every load as it always has. A requirement not entered is its proposal. */
export function requirementsSent(state: Pick<State, "requirements">): Record<string, number> | undefined {
  const r = state.requirements;
  return r && Object.keys(r).length ? { ...r } : undefined;
}

/** What suits the part, asked once for it, the application chosen and what the product must do. */
export function suggestion(id: string, state: Pick<State, "application" | "requirements">): Promise<Suggest> {
  const asked = requirementsSent(state);
  const key = `suggest:${id}:${state.application}:${JSON.stringify(asked ?? {})}`;
  return once(key, () => api.suggest(id, state.application, asked));
}
