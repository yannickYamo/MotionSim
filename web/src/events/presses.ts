// Presses are a table: the data attribute on what was pressed names its handler.

import { goTo } from "../actions";
import { setFrontKhz, setFrontWay, setInverterKhz, setLinkKind, setLinkPart } from "../actions/path";
import { SUPPLY_PRESSES, toggleLink, undoMoved } from "../actions/path";
import { dutyPress, toggleRecommend, toPathPart } from "./walking";
import { doorPress } from "../views/doors";
import { blockGo, blockPress, walkIn } from "../views/design";
import { ACT_PRESSES } from "../actions/blockacts";
import { BOARD_PRESSES } from "../actions/boardfirst";
import { resizeSized, useSized } from "../actions/cooling";
import { freeLink, holdLink, leaveTheMains, recommendedStage, suitSupply } from "../actions/frontend";
import { toFigure } from "../actions/figures";
import { addTyped, openReview } from "../actions/parts";
import { openEquations, printReport, retryFetch, saveDesign, saveMarkdown } from "../actions/reports";
import { clearEverything, keepEverything, saveSetup, settleOtherTab, startOver } from "../actions/setup";
import { compute, schedule } from "../engine";
import { deep } from "../engine/deep";
import { fitFor } from "../engine/fit";
import { applyPreset, loadFor, presetsFor } from "../engine/loads";
import { applicationNow, proposalFor, startingLoad } from "../engine/proposed";
import { suggestFor } from "../engine/suggest";
import { useBoardFigures } from "../board/reading";
import { dropLayout, openEvent, toEventBox, useEstimate, resetEdge } from "../eventask";
import { loadBack, putBack } from "../follow";
import { openChat, wireChat } from "../chat/chat";
import { forgetKey, openSettings, saveKey } from "../settings/actions";
import { shown } from "../shown";
import { save } from "../state";
import type { State, Tab } from "../state";
import { DESIGN, DEVICE, REQUIREMENTS, RESULTS, SUPPLY, ZOOMS } from "../steps";
import { openLimitFull, openMotionFull, openPwmFull } from "../actions/fullscreen";
import { app, draw, invalidate, picked, redrawAll, res, shownMadeUp, ui } from "../store";
import { at, say } from "../views/html";
import { toColumn } from "../views/oncolumn";
import { copyStart, fromRail } from "../control/entry";
import { firstRunShown } from "../views/firstrun";
import { choosePick, pickedId, taking, togglePick } from "./picker";
import { openFinding, openLabPlan, openLevel, toPlace, toggleMoreRows, useThisLoad } from "./verdictpresses";
import { addFromMenu, editColumn, removeColumn, saveVariant, settleSwitch, shutDialog, undoColumn } from "./columns";
import { cancelLargest, findLargest } from "./largest";
import { shutMenu } from "./menus";
import { bringExample, FIRST_PRESSES } from "./first";
import { forgetDevice, undoForget } from "./undo";
import { pin, pinNow, unpin } from "../pin";
import {
  retryUnit,
  setUnitTake,
  takeBank,
  toUnitBox,
  undoUnitKhz,
  unitExport,
  unitTime,
  useUnit,
} from "../unit/presses";
import { unitOn } from "../unit/journey";
import { takeBenchScript, useBenchFix } from "../bench/presses";
import { designPack } from "../actions/designpack";
import { retryStageParts, toPartsStage, tryOwnPart, useInverterPart, usePart } from "./stagepresses";

type Press = (el: HTMLElement) => void;

/** Save the drawing a button stands on as a PNG image, and say that it was, or why not. The
 *  button waits while the image is made. */
async function savePngOf(el: HTMLElement): Promise<void> {
  const host = el.closest("[data-png-host], .ev-edge, #plate");
  const svg = host?.querySelector<SVGSVGElement>("svg.chart, svg.schematic");
  if (!svg || el.getAttribute("aria-busy")) return;
  el.setAttribute("aria-busy", "true");
  try {
    const { savePng } = await import("../charts/png");
    // The page may draw its charts again while the image is made: the drawing is the one that
    // stands by this button then, or by the button of the same name drawn in its place.
    const named = el.dataset.savePng ?? "";
    const drawn = () => {
      const all = [...document.querySelectorAll<HTMLElement>("[data-save-png]")];
      const at = el.isConnected ? el : all.find((b) => b.dataset.savePng === named);
      return at?.closest("[data-png-host], .ev-edge, #plate")?.querySelector<SVGSVGElement>("svg.chart, svg.schematic");
    };
    say(`Saved as ${await savePng(drawn, named || "Chart", el.dataset.under ?? "")}.`);
  } catch (err) {
    say(`The image could not be made: ${String((err as Error)?.message ?? err)}.`);
  } finally {
    el.removeAttribute("aria-busy");
  }
}

