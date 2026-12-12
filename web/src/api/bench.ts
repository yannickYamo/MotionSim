// The bench in the twin as the engine answers it (POST /api/bench/plan), its figures in SI.

/** One figure of a piece of bench equipment: shown in `shown`, `factor` to SI. */
export interface BenchFigure {
  name: string;
  label: string;
  value: number;
  unit: string;
  shown: string;
  factor: number;
  /** The user's own, not the proposal's. */
  given: boolean;
}
export interface BenchItem {
  id: string;
  kind: string;
  name: string;
  use: string;
  figures: BenchFigure[];
}
/** A test's predicted trace: the ideal, as the scope shows it, and its band. */
export interface BenchTrace {
  quantity: string;
  unit: string;
  band_from: string;
  t: number[];
  ideal: number[];
  scope_t: number[];
  scope: number[];
  low_t: number[];
  low: number[];
  high_t: number[];
  high: number[];
  ideal_peak: number;
  scope_peak: number;
  hidden?: number;
  hides?: boolean;
}
export interface BenchStop {
  instrument: string;
  measure: string;
  limit: number;
  unit: string;
  said: string;
}
/** A test the twin fails on this bench: the figure, and the setting that clears it. */
export interface BenchFail {
  test: string;
  item: string;
  figure: string;
  have: number;
  needed: number;
  said: string;
  fix: string;
  set: Record<string, number> | null;
}
export interface BenchPoint {
  rpm: number;
  torque: number;
  efficiency: number;
  low: number;
  high: number;
}
export interface BenchTest {
  id: string;
  stage: string;
  title: string;
  mode: { id: string | null; said: string };
  setup: { equipment: string[]; settings: string[]; connections: string[] };
  trace: BenchTrace | null;
  points: BenchPoint[];
  stops: BenchStop[];
  fails: BenchFail[];
  /** Why the twin could not run it on this design: it is neither passed nor failed. */
  untwinned?: string;
}
export interface BenchPlan {
  equipment: BenchItem[];
  tests: BenchTest[];
  fails: BenchFail[];
  lead: string;
  note: string;
}
export interface BenchScript {
  name: string;
  text: string;
  fails: BenchFail[];
}
