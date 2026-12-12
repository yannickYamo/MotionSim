// The bench as the user has it: the figures of its equipment they set, by "item.figure", in SI.
// Kept for the page's life, across designs: the bench is the user's, not the design's.

import { Refused } from "../api";
import { res } from "../store";

export const benchSet: Record<string, number> = {};

/** A figure of the bench set, and the plan asked again on it. */
export function setBench(key: string, value: number): void {
  benchSet[key] = value;
  if (res.bench && !(res.bench instanceof Refused)) res.benchWas = res.bench;
  res.bench = null;
}

/** What a request to the bench routes carries of the bench. */
export function equipment(): Record<string, number> {
  return { ...benchSet };
}
