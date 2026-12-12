// The route the budgets walk takes (budgets.mjs): the seven drives and the four energy products,
// through every station, with the swaps. Each drive: tile -> practice (the product drawn) -> Use
// -> what it must do -> Keep these and design it -> the design with each of its six blocks
// opened (the supply's DC link with a part taken out and put back; the switch's other ways)
// -> the answer -> its three places (the control lab, the twin, the Design Pack); on the mains
// drives the supply set to the mains, the front end's part swapped and the answer again; on the
// robot joint a part of one's own beside the proposed one. The battery power unit: what it must
// do, its design with the boost taken out and put back, its set-ups, the answer, every stage's
// parts and the 12 V side's part swapped; the three solar and portable products: tile to answer
// through their design.
//
// A drive's first answer is held to the budget of a first answer; its answer after a change
// (the heatsink 5 K warmer) to the budget of an answer after a change.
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

/** The panels, as the page numbers them (src/steps.ts). */
const AT = { requirements: "1", design: "2", parts: "3", motor: "4", supply: "5", load: "6", answer: "7" };
/** The rail's stations. */
const STATION = { application: 0, requirements: 1, design: 2, answer: 3 };
/** The design's six blocks, in their set order. */
const BLOCKS = ["budget", "switch", "motor", "supply", "controller", "control"];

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

