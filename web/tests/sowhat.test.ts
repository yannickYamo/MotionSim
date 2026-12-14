// @vitest-environment happy-dom
// Each block's "so what" (sowhat.ts): every application's blocks have their text, every figure a
// sentence names is filled from the design (the engine's own starting designs, as it answered
// them), a sentence that rests on the result follows it, and a design that has left the choice a
// block describes gets its generic reason back.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate, DeviceSummary, PathAnswer, Setup } from "../src/api";
import type { SoWhat } from "../src/sowhat";

interface Design {
  part: DeviceSummary;
  supply: "battery" | "mains";
  motor: Record<string, string | number>;
  conditions: Record<string, number>;
  requirements: { key: string; value: number; unit: string }[];
  candidate: { i_peak: number; result: { loss: number; conduction: number; switching: number } };
  aux: { drawn: number; gate: string; rails: { kind: string; v_out: number }[] };
  controller: unknown;
  front?: unknown;
}
const fixture = JSON.parse(readFileSync("tests/fixtures/sowhat.json", "utf8")) as {
  text: SoWhat;
  designs: Record<string, Design>;
};
const units = JSON.parse(readFileSync("tests/fixtures/units-usual.json", "utf8")) as Record<string, UnitFile>;
const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

/** The answers the page holds for the design under test: none while they are on their way. */
const now = { design: null as Design | null, answered: true };
const answer = <T>(of: (d: Design) => T): T | null => (now.design && now.answered ? of(now.design) : null);

vi.mock("../src/views/doorsetup", () => ({
  judgedPart: () => answer((d) => d.candidate as unknown as Candidate),
}));
vi.mock("../src/views/controllerask", () => ({
  controllerAnswer: () => ({ answer: answer((d) => d.controller), refused: "" }),
}));
vi.mock("../src/views/frontend", () => ({ solved: () => answer((d) => d.front ?? null) }));
vi.mock("../src/actions/frontend", () => ({ frontEndNow: () => (now.answered ? null : "asking") }));
vi.mock("../src/actions/path", () => ({ pathNow: () => ({ answer: null, asking: !now.answered, fault: null }) }));
vi.mock("../src/engine/requirements", () => ({
  requirementsNow: () => (now.design ? { requirements: now.design.requirements } : null),
  figure: (v: number) => String(v),
}));

import { initial } from "../src/state";
import { app, res } from "../src/store";
import { slotsOf, soWhat } from "../src/sowhat";
import type { UnitFile } from "../src/unit/types";
import { unitKnown, unitWhy } from "../src/unit/why";
import { driveKnown, driveWhy } from "../src/views/whyfigures";

const path = (d: Design): PathAnswer => ({ stages: [{ id: "aux", name: "Control supplies", ...d.aux }] }) as PathAnswer;

/** The page on an application's starting design, with the part named (the application's own, left out). */
function open(id: string, part = id): Design {
  const d = structuredClone(fixture.designs[id]);
  app.state = initial(setup);
  app.setup.devices = [...setup.devices.filter((x) => x.id !== id), d.part];
  Object.assign(app.state, { application: id, devices: [part], added: [part], lead: part, supply: d.supply });
  Object.assign(app.state, { kind: "pmsm", motors: { ...app.state.motors, pmsm: d.motor } });
  Object.assign(app.state.conditions, d.conditions);
  Object.assign(now, { design: d, answered: true });
  return d;
}

