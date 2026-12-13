// What each part of the power path opens under its block: the few inputs that matter for it,
// each said to be proposed or entered (an entered figure is held until its box is emptied,
// D324), the place its whole set-up lives, and its state once the path is worked out. The
// link's parts and the control lab have their own places (path.ts, the lab).

import { NotWorkedOut, Refused } from "../api";
import type { Candidate, Check, PathStage } from "../api";
import { escape, sentence } from "../format";
import { icon } from "../icons";
import { motorSet } from "../drive";
import { MOTOR, SUPPLY } from "../steps";
import { app, focused, res, underTest } from "../store";
import { controlStatus } from "../control/entry";
import { frontSwitches } from "../stageparts";
import { field } from "./html";
import { frontEndPresses } from "./frontend";
import { supplyFields } from "./supply";
import { supplyRails } from "./supplyrails";

/** Whether a figure of the supply or the point is the user's own, for the kind of motor on the page. */
const ownPoint = (key: string): boolean => key in (app.state.pointOf[app.state.kind] ?? {});

/** What a box of a part's set-up says first: whose figure it holds. */
const whose = (own: boolean, proposed: string): string => (own ? "Entered, held." : `Proposed ${proposed}.`);

/** The press to the whole of a part's set-up, on its own step. */
const more = (step: number, words: string): string =>
  `<p class="door-more"><button type="button" class="link" data-step="${step}">${escape(words)}` +
  `${icon("arrow-right")}</button></p>`;

/** The source: what the stage runs from and at what voltage, as the supply step asks it. */
function sourceSetup(): string {
  const { state } = app;
  const kind = state.supplyOwn ? "What it runs from is your choice." : "What it runs from is proposed for the part.";
  const volts = state.supply === "mains" ? !!state.conditions.link_own : ownPoint("v_dc");
  const said = `${kind} ${volts ? "Its voltage is entered, held." : "Its voltage is proposed."}`;
  return (
    `<p class="small door-said">${escape(said)}</p>` +
    `<div class="fields">${supplyFields(state.conditions)}</div>${more(SUPPLY, "The supply and design point")}`
  );
}

/** The motor: what it has to hold, and its own figures one press away. */
function motorSetup(): string {
  const { state, setup } = app;
  const c = state.conditions;
  const name = setup.motors[state.kind]?.label ?? state.kind;
  const figures = motorSet(state) ? "its figures are yours" : "its figures are proposed, sized to the part";
  const speed = field("conditions.rpm", "Speed", c.rpm, "rpm", whose(ownPoint("rpm"), "for the application"));
  const torque = field(
    "conditions.torque",
    "Torque",
    c.torque,
    "N·m",
    whose(ownPoint("torque"), "for the application"),
  );
  return (
    `<p class="small door-said">${escape(`${name}: ${figures}. The hardest point it has to hold:`)}</p>` +
    `<div class="fields">${speed}${torque}</div>${more(MOTOR, "The motor's figures")}`
  );
}

/** The inverter: its part, how fast it switches and how many parts share a switch, then its
 *  frequency against what it costs (`chart`). */
function inverterSetup(chart: string): string {
  const c = app.state.conditions;
  // The part is named once, by its own card above these figures (D402).
  const help = `${whose(ownPoint("f_khz"), "for the part")} Above 20 kHz is inaudible. Lower loses less.`;
  const frequency = field("conditions.f_khz", "Switching frequency", c.f_khz, "kHz", help);
  const parallel = field(
    "conditions.parallel",
    "Devices in parallel",
    c.parallel,
    "a switch",
    "1 unless several share a switch.",
  );
  return `<div class="fields">${frequency}${parallel}</div>${chart}`;
}

/** The front end: its circuits and their chart, and its part where its circuit switches. */
function frontSetup(): string {
  const part = frontSwitches()
    ? `<p class="small door-said"><button type="button" class="link" data-parts-stage="front_end">` +
      `Its part${icon("arrow-right")}</button></p>`
    : "";
  return `${frontEndPresses()}${part}`;
}