function zoom(el: HTMLElement): void {
  const { state } = app;
  const now = ZOOMS.indexOf(state.pwmPeriods);
  const next = (now < 0 ? 2 : now) + (el.dataset.zoom === "in" ? -1 : 1);
  state.pwmPeriods = ZOOMS[Math.min(Math.max(next, 0), ZOOMS.length - 1)];
  save(state);
  draw.stage();
  at(`[data-zoom="${el.dataset.zoom}"]:not(:disabled), [data-zoom]:not(:disabled)`)?.focus();
}

function dropMission(): void {
  const { state } = app;
  state.mission = null;
  state.loadTouched = state.loadTouchedBefore;
  ui.missionFault = null;
  invalidate("motion");
  save(state);
  draw.panel(true);
  schedule();
}

/** Size the load to the motor again. A load of a kind this motor is not offered gives way
 *  to the usual one for it. */
function resizeLoad(): void {
  const { state } = app;
  const again = loadFor(res.presets?.list ?? [], state.loadKind);
  if (!again) return;
  state.loadTouched = false;
  applyPreset(startingLoad(again));
  res.cycles.clear();
  draw.panel(true);
  draw.preview();
  schedule();
}

/** The application's usual load in place of the one proposed for the part: the user's choice,
 *  kept as the design moves, until they ask for the proposal again. */
function useUsualLoad(): void {
  const { state } = app;
  const usual = loadFor(res.presets?.list ?? [], applicationNow());
  if (!usual) return;
  state.loadUsual = true;
  state.loadTouched = false;
  applyPreset(usual);
  res.cycles.clear();
  say("The usual load is in.");
  draw.panel(true);
  draw.preview();
  at<HTMLElement>("[data-proposed-load]")?.focus();
  schedule();
}

/** The load proposed for the part in place of what stands in step 4: the usual load or the
 *  user's own figures. */
function useProposedLoad(): void {
  const { state } = app;
  const p = proposalFor(applicationNow());
  if (!p) return;
  state.loadUsual = false;
  state.loadTouched = false;
  applyPreset(p.preset);
  res.cycles.clear();
  say("The load proposed for this part is in.");
  draw.panel(true);
  draw.preview();
  at<HTMLElement>("[data-usual-load]")?.focus();
  schedule();
}

/** The motor an application usually has, put in where the user has not typed their own: its
 *  kind, each of its figures not typed, and the design point where that was not typed. */
function useUsualMotor(el: HTMLElement): void {
  const { state } = app;
  const p = res.presets?.list.find((x) => x.id === el.dataset.usualMotor);
  if (!p?.motor) return;
  const m = p.motor;
  const own = state.motorOwn[m.kind] ?? [];
  const values = { ...(state.motors[m.kind] ?? {}) };
  for (const [k, v] of Object.entries(m.values)) if (k !== "type" && !own.includes(k)) values[k] = v;
  state.motors = { ...state.motors, [m.kind]: values };
  state.kind = m.kind;
  state.kindPicked = true;
  const typed = state.pointOf[m.kind] ?? {};
  if (typed.rpm === undefined) state.conditions.rpm = m.point.rpm;
  if (typed.torque === undefined) state.conditions.torque = m.point.torque;
  state.loadPicked = p.id;
  state.loadTouched = false;
  res.fit = null;
  invalidate("motion");
  save(state);
  say("The motor this application usually has is in, where you had not typed your own.");
  draw.stage();
  draw.panel(true);
  void presetsFor();
  fitFor(true);
  schedule();
}

function setMapSide(el: HTMLElement): void {
  const { state } = app;
  state.mapAt = el.dataset.mapAt as "motor" | "load";
  save(state);
  draw.panel(true);
  at(`[data-map-at="${state.mapAt}"]`)?.focus();
}

