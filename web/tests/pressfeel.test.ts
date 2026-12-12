// How a press feels on a phone and at a desk: hover belongs to a mouse only, every pressable answers
// a press, the browser's own tap flash and pull-to-refresh are off, the status bar takes the page's
// ground, and a door opens inside 250 ms.
import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const sheets = [
  "src/style.css",
  "src/charts/plot.css",
  "src/chat/chat.css",
  "src/session/notice.css",
  ...readdirSync("src/control")
    .filter((f) => f.endsWith(".css"))
    .map((f) => `src/control/${f}`),
];

/** Every rule of a sheet with the at-rules it sits in. */
function rules(css: string): { selector: string; body: string; within: string[] }[] {
  const plain = css.replace(/\/\*[\s\S]*?\*\//g, "");
  const out: { selector: string; body: string; within: string[] }[] = [];
  const stack: string[] = [];
  let start = 0;
  for (let i = 0; i < plain.length; i++) {
    const c = plain[i];
    if (c === "{") {
      const head = plain.slice(start, i).trim();
      if (head.startsWith("@")) {
        stack.push(head);
        start = i + 1;
      } else {
        const end = plain.indexOf("}", i);
        out.push({ selector: head, body: plain.slice(i + 1, end), within: [...stack] });
        i = end;
        start = i + 1;
      }
    } else if (c === "}") {
      stack.pop();
      start = i + 1;
    }
  }
  return out;
}

const css = (f: string) => readFileSync(f, "utf8");
const style = css("src/style.css");

describe("a press, on a phone and at a desk", () => {
  it("shows hover only where a fine pointer can hover", () => {
    const loose: string[] = [];
    for (const f of sheets)
      for (const r of rules(css(f)))
        if (r.selector.includes(":hover") && !r.within.some((w) => /hover:\s*hover/.test(w)))
          loose.push(`${f}: ${r.selector}`);
    expect(loose).toEqual([]);
  });

  it("turns off the tap flash and the pull to refresh, and keeps a long press off a control's words", () => {
    const html = rules(style).find((r) => r.selector === "html" && !r.within.length)!;
    expect(html.body).toMatch(/-webkit-tap-highlight-color:\s*transparent/);
    expect(html.body).toMatch(/overscroll-behavior:\s*none/);
    const controls = rules(style).filter((r) => /user-select:\s*none/.test(r.body) && /\bbutton\b/.test(r.selector));
    expect(controls.length).toBeGreaterThan(0);
  });

  it("gives every pressable card, row and chip a press", () => {
    const active = rules(style)
      .filter((r) => r.selector.includes(":active"))
      .map((r) => r.selector)
      .join(",");
    for (const p of ["button.block-act", "button.way-in", "button.part-app", "button.block-go", ".modify-rail button"])
      expect(active).toContain(`${p}:active`);
    const primary = rules(style).find((r) => r.selector.startsWith("button.primary:active"))!;
    expect(primary.body).toMatch(/scale\(0\.9\d\)/);
  });

  it("opens a door inside 250 ms", () => {
    const door = rules(style).find((r) => r.selector === ".door-body")!;
    const token = /door-open var\((--dur-\d)\)/.exec(door.body)![1];
    const ms = Number(new RegExp(`${token}:\\s*(\\d+)ms`).exec(style)![1]);
    expect(ms).toBeLessThanOrEqual(250);
  });

  it("paints the phone's status bar in the page's ground", () => {
    const ground = /--ground:\s*(#[0-9a-f]{6})/i.exec(style)![1];
    expect(readFileSync("index.html", "utf8")).toContain(`<meta name="theme-color" content="${ground}" />`);
  });
});
