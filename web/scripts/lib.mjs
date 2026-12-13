// What the scripts that drive the page share: opening it afresh, walking its journey (the
// application or a part of one's own, what it must do, the design, the answer), waiting until
// it has settled, and two parts that differ enough to be told apart at a glance.
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

/** The keys the page keeps in the browser. Only these are cleared, as the page itself does. */
export const KEYS = ["motionsim.bench.v11", "motionsim.devices.v1"];

/**
 * Two device files of different kinds: a 100 V part and a 600 V part, under names that
 * cannot be taken for each other. A result shown under the wrong one cannot pass for right.
 */
export function twoParts() {
  const folder = mkdtempSync(join(tmpdir(), "motionsim-parts-"));
  const made = (file, vendor, part) => {
    const text = readFileSync(new URL(`../../examples/${file}`, import.meta.url), "utf8")
      .replace(/^vendor:.*$/m, `vendor: ${vendor}`)
      .replace(/^part_number:.*$/m, `part_number: ${part}`);
    const path = join(folder, `${part.toLowerCase()}.device.yaml`);
    writeFileSync(path, text);
    return { path, name: `${vendor} ${part}`, id: part.toLowerCase() };
  };
  return {
    low: made("synthetic_mosfet_100v_100a.yaml", "Alfa", "LV-100"),
    high: made("synthetic_igbt_600v_30a.yaml", "Bravo", "HV-600"),
  };
}

/** How long an answer of the engine may take before a script calls the page stuck: the engine
 *  in the browser, on a slow machine, starts in a minute or two and answers several times slower
 *  than the installed one. A press that only redraws the page is given STEP_MS. */
export const ANSWER_MS = 480000;
export const STEP_MS = 60000;

/** What a page that has not settled is still waiting on, in a few words. */
export const waitingOn = (page) =>
  page.evaluate(() =>
    [
      document.body.dataset.busy && `busy: ${document.body.dataset.busy}`,
      document.body.hasAttribute("data-stale") && "marked stale",
      ...[...document.querySelectorAll(".waiting, .readout[aria-busy='true']")].map(
        (el) => `"${el.textContent.replace(/\s+/g, " ").trim().slice(0, 60)}"`,
      ),
      (document.querySelector("#engine-status:not([hidden])") ||
        document.querySelector("#readouts")?.textContent?.includes("Starting the engine")) &&
        "the engine starting",
      [...document.querySelectorAll("#compare-table td")].some((c) => c.textContent === "…") && "a comparison cell",
    ]
      .filter(Boolean)
      .join(", "),
  );

/** The page has nothing on its way: no answer awaited, no figure marked as waiting for one, and
 *  the engine not said to be starting in the top bar (as it is, in the browser, after each load).
 *  A page that does not settle in time fails with what it is still waiting on. */
export const settled = (page, timeout = ANSWER_MS) =>
  page
    .waitForFunction(
      () =>
        !document.body.dataset.busy &&
        !document.body.hasAttribute("data-stale") &&
        !document.querySelector(".waiting, .readout[aria-busy='true']") &&
        !document.querySelector("#engine-status:not([hidden])") &&
        !document.querySelector("#readouts")?.textContent?.includes("Starting the engine"),
      null,
      { timeout },
    )
    .catch(async (e) => {
      throw new Error(`${e.message.split("\n")[0]} waiting on ${await waitingOn(page).catch(() => "?")}`);
    });

/** The first screen's question: how to start. Where the page opens on a design kept before
 *  (a server keeps its last session), everything entered is cleared by the page's own Reset. */
export async function firstVisit(page) {
  await page.waitForSelector("#panel h2", { timeout: ANSWER_MS });
  const asks = () =>
    page.evaluate(() => !!document.querySelector("#panel [data-way]") && !document.querySelector(".part-apps"));
  if (await asks()) return;
  await page.click('[popovertarget="top-more"]');
  await page.click("#top-more [data-start-over]");
  await page.click("[data-reset-sure]");
  await page.waitForSelector("#panel [data-first-app]", { timeout: STEP_MS });
}

/** Open the page as on a first visit, and wait for its engine. */
export async function fresh(browser, url, viewport = { width: 1280, height: 900 }) {
  const page = await browser.newPage({ viewport, reducedMotion: "reduce" });
  page.faults = [];
  page.on("pageerror", (e) => page.faults.push(e.message));
  await page.goto(url);
  await page.evaluate((keys) => keys.forEach((k) => localStorage.removeItem(k)), KEYS);
  await page.reload();
  await firstVisit(page);
  await settled(page);
  return page;
}

/** What the page holds for the inputs, as it keeps it. */
export const kept = (page) => page.evaluate((key) => JSON.parse(localStorage.getItem(key) ?? "{}"), KEYS[0]);

/** The panel open now is panel k (src/steps.ts). */
export const atPanel = (page, k, timeout = STEP_MS) =>
  page.waitForFunction((n) => document.body.dataset.at === String(n), k, { timeout });

/** The panels, as the page numbers them, and the four of them the rail leads to. */
export const AT = { application: 0, requirements: 1, design: 2, parts: 3, motor: 4, supply: 5, load: 6, answer: 7 };

/** Go to a station by the rail (the application, what it must do, the design, the answer),
 *  and wait until it is the open one. */