// A part chosen in the list with none on the page yet is brought at once: the way on opens.
taking.chose = (made) => {
  if (made && !app.state.devices.length && !firstRunShown()) bringExample(made);
};

/** Bring the made-up part shown in the list's box: exactly that one, once. */
function addPicked(): void {
  const made = pickedId();
  if (!made || app.state.added.includes(made)) return;
  picked.id = "";
  bringExample(made);
}

/** Bring the made-up part, to try the tool with. */
function addExample(el: HTMLElement): void {
  bringExample(el.dataset.example || "example");
}

/** Pin the result on the drawing as A: every key figure then says how far it moved from it. */
function pinA(): void {
  if (!pinNow()) return;
  draw.panel(true);
  draw.stage();
  // Said after the redraw, which would write over it. The keyboard goes to Unpin where it is in
  // sight, else back to the menu's press, which Compare was chosen from.
  say(`${pin.a!.name} pinned as A. Change one input to see each figure against it.`);
  const unpin = [...document.querySelectorAll<HTMLElement>("[data-unpin]")].find((e) => e.getClientRects().length);
  (unpin ?? at<HTMLElement>("#export-button"))?.focus();
}

function unpinA(): void {
  unpin();
  say("A unpinned.");
  draw.panel(true);
  draw.stage();
  // Compare is in Export's menu: the keyboard goes to the menu's press.
  at<HTMLElement>("#export-button")?.focus();
}

/** The map under the losses, shown or put away: solved once it is shown. */
function showMap(el: HTMLElement): void {
  shown.map = el.dataset.showMap === "show";
  draw.panel(true);
  at<HTMLElement>("[data-show-map]")?.focus();
  void deep();
}

function openTab(el: HTMLElement): void {
  const { state } = app;
  state.tab = el.dataset.tab as Tab;
  save(state);
  draw.panel(true);
  at(`#tab-${state.tab}`)?.focus();
  void deep();
}

/** Put another device on the drawing: it stays the user's choice from then on. */
function setFocus(el: HTMLElement): void {
  const { state } = app;
  state.focusPicked = true;
  if (state.focus === el.dataset.focus) return;
  state.focus = el.dataset.focus!;
  res.cycle = res.grid = res.advised = null;
  res.capable = res.lab = null;
  res.biggest = null;
  if (state.compare !== "devices") invalidate("compared");
  save(state);
  draw.stage();
  if (!el.matches("summary")) draw.panel(true);
  void deep();
}

function setMetric(el: HTMLElement): void {
  app.state.metric = el.dataset.metric as State["metric"];
  save(app.state);
  draw.panel(true);
}

/** The stretches of the motion changed in number: the load is the user's own from then on. */
function stretchesChanged(): void {
  app.state.loadTouched = true;
  app.state.phases = null; // the stretches as they now stand, no longer a duty's phases
  save(app.state);
  draw.panel(true);
  draw.preview();
  schedule();
}

function addStretch(): void {
  const { segments } = app.state;
  const last = segments[segments.length - 1];
  segments.push({ duration: 1, speed_start: last?.speed_end ?? 0, speed_end: last?.speed_end ?? 0 });
  stretchesChanged();
}

function removeStretch(el: HTMLElement): void {
  app.state.segments.splice(Number(el.dataset.remove), 1);
  stretchesChanged();
}

/** The note that figures followed the device under test: put away, or the figures put back
 *  where they were, which makes them the user's own. */
function settleFollowed(el: HTMLElement): void {
  const { state, setup } = app;
  if (el.dataset.followed === "back") {
    for (const change of [...(ui.followed?.changes ?? [])].reverse()) putBack(state, setup, change);
    if (loadBack(state, ui.followed?.load)) invalidate("motion");
    res.fit = null;
    fitFor(true);
  }
  ui.followed = null;
  draw.panel(true);
  draw.stage();
  at("#panel h2")?.focus({ preventScroll: true });
  schedule();
}

/** Start the design from another part: the figures the user has not typed move to where
 *  that part starts them, and the note at the fields says what moved and how to put it back. */
