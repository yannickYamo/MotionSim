// Putting the views on the page: the frame, the panel of the open step, and the parts of
// it that follow the engine's answers.

import { pathRefusal } from "./pathanswer";
import { api } from "../api";
import { escape } from "../format";
import { icon } from "../icons";
import { since, tick } from "../elapsed";
import { DESIGN, DEVICE, LOAD, MOTOR, RESULTS, STEPS, SUPPLY, TABS } from "../steps";
import { unusedEntries } from "../boxes";
import { app, draw, focused, pending, res, ui } from "../store";
import { refitPick } from "../events/picker";
import { renderDialogs, DIALOGS } from "./adding";
import { devicesPanel } from "./device";
import { $, followedNote, reduced, refusal, say, spinner, waiting } from "./html";
import { loadPanel, renderPreview } from "./load";
import { hold, keepPlace } from "./held";
import { put } from "./morph";
import { fitBlock, motorPanel } from "./motor";
import { dutySwitch, modifyTail, named, nextButton, renderRail } from "./rail";
import { notReady } from "./tabs/ready";
import { loadResults, resultsNow } from "./resultsload";
import { controlEntry } from "../control/entry";
import { renderStage } from "./stage";
import { landOnColumn } from "./oncolumn";
import { landOnUndo } from "../unit/presses";
import { supplyPanel } from "./supply";
import { verdictFinal, verdictHead, verdictSaid as saidOf } from "./verdictline";
import { levelPress, shownAt } from "./answerlevel";
import { assumedRow } from "./assumed";
import { pin } from "../pin";
import { heroSkeleton, whatIfBar } from "./whatif";
import { applicationPanel, askingShown, firstRunShown, yourPartPanel, yourPartShown } from "./firstrun";
import { designPanel } from "./design";
import { requirementsPanel } from "./requirements";
import { CHAT_BUTTON, CHAT_PANEL } from "../chat/chat";
import { SETTINGS_DIALOG, SETTINGS_ITEM } from "../settings/view";
import { drawProposal } from "../engine/proposed";
import { redrawProposal } from "./proposed";
import { unitOn } from "../unit/journey";
import { chipNow, DRIVE_INVERTER } from "../stageparts";
import { stageChips, stagePanel } from "./stageparts";
import { unitSpoken } from "../unit/answer";
import { unitDutyPanel, unitPartsPanel, unitResultsPanel } from "../unit/views";

/** One item of the Export menu. */
const exportItem = (attrs: string, words: string, off: string) =>
  `<button type="button" role="menuitem" tabindex="-1" ${attrs} ${off}>${words}</button>`;

/** The ways to keep the answer, in one menu: the .md report, the PDF, the setup file. A way
 *  that writes the answer waits until it is final. `compare`: Compare as the menu's own group,
 *  so the foot is one row at every width (back, this menu, the primary; D409). */
function exportMenu(compare = false): string {
  // With no answer from the engine the figures on screen are from before: a report would set
  // them beside the inputs as they now stand, so none is written, and the notice says why.
  const off = res.fault ? 'disabled aria-describedby="fault"' : focused()?.result && !pending() ? "" : "disabled";
  const writing = ui.savingMd > 0;
  const items = [
    exportItem(
      "data-report-md",
      writing ? `${spinner}Writing the .md report, ${since(ui.savingMd)}` : `${icon("file-text")}.md report`,
      writing ? 'disabled aria-busy="true"' : off,
    ),
    exportItem('data-report title="Opens the print dialog: choose Save as PDF"', `${icon("printer")}PDF`, off),
    exportItem("data-save-setup", `${icon("device-floppy")}Setup file`, ""),
    compare
      ? `<hr />` +
        exportItem(
          'data-pin-a title="Keep these figures as A; every key figure then shows its change from A"',
          `${icon("pin")}Compare`,
          "",
        )
      : "",
  ].join("");
  // On a phone the press is the menu's dots alone, named More.
  return (
    `<button type="button" class="ghost" id="export-button" popovertarget="export-menu" aria-haspopup="menu" ` +
    `aria-expanded="false"><span class="on-desk">${icon("download")}Export${icon("chevron-down")}</span>` +
    `<span class="on-phone">${icon("dots")}<span class="sr-only">More</span></span></button>` +
    `<div id="export-menu" class="menu" popover="auto" role="menu" aria-labelledby="export-button">${items}</div>`
  );
}

