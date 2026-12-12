// @vitest-environment happy-dom
// A block's checks (views/html.ts checkList): each that does not pass said in full with the way to
// its figure; those that pass folded under their count, one a row, the datasheet offered once.

import { describe, expect, it } from "vitest";
import type { Check } from "../src/api";
import { checkList, tidyUnits } from "../src/views/html";

const check = (level: string, topic: string, message: string, field?: string): Check =>
  ({ level, topic, message, field }) as Check;

describe("a block's checks", () => {
  const checks = [
    check("ok", "closing", "the pack's own switch closes on 35 A, against the 378 A it makes", "i_close"),
    check("caution", "ripple current", "3.29 A a can, as heating as at 100000 Hz, against its rated 4 A", "i_ripple"),
    check("ok", "voltage", "the bus reaches 55 V, against 80 % of the 1 × 80 V it stands", "v_rated"),
  ];

  it("say the one that does not pass in full, and fold those that pass under their count", () => {
    const host = document.createElement("div");
    host.innerHTML = checkList(checks);
    const raised = [...host.querySelectorAll("ul.checks > li")];
    expect(raised).toHaveLength(1);
    expect(raised[0].textContent).toContain("Ripple current.");
    expect(raised[0].querySelector("[data-to-figure='i_ripple']")).not.toBeNull();
    const fold = host.querySelector("details.checks-passed")!;
    expect(fold.hasAttribute("open")).toBe(false);
    expect(fold.querySelector("summary")!.textContent).toBe("2 checks pass");
    expect([...fold.querySelectorAll("tr th")].map((th) => th.textContent)).toEqual(["Closing", "Voltage"]);
    // The way to a datasheet figure is offered once for them all, not on every row.
    const to = fold.querySelectorAll("[data-to-figure]");
    expect(to).toHaveLength(1);
    expect(to[0].textContent).toBe("Add the datasheet figures");
  });

  it("write their figures as an engineer does", () => {
    expect(tidyUnits("as heating as at 100000 Hz")).toBe("as heating as at 100 kHz");
    expect(tidyUnits("at 2500000 Hz")).toBe("at 2.50 MHz");
    expect(tidyUnits("80 % of the 1 × 80 V it stands")).toBe("80 % of the 80 V it stands");
    expect(tidyUnits("2 × 80 V at 50 Hz")).toBe("2 × 80 V at 50 Hz");
  });
});