/** The set-up a part opens, where it has one here: the link's is the path's own (path.ts). */
export function setupOf(s: PathStage, chart: string): string {
  if (s.id === "source") return sourceSetup();
  if (s.id === "motor") return motorSetup();
  if (s.id === "inverter") return inverterSetup(chart);
  if (s.id === "front_end") return frontSetup();
  if (s.id === "aux") return supplyRails(s);
  return "";
}

/** A part's state on the line: its tone, its word and why, in the answer's one vocabulary. */
export interface PartState {
  /** "soon": checked at the design point only; its verdict waits on the motion, run with the answer. */
  tone: "ok" | "caution" | "fail" | "undecided" | "soon";
  word: string;
  why: string;
}

const WORD: Record<Exclude<PartState["tone"], "soon">, string> = {
  ok: "Passes",
  caution: "Needs a change",
  fail: "Ruled out",
  undecided: "Undecided",
};

type Said = { level: string; message: string };

/** The worst of a part's findings: what its state is said with. */
function worstOf(checks: Said[]): Said | undefined {
  const rank = ["ok", "undecided", "caution", "fail"];
  return [...checks].sort((x, y) => rank.indexOf(y.level) - rank.indexOf(x.level))[0];
}

/** The findings a stage of the path is judged on: the link's parts and bank, the front end's
 *  inductor, the supplies' rails. */
function checksOf(s: PathStage): Said[] {
  if (s.id === "link") return [...(s.blocks ?? []).flatMap((b) => b.checks), ...(s.bank?.checks ?? [])];
  if (s.id === "front_end") return s.inductor?.checks ?? [];
  if (s.id === "aux") return (s.rails ?? []).flatMap((r) => r.checks);
  return [];
}

/** Why a stage is where it is: its worst finding, or that it holds. */
function whyOf(level: string, worst: Said | undefined, holds: string): string {
  if (level === "ok" || !worst || worst.level === "ok") return holds;
  return sentence(worst.message);
}

/** The checks that are the motor's own, by topic: whether it follows the motion (its reach), the
 *  ripple its inductance leaves on its current, and its back-EMF against the supply on a trip.
 *  Every other check of the part's (its current, voltage, junction temperature) is the switch's. */
const MOTOR_TOPICS: ReadonlySet<string> = new Set(["motion", "ripple", "trip"]);

/** The part under test as judged at the design point, where it is the one on the drawing. */
export function judgedPart(): Candidate | null {
  const c = res.proposal?.candidates.find((x) => x.id === underTest());
  return c?.result && c.id === focused()?.id ? c : null;
}

/** The motion as followed for the part on the drawing: its checks, its refusal, or nothing yet. */
function motionOf(): { checks: Check[]; refused: string | null } | null {
  const cycle = res.cycle;
  if (!cycle || cycle instanceof NotWorkedOut) return null;
  if (cycle instanceof Refused) return { checks: [], refused: cycle.reason };
  return { checks: cycle.checks, refused: null };
}

/** A block whose check waits on the motion never says "Passes" before that run (D409): it says what
 *  has been checked so far, in quiet ink, and that the answer runs the motion. */
const soFar = (word: string, why = ""): PartState => ({
  tone: "soon",
  word,
  why: `${why}${why ? " " : ""}The motion is run with the answer.`,
});

/** A block's state from its own checks at the design point, a fail over the motion making it fail. */
function ownState(point: Check[], motion: Check[], holds: string): PartState {
  const failed = motion.find((x) => x.level === "fail");
  const worst = failed ?? worstOf(point);
  const tone = (failed ? "fail" : (worstOf(point)?.level ?? "ok")) as keyof typeof WORD;
  const why = tone === "ok" ? holds : sentence(`${failed ? "over the motion: " : ""}${worst?.message ?? ""}`);
  return { tone, word: WORD[tone], why };
}

