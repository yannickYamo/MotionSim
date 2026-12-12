// @vitest-environment happy-dom
// The rail's sixth station: it opens the control lab every time it is pressed, from any step,
// once the scheme for the design is known; not only the first time.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const RESULTS = 5;
const page = vi.hoisted(() => ({
  step: 2,
  opened: 0,
  left: null as string | null,
}));

vi.mock("../src/actions", () => ({
  goTo: vi.fn((k: number) => {
    page.step = k;
  }),
}));
vi.mock("../src/steps", () => ({ RESULTS: 5, WALK: 3 }));
vi.mock("../src/state", () => ({
  request: () => ({ rpm: 3000 }),
  motionRequest: () => ({ load: {} }),
}));
vi.mock("../src/store", () => ({
  app: {
    get state() {
      return { step: page.step, devices: ["part"], loadPicked: null, reached: 6 };
    },
  },
  conditionsGiven: () => true,
  pending: () => false,
  res: { blocked: null, fault: null },
  focused: () => ({ id: "part", name: "a part", result: {} }),
  underTest: () => "part",
  draw: { panel: vi.fn(), rail: vi.fn() },
}));
// The tests alias the lab's one question to a quiet stand-in (vite.config.ts): it answers here.
vi.mock("./control.quiet", () => ({
  askPresets: vi.fn(async () => (await import("./fixtures/control-presets.json")).default),
}));
vi.mock("../src/control/lab", () => ({
  mount: vi.fn(() => {
    page.opened += 1;
  }),
  unmount: vi.fn(),
  // The scheme the lab was left on, once it has been opened: null until then.
  openOn: () => page.left,
}));

const { api } = await import("../src/api");
const { controlEntry, controlReady, fromRail } = await import("../src/control/entry");

const frame = () => new Promise((done) => requestAnimationFrame(() => done(null)));
const settle = async () => {
  for (let k = 0; k < 4; k++) {
    await frame();
    await Promise.resolve();
  }
};
const shut = () => document.querySelector<HTMLDialogElement>("dialog.control-lab")?.close();

beforeEach(() => {
  vi.spyOn(api, "mode").mockReturnValue("server");
  page.step = RESULTS;
  page.opened = 0;
});

afterEach(() => {
  shut();
  vi.restoreAllMocks();
});

describe("the rail's Control station", () => {
  it("opens the lab every time it is pressed, from the results and from every step before them", async () => {
    // The results ask which scheme suits the design: the lab can open once it is known.
    controlEntry();
    await vi.waitFor(() => expect(controlReady()).toBe(true));
    fromRail();
    await vi.waitFor(() => expect(page.opened).toBe(1));
    shut();
    // Opened and shut once, the station still opens it, from each of steps 1 to 4.
    for (const step of [1, 2, 3, 4]) {
      page.step = step;
      const before = page.opened;
      fromRail();
      expect(page.step).toBe(RESULTS);
      await settle();
      await vi.waitFor(() => expect(page.opened).toBe(before + 1));
      shut();
    }
  });
});

describe("the lab and the browser's Back", () => {
  it("makes an entry when it opens and takes it back when shut by its own press", async () => {
    controlEntry();
    await vi.waitFor(() => expect(controlReady()).toBe(true));
    const push = vi.spyOn(history, "pushState");
    const back = vi.spyOn(history, "back").mockImplementation(() => undefined);
    fromRail();
    await vi.waitFor(() => expect(page.opened).toBe(1));
    expect(push).toHaveBeenCalledWith(expect.objectContaining({ lab: true }), "");
    vi.spyOn(history, "state", "get").mockReturnValue({ lab: true });
    shut();
    expect(back).toHaveBeenCalledTimes(1);
  });
});

describe("the rail's panel after a Reset", () => {
  it("names no scheme of the design that was cleared", async () => {
    const { controlStatus } = await import("../src/control/entry");
    const { carry } = await import("../src/control/carry");
    controlEntry();
    await vi.waitFor(() => expect(controlReady()).toBe(true));
    expect(controlStatus().scheme).not.toBe("");
    // Left on another scheme, the lab opens on that one again: the station names it, and the
    // results say so beside the scheme recommended.
    const recommended = controlStatus().scheme;
    fromRail();
    await vi.waitFor(() => expect(page.opened).toBeGreaterThan(0));
    page.left = "Direct torque control";
    expect(controlStatus().scheme).toBe("Direct torque control");
    expect(controlEntry()).toContain(recommended);
    expect(controlEntry()).toContain("The lab is on <b>Direct torque control</b>, as you left it.");
    page.left = null;
    carry.clear();
    expect(controlReady()).toBe(false);
    expect(controlStatus()).toMatchObject({ scheme: "" });
    expect(controlStatus().state).not.toBe("ready");
  });
});

describe("the lab's place on the answer", () => {
  it("holds the room of its Why while the scheme is chosen, with no press: the foot's opens the lab", async () => {
    const rows = (html: string) => {
      const el = document.createElement("div");
      el.innerHTML = html;
      return [".place-more", ".place-presses"].map((s) => el.querySelectorAll(s).length);
    };
    const waiting = controlEntry();
    expect(waiting).toContain("place-hold");
    // Each once in what it says now, and once in the unseen room it holds.
    expect(rows(waiting)).toEqual([2, 0]);
    await vi.waitFor(() => expect(controlReady()).toBe(true));
    const chosen = controlEntry();
    expect(chosen.split("place-ghost")[0]).not.toContain("place-hold");
    expect(rows(chosen)).toEqual([2, 0]);
  });

  it("holds, in every state, the room of its words while the scheme is chosen, unseen", async () => {
    const ghost = (html: string) => {
      const el = document.createElement("div");
      el.innerHTML = html;
      const g = el.querySelector(".place-room > .place-ghost");
      return { inert: g?.hasAttribute("inert"), hidden: g?.getAttribute("aria-hidden"), text: g?.textContent };
    };
    const waiting = ghost(controlEntry());
    await vi.waitFor(() => expect(controlReady()).toBe(true));
    const chosen = ghost(controlEntry());
    for (const g of [waiting, chosen]) {
      expect(g).toMatchObject({ inert: true, hidden: "true" });
      expect(g.text).toContain("Choosing a scheme for this design.");
    }
  });
});