/** The foot of the answer, one row: Back at its left as on every step, then Export (which holds
 *  Compare) and the one orange press, the control lab, until a result is pinned. */
function resultsActions(): string {
  const { state } = app;
  const c = focused();
  if (!state.devices.length) {
    const choose = `<button type="button" class="primary" data-step="${DEVICE}">${icon("cpu")}Choose a device</button>`;
    return `<div class="actions results-actions"><span></span>${choose}</div>`;
  }
  const back = `<button type="button" class="ghost" data-step="${DESIGN}">${icon("arrow-left")}Back</button>`;
  // On a refusal the way to the step at fault is the primary action, in the tab above.
  const final = verdictFinal(c);
  // Until the verdict is final the press keeps its place, unseen and not to be pressed: the
  // foot does not lay itself out again when the answer comes.
  const held = final ? "" : ' disabled aria-hidden="true" tabindex="-1"';
  // A design refused, failed or waiting for a figure has no verdict on its way: no place is kept.
  const coming = !!c?.result && !res.blocked && !res.fault && !res.waiting && !pathRefusal(c);
  // The next meaningful step is the control lab: the primary, held until the verdict is final. Keeping
  // these figures as A is in Export's menu; once A is pinned nothing at the foot is orange.
  const lab = labPress(final, coming, held);
  const saved = ui.savedMd ? `<p class="quiet saved">${icon("circle-check")}Saved ${escape(ui.savedMd)}</p>` : "";
  return (
    `<div class="actions results-actions">${back}` +
    `<span class="save-as">${exportMenu(!pin.a && final)}${lab}</span></div>${saved}`
  );
}

/** The control lab's press at the foot of the answer: unseen and held until the verdict is final. */
const labPress = (final: boolean, coming: boolean, held: string): string =>
  pin.a || !(final || coming)
    ? ""
    : `<button type="button" class="primary${final ? "" : " awaited"}" data-control-rail data-go${held}>` +
      `Open the control lab${icon("arrow-right")}</button>`;

const tryAgain = `${icon("rotate-clockwise")}Try again`;

const ANSWER_H2 = `<h2 tabindex="-1">The answer</h2>`;