function startFromPart(el: HTMLElement): void {
  const { state } = app;
  const id = el.dataset.lead!;
  if (!state.devices.includes(id)) return;
  state.lead = id;
  res.suggestion = null;
  save(state);
  const name = app.setup.devices.find((d) => d.id === id)?.name ?? "That part";
  void suggestFor().then(redrawAll);
  schedule();
  // The keyboard goes to the new design's column, once the table is drawn again with it; on
  // the first step, to the part in the list.
  draw.panel(true);
  if (state.step === RESULTS) toColumn(id);
  else at(`#panel [data-device="${CSS.escape(id)}"]`)?.focus();
  say(`${name} is now the design: its results are worked out again.`);
}

/** A press that moves to a step may first open a fold on it, or take the keyboard to a box. */
function toStep(el: HTMLElement): void {
  const to = Number(el.dataset.step);
  // On from step 1 with no part on the page: the made-up part the list shows comes with it.
  if (app.state.step === DEVICE && to > DEVICE && !app.state.devices.length && !unitOn()) {
    const made = shownMadeUp();
    if (made) bringExample(made);
  }
  // Kept, what it must do leads into the design at its first block: the walk, block by block.
  if (app.state.step === REQUIREMENTS && to === DESIGN) walkIn();
  goTo(to);
  const box = el.dataset.box;
  if (box) {
    const input = at<HTMLInputElement>(`[data-bind="${CSS.escape(box)}"]`);
    input?.scrollIntoView({ block: "center" });
    input?.focus();
  }
}

/** To the edge limit on step 3, from the event's line that says the limit set a resistor:
 *  the keyboard on the limit in use. */
function toEdgeLimit(): void {
  ui.folds.set("gate", true); // the limit is in the gate drive's fold
  goTo(SUPPLY);
  const fold = at<HTMLDetailsElement>('details[data-fold="gate"]');
  if (fold) fold.open = true;
  const input = at<HTMLInputElement>("[data-edge-limit]:checked");
  input?.closest("fieldset")?.scrollIntoView({ block: "center" });
  input?.focus();
}

/** Fetch the results' code again: the step says it is opening them, with the keyboard on its
 *  heading until they come, or on Try again where they do not. */
function retryResults(): void {
  ui.resultsFailed = false;
  draw.panel(true);
  at("#panel h2")?.focus({ preventScroll: true });
}

/** Each press by the data attribute that names it, in the order they are tried: the first
 *  that the pressed element carries is the one that answers. */