const text = (html: string | null): string =>
  (html ?? "")
    .replace(/<[^>]+>/g, "")
    .replace(/&#39;/g, "'")
    .replace(/[\u00a0\u202f]/g, " ");
const sentences = (html: string | null): number => text(html).match(/[.](?=\s|$)/g)?.length ?? 0;
const UNFILLED = /\{|\}|undefined|NaN|null|…|–/;

beforeEach(() => {
  app.setup = { ...structuredClone(setup), so_what: fixture.text };
  Object.assign(res, { proposal: { candidates: [] }, blocked: null, fault: null, stale: false });
});

describe("a drive's blocks say their so what from the design", () => {
  const cases = Object.keys(fixture.designs).flatMap((id) => Object.keys(fixture.text[id]).map((b) => [id, b]));
  it.each(cases)("%s, %s: every figure it names is filled, in two or three sentences", (id, block) => {
    const d = open(id);
    const known = driveKnown(path(d));
    for (const line of fixture.text[id][block].lines)
      for (const slot of slotsOf(line.text)) expect(known.slots[slot], `${slot} in "${line.text}"`).toBeTruthy();
    const html = driveWhy(block, path(d));
    expect(text(html)).not.toMatch(UNFILLED);
    expect(html).not.toContain("why-held");
    expect(sentences(html)).toBeGreaterThanOrEqual(2);
    expect(sentences(html)).toBeLessThanOrEqual(3);
  });

  it("writes its figures as the page writes them, from the design as it stands", () => {
    const d = open("example-gan");
    expect(text(driveWhy("budget", path(d)))).toContain(
      "424 W from seven cells means about 24.3 A peak in the motor on a 25.2 V bus.",
    );
    expect(text(driveWhy("motor", null))).toMatch(/^Two-pole permanent-magnet at 100 000 rpm and 0.0405 N·m\./);
    // The design changed: the same sentence, the new figures.
    app.state.conditions.v_dc = 28.8;
    d.requirements.find((r) => r.key.endsWith(".cells"))!.value = 8;
    d.candidate.i_peak = 21.2;
    expect(text(driveWhy("budget", path(d)))).toContain("from eight cells means about 21.2 A peak");
    expect(text(driveWhy("budget", path(d)))).toContain("on a 28.8 V bus");
  });
});

describe("a sentence that rests on the result follows it", () => {
  it("names whichever of conduction and switching leads the loss, with its share", () => {
    const d = open("example-mosfet-80v");
    expect(text(driveWhy("switch", null))).toContain("makes switching about 58 % of the 22.5 W lost");
    d.candidate.result = { loss: 20, conduction: 15, switching: 5 };
    const led = text(driveWhy("switch", null));
    expect(led).toContain("conduction is about three quarters of the 20.0 W lost");
    expect(led).not.toContain("makes switching");
    d.candidate.result = { loss: 20, conduction: 10, switching: 10 };
    expect(text(driveWhy("switch", null))).toContain("switching as large as conduction");
  });

  it("says the current is the cost only where conduction leads", () => {
    const d = open("example-gan");
    expect(text(driveWhy("budget", null))).toContain("the current, not the switching, the cost");
    d.candidate.result = { loss: 6, conduction: 2, switching: 4 };
    expect(text(driveWhy("budget", null))).not.toContain("not the switching");
  });

  it("says the back-EMF is over the link only where it is, and the legs clamped once they are", () => {
    open("example");
    expect(text(driveWhy("motor", null))).toContain("the motor's voltage exceeds the link");
    app.state.conditions.rpm = 900;
    expect(text(driveWhy("motor", null))).toContain("stays under the link");
    open("example-sic-module");
    expect(text(driveWhy("switch", null))).toContain("clamping the legs cuts it by about half");
    app.state.conditions.pwm = "discontinuous";
    expect(text(driveWhy("switch", null))).toContain("The legs are clamped in turn");
  });

  it("holds a sentence's room while its figure is worked out, and never writes a figure it has not", () => {
    open("example-gan");
    now.answered = false;
    const html = driveWhy("budget", null)!;
    expect(html).toContain('<span class="why-held" aria-hidden="true">');
    expect(html.replace(/<span class="why-held".*?<\/span>/g, "")).not.toMatch(UNFILLED);
    expect(html.match(/why-held/g)).toHaveLength(2); // one of the three ways the loss can lead, not all
    // An answer that is not coming holds nothing: the sentence is left out.
    now.design!.candidate = { i_peak: 0, result: { loss: 0, conduction: 0, switching: 0 } };
    now.answered = true;
    expect(text(driveWhy("budget", null))).toBe(
      "One more cell would cut the current by about 13 % but adds a cell to the handle.",
    );
  });
});

describe("a design that has left the choice gets the block's generic reason", () => {
  it("says nothing of the made-up part once another part is under test", () => {
    open("example-gan", "example-mosfet-80v");
    expect(driveWhy("switch", null)).toBeNull();
    expect(driveWhy("motor", null)).not.toBeNull(); // the motor is still the application's
  });

  it("says nothing of the motor once its kind or its magnets are another's, nor of a scheme left", () => {
    const d = open("example-sic-module");
    app.state.motors.pmsm = { ...d.motor, magnets: "surface" };
    expect(driveWhy("motor", null)).toBeNull();
    open("example-sic-module");
    app.state.kind = "induction";
    expect(driveWhy("motor", null)).toBeNull();
    (now.design!.controller as { scheme: { id: string } }).scheme.id = "foc_servo";
    expect(driveWhy("control", null)).toBeNull();
  });

  it("has no text for a part that opens no application", () => {
    open("example-gan");
    app.state.application = "";
    expect(driveWhy("switch", null)).toBeNull();
    expect(soWhat(undefined, driveKnown(null))).toBeNull();
  });
});

describe("a power product's stages say their so what from its file", () => {
  const cases = Object.keys(units).flatMap((id) => Object.keys(fixture.text[id]).map((s) => [id, s]));
  it.each(cases)("%s, %s: every figure it names is filled, in two or three sentences", (id, stage) => {
    const u = units[id];
    const known = unitKnown(u);
    const shown = fixture.text[id][stage].lines.filter((l) =>
      Object.entries(l.when).every(([f, v]) => known.facts[f] === v),
    );
    for (const line of shown)
      for (const slot of slotsOf(line.text)) expect(known.slots[slot], `${slot} in "${line.text}"`).toBeTruthy();
    const html = unitWhy(u, stage);
    expect(text(html)).not.toMatch(UNFILLED);
    expect(sentences(html)).toBeGreaterThanOrEqual(2);
    expect(sentences(html)).toBeLessThanOrEqual(3);
  });

  it("follows the file: the cells, the bus and what the inlet can give", () => {
    const u = structuredClone(units.unit);
    expect(text(unitWhy(u, "pack"))).toContain("128 iron-phosphate cells make about 410 V and hold 410 kWh");
    expect(text(unitWhy(u, "charger"))).toContain("the cells' 200 A, not the inlet");
    u.pack.series = 160;
    u.pack.i_charge = 400;
    expect(text(unitWhy(u, "pack"))).toContain("160 iron-phosphate cells make about 512 V");
    expect(text(unitWhy(u, "charger"))).toContain("inside the 400 A the cells accept");
  });

  const made = Object.keys(units).flatMap((id) => ["dab", "cllc", "none"].map((kind) => [id, kind]));
  it.each(made)("%s with the bus stage made as %s: only a boost is called a boost", (id, kind) => {
    const u = structuredClone(units[id]);
    if (kind === "none") u.boost = null;
    else u.boost!.kind = kind;
    for (const stage of ["pack", "boost", "bus", "controller", "control"]) {
      const html = kind === "none" && stage === "boost" ? "" : unitWhy(u, stage);
      expect(text(html), stage).not.toMatch(/boost/i);
      expect(text(html)).not.toMatch(UNFILLED);
    }
    if (kind === "dab" && id === "unit") expect(text(unitWhy(u, "bus"))).toContain("the dual active bridge holds");
    if (kind === "dab") expect(text(unitWhy(u, "boost"))).toContain("the shift between its two bridges");
  });
});
