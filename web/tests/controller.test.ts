// @vitest-environment happy-dom
// The Controller block: the made-up controller proposed with its reason as ours, Modify (a family
// chosen from the library, each saying what it changes, then the user's own figures) and Import (a
// datasheet read with each field beside its source); the choice kept with the design and sent where
// the step is judged, nothing sent for the made-up one; the step's load always said as measured or
// estimated.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const sent: { route: string; data: Record<string, unknown> }[] = vi.hoisted(() => []);
const answers: Record<string, unknown> = vi.hoisted(() => ({}));
vi.mock("../src/api/transport", async (original) => ({
  ...(await original<typeof import("../src/api/transport")>()),
  send: vi.fn((route: string, data: Record<string, unknown>) => {
    sent.push({ route, data });
    return Promise.resolve(answers[route]);
  }),
}));

import type { Setup } from "../src/api";
import { controllerAsked, controllerOf } from "../src/controllerstate";
import { designOfPage } from "../src/control/entry";
import { designOf } from "../src/designfile";
import { restore } from "../src/restore";
import { initial, KEY } from "../src/state";
import { app, draw } from "../src/store";
import { controllerDoor, controllerModify, controllerRow, wayOf } from "../src/views/controller";
import { actNow } from "../src/views/blockacts";
import { forgetController, type Answer, type Family, type Read } from "../src/views/controllerask";
import { resetPick } from "../src/views/controllerpress";

const setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;

const step = (stands: "fits" | "close" | "does not fit", measured = false) => ({
  measured,
  load: 0.2,
  low: 0.15,
  high: 0.25,
  stands,
  limit: 0.8,
  said: measured ? "measured, 19.4 % of its period" : "estimated 15 % to 25 % of its period",
});
const family = (id: string, name: string, s = step("fits")): Family => ({
  id,
  name,
  core: "Arm Cortex-M7 with a double-precision FPU",
  core_id: "m7",
  fpu: "double",
  clock_mhz: 480,
  pwm: "advanced timers with dead time",
  dead_time: true,
  adc: "three 16-bit converters",
  adc_sync: "injected conversions",
  runs: "every scheme",
  toolchain: "arm-none-eabi-gcc",
  rate_khz: [20, 100],
  implication: "room for the law in double precision",
  step: s,
  changes: ["CPU load " + s.said, "17.1-bit PWM at 20 kHz", "C export: the law in C99"],
  target: { family: id, template: false, toolchain: "gcc", flags: [], fixed_point: false, said: "the law in C99" },
});
const madeUp: Family = {
  ...family("made_up", "Made-up controller", step("fits", true)),
  core: "32-bit Arm Cortex-M4 class with a single-precision FPU",
  core_id: "m4",
  fpu: "single",
  clock_mhz: 170,
  why: "a vendor-free 32-bit controller of the class most drives are built on",
  pwm_bits: 12.05,
};
const answer = (chosen: Family = madeUp): Answer => ({
  proposed: madeUp,
  chosen,
  library: [
    family("avr", "AVR (8-bit)", step("does not fit")),
    family("stm32h7", "STM32H7"),
    family("nrf52", "nRF52", step("close")),
  ],
  scheme: { id: "foc_servo", label: "Speed and current", f_control: 20000, f_sw: 20000 },
});
const read: Read = {
  file: "qz7700.pdf",
  pages: 2,
  pages_read: 2,
  fields: {
    name: { value: "QZ7700", page: 1, line: "QZ7700 motor-control microcontroller" },
    core: { value: "m33", page: 1, line: "Arm Cortex-M33 core with FPU, up to 150 MHz CPU frequency" },
    clock_mhz: { value: 150, page: 1, line: "Arm Cortex-M33 core with FPU, up to 150 MHz CPU frequency" },
    adc_msps: { value: null, page: null, line: null, said: "no converter speed found in the first 2 pages" },
  },
  own: { name: "QZ7700", core: "m33", fpu: "single", clock_mhz: 150 },
  missing: [],
  said: "read by code from the first 2 of 2 pages",
};

