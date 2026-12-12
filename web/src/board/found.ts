// A board read on this machine put into the design, block by block: each block takes what
// the board holds for it (board/blocks.py on the engine), said "found on your board" on its row;
// one press takes a block back to ours ("Not this"); what a board cannot give (the motor, the load,
// the control) stays proposed. The part numbers on the board are the user's: they stay in the page.

import { app, ui } from "../store";
import type { BlockId } from "../views/blocks";
import { backToOurs, holdOurs, marks, markMade } from "../views/blockacts";
import type { Figure } from "../views/blockacts";
import { board } from "./reading";
import type { BoardBlock, FoundBlock, Recognised } from "./types";
import { GROUP } from "../model/boardfile";

/** The blocks a board gives, in the design's order. */
export const BOARD_BLOCKS: BoardBlock[] = ["budget", "front_end", "switch", "supply", "controller"];

/** The blocks the user said are not as found: they stay ours. */
export const notThis = new Set<BoardBlock>();

/** What the board on hand holds, once read. */
export const recognisedNow = (): Recognised | null => board.answer?.recognised ?? null;

const fig = (label: string, value: string, prov: Figure["prov"] = "board"): Figure => ({ label, value, prov });

/** What a block takes from the board, each figure with where it came from. */
export function figuresOf(id: BoardBlock, f: FoundBlock): Figure[] {
  if (id === "switch") {
    return [
      fig("Switches", f.said),
      fig("Gate drive", f.drive_said ?? ""),
      ...(f.shunts_said ? [fig("Current sensing", f.shunts_said)] : []),
      // A board names its switches, not their figures: the part stays ours until a datasheet comes.
      fig("The switch's figures", "a datasheet or a device file", "needed"),
    ];
  }
  if (id === "budget") return [fig("DC link", f.said)];
  if (id === "front_end") return [fig("Front end", f.said)];
  if (id === "controller") {
    const family = f.family_name;
    const unknown = fig("Its family", "not in our library: ours stays", "proposed");
    return [fig("Controller", family ? `${f.said}: ${family}` : f.said), ...(family ? [] : [unknown])];
  }
  return [fig("Control supplies", f.said)];
}

/** The design's state set from what was found for one block. */
function setFrom(id: BoardBlock, f: FoundBlock): void {
  const { state } = app;
  if (id === "switch" && (f.parallel ?? 1) > 1) state.conditions.parallel = f.parallel ?? 1;
  if (id === "budget" && f.c_link_uf) state.sink.c_link_uf = String(f.c_link_uf);
  if (id === "front_end" && f.circuit) {
    state.supply = "mains";
    state.supplyOwn = true;
    state.conditions.front_end = f.circuit;
  }
  if (id === "controller" && f.family && f.family !== "made_up") state.controller = { family: f.family };
}

/** The blocks the board gives put into the design (or one alone, from its door's Import): each
 *  held as ours first, so that Back to ours and Not this put ours back. */
export function applyBoard(only?: BlockId): BoardBlock[] {
  const r = recognisedNow();
  const file = board.answer?.name ?? "";
  if (!r) return [];
  const taken = BOARD_BLOCKS.filter((id) => (!only || id === only) && r.blocks[id]?.found && !notThis.has(id));
  for (const id of taken) {
    holdOurs(id);
    setFrom(id, r.blocks[id]);
    markMade(id, "board", file, figuresOf(id, r.blocks[id]));
  }
  return taken;
}

/** Not this, or this after all: a block found on the board put back to ours, or taken again. */
export function toggleFound(id: BoardBlock): void {
  if (notThis.has(id)) {
    notThis.delete(id);
    if (app.state.application) applyBoard(id);
    return;
  }
  notThis.add(id);
  if (marks[id]?.how === "board") backToOurs(id);
}

/** The board to draw in the product: the one read, on the first screen's Start from your board, or
 *  once one of its blocks is in the design. */
export function drawnBoard(): Recognised["drawing"] | undefined {
  const r = recognisedNow();
  if (!r) return undefined;
  const inForce = BOARD_BLOCKS.some((id) => marks[id]?.how === "board");
  return inForce || ui.way === "board" ? r.drawing : undefined;
}

/** The drawing's groups of the blocks found and taken: lit on the first screen. */
export function foundGroups(): string[] {
  const r = recognisedNow();
  const ids = BOARD_BLOCKS.filter((id) => r?.blocks[id]?.found && !notThis.has(id));
  return [...new Set(ids.map((id) => GROUP[id]))];
}

/** A new board: what was said of the last one is let go. */
export function forgetFound(): void {
  notThis.clear();
}
