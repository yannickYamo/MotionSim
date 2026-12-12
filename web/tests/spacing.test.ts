import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// The page's stylesheet and the one fetched with the switching event's code, held alike.
const css = ["../src/style.css", "../src/eventplot/event.css"]
  .map((f) => readFileSync(new URL(f, import.meta.url), "utf8"))
  .join("\n");

describe("spacing", () => {
  it("keeps every margin, padding and gap to the seven steps, bar a hairline nudge of 1 or 2 px", () => {
    const off: string[] = [];
    css.split("\n").forEach((line, n) => {
      const m = line.match(/^\s*(margin|padding|gap|row-gap|column-gap)[a-z-]*\s*:\s*([^;]+);/);
      if (!m) return;
      for (const px of m[2].matchAll(/(?<![\w.-])(\d+(?:\.\d+)?)px/g)) {
        if (Number(px[1]) > 2) off.push(`${n + 1}: ${line.trim()}`);
      }
      for (const rel of m[2].matchAll(/(?<![\w.-])(\d*\.?\d+)r?em\b/g))
        off.push(`${n + 1}: ${line.trim()} (${rel[0]})`);
    });
    expect(off).toEqual([]);
  });
});

describe("buttons drawn on a label", () => {
  it("are styled as the buttons they look like, so a file chosen through one has a full target", () => {
    const views = ["load", "device", "setup"]
      .map((v) => {
        try {
          return readFileSync(new URL(`../src/views/${v}.ts`, import.meta.url), "utf8");
        } catch {
          return "";
        }
      })
      .join("\n");
    for (const kind of new Set([...views.matchAll(/<label class="(ghost|primary)\b/g)].map((m) => m[1]))) {
      expect(css).toMatch(new RegExp(`(^|,\\s*)label\\.${kind}\\s*[,{]`, "m"));
      expect(css).toMatch(new RegExp(`label\\.${kind}:focus-within\\s*\\{[^}]*var\\(--focus\\)`));
    }
  });
});

describe("the largest load's search", () => {
  it("sets its trail apart from Cancel above it by a spacing step", () => {
    const rule = css.match(/\n\.largest-trail\s*\{([^}]*)\}/)![1];
    const margin = rule
      .match(/\bmargin(?:-top)?\s*:\s*([^;]+);/)![1]
      .trim()
      .split(/\s+/)[0];
    expect(margin).toMatch(/^var\(--s[1-7]\)$/);
  });
});

describe("the answer's verdict and the doors' edge", () => {
  const design = readFileSync(new URL("../src/views/design.css", import.meta.url), "utf8");
  it("keeps the verdict's word with its count on a desk, and says the design action whole at every width", () => {
    expect(css).toMatch(/@media \(min-width: 601px\) \{\s*#panel \.verdict-line \.v-says \{\s*white-space: nowrap;/);
    const action = css.match(/\n\.first-line > span \{([^}]*)\}/)![1];
    expect(action).not.toMatch(/line-clamp|ellipsis/);
  });
  it("starts an open door's words, its In and Out and its mark line on its name's edge", () => {
    expect(css).toMatch(/\.door-body \{[^}]*padding: 0 var\(--s3\) var\(--s4\) calc\(var\(--s7\) \+ var\(--s1\)\);/);
    expect(design).toMatch(
      /\.block-mark,\s*\.block-since \{[^}]*padding: 0 var\(--s3\) 0 calc\(var\(--s3\) \+ 28px \+ var\(--s3\)\);/,
    );
    // In and Out: one tight group, their words a column only as wide as "Out", 8 px between lines.
    expect(design).toMatch(
      /\.blocks \.block-flow \{[^}]*grid-template-columns: max-content minmax\(0, 1fr\);[^}]*gap: var\(--s2\);/,
    );
    // Inside an open door: 8 within a group, 16 between groups.
    expect(design).toMatch(/\.block-acts \{[^}]*margin-top: var\(--s2\);/);
    expect(design).toMatch(/\.block-act-body > :first-child \{\s*margin-top: var\(--s4\);/);
    // No way on inside a door: the footer is the one (D402).
    expect(design).not.toContain(".door-next");
  });
});

describe("the loss tiles", () => {
  it("keep their figures on one line across the row when a name wraps", () => {
    const design = readFileSync(new URL("../src/views/design.css", import.meta.url), "utf8");
    expect(design).toMatch(/\.journey-tile \{\s*display: grid;\s*grid-template-rows: 1fr auto;/);
  });
});

describe("the design's doors", () => {
  it("stand apart by a step of the scale, the bus drawn across the whole gap", () => {
    expect(css).toMatch(/\.path-line\.is-doors \{[^}]*gap: var\(--s4\);/);
    expect(css).toMatch(/\.path-stage \+ \.path-stage::before \{[^}]*height: var\(--s4\);/);
  });
  it("keep a heading straight under its parent's close to it", () => {
    expect(css).toMatch(/h2 \+ h3 \{\s*margin-top: var\(--s3\);/);
  });
});

describe("an open door's lines", () => {
  it("each span the door to one right edge", () => {
    const design = readFileSync(new URL("../src/views/design.css", import.meta.url), "utf8");
    expect(design).toMatch(/\.blocks \.block-body,\s*\.block-mark,\s*\.block-since \{\s*justify-self: stretch;/);
  });
});
