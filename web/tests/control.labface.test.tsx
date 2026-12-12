// @vitest-environment happy-dom
// The lab's face before a run: one empty state (the scope's), the scope in its one place under the
// diagram whether or not anything has run, and each block named by the short name drawn on it.
import { readFileSync } from "node:fs";
import { act, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cancelRun } from "../src/control/actions";
import { carry } from "../src/control/carry";
import { control, Missing } from "../src/control/client";
import { mount, unmount } from "../src/control/lab";
import { stop } from "../src/control/play";
import { lab } from "../src/control/store";
import type { Loops, Presets, Run } from "../src/control/types";
import designFile from "./fixtures/control-design.json";
import loopsFile from "./fixtures/control-loops.json";
import presetsFile from "./fixtures/control-presets.json";
import holdFile from "./fixtures/control-run-hold.json";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let host: HTMLDialogElement;

beforeEach(async () => {
  const media = { matches: true, addEventListener: () => undefined, removeEventListener: () => undefined };
  vi.stubGlobal("matchMedia", () => media);
  localStorage.clear();
  lab.reset();
  carry.take();
  vi.spyOn(control, "loops").mockResolvedValue(loopsFile as unknown as Loops);
  vi.spyOn(control, "kept").mockResolvedValue([]);
  vi.spyOn(control, "run").mockResolvedValue(holdFile as unknown as Run);
  vi.spyOn(control, "runStreamed").mockResolvedValue(holdFile as unknown as Run);
  vi.spyOn(control, "explorations").mockRejectedValue(new Missing("/api/control/explorations"));
  vi.spyOn(control, "verdict").mockRejectedValue(new Missing("/api/control/verdict"));
  vi.spyOn(control, "phrase").mockRejectedValue(new Missing("/api/control/phrase"));
  host = document.body.appendChild(document.createElement("dialog"));
  await act(async () => {
    mount(host, {
      key: `k${Math.random()}`,
      design: designFile,
      presets: presetsFile as unknown as Presets,
      name: "a part",
    });
    await Promise.resolve();
  });
  await waitFor(() => expect(lab.get().loops.status).toBe("done"));
});

afterEach(() => {
  cancelRun();
  stop();
  act(() => unmount(host));
  host.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("the lab before a run", () => {
  it("says nothing has run once, in the scope", () => {
    expect(host.textContent.match(/Nothing has run yet/g)).toHaveLength(1);
    // The chosen tab is never a blank band: it says what comes there (D409).
    expect(host.querySelector("#lab-tab-body .empty")!.textContent).toBe("The cost comes here once the test has run.");
  });

  it("keeps the scope under the diagram, before the tabs, at every width", () => {
    const main = host.querySelector(".lab-main")!;
    const kids = [...main.children].map((e) => e.className);
    expect(kids.findIndex((c) => c.includes("scope"))).toBeLessThan(kids.findIndex((c) => c.includes("tabs")));
    const css = readFileSync("src/control/lab.css", "utf8");
    expect(css).not.toMatch(/scope\.is-empty:not\(\.is-running\)\)\s*>\s*:is\(\.tabs/);
    expect(css).not.toMatch(/\.lab-main > \.scope\.is-empty:not\(\.is-running\) \{\s*order: 4/);
  });

  it("on a phone, offers the diagram full screen and keeps its long list of blocks folded", () => {
    const fold = host.querySelector<HTMLDetailsElement>(".lab-chain-fold")!;
    expect(fold.open).toBe(false);
    expect(host.querySelector(".lab-chain-full")!.closest(".lab-chain-fold")).toBeNull();
  });

  it("names each block by the short name drawn on it first", () => {
    const heads = [...host.querySelectorAll<HTMLElement>(".lab-node-head")];
    expect(heads.length).toBeGreaterThan(5);
    for (const h of heads) {
      const shown = h.querySelector(".lab-sym-caption")?.textContent?.replace(/\s+/g, " ");
      if (shown) expect(h.getAttribute("aria-label")!.toLowerCase().startsWith(shown.toLowerCase())).toBe(true);
    }
  });
});

describe("the lab's head and tabs", () => {
  const css = readFileSync("src/control/lab.css", "utf8");
  const phone = css.slice(css.indexOf("@media (max-width: 700px)"));
  it("on a phone, two rows: the switcher's parts join the head, the tabs scroll as one row", () => {
    expect(phone).toMatch(/\.lab-switcher \{\s*display: contents;/);
    expect(phone).toMatch(/\.lab \.tabs \{\s*flex-wrap: nowrap;\s*overflow-x: auto;/);
    expect(phone).not.toMatch(/\.lab \.tabs \{\s*flex-wrap: wrap;/);
  });
  it("names the lab as a step's title, and its chips are 40 px presses", () => {
    expect(css).toMatch(/\.lab-title h2 \{\s*margin: 0;\s*font-size: var\(--t-title\);/);
    const verdict = readFileSync("src/control/verdict.css", "utf8");
    expect(verdict).toMatch(/\.lab-chip \{[^}]*min-height: 40px;/);
  });
});
