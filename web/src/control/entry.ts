// The way into the control lab from the results: one sentence, the scheme chosen for this
// design and why, and one press. This is all of the lab the page itself carries; the lab's
// own code is fetched when it is first opened.

import { goTo } from "../actions";
import { askPresets } from "./presetsask";
import { carry } from "./carry";
import "./entry.css";
import { api, Refused } from "../api";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { motionRequest, request } from "../state";
import { DEVICE, RESULTS } from "../steps";
import { app, conditionsGiven, draw, focused, pending, res, underTest } from "../store";
import { fetchedOnce } from "../views/resultsload";
import type { Presets } from "./types";

type Lab = typeof import("./lab");

const lab = fetchedOnce<Lab>(() => import("./lab"));

/** The design as the lab simulates it: what every other request of the page sends, with the
 *  device on the drawing, the load of step 4 and its motion, and the application it was picked as. */
export function designOfPage(): { key: string; body: Record<string, unknown> } {
  const { state } = app;
  const body: Record<string, unknown> = {
    ...request(state),
    device: focused()?.id ?? underTest() ?? "",
    load: motionRequest(state).load,
    // The motion of step 4, for the lab's window of it and the observer's floor beside it.
    profile: motionRequest(state).profile,
    ...(motionRequest(state).mission ? { mission: motionRequest(state).mission } : {}),
    ...(state.loadPicked ? { application: state.loadPicked } : {}),
  };
  return { key: JSON.stringify(body), body };
}

const held = {
  key: "",
  presets: null as Presets | null,
  refused: null as Refused | null,
  fault: "",
  asked: null as AbortController | null,
  reopened: false,
  /** The rail's Control was pressed before the scheme was chosen: the lab opens once it is. */
  wanted: false,
  /** The Resets and setups opened when the scheme was asked for: one since, and it is of
   *  a design that is gone. */
  epoch: carry.epoch(),
  /** What the copy of the start command came to, said before the way by Docker. */
  copied: "",
};

/** What is held of a design cleared or replaced since is let go: no scheme of it is named. */
function current(): void {
  if (held.epoch === carry.epoch()) return;
  held.asked?.abort();
  Object.assign(held, { key: "", presets: null, refused: null, fault: "", asked: null, wanted: false });
  held.epoch = carry.epoch();
}

async function ask(key: string, body: Record<string, unknown>): Promise<void> {
  held.asked?.abort();
  const mine = (held.asked = new AbortController());
  Object.assign(held, { key, presets: null, refused: null, fault: "" });
  try {
    held.presets = await askPresets(body, mine.signal);
  } catch (e) {
    if (mine.signal.aborted) return;
    if (e instanceof Refused) held.refused = e;
    else held.fault = (e as Error).message;
  }
  if (held.asked !== mine) return;
  if (app.state.step === RESULTS) draw.panel(true);
  draw.rail();
  if (held.wanted && held.presets && app.state.step === RESULTS) {
    held.wanted = false;
    openControl();
    return;
  }
  reopen();
}

/** The lab was open when the page was last left: it is opened again, once. */
function reopen(): void {
  if (held.reopened || !held.presets || app.state.step !== RESULTS) return;
  held.reopened = true;
  try {
    if ((JSON.parse(localStorage.getItem("motionsim.control.v1") ?? "{}") as { open?: boolean }).open) openControl();
  } catch {
    /* nothing was kept */
  }
}

/** The scheme recommended for the design, by its name. */
const recommended = (p: Presets): string => p.schemes.find((s) => s.id === p.chosen)?.label ?? p.chosen;

/** The scheme the lab was left on for this design, where it has been opened on it. */
const schemeOpen = (): string | null => lab.now()?.openOn(held.key) ?? null;

/** The one command that starts the same page on the user's computer, as the README gives it. */
export const START = "uvx --from git+https://github.com/yannickYamo/MotionSim motionsim serve";

/** Where the engine runs in the browser: what the lab does, that it runs on the user's
 *  computer and why, and the one command that starts it there. */
