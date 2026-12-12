// @vitest-environment happy-dom
// Rooms held before what fills them arrives, so nothing under them moves when it does (the
// budgets walk: "the farthest anything moved by itself"): a DC-link part put back in keeps the
// room of its line until its path says it again; the Design Pack's wait keeps its line once the
// verdict is final.
import { readFileSync } from "node:fs";
import { beforeEach, describe, expect, it } from "vitest";
import type { LinkBlock, PathAnswer, Setup } from "../src/api";
import { initial } from "../src/state";
import { app } from "../src/store";
import { linkParts } from "../src/views/path";
import { packPlace } from "../src/views/places";

const fuse: LinkBlock = {
  id: "fuse",
  name: "Fuse",
  said: "a fuse of 63 A clears a short in the link before the cells are harmed",
  level: "ok",
  figures: {},
  checks: [],
  assumed: [],
};

const path = (blocks: LinkBlock[]): PathAnswer => ({
  stages: [{ id: "link", name: "DC link", said: "the pack's own switches", blocks }],
  drawn: { i_rms: 1, i_peak: 2, from: "" },
  link_usual: { precharge: false, contactor: false, fuse: true, sensing: false },
  assumed: [],
  level: "ok",
});

const rowOf = (html: string, part: string) => {
  const el = document.createElement("div");
  el.innerHTML = html;
  return el.querySelector(`[data-link-row="${part}"]`)!;
};

beforeEach(() => {
  app.setup = JSON.parse(readFileSync("tests/fixtures/setup.json", "utf8")) as Setup;
  app.state = initial(app.setup);
});

describe("a DC-link part put back in", () => {
  it("holds the room of its line, unseen and with its words, until its path says it", () => {
    const said = rowOf(linkParts(path([fuse])), "fuse").querySelector(".link-part-said")!;
    expect(said.className).not.toContain("is-held");
    // Taken out: said so, with no room held.
    app.state.link.fuse = "off";
    expect(rowOf(linkParts(path([])), "fuse").textContent).toContain("Not fitted");
    // Put back in, the path still the one without it: the line's room is there, unseen.
    app.state.link.fuse = "on";
    const held = rowOf(linkParts(path([])), "fuse").querySelector(".link-part-said")!;
    expect(held.classList.contains("is-held")).toBe(true);
    expect(held.getAttribute("aria-hidden")).toBe("true");
    expect(held.textContent).toBe(said.textContent);
    // Its path come, the line is said.
    const back = rowOf(linkParts(path([fuse])), "fuse").querySelector(".link-part-said")!;
    expect(back.className).not.toContain("is-held");
  });
});

describe("the Design Pack's wait", () => {
  it("keeps its words, unseen, once the verdict is final", () => {
    const wait = (final: boolean) => {
      const el = document.createElement("div");
      el.innerHTML = packPlace(final, null);
      return el.querySelector(".pack-ready")!;
    };
    expect(wait(false).textContent).toBe("Ready once the verdict is.");
    expect(wait(false).classList.contains("is-done")).toBe(false);
    expect(wait(true).textContent).toBe("Ready once the verdict is.");
    expect(wait(true).classList.contains("is-done")).toBe(true);
  });
});
