// The engine's worker stopping while a request is with it: whoever waits hears why at once, and
// whoever asks afterwards has a fresh worker started for them.
import { beforeEach, describe, expect, it, vi } from "vitest";

interface Posted {
  id?: number;
  route?: string;
  start?: unknown;
}
class FakeWorker {
  static made: FakeWorker[] = [];
  posted: Posted[] = [];
  onmessage: ((e: { data: unknown }) => void) | null = null;
  onerror: ((e: { message: string }) => void) | null = null;
  constructor() {
    FakeWorker.made.push(this);
  }
  terminated = false;
  postMessage(m: Posted) {
    this.posted.push(m);
  }
  terminate() {
    this.terminated = true;
  }
  /** The requests handed to the engine, without the message that started it. */
  get asked() {
    return this.posted.filter((m) => !m.start);
  }
}

async function started() {
  vi.resetModules();
  FakeWorker.made = [];
  const mod = await import("../src/api/worker");
  const ready = mod.startWorker(() => undefined, []);
  const w = FakeWorker.made[0];
  w.onmessage!({ data: { ready: true } });
  await ready;
  return { ...mod, w };
}
const tick = () => new Promise((r) => setTimeout(r, 5));
const failure = (p: Promise<unknown>) =>
  p.then(
    () => "answered",
    (e: Error) => e.message,
  );

beforeEach(() => {
  vi.stubGlobal("document", { baseURI: "http://host/" });
  vi.stubGlobal("Worker", FakeWorker);
});

describe("the engine's worker stopping mid-request", () => {
  it("fails the request it was answering and the ones waiting behind it, each with the reason", async () => {
    const { askWorker, w } = await started();
    const first = failure(askWorker("/api/stage", { a: 1 }));
    const second = failure(askWorker("/api/cycle", {}));
    expect(w.asked.map((m) => m.route)).toEqual(["/api/stage"]); // one at a time: the second waits
    w.onerror!({ message: "out of memory" });
    expect(await first).toBe("the engine in this browser stopped: out of memory");
    expect(await second).toBe("the engine in this browser stopped: out of memory");
  });

  it("starts a fresh worker for a later request, with the parts kept by then, and answers it there", async () => {
    const { askWorker, startWorker } = await started();
    FakeWorker.made = [];
    let kept = [{ id: "first" }];
    const ready = startWorker(
      () => undefined,
      kept as never,
      () => kept as never,
    );
    const w = FakeWorker.made[0];
    w.onmessage!({ data: { ready: true } });
    await ready;
    const pending = failure(askWorker("/api/stage", {}));
    w.onerror!({ message: "" });
    expect(await pending).toBe("the engine in this browser stopped: it could not be started");
    kept = [{ id: "first" }, { id: "second" }];
    const later = askWorker("/api/stage", { b: 2 });
    const queued = askWorker("/api/cycle", {});
    expect(FakeWorker.made).toHaveLength(2);
    const fresh = FakeWorker.made[1];
    expect(w.terminated).toBe(true);
    expect(w.asked).toHaveLength(1); // the later request never reached the stopped worker
    expect(fresh.posted).toEqual([{ start: expect.objectContaining({ parts: kept }) }]);
    // Nothing is handed to the fresh worker until it can answer.
    await tick();
    expect(fresh.asked).toHaveLength(0);
    fresh.onmessage!({ data: { ready: true } });
    await tick();
    expect(fresh.asked.map((m) => m.route)).toEqual(["/api/stage"]);
    fresh.onmessage!({ data: { id: fresh.asked[0].id, status: 200, body: { ok: 1 } } });
    expect(await later).toEqual({ status: 200, body: { ok: 1 } });
    fresh.onmessage!({ data: { id: fresh.asked[1].id, status: 200, body: { ok: 2 } } });
    expect(await queued).toEqual({ status: 200, body: { ok: 2 } });
    expect(FakeWorker.made).toHaveLength(2);
  });

  it("fails the requests waiting on a fresh worker that cannot start, and tries again for the next", async () => {
    const { askWorker, w } = await started();
    w.onerror!({ message: "out of memory" });
    const later = failure(askWorker("/api/stage", {}));
    FakeWorker.made[1].onmessage!({ data: { failed: "the engine's files did not arrive" } });
    expect(await later).toBe("the engine in this browser stopped: the engine's files did not arrive");
    void failure(askWorker("/api/stage", {}));
    expect(FakeWorker.made).toHaveLength(3);
  });

  it("drops an answer that arrives for the request after the worker stopped", async () => {
    const { askWorker, w } = await started();
    const pending = failure(askWorker("/api/stage", {}));
    w.onerror!({ message: "out of memory" });
    w.onmessage!({ data: { id: w.asked[0].id, status: 200, body: {} } });
    expect(await pending).toBe("the engine in this browser stopped: out of memory");
  });
});
