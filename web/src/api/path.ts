// What the engine answers about the power path of a drive: its stages from the source to the
// shaft, and the DC link's own parts judged on the design's figures (service/path.py).

type Level = "ok" | "caution" | "undecided" | "fail";

/** One check on a part of the path: its level, what it is of, and the figure it rests on. */
export interface LinkCheck {
  level: Level;
  topic: string;
  message: string;
  field?: string | null;
}

/** One of the link's parts as judged: precharge, contactor or relay, fuse, sensing. */
export interface LinkBlock {
  id: "precharge" | "contactor" | "fuse" | "sensing";
  name: string;
  said: string;
  level: Level;
  figures: Record<string, number>;
  checks: LinkCheck[];
  assumed: string[];
}

/** One way a piece can be made (a rail's circuit, the link's kind of capacitor), beside the
 *  others: what it loses (W), the room it takes (m³), whether it is taken and whether proposed. */
export interface Beside {
  id: string;
  name: string;
  loss: number;
  volume: number;
  said: string;
  taken: boolean;
  proposed?: boolean;
  score?: number;
  /** How many parts it is built with. */
  parts?: number;
  /** False where this way fails a check on this design: it can be chosen, and says why. */
  passes?: boolean;
}

/** Something on the path judged as one: the link's bank of capacitors, the front end's
 *  inductor, a rail of the control supplies. */
export interface PathPiece {
  id?: string;
  name?: string;
  /** A rail's converter: buck, flyback, ldo, bootstrap or isolated. */
  kind?: string;
  /** A rail's voltage, and the current drawn from it (A). */
  v_out?: number;
  i_out?: number;
  said: string;
  level: Level;
  checks: LinkCheck[];
  /** A rail: what it loses (W), its efficiency, what it feeds and what it is built with. */
  loss?: number;
  efficiency?: number;
  feeds?: string[];
  parts?: { id: string; name: string; said: string; loss: number; volume: number }[];
  /** A rail: how it is made, and every way it can be made, the one taken first. */
  way?: string;
  beside?: Beside[];
  /** A rail: its figures (a buck's inductance in H and output capacitance in F among them). */
  figures?: Record<string, number>;
  /** A rail: why it is made the way it is, in a line. */
  why?: string;
  /** A rail: the user's own supply in its place, by their figures, judged with our checks. */
  own?: boolean;
  /** A switching rail: the builds its power stage could have, the one taken marked. */
  builds?: Build[];
  /** A rail whose power stage is built from parts chosen: its build and each part. */
  stage?: { build: string; parts: StagePart[] };
}

/** One way a rail's power stage can be built: what it loses, what the supplies then draw, and a
 *  line on what it is good and bad at here. */
export interface Build {
  id: string;
  name: string;
  taken: boolean;
  proposed: boolean;
  loss: number;
  drawn: number;
  level: Level;
  said: string;
}

/** A part of a rail's power stage: the one proposed (made up by rule) or the user's, with what
 *  it loses (W), what driving its gate takes, and its junction against its rating (°C). */
export interface StagePart {
  role: "switch" | "rectifier";
  name: string;
  proposed: boolean;
  diode: boolean;
  conduction: number;
  switching: number;
  gate: number;
  tj: number;
  tj_max: number;
  v_max: number;
}

/** One stage on the path, in the order the power meets them. */
export interface PathStage {
  id: "source" | "front_end" | "link" | "aux" | "inverter" | "motor";
  name: string;
  /** The source: what it is, said in a few words. */
  kind?: string;
  said?: string;
  /** The front end: the circuit, where one was chosen, its name and its inductor. */
  topology?: string | null;
  name_of?: string;
  inductor?: PathPiece;
  /** The stage's worst finding (link, front end, control supplies). */
  level?: Level;
  /** The inverter: its switching frequency, beside half of it and twice it. */
  at?: { name: string; f_sw: number; loss: number; volume: number; taken: boolean; parts: number }[];
  /** The link: its capacitance (F), its bank of capacitors and its parts. */
  capacitance?: number;
  bank?: PathPiece;
  blocks?: LinkBlock[];
  /** The control supplies: each rail, and what they lose together (W). */
  rails?: PathPiece[];
  loss?: number;
  /** The control supplies: what they take from the bus (W), and the order their rails come up in. */
  drawn?: number;
  sequence?: string[];
  /** The control supplies: how the high sides are driven. */
  gate?: "bootstrap" | "isolated";
  /** The inverter: the part that switches it. */
  part?: string;
}

export interface PathAnswer {
  stages: PathStage[];
  drawn: { i_rms: number; i_peak: number; from: string };
  /** Which of the link's parts common practice fits on this design. */
  link_usual: Record<LinkBlock["id"], boolean>;
  assumed: string[];
  level: Level;
  /** W lost in each stage at the point judged, the control supplies' with them. */
  losses?: Partial<Record<"front_end" | "link" | "supplies" | "inverter" | "motor", number>>;
  /** From the source to the shaft at that point; null where the shaft gives no power. Absent
   *  from an answer kept from before it was worked out. */
  efficiency?: number | null;
}