function resultsPanel(): string {
  const { state } = app;
  // The results' own code comes apart from the page's: where it has not come yet, the panel
  // says so under its heading and is drawn again once it has.
  const results = resultsNow();
  if (!results && ui.resultsFailed) {
    const said =
      "<p><b>The results could not be fetched.</b> Their part of the page did not come; " +
      "check the connection, then try again.</p>";
    const again = `<button type="button" class="ghost" data-retry-results>${tryAgain}</button>`;
    return `${ANSWER_H2}<div class="fault" role="alert">${icon("info-circle")}<div>${said}<p>${again}</p></div></div>`;
  }
  if (!results) {
    const redraw = () => {
      if (app.state.step !== RESULTS) return;
      // The keyboard on Try again, pressed while it was fetched, goes back to it when it fails.
      const onHeading = document.activeElement === document.querySelector("#panel h2");
      draw.panel(true);
      if (onHeading && ui.resultsFailed) document.querySelector<HTMLElement>("[data-retry-results]")?.focus();
    };
    void loadResults().then(redraw, () => {
      ui.resultsFailed = true;
      redraw();
    });
    // The verdict's box holds its room from this first frame: on a phone the drawing stands under it.
    return `<div class="answer-top">${ANSWER_H2}${verdictHead()}</div>${waiting("Opening the answer.")}`;
  }
  // An answer for inputs that have since moved is not shown under them, on any tab.
  // With no answer from the engine, no verdict stands: the figures from before stay beside
  // the drawing, dimmed, and the tabs wait for an answer.
  // While the answer is on its way the figures' shapes hold their places; the what-if bar
  // heads every tab once there is a result to pin or to set against A.
  const body = pending()
    ? `${heroSkeleton()}${waiting("Working out the results for the inputs as they now stand.", res.staleSince)}`
    : res.fault
      ? notReady()
      : `${whatIfBar()}${results.TAB_BODY[state.tab]()}`;
  const tab = ([t, name]: (typeof TABS)[number]) =>
    `<button type="button" role="tab" id="tab-${t}" aria-selected="${state.tab === t}" aria-controls="tab-body" ` +
    `tabindex="${state.tab === t ? 0 : -1}" data-tab="${t}">${name}</button>`;
  const tabs = `<div class="tabs" role="tablist" aria-label="The answer"${shownAt(2)}>${TABS.map(tab).join("")}</div>`;
  const fault = ui.reportFault ? `<p class="help said-wrong" role="alert">${escape(ui.reportFault)}</p>` : "";
  // The verdict and its one figure first; its reason and what changes it a press under it; the
  // tabs a press further. Then the journey's end: the bench and the Design Pack.
  // The tab's body holds its place while the answer is worked out again (held.ts): what is
  // set beside the design, under it, does not move up and back.
  const busy = pending() ? ' aria-busy="true"' : "";
  const c = focused();
  const final = verdictFinal(c);
  const head = verdictHead(final && !pending() ? results.heroFigure(c) : "");
  // What the verdict is on, while part of it is assumed, is said with its reason, not on every tab.
  const assumed = state.tab === "proposal" ? assumedRow() : "";
  const depth =
    `<div id="answer-depth" class="answer-depth" data-level-body="1"${shownAt(1)}>${assumed}${tabs}` +
    `<div id="tab-body" role="tabpanel" aria-labelledby="tab-${state.tab}" tabindex="0" data-holds${busy}>` +
    `${body}</div>` +
    `${levelPress(2, "answer-depth")}</div>`;
  const has = state.devices.length > 0;
  // The answer leads on to three places, in the order they are used: the control lab, the twin
  // (the bench day) and the Design Pack.
  const pack = has ? results.packPlace(final) : "";
  const bench = has ? results.benchPlace() : "";
  // The verdict's box apart from what follows it: on a phone the drawing comes between the two.
  // Under the verdict and its depth, the three places in order; the comparison comes after them.
  const places = has ? `<div class="answer-places">${controlEntry()}${bench}${pack}</div>` : "";
  return `<div class="answer-top">${ANSWER_H2}${head}</div><div class="answer-rest">${depth}
${places}${results.compareArea()}${resultsActions()}${fault}</div>`;
}

/** A step whose starting figures come from the part, while the engine that works them out is
 *  still starting: its boxes are not shown with figures that are about to change. */
function startingPanel(k: number): string {
  const step = STEPS[k];
  const said =
    `The ${step.name.toLowerCase()} figures start from your part, and the engine that works them out ` +
    "is still starting in this browser. They are shown as soon as it has started.";
  const row = '<div class="skeleton-field"><span></span><span></span></div>';
  return (
    `<h2 tabindex="-1">${escape(step.name)}</h2><p class="lead">${said}</p>` +
    `<div class="skeleton" aria-hidden="true">${row.repeat(6)}</div>${nextButton(k)}`
  );
}

/** The parts step: on the first visit's own way in, the ways to bring your part; else the parts. */
/** On a stage other than the drive's inverter (its chip, or a block of the line, pressed), that
 *  stage's parts; the inverter's step is as it was, under the chips. */
const partsStep = (): string =>
  yourPartShown() ? yourPartPanel() : chipNow().id === DRIVE_INVERTER ? stageChips() + devicesPanel() : stagePanel();

/** What it must do: its few figures, and the one press that keeps them and builds the design. */
const requirementsStep = (): string => requirementsPanel();

const PANELS = [
  applicationPanel,
  requirementsStep,
  designPanel,
  partsStep,
  motorPanel,
  supplyPanel,
  loadPanel,
  resultsPanel,
];

/** The same steps with a power unit as the application: what it must do, its design (its blocks,
 *  no motor), its parts, its duty's three sections under the one switch, and its answer. */
const UNIT_PANELS = [
  applicationPanel,
  requirementsStep,
  designPanel,
  unitPartsPanel,
  unitDutyPanel,
  unitDutyPanel,
  unitDutyPanel,
  unitResultsPanel,
];

/** The refusal is said above the form of any step that could hold the input at fault. */
const refusedHere = (): boolean =>
  !!res.blocked && app.state.step !== RESULTS && app.state.step >= MOTOR && app.state.reached >= SUPPLY;

