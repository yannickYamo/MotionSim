// @vitest-environment happy-dom
// What the product must do: each requirement drawn proposed or entered with its unit and why,
// the one primary that keeps them, a change sent with the load's requests and said with what it
// moved and Undo, a figure out of bounds said and not taken, and the entries kept and restored.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const never = () => new Promise(() => undefined);
  const names = ["stage", "proposal", "cycle", "fit", "map", "recommend", "capability", "path", "frontEnd"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(never)]));
  const more = { requirements: vi.fn(), loads: vi.fn(), suggest: vi.fn(), loadProposal: vi.fn(never) };
  return { ...real, api: { ...api, ...more, mode: () => "server", keeps: () => true } };
});

vi.mock("../src/engine", async (original) => ({
  ...(await original<typeof import("../src/engine")>()),
  schedule: vi.fn(),
}));

import { api } from "../src/api";
import type { LoadPreset, Requirement, RequirementsAnswer, Setup } from "../src/api";
import { reqAsked, reqMoved, reqWrong, requirementChanged, undoRequirement } from "../src/engine/requirements";
import { restore } from "../src/restore";
import { initial, KEY, save } from "../src/state";
import { DESIGN, REQUIREMENTS } from "../src/steps";
import { app, res } from "../src/store";
import { requirementsPanel, requirementsSaid } from "../src/views/requirements";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
const settle = () => new Promise((r) => setTimeout(r, 0));
const mocked = (f: unknown) => f as ReturnType<typeof vi.fn>;

const row = (id: string, label: string, unit: string, proposed: number, more: Partial<Requirement> = {}) => ({
  id,
  key: `drum.${id}`,
  label,
  unit,
  proposed,
  value: proposed,
  entered: false,
  low: proposed / 4,
  high: proposed * 2,
  why: `why ${id}`,
  moves: "load",
  ...more,
});

/** The engine's answer for the washer, with whatever was entered given back as entered. */
function answerFor(body: { requirements?: Record<string, number> }): RequirementsAnswer {
  const rows = [
    row("load", "Drum load", "kg dry", 8),
    row("spin", "Spin speed", "rpm", 1400),
    row("mains", "Mains", "V", 230, { moves: "supply" }),
  ];
  const given = body.requirements ?? {};
  const requirements = rows.map((r) =>
    r.key in given ? { ...r, value: given[r.key], entered: true } : r,
  ) as Requirement[];
  return { application: "drum", label: "Washing machine, direct drive", requirements };
}

const washer = (spin: number, tumble: number): LoadPreset =>
  ({
    id: "drum",
    label: "Washing machine",
    about: "",
    link: "",
    fields: [],
    start_angle_deg: 0,
    load: { gear_ratio: 1, inertia: 0.6, tumble: { mass: tumble, radius: 0.25 } },
    segments: [],
    phases: [{ name: "spin", repeat: 1, segments: [{ duration: 300, speed_start: spin, speed_end: spin }] }],
    start: "sensor",
    usage: { per_year: 220, unit: "runs", said: "" },
    why: [],
    duration: 1800,
    motor: { kind: "pmsm", v_dc: 325, own_v_dc: 325, values: {}, point: { rpm: spin, torque: 2.76 } },
    runs: null,
  }) as unknown as LoadPreset;

const store = new Map<string, string>();

beforeEach(() => {
  store.clear();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  });
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  document.body.innerHTML = `<div id="app"><main id="panel"></main></div>`;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(app.state, { step: REQUIREMENTS, reached: REQUIREMENTS, loadKind: "drum" });
  Object.assign(reqAsked, { key: "", answer: null, fault: "" });
  reqMoved.now = null;
  reqWrong.clear();
  res.presets = null;
  res.suggestion = null;
  mocked(api.requirements).mockReset();
  mocked(api.requirements).mockImplementation((body: { requirements?: Record<string, number> }) =>
    Promise.resolve(answerFor(body)),
  );
  mocked(api.loads).mockReset();
  mocked(api.suggest).mockReset();
});

/** The panel drawn once the engine's answer for the requirements as they stand has come. */
async function drawn(): Promise<HTMLElement> {
  requirementsPanel();
  await settle();
  const panel = document.querySelector<HTMLElement>("#panel")!;
  panel.innerHTML = requirementsPanel();
  return panel;
}

describe("what it must do, drawn", () => {
  it("says it is reading until the engine answers, then each requirement proposed with its unit and why", async () => {
    expect(requirementsPanel()).toContain("Reading what it must do.");
    const panel = await drawn();
    const boxes = [...panel.querySelectorAll<HTMLInputElement>("input[data-req]")];
    expect(boxes.map((b) => b.dataset.req)).toEqual(["drum.load", "drum.spin", "drum.mains"]);
    expect(boxes.map((b) => b.value)).toEqual(["8", "1400", "230"]);
    const spin = boxes[1].closest(".field")!;
    expect(spin.querySelector("label")!.textContent).toBe("Spin speed");
    expect(spin.querySelector(".unit")!.textContent).toBe("rpm");
    // Proposed for its class is said once, over the boxes, not under each.
    expect(spin.querySelector(".help")!.textContent).not.toContain("Proposed for its class");
    expect(panel.textContent.match(/proposed for its class/gi)).toHaveLength(1);
    expect(spin.querySelector(".help")!.textContent).toContain("Why spin.");
    expect(boxes[1].getAttribute("aria-describedby")).toBe(spin.querySelector(".help")!.id);
    expect(panel.querySelector("h2")!.textContent).toBe("What it must do");
  });

  it("has one primary, at the foot, which keeps them and goes on to the design", async () => {
    const panel = await drawn();
    const primaries = panel.querySelectorAll("button.primary");
    expect(primaries).toHaveLength(1);
    expect(primaries[0].textContent).toBe("Keep these and design it");
    expect((primaries[0] as HTMLElement).dataset.step).toBe(String(DESIGN));
    expect(primaries[0].closest(".actions")).not.toBeNull();
  });

  it("says an entered requirement is held, with its proposal beside it, and the answer's line names it", async () => {
    app.state.requirements = { "drum.spin": 1200 };
    const panel = await drawn();
    const spin = panel.querySelector<HTMLInputElement>('input[data-req="drum.spin"]')!;
    expect(spin.value).toBe("1200");
    expect(spin.closest(".field")!.textContent).toContain("Entered, held; proposed 1400 rpm.");
    expect(requirementsSaid()).toBe("drum load 8 kg dry, spin speed 1200 rpm (yours), mains 230 V");
  });

  it("asks the engine with the application, the design point and what was entered", async () => {
    app.state.requirements = { "drum.spin": 1200 };
    await drawn();
    expect(mocked(api.requirements).mock.calls[0][0]).toMatchObject({
      application: "drum",
      requirements: { "drum.spin": 1200 },
    });
  });
});

