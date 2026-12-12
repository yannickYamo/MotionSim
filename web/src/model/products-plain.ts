// The drive of an application with no product of its own, in millimetres: a plain industrial
// drive on its heat sink, the board under its cover, and the motor it turns beside it.

import { Builder } from "./build";
import { caseOf } from "./product";
import type { ProductSpec } from "./product";
import { rowForm } from "./forms";
import { motorOf, proportions } from "./motors";
import type { MotorShape } from "./motors";
import { PLAIN_DRIVE as DRIVE } from "./assets/plain-drive";

/** A product we have no drawing of its own for: its drive and its motor. On the flat drawing, the
 *  drive as a plain case with the motor beside the board in it. */
export function plainCase(b: Builder, m: MotorShape | null): ProductSpec {
  const [W, D, H] = [420, 320, 260];
  b.in("shell", 0);
  caseOf(b, [0, 0, 0], [W, D, H]);
  // The motor beside the board: the design's own kind on the flat drawing, the model's where the
  // model is drawn.
  if (m) {
    const { r, len } = proportions(m, 160);
    motorOf(b, [350, 30, 100], "y", r, len, m);
    b.in("shell", 0);
  }
  return {
    size: [W, D, H],
    motors: [],
    // The board on its standoffs over the heat sink, where the model anchors it.
    board: rowForm(DRIVE.board_anchor, W * 0.5, D - 80, [W * 0.9, 0, 160]),
    cables: [
      { from: "out", to: DRIVE.motor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: DRIVE.mains_terminal, kind: "dc", door: "source" },
    ],
    doorOf: {},
    // Modelled in Blender (tools/model3d/plain_drive.py): each named part drawn as the group the
    // design's blocks light. The lines above stand in on the flat drawing.
    model: {
      id: "plain-drive",
      groups: { cover: "shell", mounting: "shell", motor_core: "motor" },
    },
  };
}
