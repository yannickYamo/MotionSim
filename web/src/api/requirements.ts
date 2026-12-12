// What an application must do, as the engine says it: three to five requirements in the
// product's own words, each proposed for its class with its unit, its bounds and why.

/** One requirement. `key` is how a request names it: "<application>.<id>". */
export interface Requirement {
  id: string;
  key: string;
  label: string;
  unit: string;
  proposed: number;
  /** Its value now: the one entered, else the proposal (a unit's: its file's reading). */
  value: number;
  entered: boolean;
  low: number;
  high: number;
  why: string;
  /** What it moves: "load", "supply" (the cells or the mains the motor is wound for), or a
   *  unit file's field, "<section>.<key>". */
  moves: string;
}

/** POST /api/requirements. A unit's comes back as its file with the requirements written in. */
export interface RequirementsAnswer {
  application: string;
  label: string;
  requirements: Requirement[];
  unit?: Record<string, unknown>;
}