const PRESSES: [string, Press][] = [
  ["zoom", zoom],
  ["savePng", (el) => void savePngOf(el)],
  ["eventShow", (el) => openEvent((el.dataset.eventShow as "on" | "off") || null)],
  ["eventBox", (el) => toEventBox(el.dataset.eventBox!)],
  ["edgeLimitGo", toEdgeLimit],
  ["eventUse", (el) => useEstimate(el.dataset.eventUse!)],
  ["eventLayoutDrop", dropLayout],
  ["boardUse", useBoardFigures],
  ["eventReset", (el) => resetEdge(el.dataset.eventReset as "on" | "off")],
  ["followed", settleFollowed],
  ["lead", startFromPart],
  ["equations", openEquations],
  ["settings", (el) => void openSettings(el)],
  ["chatOpen", (el) => (wireChat(), openChat(el))],
  ["settingsSave", () => void saveKey()],
  ["settingsForget", () => void forgetKey()],
  ["saveSetup", saveSetup],
  ["undoForget", undoForget],
  ["cancelLargest", cancelLargest],
  ["retryReload", () => location.reload()],
  ["retryResults", retryResults],
  ["retryFetch", (el) => retryFetch(el.dataset.retryFetch!)],
  [
    "retry",
    () => {
      say("Asking again.");
      void compute();
    },
  ],
  [
    "setupNoteShut",
    () => {
      ui.setupNote = null;
      draw.panel(true);
    },
  ],
  ["saveDesign", saveDesign],
  ["otherTab", settleOtherTab],
  ["largest", findLargest],
  ["forgetDevice", forgetDevice],
  ["startOver", startOver],
  ["resetKeep", keepEverything],
  ["moreRows", toggleMoreRows],
  ["resetSure", clearEverything],
  ["dropMission", dropMission],
  ["report", () => void printReport()],
  ["reportMd", () => void saveMarkdown()],
  ["resizeLoad", resizeLoad],
  ["usualLoad", useUsualLoad],
  ["useLoad", useThisLoad],
  ["openFinding", (el) => openFinding(el.dataset.openFinding!)],
  ["answerLevel", openLevel],
  ["toPlace", toPlace],
  ["proposedLoad", useProposedLoad],
  ["usualMotor", useUsualMotor],
  ["motionFull", (el) => void openMotionFull(el)],
  ["pwmFull", () => void openPwmFull()],
  ["limitFull", (el) => void openLimitFull(el)],
  ["mapAt", setMapSide],
  ["adding", addFromMenu],
  ["colEdit", editColumn],
  ["colRemove", removeColumn],
  ["undoColumn", undoColumn],
  ["switchYes", settleSwitch],
  ["switchNo", settleSwitch],
  ["variantSave", saveVariant],
  ["dialogClose", shutDialog],
  ["showMap", showMap],
  ["review", (el) => void openReview(el.dataset.review!)],
  ["addTyped", () => void addTyped()],
  ["toFigure", (el) => toFigure(el.dataset.toFigure!, el.dataset.figureOf ?? "")],
  ["useSized", useSized],
  ["holdLink", holdLink],
  ["freeLink", freeLink],
  ["recommendedStage", recommendedStage],
  ["leaveMains", leaveTheMains],
  ["suitSupply", suitSupply],
  ["resizeSized", () => void resizeSized()],
  ["pinA", pinA],
  ["recommend", toggleRecommend],
  ["changeApplication", startOver],
  ...FIRST_PRESSES, // the first screen: its ways in, an application, a part, a description
  ["unitUse", () => void useUnit()],
  ["unitGo", toUnitBox],
  ["partsStage", toPartsStage],
  ["usePart", usePart],
  ["inverterPart", useInverterPart],
  ["stageOwn", tryOwnPart],
  ["stageRetry", retryStageParts],
  ["unitRetry", retryUnit],
  ["unitTime", unitTime],
  ["unitTake", setUnitTake],
  ["unitBank", takeBank],
  ["unitKhzUndo", undoUnitKhz],
  ["unitExport", (el) => void unitExport(el)],
  ["designPack", designPack],
  ["labPlan", openLabPlan],
  ["benchUse", useBenchFix],
  ["benchScript", (el) => void takeBenchScript(el)],
  ["unpin", unpinA],
  ["example", addExample],
  ["exampleGo", addPicked],
  ["exampleOpen", togglePick],
  ["exampleChoose", choosePick],
  ["controlRail", fromRail],
  ["labCopy", () => void copyStart()],
  ["duty", dutyPress],
  ["toPathPart", toPathPart],
  ["blockDoor", blockPress],
  ["blockGo", blockGo],
  ...ACT_PRESSES, // a block's three actions, Modify's header and Back to ours
  ...BOARD_PRESSES, // Start from your board, and a board brought to a block's Import
  ["door", doorPress],
  ["pathLink", toggleLink],
  ["movedUndo", undoMoved],
  ["frontWay", setFrontWay],
  ["frontKhz", setFrontKhz],
  ["invKhz", setInverterKhz],
  ["linkPart", setLinkPart],
  ...SUPPLY_PRESSES, // a rail of the control supplies, its way, and the Supply block's door
  ["linkKind", setLinkKind],
  ["step", toStep],
  ["tab", openTab],
  ["focus", setFocus],
  ["metric", setMetric],
  ["add", addStretch],
  ["remove", removeStretch],
];

const kebab = (key: string) => key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

const PRESSABLE = PRESSES.map(([key]) => `[data-${kebab(key)}]`).join(",");

export function onClick(e: Event): void {
  const el = (e.target as HTMLElement).closest<HTMLElement>(PRESSABLE);
  if (!el) return;
  const press = PRESSES.find(([key]) => el.dataset[key] !== undefined);
  if (!press) return;
  if (press[0] === "step" && el.dataset.openFold) ui.folds.set(el.dataset.openFold, true);
  // A choice made from a menu closes the menu.
  shutMenu(el.closest<HTMLElement>("[popover]"));
  press[1](el);
}