/** No answer from the server or the engine: one notice, in its own neutral style. It says the
 *  figures are not worked out, never that the design cannot run; it keeps the last figures,
 *  dimmed and said to be from before; and it offers to try again. */
function faultBanner(): string {
  const kept = !!focused()?.result;
  const before = kept ? " The figures shown are from before, dimmed." : "";
  const retry = `<button type="button" class="ghost" data-retry>${icon("rotate-clockwise")}Try again</button>`;
  if (res.offline) {
    const said = `<p><b>Not worked out.</b> ${escape(res.fault!)} The page asks again by itself.${before}</p>`;
    return `<div class="fault" id="fault" role="alert">${icon("info-circle")}<div>${said}<p>${retry}</p></div></div>`;
  }
  const server = api.mode() === "server";
  const fix = server
    ? "Check that <code>motionsim serve</code> is still running."
    : "Trying again reloads the page to start it; your inputs are kept.";
  const said = `<p><b>Not worked out: the engine stopped.</b> ${escape(res.fault!)}${before}</p><p>${fix}</p>`;
  const again = server ? retry : retry.replace("data-retry", "data-retry-reload");
  return `<div class="fault" id="fault" role="alert">${icon("info-circle")}<div>${said}<p>${again}</p></div></div>`;
}

/** Said once to a screen reader, when it changes: the verdict, and a note that figures moved. */
export function announce(text: string): void {
  if (text === ui.announced) return;
  ui.announced = text;
  const region = document.querySelector("#announce");
  if (region) region.textContent = text;
}

/** On the results: each entry that was not used, with the figure in use in its place and
 *  the way back to its box. The verdict below is for the figure in use, not the one typed. */
function unusedBanner(): string {
  const list = unusedEntries();
  if (app.state.step !== RESULTS || !list.length) return "";
  const line = ({ path, step, note }: (typeof list)[number]) => {
    const name = note.label ?? path.split(".").pop()!.replace(/_/g, " ");
    const unit = note.unit ? ` ${note.unit}` : "";
    const used = note.inUse ? `${note.inUse}${unit} is in use` : "the box is left out";
    const go =
      `<button type="button" class="link" data-step="${step}" data-box="${escape(path)}">` +
      `Go to ${escape(name.toLowerCase())}</button>`;
    return `<li><b>${escape(name)}:</b> ${escape(note.raw)} was not used; ${escape(used)}. ${go}</li>`;
  };
  const said =
    `<p><b>${list.length === 1 ? "An entry was" : "Some entries were"} not used.</b> ` +
    `These results are for the figures in use.</p><ul class="plain small">${list.map(line).join("")}</ul>`;
  return `<div class="asking unused-entries" role="status">${icon("alert-triangle")}<div>${said}</div></div>`;
}

/** Another tab saved a newer setup: the choice between it and this one, with this tab not
 *  saving meanwhile. */
function otherTabBanner(): string {
  const said =
    "<p><b>This setup was changed in another tab.</b> This tab is not saving, so as not to write over it.</p>";
  const load = `${icon("rotate-clockwise")}Load the other tab's setup`;
  const buttons =
    `<p><button type="button" class="ghost" data-other-tab="load">${load}</button>` +
    `<button type="button" class="link" data-other-tab="keep">Keep this one</button></p>`;
  return `<div class="asking" role="alert">${icon("info-circle")}<div>${said}${buttons}</div></div>`;
}

function banner(): string {
  if (ui.otherTab) return otherTabBanner();
  // The unit has no drive worked out: only what the browser kept and a setup opened are said.
  if (unitOn()) return keptBanner() + setupBanner();
  if (res.fault) return faultBanner();
  const refused = refusedHere() ? refusal(res.blocked!) : "";
  // What the browser keeps is said beside the rest, never in its place: a refusal, a note on
  // a setup opened or a Try again would otherwise be hidden for the whole visit.
  return (
    keptBanner() +
    fetchBanner() +
    setupBanner() +
    unusedBanner() +
    refused +
    (app.state.step >= MOTOR ? followedNote() : "")
  );
}

/** What the browser did with what it keeps for the page: cleared it, or keeps none. */
function keptBanner(): string {
  const note = (said: string) => `<div class="asking" role="status">${icon("info-circle")}<div>${said}</div></div>`;
  if (ui.cleared)
    return note(
      "<p><b>What this browser kept from an earlier visit could not be shown, and was cleared.</b> " +
        "The page has started afresh.</p>",
    );
  if (ui.unsaved)
    return note("<p><b>This browser is not keeping what you enter.</b> The page works; a reload starts it afresh.</p>");
  return "";
}

