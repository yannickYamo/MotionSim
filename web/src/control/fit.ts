// Which explorations fit this drive: its application, and how its products are controlled as
// the industry builds them (service: control/presets.py, PRACTICE). The engine says where an
// exploration cannot be run on the design; this table says where it is not worth asking for the
// load and the situation, from common practice, and why, in a line each. An application the
// table does not know keeps every exploration: there is no context to choose by.

/** The applications the page offers, as a line names them. */
const NAMES: Record<string, string> = {
  joint: "a robot joint",
  axis: "a positioning axis",
  vehicle: "a vehicle's drive",
  tool: "a power tool",
  drum: "a washer's direct drive",
  compressor: "a compressor",
  vacuum: "a vacuum cleaner",
  drone: "a drone's propulsion",
  ceiling_fan: "a ceiling fan",
  fan: "a pump or a fan",
  conveyor: "a conveyor",
};

/** What decides the fit, by application, as products of each are built and loaded. */
const SET = {
  // Built with no rotor sensor, for cost or sealed in a shell: an observer reads the rotor.
  sensorless: ["compressor", "vacuum", "drone", "ceiling_fan", "fan", "conveyor"],
  // Loaded at rest: started under load, or holding torque at standstill.
  loadedAtRest: ["compressor", "conveyor"],
  // Reverses through standstill under its observer.
  reverses: ["conveyor"],
  // Positioned: an arm or an axis on a shaft that twists and swings after a move.
  positioned: ["joint", "axis"],
  // A speed held against a load that steps.
  loadSteps: ["joint", "axis", "drum", "conveyor"],
  // Driven past its base speed, into field weakening.
  weakened: ["vehicle", "drum"],
  // A fast torque answer that pays for a model-based controller's computation.
  modelBased: ["vehicle", "joint", "axis"],
  // Holds torque at standstill or near a stall, or turns slowly under load.
  stalls: ["joint", "axis", "tool", "vehicle", "drum"],
  compressor: ["compressor"],
} as const;

type Feature = keyof typeof SET;

/** One exploration's rule: the feature it is asked for, and why it fits or does not. */
interface Rule {
  needs: Feature;
  fits: string;
  not: string;
}

const OBSERVER: Rule = {
  needs: "sensorless",
  fits: "it runs with no rotor sensor, so its observer carries the drive",
  not: "it reads its rotor with a sensor: there is no observer to weigh",
};
const PREDICTIVE: Rule = {
  needs: "modelBased",
  fits: "its fast torque answer can pay for a model-based controller",
  not: "its drive runs a PI current loop on a low-cost controller; a model-based one buys nothing its load asks",
};
const STALL: Rule = {
  needs: "stalls",
  fits: "it holds torque at standstill or turns slowly under load",
  not: "it never holds torque at rest: its junction does not sit on one phase",
};

const RULES: Record<string, Rule> = {
  observer_choice: OBSERVER,
  observer_discretisation: OBSERVER,
  sensorless_start: { ...OBSERVER, fits: "it has no rotor sensor, so it is started open loop" },
  mismatch_observer: OBSERVER,
  through_zero: {
    needs: "reverses",
    fits: "it reverses through standstill with no rotor sensor",
    not: "it never reverses through standstill on an observer",
  },
  injection_coupling: {
    needs: "loadedAtRest",
    fits: "it is started under load, where no back-EMF reads the rotor",
    not: "it is not loaded at rest, so the back-EMF observer takes over once it turns",
  },
  mpc_weight: PREDICTIVE,
  mpc_loss_weighting: PREDICTIVE,
  mpc_horizon: PREDICTIVE,
  predictive_vs_regulated: PREDICTIVE,
  delay_compensation: PREDICTIVE,
  mismatch_deadbeat: PREDICTIVE,
  mismatch_predictive: PREDICTIVE,
  load_rejection: {
    needs: "loadSteps",
    fits: "it holds a speed against a load that steps",
    not: "its load does not step against a held speed",
  },
  stiff_servo_notch: {
    needs: "positioned",
    fits: "it positions a load on a shaft that twists",
    not: "it positions nothing on a shaft that twists",
  },
  move_shaped: {
    needs: "positioned",
    fits: "it moves a load that swings after each move",
    not: "it makes no moves that leave a load swinging",
  },
  fw_by_voltage: {
    needs: "weakened",
    fits: "it runs past its base speed, into field weakening",
    not: "it is not driven past its base speed",
  },
  compressor_turn: {
    needs: "compressor",
    fits: "a compressor's torque swings through each turn",
    not: "only a compressor's torque swings so through each turn",
  },
  thermal_control: STALL,
  low_speed_hold: STALL,
};

/** Why a question every drive is asked fits, by its group: for those the table holds no rule for. */
const EVERY: Record<string, string> = {
  losses: "every drive pays its switching loss against its ripple",
  dynamics: "every drive's current loop is tuned against its carrier",
  sensing: "every drive reads its currents to close its loop",
  robustness: "every drive's figures drift from the ones its controller holds",
  thermal: "every drive's switches heat with what it asks",
};

/** The situation the fit is read from: the application, and whether its scheme reads no sensor. */
export interface Situation {
  application: string;
  /** The scheme recommended for the design runs on an observer, with no rotor sensor. */
  sensorless: boolean;
}

/** Whether an application has a feature. One the table does not know has none known. */
const has = (s: Situation, f: Feature): boolean =>
  f === "sensorless" && !(s.application in NAMES)
    ? s.sensorless
    : (SET[f] as readonly string[]).includes(s.application);

export interface Fit {
  fits: boolean;
  /** Fitted to this drive's own load and situation, not asked of every drive: listed first. */
  own?: boolean;
  /** Why it fits, or why not, in one line, the drive named where it is known. */
  why: string;
}

/** Whether an exploration fits this drive and situation, and why. The engine's own "does not
 *  apply" stands first; an application the table does not know keeps the rest. */
export function fitOf(x: { id: string; group?: string; applies: boolean; why_not: string | null }, s: Situation): Fit {
  if (!x.applies) return { fits: false, why: x.why_not ?? "it cannot be run on this design" };
  const rule = RULES[x.id];
  const known = s.application in NAMES;
  if (!rule) return { fits: true, why: EVERY[x.group ?? ""] ?? "every drive is asked it" };
  if (!known && rule.needs !== "sensorless") return { fits: true, why: `asked where ${rule.fits}` };
  const name = known ? NAMES[s.application] : "this drive";
  return has(s, rule.needs)
    ? { fits: true, own: true, why: `${name}: ${rule.fits}` }
    : { fits: false, why: `${name}: ${rule.not}` };
}
