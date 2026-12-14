// The control supplies as the user may make them their own: a supply of theirs in a rail's place
// (a bought-in one, or a rail the product already has), given by a few figures, and the logic
// rail at a voltage of theirs. Kept as typed; sent to the engine only once whole, and only for
// the rail where "A bought-in supply" is taken. The engine judges them with its own checks
// (power/auxown.py). And a switching rail's power stage built from parts of their choosing: its
// build, its switch and what rectifies beside it (power/auxstage.py).

/** The rails a supply of the user's own can stand in for, by the engine's names. */
export const OWN_RAILS = ["flyback", "gate_rail", "rail_5", "rail_coil", "rail_33"] as const;
export type OwnRail = (typeof OWN_RAILS)[number];

/** A supply's figures as typed: V out, A rated, efficiency in %, its input range (V) and the
 *  voltage it starts from. `use`: "A bought-in supply" is taken for its rail. */
export interface OwnSupply {
  use: boolean;
  v_out: string;
  amps: string;
  efficiency_pct: string;
  v_in_min: string;
  v_in_max: string;
  start: string;
}

/** The rails whose power stage can be built from parts chosen: the flyback and the bucks. */
export const STAGE_RAILS = ["flyback", "gate_rail", "rail_5", "rail_coil"] as const;
export type StageRail = (typeof STAGE_RAILS)[number];
export const isStageRail = (rail: string): rail is StageRail => (STAGE_RAILS as readonly string[]).includes(rail);

/** A diode's figures as typed, in its datasheet's units (V, A, V, K/W, nC). */
export const DIODE_KEYS = ["v_rated", "i_rated", "v_f", "rth_jc", "q_rr"] as const;
export type DiodeFigures = Record<(typeof DIODE_KEYS)[number], string>;

/** A rail's power stage as chosen: its build ("" the integrated converter), its switch and its
 *  synchronous MOSFET by the part's id ("" the one proposed), and a diode of the user's own by
 *  its figures where `diodeOwn`. */
export interface StageParts {
  build: "" | "diode" | "sync";
  switch: string;
  rectifier: string;
  diodeOwn: boolean;
  diode: DiodeFigures;
}

/** What the user made their own of the control supplies: the logic rail's voltage (empty: 3.3 V),
 *  a supply of theirs for each rail, and each switching rail's power stage. */
export interface RailOwn {
  logic_v: string;
  supply: Record<OwnRail, OwnSupply>;
  parts: Record<StageRail, StageParts>;
}

export const OWN_KEYS = ["v_out", "amps", "efficiency_pct", "v_in_min", "v_in_max", "start"] as const;

export const freshOwnSupply = (): OwnSupply => ({
  use: false,
  v_out: "",
  amps: "",
  efficiency_pct: "",
  v_in_min: "",
  v_in_max: "",
  start: "",
});

export const freshStageParts = (): StageParts => ({
  build: "",
  switch: "",
  rectifier: "",
  diodeOwn: false,
  diode: { v_rated: "", i_rated: "", v_f: "", rth_jc: "", q_rr: "" },
});

export function freshRailOwn(): RailOwn {
  const supply = Object.fromEntries(OWN_RAILS.map((r) => [r, freshOwnSupply()])) as Record<OwnRail, OwnSupply>;
  const parts = Object.fromEntries(STAGE_RAILS.map((r) => [r, freshStageParts()])) as Record<StageRail, StageParts>;
  return { logic_v: "", supply, parts };
}

/** A figure as typed, as a number: nothing where the box is empty or not a positive number. */
const figure = (text: string): number | undefined => {
  const v = text.trim() === "" ? NaN : Number(text);
  return Number.isFinite(v) && v > 0 ? v : undefined;
};

/** The logic rail's voltage as typed, where it is one the engine takes (1.2 to 5 V). */
export function logicVolts(own: RailOwn): number | undefined {
  const v = figure(own.logic_v);
  return v !== undefined && v >= 1.2 && v <= 5 ? v : undefined;
}

/** What is still missing before a supply can be judged, in words; "" once it is whole. */
export function missingOf(s: OwnSupply): string {
  const within = (text: string, lo: number, hi: number) => {
    const v = figure(text);
    return v !== undefined && v >= lo && v <= hi;
  };
  const lack = [
    within(s.v_out, 0.5, 100) ? "" : "the voltage it gives (0.5 to 100 V)",
    within(s.amps, 0.001, 100) ? "" : "the current it is rated for (up to 100 A)",
    within(s.efficiency_pct, 30, 100) ? "" : "its efficiency (30 to 100 %)",
  ].filter(Boolean);
  const range = [figure(s.v_in_min), figure(s.v_in_max)].filter((v) => v !== undefined).length;
  if (range === 1) lack.push("both ends of its input range (or neither, for a rail the product already has)");
  if (!lack.length) return "";
  return lack.length === 1 ? lack[0] : `${lack.slice(0, -1).join(", ")} and ${lack[lack.length - 1]}`;
}

