// What the power path gives the design's blocks (design.ts): the DC link's own parts, the inverter's
// frequency against what it costs, the control supplies' rails, what the last choice moved, and
// why the link is built as it is. Nothing here is a verdict (D270) but a part's own state: the
// answer judges the whole design. Only a refusal, which makes the path impossible, is said.

import { choicesKey } from "../actions/path";
import { Refused } from "../api";
import type { Beside, LinkBlock, PathAnswer, PathPiece, PathStage } from "../api";
import { escape, sentence } from "../format";
import { LINK_PARTS } from "../link";
import type { LinkPart } from "../link";
import { app, res, ui, underTest } from "../store";
import { field, tidyUnits } from "./html";
import { stateWord } from "./statebox";
import { pathTargetOf } from "./pathanswer";
import { short } from "./pathline";
import { movedLine, pathEfficiency } from "./supplies";
import { controlStatus } from "../control/entry";
import { doorNow } from "./doors";
import { setupOf, stateOf } from "./doorsetup";
import type { Doors } from "./pathline";
import { tradeoff } from "./tradeoff";
import type { TradePoint } from "./tradeoff";

/** Whether a part is in the link: as the user set it, else as common practice has it. */
const fitted = (part: LinkPart, a: PathAnswer): boolean =>
  app.state.link[part] ? app.state.link[part] === "on" : !!a.link_usual[part];

const PART_NAMES: Record<LinkPart, string> = {
  precharge: "Precharge",
  contactor: "Contactor",
  fuse: "Fuse",
  sensing: "Current sensing",
};

/** The press that takes a part out of the link, or fits it: one quiet link, its words the action. */
function flip(part: LinkPart, on: boolean, name: string): string {
  const words = on ? "Take it out" : "Fit it";
  return (
    `<button type="button" class="link link-flip" data-link-part="${part}" data-link-set="${on ? "off" : "on"}" ` +
    `aria-label="${escape(`${words}: ${name}`)}">${words}</button>`
  );
}

/** What an empty box stands for: the figure proposed in its place, said once (D403). */
const assumed = (v: number | undefined, unit: string) =>
  v ? tidyUnits(`Proposed: ${short(v)} ${unit}. Enter yours to hold it.`) : "Proposed for the design.";

/** The boxes of one of the link's parts: the precharge's time and resistance, a switch's rating. */
function boxesOf(part: LinkPart, b: LinkBlock | undefined, name: string): string {
  const { link, sink } = app.state;
  const f = b?.figures ?? {};
  if (part === "precharge")
    return (
      field("link.precharge_time", "Precharge time", link.precharge_time, "s", assumed(f.t_close ?? f.t95, "s")) +
      field("sink.precharge", "Precharge resistance", sink.precharge, "Ω", assumed(f.ohm, "Ω"))
    );
  if (part === "contactor")
    return field("link.contactor_a", `${name} rating`, link.contactor_a, "A", assumed(f.rating, "A"));
  if (part === "fuse") return field("link.fuse_a", "Fuse rating", link.fuse_a, "A", assumed(f.rating, "A"));
  return "";
}

/** A part's own figures, folded until asked for: empty, each is assumed and said to be. */
function figuresOf(part: LinkPart, b: LinkBlock | undefined, name: string, rest: string): string {
  const { link, sink } = app.state;
  const fields = boxesOf(part, b, name);
  const given = part === "precharge" ? link.precharge_time || sink.precharge : link[`${part}_a` as "fuse_a"];
  const more = rest ? `<p class="small link-said">${escape(sentence(rest))}.</p>` : "";
  return (
    `<details class="more link-figures" data-fold="link-${part}"${given ? " open" : ""}>` +
    `<summary>Its figures</summary>${more}${fields ? `<div class="fields">${fields}</div>` : ""}` +
    `<p class="small">${flip(part, true, name)}</p></details>`
  );
}

/** What each part's line last said, from the path that had it in: a part put back in is said
 *  again only when its path comes, and until then its line's room is held unseen, with these
 *  words, so the parts and the doors under it do not move down when it comes (the walk: 31 px). */
const saidKept = new Map<LinkPart, string>();

/** A part's figures in one line, and the rest of what the engine said of it, for its fold: "167 Ω
 *  charges 600 µF to 95 % in 300 ms" on the line; the energy lost and the closing, folded. */
function splitSaid(said: string): { line: string; rest: string } {
  const [line, ...rest] = tidyUnits(said).split("; ");
  return { line, rest: rest.join("; ") };
}

/** One of the link's parts, one line (D403): its name, its figures with their units, its state;
 *  the rest of its figures and the press that takes it out, folded. A part not fitted says so, with
 *  the press that fits it. */
