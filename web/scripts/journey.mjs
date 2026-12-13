// One fixed journey through the page as it is hosted: the built files served as plain files,
// the engine running in the browser. A first visit, an application chosen, what it must do, the
// design block by block, the answer with its verdict, one setting changed, a reload, and the
// same at a phone's width. At the desk's width also what only the hosted page can get wrong:
// what needs a model says where it runs instead of asking a server that is not there, a power
// product is opened to its verdict, and the Design Pack is made by the engine in the browser.
//   node scripts/journey.mjs [url]     with no url, the built page is served from here
import { chromium } from "playwright";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { ANSWER_MS, AT, STEP_MS, answered, atPanel, done, modify, settled, toStep } from "./lib.mjs";

const root = fileURLToPath(new URL("../../src/motionsim/webui/", import.meta.url));
const types = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".zip": "application/zip",
  ".json": "application/json",
  ".woff2": "font/woff2",
  ".wasm": "application/wasm",
};
let server = null;
let url = process.argv[2];
if (!url) {
  server = createServer(async (req, res) => {
    const path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^(\.\.[/\\])+/, "");
    try {
      const body = await readFile(join(root, path === "/" || path === "\\" ? "index.html" : path));
      res.writeHead(200, {
        "content-type": types[extname(path)] ?? (path.length <= 1 ? "text/html" : "application/octet-stream"),
      });
      res.end(body);
    } catch {
      res.writeHead(404);
      res.end();
    }
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  url = `http://127.0.0.1:${server.address().port}/`;
}

const failed = [];
const hold = (ok, what) => {
  if (!ok) failed.push(what);
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
};
const browser = await chromium.launch();
// One context for both widths, so the browser's engine is fetched once and kept.
const context = await browser.newContext({ reducedMotion: "reduce" });

/** The application walked, by its made-up part: the robot joint. */
const APPLICATION = "example-mosfet";
/** A power product, walked as a unit of stages. */
const UNIT = "home_battery";
/** The design's blocks, in their set order, for a drive on a battery. */
const BLOCKS = ["budget", "switch", "motor", "supply", "controller", "control"];

/** A page of the context, with what went wrong on it: an error thrown, a refusal of the page's
 *  own security policy, and a request the file server could not answer (the hosted page asks
 *  no server for anything but its own files). */
async function opened(width, height) {
  const page = await context.newPage();
  await page.setViewportSize({ width, height });
  page.errors = [];
  page.on("pageerror", (e) => page.errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error" && /Content Security Policy|Refused to/.test(m.text())) page.errors.push(m.text());
  });
  page.on("response", (r) => {
    if (r.status() >= 400) page.errors.push(`${r.status()} for ${r.request().method()} ${r.url()}`);
  });
  await page.goto(url, { waitUntil: "load" });
  await page.evaluate(() => localStorage.clear());
  await page.reload({ waitUntil: "load" });
  await page.waitForSelector("#panel h2", { timeout: ANSWER_MS });
  return page;
}

const textOf = (page, selector) =>
  page.evaluate((s) => document.querySelector(s)?.textContent?.replace(/\s+/g, " ").trim() ?? "", selector);
const fits = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
const watts = (said) => Number(/Power-stage loss[\s\S]*?(\d+(?:\.\d+)?)\s?W/.exec(said)?.[1]);

/** The figures beside the drawing, once nothing of them is on its way. */
async function figures(page) {
  await settled(page, ANSWER_MS);
  return textOf(page, "#readouts");
}