/** The design drawn, its blocks worked out: nothing on the panel waiting. */
async function designReady(page) {
  await page.locator("#panel [data-block-door]").first().waitFor({ timeout: STEP_MS });
  await page.waitForFunction(() => !document.querySelector("#panel .waiting"), null, { timeout: STEP_MS });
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

/** A block's full set-up, from its open door: the panel it leads to. */
async function fullSetup(page, press, id, at) {
  await openBlock(page, press, id);
  await press(page.locator(`#panel #block-${id} .door-more [data-step="${at}"]`).first());
  await atPanel(page, at);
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

/** On the mains: the supply set to the mains on its full set-up, and the design with its front
 *  end in the supply's door. */
async function onTheMains(page, { check, press }, name) {
  await station(page, press, STATION.design);
  await designReady(page);
  await fullSetup(page, press, "motor", AT.motor);
  await press(page.locator(`#panel .duty-switch [data-duty="${AT.supply}"]`));
  await press(page.locator('#panel input[name="supply-kind"][value="mains"]'), "check");
  await settle(page);
  await station(page, press, STATION.design);
  await designReady(page);
  await openBlock(page, press, "supply");
  // The circuits come with the front end's own answer; the row says it is working until then.
  const circuits = page.locator('#panel #block-supply .path-front input[data-bind="conditions.front_end"]');
  await circuits
    .first()
    .waitFor({ timeout: STEP_MS })
    .catch(() => undefined);
  if (!(await circuits.count())) throw new Error(`${name}: no front-end circuits in the supply's door on the mains`);
  await check(`${name}: design on the mains`);
}

/** On the mains: the front end's part pressed in the supply's door, its chip on Parts, another
 *  part used, and the answer worked out again: a swap, timed from the press to the re-judged answer. */
async function frontEndSwap(page, { check, press, clock }, name) {
  await press(page.locator('#panel #block-supply [data-parts-stage="front_end"]'));
  await atPanel(page, AT.parts);
  await ranked(page, "front_end");
  const on = await page.locator(".stage-chips .is-on").getAttribute("data-parts-stage");
  if (on !== "front_end") throw new Error(`${name}: the front end block opened ${on}`);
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
}

/** A part of one's own brought beside the proposed one, the proposed unticked, and the answer
 *  worked out again: a swap, timed from the untick to the re-judged answer. */
async function inverterSwap(page, { check, press, clock, ownPart }, name, proposed) {
  await station(page, press, STATION.design);
  await designReady(page);
  await openBlock(page, press, "switch");
  await press(page.locator('#panel input[name="switch-way"][value="bring"]'), "check");
  await press(page.locator(`#panel #block-switch [data-step="${AT.parts}"]`));
  await atPanel(page, AT.parts);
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
}

/** The design's six blocks, each opened in their set order: the supply's DC link with a part
 *  taken out and put back, the switch's other ways shown. */
async function theBlocks(page, { check, press }, name) {
  for (const id of BLOCKS) {
    await openBlock(page, press, id);
    await check(`${name}: design, ${id} open`);
    if (id === "supply") await theLink(page, { check, press }, name);
    if (id === "switch") {
      await press(page.locator('#panel input[name="switch-way"][value="another"]'), "check");
      await settle(page);
      await check(`${name}: design, the switch's other ways`);
      await press(page.locator('#panel input[name="switch-way"][value="keep"]'), "check");
    }
  }
}

/** The DC link's parts in the supply's door: one taken out and put back. */
async function theLink(page, { check, press }, name) {
  await openBlock(page, press, "supply");
  await page.locator("#panel #link-parts").waitFor({ timeout: STEP_MS });
  const part = name === "electric car" ? "contactor" : "fuse";
  await press(page.locator(`#panel [data-link-part="${part}"][data-link-set="off"]`));
  await page.waitForFunction(
    (p) => document.querySelector(`#panel [data-link-part="${p}"][data-link-set="off"]`)?.checked === true,
    part,
    { timeout: STEP_MS },
  );
  await designReady(page);
  await check(`${name}: design, ${part} out`);
  await press(page.locator(`#panel [data-link-part="${part}"][data-link-set="on"]`));
  await designReady(page);
}

/** The answer's three places, each brought into view from the model's strip. */
async function thePlaces(page, { check, press }, name) {
  for (const [id, words] of [
    ["lab-place", "control lab"],
    ["bench-place", "twin"],
    ["pack-place", "Design Pack"],
  ]) {
    const end = page.locator(`#model [data-model-place="${id}"]`);
    if (await end.count()) await press(end);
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
  await theBlocks(page, ctx, name);
  await theAnswer(page, ctx, name);
  await thePlaces(page, ctx, name);
  await changedAnswer(page, ctx, name);
  if (name === "robot joint" && ctx.ownPart) await inverterSwap(page, ctx, name, id);
  if (supply === "mains") {
    await onTheMains(page, ctx, name);
    await frontEndSwap(page, ctx, name);
  }
}

/** A change to the design already open, and its answer again: the heatsink (or the air, where
 *  the stage is cooled to it) 5 K warmer, which asks every instant of the motion again. Timed
 *  from the press that goes back to the answer to the final answer. */
async function changedAnswer(page, { check, press, clock }, name) {
  await station(page, press, STATION.design);
  await designReady(page);
  await fullSetup(page, press, "motor", AT.motor);
  await press(page.locator(`#panel .duty-switch [data-duty="${AT.supply}"]`));
  await settle(page);
  const held = page.locator('#panel [data-bind="conditions.t_sink"]');
  const field = (await held.count()) ? held : page.locator('#panel [data-bind="conditions.t_ambient"]');
  const now = Number(await field.inputValue());
  if (!Number.isFinite(now)) throw new Error(`${name}: no temperature to change on the duty`);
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

/** The unit's Parts: every chip, the 12 V side's part swapped, and the answer again. */
/** The answer opened past its box: the walk reads what is under "Why, and what changes it". */
async function openDepth(page, press) {
  const more = page.locator('#panel [data-answer-level="1"][aria-expanded="false"]');
  if (await more.count()) await press(more.first());
}

async function unitParts(page, { check, press, clock }) {
  await station(page, press, STATION.design);
  await designReady(page);
  await openBlock(page, press, "switch");
  await press(page.locator('#panel input[name="switch-way"][value="another"]'), "check");
  await press(page.locator(`#panel #block-switch [data-step="${AT.parts}"]`));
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
}

/** The battery power unit: tile, card, Use, its path with the boost out and back, parts, the
 *  duty's three panels, the answer cold (headline and final timed), and its parts. */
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
  for (const id of ["budget", "switch", "supply", "controller", "control"]) {
    await openBlock(page, press, id);
    await check(`unit: design, ${id} open`);
  }
  await openBlock(page, press, "switch");
  await press(page.locator('#panel input[name="boost"][value="off"]'), "check");
  await page.waitForFunction(() => !document.querySelector('#panel input[name="boost"][value="on"]:checked'), null, {
    timeout: STEP_MS,
  });
  await settle(page);
  await check("unit: boost removed");
  await press(page.locator('#panel input[name="boost"][value="on"]'), "check");
  await settle(page);
  await fullSetup(page, press, "budget", AT.motor);
  await check("unit: duty, loads");
  await press(page.locator(`#panel .duty-switch [data-duty="${AT.supply}"]`));
  await settle(page);
  await check("unit: duty, battery");
  await press(page.locator(`#panel .duty-switch [data-duty="${AT.load}"]`));
  await settle(page);
  await check("unit: duty, air");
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
  await page.locator("#panel :is(.verdict-line.working, .verdict-line.is-held)").waitFor({ timeout: STEP_MS });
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
  await openBlock(page, press, "switch");
  await check(`${name}: design, switch open`);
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