function partRow(part: LinkPart, a: PathAnswer, blocks: LinkBlock[]): string {
  const b = blocks.find((x) => x.id === part);
  const on = fitted(part, a);
  const usual = !!a.link_usual[part];
  const name = b?.name ?? (part === "contactor" && a.stages[0]?.kind === "mains" ? "Relay" : PART_NAMES[part]);
  const row = (body: string, cls = "") =>
    `<li class="link-part${cls}" data-link-row="${part}" tabindex="-1">${body}</li>`;
  const named = `<span class="link-part-name">${escape(name)}</span>`;
  if (!on) {
    const off = usual ? "Not fitted, though usual here" : "Not fitted";
    return row(
      `<div class="link-part-head">${named}<span class="link-part-said quiet">${off}</span>` +
        `${flip(part, false, name)}</div>`,
      " is-out",
    );
  }
  const kept = saidKept.get(part);
  // Put back in, its path still the one without it: its line's room held unseen, its figures open to it.
  if (!b)
    return row(
      `<div class="link-part-head">${named}<span class="link-part-said is-held" aria-hidden="true">` +
        `${kept ?? "&nbsp;"}</span></div>${figuresOf(part, b, name, "")}`,
    );
  const { line, rest } = splitSaid(b.said);
  saidKept.set(part, escape(line));
  const note = usual ? "" : ` <span class="quiet">(not usual here)</span>`;
  const head =
    `<div class="link-part-head">${named}<span class="link-part-said">${escape(line)}${note}</span>` +
    `${stateWord(b.level)}</div>`;
  return row(head + figuresOf(part, b, name, rest));
}

/** The kinds of capacitor weighed for the link: one segmented control, the proposed kind first
 *  and marked, and what each loses against its room. Nothing where the bus has one kind. */
function kindsOf(kinds: Beside[]): string {
  if (kinds.length < 2) return "";
  const order = [...kinds].sort((x, y) => Number(!!y.proposed) - Number(!!x.proposed));
  const press = (c: { id: string; name: string; proposed?: boolean }) =>
    `data-link-kind="${escape(c.id)}"${c.proposed ? ' data-link-proposed="1"' : ""} data-way-name="${escape(c.name)}"`;
  const mine = app.state.link.kind;
  const on = (c: Beside) => (mine && kinds.some((k) => k.id === mine) ? c.id === mine : !!c.proposed);
  const choice = (c: Beside) =>
    `<label><input type="radio" name="link-kind" value="${escape(c.id)}" ${press(c)}` +
    `${on(c) ? " checked" : ""}/>${escape(sentence(c.name))}` +
    `${c.proposed ? ' <span class="quiet">(proposed)</span>' : ""}</label>`;
  // What each other kind would give is the chart's one line over it: never its whole sentence again.
  const said = { passives: "the link's capacitors" };
  return (
    `<fieldset class="way-ask"><legend>Which capacitors for the link?</legend>` +
    `<div class="segmented radios link-switch rail-ways" role="radiogroup" aria-label="The capacitors' kind">` +
    `${order.map(choice).join("")}</div></fieldset>${tradeoff(order, "The link's capacitors", press, said)}`
  );
}

/** The DC link opened: its parts in one bordered group, then its capacitance, folded. */
export function linkParts(a: PathAnswer, parts: readonly LinkPart[] = LINK_PARTS): string {
  const link = a.stages.find((s) => s.id === "link");
  const blocks = link?.blocks ?? [];
  const rows = parts.map((p) => partRow(p, a, blocks)).join("");
  const c = app.state.sink.c_link_uf;
  const bank =
    (link?.bank?.said ? `<p class="small link-said">${escape(tidyUnits(sentence(link.bank.said)))}.</p>` : "") +
    kindsOf(link?.bank?.beside ?? []);
  const usual = assumed(link?.capacitance ? link.capacitance * 1e6 : undefined, "µF");
  const capacitance =
    `<details class="more link-figures" data-fold="link-capacitance"${c ? " open" : ""} tabindex="-1">` +
    `<summary>DC-link capacitance</summary>${bank}<div class="fields">` +
    `${field("sink.c_link_uf", "DC-link capacitance", c, "µF", usual)}</div></details>`;
  // Why the link is made of these parts, said once over them.
  const why = link?.said ? `<p class="small door-said link-why">${escape(tidyUnits(sentence(link.said)))}.</p>` : "";
  return (
    `<div id="link-parts" class="link-parts-wrap">${why}` +
    `<ul class="link-parts" aria-label="The DC link's parts">${rows}</ul>` +
    `${capacitance}</div>`
  );
}

/** What the last choice or entry on the path moved, while it still stands. */
export function movedNow(a: PathAnswer): string {
  const m = ui.moved;
  return m && m.now === choicesKey() ? movedLine(m.what, m.before, a) : "";
}

/** Why the link has the parts it has, and what was taken: under the line. What an entry moved
 *  is said in the set-up it was made in, while that is open. */
export function under(a: PathAnswer, withMoved = !doorNow(), withWhy = true, withLosses = true): string {
  const link = a.stages.find((s) => s.id === "link");
  const why = withWhy && link?.said ? `<p class="path-why">${escape(sentence(link.said))}.</p>` : "";
  // What the engine assumed, folded behind its count: one figure a line.
  const n = a.assumed.length;
  const assumed = n
    ? `<details class="more path-assumed" data-fold="path-assumed"><summary>${n} ${n === 1 ? "figure" : "figures"} ` +
      `assumed</summary><ul class="plain small quiet">${a.assumed.map((x) => `<li>${escape(x)}</li>`).join("")}` +
      `</ul></details>`
    : "";
  const moved = withMoved ? movedNow(a) : "";
  // On the design the tiles under the drawing say source to shaft and each loss: not said twice.
  return `${why}${withLosses ? pathEfficiency(a) : ""}${moved}${assumed}`;
}