/** The equations or the printed report whose code did not come, with Try again. */
function fetchBanner(): string {
  const f = ui.fetchFault;
  if (!f) return "";
  const again = `<button type="button" class="ghost" data-retry-fetch="${f.what}">${tryAgain}</button>`;
  const said = `<p>${escape(f.text)}</p><p>${again}</p>`;
  return `<div class="fault" role="alert">${icon("info-circle")}<div>${said}</div></div>`;
}

/** What opening a setup file came to, above whichever step is open, with a way to put it away. */
function setupBanner(): string {
  const note = ui.setupNote;
  if (!note) return "";
  const shut = `<button type="button" class="link" data-setup-note-shut>Hide this</button>`;
  const glyph = icon(note.bad ? "alert-triangle" : "circle-check");
  const said = `<p>${escape(note.text)} ${shut}</p>`;
  return `<div class="asking setup-note${note.bad ? " bad" : ""}">${glyph}<div>${said}</div></div>`;
}

/**
 * Draw the open step. `keepFocus`: the step is the one already on screen, so what has the
 * keyboard keeps it; otherwise the step is new, and its heading takes the keyboard.
 */
export function renderPanel(keepFocus = false): void {
  const { state } = app;
  const panel = $("#panel");
  const view = state.step === RESULTS ? `${state.step}/${state.tab}` : String(state.step);
  // Opened afresh, the results' code is fetched again where it did not come before.
  if (!keepFocus && state.step === RESULTS) ui.resultsFailed = false;
  const waitingForEngine = !!ui.starting && state.step >= MOTOR && state.step <= LOAD;
  const body = unitOn()
    ? UNIT_PANELS[state.step]()
    : waitingForEngine
      ? startingPanel(state.step)
      : PANELS[state.step]();
  // A way taken from a chart: what it moved stays where it was read when the answer redraws;
  // on the unit, the chart it was taken from with it.
  // The keyboard with it: on the heading of a step opened afresh, and never left on the page.
  const back = keepPlace(panel, ".stage-chart.has-moved, .path-moved", keepFocus);
  put(panel, `${dutySwitch()}<div id="banner">${banner()}</div>${body}${modifyTail()}`, view);
  hold(panel, view);
  back();
  refitPick();
  document.body.dataset.at = String(state.step);
  named(STEPS[state.step].name);
  // On a phone the first visit's question comes before the drawing, as the verdict does; asked
  // before an application, the drawing (nothing of it yet) waits.
  document.body.toggleAttribute("data-first", firstRunShown());
  document.body.toggleAttribute("data-asking", askingShown());
  const tab = panel.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
  if (!keepFocus) tab?.scrollIntoView({ block: "nearest", inline: "nearest" });
  renderPreview();
  renderDialogs();
  markStale();
  speak();
  showFollowed();
  landOnColumn();
  landOnUndo();
  if (state.step === RESULTS) resultsNow()?.watchBench();
}

/** The note that figures moved, with Keep and Put back, is brought into sight when it appears:
 *  on a phone it can be well above the box being looked at. */
let followedShown = false;
function showFollowed(): void {
  const el = document.querySelector<HTMLElement>("#followed");
  if (el && !followedShown) el.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
  followedShown = !!el;
}

/** What a screen reader is told: the verdict on the device on the drawing once it is that
 *  of the inputs as they stand, or that figures followed the device. Each is said once. */
function speak(): void {
  if (unitOn()) {
    const said = app.state.step === RESULTS ? unitSpoken() : "";
    if (said) announce(`Battery power unit: ${said}.`);
    return;
  }
  const f = ui.followed;
  if (f) {
    const n = f.changes.length;
    return announce(`${n} ${n === 1 ? "figure" : "figures"} you had not typed now start from ${f.device}.`);
  }
  // A verdict said for inputs that have since moved is taken back, silently, until the new
  // one. What a press said of itself (a part made the design, a column taken out) stays.
  if (pending()) {
    if (verdictSaid) announce("");
    verdictSaid = false;
    return;
  }
  const c = focused();
  const settled = app.state.step === RESULTS && c && !res.stale && !res.blocked && !res.fault && !res.waiting;
  if (!settled || !verdictFinal(c)) return;
  announce(`${c.name}: ${saidOf(c)}.`);
  verdictSaid = true;
}

