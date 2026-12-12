// The colour tokens of style.css held to WCAG contrast, pair by pair, as the page uses them:
// text >= 4.5:1, non-text (a control's boundary, the focus ring, the brand mark) >= 3:1.
// What is disabled, and what waits for a new answer, has a tone of its own (--ink-disabled,
// --ink-stale) and is never dimmed by opacity: no rule for either state may set one. The
// colours are read from the stylesheet's own rules, so a change there is a change here.
// The walk (scripts/budgets.mjs) runs axe over every state on top of this.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../src/style.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

type Rule = { selector: string; body: string; at: string };

/** Every rule with the at-rule it sits in ("" at the top level). */
function rules(text: string): Rule[] {
  const out: Rule[] = [];
  const walk = (src: string, at: string) => {
    let k = 0;
    while (k < src.length) {
      const open = src.indexOf("{", k);
      if (open < 0) break;
      const head = src.slice(k, open).trim();
      let depth = 1;
      let j = open + 1;
      while (j < src.length && depth) {
        if (src[j] === "{") depth++;
        else if (src[j] === "}") depth--;
        j++;
      }
      const body = src.slice(open + 1, j - 1);
      if (head.startsWith("@")) walk(body, head);
      else out.push({ selector: head.replace(/\s+/g, " "), body, at });
      k = j;
    }
  };
  walk(text, "");
  return out;
}
const RULES = rules(css);

const declarations = (body: string): Record<string, string> =>
  Object.fromEntries(
    [...body.matchAll(/([\w-]+)\s*:\s*([^;]+);?/g)].map((m) => [m[1], m[2].trim()] as [string, string]),
  );

/** The tokens of a theme: the :root blocks of the top level for the page's own (dark) theme;
 *  a light theme, where the stylesheet has one, from its prefers-color-scheme or data-theme rules. */
function themes(): Record<string, Record<string, string>> {
  const pick = (test: (r: Rule) => boolean) =>
    Object.assign({}, ...RULES.filter(test).map((r) => declarations(r.body))) as Record<string, string>;
  const dark = pick((r) => r.selector === ":root" && r.at === "");
  const light = pick(
    (r) =>
      (r.selector.includes(":root") && /prefers-color-scheme:\s*light/.test(r.at)) ||
      r.selector.includes('[data-theme="light"]'),
  );
  return Object.keys(light).length ? { dark, light: { ...dark, ...light } } : { dark };
}

/** A declaration of the first top-level rule whose selector holds `fragment`. */
function declared(fragment: string, property: string): string {
  const sets = (r: Rule) => r.at === "" && !!declarations(r.body)[property];
  const rule =
    RULES.find((r) => sets(r) && r.selector === fragment) ??
    RULES.find((r) => sets(r) && r.selector.includes(fragment));
  if (!rule) throw new Error(`no rule for ${fragment} sets ${property}`);
  return declarations(rule.body)[property];
}
/** The rules of a state that is disabled or waits for a new answer. */
const DIMMED = /:disabled|\.is-stale|aria-busy/;

