// The products of the home, in millimetres: the washing machine with its door, drum and panel and
// its motor on the drum's back; the air conditioner's outdoor unit with its fan grille, its
// compressor and its service panel. The stick vacuum (products-vacuum.ts) and the plain drive of
// an application with no product of its own (products-plain.ts) are handed on from here.

import { Builder, frameOn, onCircle } from "./build";
import type { V3 } from "./build";
import { front, side, slots } from "./product";
import type { ProductSpec } from "./product";
import { lathe, roundBox } from "./skin";
import { compressorForm, washerForm } from "./forms-home";
import { heatsink } from "./parts";
import { bearing, damper, rotorMagnets, spring, statorFace } from "./detail";
import { motorOf, proportions } from "./motors";
import type { MotorShape } from "./motors";
import { OUTDOOR_UNIT as UNIT } from "./assets/outdoor-unit";
import { WASHING_MACHINE as WASHER } from "./assets/washing-machine";

export { vacuum } from "./products-vacuum";
export { plainCase } from "./products-plain";

/** The washing machine's front panel: drawer, display, buttons and the programme knob. */
function panel(b: Builder, W: number, D: number, H: number): void {
  b.poly([
    [0, D, H - 110],
    [W, D, H - 110],
  ]);
  front(b, D, 30, H - 30, 185, H - 92);
  b.poly([
    [85, D, H - 70],
    [130, D, H - 70],
  ]);
  front(b, D, 240, H - 42, 370, H - 84);
  b.lod = 1;
  for (let k = 0; k < 4; k++) front(b, D, 390 + k * 25, H - 52, 404 + k * 25, H - 66);
  b.lod = 0;
  b.circle([W - 64, D, H - 60], 28, "y", 32);
  b.circle([W - 64, D, H - 60], 19, "y", 28);
  b.seg([W - 64, D, H - 60], [W - 50, D, H - 49]);
}

/** The door on the front: its rim, its glass, its hinges and handle. */
function door(b: Builder, c: V3, r: number): void {
  // The door's ring stands proud of the front, rounded; its glass bowl inside it.
  lathe(
    b,
    c,
    "y",
    [
      [0, r * 0.78],
      [10, r * 0.82],
      [26, r * 0.92],
      [22, r * 0.99],
      [0, r],
    ],
    { nu: 16, nv: 96 },
  );
  b.circle([c[0], c[1] + 14, c[2]], r * 0.7, "y", 64);
  // The gasket's folds between the door's opening and the tub.
  b.as("fine", () => {
    b.circle([c[0], c[1] - 6, c[2]], r * 0.75, "y", 48);
  });
  b.lod = 1;
  for (const dz of [-0.45, 0.45]) b.box([c[0] - r - 20, c[1], c[2] + dz * r - 14], [20, 6, 28], false);
  b.poly([
    [c[0] + r * 0.9, c[1] + 4, c[2] - 22],
    [c[0] + r * 0.9, c[1] + 4, c[2] + 22],
  ]);
  b.lod = 0;
}

/** The tub behind the door, one body from its front to its back where the motor is bolted; the
 *  drum's lifters and perforations inside it, and its springs, only closer. */
function tub(b: Builder, c: V3, r: number, back: number): void {
  b.in("tub", 0);
  b.tube([c[0], back, c[2]], r, c[1] - back, "y");
  const dr = r * 0.86;
  // The drum inside: its front lip and its stiffening ribs round it, and its three lifters along it.
  b.as("fine", () => {
    for (const y of [c[1] - 10, back + (c[1] - back) * 0.5, back + 14]) b.circle([c[0], y, c[2]], dr, "y", 40);
    for (const t of [0.5, 1.17, 1.83].map((k) => k * Math.PI)) {
      const [a0, a1] = [
        onCircle([c[0], c[1] - 14, c[2]], dr, t - 0.07, "y"),
        onCircle([c[0], back + 16, c[2]], dr, t - 0.07, "y"),
      ];
      const [b0, b1] = [
        onCircle([c[0], c[1] - 14, c[2]], dr * 0.8, t, "y"),
        onCircle([c[0], back + 16, c[2]], dr * 0.8, t, "y"),
      ];
      const [e0, e1] = [
        onCircle([c[0], c[1] - 14, c[2]], dr, t + 0.07, "y"),
        onCircle([c[0], back + 16, c[2]], dr, t + 0.07, "y"),
      ];
      b.poly([a0, b0, e0]);
      b.poly([a1, b1, e1]);
      b.seg(b0, b1);
    }
  });
  // The tub hangs on two springs from the cabinet's top and stands on two dampers to its base.
  b.in("suspension", 0);
  const y = back + (c[1] - back) * 0.45;
  for (const dx of [-0.55, 0.55]) {
    const x = c[0] + r * dx;
    spring(b, [x, y, c[2] + r * 0.82], [x + dx * 60, y, 830], 11, 9);
    damper(b, [c[0] + r * dx * 0.7, y, 30], c[2] - r * 0.78 - 30, 13);
  }
  b.lod = 2;
  for (let i = 0; i < 24; i++) {
    const t = (i / 24) * Math.PI * 2;
    for (let j = 1; j < 7; j++) b.circle(onCircle([c[0], back + ((c[1] - back) * j) / 7, c[2]], dr, t, "y"), 3, "y", 6);
  }
  b.lod = 0;
  b.in("shell", 0);
}

