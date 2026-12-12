// @vitest-environment happy-dom
// One figure, one way of saying it: the headline is of the design the page shows, the Limits
// tab gives the gate drive and the capacitor the motion asks for, and a part says where its
// model came from.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, Cycle, Setup } from "../src/api";
import { api } from "../src/api";
import { initial } from "../src/state";
import { app, res, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { reviewBlock } from "../src/views/review";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.spyOn(api, "cooling").mockReturnValue(new Promise(() => {}));
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(ui, { firstRun: false, yourPart: false, recommend: false, review: null });
  res.proposal = structuredClone(answers.proposal) as unknown as typeof res.proposal;
  res.cycle = structuredClone(answers.cycle) as never;
  res.advised = structuredClone(answers.recommend.items) as never;
  const ids = res.proposal!.candidates.map((c) => c.id);
  Object.assign(app.state, { step: 7, reached: 7, tab: "proposal", devices: ids, added: ids, lead: ids[0] });
});

const text = (selector: string) => document.querySelector(selector)?.textContent?.replace(/\s+/g, " ") ?? "";

describe("the headline among several parts", () => {
  it("is of the design the page shows, by name, and not of the first in the ranking", () => {
    const [first, second] = res.proposal!.candidates;
    Object.assign(app.state, { focus: second.id, focusPicked: true });
    renderPanel();
    // Named as the part is, its first letter set as a headline's.
    const named = (name: string) => `${name.charAt(0).toUpperCase()}${name.slice(1)}: `;
    expect(text("#panel .verdict-line")).toContain(named(second.name));
    expect(text("#panel .verdict-line")).not.toContain(named(first.name));
    Object.assign(app.state, { focus: first.id });
    renderPanel(true);
    expect(text("#panel .verdict-line")).toContain(named(first.name));
  });
});

describe("the Limits tab's starting values", () => {
  const onLimits = (change: (c: Candidate, m: Cycle) => void) => {
    const c = res.proposal!.candidates[0];
    Object.assign(app.state, { devices: [c.id], added: [c.id], focus: c.id, tab: "limits" });
    res.proposal!.candidates = [c];
    change(c, res.cycle as unknown as Cycle);
    renderPanel();
    return text("#tab-body");
  };
  it("gives the turn-off resistor and the dead time the motion was judged with, where they are larger", () => {
    const said = onLimits((c, m) => {
      c.gate = { ...c.gate, kind: "chosen", rg_on: 8.2, rg_off: 47, v_drive: 12 };
      m.gate = { rg_off: 59, t_dead: 4.6e-7 };
    });
    expect(said).toContain("8.2 Ω on, 59 Ω off");
    expect(said).toContain("Sized for the motion's peak current");
    expect(said).not.toContain("47 Ω off");
  });
  it("keeps the design point's own where the motion asks no more", () => {
    const said = onLimits((c, m) => {
      c.gate = { ...c.gate, kind: "chosen", rg_on: 8.2, rg_off: 47, v_drive: 12 };
      m.gate = { rg_off: 47, t_dead: 3.8e-7 };
    });
    expect(said).toContain("8.2 Ω on, 47 Ω off");
    expect(said).not.toContain("Sized for the motion's peak current");
  });
  it("asks no link capacitance for the braking of a drive on a battery", () => {
    const braking = "to take the braking energy";
    expect(onLimits((_, m) => (m.summary.c_needed = 0.014))).toContain(braking);
    app.state.supply = "battery";
    expect(onLimits((_, m) => (m.summary.c_needed = 0.014))).not.toContain(braking);
  });
  it("says the peak current the checks hold against the ratings, with this part in the stage", () => {
    const said = onLimits((c) => {
      c.i_peak = 1.67;
      c.link = { capacitor_rms: 0.5, ripple_pp: 0.1 };
    });
    expect(said).toContain("A switch turns off up to 1.72 A");
  });
});

describe("what a part's model rests on", () => {
  const open = (id: string) => {
    ui.review = { id, data: { reading: null, conduction: null } as never, failed: "" };
    return reviewBlock();
  };
  it("says a typed part was typed in, and a made-up one is made up", () => {
    const made = app.setup.devices.find((d) => d.example)!;
    expect(open(made.id)).toContain("This is a made-up part");
    app.state.typedOf = { [made.id]: { kind: "mosfet" } };
    expect(open(made.id)).toContain("typed in from a few datasheet figures");
    expect(open(made.id)).not.toContain("came as a device file");
  });
});