type RGB = [number, number, number];
const hex = (h: string): RGB => {
  const m = /^#([0-9a-f]{6})$/i.exec(h.trim());
  if (!m) throw new Error(`not a #rrggbb colour: ${h}`);
  return [0, 2, 4].map((k) => parseInt(m[1].slice(k, k + 2), 16)) as RGB;
};
const luminance = (rgb: RGB) => {
  const [r, g, b] = rgb.map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: RGB, b: RGB) => {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

/** A pair as the page draws it: a colour on a ground. */
type Pair = { name: string; fg: string; bg: string; text: boolean };

function pairs(): Pair[] {
  const t = (name: string, fg: string, bg: string): Pair => ({ name, fg, bg, text: true });
  const n = (name: string, fg: string, bg: string): Pair => ({ name, fg, bg, text: false });
  const grounds = ["--ground", "--surface", "--raised"];
  return [
    t("ink on ground", "--ink", "--ground"),
    t("ink on raised", "--ink", "--raised"),
    ...grounds.flatMap((bg) => [
      t(`quiet ink on ${bg.slice(2)}`, "--ink-2", bg),
      t(`quietest ink on ${bg.slice(2)}`, "--ink-3", bg),
      // Disabled: a choice not offered here, a button, a link, a menu item, a front end that
      // cannot be chosen. Stale: what was worked out before, while the new answer is on its way.
      t(`disabled words on ${bg.slice(2)}`, "--ink-disabled", bg),
      t(`stale words on ${bg.slice(2)}`, "--ink-stale", bg),
    ]),
    t("accent on ground", "--orange", "--ground"),
    t("primary button's words", "--on-orange", "--orange"),
    // Non-text: a control's boundary, where the keyboard is, the brand mark.
    ...grounds.map((bg) => n(`control boundary on ${bg.slice(2)}`, "--edge", bg)),
    n("focus ring on ground", "--focus", "--ground"),
    n("focus ring on raised", "--focus", "--raised"),
    n("brand mark on ground", "--orange", "--ground"),
  ];
}

function measured(tokens: Record<string, string>, p: Pair): number {
  const c = (name: string) => hex(tokens[name] ?? "");
  return ratio(c(p.fg), c(p.bg));
}

/** Fails today, with why. Keyed "<theme>: <pair>". Only shrinks. */
const KNOWN: Record<string, string> = {};

describe("the colour tokens hold their contrast", () => {
  const all = themes();
  it("the page has its tokens: the dark theme it sets, and a light one only where the stylesheet has it", () => {
    expect(Object.keys(all)).toContain("dark");
    for (const k of [
      "--ground",
      "--surface",
      "--raised",
      "--ink",
      "--ink-2",
      "--ink-3",
      "--orange",
      "--edge",
      "--focus",
    ])
      expect(all.dark[k], k).toMatch(/^#[0-9a-f]{6}$/i);
  });

  const results = Object.entries(all).flatMap(([theme, tokens]) =>
    pairs().map((p) => ({ key: `${theme}: ${p.name}`, value: measured(tokens, p), need: p.text ? 4.5 : 3, p })),
  );

  it.each(results.map((r) => [r.key, r] as const))("%s", (key, r) => {
    const passes = r.value >= r.need;
    if (KNOWN[key]) {
      // Reported, not failed; once it passes, the list says what is no longer true.
      expect(passes, `${key} is ${r.value.toFixed(2)}:1 and passes now: take it off KNOWN`).toBe(false);
      console.log(`NOT YET ${key}: ${r.value.toFixed(2)}:1 (needs ${r.need}): ${KNOWN[key]}`);
    } else {
      expect(r.value, `${key}: ${r.value.toFixed(2)}:1, needs ${r.need}:1`).toBeGreaterThanOrEqual(r.need);
    }
  });

  it("nothing disabled or stale is dimmed by opacity: each is said in its own tone", () => {
    const dimmed = RULES.filter((r) => DIMMED.test(r.selector));
    expect(dimmed.length).toBeGreaterThan(8);
    for (const r of dimmed) expect(declarations(r.body).opacity, r.selector).toBeUndefined();
    // And the states that had an opacity take the tone, by name.
    const tone = (fragment: string) => declared(fragment, "color");
    expect(tone("button:disabled")).toBe("var(--ink-disabled)");
    expect(tone(".segmented.radios label:has(input:disabled)")).toBe("var(--ink-disabled)");
    expect(tone(':is(.is-stale, [aria-busy="true"])')).toBe("var(--ink-stale)");
    expect(tone(".stage-list.is-stale .stage-parts")).toBe("var(--ink-stale)");
  });

  it("every known pair is a pair this test measures", () => {
    for (const k of Object.keys(KNOWN)) expect(results.map((r) => r.key)).toContain(k);
  });
});
