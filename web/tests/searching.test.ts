import { afterEach, describe, expect, it, vi } from "vitest";
import { searchSettled, searching } from "../src/engine/searching";

describe("the bench day after the load search", () => {
  afterEach(() => {
    searching.on = false;
    vi.useRealTimers();
  });

  it("waits while the search is on its way, and goes the moment it is done", async () => {
    vi.useFakeTimers();
    searching.on = true;
    let gone = false;
    void searchSettled(new AbortController().signal).then(() => (gone = true));
    await vi.advanceTimersByTimeAsync(1000);
    expect(gone).toBe(false);
    searching.on = false;
    await vi.advanceTimersByTimeAsync(250);
    expect(gone).toBe(true);
  });

  it("goes at once when stopped", async () => {
    searching.on = true;
    const stop = new AbortController();
    stop.abort();
    await expect(searchSettled(stop.signal)).resolves.toBeUndefined();
  });
});
