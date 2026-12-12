// @vitest-environment happy-dom
// The Design Pack's press: a quick pack is saved with no word of waiting; a slow one says so inside
// the press with its seconds once 400 ms have passed, at the press's width; the press is not taken
// twice while it waits; it ends on a check and how many files, then is the press again; what the
// pack said is written under the press for the design it was taken for, and a failure says why.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const sent: { route: string; data: unknown; done: (v: unknown) => void; fail: (e: Error) => void }[] = vi.hoisted(
  () => [],
);
vi.mock("../src/api/transport", async (original) => ({
  ...(await original<typeof import("../src/api/transport")>()),
  send: vi.fn((route: string, data: unknown) => new Promise((done, fail) => sent.push({ route, data, done, fail }))),
}));
const saved: { name: string; type: string }[] = vi.hoisted(() => []);
vi.mock("../src/actions/reports", () => ({
  download: (blob: Blob, name: string) => saved.push({ name, type: blob.type }),
}));

import { packPress, packSaid, SAVED_MS, SLOW_MS, takePack } from "../src/actions/designpack";

const made = (name = "design_pack_joint.zip") => ({
  name,
  base64: btoa("PK\u0003\u0004 a zip"),
  outcome: "passes",
  manifest: { files: new Array(53).fill({}) },
});
const button = () => document.querySelector<HTMLButtonElement>("[data-design-pack]")!;
const said = () => document.querySelector("[data-design-pack-said]")!.textContent;
const flush = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  sent.length = 0;
  saved.length = 0;
  document.body.innerHTML =
    `<div id="announce"></div>${packPress({ application: "joint" })}` + packSaid({ application: "joint" });
});
afterEach(() => vi.useRealTimers());

describe("the Design Pack's press", () => {
  it("is one quiet press, kept in its place and not to be pressed until the answer is final", () => {
    document.body.innerHTML = packPress(null, true) + packSaid(null);
    expect(button().textContent).toBe("Design Pack");
    expect(button().classList.contains("ghost") && button().disabled).toBe(true);
    expect(said()).toBe("");
  });

  it("saves a quick pack with no word of waiting, and says what it holds under the press", async () => {
    vi.useFakeTimers();
    const taking = takePack(button(), { application: "joint" });
    expect(sent.map((s) => s.route)).toEqual(["/api/pack"]);
    vi.advanceTimersByTime(SLOW_MS - 10);
    sent[0].done(made());
    await taking;
    expect(button().textContent).toBe("Saved · 54 files");
    expect(button().querySelector(".t-success-check")).not.toBeNull();
    vi.advanceTimersByTime(SAVED_MS);
    expect(button().textContent).toBe("Design Pack");
    expect(saved).toEqual([{ name: "design_pack_joint.zip", type: "application/zip" }]);
    expect(said()).toBe("design_pack_joint.zip · the design passes");
    expect(document.querySelector("#announce")!.textContent).toBe(
      "Saved design_pack_joint.zip: 54 files; the design passes.",
    );
  });

  it("shows the wait with its seconds past 400 ms, and is not taken twice while it waits", async () => {
    vi.useFakeTimers();
    const el = button();
    const taking = takePack(el, { application: "joint" });
    vi.advanceTimersByTime(SLOW_MS - 1);
    expect(el.textContent).toBe("Design Pack");
    vi.advanceTimersByTime(2);
    // The wait is said inside the press, held at its width; nothing under it.
    expect(el.textContent).toBe("Making the pack, 0 s");
    expect(el.style.minWidth).not.toBe("");
    expect(el.querySelector(".spinner")).not.toBeNull();
    expect(said()).toBe("");
    expect(el.getAttribute("aria-busy")).toBe("true");
    void takePack(el, { application: "joint" });
    expect(sent).toHaveLength(1);
    sent[0].done(made());
    await taking;
    expect(el.hasAttribute("aria-busy")).toBe(false);
    expect(el.textContent).toBe("Saved · 54 files");
    vi.advanceTimersByTime(SAVED_MS);
    expect(el.textContent).toBe("Design Pack");
    expect(el.style.minWidth).toBe("");
  });

  it("says why where no pack came, and keeps the press for another try", async () => {
    const taking = takePack(button(), { application: "joint" });
    sent[0].fail(new Error("the design is refused: no motor"));
    await taking;
    await flush();
    expect(saved).toEqual([]);
    expect(said()).toBe("Not made: the design is refused: no motor");
    expect(button().disabled).toBe(false);
  });

  it("writes what the last pack said only under the press of the design it was taken for", async () => {
    const taking = takePack(button(), { application: "joint" });
    sent[0].done(made());
    await taking;
    expect(packSaid({ application: "joint" })).toContain("Saved design_pack_joint.zip");
    expect(packSaid({ application: "drum" })).not.toContain("Saved");
    expect(packPress({ application: "joint" })).not.toContain("Saved"); // never on the press's own row
  });
});