export function washingMachine(b: Builder, m: MotorShape | null): ProductSpec {
  const [W, D, H] = [600, 600, 850];
  b.in("shell", 0);
  roundBox(b, [0, 0, 20], [W, D, H - 20], 0.1);
  b.glass([0, 0, 20], [W, D, H - 20]);
  // The kick plate under the door, and the feet.
  b.seg([30, D, 110], [W - 30, D, 110]);
  b.lod = 1;
  for (const [x, y] of [
    [50, 50],
    [W - 50, 50],
    [W - 50, D - 50],
    [50, D - 50],
  ])
    b.cyl([x, y, 0], 18, 20, "z", false);
  for (const [x, z] of [
    [90, 200],
    [W - 90, 200],
  ])
    b.circle([x, 0, z], 14, "y", 16);
  b.lod = 0;
  panel(b, W, D, H);
  const c: V3 = [W / 2, D, 400];
  door(b, c, 205);
  tub(b, [c[0], D - 50, c[2]], 245, 170);
  // The drive's tray on the base, low at the back beside the motor: its walls and its lid's lip.
  b.in("shell", 0);
  b.box([W - 176, 34, 64], [152, 122, 40], false);
  // The motor bolted to the tub's back, its face towards the drum: the design's own kind on the
  // flat drawing, the model's direct drive where the model is drawn.
  if (m) {
    const { r, len } = proportions(m, 330);
    motorOf(b, [W / 2, 112, 400], "y", r, len, m);
    b.in("shell", 0);
  }
  return {
    size: [W, D, H],
    motors: [],
    // The drive's board lies in its tray, low at the back, beside the motor, where the model anchors it.
    board: washerForm(WASHER.board_anchor),
    cables: [
      { from: "out", to: WASHER.motor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: WASHER.mains_terminal, kind: "ac", door: "source" },
    ],
    doorOf: {},
    // Modelled in Blender (tools/model3d/washing_machine.py): each named part drawn as the group
    // the design's blocks light. The lines above stand in on the flat drawing.
    model: {
      id: "washing-machine",
      groups: { cabinet: "shell", worktop: "shell", fascia: "shell", counterweight: "tub" },
    },
  };
}

/** The compressor: its shell, domes, accumulator and the terminal cover on its top. */
function compressor(b: Builder, at: V3): void {
  b.in("motor", 0);
  const [x, y, z] = at;
  b.cyl([x, y, z], 85, 300, "z");
  b.lod = 1;
  for (const q of [0.25, 0.45, 0.65]) b.circle([x, y, z + 300 + 26 * q], 85 * Math.sqrt(1 - q * q), "z", 40);
  b.lod = 0;
  b.cyl([x + 110, y, z + 60], 32, 220, "z");
  b.poly([
    [x + 110, y, z + 280],
    [x + 110, y, z + 320],
    [x + 60, y, z + 320],
  ]);
  b.box([x - 30, y - 25, z + 318], [60, 50, 30]);
  // Seen through its shell, as a cutaway shows it: the motor in its upper half (stator, rotor,
  // bearing) and the scroll's two wraps under it.
  const f = frameOn([x, y, z], "z");
  statorFace(b, f, 230, 80, 46, 12);
  rotorMagnets(b, f, 230, 43, 4, true);
  bearing(b, f, 236, 9, 18);
  b.as("fine", () => {
    for (const phase of [0, Math.PI]) {
      const pts: V3[] = [];
      for (let i = 0; i <= 80; i++) {
        const t = (i / 80) * 5 * Math.PI;
        const r = 8 + t * 4.4;
        pts.push([x + r * Math.cos(t + phase), y + r * Math.sin(t + phase), z + 70]);
      }
      b.poly(pts);
    }
  });
  b.lod = 2;
  for (let k = 1; k < 30; k++) b.circle([x, y, z + 40 + k * 7], 85, "z", 40);
  b.lod = 0;
}

/** One of the outdoor fan's swept blades, seen through the grille: its leading and trailing edges
 *  from the hub out to its rounded tip. */
