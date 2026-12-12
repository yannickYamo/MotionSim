// The Controller block's state, for the verdict to agree with it: set by the page at its start
// (views/controllerask.ts controllerJudged), read where the verdict is said. Kept apart so that
// what says the verdict does not fetch the controller's questions, nor the lab behind them.

export interface ControllerJudged {
  level: "ok" | "caution" | "undecided";
  why: string;
}

export const judgedController: { now: () => ControllerJudged | null } = { now: () => null };