export async function toStep(page, k) {
  await page.click(`#rail [data-step="${k}"]`);
  await atPanel(page, k);
}

/** The verdict of the design as it stands, said on the answer: no headline still being worked
 *  out, nothing waiting on the panel, nothing marked as from before. */
export const answered = (page, timeout = ANSWER_MS) =>
  page
    .waitForFunction(
      () =>
        document.body.dataset.at === "7" &&
        !!document.querySelector("#panel .verdict-line [data-state]") &&
        !document.querySelector("#panel .waiting") &&
        !document.querySelector("#panel :is(.verdict-line.working, .verdict-line.is-held)") &&
        !document.body.hasAttribute("data-stale"),
      null,
      { timeout },
    )
    .catch(async (e) => {
      throw new Error(`${e.message.split("\n")[0]} waiting on ${await waitingOn(page).catch(() => "?")}`);
    });

/** An application chosen from its tile on the first screen: its common practice is said, and
 *  the press under it leads to what it must do. */
export async function chooseApplication(page, id) {
  await page.click(`#panel [data-first-app="${id}"]`);
  await page.waitForSelector("#panel .practice-row", { timeout: ANSWER_MS });
  await page.click("#panel [data-first-use]");
  await atPanel(page, AT.requirements);
}

/** A part of one's own brought on the first screen, by "Start from a part": it is ranked
 *  against the applications, and taken on its own ("None, just this part") or for one of them,
 *  which leads to what it must do. The part is waited for by what the page shows: in the browser
 *  the engine may still be starting. A refusal ends the wait at once, with its words. */
export async function startFromPart(page, part, application = "") {
  await page.click('#panel [data-way="part"]');
  await page.setInputFiles("#part-file", part.path);
  const handle = await page.waitForFunction(
    () =>
      document.querySelector("#panel [data-part-app]")
        ? "in"
        : (document.querySelector("#panel .refusal")?.textContent ?? ""),
    null,
    { timeout: ANSWER_MS },
  );
  const got = await handle.jsonValue();
  if (got !== "in") throw new Error(`${part.name} was not added: ${got}`);
  await page.click(`#panel [data-part-app="${application}"]`);
  await atPanel(page, AT.requirements);
}

/** From what it must do, or the design, on to the answer by the press at the foot of each,
 *  and its verdict waited for. */
export async function walkToAnswer(page) {
  for (const k of [AT.design, AT.answer]) {
    if (Number(await page.evaluate(() => document.body.dataset.at)) >= k) continue;
    await page.click(`#panel .actions [data-go][data-step="${k}"]`);
    await atPanel(page, k);
  }
  await answered(page);
}

/** Walk on to the answer, and wait until nothing is on its way. */
export async function walkToResults(page) {
  await walkToAnswer(page);
  await settled(page);
}

/** A block of the design opened for a change: its door on the design, then its Modify. The
 *  power switch's opens the parts, the motor's the motor; the others change in their door. */
export async function modify(page, block) {
  if ((await page.evaluate(() => document.body.dataset.at)) !== String(AT.design)) await toStep(page, AT.design);
  const door = page.locator(`#panel [data-block-door="${block}"]`);
  await door.waitFor({ timeout: STEP_MS });
  if ((await door.getAttribute("aria-expanded")) !== "true") await door.click();
  await page.click(`#panel [data-block-act="${block}"][data-act="modify"]`);
  await page.waitForSelector("#panel [data-modify-done]", { timeout: STEP_MS });
}

/** Modify's one way out: back on the design. */
export async function done(page) {
  await page.click("#panel [data-modify-done]");
  await atPanel(page, AT.design);
}

/** A part brought beside the design's own, under the power switch's Modify, where the parts
 *  are compared. Waited for as the first part is. */
export async function bringBeside(page, part) {
  await modify(page, "switch");
  await page.setInputFiles("#panel #part-file", part.path);
  const handle = await page.waitForFunction(
    (id) =>
      document.querySelector(`#panel [data-device="${id}"]`)
        ? "in"
        : (document.querySelector("#panel .refusal")?.textContent ?? ""),
    part.id,
    { timeout: ANSWER_MS },
  );
  const got = await handle.jsonValue();
  if (got !== "in") throw new Error(`${part.name} was not added: ${got}`);
}

/** One of the answer's tabs opened: they stand under "Why, and what changes it" and then
 *  "Losses, motion and limits", each pressed where it is still shut. */
export async function openTab(page, tab) {
  for (const level of [1, 2]) {
    const press = page.locator(`#panel [data-answer-level="${level}"][aria-expanded="false"]`);
    if (await press.count()) await press.click();
  }
  await page.click(`#panel .tabs [data-tab="${tab}"]`);
}

/** Where two texts of the page part, as a few words of each, for a failure to name. */
export function parting(a, b) {
  let k = 0;
  while (k < a.length && a[k] === b[k]) k++;
  const at = Math.max(0, k - 40);
  return `"${a.slice(at, k + 80)}" became "${b.slice(at, k + 80)}"`;
}

/** Everything the results say, as text: the figures, the table and the open tab. */
export const shown = (page) =>
  page.evaluate(() =>
    ["#readouts", "#compare-table", "#tab-body"]
      .map((s) => document.querySelector(s)?.textContent?.replace(/\s+/g, " ").trim() ?? "")
      .join(" | "),
  );
