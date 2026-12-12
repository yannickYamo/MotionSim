// The controller a design runs on, as the page keeps it and sends it: absent (or the made-up one)
// is the made-up controller the step is measured on, and every request is then today's to the
// letter; a family of the library by its id; or the user's own figures, typed or read from a
// datasheet with each figure's source (service/controller.py, control/mcu.py).

export const MADE_UP = "made_up";
/** The made-up controller's faster class, proposed where the measured one's step leaves no margin. */
export const MADE_UP_FAST = "made_up_fast";
export const OWN = "own";

/** The classes of core the engine scales the step to (control/mcu.py CORES), as a person names them. */
export const CORES: [string, string][] = [
  ["m4", "Arm Cortex-M4"],
  ["m33", "Arm Cortex-M33"],
  ["m7", "Arm Cortex-M7"],
  ["m0p", "Arm Cortex-M0 / M0+"],
  ["rv32", "32-bit RISC-V"],
  ["lx7", "Xtensa LX7"],
  ["c28", "C28x control DSP"],
  ["dsc16", "16-bit DSC"],
  ["avr8", "8-bit AVR"],
];
export const FPUS = ["single", "double", "none"] as const;
export type Fpu = (typeof FPUS)[number];

/** Where a figure read from a datasheet came from. */
export interface Source {
  page: number;
  line: string;
}

/** The user's own controller: its figures, and where each read one came from. */
export interface ControllerRead {
  name?: string;
  core: string;
  fpu: Fpu;
  clock_mhz: number;
  pwm_ns?: number;
  adc_bits?: number;
  adc_msps?: number;
  /** Read from a datasheet: its file's name, and each figure's page and line. */
  file?: string;
  sources?: Record<string, Source>;
}

export interface ControllerChoice {
  family: string;
  own?: ControllerRead;
}

const NUMBERS = ["clock_mhz", "pwm_ns", "adc_bits", "adc_msps"] as const;
const MOST_TEXT = 200;

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown, most = MOST_TEXT): string | undefined =>
  typeof v === "string" && v.length <= most ? v : undefined;
const finite = (v: unknown): number | undefined => (typeof v === "number" && Number.isFinite(v) ? v : undefined);

function sourcesOf(v: unknown): Record<string, Source> | undefined {
  if (!isRecord(v)) return undefined;
  const kept = Object.entries(v).flatMap(([k, s]) =>
    /^[a-z_]{1,20}$/.test(k) && isRecord(s) && finite(s.page) !== undefined && text(s.line) !== undefined
      ? [[k, { page: s.page as number, line: s.line as string }] as const]
      : [],
  );
  return kept.length ? Object.fromEntries(kept) : undefined;
}

/** The user's own figures as kept: a known core and a clock, or nothing. */
function ownOf(v: unknown): ControllerRead | null {
  if (!isRecord(v) || !CORES.some(([id]) => id === v.core)) return null;
  const clock = finite(v.clock_mhz);
  if (clock === undefined || clock <= 0) return null;
  const own: ControllerRead = {
    core: v.core as string,
    fpu: FPUS.includes(v.fpu as Fpu) ? (v.fpu as Fpu) : "single",
    clock_mhz: clock,
  };
  for (const k of NUMBERS) if (finite(v[k]) !== undefined) own[k] = v[k] as number;
  const name = text(v.name, 64);
  if (name) own.name = name;
  const file = text(v.file, 120);
  if (file) own.file = file;
  const sources = sourcesOf(v.sources);
  if (sources) own.sources = sources;
  return own;
}

/** The controller as kept, held to its shape: undefined where none was chosen, or what was kept
 *  cannot be one (the made-up controller, as a first visit has it). */
export function controllerOf(saved: unknown): ControllerChoice | undefined {
  if (!isRecord(saved) || typeof saved.family !== "string" || !/^[a-z0-9_-]{1,40}$/.test(saved.family))
    return undefined;
  if (saved.family === MADE_UP) return undefined;
  if (saved.family !== OWN) return { family: saved.family };
  const own = ownOf(saved.own);
  return own ? { family: OWN, own } : undefined;
}

/** The controller as a request carries it: nothing for the made-up one, so that the request is
 *  today's; the family by its id; the user's figures without their sources. */
export function controllerAsked(state: { controller?: ControllerChoice }): Record<string, unknown> | null {
  const c = state.controller;
  if (!c || c.family === MADE_UP) return null;
  if (c.family !== OWN || !c.own) return c.family === OWN ? null : { family: c.family };
  const { name, core, fpu, clock_mhz, pwm_ns, adc_bits, adc_msps } = c.own;
  const own = Object.fromEntries(
    Object.entries({ name, core, fpu, clock_mhz, pwm_ns, adc_bits, adc_msps }).filter(([, v]) => v !== undefined),
  );
  return { family: OWN, own };
}

/** Whether the design is proposed the made-up controller's faster class (its answer says so). */
export const proposal = { fast: false };

/** The controller as the lab's requests carry it: the one chosen, else the faster class where it is
 *  the proposal kept, so that the verdict judges the step on the controller the design is proposed. */
export function controllerSent(state: { controller?: ControllerChoice }): Record<string, unknown> | null {
  const asked = controllerAsked(state);
  if (asked) return asked;
  const c = state.controller;
  return (!c || c.family === MADE_UP) && proposal.fast ? { family: MADE_UP_FAST } : null;
}
