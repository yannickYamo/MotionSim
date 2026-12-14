// The route the budgets walk takes (budgets.mjs): the seven drives and the four energy products,
// through every station, with the swaps. Each drive: tile -> practice (the product drawn) -> Use
// -> what it must do -> Keep these and design it -> the design with each of its blocks opened
// (under the switch's Modify the parts compared; under the supply's the DC link with a part
// taken out and put back) -> the answer, read down its two levels -> its three places (the
// control lab, the twin, the Design Pack); on the mains drives the supply on the mains, the
// front end's circuits, its part swapped and the answer again; on the robot joint a part of
// one's own beside the proposed one. The battery power unit: what it must do, its design, the
// answer, its loads and battery, the boost taken out and put back, every stage's parts and the
// 12 V side's part swapped; the three solar and portable products: tile to answer through
// their design.
//
// A drive's first answer is held to the budget of a first answer; its answer after a change
// (the hottest air 5 K warmer) to the budget of an answer after a change.
//
// It is called with { page, check, press, clock, ownPart }:
//   check(name)        records the state reached (layout shift since the last state, axe, timings);
//   press(locator, how) presses as a user does and samples the time to the page's first feedback;
//   clock(id)          starts a timed step: .stop() records it against the next state.
// The search for the load a part carries (the load margin) is timed by budgets.mjs itself, from
// the page's asking for it to its last line, wherever in the route the page asks.
// Every wait is bounded, so a page that never answers fails on the state it was going to.
export const APPS = [
  ["washing machine", "example", "mains"],
  ["robot joint", "example-mosfet", "battery"],
  ["cordless tool", "example-mosfet-40v", "battery"],
  ["vacuum", "example-gan", "battery"],
  ["drone", "example-mosfet-80v", "battery"],
  ["compressor", "example-sic", "mains"],
  ["electric car", "example-sic-module", "battery"],
];
export const UNIT = "unit";
/** The energy products walked tile to answer beside the battery power unit. */
export const SUNS = [
  ["home battery", "home_battery"],
  ["solar inverter", "string_inverter"],
  ["power station", "power_station"],
];

/** The panels the walk stands on, as the page numbers them (src/steps.ts). */
const AT = { requirements: "1", design: "2", parts: "3", answer: "7" };
/** The rail's stations. */
const STATION = { application: 0, requirements: 1, design: 2, answer: 3 };
/** The design's blocks, in their set order: a drive on the mains has its front end among them. */
const blocksOf = (supply) => [
  "budget",
  ...(supply === "mains" ? ["front_end"] : []),
  "switch",
  "motor",
  "supply",
  "controller",
  "control",
];
/** A block's name in a state's name. */
const said = (id) => id.replace("_", " ");

/** How long a step may take before the walk calls it stuck. Far above any budget: these bound
 *  the walk, the budgets judge it. */
const ANSWER_MS = 300000;
const STEP_MS = 60000;

/** The answer step, final: no waiting line, no working headline, nothing marked stale. */
const isFinal = () =>
  document.body.dataset.at === "7" &&
  !!document.querySelector("#panel .verdict-line [data-state]") &&
  !document.querySelector("#panel .waiting") &&
  !document.querySelector("#panel :is(.verdict-line.working, .verdict-line.is-held)") &&
  !document.body.hasAttribute("data-stale");

/** The load the part carries, found: its figure on the answer no longer being worked out. The
 *  search is long on a long motion, and the walk waits for it so that it is timed, not given
 *  up by the next press. Past the bound the walk goes on: the search's own budget says so. */
const marginFound = (page) =>
  page
    .waitForFunction(
      () => {
        const r = [...document.querySelectorAll("#panel .readout")].find((x) =>
          x.querySelector("dt")?.textContent?.includes("Load margin"),
        );
        return !r || (r.getAttribute("aria-busy") !== "true" && !r.classList.contains("working"));
      },
      null,
      { timeout: ANSWER_MS, polling: 50 },
    )
    .catch(() => undefined);

