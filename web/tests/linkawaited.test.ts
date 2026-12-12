// @vitest-environment happy-dom
// On the mains the link's voltage is the front end's answer: picking the washer once sent the
// drive's figures and its path at the 48 V that stood before it (a 422). Nothing is asked of the
// engine until the front end has answered; then the drive is asked at the link it holds.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

const fe = vi.hoisted(() => ({ done: null as ((v: unknown) => void) | null }));
vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const never = () => new Promise(() => undefined);
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "path", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(never)]));
  const frontEnd = vi.fn(() => new Promise((done) => (fe.done = done)));
  return { ...real, api: { ...api, frontEnd, mode: () => "server", keeps: () => true } };
});

import { api } from "../src/api";
import type { FrontEndAnswer, Setup, Suggest } from "../src/api";
import { compute } from "../src/engine";
import { pathNow } from "../src/actions/path";
import { initial } from "../src/state";
import { DESIGN } from "../src/steps";
import { app, res, ui } from "../src/store";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

const FRONT = {
  chosen: "boost",
  recommended: "boost",
  why: "",
  v_dc: 390,
  choices: [],
  result: { name: "Boost PFC", checks: [], loss: 9, v_dc: 390 },
  lever: null,
} as unknown as FrontEndAnswer;

const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  vi.useRealTimers();
  vi.mocked(api.stage).mockClear();
  vi.mocked(api.path).mockClear();
  fe.done = null;
  app.setup = structuredClone(setup);
  app.state = initial(app.setup);
  Object.assign(app.state, {
    supply: "mains",
    devices: ["example"],
    added: ["example"],
    lead: "example",
    application: "example",
    step: DESIGN,
    reached: DESIGN,
  });
  app.state.conditions.v_dc = 48;
  app.state.conditions.link_own = "";
  // The application's own suggestion is in: only the link is awaited.
  res.suggestion = { id: "example", data: { application: { id: "washer", mains: true } } as unknown as Suggest };
  Object.assign(res, { frontEnd: null, path: null });
  ui.firstApp = "";
});

describe("a drive on the mains waits for its link", () => {
  it("asks neither the drive nor its path at the bus that stood before the front end answered", async () => {
    await compute();
    expect(api.frontEnd).toHaveBeenCalled();
    expect(api.stage).not.toHaveBeenCalled();
    expect(pathNow()).toEqual({ answer: null, asking: true, fault: null });
    expect(api.path).not.toHaveBeenCalled();
  });

  it("asks the drive at the front end's link once it lands", async () => {
    vi.useFakeTimers();
    await compute();
    fe.done!(FRONT);
    await vi.advanceTimersByTimeAsync(500);
    expect(api.stage).toHaveBeenCalledTimes(1);
    const sent = vi.mocked(api.stage).mock.calls[0][0] as { conditions: { v_dc: number } };
    expect(sent.conditions.v_dc).toBe(390);
    vi.useRealTimers();
  });

  it("asks at once where the user typed the link, or off the mains", async () => {
    // The stage's answer never comes here: what is held is that it was asked.
    app.state.conditions.link_own = "1";
    void compute();
    await flush();
    expect(api.stage).toHaveBeenCalledTimes(1);
    app.state.conditions.link_own = "";
    app.state.supply = "one-way";
    void compute();
    await flush();
    expect(api.stage).toHaveBeenCalledTimes(2);
  });
});
