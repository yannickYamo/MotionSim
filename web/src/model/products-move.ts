// The products that move, in millimetres: the robot arm with its drive in its shoulder joint; the
// power tool with its ring boards at the motor's rear; the quadcopter with its four outrunners;
// the electric car with its pack under the floor and its drive unit on the rear axle.

import { Builder, frameOn } from "./build";
import type { V3 } from "./build";
import { motorOf, proportions } from "./motors";
import type { MotorShape } from "./motors";
import { carForm, droneForm, jointForm, toolForm } from "./forms-move";
import { front, slots } from "./product";
import { CAR, carBody } from "./products-car";
import { DRONE_TIPS, droneBody } from "./products-drone";
import { lathe, roundBox, skin, spline } from "./skin";
import { bearing, boltCircle, planetary } from "./detail";
import type { ProductSpec } from "./product";
import { CAR as CAR_MODEL } from "./assets/car";
import { HAMMER_DRILL as DRILL } from "./assets/hammer-drill";
import { QUADCOPTER as QUAD } from "./assets/quadcopter";
import { ROBOT_JOINT as JOINT } from "./assets/robot-joint";

/** How long a motor of this size is drawn: its rear end is where its board sits behind it. */
const motorLen = (m: MotorShape | null, size: number): number => (m ? proportions(m, size).len : size * 0.5);

/** A modelled product's motor on the flat drawing: drawn with the product's own lines, so the
 *  model takes its place with theirs where the model is drawn. */
function handMotor(b: Builder, m: MotorShape | null, at: V3, axis: "x" | "y" | "z", size: number): void {
  if (!m) return;
  const { r, len } = proportions(m, 1);
  motorOf(b, at, axis, r * size, len * size, m);
}

/** The robot arm: its base, and its shoulder joint with the drive inside it, the ring board behind
 *  the frameless motor (towards the joint's rear cover), the hollow shaft through both, its
 *  encoder's magnet on the shaft. */
export function robotArm(b: Builder, m: MotorShape | null): ProductSpec {
  const rear = 236;
  const start = rear - Math.min(150, motorLen(m, 130));
  b.in("shell", 0);
  // A low flared plinth and the turntable's column: the base stays quiet so the joint leads.
  lathe(
    b,
    [170, 170, 0],
    "z",
    [
      [0, 0],
      [0, 130],
      [8, 132],
      [22, 112],
      [30, 96],
      [338, 96],
      [340, 0],
    ],
    { nu: 24 },
  );
  // The shoulder's housing, seen through, domed at its two ends: the joint's motor and board are in it.
  // prettier-ignore
  const joint: [number, number][] = [[-6, 0], [-4, 60], [6, 90], [20, 95], [190, 95], [204, 90], [214, 60], [216, 0]];
  lathe(b, [60, 170, 440], "x", joint, { nu: 32, roundV: [3 / 7] });
  roundBox(b, [130, 130, 520], [80, 80, 420], 0.3);
  // prettier-ignore
  const elbow: [number, number][] = [[-4, 0], [-2, 56], [8, 76], [20, 78], [150, 78], [162, 76], [172, 56], [174, 0]];
  lathe(b, [73, 170, 960], "x", elbow, { nu: 24 });
  roundBox(b, [125, 170, 925], [70, 490, 70], 0.3);
  lathe(b, [160, 650, 960], "y", [[0, 46], [80, 46], [82, 56], [96, 56], [98, 0]], { nu: 12 }); // prettier-ignore
  for (const dx of [-34, 22]) roundBox(b, [160 + dx, 746, 930], [12, 60, 60], 0.35);
  b.lod = 1;
  for (let k = 0; k < 8; k++)
    b.circle([160 + 40 * Math.cos(k * 0.785), 746, 960 + 40 * Math.sin(k * 0.785)], 4, "y", 8);
  b.lod = 0;
  // The hollow shaft through the joint, and the encoder's magnet ring on it by the board.
  b.in("motor", 0);
  b.tube([70, 170, 440], 7, 200, "x");
  b.lod = 1;
  for (const x of [rear + 2, rear + 5]) b.circle([x, 170, 440], 13, "x", 28);
  b.lod = 0;
  jointGear(b);
  handMotor(b, m, [start, 170, 440], "x", 130);
  b.in("shell", 0);
  return {
    size: [340, 800, 1020],
    motors: [],
    board: jointForm(JOINT.board_centre, 52),
    cables: [
      { from: "out", to: JOINT.motor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: JOINT.supply_terminal, kind: "dc", door: "source" },
    ],
    doorOf: {},
    // Modelled in Blender (tools/model3d/robot_joint.py): the actuator cut open on the viewer's
    // quarter. The lines above stand in on the flat drawing.
    model: { id: "robot-joint", groups: JOINT_GROUPS },
    // The product here is the joint's actuator: its housing, motor, gear stage, output flange and
    // board, framed whole; the arm's links leave the frame as a hint of where it sits.
    view: [
      [40, 70, 340],
      [290, 270, 540],
    ],
  };
}