describe("a made-up part on an assumed drive", () => {
  const alone = (example: boolean) => {
    const [first] = res.proposal!.candidates;
    res.proposal!.candidates = [first];
    Object.assign(app.state, { devices: [first.id], added: [first.id], lead: first.id });
    app.setup.devices.find((d) => d.id === first.id)!.example = example;
    renderPanel();
    return document.querySelector("#panel .verdict-line")!;
  };

  it("has its verdict said as an example's, and its pass not drawn as one", () => {
    const line = alone(true);
    // The part is named, and said to be an example's under its word.
    expect(line.textContent).toMatch(/^Made-up .+: Passes/);
    expect(line.textContent).toContain("on an assumed drive · example part");
    expect(line.classList.contains("is-example")).toBe(true);
  });

  it("is an example no longer once the part is the user's own, or the whole drive is", () => {
    expect(alone(false).textContent).not.toContain("example part");
    // The load alone confirmed, or the motor alone, leaves the rest assumed: still an example,
    // and its pass still not drawn in the pass colour.
    app.state.loadTouched = true;
    expect(alone(true).classList.contains("is-example")).toBe(true);
    app.state.loadTouched = false;
    app.state.kindPicked = true;
    expect(alone(true).textContent).toContain("example part");
    app.state.loadTouched = true;
    const line = alone(true);
    expect(line.textContent).not.toContain("example part");
    expect(line.classList.contains("is-example")).toBe(false);
  });
});

describe("a part of one's own on an application chosen", () => {
  it("is said to be outside the application's voltage class where the part is chosen", () => {
    const [made, mine] = app.setup.devices;
    Object.assign(made, { use: "washing machine", practice: { icon: "wash-machine", rows: [] } });
    Object.assign(app.state, { step: 3, application: made.id, devices: [mine.id], added: [mine.id], lead: mine.id });
    const application = { id: "drum", label: "Washing machine", start: "sensor", supply: "one-way" as const };
    const misfit = "It is rated 100 V, and a drive for a washing machine runs from about 325 V";
    res.suggestion = { id: mine.id, data: { v_supply: 48, motors: {}, application: { ...application, misfit } } };
    renderPanel();
    expect(text("#panel .chosen-for")).toBe("Application: washing machine. Change");
    expect(text("#panel .refusal.is-caution")).toContain("Not this application's voltage class. It is rated 100 V");
    expect(document.querySelector("#panel .refusal.is-caution")!.getAttribute("role")).toBe("alert");
    expect(document.querySelector("#panel .chosen-for [data-change-application]")).not.toBeNull();
    // A part that stands the supply is told nothing.
    res.suggestion.data.application = { ...application, fits: true, misfit: null };
    renderPanel();
    expect(document.querySelector("#panel .refusal.is-caution")).toBeNull();
    expect(text("#panel .chosen-for")).toBe("Application: washing machine. Change");
  });
});

describe("step 4 on an application chosen", () => {
  it("says the load is the application's and lists it first, until the user makes it their own", () => {
    const loads = (answers.loads as { loads: { id: string; label: string }[] }).loads;
    const mine = loads[loads.length - 1];
    const [part] = app.setup.devices;
    res.presets = { key: "k", list: loads as never };
    Object.assign(app.state, { step: 6, devices: [part.id], added: [part.id], loadKind: mine.id, loadTouched: false });
    const application = { id: mine.id, label: mine.label, start: "sensor", supply: "one-way" as const };
    res.suggestion = { id: part.id, data: { v_supply: 48, motors: {}, application } };
    renderPanel();
    expect(text("#panel .lead")).toContain(`The load of your application: ${mine.label.toLowerCase()}`);
    const first = document.querySelector("#panel .loads .kind")!;
    expect(first.querySelector(".kind-name")!.textContent).toContain(mine.label);
    expect(first.querySelector(".tag")!.textContent).toBe("this application");
    expect(first.classList.contains("is-on")).toBe(true);
    app.state.loadTouched = true;
    renderPanel();
    expect(text("#panel .lead")).toContain("Your duty");
  });
});

describe("the supply on step 3", () => {
  it("does not offer the mains to a part rated under its link, and says what the application runs from", () => {
    const [part] = app.setup.devices;
    Object.assign(part, { v_max: 100 });
    Object.assign(app.state, { step: 5, devices: [part.id], added: [part.id], supply: "one-way" });
    const application = { id: "joint", label: "Robot joint", start: "sensor", supply: "one-way" as const };
    res.suggestion = { id: part.id, data: { v_supply: 48, motors: {}, application } };
    renderPanel();
    const mains = document.querySelector<HTMLInputElement>('#panel input[name="supply-kind"][value="mains"]')!;
    expect(mains.disabled).toBe(true);
    expect(text("#supply-kind-h")).toContain("Usual for this application.");
    expect(text("#supply-kind-h")).toContain(
      "AC mains not offered: 230 V mains makes a 325 V link, over this part's 100 V.",
    );
    // A product that plugs into the wall opens on its rectified link, and is told the way to its front end.
    res.suggestion.data.application = { ...application, mains: true };
    renderPanel();
    expect(text("#supply-kind-h")).toContain("plugs into the mains: a power supply here stands for its rectified link");
    res.suggestion.data.application = application;
    // On another kind of supply, the application's own is named.
    app.state.supply = "battery";
    renderPanel();
    expect(text("#supply-kind-h")).toContain("This application (robot joint) usually runs from a DC power supply.");
    // A part that stands the link is offered the mains.
    part.v_max = 650;
    renderPanel();
    expect(document.querySelector<HTMLInputElement>('#panel input[value="mains"]')!.disabled).toBe(false);
    expect(text("#supply-kind-h")).not.toContain("not offered");
  });
});