async function journey(width, height) {
  const at = `${width} px`;
  const page = await opened(width, height);
  const text = (selector) => textOf(page, selector);

  // A first visit asks how to start, before any file is asked for: the applications to choose
  // from, a part of one's own, or a description. Nothing is worked out yet.
  await page.waitForSelector(`#panel [data-first-app="${APPLICATION}"]`, { timeout: ANSWER_MS });
  const first = await page.evaluate(() => ({
    ways: [...document.querySelectorAll("#panel [data-way]")].map((w) => w.dataset.way),
    tiles: document.querySelectorAll("#panel [data-first-app]").length,
    figures: document.querySelector("#readouts")?.textContent ?? "",
    verdict: document.querySelectorAll(".verdict-line, #verdict-strip:not(:empty)").length,
  }));
  hold(
    !/Power-stage loss|\d\s?W\b|\d\s?°C/.test(first.figures) && first.verdict === 0,
    `${at}: nothing is worked out before an application or a part is chosen`,
  );
  hold(
    ["app", "part", "describe"].every((w) => first.ways.includes(w)) && first.tiles >= 11,
    `${at}: the first screen asks how to start: ${first.ways.join(", ")}; ${first.tiles} applications`,
  );
  hold(await fits(page), `${at}: the first screen fits the width`);

  // The application chosen: what such drives are usually built with is said, the switch among
  // it, with the one way on. Still nothing is worked out.
  await page.click(`#panel [data-first-app="${APPLICATION}"]`);
  await page.waitForSelector("#panel .practice-row", { timeout: ANSWER_MS });
  const practice = await page.evaluate(() =>
    [...document.querySelectorAll("#panel .practice-name")].map((n) => n.textContent.trim()),
  );
  hold(
    practice.includes("Switch") && (await page.locator("#panel [data-first-use]").count()) === 1,
    `${at}: the application's common practice names its switch (${practice.join(", ")}) and leads on`,
  );
  hold(
    !/Power-stage loss/.test(await text("#readouts")) && (await page.locator(".verdict-line").count()) === 0,
    `${at}: no verdict on the application's practice`,
  );
  hold(await fits(page), `${at}: the practice fits the width`);

  // What it must do: the application's requirements, each in a box, proposed.
  await page.click("#panel [data-first-use]");
  await atPanel(page, AT.requirements);
  await page.waitForSelector("#panel [data-req]", { timeout: ANSWER_MS });
  hold((await page.locator("#panel [data-req]").count()) >= 3, `${at}: what it must do asks its requirements`);
  hold(await fits(page), `${at}: what it must do fits the width`);

  // The design, block by block: the switch we propose stands in its block, with the ways to
  // change it or bring the user's own part.
  await page.click(`#panel .actions [data-go][data-step="${AT.design}"]`);
  await atPanel(page, AT.design);
  await page.waitForSelector("#panel [data-block-door]", { timeout: ANSWER_MS });
  await page.waitForFunction(() => !document.querySelector("#panel .waiting"), null, { timeout: ANSWER_MS });
  const blocks = await page.evaluate(() =>
    [...document.querySelectorAll("#panel [data-block-door]")].map((d) => d.dataset.blockDoor),
  );
  hold(
    BLOCKS.every((b) => blocks.includes(b)),
    `${at}: the design is built of its blocks (${blocks.join(", ")})`,
  );
  await page.click('#panel [data-block-door="switch"]');
  await page.waitForSelector("#panel #block-switch", { timeout: STEP_MS });
  const door = await page.evaluate(() => ({
    said: document.querySelector('#panel [data-block-door="switch"]')?.textContent?.replace(/\s+/g, " ").trim() ?? "",
    acts: [...document.querySelectorAll('#panel #block-switch [data-block-act="switch"]')].map((b) => b.dataset.act),
  }));
  hold(
    /made-up/i.test(door.said) && door.acts.includes("modify") && door.acts.includes("import"),
    `${at}: the power switch's block offers the switch we propose, or the user's own part (${door.acts.join(", ")})`,
  );
  hold(await fits(page), `${at}: the design fits the width`);

  // The answer: a verdict, and the loss it rests on.
  await page.click(`#panel .actions [data-go][data-step="${AT.answer}"]`);
  await atPanel(page, AT.answer);
  await answered(page);
  const verdict = await text("#panel .verdict-line .v-word");
  // The made-up part on its own application is one the tool passes: any other word is a change to look at.
  hold(/^Passes\b/.test(verdict), `${at}: the made-up part passes on its own application ("${verdict}")`);
  const loss = await figures(page);
  hold(/Power-stage loss[\s\S]*?[\d.]+ ?W/.test(loss), `${at}: a loss is shown`);
  hold(await fits(page), `${at}: the answer fits the width`);
  // The verdict's word is in the first screenful, not below the drawing, and is said once there.
  const said = await page.evaluate(() => {
    window.scrollTo(0, 0);
    const inSight = (el) => {
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= innerHeight && el.checkVisibility();
    };
    const line = document.querySelector("#panel .verdict-line .v-word");
    const strip = document.querySelector("#verdict-strip");
    return { line: !!line && inSight(line), strip: !!strip && !!strip.textContent.trim() && strip.checkVisibility() };
  });
  hold(said.line, `${at}: the verdict is said in the first screenful`);
  hold(!said.strip, `${at}: the verdict is not said twice`);

  // One setting changed, where the design keeps it: the answer follows it.
  await modify(page, "switch");
  await page.fill('#panel [data-bind="conditions.f_khz"]', "40");
  await page.dispatchEvent('#panel [data-bind="conditions.f_khz"]', "change");
  await done(page);
  await toStep(page, AT.answer);
  await page.waitForFunction(
    (was) => {
      const now = document.querySelector("#readouts")?.textContent?.replace(/\s+/g, " ").trim();
      return /Power-stage loss/.test(now ?? "") && now !== was;
    },
    loss,
    { timeout: ANSWER_MS },
  );
  await answered(page);
  const changed = await figures(page);
  hold(
    watts(changed) > watts(loss),
    `${at}: a higher switching frequency loses more (${watts(loss)} W, then ${watts(changed)} W)`,
  );

  // A reload brings back what was there, once the engine has started again.
  const word = await text("#panel .verdict-line");
  await page.reload({ waitUntil: "load" });
  await page.waitForSelector("#panel h2", { timeout: ANSWER_MS });
  await answered(page);
  hold((await figures(page)) === changed, `${at}: a reload shows the same figures`);
  hold((await text("#panel .verdict-line")) === word, `${at}: a reload shows the same verdict`);

  // What was read for the part is laid open beside it: asked of the engine in the browser.
  await modify(page, "switch");
  await page.click("#panel [data-review]");
  await page.waitForFunction(
    () => document.querySelector("#review") && !document.querySelector("#review .waiting"),
    null,
    { timeout: ANSWER_MS },
  );
  const review = await text("#review");
  hold(
    !/could not be opened/.test(review) && (await page.locator("#review svg").count()) > 0,
    `${at}: "Check what was read" lays the model open`,
  );
  await done(page);
  if (width > 900) await pack(page, at);
  hold(page.errors.length === 0, `${at}: no page error${page.errors.length ? `: ${page.errors[0]}` : ""}`);
  await page.close();
}

