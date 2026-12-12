// What the user does, and what the page does about it, wired to the page: what is typed,
// chosen, pressed, kept open, dropped, and the keys.

import { benchFigure } from "./bench/presses";
import { wireReadouts } from "./charts/readout";
import { wireTradeFlags } from "./views/tradeflag";
import { reportForPrint } from "./actions/reports";
import { goTo } from "./actions";
import { addPart } from "./actions/parts";
import { followOtherTabs } from "./actions/setup";
import { onChange } from "./events/choosing";
import { dialogShut, menuToggled } from "./events/columns";
import { onKeydown, saveKey } from "./events/keys";
import { closeEquations, menusWithoutPopover } from "./events/menus";
import { onClick } from "./events/presses";
import { onInput, redrawNow } from "./events/typing";
import { app, draw, ui } from "./store";
import { previewTile } from "./events/first";
import { WALK } from "./steps";
import { applyPaste, heldUntilTyped, onPaste, onPasteBox } from "./events/pasting";
import { $ } from "./views/html";
import { drawnOpen } from "./views/morph";
import { doorChanged, doorTaken } from "./views/doors";
import { requirementChanged, undoRequirement } from "./engine/requirements";
import { blockFocus, chipHover } from "./views/design";

/** The period drawing and the folds stay as the user left them, open or folded, through redraws. */
function onToggle(e: Event): void {
  const el = e.target as HTMLDetailsElement;
  if (el.classList?.contains("pwm-fold")) ui.pwmOpen = el.open;
  if (el.classList?.contains("typed")) ui.typedOpen = el.open;
  // A fold the user opened or shut (by a press, or the browser for them, as when it finds
  // text inside one) is remembered. One that a redraw opened or shut is as it was drawn.
  const id = el.dataset?.fold;
  if (!id || drawnOpen.get(el) === el.open) return;
  drawnOpen.set(el, el.open);
  ui.folds.set(id, el.open);
  // A stage's parts on the answer are asked for when their fold is opened.
  if (el.open && id.startsWith("stage-parts-")) draw.panel(true);
}

function onDrag(e: Event): void {
  const zone = (e.target as HTMLElement).closest("#drop");
  if (!zone) return;
  e.preventDefault();
  zone.classList.toggle("is-over", e.type === "dragover");
  const file = e.type === "drop" ? (e as DragEvent).dataTransfer?.files[0] : null;
  if (file) void addPart(file);
}

export function wire(): void {
  followOtherTabs();
  wireReadouts();
  wireTradeFlags();
  menusWithoutPopover();
  const page = $("#app");
  page.addEventListener("input", onInput);
  page.addEventListener("change", onChange);
  window.addEventListener("popstate", (e) => {
    // An entry made before the walk had its mark numbers its steps another way: it is passed over.
    const entry = e.state as { walk?: number; step?: number } | null;
    // Back with the lab open shuts it, and nothing else moves.
    const lab = document.querySelector<HTMLDialogElement>("dialog.control-lab[open]");
    if (lab) {
      e.stopImmediatePropagation();
      return lab.close();
    }
    if (entry?.walk !== WALK) return;
    const step = entry.step;
    if (typeof step === "number" && step <= app.state.reached) goTo(step, true);
  });
  document.addEventListener("click", closeEquations);
  page.addEventListener("toggle", onToggle, true);
  page.addEventListener("toggle", menuToggled, true);
  page.addEventListener("close", dialogShut, true);
  page.addEventListener("click", onClick);
  page.addEventListener("click", (e) => {
    // The last requirement changed, taken back.
    if ((e.target as HTMLElement).closest?.("[data-req-undo]")) void undoRequirement();
  });
  page.addEventListener("keydown", onKeydown);
  page.addEventListener("focusout", (e) => {
    if ((e.target as HTMLElement).matches?.("input[data-bind]")) redrawNow();
  });
  document.addEventListener("keydown", saveKey);
  window.addEventListener("beforeprint", reportForPrint);
  page.addEventListener("dragover", onDrag);
  page.addEventListener("drop", onDrag);
  page.addEventListener("paste", onPaste);
  page.addEventListener("input", (e) => {
    const el = e.target as HTMLElement;
    if (el.matches?.("textarea[data-paste]")) onPasteBox(el as HTMLTextAreaElement);
    // The part's first figure typed: its Add press rides the phone's foot from here on.
    if (el.closest?.(".quick-path")) heldUntilTyped(el.closest(".quick-path")!);
    // Describe it's words, kept as typed across redraws.
    if (el.matches?.("textarea[data-describe]")) ui.draftWords = (el as HTMLTextAreaElement).value;
  });
  // The first screen's tile under the pointer or the keyboard: its product drawn beside the tiles.
  page.addEventListener("pointerover", previewTile);
  page.addEventListener("pointermove", previewTile);
  page.addEventListener("pointerdown", previewTile);
  page.addEventListener("focusin", previewTile);
  // An entry at a part's set-up on the power path: what it moved is said once it has.
  page.addEventListener("focusin", doorTaken);
  // The keyboard on a design block lights it on the drawing.
  page.addEventListener("focusin", blockFocus);
  page.addEventListener("pointerover", chipHover);
  page.addEventListener("pointerdown", doorTaken);
  page.addEventListener("change", doorChanged);
  page.addEventListener("change", (e) => {
    const el = e.target as HTMLElement;
    // A figure of the bench, set in place: the bench day is run again on it.
    if (el.dataset?.benchFigure !== undefined) return benchFigure(el as HTMLInputElement);
    // A requirement of the product: the design worked out again on it, and what moved said.
    if (el.dataset?.req !== undefined) return void requirementChanged(el as HTMLInputElement);
    if (!el.matches?.("textarea[data-paste]")) return;
    const n = applyPaste((el as HTMLTextAreaElement).value);
    if (n) draw.panel(true);
  });
}
