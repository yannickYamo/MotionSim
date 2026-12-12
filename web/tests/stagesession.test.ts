// @vitest-environment happy-dom
// The stages' parts (D292) in the session shared with a coding agent: a part the agent sets on a
// stage alone has the page ask its list of parts again, and a stage's part the page does not
// hold is let go, as the drive's parts are.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  return { ...real, api: { ...api, setup: vi.fn(), mode: () => "server", keeps: () => true, forget: vi.fn() } };
});

import { api } from "../src/api";
import type { DeviceSummary, Setup } from "../src/api";
import { startShared } from "../src/session";
import { stopSession } from "../src/session/sync";
import { initial } from "../src/state";
import { app, draw } from "../src/store";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const theirs: DeviceSummary = { ...structuredClone(setup.devices[0]), id: "agent-part", name: "Agent's part" };

const answer = (status: number, body: unknown) =>
  Promise.resolve({ ok: status === 200, status, json: () => Promise.resolve(body) });
const session = { design: null as unknown };

const settled = async () => {
  for (let k = 0; k < 20; k++) await new Promise((r) => setTimeout(r, 0));
};

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (url === "api/session" && (init?.method ?? "GET") === "GET")
      return answer(200, { version: 3, doc: { design: session.design, lab: null } });
    if (url === "api/session") return answer(200, { version: 4, changed: [], rebased: false, overwrote: [] });
    return answer(404, { error: "no such address" });
  });
  vi.stubGlobal(
    "WebSocket",
    class {
      close() {}
    },
  );
  document.body.innerHTML = `<div id="app"></div>`;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  for (const k of Object.keys(draw) as (keyof typeof draw)[]) (draw as Record<string, unknown>)[k] = () => undefined;
});

afterEach(() => stopSession());

it("asks for the parts again when the agent sets a part on a stage alone, and lets go of one not held", async () => {
  const design = initial(setup);
  design.stageOwn = { boost: ["agent-part"], charger: ["nowhere"] };
  design.conditions.fe_device = "nowhere";
  session.design = design;
  vi.mocked(api.setup).mockResolvedValue({ ...structuredClone(setup), devices: [...setup.devices, theirs] });
  await startShared();
  await settled();
  expect(api.setup).toHaveBeenCalled();
  expect(app.state.stageOwn).toEqual({ boost: ["agent-part"] });
  expect(app.state.conditions.fe_device).toBe("");
});