async function answerFinal(page) {
  await page.waitForFunction(isFinal, null, { timeout: ANSWER_MS, polling: 50 });
  return (await page.locator("#panel .verdict-line").first().textContent()).trim();
}

/** A stage's ranking shown, worked out. */
async function ranked(page, list) {
  await page.locator(`[data-stage-parts="${list}"] [data-stage-part]`).first().waitFor({ timeout: 120000 });
  await page.waitForFunction(
    (l) =>
      !document.querySelector(`[data-stage-list="${l}"] .waiting`) &&
      !document.querySelector(`[data-stage-list="${l}"][aria-busy="true"]`),
    list,
    { timeout: 120000 },
  );
}

/** A part of a ranked list that is not the proposed one, nor the one in use, and can be. */
async function otherPart(page, list) {
  const rows = page.locator(`[data-stage-parts="${list}"] [data-stage-part]`);
  const n = await rows.count();
  for (let k = 0; k < n; k++) {
    const r = rows.nth(k);
    if (!/Proposed|Cannot be/.test(await r.textContent()) && (await r.locator("[data-use-part]").count())) return r;
  }
  return null;
}

const settle = (page) => page.waitForTimeout(250);

async function reset(page, press) {
  await page.waitForLoadState("networkidle", { timeout: STEP_MS }).catch(() => undefined);
  await page.waitForTimeout(800);
  if (
    await page
      .locator("[data-first-app]")
      .first()
      .isVisible()
      .catch(() => false)
  )
    return;
  await press(page.locator('[popovertarget="top-more"]'));
  await press(page.locator("#top-more [data-start-over]"));
  await press(page.locator("[data-reset-sure]"));
  await page.locator("[data-first-app]").first().waitFor();
}

async function next(page, press, words) {
  const b = page.locator("#panel .actions .primary");
  const text = (await b.textContent()).trim();
  if (words && text !== words) throw new Error(`next said "${text}", not "${words}"`);
  await press(b);
  await settle(page);
}

/** The panel worked out: nothing on it waiting. */
const worked = (page) =>
  page.waitForFunction(() => !document.querySelector("#panel .waiting"), null, { timeout: STEP_MS });

/** The design drawn, its blocks worked out. */
async function designReady(page) {
  await page.locator("#panel [data-block-door]").first().waitFor({ timeout: STEP_MS });
  await worked(page);
}

const atPanel = (page, at) => page.waitForFunction((n) => document.body.dataset.at === n, at, { timeout: STEP_MS });

async function station(page, press, k) {
  await press(page.locator(`#rail [data-station="${k}"]`));
  await settle(page);
}

/** A block's door opened (if it is not), its body drawn. */
async function openBlock(page, press, id) {
  const door = page.locator(`#panel [data-block-door="${id}"]`);
  if ((await door.getAttribute("aria-expanded")) !== "true") await press(door);
  await page.locator(`#panel #block-${id}`).waitFor({ timeout: STEP_MS });
  await settle(page);
}

/** A block's Modify, from its open door: its full panel under Modify's header, on the step it
 *  is shown on (the parts' for a drive's switch, else the design's). */
async function modify(page, press, id, at = AT.design) {
  await openBlock(page, press, id);
  await press(page.locator(`#panel [data-block-act="${id}"][data-act="modify"]`));
  await atPanel(page, at);
  await page.locator(`#panel .modify-head [data-modify-to="${id}"][aria-current="true"]`).waitFor({ timeout: STEP_MS });
  await settle(page);
}

/** Modify left open by a walk that went on by the rail: closed from the design, so that the
 *  next application starts with none open. */
async function closeModify(page, press) {
  await station(page, press, STATION.design);
  await atPanel(page, AT.design);
  if (await page.locator("#panel [data-modify-done]").count()) await done(page, press);
}

/** Done, Modify's one way out: back on the design, its blocks worked out. */
async function done(page, press) {
  await press(page.locator("#panel [data-modify-done]"));
  await atPanel(page, AT.design);
  await page.locator("#panel .modify-head").waitFor({ state: "detached", timeout: STEP_MS });
  await designReady(page);
  await settle(page);
}

