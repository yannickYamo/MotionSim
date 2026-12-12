// @vitest-environment happy-dom
// The answer covers the whole design: the power path is asked with what the motion draws, a
// part of it that fails fails the answer, its line is drawn with each block's mark above the
// findings, and each finding of the path goes to that part's row on the power path step.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../src/api", async (original) => {
  const real = await original<typeof import("../src/api")>();
  const names = ["stage", "proposal", "cycle", "suggest", "loads", "fit", "map", "recommend", "capability", "report"];
  const api = Object.fromEntries(names.map((n) => [n, vi.fn(() => new Promise(() => undefined))]));
  return { ...real, api: { ...api, path: vi.fn(), mode: () => "server", keeps: () => true } };
});

import { api, Refused } from "../src/api";
import type { LinkBlock, PathAnswer, Setup } from "../src/api";
import { forgetPath } from "../src/actions/path";
import { wire } from "../src/events";
import { initial } from "../src/state";
import { DESIGN, RESULTS } from "../src/steps";
import { app, res, ui } from "../src/store";
import { connect, frame, renderPanel, topBar } from "../src/views/render";
import { viaApi } from "./pathask.quiet";

const fixture = (name: string) => JSON.parse(readFileSync(`tests/fixtures/${name}.json`, "utf8"));
const setup = fixture("setup") as Setup;
const answers = fixture("answers") as Record<string, Record<string, unknown>>;
const asked = api.path as unknown as ReturnType<typeof vi.fn>;
const settle = () => new Promise((r) => setTimeout(r, 0));
const $ = <T extends Element = HTMLElement>(s: string) => document.querySelector<T>(s);

const block = (id: LinkBlock["id"], level: LinkBlock["level"], message: string): LinkBlock => ({
  id,
  name: id === "contactor" ? "Contactor" : id[0].toUpperCase() + id.slice(1),
  said: `the ${id}`,
  level,
  figures: {},
  checks: [{ level, topic: id, message, field: null }],
  assumed: [],
});

function path(contactor: LinkBlock["level"]): PathAnswer {
  return {
    stages: [
      { id: "source", name: "Source", kind: "battery", said: "48 V battery" },
      {
        id: "link",
        name: "DC link",
        level: contactor,
        capacitance: 470e-6,
        said: "the pack's own switches",
        blocks: [
          block("contactor", contactor, "it carries 52 A against its 40 A: take a contactor of 63 A"),
          block("fuse", "ok", "holds"),
        ],
      },
      { id: "inverter", name: "Inverter", part: "example-mosfet" },
      { id: "motor", name: "Motor", kind: "pmsm" },
    ],
    drawn: { i_rms: 52, i_peak: 80, from: "the motion" },
    link_usual: { precharge: false, contactor: true, fuse: true, sensing: true },
    assumed: [],
    level: contactor,
  };
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => undefined, removeItem: () => undefined });
  document.body.innerHTML = `<div id="app">${topBar()}${frame()}</div>`;
  connect();
  Element.prototype.scrollIntoView = () => undefined;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  Object.assign(app.state, {
    devices: ["example-mosfet"],
    added: ["example-mosfet"],
    lead: "example-mosfet",
    step: RESULTS,
    reached: RESULTS,
    focus: "example-mosfet",
    tab: "proposal",
  });
  // The design alone: its part's verdict is the whole design's, the path with it.
  const proposal = answers.proposal as { candidates: unknown[] };
  const alone = { ...proposal, candidates: proposal.candidates.slice(0, 1) };
  Object.assign(res, { stage: answers.stage.stage, advice: null, proposal: alone, cycle: answers.cycle });
  res.blocked = res.fault = res.waiting = null;
  res.stale = false;
  ui.notes.clear();
  ui.linkOpen = false;
  viaApi.on = true;
  forgetPath();
  asked.mockReset();
});

const headline = () => $("#panel .verdict-line")!;

