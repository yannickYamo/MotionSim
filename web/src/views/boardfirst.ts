// Start from your board: the fourth way in. A KiCad or IPC-2581 file is dropped (or one of
// our made-up boards taken), read on this machine, and what it holds is said block by block, each
// "found on your board" with one press to say it is not; what a board cannot give is "proposed".
// The applications its switches' voltage class suits are ranked (views/partfirst.ts's ranking); a
// pick goes to the design with every found block marked. A block's own Import shows the same
// finding for that block alone. The drawing beside it is the board itself (model/boardfile.ts).

import type { DeviceSummary } from "../api";
import { escape, sentence, whole } from "../format";
import { icon } from "../icons";
import { app } from "../store";
import { ELSEWHERE } from "../board/panel";
import { board } from "../board/reading";
import { BOARD_BLOCKS, figuresOf, notThis, recognisedNow } from "../board/found";
import type { BoardBlock } from "../board/types";
import { BOARD_ACCEPT, provTag } from "./blockacts";
import { BLOCK_NAMES } from "./blocks";
import type { BlockId } from "./blocks";
import { refusal, waiting } from "./html";
import { likelyApps } from "./partfirst";

/** Our own made-up boards, served with the page: one in each format the reader takes. */
const OUR_BOARDS: { file: string; name: string; said: string }[] = [
  { file: "drive_48v.kicad_pcb", name: "A 48 V drive", said: "KiCad, three half bridges, shunts, a controller" },
  { file: "drive_mains.xml", name: "A drive on the mains", said: "IPC-2581, a bridge rectifier on the mains" },
];

/** The block a board was brought to through its door's Import, if any: its finding is shown there. */
export const boardFor = { block: "" as BlockId | "" };

/** The board's progress, in the page's own words: reading, refused, or read elsewhere. */
function progress(): string {
  const name = board.sent?.name ?? "the board";
  if (board.since) return waiting(`Reading ${name}: finding each block on it and its loop's figures.`, board.since);
  if (board.elsewhere)
    return `<div class="asking" role="status">${icon("info-circle")}<div><p>${ELSEWHERE}</p></div></div>`;
  return board.refused ? refusal(board.refused) : "";
}

/** The drop, and our boards one press each. */
function bringBoard(): string {
  const ours = OUR_BOARDS.map(
    (b) =>
      `<li><button type="button" class="part-app" data-board-example="${b.file}">` +
      `<b>${escape(b.name)}</b><span class="small quiet">${escape(b.said)}</span></button></li>`,
  ).join("");
  return (
    `<label class="drop block-drop">${icon("upload")}<span><b>Drop your board file, or press to choose one</b> ` +
    `<span class="quiet">KiCad (.kicad_pcb) or IPC-2581 (.xml), read on this machine. From Altium, Cadence ` +
    `and others: export IPC-2581.</span></span>` +
    `<input type="file" class="sr" accept="${BOARD_ACCEPT}" data-board-first/></label>` +
    `<section class="part-ours" aria-labelledby="board-ours-h"><h3 id="board-ours-h">Or try one of ours</h3>` +
    `<ul class="part-apps">${ours}</ul></section>`
  );
}

/** One block as found: its name, what was found, where it came from, and the press that says it is not. */
function foundRow(id: BoardBlock): string {
  const f = recognisedNow()?.blocks[id];
  if (!f) return "";
  const off = notThis.has(id);
  const taken = f.found && !off;
  const said = taken ? f.said : f.found ? "Not taken: ours is proposed" : `${sentence(f.said)}: ours is proposed`;
  const press = f.found
    ? `<button type="button" class="link" data-board-not="${id}">${off ? "Take it" : "Not this"}</button>`
    : "";
  return (
    `<li data-found="${id}"><span class="found-name">${BLOCK_NAMES[id]}</span>` +
    `<span class="found-said">${escape(said)}</span>${provTag(taken ? "board" : "proposed")}${press}</li>`
  );
}

/** What a board cannot give: proposed for the application chosen. */
const proposedRow = (name: string, said: string): string =>
  `<li><span class="found-name">${name}</span><span class="found-said quiet">${said}</span>${provTag("proposed")}</li>`;

/** The applications the board's switches suit, by their voltage class; every drive where none is named. */
function ranked(v: number | null): { id: string; name: string; why: string }[] {
  const apps = app.setup.devices.filter((d) => d.practice && d.use && !d.stage_part);
  const own = (id: string) => apps.find((d) => d.id === id);
  if (!v) return apps.slice(0, 4).map((d) => ({ id: d.id, name: sentence(d.use ?? d.name), why: "" }));
  // The board says the voltage alone: the current and technology are left out of the ranking.
  const part = { v_max: v, i_nominal: Number.NaN, technology: "" } as unknown as DeviceSummary;
  return likelyApps(part).likely.map((l) => ({
    ...l,
    why: `Its drives run a ${whole(own(l.id)?.v_max ?? 0)} V part; your board's switches are ${whole(v)} V.`,
  }));
}

/** The board read: each block found or proposed, then the applications it suits. */
function foundCard(): string {
  const r = recognisedNow();
  const a = board.answer;
  if (!r || !a) return "";
  const rows = BOARD_BLOCKS.map(foundRow).join("");
  const left =
    proposedRow("Motor", "Sized for the application you pick") +
    proposedRow("Control", "Its scheme and loops, in the lab");
  const apps = ranked(r.v_class)
    .map(
      (l) =>
        `<li><button type="button" class="part-app" data-board-app="${escape(l.id)}"><b>${escape(l.name)}</b>` +
        (l.why ? `<span class="small quiet">${escape(l.why)}</span>` : "") +
        `</button></li>`,
    )
    .join("");
  return (
    `<section class="board-found" aria-labelledby="board-found-h"><h3 id="board-found-h" tabindex="-1">` +
    `${icon("cpu")}On ${escape(a.name)}</h3><ul class="found-rows">${rows}${left}</ul></section>` +
    `<section class="part-first" aria-labelledby="board-apps-h"><h3 id="board-apps-h">What is it for?</h3>` +
    `<p class="small">Ranked from its switches' voltage. Pick one: what was found stays, the rest is proposed ` +
    `around it, and the design opens.</p><ul class="part-apps">${apps}</ul></section>`
  );
}

/** Start from your board's body on the first screen. */
export function boardBody(): string {
  const said = progress();
  if (board.answer?.recognised && !board.since) return `${said}${foundCard()}`;
  return `${bringBoard()}${said}`;
}

/** A block's Import, once a board was brought to it: what it takes from the board, and Use these. */
export function boardDoor(id: BlockId): string {
  if (boardFor.block !== id) return "";
  const said = progress();
  const r = recognisedNow();
  const f = r?.blocks[id as BoardBlock];
  if (!r || board.since || !board.answer) return said;
  if (!f?.found)
    return `${said}<p class="small">Nothing for this block was found on ${escape(board.answer.name)}: ours stays.</p>`;
  const rows = figuresOf(id as BoardBlock, f)
    .map(
      (x) => `<tr><th scope="row">${escape(x.label)}</th><td>${escape(x.value)}</td><td>${provTag(x.prov)}</td></tr>`,
    )
    .join("");
  return (
    `<table class="read-table"><caption class="small">Found on ${escape(board.answer.name)}</caption>` +
    `<tbody>${rows}</tbody></table><div class="actions"><span></span>` +
    `<button type="button" class="primary" data-board-use-block="${id}">Use these</button></div>`
  );
}