/** Opening an application: from the tile to its first answer, the practice, with nothing waiting. */
async function openApp(page, press, clock, tile) {
  const t = clock("time:first-answer");
  await press(page.locator(tile));
  await t.slow();
  await page.locator("#panel .practice-row").first().waitFor({ timeout: STEP_MS });
  await page.locator("#model:not([hidden])").waitFor({ timeout: STEP_MS });
  await page.waitForFunction(() => !document.querySelector("#panel .waiting"), null, { timeout: STEP_MS, polling: 50 });
  t.stop();
}

/** What it must do, from the rail, with what the drive runs from read. */
async function whatItRunsFrom(page, press) {
  await station(page, press, STATION.requirements);
  await atPanel(page, AT.requirements);
  await page.locator("#panel .needs-supply input[name='supply-kind']").first().waitFor({ timeout: STEP_MS });
}

/** On the mains: the supply set to the mains where it is asked, on what it must do, and the
 *  design with the front end's circuits side by side under its Modify. */
async function onTheMains(page, { check, press }, name) {
  await whatItRunsFrom(page, press);
  await press(page.locator('#panel .needs-supply input[name="supply-kind"][value="mains"]'), "check");
  await settle(page);
  await next(page, press, "Keep these and design it");
  await designReady(page);
  await modify(page, press, "front_end");
  // The circuits come with the front end's own answer; the panel says it is working until then.
  const circuits = page.locator('#panel input[data-bind="conditions.front_end"]');
  await circuits
    .first()
    .waitFor({ timeout: STEP_MS })
    .catch(() => undefined);
  if (!(await circuits.count())) throw new Error(`${name}: no front-end circuits under its Modify on the mains`);
  await check(`${name}: design on the mains`);
}

/** On the mains: the front end's part pressed under its Modify, its chip on Parts, another
 *  part used, and the answer worked out again: a swap, timed from the press to the re-judged answer. */
async function frontEndSwap(page, { check, press, clock }, name) {
  await press(page.locator('#panel button[data-parts-stage="front_end"]'));
  await atPanel(page, AT.parts);
  await ranked(page, "front_end");
  const on = await page.locator(".stage-chips .is-on").getAttribute("data-parts-stage");
  if (on !== "front_end") throw new Error(`${name}: the front end's part opened ${on}`);
  await check(`${name}: parts, front end`);
  const pick = await otherPart(page, "front_end");
  if (!pick) throw new Error(`${name}: no other front-end part to use`);
  const id = await pick.getAttribute("data-stage-part");
  const t = clock("time:swap");
  await press(pick.locator("[data-use-part]"));
  await t.slow();
  await page.locator(`[data-stage-part="${id}"][aria-current="true"]`).waitFor({ timeout: STEP_MS });
  await station(page, press, STATION.answer);
  await answerFinal(page);
  t.stop();
  await check(`${name}: answer, front end swapped`);
  await closeModify(page, press);
}

/** A part of one's own brought beside the proposed one under the switch's Modify, the proposed
 *  unticked, and the answer worked out again: a swap, timed from the untick to the re-judged answer. */
async function inverterSwap(page, { check, press, clock, ownPart }, name, proposed) {
  await station(page, press, STATION.design);
  await designReady(page);
  await modify(page, press, "switch", AT.parts);
  const fold = page.locator('details[data-fold="add-another"]');
  if (!(await fold.evaluate((d) => d.open))) await press(fold.locator(":scope > summary"));
  await page.locator("#part-file").setInputFiles(ownPart);
  await page.locator("#panel .read-result").waitFor({ timeout: STEP_MS });
  await check(`${name}: own part beside`);
  const t = clock("time:swap");
  await press(page.locator(`#panel input[data-device="${proposed}"]`), "uncheck");
  await t.slow();
  await station(page, press, STATION.answer);
  await answerFinal(page);
  t.stop();
  await check(`${name}: answer, own inverter part`);
  await closeModify(page, press);
}