/** The Design Pack taken on the answer: made by the engine in the browser, and saved. */
async function pack(page, at) {
  await toStep(page, AT.answer);
  await answered(page);
  await settled(page, ANSWER_MS);
  const [download] = await Promise.all([
    page.waitForEvent("download", { timeout: ANSWER_MS }),
    page.click("#panel [data-design-pack]"),
  ]);
  const said = await textOf(page, "[data-design-pack-said]");
  hold(
    /^design_pack_.+\.zip$/.test(download.suggestedFilename()) && !/Not made/.test(said),
    `${at}: the Design Pack is made and saved (${download.suggestedFilename()})`,
  );
}

/** What only the hosted page can get wrong. Describe it asks a language model through a
 *  server: with none behind the page it says where it runs, and asks nobody. A power product is
 *  a unit of stages, worked out by the same engine in the browser: it is opened to its verdict. */
async function hosted(width, height) {
  const at = `${width} px`;
  const page = await opened(width, height);
  await page.waitForSelector(`#panel [data-first-app="${UNIT}"]`, { timeout: ANSWER_MS });
  const inBrowser = await page.evaluate(() =>
    fetch("engine/mode.json")
      .then((r) => r.json())
      .then(
        (m) => !m.server,
        () => false,
      ),
  );
  if (inBrowser) {
    await page.click('#panel [data-way="describe"]');
    await page.waitForSelector('#panel [data-way-body="describe"]', { timeout: STEP_MS });
    const body = await textOf(page, '#panel [data-way-body="describe"]');
    hold(
      /runs on your computer/.test(body) && (await page.locator("#panel [data-describe-go]").count()) === 0,
      `${at}: Describe it says it runs on your computer, and asks no server`,
    );
    await page.click('#panel [data-way="app"]');
  }
  await page.click(`#panel [data-first-app="${UNIT}"]`);
  await page.waitForSelector("#panel .actions .primary", { timeout: ANSWER_MS });
  for (const k of [AT.requirements, AT.design, AT.answer]) {
    await page.waitForFunction(() => !document.querySelector("#panel .waiting"), null, { timeout: ANSWER_MS });
    await page.click("#panel .actions .primary");
    await atPanel(page, k);
  }
  await answered(page);
  const verdict = await textOf(page, "#panel .verdict-line");
  hold(
    /: (Passes|Needs a change|Ruled out|Undecided)/.test(verdict),
    `${at}: a power product reaches its verdict (${verdict})`,
  );
  hold(await fits(page), `${at}: the power product's answer fits the width`);
  hold(page.errors.length === 0, `${at}: no page error${page.errors.length ? `: ${page.errors[0]}` : ""}`);
  await page.close();
}

try {
  await journey(1280, 900);
  await hosted(1280, 900);
  await journey(390, 800);
} catch (e) {
  hold(false, `the journey stopped: ${String(e.message ?? e).split("\n")[0]}`);
} finally {
  await browser.close();
  server?.close();
}
if (failed.length) {
  console.error(`\n${failed.length} failed`);
  process.exit(1);
}
console.log("\nthe hosted journey holds");
