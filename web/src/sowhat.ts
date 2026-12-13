// Each block's "so what", said in its open door: what the choice decides, what makes it good and
// what would make it bad. The text is the engine's (service/sowhat.py): a template per application
// and block, each figure a named slot. The page fills the slots from the design as it stands and
// its answer, keeps the sentences whose facts hold on this design, and says nothing of a choice
// the design has left: the block's generic reason stands there.

import { escape, sentence, tied } from "./format";

/** One sentence, and the facts of the design it is true on. */
export interface WhyLine {
  text: string;
  when: Record<string, string>;
}

/** A block's sentences, and the choice they describe: each fact one of the values named. */
export interface WhyBlock {
  holds: Record<string, string[]>;
  lines: WhyLine[];
}

/** Every application's blocks, as the setup gives them. */
export type SoWhat = Record<string, Record<string, WhyBlock>>;

/** What is known of a design: its figures as they are written and its facts, each null until it
 *  is known; `waiting` while an answer that gives some of them is on its way. */
export interface Known {
  slots: Record<string, string | null>;
  facts: Record<string, string | null>;
  waiting: boolean;
}

const SLOT = /\{([a-z0-9_.]+)\}/g;

/** The slots a sentence names. */
export const slotsOf = (text: string): string[] => [...text.matchAll(SLOT)].map((m) => m[1]);

/** A count as a sentence writes it: in a word up to twelve, in figures past it. */
const WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split(" ");
export const counted = (n: number): string => (Number.isInteger(n) && n >= 0 && n <= 12 ? WORDS[n] : String(n));

/** A block's sentences on this design, as HTML; null where the design has left the choice they
 *  describe (or the application has none). A sentence whose figure is still being worked out holds
 *  its room unseen, so nothing moves when it comes; one that cannot be known is left out. */
export function soWhat(block: WhyBlock | undefined, k: Known): string | null {
  if (!block) return null;
  const left = Object.entries(block.holds).some(([f, any]) => k.facts[f] != null && !any.includes(k.facts[f]));
  if (left) return null;
  const held = new Set<string>();
  const out: string[] = [];
  for (const line of block.lines) {
    const facts = Object.entries(line.when);
    if (facts.some(([f, v]) => k.facts[f] != null && k.facts[f] !== v)) continue;
    const unknown = facts.some(([f]) => k.facts[f] == null) || slotsOf(line.text).some((n) => k.slots[n] == null);
    if (!unknown) {
      out.push(escape(tied(sentence(line.text.replace(SLOT, (_, n: string) => k.slots[n] ?? "")))));
      continue;
    }
    // Of the ways one sentence can go, whichever the answer decides, one holds the room.
    const key = facts.map(([f]) => f).join();
    if (!k.waiting || (key && held.has(key))) continue;
    held.add(key);
    // Held at the length it will have: the figures already known written, the others a figure's width.
    const room = line.text.replace(
      SLOT,
      (_, n: string) => k.slots[n] ?? (n.endsWith("_share") ? "two thirds" : "00.0 W"),
    );
    out.push(`<span class="why-held" aria-hidden="true">${escape(tied(sentence(room)))}</span>`);
  }
  return out.join(" ");
}
