// The circuit a control supply's rail is made with, drawn small beside its choices and
// redrawn with the supply chosen: a synchronous buck, a three-level buck, a
// divider then a buck, a flyback with its clamp, a linear regulator, a bootstrap, an isolated
// module, or the user's own supply as a box. Redrawn with the panel, so a choice shows at once.

import type { PathPiece } from "../api";
import { escape } from "../format";
import { app } from "../store";

const Y = 34; // the rail's wire
const G = 82; // ground
const GROUND = `M20 ${G}H280`;

/** A switch on a vertical branch at x, from y0 to y1: its channel, its gate. */
function sw(x: number, y0: number, y1: number): string {
  const m = (y0 + y1) / 2;
  return (
    `M${x} ${y0}V${m - 9}M${x} ${m + 9}V${y1}M${x + 4} ${m - 9}v18M${x} ${m - 9}h4M${x} ${m + 9}h4` +
    `M${x - 4} ${m - 6}v12M${x - 10} ${m}h6`
  );
}

/** A switch across the rail's wire, from x0 to x1. */
function swH(x0: number, x1: number): string {
  const m = (x0 + x1) / 2;
  return (
    `M${x0} ${Y}H${m - 9}M${m + 9} ${Y}H${x1}M${m - 9} ${Y - 4}h18M${m - 9} ${Y}v-4M${m + 9} ${Y}v-4` +
    `M${m - 6} ${Y - 8}h12M${m} ${Y - 8}v-6`
  );
}

/** An inductor along the wire, four turns from x. */
const coil = (x: number): string => `M${x} ${Y}${" a5 5 0 0 1 10 0".repeat(4)}`;

/** A capacitor from the wire at x down to ground. */
function cap(x: number): string {
  const m = (Y + G) / 2;
  return `M${x} ${Y}V${m - 3}M${x - 8} ${m - 3}h16M${x - 8} ${m + 3}h16M${x} ${m + 3}V${G}`;
}

/** A diode along the wire, its bar at the right. */
const diode = (x: number): string => `M${x} ${Y - 6}v12l10 -6zM${x + 10} ${Y - 6}v12`;

/** A labelled box on the wire. */
const box = (x: number, w: number, words: string): string =>
  `<rect x="${x}" y="${Y - 13}" width="${w}" height="26" rx="2"/>` +
  `<text x="${x + w / 2}" y="${Y + 4}" text-anchor="middle">${escape(words)}</text>`;

const text = (x: number, y: number, words: string, end = false): string =>
  `<text x="${x}" y="${y}"${end ? ' text-anchor="end"' : ""}>${escape(words)}</text>`;

const path = (...d: string[]): string => `<path d="${d.join("")}"/>`;

const BUCK = path(swH(20, 80), `M80 ${Y}H100`, sw(100, Y, G), coil(100), `M140 ${Y}H280`, cap(200), GROUND);
const THREE =
  path(swH(20, 60), swH(60, 100), sw(100, Y, 58), sw(100, 58, G), coil(100), `M140 ${Y}H280`, cap(200), GROUND) +
  path(`M60 ${Y}V58H78M78 51v14M84 51v14M84 58H100`) +
  text(74, 72, "flying C", true); // beside its capacitor, clear of the ground rail
const PRIMARY = `M20 ${Y}H60V44${"a5 5 0 0 1 0 10".repeat(3)}V${G - 14}`;
const SECONDARY = `M92 44${"a5 5 0 0 0 0 10".repeat(3)}M92 ${Y}V44M92 74V${G}M92 ${Y}H150`;
const FLYBACK =
  path(PRIMARY, sw(60, G - 14, G), "M74 40v36M78 40v36", SECONDARY, diode(150), `M160 ${Y}H280`) +
  path(cap(230), GROUND);

/** Each way's drawing, its circuit named for a screen reader. */
const DRAWN: Record<string, [string, string]> = {
  buck: [BUCK, "a synchronous buck: two switches, an inductor, an output capacitor"],
  three_level: [THREE, "a three-level buck: four switches, a flying capacitor, an inductor"],
  divided: [
    path(`M20 ${Y}H40M100 ${Y}H120M160 ${Y}H170`, coil(170), `M210 ${Y}H280`, cap(240), GROUND) +
      box(40, 60, "2:1") +
      box(120, 40, "buck"),
    "a switched-capacitor divider, then a buck",
  ],
  clamped: [FLYBACK + box(104, 40, "RCD"), "a flyback, its leakage burnt in a clamp"],
  active_clamp: [FLYBACK + box(104, 40, "clamp"), "an active-clamp flyback"],
  ldo: [path(`M20 ${Y}H110M190 ${Y}H280`, cap(240), GROUND) + box(110, 80, "pass"), "a linear regulator"],
  bootstrap: [
    path(`M20 ${Y}H90`, diode(90), `M100 ${Y}H180`, cap(180), `M20 ${G}H180`) + text(186, Y + 30, "switch node"),
    "a bootstrap: a diode from the gate-drive rail and a capacitor on the switch node",
  ],
  isolated: [
    path(`M20 ${Y}H100M200 ${Y}H280`, cap(240), GROUND) + box(100, 100, "isolated DC-DC"),
    "an isolated module, its transformer inside",
  ],
  own: [path(`M20 ${Y}H100M200 ${Y}H280`) + box(100, 100, "your supply"), "your own supply"],
};

/** The way a rail is drawn with: the user's own supply, the way chosen, else the one it is made with. */
function railDrawnWay(r: PathPiece): string {
  if (r.own) return "own";
  const chosen = r.id ? app.state.railWays[r.id] : "";
  if (chosen) return chosen;
  if (r.kind === "flyback") return r.way || "clamped";
  if (r.kind === "buck") return r.way || "buck";
  return r.kind ?? "";
}

/** The rail's circuit, small, with its input and output named; nothing for a way not drawn. */
export function railSchematic(r: PathPiece): string {
  const way = railDrawnWay(r);
  const drawn = DRAWN[way];
  if (!drawn) return "";
  const named = escape(`${r.name ?? "The rail"}: ${drawn[1]}`);
  return (
    `<svg class="rail-sch" data-rail-sch="${escape(way)}" viewBox="0 0 300 92" role="img" aria-label="${named}">` +
    `${text(6, Y - 8, "in")}${text(294, Y - 8, r.v_out ? `${r.v_out} V` : "out", true)}${drawn[0]}</svg>`
  );
}
