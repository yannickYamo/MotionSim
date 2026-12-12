// What POST /api/board sends back, as the page uses it: the legs found on a board, what else
// could have been taken for the loop, and the six figures of a layout file, each with the
// range it is believed in and what it rests on.

/** One figure: a value in its unit with the range it is believed in, or all three null where
 *  it could not be worked out, and then `rests_on` opens with why. */
export type BoardFigure = {
  value: number | null;
  low: number | null;
  high: number | null;
  unit: string;
  /** A share of the value is the usual of a kind of part, not read from the board. */
  assumed?: boolean;
  rests_on: string[];
  /** The loop inductance alone: its shares on the board and in the packages. */
  parts?: { board_nh?: number; package_nh?: number };
};

/** The six figures, by the names a layout file gives them. */
export const FIGURES = ["l_loop_nh", "l_cs_nh", "l_gate_nh", "r_loop_mohm", "c_dc_uf", "esl_nh"] as const;
export type FigureName = (typeof FIGURES)[number];

/** One leg found on the board, or chosen: its switches and the capacitors taken for its loop. */
export type Bridge = {
  leg: string;
  switch_node: string;
  high_side: string[];
  low_side: string[];
  capacitors: string[];
  series?: string[];
  figures?: Partial<Record<FigureName, BoardFigure>>;
};

export type BoardRead = {
  format?: string;
  name: string;
  stackup?: { assumed?: boolean; said?: string };
  nets?: { count?: number; dc_plus?: string; dc_minus?: string };
  parts?: number;
  bridges: Bridge[];
  candidates: {
    /** The pairs of nets that could be the supply, the likeliest first. */
    rails?: { dc_plus: string; dc_minus: string; capacitors?: number; legs?: number }[];
    switch_nodes?: string[];
    switches?: string[];
    capacitors?: { ref: string; value?: string }[];
    /** For each leg, by its switch node, the switches that fit each of its sides. */
    high_side?: Record<string, string[]>;
    low_side?: Record<string, string[]>;
  };
  /** The leg `figures` and `layout` are of. */
  taken?: string;
  figures: Partial<Record<FigureName, BoardFigure>>;
  /** The text of a layout file, as the switching event takes it. */
  layout: string;
  warnings: string[];
  /** What the board holds for each block, its thermal path and its drawing (board/blocks.py). */
  recognised?: Recognised;
};

/** The blocks a board can give: what was found for each, by the board's own names. */
export type BoardBlock = "switch" | "budget" | "front_end" | "supply" | "controller";

export type FoundBlock = {
  found: boolean;
  refs: string[];
  said: string;
  /** The switch: its legs, the switches in parallel a side, the drive and the shunts. */
  legs?: number;
  parallel?: number;
  drivers?: string[];
  shunts?: string[];
  drive_said?: string;
  shunts_said?: string;
  /** The budget: the link's capacitance and the capacitors' rating. */
  c_link_uf?: number | null;
  v_rating?: number | null;
  /** The front end: its circuit, as the front end's topologies name it. */
  circuit?: string;
  /** The controller: its family in the MCU library, or null, and its value as written. */
  family?: string | null;
  family_name?: string | null;
  value?: string;
};

/** A part of the board's drawing, mm from the outline's corner, with the block it lights. */
export type DrawnPart = {
  ref: string;
  x: number;
  y: number;
  w: number;
  d: number;
  kind: "switch" | "can" | "ic" | "magnetic" | "connector" | "small";
  bottom: boolean;
  block: BoardBlock | "";
};

export type Recognised = {
  blocks: Record<BoardBlock, FoundBlock>;
  proposed: string[];
  /** V, the switches' rating as their values name it. */
  v_class: number | null;
  thermal: { board_cm2: number; copper_cm2: number | null; rests_on: string[] };
  drawing: {
    outline: { w: number; d: number };
    parts: DrawnPart[];
    tracks: [number, number, number, number, number][];
    pours: [number, number, number, number][];
  };
};

/** What is taken in place of what the reader guessed, as the route's "choose" holds it. */
export type Choose = {
  dc_plus?: string;
  dc_minus?: string;
  switch_nodes?: string[];
  leg?: string;
  high_side?: string[];
  low_side?: string[];
  capacitors?: string[];
};