const store = new Map<string, string>();
const flush = () => new Promise((r) => setTimeout(r, 0));
const host = () => document.querySelector<HTMLElement>("#door")!;
const draw_ = () => (host().innerHTML = controllerDoor());

beforeEach(async () => {
  store.clear();
  vi.stubGlobal("localStorage", {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  });
  sent.length = 0;
  answers["/api/controller"] = answer();
  answers["/api/controller/read"] = read;
  app.setup = structuredClone(setup);
  app.state = initial(setup);
  forgetController();
  resetPick();
  document.body.innerHTML = `<div id="announce"></div><div id="door"></div>`;
  delete actNow.controller;
  draw.panel = draw_;
  draw_();
  await flush();
});
afterEach(() => vi.unstubAllGlobals());

const press = (selector: string) => document.querySelector<HTMLElement>(selector)!.click();
/** Modify's panel (the library, then own figures), or Import's drop zone in the door. */
function way(value: "modify" | "import"): void {
  actNow.controller = value === "import" ? "import" : "keep";
  draw.panel = value === "modify" ? () => (host().innerHTML = controllerModify()) : draw_;
  draw.panel();
}

describe("the controller as the page keeps and sends it", () => {
  it("keeps a family or the user's own figures, and nothing for the made-up one or what cannot be one", () => {
    expect(controllerOf({ family: "made_up" })).toBeUndefined();
    expect(controllerOf({ family: "stm32h7" })).toEqual({ family: "stm32h7" });
    expect(controllerOf({ family: "STM32 H7!" })).toBeUndefined();
    expect(controllerOf({ family: "own", own: { core: "z80", clock_mhz: 4 } })).toBeUndefined();
    expect(controllerOf({ family: "own", own: { core: "m33", clock_mhz: -1 } })).toBeUndefined();
    const own = { core: "m33", fpu: "weird", clock_mhz: 150, sources: { clock_mhz: { page: 1, line: "x" }, bad: 3 } };
    expect(controllerOf({ family: "own", own })).toEqual({
      family: "own",
      own: { core: "m33", fpu: "single", clock_mhz: 150, sources: { clock_mhz: { page: 1, line: "x" } } },
    });
  });

  it("sends nothing for the made-up one, a family by its id, and the user's figures without their sources", () => {
    expect(controllerAsked({})).toBeNull();
    expect(controllerAsked({ controller: { family: "made_up" } })).toBeNull();
    expect(controllerAsked({ controller: { family: "rp2350" } })).toEqual({ family: "rp2350" });
    const own = {
      core: "m33",
      fpu: "single" as const,
      clock_mhz: 150,
      file: "a.pdf",
      sources: { core: { page: 1, line: "x" } },
    };
    expect(controllerAsked({ controller: { family: "own", own } })).toEqual({
      family: "own",
      own: { core: "m33", fpu: "single", clock_mhz: 150 },
    });
  });

  it("is saved and comes back, and a page kept without one comes back without one", () => {
    const kept = JSON.parse(JSON.stringify(initial(setup)));
    store.set(KEY, JSON.stringify(kept));
    expect("controller" in restore(setup)).toBe(false);
    store.set(KEY, JSON.stringify({ ...kept, controller: { family: "esp32s3" } }));
    expect(restore(setup).controller).toEqual({ family: "esp32s3" });
  });

  it("is in the lab's design and the design file only where it is not the made-up one", () => {
    expect("controller" in designOfPage().body).toBe(false);
    expect("controller" in designOf(app.state, new Set(), undefined)).toBe(false);
    app.state.controller = { family: "stm32h7" };
    expect(designOfPage().body.controller).toEqual({ family: "stm32h7" });
    expect(designOf(app.state, new Set(), undefined).controller).toEqual({ family: "stm32h7" });
  });
});