function fanBlade(b: Builder, c: V3, t: number): void {
  const edge = (q: number, k: number): V3 => onCircle(c, 40 + 175 * q, t + q * 0.75 + k * (0.55 - 0.25 * q), "y");
  const steps = [0, 0.2, 0.4, 0.6, 0.8, 1];
  b.poly([...steps.map((q) => edge(q, 0)), ...steps.reverse().map((q) => edge(q, 1))], true);
}

export function airConditioner(b: Builder): ProductSpec {
  const [W, D, H] = [880, 340, 640];
  b.in("shell", 0);
  roundBox(b, [0, 0, 30], [W, D, H - 30], 0.12);
  b.glass([0, 0, 30], [W, D, H - 30]);
  for (const x of [80, W - 140]) roundBox(b, [x, -20, 0], [60, D + 40, 30], 0.3);
  // The fan's round outlet and its grille, the fan's swept blades behind it; the service panel;
  // the coil's fins on the side.
  const c: V3 = [330, D, 330];
  lathe(
    b,
    [c[0], D - 24, c[2]],
    "y",
    [
      [0, 232],
      [14, 236],
      [24, 252],
      [26, 262],
    ],
    { nu: 8, nv: 72 },
  );
  for (const r of [70, 130, 190]) b.circle(c, r, "y", 56);
  for (let k = 0; k < 4; k++) b.seg(onCircle(c, 24, (k * Math.PI) / 2, "y"), onCircle(c, 232, (k * Math.PI) / 2, "y"));
  b.circle(c, 24, "y", 24);
  for (let k = 0; k < 3; k++) fanBlade(b, [c[0], D - 40, c[2]], (k / 3) * Math.PI * 2);
  front(b, D, 640, 70, W - 30, H - 40);
  b.lod = 1;
  slots(b, D, [660, 90, W - 50, 260], 8);
  b.lod = 2;
  for (let k = 0; k < 40; k++) b.seg([W, 10 + k * 8, 60], [W, 10 + k * 8, H - 20]);
  b.lod = 0;
  side(b, W, 30, 70, D - 30, 220);
  compressor(b, [735, 205, 40]);
  electricalBox(b, UNIT.board_anchor);
  return {
    size: [W, D, H],
    motors: [],
    // The electrical box over the compressor, its board lying in it where the model anchors it.
    board: compressorForm(UNIT.board_anchor),
    cables: [
      { from: "out", to: UNIT.compressor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: UNIT.mains_terminal, kind: "ac", door: "source" },
    ],
    doorOf: { inverter_sink: "inverter", front_end_choke: "front_end" },
    // Modelled in Blender (tools/model3d/outdoor_unit.py): each named part drawn as the group the
    // design's blocks light. The lines above stand in on the flat drawing.
    model: {
      id: "outdoor-unit",
      groups: {
        cabinet: "shell",
        compressor_motor: "motor",
        heatsink: "inverter_sink",
        reactor: "front_end_choke",
      },
    },
  };
}

/** The outdoor unit's electrical box over the compressor: the box, the partition beside it, the fin
 *  block its switches are screwed to reaching through into the fan's air, and the front end's heavy
 *  choke bolted to the partition, off the board. */
function electricalBox(b: Builder, [bx, by]: V3): void {
  b.in("shell", 0);
  b.box([bx - 20, by - 30, 470], [240, 290, 110], false);
  b.lod = 1;
  for (const [y, z] of [
    [20, 30],
    [20, 610],
    [320, 610],
    [320, 30],
  ])
    b.seg([620, y, z], [620, y === 20 ? 320 : 20, z]);
  b.seg([620, 20, 30], [620, 20, 610]);
  b.seg([620, 320, 30], [620, 320, 610]);
  b.lod = 0;
  // The module's heatsink under the board, through the box's wall and the partition, its fins
  // standing in the fan's air.
  b.in("inverter_sink", 0);
  heatsink(b, [bx - 94, by + 64, 434], [156, 132, 44], 18);
  // The PFC reactor off the board, bolted to the partition, its two leads up to the board.
  b.in("front_end_choke", 0);
  b.box([625, 250, 200], [70, 60, 55]);
  b.lod = 1;
  for (let k = 1; k < 6; k++) b.seg([625, 250 + k * 10, 255], [695, 250 + k * 10, 255]);
  b.lod = 0;
  for (const y of [266, 294]) b.seg([660, y, 255], [660, y, 470]);
  // The mains terminal block on the side panel, its cable up to the board's mains end.
  b.in("shell", 0);
  b.box([826, 250, 120], [50, 40, 30]);
  b.seg([850, 270, 150], [850, 270, 470]);
}
