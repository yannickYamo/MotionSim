// The one request layer: the latest wins, a request let go says so and never throws, the same
// question on its way is not asked twice, and an unreachable server is tried again when asked.

import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";
import { Unreachable } from "../src/api";
import { got, LET_GO, Line, Lines } from "../src/requests";

/** A call whose answer the test gives, and which says whether it was stopped. */
function held<T>() {
  let give!: (v: T) => void;
  let fail!: (e: unknown) => void;
  const signals: AbortSignal[] = [];
  const call = (signal: AbortSignal) => {
    signals.push(signal);
    return new Promise<T>((yes, no) => {
      give = yes;
      fail = no;
    });
  };
  return { call, give: (v: T) => give(v), fail: (e: unknown) => fail(e), signals };
}

describe("a line of requests", () => {
  it("gives the answer of a request that is still the one wanted", async () => {
    const line = new Line();
    const a = held<number>();
    const asked = line.ask(a.call);
    expect(line.asking).toBe(true);
    a.give(7);
    expect(await asked).toBe(7);
    expect(line.asking).toBe(false);
  });

  it("lets the request before go when asked again: it is stopped and answers LET_GO", async () => {
    const line = new Line();
    const [a, b] = [held<number>(), held<number>()];
    const first = line.ask(a.call);
    const second = line.ask(b.call);
    expect(a.signals[0].aborted).toBe(true);
    a.give(1); // it answers late all the same
    b.give(2);
    expect(await first).toBe(LET_GO);
    expect(await second).toBe(2);
  });

  it("never throws for a request let go, whatever its call throws", async () => {
    const line = new Line();
    const a = held<number>();
    const asked = line.ask(a.call);
    line.letGo();
    expect(line.asking).toBe(false);
    a.fail(new DOMException("superseded", "AbortError"));
    expect(got(await asked)).toBe(false);
  });

  it("throws what the call threw while the request is the one wanted", async () => {
    const line = new Line();
    const a = held<number>();
    const asked = line.ask(a.call);
    a.fail(new Error("refused"));
    await expect(asked).rejects.toThrow("refused");
    expect(line.asking).toBe(false);
  });

  it("joins the same question still on its way, and asks a new one afresh", async () => {
    const line = new Line();
    const call = vi.fn(
      (signal: AbortSignal) => new Promise<string>((yes) => setTimeout(() => yes(String(signal.aborted)), 5)),
    );
    const one = line.ask(call, { key: "a" });
    const again = line.ask(call, { key: "a" });
    expect(again).toBe(one);
    expect(call).toHaveBeenCalledTimes(1);
    expect(line.key).toBe("a");
    const other = line.ask(call, { key: "b" });
    expect(call).toHaveBeenCalledTimes(2);
    expect(await one).toBe(LET_GO);
    expect(await other).toBe("false");
    // Once answered, the same key is a new question.
    void line.ask(call, { key: "b" });
    expect(call).toHaveBeenCalledTimes(3);
  });

  it("tries an unreachable server again as often as asked, and nothing else", async () => {
    const line = new Line();
    let calls = 0;
    const flaky = () => {
      calls += 1;
      return calls < 3 ? Promise.reject(new Unreachable()) : Promise.resolve("there");
    };
    expect(await line.ask(flaky, { retries: 2, wait: 0 })).toBe("there");
    expect(calls).toBe(3);
    calls = 0;
    await expect(line.ask(flaky, { retries: 1, wait: 0 })).rejects.toBeInstanceOf(Unreachable);
    expect(calls).toBe(2);
    const refused = vi.fn(() => Promise.reject(new Error("refused")));
    await expect(line.ask(refused, { retries: 3, wait: 0 })).rejects.toThrow("refused");
    expect(refused).toHaveBeenCalledTimes(1);
  });

  it("does not try again for a request let go while it waits to", async () => {
    const line = new Line();
    const call = vi.fn(() => Promise.reject(new Unreachable()));
    const asked = line.ask(call, { retries: 5, wait: 10_000 });
    await Promise.resolve();
    line.letGo();
    expect(await asked).toBe(LET_GO);
    expect(call).toHaveBeenCalledTimes(1);
  });
});

describe("requests side by side", () => {
  it("go together, each answered on its own, and are let go together", async () => {
    const lines = new Lines();
    const [a, b, c] = [held<number>(), held<number>(), held<number>()];
    const first = lines.ask(a.call);
    const second = lines.ask(b.call);
    expect(lines.asking).toBe(2);
    expect(a.signals[0].aborted).toBe(false); // the second does not let the first go
    a.give(1);
    expect(await first).toBe(1);
    expect(lines.asking).toBe(1);
    const third = lines.ask(c.call);
    lines.letGo();
    expect(b.signals[0].aborted && c.signals[0].aborted).toBe(true);
    b.give(2);
    c.fail(new Error("gone"));
    expect(await second).toBe(LET_GO);
    expect(await third).toBe(LET_GO);
    expect(lines.asking).toBe(0);
  });
});

describe("the layer is the only one that lets a request go", () => {
  const SRC = new URL("../src", import.meta.url).pathname;
  const files = (dir: string): string[] =>
    readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
      e.isDirectory() ? files(join(dir, e.name)) : /\.tsx?$/.test(e.name) ? [join(dir, e.name)] : [],
    );

  it("no file of the page but the layer makes an AbortController", () => {
    const own = files(SRC)
      .filter((f) => /\bAbortController\b/.test(readFileSync(f, "utf8")))
      .map((f) => f.slice(SRC.length + 1));
    expect(own).toEqual(["requests.ts"]);
  });
});