describe("the Controller block", () => {
  it("proposes the made-up controller with its reason as ours, its load measured, Modify and Import beside it", () => {
    expect(sent[0].route).toBe("/api/controller");
    // What is proposed is the row's line; the door says why, once (D402).
    const ours = host().querySelector(".block-ours")!;
    expect(ours.textContent).toContain("the class most drives are built on");
    // Its figures folded under the two lines, one press away.
    expect(host().querySelector("details.controller-figures")!.textContent).toContain(
      "Fits, measured: measured, 19.4 % of its period",
    );
    const acts = [...host().querySelectorAll<HTMLElement>("[data-block-act='controller']")];
    expect(acts.map((a) => a.dataset.act)).toEqual(["modify", "import"]);
    const row = controllerRow();
    expect(row.said).toBe("Made-up controller, 170 MHz Cortex-M4F");
    expect(row.tone).toBe("ok");
    // Measured is said once, by the load.
    expect(row.why).toBe("Fits: CPU load measured, 19.4 % of its period");
    expect(row.takes).toEqual([
      { from: "switch", said: "20 kHz" },
      { from: "supply", said: "3.3 V" },
    ]);
    expect(row.own).toBe(false);
  });

  it("lays the library out as a table, ours first, those that fit next, each row's figures a press away", () => {
    way("modify");
    const rows = [...document.querySelectorAll<HTMLElement>("tr.controller-family")];
    const names = rows.map((r) => r.querySelector(".controller-name")!.textContent);
    expect(names).toEqual(["Made-up controller", "STM32H7", "nRF52", "AVR (8-bit)"]);
    const cells = (r: HTMLElement) => [...r.querySelectorAll("td")].map((td) => td.textContent?.trim());
    // name · core · MHz · CPU load (a bar and its figures) · fits, in a word; its full state on its title
    expect(cells(rows[0]).slice(0, 4)).toEqual(["Cortex-M4 class", "170", "20 % measured", "Fits"]);
    expect(cells(rows[1]).slice(0, 4)).toEqual(["Cortex-M7", "480", "15–25 %", "Fits"]);
    expect(cells(rows[2])[3]).toBe("Close");
    expect(rows[1].querySelector(".load-bar")!.getAttribute("style")).toContain("--lo: 15.0%; --hi: 25.0%");
    expect(rows[1].querySelector("button[data-controller-family]")!.getAttribute("title")).toBe(
      "Estimated to fit, check on the chip",
    );
    expect(rows[0].classList.contains("is-on")).toBe(true);
    // Each row's figures, one line each, a press away: one PWM figure, its C export.
    const more = rows[1].querySelector<HTMLElement>("[data-controller-more]")!;
    const detail = document.getElementById(more.getAttribute("aria-controls")!)!;
    expect(detail.hidden).toBe(true);
    more.click();
    expect(detail.hidden).toBe(false);
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(detail.textContent).toContain("17.1-bit PWM at 20 kHz");
    expect(detail.textContent).toContain("The law in C99");
    expect(detail.textContent?.match(/PWM/g)).toHaveLength(2); // its label and its one figure
    const ours = document.getElementById(
      rows[0].querySelector("[data-controller-more]")!.getAttribute("aria-controls")!,
    );
    expect(ours!.textContent).toContain("12.1-bit PWM at the switching frequency");
    // Kept open when the panel is drawn again.
    draw.panel();
    expect(document.getElementById(more.getAttribute("aria-controls")!)!.hidden).toBe(false);
    // The user's own figures stand apart, folded under their own heading.
    expect(document.querySelector(".controller-own > summary")!.textContent).toBe("Your own controller");
  });

  it("takes a family pressed, says what moved with Undo, and Undo puts the made-up one back", async () => {
    way("modify");
    answers["/api/controller"] = answer(family("stm32h7", "STM32H7"));
    press('[data-controller-family="stm32h7"]');
    draw.panel = draw_;
    expect(app.state.controller).toEqual({ family: "stm32h7" });
    expect(JSON.parse(store.get(KEY)!).controller).toEqual({ family: "stm32h7" });
    await flush();
    draw_();
    expect(sent.at(-1)!.data.controller).toEqual({ family: "stm32h7" });
    expect(host().textContent).toContain("In use: STM32H7");
    expect(controllerRow().why).toBe(
      "Estimated to fit, check on the chip: CPU load estimated 15 % to 25 % of its period",
    );
    expect(controllerRow().own).toBe(true);
    expect(wayOf(app.state.controller)).toBe("another");
    press("[data-controller-undo]");
    expect(app.state.controller).toBeUndefined();
  });

  it("takes the user's own figures, and asks for a core and clock where they are missing", () => {
    way("modify");
    const box = (k: string) =>
      document.querySelector<HTMLInputElement | HTMLSelectElement>(`[data-controller-own="${k}"]`)!;
    box("clock_mhz").value = "";
    press('[data-controller-use="own"]');
    expect(app.state.controller).toBeUndefined();
    box("name").value = "Board MCU";
    (box("core") as HTMLSelectElement).value = "m0p";
    box("clock_mhz").value = "48";
    press('[data-controller-use="own"]');
    expect(app.state.controller).toEqual({
      family: "own",
      own: { core: "m0p", fpu: "single", clock_mhz: 48, name: "Board MCU" },
    });
    expect(wayOf(app.state.controller)).toBe("own");
  });

  it("reads a datasheet, shows each figure beside its page and line, and takes it with its sources", async () => {
    way("import");
    const input = document.querySelector<HTMLInputElement>("[data-controller-read]")!;
    const file = new File([new Uint8Array([37, 80, 68, 70])], "qz7700.pdf", { type: "application/pdf" });
    Object.defineProperty(input, "files", { value: [file] });
    input.dispatchEvent(new Event("change", { bubbles: true }));
    for (let k = 0; k < 5; k++) await flush();
    const asked = sent.find((s) => s.route === "/api/controller/read")!;
    expect(asked.data).toEqual({ name: "qz7700.pdf", base64: btoa("%PDF") });
    const table = document.querySelector(".controller-read")!.textContent ?? "";
    expect(table).toContain("p. 1: QZ7700 motor-control microcontroller");
    expect(table).toContain("no converter speed found in the first 2 pages");
    press('[data-controller-use="read"]');
    const own = app.state.controller!.own!;
    expect(own.clock_mhz).toBe(150);
    expect(own.file).toBe("qz7700.pdf");
    expect(own.sources!.core).toEqual({ page: 1, line: read.fields.core.line });
    expect(wayOf(app.state.controller)).toBe("bring");
  });
});