function hosted(): string {
  return (
    `<p class="quiet">Simulate this drive's control in time: the block diagram, how each loop responds, the ` +
    `loss and Tj of the run, and C code for your microcontroller.</p>` +
    `<p class="fact">${icon("cpu")}<span><span class="tag">runs on your computer</span> ` +
    `It compiles and checks the C it writes, which a browser cannot do. One command starts the same page ` +
    `there, with the lab:</span></p>` +
    `<div class="copyable"><input id="lab-start" readonly value="${START}" aria-label="The command that ` +
    `starts MotionSim on your computer" spellcheck="false"/>` +
    `<button type="button" class="ghost" data-lab-copy>${icon("copy")}Copy</button></div>` +
    `<p class="quiet small" id="lab-start-said" role="status">${held.copied}` +
    `Or, in a clone of the repository, <code>docker compose up</code>.</p>`
  );
}

/** The command copied, and said so where it stands; where the browser refuses, the box is
 *  selected for the user to copy. */
export async function copyStart(): Promise<void> {
  try {
    await navigator.clipboard.writeText(START);
    held.copied = "Copied: paste it in a terminal. ";
  } catch {
    document.querySelector<HTMLInputElement>("#lab-start")?.select();
    held.copied = "Selected: copy it with your keyboard. ";
  }
  const said = document.querySelector("#lab-start-said");
  if (said) said.innerHTML = `${held.copied}Or, in a clone of the repository, <code>docker compose up</code>.`;
}

/** What the section says, for the state the engine and the design are in. */
export function entryWords(): string {
  if (api.mode() !== "server") return hosted();
  if (held.refused) {
    const fix = held.refused.fix ? ` ${escape(sentence(held.refused.fix))}.` : "";
    return `<p class="quiet">${icon("info-circle")} ${escape(sentence(held.refused.reason))}.${fix}</p>`;
  }
  if (held.fault) {
    const older = /no such address|404/.test(held.fault);
    const said = older
      ? "This build of the engine has no control lab: update MotionSim on this machine, then reload."
      : `The control lab could not be reached: ${escape(held.fault)}.`;
    return `<p class="quiet">${said}</p>`;
  }
  const lead = "The control loop of this drive as a block diagram, run in time, with the loss and Tj of the run.";
  if (!held.presets) return `<p class="quiet">${lead} Choosing a scheme for this design.</p>`;
  const label = recommended(held.presets);
  const on = schemeOpen();
  // Left on another scheme, the lab opens on that one again: said, so the press holds no surprise.
  const left = on && on !== label ? ` The lab is on <b>${escape(on)}</b>, as you left it.` : "";
  const chosen = `<p><b>${escape(label)}</b> is chosen for this design: ${escape(held.presets.why)}.${left}</p>`;
  const open = `<button type="button" class="ghost" data-control-open>${icon("route")}Open the control lab</button>`;
  return `<p class="quiet">${lead}</p>${chosen}<p>${open}</p>`;
}

/** The section under the results. It asks which scheme suits the design once the design
 *  can be worked out, and again when the design changes. */
export function controlEntry(): string {
  if (!conditionsGiven() || pending() || res.blocked || res.fault || !focused()?.result) return "";
  if (api.mode() === "server") {
    current();
    const { key, body: design } = designOfPage();
    if (key !== held.key) void ask(key, design);
  }
  const head = `<h3 id="control-entry-h">Control</h3>`;
  return `<section class="control-entry" aria-labelledby="control-entry-h">${head}${entryWords()}</section>`;
}

/** Whether the lab can be opened now: the scheme for this design is chosen. */
export const controlReady = (): boolean => {
  current();
  return api.mode() === "server" && !!held.presets;
};

/** Where the lab stands, for its panel under the rail: on a page without a server it runs
 *  elsewhere; with no part there is nothing to control; with a part the scheme is chosen on
 *  the results, and once it is the lab is ready on it. */
