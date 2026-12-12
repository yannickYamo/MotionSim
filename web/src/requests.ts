// The one request layer. Whatever on the page asks the engine and may ask again (an answer
// for the inputs as they stand, a search with its steps, a swap) asks on a line: the request
// before it on the same line is let go (the latest wins), the same question still on its way
// is not asked twice, and a server that could not be reached is tried again where the caller
// says so. A request let go answers LET_GO and never throws: no view looks at an abort.

import { Unreachable } from "./api/answers";

/** What a request answers once it was let go: superseded on its line, or dropped. */
export const LET_GO: unique symbol = Symbol("let go");
export type Got<T> = T | typeof LET_GO;

/** Whether an answer came, and is still the one wanted. */
export const got = <T>(v: Got<T>): v is T => v !== LET_GO;

export interface Asking {
  /** What is asked, said in one string: the same key still on its way is not asked again. */
  key?: string;
  /** How many times more a server that could not be reached is tried. None, unless said. */
  retries?: number;
  /** The wait before each such try, ms. */
  wait?: number;
}

/** The wait before a server that could not be reached is tried again. */
export const RETRY_MS = 400;

type Call<T> = (signal: AbortSignal) => Promise<T>;
interface Asked {
  key: string | undefined;
  stop: AbortController;
  answer: Promise<unknown>;
}

const pause = (ms: number, signal: AbortSignal): Promise<void> =>
  new Promise((done) => {
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), done()), { once: true });
  });

/** The call made, and made again while the server cannot be reached and tries are left. */
async function tried<T>(call: Call<T>, signal: AbortSignal, { retries = 0, wait = RETRY_MS }: Asking): Promise<T> {
  for (let left = retries; ; left--) {
    try {
      return await call(signal);
    } catch (e) {
      if (signal.aborted || left <= 0 || !(e instanceof Unreachable)) throw e;
      await pause(wait, signal);
      if (signal.aborted) throw e; // let go while it waited: not tried again
    }
  }
}

/** One line of requests: one on its way at a time, and the latest asked is the one wanted. */
export class Line {
  private now: Asked | null = null;

  /** Whether a request on this line is on its way. */
  get asking(): boolean {
    return this.now !== null;
  }

  /** The key of the request on its way, where it was given one. */
  get key(): string | undefined {
    return this.now?.key;
  }

  /** Ask. The request before it on this line is let go; the same key still on its way is
   *  joined, not asked again. Answers LET_GO where this request was let go before it came;
   *  throws what the call threw only while it is still the one wanted. */
  ask<T>(call: Call<T>, asking: Asking = {}): Promise<Got<T>> {
    const before = this.now;
    if (before && asking.key !== undefined && before.key === asking.key) return before.answer as Promise<Got<T>>;
    before?.stop.abort();
    const stop = new AbortController();
    const mine: Asked = { key: asking.key, stop, answer: Promise.resolve(LET_GO) };
    this.now = mine;
    mine.answer = this.settled(mine, tried(call, stop.signal, asking));
    return mine.answer as Promise<Got<T>>;
  }

  private async settled<T>(mine: Asked, work: Promise<T>): Promise<Got<T>> {
    try {
      const value = await work;
      return this.wanted(mine) ? value : LET_GO;
    } catch (e) {
      if (!this.wanted(mine)) return LET_GO;
      throw e;
    } finally {
      if (this.now === mine) this.now = null;
    }
  }

  private wanted(mine: Asked): boolean {
    return this.now === mine && !mine.stop.signal.aborted;
  }

  /** Let the request on its way go: it stops where it can, and answers LET_GO. */
  letGo(): void {
    this.now?.stop.abort();
    this.now = null;
  }
}

/** Requests that go side by side and are let go together: each on a line of its own. */
export class Lines {
  private readonly out = new Set<Line>();

  ask<T>(call: Call<T>, asking: Asking = {}): Promise<Got<T>> {
    const line = new Line();
    this.out.add(line);
    return line.ask(call, asking).finally(() => this.out.delete(line));
  }

  /** How many are on their way. */
  get asking(): number {
    return this.out.size;
  }

  letGo(): void {
    for (const line of this.out) line.letGo();
    this.out.clear();
  }
}