/** Whether what the live region holds is a verdict. */
let verdictSaid = false;

/** The figures on screen are marked while a new answer for them is on its way: they are
 *  those of the inputs as they were. */
let wasPending = false;

export function markStale(): void {
  // The moment the inputs move, what was drawn for them goes: drawn again as waiting.
  const now = pending();
  if (now !== wasPending) {
    wasPending = now;
    renderStage();
    if (app.state.step === RESULTS) renderPanel(true);
    renderRail();
  }
  document.body.toggleAttribute("data-pending", now);
  // What the Limits tab asks for is worked out ahead while another tab is open: that is not
  // the open tab waiting, and dims nothing.
  const ahead = app.state.tab === "limits" ? [] : ["recommend", "capability", "labplan", "benchplan"];
  const stale = res.stale || [...res.loading].some((key) => !ahead.includes(key));
  // Said on the page itself too, for whatever watches it from outside to know it has settled.
  document.body.toggleAttribute("data-stale", stale);
  for (const id of ["readouts", "compare-table", "verdict-strip", "tab-body", "pwm", "switcher"]) {
    const el = document.getElementById(id);
    if (!el) continue;
    el.setAttribute("aria-busy", String(stale));
    // Figures kept from before the engine stopped answering are dimmed as well.
    el.classList.toggle("is-stale", stale || !!res.fault);
  }
}

/** The engine has answered, or failed to: everything that shows an answer is drawn again. */
export function refreshOutputs(): void {
  renderStage();
  renderRail();
  renderPanel(true);
}

/** The note under the motor's figures, alone: the rest of the step is left as it is. */
function renderFit(): void {
  const box = document.querySelector<HTMLElement>("#motor-fit");
  if (box) put(box, fitBlock(), "fit");
}

/** The engine starting in this browser, said in the top bar from the first moment: which of
 *  its three stages it is at and how long it has taken so far, until it can answer. */
export function renderEngineStatus(): void {
  const el = document.querySelector<HTMLElement>("#engine-status");
  if (!el) return;
  if (!ui.starting) {
    // Started: the bar is left to the page, and the start is said once to a screen reader.
    if (!el.hidden) {
      el.hidden = true;
      // An engine that could not start is not said to have started: its fault is.
      say(res.fault ?? "The engine has started.");
    }
    return;
  }
  el.hidden = false;
  el.dataset.state = "starting";
  const doing = `${ui.starting.charAt(0).toLowerCase()}${ui.starting.slice(1)}`;
  const what = `Starting the engine, ${ui.startStage} of 3: ${doing}`;
  // Only the words are spoken: the seconds move on beside them, unspoken.
  const short = `<span class="short" aria-hidden="true">Engine ${ui.startStage}/3</span>`;
  const time = `<span class="quiet" aria-hidden="true">${since(ui.startAt)}</span>`;
  put(el, `${spinner}<span class="what">${escape(what)}</span>${short} ${time}`);
  tick();
}

/** The bar across the top and the dialog of equations, there from the first moment. Two things
 *  are done from it often and stay in sight: saving the setup and opening one. Everything else
 *  (the equations, what kind of tool this is, the settings and Reset) is in one menu, "⋯". */
