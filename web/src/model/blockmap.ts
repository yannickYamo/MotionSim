// A product's model seen by the design's blocks: its doors become the blocks, in their set order,
// each lighting the parts it is made of, so the drawing's strip and the design's panel say one name
// for one thing. The supply is the control supply on every product: its rails off the bus, never
// the battery or the pack. A drive: the power budget its source (the battery or the mains), the
// front end its own block between the budget and the switch (on the mains), the switch its inverter
// and the DC link it switches, the supply its control supplies. A unit: each stage on the board its
// own block (the array's stage, the chargers, the battery's stage, the inverter, the 12 V side), its
// battery where the pack enters the board and its bus the DC link; the array and the rack are lit by
// no block. The control has no part of its own: its door lights
// nothing and opens its block.

import { buildScene } from "./scene";
import type { SceneInput, SceneModel } from "./scene";
import type { DoorState } from "./input";

const ORDER = ["budget", "front_end", "switch", "motor", "supply", "controller", "control"] as const;
const UNIT_ORDER = [
  "solar",
  "battery",
  "charger",
  "dcdc",
  "bus",
  "inverter",
  "output",
  "aux",
  "controller",
  "control",
] as const;
/** The blocks that are the design's own: their chips stand with or without a part to light. */
const OWN = ["budget", "control", "battery", "bus", "output"];

/** The block each of a drive's parts is set up in. */
export const BLOCK_OF_PART: Record<string, string> = {
  link: "switch",
  inverter: "switch",
  front_end: "front_end",
  motor: "motor",
  source: "budget",
  aux: "supply",
  control: "controller",
};

/** The block each of a drive's parts is judged in, as its door says it: the DC link lit with the
 *  switch it serves, its checks said by the power budget's door ("the bus and its DC link hold"). */
const JUDGED_IN: Record<string, string> = { ...BLOCK_OF_PART, link: "budget" };

/** The block a unit's part is lit by on the drawing: each stage on the board its own. */
const UNIT_LIT: Record<string, string> = {
  solar: "solar",
  charger: "charger",
  boost: "dcdc",
  inverter: "inverter",
  aux: "aux",
  control: "controller",
};

/** The block a unit's stage is judged in, as its panel row judges it. */
export const BLOCK_OF_STAGE: Record<string, string> = {
  ...UNIT_LIT,
  loads: "output",
  resistor: "bus",
  pack: "battery",
};

/** The scene with its doors as blocks: each block lights the groups of its parts. A unit's block
 *  lights only its parts on the board: the array and the chargers' posts are the product's own. */
export function asBlocks(scene: SceneModel, unit = false): SceneModel {
  const [map, order] = unit ? [UNIT_LIT, UNIT_ORDER] : [BLOCK_OF_PART, ORDER];
  const doorGroups: Record<string, string[]> = {};
  for (const block of order) doorGroups[block] = [];
  for (const [part, groups] of Object.entries(scene.doorGroups)) {
    const block = map[part];
    const own = unit ? groups.filter((g) => scene.boardGroups.includes(g)) : groups;
    if (block) doorGroups[block].push(...own.filter((g) => !doorGroups[block].includes(g)));
  }
  const groupDoor: Record<string, string> = {};
  for (const [block, groups] of Object.entries(doorGroups)) for (const g of groups) groupDoor[g] = block;
  const doors = order.filter((b) => OWN.includes(b) || doorGroups[b].length > 0);
  return { ...scene, doors, doorGroups, groupDoor };
}

/** The model as the page draws it: a drive's and a unit's doors alike the design's blocks. */
export const blockScene = (input: SceneInput): SceneModel => asBlocks(buildScene(input), !!input.energy);

const RANK = ["ok", "undecided", "caution", "fail"];

/** Each block's state: the worst of its parts', with that part's reason. */
export function blockStates(
  parts: Record<string, DoorState>,
  map: Record<string, string> = JUDGED_IN,
): Record<string, DoorState> {
  const out: Record<string, DoorState> = {};
  for (const [part, s] of Object.entries(parts)) {
    const block = map[part];
    if (!block) continue;
    const was = out[block];
    if (!was || RANK.indexOf(s.level) > RANK.indexOf(was.level)) out[block] = s;
  }
  return out;
}