describe("the families unusual for this design", () => {
  it("are folded with their reason, and one taken anyway is flagged with the usual one", async () => {
    const { anotherBody } = await import("../src/views/controllerways");
    const fam = (id: string, stands: string): Family =>
      ({
        id,
        name: id,
        core: "core",
        clock_mhz: 100,
        changes: [],
        step: { stands, measured: false },
      }) as unknown as Family;
    const answer = (chosen: string) =>
      ({ chosen: { id: chosen }, library: [fam("Slow", "does not fit"), fam("Fast", "fits")] }) as unknown as Answer;
    const el = document.createElement("div");
    el.innerHTML = anotherBody(answer("Fast"));
    const fold = el.querySelector<HTMLDetailsElement>(".controller-unusual")!;
    expect(fold.textContent).toContain("Slow");
    expect(fold.querySelector("summary")!.textContent).toMatch(/^1 do not fit .*'s control step$/);
    expect(fold.open).toBe(false);
    expect(el.querySelector(".unusual-flag")).toBeNull();
    el.innerHTML = anotherBody(answer("Slow"));
    expect(el.querySelector<HTMLDetailsElement>(".controller-unusual")!.open).toBe(true);
    expect(el.querySelector(".unusual-flag")!.textContent).toContain(
      "estimated not to fit for its control step; usual is Fast",
    );
  });
});