describe("a requirement changed", () => {
  it("is kept, sent with the loads, and says what moved against what was, with Undo", async () => {
    res.presets = { key: "old", list: [washer(1400, 8)] };
    mocked(api.loads).mockResolvedValue({ loads: [washer(1600, 8)] });
    const panel = await drawn();
    const spin = panel.querySelector<HTMLInputElement>('input[data-req="drum.spin"]')!;
    spin.value = "1600";
    const done = requirementChanged(spin);
    expect(app.state.requirements).toEqual({ "drum.spin": 1600 });
    expect(requirementsPanel()).toContain("Spin speed at 1600 rpm: working out what moved.");
    await done;
    expect(mocked(api.loads).mock.calls.at(-1)![5]).toEqual({ "drum.spin": 1600 });
    const said = (await drawn()).querySelector(".path-moved")!.textContent;
    expect(said).toContain("top speed 1600 rpm (was 1400 rpm)");
    expect(said).toContain("motor's point 2.76 N·m at 1600 rpm (was 2.76 N·m at 1400 rpm)");
    expect(JSON.parse(store.get(KEY)!).requirements).toEqual({ "drum.spin": 1600 });
    await undoRequirement();
    expect(app.state.requirements).toBeUndefined();
    expect(reqMoved.now).toBeNull();
  });

  it("asks again what suits the part when the supply it runs from is asked to change", async () => {
    mocked(api.suggest).mockResolvedValue({ v_supply: 170, motors: {} });
    Object.assign(app.state, { devices: ["example"], added: ["example"], lead: "example" });
    const panel = await drawn();
    const mains = panel.querySelector<HTMLInputElement>('input[data-req="drum.mains"]')!;
    mains.value = "120";
    await requirementChanged(mains);
    expect(mocked(api.suggest).mock.calls.at(-1)).toEqual(["example", "", { "drum.mains": 120 }]);
  });

  it("emptied, goes back to its proposal", async () => {
    app.state.requirements = { "drum.spin": 1200 };
    const panel = await drawn();
    const spin = panel.querySelector<HTMLInputElement>('input[data-req="drum.spin"]')!;
    spin.value = "";
    await requirementChanged(spin);
    expect(app.state.requirements).toBeUndefined();
    expect(reqMoved.now?.what).toBe("Spin speed back to its proposal");
  });

  it("out of its bounds is said beside its box and not taken", async () => {
    const panel = await drawn();
    const spin = panel.querySelector<HTMLInputElement>('input[data-req="drum.spin"]')!;
    spin.value = "9000";
    await requirementChanged(spin);
    expect(app.state.requirements).toBeUndefined();
    expect(api.loads).not.toHaveBeenCalled();
    const again = await drawn();
    const box = again.querySelector<HTMLInputElement>('input[data-req="drum.spin"]')!;
    expect(box.value).toBe("9000");
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(box.closest(".field")!.classList.contains("is-wrong")).toBe(true);
    expect(again.querySelector(".said-wrong")!.textContent).toBe("Spin speed is 350 to 2800 rpm. Kept: 1400 rpm.");
    // The primary never goes on in silence: it names the figure kept, described by the limit at the box.
    const primary = again.querySelector<HTMLButtonElement>(".actions .primary")!;
    expect(primary.textContent).toBe("Design it with 1400 rpm kept");
    expect(primary.getAttribute("aria-describedby")).toBe(again.querySelector(".said-wrong")!.id);
    expect(box.getAttribute("aria-describedby")).toContain(again.querySelector(".said-wrong")!.id);
  });
});

describe("the requirements kept", () => {
  it("come back as they were saved", () => {
    app.state.requirements = { "drum.spin": 1200, "home_battery.solar": 8 };
    save(app.state);
    expect(restore(setup).requirements).toEqual({ "drum.spin": 1200, "home_battery.solar": 8 });
  });

  it("keep only names of requirements with finite figures, and none kept is none entered", () => {
    store.set(KEY, JSON.stringify({ ...initial(setup), requirements: { "drum.spin": "fast", bad: 3, "a.b": 2 } }));
    expect(restore(setup).requirements).toEqual({ "a.b": 2 });
    store.set(KEY, JSON.stringify({ ...initial(setup), requirements: [1, 2] }));
    expect(restore(setup).requirements).toBeUndefined();
    store.set(KEY, JSON.stringify(initial(setup)));
    expect(restore(setup).requirements).toBeUndefined();
  });
});