/** The design's blocks, each opened in their set order: under the switch's Modify its other
 *  ways (the parts compared, one of one's own, its figures), under the supply's the DC link with
 *  a part taken out and put back. */
async function theBlocks(page, { check, press }, name, supply) {
  const blocks = blocksOf(supply);
  const doors = await page.locator("#panel [data-block-door]").evaluateAll((d) => d.map((x) => x.dataset.blockDoor));
  if (doors.join() !== blocks.join()) throw new Error(`${name}: the design's blocks are ${doors}`);
  for (const id of blocks) {
    await openBlock(page, press, id);
    await check(`${name}: design, ${said(id)} open`);
    if (id === "supply") await theLink(page, { check, press }, name);
    if (id === "switch") {
      await modify(page, press, "switch", AT.parts);
      await page.locator("#panel input[data-device]").first().waitFor({ timeout: STEP_MS });
      await check(`${name}: design, the switch's other ways`);
      await done(page, press);
    }
  }
}

/** The DC link's parts under the supply's Modify: one taken out and put back. */
async function theLink(page, { check, press }, name) {
  await modify(page, press, "supply");
  await page.locator("#panel #link-parts").waitFor({ timeout: STEP_MS });
  const part = name === "electric car" ? "contactor" : "fuse";
  const flip = (to) => page.locator(`#panel [data-link-part="${part}"][data-link-set="${to}"]`);
  // "Take it out" stands with the part's figures, under its fold.
  const fold = page.locator(`#panel details[data-fold="link-${part}"]`);
  if (!(await fold.evaluate((d) => d.open))) await press(fold.locator(":scope > summary"));
  await press(flip("off"));
  await flip("on").waitFor({ timeout: STEP_MS });
  await worked(page);
  await check(`${name}: design, ${part} out`);
  await press(flip("on"));
  await flip("off").waitFor({ state: "attached", timeout: STEP_MS });
  await done(page, press);
}

/** The answer's three places, each brought into view: from the model's strip where it shows
 *  them, else where they stand under the answer. */
async function thePlaces(page, { check, press }, name) {
  for (const [id, words] of [
    ["lab-place", "control lab"],
    ["bench-place", "twin"],
    ["pack-place", "Design Pack"],
  ]) {
    const end = page.locator(`#model [data-model-place="${id}"]`);
    if (await end.isVisible()) await press(end);
    else await page.locator(`#${id}`).scrollIntoViewIfNeeded();
    await settle(page);
    await check(`${name}: answer, the ${words}`);
  }
}

/** One drive, tile to answer, with its swaps. */
async function drive(page, ctx, [name, id, supply]) {
  const { check, press, clock } = ctx;
  await reset(page, press);
  await check(`${name}: applications`);
  await openApp(page, press, clock, `[data-first-app="${id}"]`);
  await check(`${name}: practice`);
  await press(page.locator("[data-first-use]"));
  await atPanel(page, AT.requirements);
  await check(`${name}: what it must do`);
  await next(page, press, "Keep these and design it");
  await designReady(page);
  await check(`${name}: design`);
  await theBlocks(page, ctx, name, supply);
  await theAnswer(page, ctx, name);
  await theLevels(page, ctx, name);
  await thePlaces(page, ctx, name);
  await changedAnswer(page, ctx, name);
  if (name === "robot joint" && ctx.ownPart) await inverterSwap(page, ctx, name, id);
  if (supply === "mains") {
    await onTheMains(page, ctx, name);
    await frontEndSwap(page, ctx, name);
  }
}

/** A change to what the drive must do, and its answer again: the hottest air it works in 5 K
 *  warmer, on what it must do, which asks every instant of the motion again. Timed from the
 *  press that goes back to the answer to the final answer. */