export type LabState = "local" | "no-part" | "waiting" | "choosing" | "unreachable" | "ready";

export function controlStatus(): { state: LabState; scheme: string } {
  if (api.mode() !== "server") return { state: "local", scheme: "" };
  if (!app.state.devices.length) return { state: "no-part", scheme: "" };
  current();
  const presets = held.presets;
  if (presets) {
    return { state: "ready", scheme: schemeOpen() ?? recommended(presets) };
  }
  if (held.refused || held.fault) return { state: "unreachable", scheme: "" };
  return { state: held.asked ? "choosing" : "waiting", scheme: "" };
}

/** The rail's control lab, under the steps: the lab when it can open, else the way to it.
 *  It opens the lab every time it is pressed, from any step, once a part is chosen; with no
 *  part yet it leads to step 1, where one is chosen. */
export function fromRail(): void {
  if (api.mode() === "server" && !app.state.devices.length) {
    held.wanted = false;
    if (app.state.step !== DEVICE) goTo(DEVICE);
    requestAnimationFrame(() => {
      const drop = document.querySelector<HTMLElement>("#drop");
      drop?.scrollIntoView({ block: "center" });
      drop?.querySelector<HTMLElement>("input")?.focus({ preventScroll: true });
    });
    return;
  }
  if (app.state.step === RESULTS && held.presets) {
    held.wanted = false;
    openControl();
    return;
  }
  // Not on the results yet, or the scheme still being chosen: to the results, where the
  // section stands. Wanted whenever a part is chosen: the lab opens there as soon as the
  // scheme for the design is known, at once where it already is.
  held.wanted = api.mode() === "server" && app.state.devices.length > 0;
  if (app.state.step !== RESULTS) goTo(RESULTS);
  requestAnimationFrame(() => {
    const at = document.querySelector<HTMLElement>(".control-entry");
    at?.scrollIntoView({ block: "center" });
    // The results reached may have asked for the scheme anew (the design changed): the lab
    // then opens once that answer comes, from ask().
    if (held.wanted && held.presets && app.state.step === RESULTS) {
      held.wanted = false;
      openControl();
    }
  });
}

let dialog: HTMLDialogElement | null = null;
/** The press the lab was last opened from: where the keyboard is put back when it shuts. */
let opener = "[data-control-rail]";

/** Open the lab over the page, fetching its code the first time. */
export function openControl(): void {
  if (!held.presets) return;
  const { key, body: design } = designOfPage();
  const from = document.activeElement?.closest("[data-control-rail], [data-control-open]");
  if (from) opener = from.hasAttribute("data-control-rail") ? "[data-control-rail]" : "[data-control-open]";
  if (!dialog) {
    dialog = document.body.appendChild(Object.assign(document.createElement("dialog"), { className: "control-lab" }));
    // Shut, the page names the scheme the lab was left on, and the press it was opened from is in hand again.
    dialog.addEventListener("close", () => {
      if (app.state.step === RESULTS) draw.panel(true);
      draw.rail();
      document.querySelector<HTMLElement>(opener)?.focus({ preventScroll: true });
    });
  }
  dialog.setAttribute("aria-label", "Control lab");
  if (!dialog.open) dialog.showModal();
  if (!dialog.childElementCount) {
    const turning = `<span class="spinner" aria-hidden="true"></span>`;
    dialog.innerHTML = `<p class="waiting" role="status">${turning}Opening the control lab.</p>`;
  }
  const host = dialog;
  const presets = held.presets;
  lab.get().then(
    (m) => m.mount(host, { key, design, presets, name: focused()?.name ?? "" }),
    () => {
      host.innerHTML =
        `<div class="fault" role="alert"><div><p><b>The control lab could not be fetched.</b> Its part of the ` +
        `page did not come; check that MotionSim is still running, then close this and open it again.</p>` +
        `<p><button type="button" class="ghost" data-shut>Close</button></p></div></div>`;
      host.querySelector("[data-shut]")?.addEventListener("click", () => host.close());
    },
  );
}
