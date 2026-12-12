// The presses of Start from your board and of a board brought to a block's Import: a board file
// chosen or one of ours taken, read on this machine; a found block said not to be what it is (or
// taken again); an application picked for the board, which opens the design with every found block
// marked; and a block's Use these, which takes that block's part from the board.

import { goTo } from "../actions";
import { schedule } from "../engine";
import { firstUse } from "../events/first";
import { save } from "../state";
import { DESIGN } from "../steps";
import { app, draw, ui } from "../store";
import { applyBoard, forgetFound, toggleFound } from "../board/found";
import { readBoard } from "../board/reading";
import type { BoardBlock } from "../board/types";
import type { BlockId } from "../views/blocks";
import { boardFor } from "../views/boardfirst";
import { at, say } from "../views/html";
import { board as design } from "../views/design";

/** A board file taken for the first screen, or for one block's Import. */
export function takeBoard(file: File, block: BlockId | "" = ""): void {
  forgetFound();
  boardFor.block = block;
  void readBoard(file);
}

/** One of our made-up boards, served with the page, read as a dropped file would be. */
async function boardExample(el: HTMLElement): Promise<void> {
  const name = el.dataset.boardExample ?? "";
  if (!/^[\w.-]+\.(kicad_pcb|xml)$/.test(name)) return;
  const got = await fetch(`boards/${name}`);
  if (!got.ok) return say(`${name} could not be fetched.`);
  takeBoard(new File([await got.blob()], name));
}

/** Not this, or Take it: a found block put back to ours, or taken again. */
function boardNot(el: HTMLElement): void {
  const id = el.dataset.boardNot as BoardBlock;
  toggleFound(id);
  ui.unsaved = !save(app.state);
  draw.panel(true);
  draw.stage();
  at<HTMLElement>(`[data-board-not="${id}"]`)?.focus({ preventScroll: true });
}

/** The application the board is for: its proposal taken, then each found block put in, marked,
 *  and the design opened with them. */
function boardApp(el: HTMLElement): void {
  const made = el.dataset.boardApp ?? "";
  if (!made) return;
  ui.firstPick = made;
  firstUse();
  ui.way = "app";
  const taken = applyBoard();
  design.open = "";
  ui.unsaved = !save(app.state);
  goTo(DESIGN);
  say(`${taken.length} blocks were taken from your board; the rest is proposed.`);
  schedule();
}

/** Use these, in a block's Import: that block's part taken from the board. */
function boardUseBlock(el: HTMLElement): void {
  const id = el.dataset.boardUseBlock as BlockId;
  applyBoard(id);
  boardFor.block = "";
  ui.unsaved = !save(app.state);
  draw.panel(true);
  draw.stage();
  at<HTMLElement>(`#panel [data-block="${id}"] .block-press`)?.focus({ preventScroll: true });
  schedule();
}

export const BOARD_PRESSES: [string, (el: HTMLElement) => void][] = [
  ["boardExample", (el) => void boardExample(el)],
  ["boardNot", boardNot],
  ["boardApp", boardApp],
  ["boardUseBlock", boardUseBlock],
];