async function changedAnswer(page, { check, press, clock }, name) {
  await whatItRunsFrom(page, press);
  const field = page.locator('#panel .needs-supply [data-bind="conditions.t_ambient"]');
  const now = Number(await field.inputValue());
  if (!Number.isFinite(now)) throw new Error(`${name}: no air temperature to change on what it must do`);
  await field.fill(String(now + 5));
  await field.blur();
  await settle(page);
  const t = clock("time:answer");
  await station(page, press, STATION.answer);
  await t.slow();
  await answerFinal(page);
  t.stop();
  await marginFound(page);
  await check(`${name}: answer, 5 K warmer`);
}

/** "See the answer", the application's first, timed to the final answer. */
async function theAnswer(page, { check, press, clock }, name) {
  const t = clock("time:first-answer");
  await next(page, press, "See the answer");
  await t.slow();
  await answerFinal(page);
  t.stop();
  await marginFound(page);
  await check(`${name}: answer`);
}

/** The answer opened past its box: the walk reads what is under "Why, and what changes it". */
async function openDepth(page, press) {
  const more = page.locator('#panel [data-answer-level="1"][aria-expanded="false"]');
  if (await more.count()) await press(more.first());
}

/** A drive's answer read down its two levels: why, and what changes it; then the losses, the
 *  motion and the limits, whose tabs the second level shows. Both are closed again after: the
 *  page keeps them as they were left, and the next application's answer is read from its box. */
async function theLevels(page, { check, press }, name) {
  const level = (k, open) => page.locator(`#panel [data-answer-level="${k}"][aria-expanded="${open}"]`).first();
  await press(level(1, false));
  await settle(page);
  await check(`${name}: answer, why and what changes it`);
  await press(level(2, false));
  await page.locator("#panel .tabs [data-tab]").first().waitFor({ timeout: STEP_MS });
  await settle(page);
  await check(`${name}: answer, losses, motion and limits`);
  await press(level(2, true));
  await press(level(1, true));
  await level(1, false).waitFor({ timeout: STEP_MS });
  await settle(page);
}

/** The unit's Parts: every chip, the 12 V side's part swapped, and the answer again. */
async function unitParts(page, { check, press, clock }) {
  await station(page, press, STATION.design);
  await designReady(page);
  await modify(page, press, "inverter");
  await press(page.locator(`#panel button[data-step="${AT.parts}"]`));
  await atPanel(page, AT.parts);
  const chips = await page
    .locator(".stage-chips [data-parts-stage]")
    .evaluateAll((b) => b.map((x) => x.dataset.partsStage));
  if (chips.join() !== "boost,inverter,aux,charger") throw new Error(`unit chips: ${chips}`);
  for (const chip of chips) {
    await press(page.locator(`.stage-chips [data-parts-stage="${chip}"]`));
    for (const list of chip === "aux" ? ["aux", "aux_low"] : [chip]) await ranked(page, list);
    await check(`unit: parts, ${chip}`);
  }
  await press(page.locator('.stage-chips [data-parts-stage="aux"]'));
  await ranked(page, "aux_low");
  const pick = await otherPart(page, "aux_low");
  if (!pick) throw new Error("unit: no other 12 V part to use");
  const id = await pick.getAttribute("data-stage-part");
  const t = clock("time:swap");
  await press(pick.locator("[data-use-part]"));
  await t.slow();
  await page.locator(`[data-stage-part="${id}"][aria-current="true"]`).waitFor({ timeout: STEP_MS });
  await station(page, press, STATION.answer);
  await atPanel(page, AT.answer);
  await page.waitForFunction(
    () => !document.querySelector("#panel :is(.verdict-line.working, .verdict-line.is-held)"),
    null,
    {
      timeout: ANSWER_MS,
      polling: 50,
    },
  );
  t.stop();
  await check("unit: answer, 12 V side swapped");
  await openDepth(page, press);
  const fold = page.locator('details[data-fold="stage-parts-aux"]');
  await press(fold.locator(":scope > summary"));
  await page
    .locator('[data-fold="stage-parts-aux"] [data-stage-part] [data-state]')
    .first()
    .waitFor({ timeout: 120000 });
  await fold.scrollIntoViewIfNeeded();
  await check("unit: answer, parts on the 12 V supply");
  await unitBridges(page, { check, press, clock });
}

