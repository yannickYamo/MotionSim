// The lit bench's colours: graphite lines at rest, the brand's orange lit, its neon companions on
// the nets, and the states' own colours on a part that needs a change or is ruled out. A part in
// focus (a block of the design) is lit in the power neon and everything else steps back.

export const NEON = { power: "#ff4d1f", lit: "#ff714c", gate: "#3ff0d2", phase: "#b98cff" } as const;

/** Lines at rest: the product's outline in the second ink's graphite, its parts a step brighter. */
// A part deep inside the product (the car's pack under its floor) is quieter still, so the body reads first.
const REST: Record<string, string> = {
  shell: "#8f897b",
  board: "#8a8577",
  grid: "#7d786b",
  tub: "#6c675b",
  traction_pack: "#4d4a41",
  // The case's creases (a shoulder, a shut line, a rounded edge), a tier under its outline.
  crease: "#6c675b",
};

/** A part not drawn in yet (the board before the design): faint, so the product reads first. */
// A part judged to pass is drawn in the pass colour once the design is judged, so the verdict reads
// on the product too; caution in amber, fail in red.
const STATE: Record<string, string> = { ok: "#9bd67b", caution: "#ffc53d", fail: "#ff6b6b", ghost: "#3a3830" };

/** How far what steps back while a block is in focus goes towards the ground. */
const DIM_STEP = 0.35;

/** What lies outside a close-up of the board while a block on it is in focus: the ground's own
 *  colour, so nothing is cut at the frame's edge (the drum's ring, the case). */
export const OFF = "#141310";

/** The ties of a stack opened apart: the boards' own lit orange, so the gate's cyan is only ever
 *  a gate's signal and the stack reads as one board lifted into its layers. */
export const TIE = NEON.lit;

/** A cable at rest. */
export const CABLE = "#8a8476";

/** A part's fill: dark at rest, tinted through only where its stage needs a change or is ruled
 *  out. A part that passes keeps the neutral fill: a green body read as a verdict on its own. */
/** A lit part's fill in focus: the accent taken most of the way to the ground, under its outline. */
export const LIT_FILL = "#3b1c12";

export const FILL: Record<string, string> = { rest: "#1c1b16", ok: "#1c1b16", caution: "#3a2f10", fail: "#3d1717" };

/** A cable lit: the phases and the mains in violet, the DC in the brand's orange. */
export const cableInk = (kind: string): string => (kind === "phase" || kind === "ac" ? NEON.phase : NEON.power);

/** A line's weight in CSS pixels, in the hierarchy of an engineering drawing: the outline a part
 *  is read by heavy, its edges firm, its detail fine; the product's own outline the heaviest. */
export function weightOf(group: string, lod: number, tier = "edge"): number {
  if (tier === "fine") return LINE.fine;
  if (lod > 0) return LINE.close;
  if (group === "tub" || group === "traction_pack" || group === "crease") return tier === "sil" ? 1.4 : 1;
  if (group === "shell") return LINE.shell;
  if (tier === "sil") return LINE.sil;
  return group === "grid" ? 1.4 : LINE.edge;
}

/** The drawing's line tiers, as the design tokens' `strokes` group names them (drawing-*). */
export const LINE = { sil: 1.75, shell: 1.7, edge: 1.15, close: 0.85, fine: 0.7, fineInk: 0.62 } as const;

/** Detail at rest: a step under its part's own lines, so the part reads first and its detail
 *  after, as hatching does under an outline. */
const QUIET = LINE.fineInk;

/** A colour taken towards the ground by `k` (0 keeps it, 1 is the ground). */
function toward(hex: string, k: number): string {
  const n = parseInt(hex.slice(1), 16);
  const g = [0x14, 0x13, 0x10];
  const c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v, i) => Math.round(v + (g[i] - v) * k));
  return `#${c.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}

/** A line's colour by its tier: detail a step quieter than its part, at rest and lit alike. */
export const tierInk = (ink: string, tier = "edge"): string => (tier === "fine" ? toward(ink, 1 - QUIET) : ink);

/** A group's line colour: lit, by its state where it needs a change, else at rest. */
export function inkOf(group: string, state: string | null, near = false): string {
  // A board's parts off the focus keep their own ink: the detail inset reads the board in its
  // normal tiers round the lit part.
  if (state === "back") state = null;
  if (state === "focus") return NEON.power;
  // Stepped back, the product keeps its weight: its own ink a step towards the ground, never a ghost,
  // so the lit block leads by its colour and the rest still reads (as on the answer).
  if (state === "dim") return toward(REST[group] ?? "#b3ad9d", DIM_STEP);
  if (state === "off") return OFF;
  if (state === "lit") return NEON.lit;
  if (state && STATE[state]) return STATE[state];
  // Close to the board, the case steps back.
  if (near && (group === "shell" || group === "grid" || group === "crease")) return "#2b2924";
  return REST[group] ?? "#b3ad9d";
}
