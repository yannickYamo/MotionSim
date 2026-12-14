// A block of the design in focus on the product: the part it is lit in the power neon with its
// name, the rest stepped back, the camera eased to it once. The design's six blocks map onto the
// model's groups here, for a drive and for a unit (which has no motor: its loop is the inverter's).

import type { V3 } from "./build";
import type { SceneModel } from "./scene";
import { isUnitProduct } from "./scene";
import { asBlocks } from "./blockmap";

export type BlockId =
  | "budget"
  | "front_end"
  | "switch"
  | "motor"
  | "supply"
  | "controller"
  | "control"
  | "solar"
  | "battery"
  | "charger"
  | "dcdc"
  | "bus"
  | "inverter"
  | "output"
  | "aux";

export const BLOCK_NAMES: Record<BlockId, string> = {
  budget: "Power budget",
  front_end: "Front end",
  switch: "Power switch",
  motor: "Motor",
  supply: "Supply",
  controller: "Controller",
  control: "Control",
  solar: "Solar array",
  battery: "Battery",
  charger: "Chargers",
  dcdc: "DC/DC",
  bus: "DC bus",
  inverter: "AC inverter",
  output: "Filter and outlets",
  aux: "12 V side",
};

const has = (s: SceneModel, g: string): boolean => s.built.bounds.has(g);

/** The groups a block lights, among those the model has; none where the product has no such part.
 *  A block with parts of its own lights what its door on the drawing lights (blockmap.ts): one
 *  name and one set of parts in both places. The budget is the bus: where the supply enters the
 *  board and its DC link (never the whole board: all lit, nothing is); the control, the loop. */
export function blockGroups(s: SceneModel, id: BlockId): string[] {
  const blocks = "controller" in s.doorGroups ? s : asBlocks(s, isUnitProduct(s.product));
  // The supply's entry on the board (its input group), with its source where it is drawn.
  const entry = (more: string[]) =>
    [...new Set([s.boardGroups[1] ?? "", ...more])].filter((g) => g && g !== "board" && has(s, g));
  if (id === "budget") return entry([...(blocks.doorGroups.budget ?? []), "link"]);
  // A unit's battery is where the pack enters the board; its bus, the DC link.
  if (id === "battery") return entry([]);
  if (id === "bus") return ["link"].filter((g) => has(s, g));
  // The loop: the controller and what it turns, the motor (a unit's inverter where it has none).
  if (id === "control") return ["control", has(s, "motor") ? "motor" : "inverter"].filter((g) => has(s, g));
  return (blocks.doorGroups[id] ?? []).filter((g) => has(s, g));
}

/** What a block lights: its groups, and the doors of the cables that are its. */
export function blockLit(s: SceneModel, id: BlockId): string[] {
  const groups = blockGroups(s, id);
  if (!groups.length) return [];
  // The budget's own cable is the supply's: the mains' or the battery's lead to the board, where
  // the source it comes from is drawn (a lead lit to nowhere reads as a line ending in the air).
  const fed = id === "budget" || id === "battery";
  const own = (d: string) => groups.includes(d) || (fed && d === "source" && has(s, "source"));
  const doors = s.cables.map((c) => c.door).filter(own);
  return [...new Set([...groups, ...doors])];
}

/** What the camera frames for a block, and its margin: its parts in the product, and the whole
 *  board for a part on it, with room round it to see where it sits (a chip alone would lose that). */
export function blockFrame(s: SceneModel, id: BlockId): { groups: string[]; pad: number } {
  const groups = blockGroups(s, id);
  const off = groups.filter((g) => !s.boardGroups.includes(g));
  // A block on the board frames the board, and a stack's upper boards as they open over it.
  const decks = s.boardGroups.filter((g) => /^board\d+$/.test(g));
  if (groups.length > off.length) return { groups: [...off, "board", ...decks], pad: off.length ? 0.2 : 0.5 };
  return { groups: off, pad: 0.3 };
}

/** What the design's one stage frames: the whole product, as the answer does,
 *  every block's part in its place within it. */
export function designAim(s: SceneModel): string[] {
  return s.view.length ? s.view : [...s.built.bounds.keys()];
}

/** The middle of a block's parts, and the top of them (where its name is set). */
export function blockAnchor(s: SceneModel, id: BlockId): { mid: V3; top: V3 } | null {
  const all = blockGroups(s, id);
  // A block on the board and off it (the budget: its entry and link, and a source up the arm) is
  // named over its part on the board, never over the middle of the air between them.
  const onBoard = all.filter((g) => g === "link" || s.boardGroups.includes(g));
  const groups = onBoard.length ? onBoard : all;
  const boxes = groups.map((g) => s.built.bounds.get(g)).filter((b) => !!b);
  if (!boxes.length) return null;
  const lo = [0, 1, 2].map((k) => Math.min(...boxes.map((b) => b.min[k])));
  const hi = [0, 1, 2].map((k) => Math.max(...boxes.map((b) => b.max[k])));
  const mid: V3 = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2];
  return { mid, top: [mid[0], mid[1], hi[2]] };
}

/** The pixels at the drawing's top that its words cover, so what is framed goes below them: the
 *  trail at every width (its last step, the board or a part, would sit over the board), and on a
 *  phone, where the card stands under the trail, the card as well. None at the schematic. */
export function topInset(host: HTMLElement | null, narrow: boolean): number {
  const top = host?.querySelector<HTMLElement>(".model-top");
  if (!top || !host || host.closest(".plate-box")?.getAttribute("data-level") === "schematic") return 0;
  const cover = narrow ? top : top.querySelector<HTMLElement>(".model-crumbs");
  if (!cover) return 0;
  const bottom = cover.getBoundingClientRect().bottom - host.getBoundingClientRect().top;
  return bottom > 0 ? Math.round(bottom) + 8 : 0;
}

/** A name taken away fades out, then goes; at once under reduced motion. */
function leave(el: HTMLElement): void {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return el.remove();
  el.classList.add("is-leaving");
  setTimeout(() => el.remove(), 200);
}

/** The block's name over its part, kept inside the drawing's area. */
export function placeLabel(
  host: HTMLElement,
  words: string | null,
  at: [number, number] | null,
  area: number[],
  top = 8,
): void {
  let el = host.querySelector<HTMLElement>(".model-focus:not(.is-leaving)");
  if (!words || !at) {
    if (el) leave(el);
    return;
  }
  if (!el) {
    // A new name fades in where it is set, as a moved one does, never appearing in one frame.
    el = document.createElement("p");
    el.className = "model-focus is-moving";
    host.append(el);
    const shown = el;
    requestAnimationFrame(() => shown.classList.remove("is-moving"));
  }
  el.textContent = words;
  const w = el.offsetWidth || 96;
  const h = el.offsetHeight || 26;
  const x = Math.min(Math.max(8, at[0] - w / 2), area[0] - w - 8);
  // Under what covers the drawing's top (the card on a phone), and inside its foot.
  const y = Math.min(Math.max(top, at[1] - h - 10), area[1] - h - 8);
  el.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
}