/** The battery stage's chart: its other ways drawn once worked out, a dual active bridge taken
 *  from it, the answer on the bridges, and the way back. */
async function unitBridges(page, { check, press, clock }) {
  await openDepth(page, press);
  const way = page.locator('#panel .trade-point[data-take-of="boost"]', { hasText: "Dual active bridge" });
  await way.first().waitFor({ timeout: ANSWER_MS });
  await way.first().scrollIntoViewIfNeeded();
  await check("unit: the battery stage's other ways");
  const t = clock("time:take");
  // The point is pressed on its dot: its group also holds the figures said under the chart.
  await press(way.first().locator("circle.trade-hit"));
  await page.waitForFunction(
    () => !document.querySelector("#panel :is(.verdict-line.working, .verdict-line.is-held)"),
    null,
    {
      timeout: ANSWER_MS,
      polling: 50,
    },
  );
  t.stop();
  await page.locator("#panel [data-unit-khz-undo]").waitFor({ timeout: STEP_MS });
  await check("unit: answer, a dual active bridge taken");
  await press(page.locator("#panel [data-unit-khz-undo]"));
  await page.waitForFunction(
    () => !document.querySelector("#panel :is(.verdict-line.working, .verdict-line.is-held)"),
    null,
    {
      timeout: ANSWER_MS,
      polling: 50,
    },
  );
  await check("unit: answer, the boost back");
  await closeModify(page, press);
}

/** Another kind chosen in a source's open door (the battery's cells, the array's modules): the
 *  door judged again with it in place, then back to ours. */
async function otherKind(page, { check, press }, name, id, choice, kind) {
  await openBlock(page, press, id);
  const radio = (checked = "") => page.locator(`#panel input[data-unit-choice="${choice}"][value="${kind}"]${checked}`);
  await press(radio(), "check");
  await radio(":checked").waitFor({ timeout: STEP_MS });
  await page.locator(`#panel .unit-door[data-fresh="true"]`).waitFor({ timeout: STEP_MS });
  await settle(page);
  await check(`${name}: design, ${id} of another kind`);
  await press(page.locator(`#panel [data-block-ours="${id}"]`));
  await designReady(page);
  await settle(page);
}

/** The unit's own figures, on its design after the cold answer: its loads under the outlets'
 *  Modify and its battery under the battery's, then under the bus's the boost taken out and put
 *  back (either press has the unit worked out again). */
async function unitFigures(page, { check, press }) {
  await modify(page, press, "output");
  await page.locator("#panel #unit-load-kw").waitFor({ timeout: STEP_MS });
  await check("unit: duty, loads");
  await done(page, press);
  await modify(page, press, "battery");
  await page.locator("#panel #unit-pack-series").waitFor({ timeout: STEP_MS });
  await check("unit: duty, battery");
  await done(page, press);
  await modify(page, press, "bus");
  const boost = (to, checked = "") => page.locator(`#panel input[name="boost"][value="${to}"]${checked}`);
  await press(boost("off"), "check");
  await boost("off", ":checked").waitFor({ timeout: STEP_MS });
  await worked(page);
  await settle(page);
  await check("unit: boost removed");
  await press(boost("on"), "check");
  await boost("on", ":checked").waitFor({ timeout: STEP_MS });
  await done(page, press);
}

/** The battery power unit: tile, card, Use, its design, the answer cold (headline and final
 *  timed), each block of its design opened, its loads and battery, the boost out and back, and
 *  its parts. */
