// The board turning into the schematic: each part of the stage leaves its place on the board and
// lands on its symbol in the stage's drawing, the page's own (schematic.ts, or the unit's plate),
// while the board fades and the drawing comes up under it. 420 ms in, a fifth faster back out; a
// cut under reduced motion.

import type { Model3 } from "./model3";
import type { SceneModel } from "./scene";

const EASE = "cubic-bezier(0.77, 0, 0.175, 1)";
const reduce = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A unit's power stages, which its Power switch block holds; its control supply, the Supply's. */
const UNIT_POWER = ["inverter", "solar", "boost", "charger"].map((s) => `.stage-block[data-stage=${s}]`);

/** Where each door lands in the page's drawing: the design's blocks (the switch, the motor, the
 *  supply; a unit's battery, its DC/DC stage and each other stage its own), and a unit's stages by
 *  their own names. */
const TARGETS: Record<string, string> = {
  switch: [".switch .symbol", ...UNIT_POWER.map((s) => `${s} .body`)].join(", "),
  supply: ".source, .stage-block[data-stage=aux] .body",
  inverter: ".switch .symbol, .stage-block[data-stage=inverter] .body",
  front_end: ".has-front-end .source-ring",
  source: ".source-ring",
  motor: ".motor",
  pack: ".cells",
  solar: ".stage-block[data-stage=solar] .body",
  boost: ".stage-block[data-stage=boost] .body",
  dcdc: ".stage-block[data-stage=boost] .body",
  battery: ".cells",
  charger: ".stage-block[data-stage=charger] .body",
  aux: ".stage-block[data-stage=aux] .body",
};

/** What lights at the door's schematic: its own symbols, never another door's. */
const LIT: Record<string, string> = {
  ...TARGETS,
  switch: [".switch .symbol", ...UNIT_POWER].join(", "),
  // The front end is a block of its own: the supply never lights it.
  supply: ".source:not(.front-end-stage), .stage-block[data-stage=aux]",
  front_end: ".front-end-stage",
  source: ".source",
  motor: ".motor, .phases",
  inverter: ".switch .symbol, .stage-block[data-stage=inverter]",
  solar: ".stage-block[data-stage=solar], .sun",
  boost: ".stage-block[data-stage=boost]",
  dcdc: ".stage-block[data-stage=boost]",
  charger: ".stage-block[data-stage=charger]",
  aux: ".stage-block[data-stage=aux]",
};

const inPlate = (root: ParentNode, sel: string | undefined): Element[] =>
  sel
    ? [
        ...root.querySelectorAll(
          sel
            .split(", ")
            .map((s) => `#plate ${s}`)
            .join(", "),
        ),
      ]
    : [];

/** The door's symbols in the page's drawing, lit at its schematic (null: none lit). Set on the
 *  drawing itself, outside its markup, so a redraw keeps them until the next call. */
export function light(root: ParentNode, door: string | null): Element[] {
  for (const el of root.querySelectorAll("#plate [data-lit]")) el.removeAttribute("data-lit");
  const lit = door ? inPlate(root, LIT[door]) : [];
  for (const el of lit) el.setAttribute("data-lit", "");
  return lit;
}

/** The door's symbols on the plate, in the plate box's pixels, in the drawing's order. */
export function targets(plateBox: HTMLElement, door: string): DOMRect[] {
  const sel = TARGETS[door];
  if (!sel) return [];
  const o = plateBox.getBoundingClientRect();
  return inPlate(plateBox, sel)
    .map((g) => g.getBoundingClientRect())
    .filter((r) => r.width > 0)
    .map((r) => new DOMRect(r.left - o.left, r.top - o.top, r.width, r.height));
}

function fly(plateBox: HTMLElement, from: DOMRect[], to: DOMRect[], ms: number): Promise<void> {
  if (!from.length || !to.length) return Promise.resolve();
  const layer = document.createElement("div");
  layer.className = "model-morph";
  layer.setAttribute("aria-hidden", "true");
  plateBox.append(layer);
  const runs = from.map((a, k) => {
    const b = to[k % to.length];
    const el = document.createElement("i");
    Object.assign(el.style, { left: `${a.x}px`, top: `${a.y}px`, width: `${a.width}px`, height: `${a.height}px` });
    layer.append(el);
    const dx = b.x + b.width / 2 - (a.x + a.width / 2);
    const dy = b.y + b.height / 2 - (a.y + a.height / 2);
    return el.animate(
      [
        { transform: "translate(0, 0) scale(1)", opacity: 1 },
        { transform: `translate(${dx}px, ${dy}px) scale(${b.width / a.width}, ${b.height / a.height})`, opacity: 0 },
      ],
      { duration: ms, easing: EASE, fill: "forwards", delay: k * 12 },
    ).finished;
  });
  return Promise.all(runs).then(
    () => layer.remove(),
    () => layer.remove(),
  );
}

/** The door's parts where they are drawn on the model now: its switches, else its middle. */
function sources(model: Model3, scene: SceneModel, door: string): DOMRect[] {
  const dies = scene.dies[door] ?? [];
  const onBoard = scene.boardGroups.includes(door);
  if (dies.length) {
    return dies.map((p) => {
      const [x, y] = model.project(p, true);
      return new DOMRect(x - 7, y - 5, 14, 10);
    });
  }
  const b = scene.built.bounds.get(door);
  if (!b) return [];
  const mid = b.min.map((v, k) => (v + b.max[k]) / 2) as [number, number, number];
  const [x, y] = model.project(mid, onBoard);
  return [new DOMRect(x - 16, y - 12, 32, 24)];
}

export async function morphIn(plateBox: HTMLElement, model: Model3, scene: SceneModel, door: string): Promise<void> {
  if (reduce() || typeof Element.prototype.animate !== "function") return;
  await fly(plateBox, sources(model, scene, door), targets(plateBox, door), 420);
}

export async function morphOut(plateBox: HTMLElement, model: Model3, scene: SceneModel, door: string): Promise<void> {
  if (reduce() || typeof Element.prototype.animate !== "function") return;
  const back = targets(plateBox, door);
  plateBox.dataset.level = "stage";
  const from = sources(model, scene, door);
  await fly(plateBox, back.length ? from.map((_, k) => back[k % back.length]) : [], from, 340);
}