/** The joint's modelled parts as the groups the drawing lights: the case's, the motor's, the gear's. */
const JOINT_GROUPS: Record<string, string> = {
  ...{ base: "shell", links: "shell", housing: "shell", rear_cover: "shell" },
  ...{ motor_stator: "motor", motor_rotor: "motor", shaft: "motor" },
  ...{ output_flange: "gear", output_bearing: "gear", strain_wave: "gear" },
};

/** The joint's reduction at its output end, cut open on its face: two planetary stages in the ring
 *  gear, the output's crossed-roller bearing round them, the flange's bolt circle. */
function jointGear(b: Builder): void {
  b.in("gear", 0);
  const f = frameOn([58, 170, 440], "x");
  planetary(b, f, 10, 60, 14);
  planetary(b, f, 28, 60, 12);
  bearing(b, f, 4, 66, 86);
  boltCircle(b, f, 0, 76, 12, 3.2);
}

/** The ring heatsink on the tool motor's rear end cap, under the power ring. */
function ringSink(b: Builder): void {
  b.in("inverter_sink", 0);
  b.lod = 1;
  for (const y of [26, 29]) {
    b.circle([0, y, 222], 23, "y", 40);
    b.circle([0, y, 222], 7, "y", 20);
  }
  b.lod = 0;
}

/** The tool's body, one turned profile from its domed rear cap (the ring boards just inside it)
 *  over the motor housing and the gear case narrowing to the chuck with its grip rings, and the
 *  bit (local frame: y from the rear cap forward, z up). */
function toolHousing(b: Builder): void {
  // prettier-ignore
  const body: [number, number][] = [
    [-8, 0], [-6, 24], [0, 36], [12, 41], [70, 42], [140, 41], [152, 36], [160, 32],
    [192, 31], [196, 24], [204, 23], [236, 22], [248, 16], [256, 10], [257, 0],
  ];
  lathe(b, [0, 0, 222], "y", body, { nu: 64, nv: 64, roundV: [3 / 14, 8 / 14] });
  b.lod = 1;
  slots(b, -4, [-20, 206, 20, 238], 4);
  for (const y of [208, 220, 232]) b.circle([0, y, 222], 23, "y", 32);
  b.lod = 0;
  b.cyl([0, 256, 222], 4, 104, "y", false);
  b.lod = 1;
  b.helix([0, 268, 222], 4, 88, 7, "y");
  b.lod = 0;
}

/** The pistol grip under the housing, raked back, a hand's width thick, its section rounded; its
 *  trigger at the top front; and the foot the battery slides onto. */
function toolGrip(b: Builder): void {
  // Its front edge down from the trigger and its back edge, each (y, z) from the top down.
  const frontEdge = spline([[104, 190], [98, 150], [90, 110], [84, 84]]); // prettier-ignore
  const backEdge = spline([[44, 190], [32, 150], [24, 112], [24, 84]]); // prettier-ignore
  skin(
    b,
    (u, v) => {
      const [yf, z] = frontEdge(u);
      const yb = backEdge(u)[0];
      const t = v * Math.PI * 2;
      return [
        25 * Math.cos(t),
        (yf + yb) / 2 + ((yf - yb) / 2) * Math.sign(Math.sin(t)) * Math.abs(Math.sin(t)) ** 0.7,
        z,
      ];
    },
    // Where it meets the foot, the foot hides it.
    { nu: 24, nv: 48, roundV: [1], keep: (p) => p[2] > 88 },
  );
  const trigger: [number, number][] = [[104, 168], [114, 166], [118, 154], [114, 144], [102, 142]]; // prettier-ignore
  for (const x of [-6, 6])
    b.poly(
      trigger.map(([y, z]) => [x, y, z] as V3),
      true,
    );
  b.seg([-6, 118, 154], [6, 118, 154]);
  // The foot: the battery's rails under the grip, rounded.
  roundBox(b, [-34, 0, 70], [68, 116, 16], 0.3);
}

/** The power tool, drawn with its rear (where the motor's ring boards are) towards the viewer: a
 *  cordless drill, its round housing on a raked pistol grip, its battery under the grip. */
export function hammerDrill(b: Builder, m: MotorShape | null): ProductSpec {
  const len = Math.min(100, motorLen(m, 64));
  b.origin = [0, 330, 0];
  b.facing = "turned";
  b.in("shell", 0);
  toolHousing(b);
  toolGrip(b);
  ringSink(b);
  b.in("source", 0);
  // The battery pack under the grip, rounded, its latch at the front.
  roundBox(b, [-44, -10, 0], [88, 128, 70], 0.25);
  b.lod = 1;
  for (const x of [-26, 26]) b.seg([x, -10, 70], [x, 118, 70]);
  front(b, 118, -24, 14, 24, 40);
  b.lod = 0;
  b.origin = [0, 0, 0];
  b.facing = "up";
  handMotor(b, m, [0, 300 - len, 222], "y", 64);
  b.in("shell", 0);
  return {
    size: [100, 480, 270],
    motors: [],
    board: toolForm(DRILL.board_centre, 23),
    cables: [
      { from: "out", to: DRILL.motor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: DRILL.battery_terminal, kind: "dc", door: "source" },
    ],
    doorOf: { inverter_sink: "inverter" },
    // Modelled in Blender (tools/model3d/hammer_drill.py): cut open on the viewer's quarter from
    // the rear cap to the gear case. The lines above stand in on the flat drawing.
    model: { id: "hammer-drill", groups: DRILL_GROUPS },
  };
}