async function theUnit(page, ctx) {
  const { check, press, clock } = ctx;
  await reset(page, press);
  await openApp(page, press, clock, '[data-first-app="unit"]');
  await check("unit: practice");
  await press(page.locator("[data-unit-use]"));
  await atPanel(page, AT.requirements);
  await check("unit: what it must do");
  await next(page, press, "Keep these and design it");
  await designReady(page);
  await check("unit: design");
  // The answer first: the switch's door draws the stages with their answer, and asks for it.
  const final = clock("time:unit-final");
  const head = clock("time:unit-headline");
  await next(page, press, "See the answer");
  await final.slow();
  // The headline: the first figures of the answer shown, before or with the final answer.
  const headline = page
    .waitForFunction(
      () =>
        !!document.querySelector("#panel .verdict-line:not(.working):not(.is-held)") ||
        [...document.querySelectorAll("#panel .key-figures:not([aria-hidden]) .figure")].some(
          (f) => f.textContent.trim() && f.textContent.trim() !== "—",
        ),
      null,
      { timeout: ANSWER_MS, polling: 50 },
    )
    .finally(() => head.stop())
    .catch(() => undefined);
  // The line while it works holds its room and may show nothing yet: there, not seen.
  await page
    .locator("#panel :is(.verdict-line.working, .verdict-line.is-held)")
    .waitFor({ state: "attached", timeout: STEP_MS });
  await check("unit: answer working", { working: true });
  await page.waitForFunction(
    () => !document.querySelector("#panel :is(.verdict-line.working, .verdict-line.is-held)"),
    null,
    {
      timeout: ANSWER_MS,
      polling: 50,
    },
  );
  final.stop();
  await headline;
  await check("unit: answer");
  await station(page, press, STATION.design);
  await designReady(page);
  for (const id of ["battery", "charger", "dcdc", "bus", "inverter", "output", "aux", "controller", "control"]) {
    await openBlock(page, press, id);
    await check(`unit: design, ${id} open`);
  }
  await otherKind(page, ctx, "unit", "battery", "pack.chemistry", "nmc");
  await unitFigures(page, ctx);
  await unitParts(page, ctx);
}

/** A solar or portable product walked as a unit: tile, card, Use, what it must do, its design,
 *  and the answer with its twin through time. */
async function theSun(page, ctx, [name, id]) {
  const { check, press, clock } = ctx;
  await reset(page, press);
  await openApp(page, press, clock, `[data-first-app="${id}"]`);
  await check(`${name}: practice`);
  await press(page.locator("[data-unit-use]"));
  await atPanel(page, AT.requirements);
  await check(`${name}: what it must do`);
  await next(page, press, "Keep these and design it");
  await designReady(page);
  await check(`${name}: design`);
  for (const block of ["battery", "inverter"]) {
    await openBlock(page, press, block);
    await check(`${name}: design, ${block} open`);
  }
  await otherKind(page, ctx, name, "solar", "solar.module", "n_type_430");
  await otherKind(page, ctx, name, "battery", "pack.chemistry", "nmc");
  await next(page, press, "See the answer");
  await page.locator("#panel :is(#unit-twin, #unit-day)").first().waitFor({ state: "attached", timeout: ANSWER_MS });
  await check(`${name}: answer`);
}

/** The whole route, or the applications named in `only` (by name, "unit" among them). An application
 *  that stops is reported by `ctx.stopped` with the state it was going to, and the walk goes on
 *  with the next one from the start. */
export async function route(page, ctx, only = null) {
  const legs = [
    ...APPS.map((app) => [app[0], () => drive(page, ctx, app)]),
    [UNIT, () => theUnit(page, ctx)],
    ...SUNS.map((sun) => [sun[0], () => theSun(page, ctx, sun)]),
  ];
  for (const [name, leg] of legs) {
    if (only && !only.includes(name)) continue;
    try {
      await leg();
    } catch (error) {
      // Where the walk stopped, as it looked: a picture beside the report, when one is asked for.
      if (process.env.BUDGETS_SHOTS) {
        const at = `${process.env.BUDGETS_SHOTS}/stopped-${name.replace(/\W+/g, "-")}-${page.viewportSize()?.width}.png`;
        await page.screenshot({ path: at }).catch(() => undefined);
      }
      ctx.stopped(name, error);
    }
  }
}