/** The switch's state, said alike by its door and by its chip on the drawing (model/input.ts):
 *  its part's own checks at the design point (its current, voltage and junction temperature), and
 *  through the motion once the answer has followed it. The motor's checks are the motor's. */
export function inverterState(): PartState | null {
  const c = judgedPart();
  if (!c) return null;
  const own = (x: Check) => !MOTOR_TOPICS.has(x.topic);
  const motion = (motionOf()?.checks ?? []).filter(own);
  // A part the engine could not run through (no stable temperature) fails on its problem.
  if (c.level === "fail" && c.problem && !c.checks.some((x) => x.level === "fail"))
    return { tone: "fail", word: WORD.fail, why: sentence(c.problem) };
  const st = ownState(c.checks.filter(own), motion, "Its part holds the design point and the motion.");
  if (!motionOf() && st.tone === "ok") return soFar("Holds at the design point");
  const noted = st.tone === "ok" ? motion.find((x) => x.level === "caution") : undefined;
  return noted ? { tone: "caution", word: WORD.ok, why: sentence(`over the motion: ${noted.message}`) } : st;
}

/** The motor's state, from its own checks: it reaches the design point (the part is judged there
 *  at all), its current's ripple and its back-EMF on a trip, and whether it follows the motion once
 *  the answer has followed it. A caution over the motion keeps the word, as the answer's does, and
 *  is said as why. Null while the design point is worked out: its line is held, never Undecided. */
export function motorState(): PartState | null {
  const c = judgedPart();
  if (!c) return null;
  const motion = motionOf();
  if (motion?.refused) return { tone: "fail", word: WORD.fail, why: sentence(motion.refused) };
  const mine = (motion?.checks ?? []).filter((x) => MOTOR_TOPICS.has(x.topic));
  const st = ownState(
    c.checks.filter((x) => MOTOR_TOPICS.has(x.topic)),
    mine,
    "It follows the motion.",
  );
  if (!motion && st.tone === "ok") return soFar("Reaches the design point");
  const noted = st.tone === "ok" ? mine.find((x) => x.level !== "ok") : undefined;
  // A caution over the motion is a design action: the block's tone says it as the answer's count does,
  // its word still the answer's "Passes".
  return noted ? { tone: "caution", word: WORD.ok, why: sentence(`over the motion: ${noted.message}`) } : st;
}

/** The control's state: proposed for the motor's kind, a decision, so it passes; chosen for this
 *  design once the lab has chosen. Where the answer's motion was not followed, said so. Null until
 *  the design is worked out: its line is held like the others'. */
export function controlState(judged: boolean): PartState | null {
  if (!judged) return null;
  const motion = motionOf();
  const lost = motion?.refused ?? motion?.checks.find((x) => x.topic === "motion" && x.level === "fail")?.message;
  if (lost) return { tone: "caution", word: WORD.caution, why: "The motion is not followed: tune it in the lab." };
  const ready = controlStatus().state === "ready";
  if (!motion) return soFar(ready ? "Chosen for this design" : "Proposed for this motor", "Tune it in the lab.");
  const why = ready ? "Chosen for this design." : "Proposed for this motor: tune it in the lab.";
  return { tone: "ok", word: WORD.ok, why };
}

/** A stage's state on the path step, once the path is worked out; none for the source, which
 *  nothing judges on its own. */
export function stateOf(s: PathStage): PartState | null {
  if (s.id === "inverter") return inverterState();
  if (s.id === "motor") return motorState();
  const level = s.level;
  if (!level || !WORD[level]) return null;
  const holds = s.id === "link" ? "Its parts hold." : s.id === "aux" ? "Every rail holds." : "It holds.";
  return { tone: level, word: WORD[level], why: whyOf(level, worstOf(checksOf(s)), holds) };
}