/** The drill's modelled parts as the groups the drawing lights. */
const DRILL_GROUPS: Record<string, string> = {
  ...{ housing: "shell", rear_cap: "shell", gear_case: "shell", chuck: "shell", bit: "shell" },
  ...{ grip: "shell", trigger: "shell", battery: "source", heatsink: "inverter_sink" },
  ...{ motor_stator: "motor", motor_rotor: "motor", gearbox: "gear", hammer: "gear" },
};

export function quadcopter(b: Builder, m: MotorShape | null): ProductSpec {
  droneBody(b);
  for (const p of DRONE_TIPS) handMotor(b, m, [p[0], p[1], 30], "z", 58);
  b.in("shell", 0);
  const ends = [QUAD.motor_1, QUAD.motor_2, QUAD.motor_3, QUAD.motor_4];
  return {
    size: [600, 600, 150],
    motors: [],
    board: droneForm(QUAD.board_anchor[2]),
    cables: ends.map((to) => ({ from: "out" as const, to, kind: "phase" as const, door: "motor" })),
    doorOf: {},
    // Modelled in Blender (tools/model3d/quadcopter.py): the canopy cut on its half over the stack,
    // the two near motors' bells cut open. The lines above stand in on the flat drawing.
    model: {
      id: "quadcopter",
      groups: {
        ...{ body: "shell", canopy: "shell", arms: "shell", legs: "shell", camera: "shell", propellers: "shell" },
        ...{ motors: "motor", battery: "source" },
      },
    },
  };
}

/** The drive unit's reduction, coaxial with the axle: a planetary stage on the motor's inboard
 *  face, the differential's housing, and each half-shaft's two joints in their boots. */
function driveGear(b: Builder, Wd: number): void {
  b.in("gear", 0);
  const f = frameOn([800, 600, 340], "y");
  planetary(b, f, 0, 88, 22);
  bearing(b, f, -6, 36, 52);
  b.cyl([800, 470, 340], 105, 110, "y", false);
  // Each half-shaft's two joints in their boots: by the wheel and by the drive unit.
  for (const y of [200, 430, Wd - 500, Wd - 270]) b.as("fine", () => b.helix([800, y, 340], 34, 70, 5, "y"));
}

/** The pack's modules under its lid: two rows of six, finer than its outline. */
function packModules(b: Builder): void {
  b.as("fine", () => {
    for (let k = 0; k < 6; k++) {
      const x = 1540 + k * 318;
      for (const [y0, y1] of [
        [240, 900],
        [950, 1610],
      ])
        b.poly([[x, y0, 262], [x + 280, y0, 262], [x + 280, y1, 262], [x, y1, 262]], true); // prettier-ignore
    }
  });
}

export function car(b: Builder, m: MotorShape | null): ProductSpec {
  const { L, WD: Wd } = CAR;
  b.in("shell", 0);
  carBody(b);
  // The drive unit low on the rear axle: the motor on it, the inverter's housing just ahead of
  // it between the wheels, and the half-shafts out to the wheels.
  b.box([990, 620, 249], [440, 380, 150], false);
  for (const y of [190, Wd - 190]) b.seg([800, y, 340], [800, Wd / 2, 340]);
  driveGear(b, Wd);
  // The pack under the floor between the axles: its top's outline, quiet; it is the source's; its
  // modules in two rows under the lid, finer still.
  b.in("traction_pack", 0);
  b.poly([[1500, 200, 260], [3450, 200, 260], [3450, 1650, 260], [1500, 1650, 260]], true); // prettier-ignore
  packModules(b);
  handMotor(b, m, [800, 620, 340], "y", 300);
  b.in("shell", 0);
  return {
    size: [L, Wd, 1420],
    motors: [],
    board: carForm(CAR_MODEL.board_anchor),
    cables: [
      { from: "out", to: CAR_MODEL.motor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: CAR_MODEL.pack_terminal, kind: "dc", door: "source" },
    ],
    doorOf: { traction_pack: "source" },
    // Modelled in Blender (tools/model3d/car.py): the near side opened between its pillars, the
    // drive unit cut open on the viewer's quarter. The lines above stand in on the flat drawing.
    model: {
      id: "car",
      groups: {
        ...{ body: "shell", trim: "shell", wheels: "shell", pack: "traction_pack" },
        ...{ motor_stator: "motor", motor_rotor: "motor", reduction: "gear", shafts: "gear" },
      },
    },
  };
}
