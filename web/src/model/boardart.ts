// The board's top, drawn once as a picture: solder mask, copper pours under the bus, traces,
// pads, vias, silkscreen designators and the mounting holes. It costs nothing per frame: the
// renderer lays it on the board as one texture.

import type { Outline } from "./boardform";

export interface Art {
  width: number;
  depth: number;
  holes: [number, number][];
  silk: { text: string; x: number; y: number }[];
  pads: { x: number; y: number; r: number }[];
  traces: { points: [number, number][]; width: number; kind: "power" | "signal" }[];
  /** Copper under parts that lie on it, and carry their heat into it. */
  pours: { x: number; y: number; w: number; d: number }[];
  /** The power stages' copper planes, under their areas. */
  planes: { x: number; y: number; w: number; d: number }[];
  /** The board's outline: the picture is cut to it (a round board, a ring). */
  outline?: Outline;
  dies: number;
}

export const newArt = (): Art => ({
  width: 0,
  depth: 0,
  holes: [],
  silk: [],
  pads: [],
  traces: [],
  pours: [],
  planes: [],
  dies: 0,
});

/** The colours of the board in the lit-bench direction: a warm near-black mask, copper a step up. */
const INK = {
  mask: "#302e26",
  pour: "#3a372d",
  pourEdge: "#575041",
  power: "#806b48",
  signal: "#8f8268",
  pad: "#c4bdab",
  via: "#8a8474",
  silk: "#d6d0c0",
  edge: "#8a8577",
};

/** A repeatable sequence in [0, 1): the same board every time it is drawn. */
function seq(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function line(g: CanvasRenderingContext2D, pts: [number, number][], width: number, colour: string): void {
  g.strokeStyle = colour;
  g.lineWidth = width;
  g.lineJoin = "round";
  g.lineCap = "round";
  g.beginPath();
  pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.stroke();
}

/** The fine signal traces a real board carries, routed in 45° runs between the rows. */
function fineTraces(g: CanvasRenderingContext2D, art: Art): void {
  const r = seq(7);
  for (let k = 0; k < 46; k++) {
    const x0 = 10 + r() * (art.width - 20);
    const y0 = 6 + r() * (art.depth - 12);
    const dx = (r() - 0.5) * 40;
    const run = 6 + r() * 14;
    line(
      g,
      [
        [x0, y0],
        [x0 + dx * 0.5, y0],
        [x0 + dx * 0.5 + Math.sign(dx) * run * 0.5, y0 - run * 0.5],
        [x0 + dx, y0 - run * 0.5],
      ],
      0.25,
      INK.signal,
    );
  }
}

/** Vias: in a stitching grid over the pours, and scattered where the signals change layer. */
function vias(g: CanvasRenderingContext2D, art: Art): void {
  const r = seq(11);
  const via = (x: number, y: number) => {
    g.strokeStyle = INK.via;
    g.lineWidth = 0.25;
    g.beginPath();
    g.arc(x, y, 0.45, 0, Math.PI * 2);
    g.stroke();
  };
  for (const p of art.planes)
    for (let x = p.x + 2; x < p.x + p.w - 1; x += 4) for (const y of [p.y - 1.5, p.y + p.d + 1.5]) via(x, y);
  const n = Math.round((art.width * art.depth) / 120);
  for (let k = 0; k < n; k++) via(4 + r() * (art.width - 8), 4 + r() * (art.depth - 8));
}

/** The board's top, drawn into a canvas `scale` pixels to the millimetre. */
export function drawArt(canvas: HTMLCanvasElement, art: Art, scale: number): void {
  canvas.width = Math.round(art.width * scale);
  canvas.height = Math.round(art.depth * scale);
  const g = canvas.getContext("2d");
  if (!g) return;
  // Drawn in the board's own axes, y up as seen from above, so nothing on it is mirrored.
  g.scale(scale, -scale);
  g.translate(0, -art.depth);
  outlinePath(g, art);
  g.clip("evenodd");
  g.fillStyle = INK.mask;
  g.fillRect(0, 0, art.width, art.depth);
  // The stages' copper planes, each edge a step lighter.
  g.fillStyle = INK.pour;
  g.strokeStyle = INK.pourEdge;
  g.lineWidth = 0.3;
  for (const p of art.planes) {
    g.fillRect(p.x, p.y, p.w, p.d);
    g.strokeRect(p.x, p.y, p.w, p.d);
  }
  g.fillStyle = INK.power;
  for (const p of art.pours) {
    g.fillRect(p.x, p.y, p.w, p.d);
    g.strokeRect(p.x, p.y, p.w, p.d);
  }
  for (const t of art.traces) line(g, t.points, t.width, t.kind === "power" ? INK.power : INK.signal);
  fineTraces(g, art);
  vias(g, art);
  g.fillStyle = INK.pad;
  for (const p of art.pads) {
    g.beginPath();
    g.arc(p.x, p.y, p.r, 0, Math.PI * 2);
    g.fill();
  }
  for (const [x, y] of art.holes) {
    g.strokeStyle = INK.pad;
    g.lineWidth = 0.8;
    g.beginPath();
    g.arc(x, y, 2.6, 0, Math.PI * 2);
    g.stroke();
  }
  g.fillStyle = INK.silk;
  g.font = '600 2.2px "Geist Mono", ui-monospace, monospace';
  // Designators read along the board's depth, upright as the camera sees the board.
  for (const s of art.silk) {
    g.save();
    g.translate(s.x, s.y);
    g.rotate(Math.PI / 2);
    g.scale(1, -1);
    g.fillText(s.text, 0, 0);
    g.restore();
  }
  g.strokeStyle = INK.edge;
  g.lineWidth = 1.2;
  outlinePath(g, art);
  g.stroke();
}

/** The board's outline as a path: its rectangle, or its disc with the ring's hole. */
function outlinePath(g: CanvasRenderingContext2D, art: Art): void {
  g.beginPath();
  const o = art.outline;
  if (!o || o.kind === "rect") {
    g.rect(0, 0, art.width, art.depth);
    return;
  }
  g.arc(o.r, o.r, o.r, 0, Math.PI * 2);
  if (o.hole > 0) {
    g.moveTo(o.r + o.hole, o.r);
    g.arc(o.r, o.r, o.hole, 0, Math.PI * 2);
  }
}