export function topBar(): string {
  const about =
    "Results are estimates from what you bring (a datasheet, a device file or your own measurements), stated " +
    "assumptions and simplified models. They can be wrong. Check them against the manufacturer's data and " +
    "measure on real hardware before you rely on them.";
  const lead =
    "The figures on this page are worked out from these equations and the values read from your device. " +
    "No parameter is fitted.";
  const open = (cls: string, words: string) =>
    `<label class="${cls}" title="Open a setup file saved from this page">${icon("folder-open")}${words}` +
    `<input type="file" class="sr" data-setup-file accept=".json,application/json"/></label>`;
  // The setup file is kept and opened from the bar, on every step.
  const files =
    `<div class="top-files">` +
    `<button type="button" class="top-button" data-save-setup aria-label="Save setup" ` +
    `title="Save everything entered as a file (Ctrl+S)">${icon("device-floppy")}<span>Save</span></button>` +
    open("top-button", '<span class="top-label">Open</span>') +
    `</div>`;
  // The menu: on a phone it holds the setup file too, with its words.
  const menu =
    `<div id="top-more" class="top-menu" popover="auto">` +
    `<button type="button" class="on-phone" data-save-setup>${icon("device-floppy")}Save setup</button>` +
    open("on-phone", "Open setup") +
    `<button type="button" data-equations>${icon("math-function")}The equations</button>` +
    `<button type="button" class="about-button" popovertarget="about">${icon("info-circle")}Exploratory tool</button>` +
    SETTINGS_ITEM +
    `<button type="button" class="danger" data-start-over>${icon("rotate-clockwise")}` +
    `Reset: clear everything entered</button>` +
    `</div>`;
  // Reset's question, in the page's own words and colours, under the bar's ⋯.
  const resetAsk =
    `<div id="reset-confirm" class="reset-confirm" popover="auto" role="alertdialog" ` +
    `aria-labelledby="reset-ask"><p id="reset-ask">Clear the parts, motor, load and every figure?</p>` +
    `<p class="dialog-actions"><button type="button" class="ghost" data-reset-keep>Keep</button>` +
    `<button type="button" class="danger" data-reset-sure>Clear everything</button></p></div>`;
  return (
    `<header class="top"><h1 class="brand">MotionSim<span class="sr" data-step-name></span></h1>` +
    `<span class="top-note">Datasheets as models for motor drives</span>` +
    `<p id="engine-status" class="engine-status" role="status" aria-live="polite" hidden></p>${CHAT_BUTTON}${files}` +
    `<button type="button" class="top-button more-button" popovertarget="top-more" ` +
    `aria-label="More: the equations, settings and reset" title="More">${icon("dots")}</button>` +
    `${menu}<div id="about" class="about" popover="auto"><p>${about}</p></div>${resetAsk}</header>\n` +
    `<dialog id="equations" aria-labelledby="equations-title"><div class="dialog-head">` +
    `<h2 id="equations-title">How the results are worked out</h2>` +
    `<button type="button" class="close" data-close-equations aria-label="Close the equations">${icon("x")}</button>` +
    `</div><p class="lead">${lead}</p><div id="equations-body"></div></dialog>\n`
  );
}

/** The steps, the drawing and the form. They are put on the page only once they can be drawn
 *  in full: an empty frame filled a moment later pushes everything below it down. */
export function frame(): string {
  const stage =
    `<main id="stage"><p id="verdict-strip" class="verdict-strip" aria-hidden="true"></p>` +
    `<div class="plate-box"><div id="plate" class="plate" tabindex="0" role="group" aria-label="Power stage drawing">` +
    `</div><div id="model" class="model" hidden></div></div>` +
    `<p class="swipe-hint">${icon("arrow-right")}Slide the drawing sideways to see all of it.</p>` +
    `<div id="switcher" class="switcher"></div><dl id="readouts" class="readouts"></dl>` +
    `<section id="pwm" class="pwm-view" aria-label="Switching periods" data-holds></section></main>`;
  // One place speaks to a screen reader, and only when what it says changes: regions that
  // are redrawn as the user types would be read out again at every key.
  const spoken = `<p id="announce" class="sr-only" role="status" aria-live="polite"></p>`;
  const panel = `<section id="panel" aria-label="Current step"></section>`;
  // The settings are a server's to keep: the hosted page, whose engine is in the browser, has none.
  const settings = api.mode() === "server" ? SETTINGS_DIALOG + CHAT_PANEL : "";
  return `<nav id="rail" aria-label="Steps"></nav>\n${stage}\n${panel}${spoken}\n${DIALOGS}${settings}`;
}

/** Let the engine side ask for redraws. */
export function connect(): void {
  draw.panel = renderPanel;
  drawProposal.block = redrawProposal;
  draw.stage = renderStage;
  draw.rail = renderRail;
  draw.preview = renderPreview;
  draw.outputs = refreshOutputs;
  draw.fit = renderFit;
  draw.stale = markStale;
  draw.busy = (on) => {
    if (on) document.body.dataset.busy = "1";
    else delete document.body.dataset.busy;
    markStale();
  };
}