/** A supply as the engine takes it, once whole; nothing before. */
export function ownAsked(s: OwnSupply): Record<string, number> | undefined {
  if (!s.use || missingOf(s)) return undefined;
  const asked: Record<string, number> = {
    v_out: figure(s.v_out)!,
    amps: figure(s.amps)!,
    efficiency: figure(s.efficiency_pct)! / 100,
  };
  const lo = figure(s.v_in_min);
  const hi = figure(s.v_in_max);
  if (lo !== undefined && hi !== undefined) Object.assign(asked, { v_in_min: lo, v_in_max: hi });
  const start = figure(s.start);
  if (start !== undefined) asked.start = start;
  return asked;
}

/** Whether a rail's supply is the user's own in force: taken, and whole. */
export const ownInForce = (own: RailOwn, rail: string): boolean =>
  (OWN_RAILS as readonly string[]).includes(rail) && ownAsked(own.supply[rail as OwnRail]) !== undefined;

/** Whether "A bought-in supply" is taken for a rail, whole or not yet. */
export const ownTaken = (own: RailOwn, rail: string): boolean =>
  (OWN_RAILS as readonly string[]).includes(rail) && own.supply[rail as OwnRail].use;

/** What the user made their own, as the engine's supplies take it: by rail, its own supply or
 *  the logic rail's voltage. */
export function ownInDesign(
  own: RailOwn | undefined,
): Record<string, { own?: Record<string, number>; volts?: number }> {
  const asked: Record<string, { own?: Record<string, number>; volts?: number }> = {};
  if (!own) return asked;
  for (const rail of OWN_RAILS) {
    const mine = ownAsked(own.supply[rail]);
    if (mine) asked[rail] = { own: mine };
  }
  const volts = logicVolts(own);
  if (volts !== undefined && !asked.rail_33) asked.rail_33 = { volts };
  return asked;
}

/** What a diode of the user's own still lacks, in words; "" once it can be judged. */
export function diodeMissing(d: DiodeFigures): string {
  const lack = [
    figure(d.v_rated) ? "" : "its voltage rating",
    figure(d.i_rated) ? "" : "its current rating",
    figure(d.v_f) ? "" : "its forward voltage",
    figure(d.rth_jc) ? "" : "its junction-to-case resistance",
  ].filter(Boolean);
  return lack.length < 2 ? (lack[0] ?? "") : `${lack.slice(0, -1).join(", ")} and ${lack[lack.length - 1]}`;
}

type PartAsked = string | Record<string, number>;
export interface StageAsked {
  build: string;
  switch?: PartAsked;
  rectifier?: PartAsked;
}

/** A rail's power stage as the engine takes it: nothing for the integrated converter; a part not
 *  chosen, or a diode not yet whole, is left to the one proposed. */
export function stageAsked(p: StageParts): StageAsked | undefined {
  if (!p.build) return undefined;
  const asked: StageAsked = { build: p.build };
  if (p.switch) asked.switch = p.switch;
  if (p.build === "sync" && p.rectifier) asked.rectifier = p.rectifier;
  if (p.build === "diode" && p.diodeOwn && !diodeMissing(p.diode)) {
    const d = Object.entries(p.diode).map(([k, v]) => [k, figure(v)] as const);
    asked.rectifier = Object.fromEntries(d.filter(([, v]) => v !== undefined)) as Record<string, number>;
  }
  return asked;
}

/** The parts' ids under the names they have now, and without those the page no longer holds. */
export function partsRenamed(own: RailOwn, keep: (id: string) => string): RailOwn {
  const kept = (p: StageParts): StageParts => ({ ...p, switch: keep(p.switch), rectifier: keep(p.rectifier) });
  const parts = Object.fromEntries(STAGE_RAILS.map((r) => [r, kept(own.parts[r])])) as Record<StageRail, StageParts>;
  return { ...own, parts };
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/** What was kept of it: text for each known rail and figure, and whether it was taken; anything
 *  else, or nothing (a page kept before it existed), is a fresh start. */
export function railOwnOf(saved: unknown): RailOwn {
  const kept = freshRailOwn();
  if (!isRecord(saved)) return kept;
  if (typeof saved.logic_v === "string") kept.logic_v = saved.logic_v.slice(0, 20);
  const supply = isRecord(saved.supply) ? saved.supply : {};
  for (const rail of OWN_RAILS) {
    const was = supply[rail];
    if (!isRecord(was)) continue;
    kept.supply[rail].use = was.use === true;
    for (const k of OWN_KEYS) if (typeof was[k] === "string") kept.supply[rail][k] = was[k].slice(0, 20);
  }
  const parts = isRecord(saved.parts) ? saved.parts : {};
  for (const rail of STAGE_RAILS) if (isRecord(parts[rail])) stagePartsOf(parts[rail], kept.parts[rail]);
  return kept;
}

/** A rail's kept power stage, read into `mine`: its build, its parts' ids, its diode's figures. */
function stagePartsOf(was: Record<string, unknown>, mine: StageParts): void {
  if (was.build === "diode" || was.build === "sync") mine.build = was.build;
  if (typeof was.switch === "string") mine.switch = was.switch.slice(0, 200);
  if (typeof was.rectifier === "string") mine.rectifier = was.rectifier.slice(0, 200);
  mine.diodeOwn = was.diodeOwn === true;
  const diode = isRecord(was.diode) ? was.diode : {};
  for (const k of DIODE_KEYS) if (typeof diode[k] === "string") mine.diode[k] = diode[k].slice(0, 20);
}
