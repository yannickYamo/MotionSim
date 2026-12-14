// @vitest-environment happy-dom
// The recommendation tells two parts apart on loss only where the engine does: losses within the
// engine's own level of the lower one read "level with", as the comparison marks them together.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { Setup } from "../src/api";
import { levelWith } from "../src/compare";
import { initial } from "../src/state";
import { app, res, ui } from "../src/store";
import { recommendBlock } from "../src/views/choice";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;

/** The recommendation's card with two passing parts alike but for their losses. */
function card(first: number, second: number, level?: number): string {
  const proposal = structuredClone(answers.proposal) as unknown as NonNullable<typeof res.proposal>;
  const one = proposal.candidates.find((c) => c.result && c.level === "ok")!;
  const two = structuredClone(one);
  Object.assign(two, { id: `${one.id}-other`, name: "The other part" });
  one.result!.loss = first;
  two.result!.loss = second;
  proposal.candidates = [one, two];
  if (level === undefined) delete (proposal as { level?: number }).level;
  else proposal.level = level;
  Object.assign(res, { proposal });
  return recommendBlock();
}

beforeEach(() => {
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(ui, { recommend: true });
});

describe("the recommendation's loss difference", () => {
  it("reads 100 W against 102 W as level, at the engine's level and at the fallback", () => {
    for (const level of [0.05, undefined]) {
      const html = card(100, 102, level);
      expect(html).toContain("level with The other part within what the model tells apart");
      expect(html).not.toContain("less loss");
    }
  });

  it("says the difference once it is more than the level of the lower loss", () => {
    expect(card(100, 106, 0.05)).toContain("6.00 W less loss than The other part");
    expect(card(100, 105, 0.05)).toContain("level with The other part");
    expect(card(100, 102, 0.01)).toContain("2.00 W less loss than The other part");
  });
});

describe("two losses the engine does not tell apart", () => {
  it("are level at exactly the level, just under it, and either way round", () => {
    expect(levelWith(100, 105, 0.05)).toBe(true);
    expect(levelWith(105, 100, 0.05)).toBe(true);
    expect(levelWith(100, 104.999999, 0.05)).toBe(true);
    expect(levelWith(100, 100, 0)).toBe(true);
  });

  it("are apart just over the level", () => {
    expect(levelWith(100, 105.000001, 0.05)).toBe(false);
    expect(levelWith(1, 1.0500001, 0.05)).toBe(false);
  });

  it("are level at 1 W against 1.05 W, where the difference itself is a hair over a twentieth", () => {
    expect(1.05 - 1 > 0.05).toBe(true);
    expect(levelWith(1, 1.05, 0.05)).toBe(true);
    expect(card(1, 1.05, 0.05)).toContain("level with The other part within what the model tells apart");
  });
});
