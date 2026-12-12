// @vitest-environment happy-dom
// The battery power unit's drawing and inputs, held to what the page promises: the power path
// drawn from the answer, a bus too low marked where it is (on the bus, not on the cells), the
// chargers cold while the unit delivers, and every figure an input in its unit.
import { describe, expect, it } from "vitest";
import { absorberChoice, boostChoice, dutyFields } from "../src/unit/fields";
import { unitPlate } from "../src/unit/plate";
import type { UnitAnswer, UnitFile, UnitStage } from "../src/unit/types";

const unit: UnitFile = {
  pack: { chemistry: "lfp", series: 120, capacity: 1400, i_discharge: 400, i_charge: 200, absorber: "resistor" },
  output: { v_ll: 400, f: 50, rated_kva: 100 },
  load: { kw: 60, pf: 0.8, motor_kw: 15, back_kw: 20 },
  air: { rated: 40, hot: 50 },
  cells_cold: 0,
  inverter: { device: "example-sic-module" },
  boost: { device: "example-sic-module", v_bus: 800 },
  aux: { device: "example-sic-module", device_low: "example-mosfet-40v", parallel_low: 8 },
  chargers: { device: "example-sic", count: 3 },
};

const stage = (id: string, over: Partial<UnitStage> = {}): UnitStage => ({
  id,
  name: id,
  part: "a part",
  loss: 100,
  efficiency: 0.99,
  tj_peak: 100,
  tj_max: 175,
  said: "",
  level: "ok",
  checks: [],
  ...over,
});

function answer(over: Partial<UnitAnswer> = {}): UnitAnswer {
  return {
    outcome: "passes",
    level: "ok",
    said: "",
    first: null,
    figures: {
      kw: 60,
      v_ll: 400,
      hours: 8,
      efficiency: 0.96,
      held_kw: 121,
      rated_kw: 60,
      charge_hours: 28,
      fast_hours: 6,
      energy_kwh: 500,
      plugged_hours: 11,
      endless_kw: 16,
      spells: [],
    },
    interactions: [{ id: "bus", title: "The voltage the bus makes", level: "ok", said: "" }],
    stages: ["pack", "boost", "inverter", "aux", "charger"].map((id) => stage(id)),
    unit,
    ...over,
  };
}

/** Every input of the unit, as its steps set them: the power path's presses and the duty's three sections. */
const fieldsPanel = (u: UnitFile): string =>
  boostChoice(u) + absorberChoice(u) + dutyFields("loads", u) + dutyFields("battery", u) + dutyFields("air", u);

const drawn = (a: UnitAnswer) => new DOMParser().parseFromString(unitPlate(a), "image/svg+xml");

describe("the unit's drawing", () => {
  it("draws every stage the answer has, each warming towards its rating", () => {
    const d = drawn(answer());
    const blocks = [...d.querySelectorAll(".stage-block")].map((g) => g.getAttribute("data-stage"));
    expect(blocks).toEqual(["boost", "inverter", "aux", "charger"]);
    // (100 − 40) / (175 − 40) of the way from the air to the rating.
    expect(d.querySelector('[data-stage="boost"]')!.getAttribute("style")).toBe("--heat:0.444");
    expect(d.querySelector("svg")!.getAttribute("aria-label")).toContain("a boost holding the bus at 800 V");
  });

  it("draws the chargers cold while the unit delivers, with their efficiency said as charging", () => {
    const d = drawn(answer());
    expect(d.querySelector('[data-stage="charger"]')!.getAttribute("style")).toBe("--heat:0.000");
    expect(d.documentElement.textContent).toContain("99.0 % charging");
  });

  it("marks a bus too low on the bus, not on the cells the limit was found at", () => {
    const low = answer({
      level: "fail",
      unit: { ...unit, boost: null },
      interactions: [{ id: "bus", title: "The voltage the bus makes", level: "fail", said: "" }],
      stages: [
        stage("pack", { level: "fail", checks: [{ level: "fail", topic: "bus", message: "too low" }] }),
        stage("inverter"),
      ],
    });
    const d = drawn(low);
    expect(d.querySelector(".tag.fail")!.textContent).toBe("the pack's voltage: too low");
    expect(d.querySelector(".name.fail")).toBeNull();
    expect(d.querySelector('[data-stage="boost"]')).toBeNull();
  });

  it("says a stage short of a pass in words beside its colour", () => {
    const d = drawn(
      answer({
        level: "fail",
        stages: [
          stage("pack"),
          stage("boost", { level: "fail", checks: [{ level: "fail", topic: "temperature", message: "hot" }] }),
          stage("inverter", { level: "caution", checks: [{ level: "caution", topic: "voltage", message: "near" }] }),
        ],
      }),
    );
    expect(d.querySelector(".name.fail")!.textContent).toContain("ruled out");
    expect(d.querySelector(".name.caution")!.textContent).toContain("needs a change");
  });
});

describe("the unit's inputs", () => {
  it("gives every figure in its unit and each choice as a visible press, never a dropdown", () => {
    const host = document.createElement("form");
    host.innerHTML = fieldsPanel(unit);
    expect(host.querySelector("select")).toBeNull();
    const bus = host.querySelector<HTMLInputElement>("#unit-boost-v_bus")!;
    expect(bus.value).toBe("800");
    expect(bus.closest(".control")!.textContent).toContain("V");
    const boost = [...host.querySelectorAll<HTMLInputElement>('input[name="boost"]')];
    expect(boost.map((r) => [r.value, r.checked])).toEqual([
      ["on", true],
      ["off", false],
    ]);
    // Each input is named by its label.
    for (const input of host.querySelectorAll<HTMLInputElement>("input[data-unit-key]"))
      expect(host.querySelector(`label[for="${input.id}"]`)).not.toBeNull();
  });

  it("drops the bus's figure when there is no boost", () => {
    const host = document.createElement("form");
    host.innerHTML = fieldsPanel({ ...unit, boost: null });
    expect(host.querySelector("#unit-boost-v_bus")).toBeNull();
    expect(host.querySelector<HTMLInputElement>('input[name="boost"][value="off"]')!.checked).toBe(true);
  });
});