/** The control's block in a few words: the scheme for this design once it is chosen. */
export function controlSaid(): string {
  const { state, scheme } = controlStatus();
  if (state === "ready") return scheme;
  if (state === "local") return "In the lab, on your computer";
  if (state === "no-part") return "Once there is a part";
  // Until the lab has chosen it, the scheme such products are usually run with.
  const { application } = app.state;
  const usual = app.setup.devices.find((d) => d.id === application)?.practice?.rows.find((r) => r.name === "Control");
  return usual ? `${sentence(usual.what)}, as such products run` : "Its scheme, chosen for the design";
}

/** What each part's door opens, from the path worked out (`a`), or as the design stands. */
export function doorsFor(a: PathAnswer | null): Doors {
  const body = (s: PathStage): string => {
    if (s.id === "link")
      return a ? linkParts(a) : `<p class="small quiet">Its parts are proposed once the path is worked out.</p>`;
    const setup = setupOf(s, a ? inverterChart(a) : "");
    if (!a) return setup || `<p class="small quiet">Proposed once the path is worked out.</p>`;
    // The supplies' rails are said inside their door: the line keeps one height per part.
    return railTicks(s) + setup + movedNow(a);
  };
  return {
    open: (id) => doorNow() === id,
    body,
    state: (s) => (a ? stateOf(s) : null),
    control: controlSaid(),
    // A judged part's state comes with the answers: its line is held until it does.
    held: (s) => JUDGED.has(s.id),
  };
}

/** The switching frequency proposed for this part on this motor, kHz: where the page started it. */
function proposedKhz(): number | null {
  const { state, setup } = app;
  const found = res.suggestion;
  const own = found && found.id === underTest() ? found.data.motors?.[state.kind]?.start : undefined;
  const start = own ?? setup.motors[state.kind]?.start;
  return start?.f_sw ? start.f_sw / 1000 : null;
}

/** The inverter's switching frequency beside half of it and twice it: what the inverter and the
 *  motor lose together against the room of the link's capacitors. A point takes its frequency. */
export function inverterChart(a: PathAnswer): string {
  const at = a.stages.find((s) => s.id === "inverter")?.at ?? [];
  const usual = proposedKhz();
  const points: TradePoint[] = at.map((p) => ({
    id: String(p.f_sw / 1000),
    x: p.f_sw / 1000,
    name: `${short(p.f_sw / 1000)} kHz`,
    loss: p.loss,
    volume: p.volume,
    taken: p.taken,
    proposed: usual !== null && Math.abs(p.f_sw / 1000 - usual) < 1e-6,
  }));
  const said = {
    passives: "the link's capacitors",
    why: "where drives of this part and application usually start",
    proposedOff: usual !== null && !points.some((p) => p.proposed) ? `${short(usual)} kHz` : undefined,
    // Where the room does not change from one frequency to the next, the loss is drawn against the frequency.
    across: { name: "Switching frequency", unit: "kHz" },
  };
  const chart = tradeoff(points, "The inverter's switching frequency", (p) => `data-inv-khz="${escape(p.id)}"`, said);
  if (!chart) return "";
  return (
    `<section class="path-inverter" aria-labelledby="path-inverter-h"><h3 id="path-inverter-h">Inverter</h3>` +
    `<p class="small quiet">Press a point to take it.</p>${chart}</section>`
  );
}

/** With no path before a refusal (a page opened again on a figure the path refuses): the one
 *  part it names, with its figures open, or the capacitance, so the figure can be put right. */
export function named(r: Refused): string {
  const target = pathTargetOf(r.field);
  const part = LINK_PARTS.find((p) => p === target);
  if (!part && target !== "capacitance") return "";
  const usual = { precharge: false, contactor: false, fuse: false, sensing: false, ...(part ? { [part]: true } : {}) };
  const none: PathAnswer = {
    stages: [],
    drawn: { i_rms: 0, i_peak: 0, from: "" },
    link_usual: usual,
    assumed: [],
    level: "fail",
  };
  return linkParts(none, part ? [part] : []);
}

/** The control supplies' rails, under their block: a tick each, with its voltage. */
/** The parts judged on their own, whose state comes with the answers. */
const JUDGED = new Set(["front_end", "link", "aux", "inverter"]);

export function railTicks(s: PathStage): string {
  const rails = (s.rails ?? []).filter((r) => r.v_out);
  if (s.id !== "aux" || !rails.length) return "";
  const tick = (r: PathPiece) =>
    `<li class="rail-tick"><span class="rail-volts">${short(r.v_out!)} V</span>` +
    `<span class="rail-name">${escape(r.name ?? "")}</span></li>`;
  return `<ul class="rail-ticks" aria-label="The control supplies' rails">${rails.map(tick).join("")}</ul>`;
}
