// The bench's presses: a fix taken in one press, a figure set in place, the script saved.

import { api } from "../api";
import { download } from "../actions/reports";
import { deep } from "../engine/deep";
import { request, motionRequest } from "../state";
import { app, draw, focused } from "../store";
import { equipment, setBench } from "./set";

/** A failure's fix: "item.figure=value" set, and the bench day run again on it. */
export function useBenchFix(el: HTMLElement): void {
  const [key, value] = (el.dataset.benchUse ?? "").split("=");
  const x = Number(value);
  if (!key || !Number.isFinite(x)) return;
  setBench(key, x);
  draw.panel(true);
  // The fix's press goes once it is taken: the keyboard is put on the figure it set.
  document.querySelector<HTMLElement>(`[data-bench-figure="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
  void deep();
}

/** A figure typed in place, in the unit it is shown in. A figure that is not one keeps the last. */
export function benchFigure(el: HTMLInputElement): void {
  const x = Number(el.value) * Number(el.dataset.factor ?? 1);
  if (!el.dataset.benchFigure || !Number.isFinite(x) || x <= 0) return;
  setBench(el.dataset.benchFigure, x);
  draw.panel(true);
  void deep();
}

/** The run as one script over SCPI, saved. */
export async function takeBenchScript(el: HTMLElement): Promise<void> {
  const c = focused();
  if (!c) return;
  const body = {
    ...request(app.state),
    device: c.id,
    load: motionRequest(app.state).load,
    equipment: equipment(),
  };
  el.setAttribute("aria-busy", "true");
  try {
    const made = await api.benchScript(body);
    download(new Blob([made.text], { type: "text/x-python" }), made.name);
  } finally {
    el.removeAttribute("aria-busy");
  }
}