describe("the answer and the power path", () => {
  it("gives no verdict while the path is worked out, and asks it with what the motion draws", () => {
    asked.mockReturnValue(new Promise(() => undefined));
    res.cycle = { ...(answers.cycle as object), drawn: { i_rms: 12, i_peak: 30 } } as never;
    renderPanel();
    // No word yet: its place is held in the line, and what is worked out is said under it.
    expect(headline().classList.contains("is-held")).toBe(true);
    expect(headline().querySelector(".v-word")!.textContent).toBe("");
    expect($("#panel .working-said")!.textContent).toContain("Working out the power path for the verdict");
    const body = asked.mock.calls[0][0] as { drawn?: unknown };
    expect(body.drawn).toEqual({ i_rms: 12, i_peak: 30 });
  });

  it("says how far the verdict has come in stages, then lands its box with a scale-in, once", async () => {
    let done: (v: unknown) => void = () => undefined;
    asked.mockReturnValue(new Promise((r) => (done = r)));
    renderPanel();
    const stages = [...document.querySelectorAll("#panel .working-said .v-stage")];
    expect(stages.map((e) => e.textContent)).toEqual(["Design point done", "Motion done", "Power path"]);
    expect(stages.map((e) => e.className)).toEqual(["v-stage is-done", "v-stage is-done", "v-stage is-on"]);
    done(path("ok"));
    await settle();
    expect($("#panel .verdict-head")!.classList.contains("box-enters")).toBe(true);
    await new Promise((r) => setTimeout(r, 260));
    renderPanel();
    expect($("#panel .verdict-head")!.classList.contains("box-enters")).toBe(false);
  });

  it("is ruled out where a part of the path fails, the part said first with the press to it", async () => {
    asked.mockResolvedValue(path("fail"));
    renderPanel();
    await settle();
    expect(headline().querySelector(".v-word")!.textContent).toBe("Ruled out");
    const first = $("#panel .first-line")!;
    expect(first.textContent).toContain("Power path · Contactor");
    expect(first.querySelector<HTMLButtonElement>("[data-to-path-part]")!.dataset.toPathPart).toBe("contactor");
  });

  it("says each judged stage, tinted, with its word and reason above the findings, each with its fix", async () => {
    asked.mockResolvedValue(path("fail"));
    renderPanel();
    await settle();
    // The model draws the stages: the answer says their verdicts, never a row of cards beside it.
    expect($("#panel .path-line")).toBeNull();
    const link = [...document.querySelectorAll("#panel .path-states .state-row")].find((r) =>
      r.textContent.includes("DC link"),
    )!;
    expect(link.classList.contains("state-fail")).toBe(true);
    expect(link.querySelector(".state-word")!.textContent).toBe("Ruled out");
    expect(link.querySelector(".state-said")!.textContent.length).toBeGreaterThan("DC link ".length);
    const findings = $("#panel .path-states")!.compareDocumentPosition($("#panel .finding-group")!);
    expect(findings & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const said = [...document.querySelectorAll("#panel .finding .f-line b")].map((b) => b.textContent);
    expect(said).toContain("Power path · Contactor");
    expect(said).not.toContain("Power path · Fuse");
  });

  it("names the control supplies with their state in a few words, never the engine's whole sentence", async () => {
    const said =
      "a bus over 60 V feeds a flyback with the gate-drive rail and 5 V as its outputs; " +
      "each high side gets an isolated bias";
    const answer = path("ok");
    answer.stages.splice(2, 0, {
      id: "aux",
      name: "Control supplies",
      said,
      gate: "isolated",
      level: "ok",
      rails: [{ id: "flyback", kind: "flyback", said: "", level: "ok", checks: [] }],
    });
    asked.mockResolvedValue(answer);
    renderPanel();
    await settle();
    const aux = [...document.querySelectorAll("#panel .path-states .state-row")].find((r) =>
      r.textContent.includes("Control supplies"),
    )!;
    expect(aux.classList.contains("state-ok")).toBe(true);
    expect(aux.querySelector(".state-word")!.textContent).toBe("Passes");
    expect(aux.textContent).not.toContain("gate-drive rail");
  });

  it("takes a finding of the path to that part's row, the link open and the keyboard there", async () => {
    wire();
    asked.mockResolvedValue(path("fail"));
    renderPanel();
    await settle();
    $<HTMLElement>("#panel .first-line [data-to-path-part]")!.click();
    expect(app.state.step).toBe(DESIGN);
    expect(ui.linkOpen).toBe(true);
    expect(document.activeElement).toBe($("#panel [data-link-row=contactor]"));
  });

  it("passes where every part of the path holds: the drive's own verdict stands", async () => {
    asked.mockResolvedValue(path("ok"));
    renderPanel();
    await settle();
    expect(headline().querySelector(".v-word")!.textContent).toBe("Passes");
    expect($("#panel .path-states .state-word")!.textContent).toBe("Passes");
    // The final answer offers the Design Pack of the drive on the page, its parts by their ids,
    // in its own place after the answer, not in the foot's export row.
    expect($("#panel .results-actions [data-design-pack]")).toBeNull();
    const pack = $<HTMLButtonElement>("#pack-place [data-design-pack]")!;
    expect(pack.disabled).toBe(false);
    const { drivePackRequest } = await import("../src/actions/designpack");
    const asking = drivePackRequest(app.state);
    expect(asking.devices).toEqual(["example-mosfet"]);
    expect(asking.motor && asking.conditions && asking.load).toBeTruthy();
  });
});

describe("every surface waits for the path, and a path that cannot be had is never judged", () => {
  it("says no word on the strip, the bar or aloud while the path is worked out", async () => {
    const { renderStage } = await import("../src/views/stage");
    const { barStatus } = await import("../src/views/rail");
    asked.mockReturnValue(new Promise(() => undefined));
    ui.announced = "";
    renderPanel();
    renderStage();
    expect($("#verdict-strip")!.textContent).toBe("Working out…");
    expect(barStatus()).toBe("Working…");
    expect($("#announce")!.textContent).toBe("");
    // Compare is not offered until the verdict is final: Export's menu holds it then (D409). The
    // next press keeps its place at the foot, unseen and not to be pressed.
    expect($("#panel [data-pin-a]")).toBeNull();
    const next = $("#panel .results-actions .primary") as HTMLButtonElement;
    expect(next.disabled && next.classList.contains("awaited") && next.getAttribute("aria-hidden") === "true").toBe(
      true,
    );
    expect(($("#panel [data-design-pack]") as HTMLButtonElement).disabled).toBe(true);
  });

  it("says the path was not worked out, with no verdict word, where it failed after an answer before it", async () => {
    const { barStatus } = await import("../src/views/rail");
    asked.mockResolvedValue(path("ok"));
    renderPanel();
    await settle();
    expect(headline().querySelector(".v-word")!.textContent).toBe("Passes");
    asked.mockRejectedValue(new TypeError("Failed to fetch"));
    app.state.link.fuse = "off";
    renderPanel(true);
    await settle();
    expect(res.path!.answer).toBeNull();
    expect(headline().classList.contains("path-unworked")).toBe(true);
    expect(headline().querySelector(".v-word")).toBeNull();
    expect(barStatus()).toBe("Working…");
  });

  it("asks the path once on the answer, with what the motion draws, not before the motion is in", () => {
    asked.mockReturnValue(new Promise(() => undefined));
    res.cycle = null;
    renderPanel();
    expect(asked).not.toHaveBeenCalled();
    res.cycle = { ...(answers.cycle as object), drawn: { i_rms: 12, i_peak: 30 } } as never;
    renderPanel(true);
    renderPanel(true);
    expect(asked).toHaveBeenCalledTimes(1);
    expect((asked.mock.calls[0][0] as { drawn?: unknown }).drawn).toEqual({ i_rms: 12, i_peak: 30 });
  });

  it("asks with the design's own motion whichever part is on the drawing among several", () => {
    asked.mockReturnValue(new Promise(() => undefined));
    Object.assign(app.state, { compare: "devices", focus: "example" });
    res.proposal = answers.proposal as never;
    res.cycles.set("example-mosfet", { ...(answers.cycle as object), drawn: { i_rms: 7, i_peak: 9 } } as never);
    renderPanel();
    expect((asked.mock.calls.at(-1)![0] as { drawn?: unknown }).drawn).toEqual({ i_rms: 7, i_peak: 9 });
    res.cycles.clear();
  });
});

describe("the line under the headline says what the headline counted", () => {
  it("names a design action of the path, never 'holds over the whole motion' under one", async () => {
    asked.mockResolvedValue(path("caution"));
    renderPanel();
    await settle();
    expect(headline().textContent).toContain("1 design action");
    const first = $("#panel .first-line")!;
    expect(first.classList.contains("caution")).toBe(true);
    expect(first.textContent).toContain("Power path · Contactor");
    expect(first.textContent).not.toContain("Holds over the whole motion");
    expect(first.querySelector<HTMLElement>("[data-to-path-part]")!.dataset.toPathPart).toBe("contactor");
  });

  it("names a check of the path the data leaves open, in the headline's tone", async () => {
    asked.mockResolvedValue(path("undecided"));
    renderPanel();
    await settle();
    expect(headline().querySelector(".v-word")!.textContent).toBe("Undecided on this data");
    const first = $("#panel .first-line")!;
    expect(first.classList.contains("undecided")).toBe(true);
    expect(first.textContent).toContain("Power path · Contactor");
  });

  it("counts the front end's level as the design run does: a failing front end rules the answer out", async () => {
    const answer = path("ok");
    answer.level = "fail";
    answer.stages.splice(1, 0, { id: "front_end", name: "Front end", level: "fail" });
    asked.mockResolvedValue(answer);
    renderPanel();
    await settle();
    expect(headline().querySelector(".v-word")!.textContent).toBe("Ruled out");
  });

  it("goes to the front end for its inductor, and offers no press for a control supply's rail", async () => {
    const answer = path("ok");
    const check = (topic: string) => ({ level: "caution" as const, topic, message: "close to its limit", field: null });
    answer.level = "caution";
    answer.stages.splice(1, 0, {
      id: "front_end",
      name: "Front end",
      level: "caution",
      inductor: { said: "", level: "caution", checks: [check("inductor")] },
    } as never);
    answer.stages.splice(3, 0, {
      id: "aux",
      name: "Control supplies",
      level: "caution",
      rails: [{ id: "flyback", kind: "flyback", said: "", level: "caution", checks: [check("bias")] }],
    } as never);
    asked.mockResolvedValue(answer);
    renderPanel();
    await settle();
    const rows = [...document.querySelectorAll("#panel .finding")];
    const of = (topic: string) => rows.find((r) => r.textContent.includes(`Power path · ${topic}`))!;
    const toFront = of("Inductor").querySelector<HTMLElement>("button.to-path")!;
    expect(toFront.dataset.step).toBe("5");
    expect(toFront.dataset.openFold).toBe("front-end");
    expect(of("Bias").querySelector("button.to-path")).toBeNull();
  });
});

describe("a path that cannot be built, and the path among several parts", () => {
  it("is said as a refusal, with no verdict word, its press to the box it names, flagged there", async () => {
    wire();
    const said = "a fuse of 0 A cannot carry the link's current";
    asked.mockRejectedValue(new Refused(said, "give its rating", "link.fuse_a"));
    renderPanel();
    await settle();
    expect(headline()).toBeNull();
    const refusal = $("#panel .path-refusal")!;
    expect(refusal.textContent).toContain("A fuse of 0 A");
    expect(refusal.textContent).not.toContain("Power path · Power path");
    expect($("#panel .verdict-head .v-word")).toBeNull();
    refusal.querySelector<HTMLElement>("[data-to-path-part]")!.click();
    expect(app.state.step).toBe(DESIGN);
    const box = $<HTMLInputElement>('#panel input[data-bind="link.fuse_a"]')!;
    expect(box.closest("details")!.open).toBe(true);
    expect(box.closest(".field")!.classList.contains("is-wrong")).toBe(true);
  });

  it("says the path once above the parts, as this link's, and leaves each part's word the drive's", async () => {
    res.proposal = answers.proposal as never;
    Object.assign(app.state, { compare: "devices", devices: ["example-mosfet", "example"] });
    asked.mockResolvedValue(path("fail"));
    renderPanel();
    await settle();
    const above = $("#panel .path-answer")!;
    expect(above.textContent).toContain("Ruled out");
    expect(above.textContent).toContain("for every part on it");
    expect(document.querySelectorAll("#panel .path-answer").length).toBe(1);
    expect(headline().querySelector(".v-word")!.textContent).not.toBe("Ruled out");
  });
});

describe("the engine", () => {
  it("works the answer out again through the store's hook, at once: no keystroke is waited for", async () => {
    const { reworkNow } = await import("../src/engine");
    const { rework } = await import("../src/store");
    expect(rework.now).toBe(reworkNow);
  });
});
