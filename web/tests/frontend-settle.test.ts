// @vitest-environment happy-dom
// A part put under test while the drive is on the last part's mains: nothing is asked of the front
// end until the part's suggestion has settled its supply and point. The robot joint's 100 V part
// picked after the washer was asked for a front end on the washer's mains and motor, and refused.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = ["suggest", "frontEnd", "stage", "proposal", "cycle", "loads", "fit", "map", "recommend", "capability"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  return { ...real, api: { ...api, mode: () => "server", keeps: () => true, forget: vi.fn(), remember: vi.fn() } };
});

import type { Setup, Suggest } from "../src/api";
import { api } from "../src/api";
import { asked, linkAwaited } from "../src/actions/frontend";
import { suggestFor } from "../src/engine/suggest";
import { initial } from "../src/state";
import { app, res } from "../src/store";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const suits = fixture("suggest-apps") as Record<string, Suggest>;
const mock = api as unknown as Record<string, ReturnType<typeof vi.fn>>;
const settle = async () => {
  for (let k = 0; k < 10; k++) await new Promise((r) => setTimeout(r, 0));
};

/** The washer's drive on the mains, then this part put under test, as picking its application does. */
function onTheWashersMains(part: string): void {
  app.setup = setup;
  app.state = initial(setup);
  Object.assign(app.state, { supply: "mains", application: part, devices: [part], added: [part], lead: part });
  res.suggestion = null;
  res.frontEnd = null;
}

beforeEach(() => {
  for (const f of Object.values(mock)) if (typeof f?.mockReset === "function") f.mockReset();
  mock.frontEnd.mockImplementation(() => new Promise(() => undefined));
});

describe("the front end, for a part just put under test", () => {
  it("is not asked on the last part's mains while the part's own supply is being settled", async () => {
    onTheWashersMains("example-mosfet");
    let give!: (s: Suggest) => void;
    mock.suggest.mockImplementation(() => new Promise<Suggest>((a) => (give = a)));
    const done = suggestFor();
    expect(asked()).toBeNull();
    expect(linkAwaited()).toBe(true);
    give(suits["example-mosfet"]);
    await done;
    await settle();
    // The joint's part is fed from a DC supply: no front end is asked at all.
    expect(app.state.supply).not.toBe("mains");
    expect(mock.frontEnd).not.toHaveBeenCalled();
  });

  it("is asked once the part's suggestion keeps it on the mains, with that part", async () => {
    onTheWashersMains("example");
    mock.suggest.mockResolvedValue(suits.example);
    await suggestFor();
    await settle();
    expect(app.state.supply).toBe("mains");
    expect(asked()?.body.device).toBe("example");
  });
});
