import "./style.css";
import { unitOn } from "./unit/journey";
import "./charts/plot.css";
import "./model/model.css";
import { api, boot, storedParts } from "./api";
import { compute } from "./engine";
import { fitFor } from "./engine/fit";
import { presetsFor } from "./engine/loads";
import { suggestFor } from "./engine/suggest";
import { wire } from "./events";
import { escape } from "./format";
import { keptBack, restore } from "./restore";
import { arrivalFor } from "./arrive";
import { initial, KEY, save } from "./state";
import { APPLICATION, DESIGN, DEVICE, MOTOR, WALK } from "./steps";
import { app, res, ui } from "./store";
import { $ } from "./views/html";
import { renderRail } from "./views/rail";
import { connect, frame, renderEngineStatus, renderPanel, topBar } from "./views/render";
import { loadResults } from "./views/resultsload";
import { renderStage } from "./views/stage";
import { startShared } from "./session";
import { hooks, hotLink } from "./model/view";
import { blockOfModelDoor, openPart } from "./views/doors";
import { board, boardAnswer, followBlock, lightChip, openBlock } from "./views/design";
import { controlState } from "./views/doorsetup";
import type { BlockId } from "./views/blocks";
import type { PartId } from "./views/doors";
import { tooltips } from "./tips";
import { controllerJudged } from "./views/controllerask";
import { judgedController } from "./judgedcontroller";

/** The engine in the browser has started: take its list of parts, and drop from the saved
 *  choice any part it does not hold. */
async function engineReady(ready: Promise<void>): Promise<boolean> {
  try {
    await ready;
    // A part kept from an earlier visit that the engine came up without is brought again
    // before anything is taken off the page: the page says it is starting until then.
    app.setup = await keptBack(app.state, await api.setup(), storedParts(), api);
  } catch (e) {
    ui.starting = null;
    res.fault =
      `The engine could not start in this browser: ${(e as Error).message}. Its numerical libraries are ` +
      "fetched from cdn.jsdelivr.net: a network that blocks that address stops it.";
    renderEngineStatus();
    renderStage();
    renderPanel(true);
    return false;
  }
  ui.starting = null;
  renderEngineStatus();
  renderPanel(true);
  return true;
}

function drawAll(): void {
  renderRail();
  renderPanel(true);
  renderStage();
}

/** Draw the page for the first time. What was kept is held to the page's shape when it is
 *  read; should it still be something the page cannot draw, it is cleared and said to have
 *  been, since a kept state that stops the page would stop it on every visit after. */
function firstDraw(): void {
  try {
    drawAll();
  } catch {
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* nothing is kept here */
    }
    app.state = initial(app.setup);
    ui.cleared = true;
    drawAll();
  }
}

async function start(): Promise<void> {
  const page = $("#app");
  page.innerHTML = topBar();
  // Counted from when the page began to load: that is how long the person has waited.
  ui.startAt = Math.round(performance.timeOrigin);
  let engine: Awaited<ReturnType<typeof boot>>;
  try {
    engine = await boot((text, stage) => {
      ui.starting = text;
      ui.startStage = stage;
      renderEngineStatus();
      if (document.querySelector("#stage")) renderStage();
    });
  } catch (e) {
    const how = "Reload the page. If you run it yourself, start it with <code>motionsim serve</code>.";
    const why = escape((e as Error).message);
    page.innerHTML = `<div class="dead"><h1>motionsim could not start</h1><p>${why}</p><p>${how}</p></div>`;
    return;
  }
  app.setup = engine.setup;
  // In the browser the forms are drawn at once from a packed copy of the first screen,
  // while the engine loads behind them.
  const inBrowser = engine.mode === "browser";
  if (inBrowser && !ui.starting) {
    ui.starting = "Starting the Python runtime";
    renderEngineStatus();
  }
  app.state = restore(app.setup, inBrowser);
  // A first visit (nothing brought, nothing typed) opens on one question: your part, or a made-up one.
  const s0 = app.state;
  ui.firstRun = firstVisit(s0);
  // Left on the parts with nothing brought, the walk opens again where it starts: the application.
  if (ui.firstRun) s0.step = APPLICATION;
  page.insertAdjacentHTML("beforeend", frame());
  // On a page served on this machine the session it keeps is read before the page is shown: a
  // browser coming back with nothing of its own would show the first screen, then jump to the
  // design the session holds. The bar stays; the rest waits, a moment at most.
  const reading = !inBrowser && api.mode() === "server";
  if (reading) document.body.dataset.reading = "";
  const shown = () => delete document.body.dataset.reading;
  if (reading) setTimeout(shown, 2500);
  connect();
  wire();
  tooltips();
  firstDraw();
  // The results' code is fetched once the first screen is up, so it is there by the time
  // they are opened; a first visit does not wait for it.
  window.addEventListener("load", () => setTimeout(() => void loadResults().catch(() => undefined), 3000), {
    once: true,
  });
  askAhead();
  history.replaceState({ walk: WALK, step: app.state.step }, "");
  // On a page served on this machine, the design is the one shared with a coding agent. A browser
  // that kept nothing opens on the design the session holds, not on its application (arrive.ts).
  if (!inBrowser) await startShared().then(arriveShared).finally(shown);
  if (inBrowser && !(await engineReady(engine.ready))) return;
  if (app.state.step === MOTOR && !unitOn()) fitFor(true);
  await compute();
}

/** The session's design taken up by a tab that kept nothing: the tab stands on its design. */
function arriveShared(): void {
  const view = arrivalFor(ui.firstRun, app.state);
  if (!view) return;
  Object.assign(app.state, view);
  ui.firstRun = false;
  save(app.state);
  history.replaceState({ walk: WALK, step: app.state.step }, "");
  drawAll();
}

/** A first visit: nothing brought, typed or chosen yet, the unit included. */
const firstVisit = (s: typeof app.state): boolean =>
  s.step <= DEVICE && !s.devices.length && !s.added.length && !Object.keys(s.typed).length && !s.unit;

/** What a drive asks of the engine on opening. The unit works nothing out of a drive: its
 *  answer is asked on its own step. */
function askAhead(): void {
  if (unitOn()) return;
  void suggestFor();
  if (app.state.step >= DESIGN) void presetsFor();
}

void start();

hooks.lit = () => board.open;
hooks.controller = controllerJudged;
hooks.control = () => {
  const st = controlState(!!boardAnswer());
  return st && { level: st.tone, why: st.why };
};
judgedController.now = controllerJudged;
const blockOfDoor = (id: string): BlockId | null => blockOfModelDoor(id, unitOn());
hooks.canOpen = (id) => blockOfDoor(id) !== null;
hooks.follow = (id) => {
  const block = blockOfDoor(id);
  if (block) followBlock(block);
};
// A link on the drawing and its chip in the door light together; a link pressed opens the other block.
hooks.linkHover = (key) => {
  lightChip(key);
  hotLink(key);
};
hooks.linkPress = (link) => openBlock(link.key.split(":")[2] as BlockId);
hooks.openPart = (id) => {
  const block = blockOfDoor(id);
  if (!block) return false;
  if (unitOn()) openBlock(block);
  else openPart(id as PartId | BlockId);
  return true;
};
