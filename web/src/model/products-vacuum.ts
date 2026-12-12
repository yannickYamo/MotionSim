// The stick vacuum, in millimetres: its motor's housing with the drive's disc behind the motor,
// the loop handle and the battery under it, the clear bin and the wand on one line down to the
// floor head.

import { Builder, onCircle } from "./build";
import type { V3 } from "./build";
import { front, loop } from "./product";
import type { ProductSpec } from "./product";
import { lathe, latheAlong, roundBox, spline, tubeAlong } from "./skin";
import { vacuumForm } from "./forms-home";
import { motorOf, proportions } from "./motors";
import type { MotorShape } from "./motors";
import { VACUUM_CLEANER as VAC } from "./assets/vacuum-cleaner";

/** A round rod between two points in a plane of constant x (a wand, a cup), its radius `r0` at
 *  `a` and `r1` at `e` (a cone where they differ): its two end rings square to it and four lines
 *  along it, as `cyl` draws one on an axis. */
function rod(b: Builder, a: V3, e: V3, r0: number, r1 = r0): void {
  const [dy, dz] = [e[1] - a[1], e[2] - a[2]];
  const L = Math.hypot(dy, dz);
  const ring = (c: V3, r: number, t: number): V3 => [
    c[0] + r * Math.cos(t),
    c[1] - (r * Math.sin(t) * dz) / L,
    c[2] + (r * Math.sin(t) * dy) / L,
  ];
  for (const [c, r] of [
    [a, r0],
    [e, r1],
  ] as [V3, number][])
    b.poly(
      Array.from({ length: 33 }, (_, k) => ring(c, r, (k / 32) * Math.PI * 2)),
      true,
    );
  for (const t of [0.25, 0.75, 1.25, 1.75].map((k) => k * Math.PI)) b.seg(ring(a, r0, t), ring(e, r1, t));
}

/** The vacuum's line, in its local frame (y forward from the rear cap, z up): the dust cup's top
 *  in front of the motor, and the way down it, the cup's and the wand's one axis, to the floor. */
const CUP_TOP: V3 = [0, 150, 300];
const DOWN: [number, number] = [0.486, -0.874];
const onLine = (x: number, t: number): V3 => [x, CUP_TOP[1] + DOWN[0] * t, CUP_TOP[2] + DOWN[1] * t];
/** How far down the line the cup, its collar and the wand end: the wand at the floor head's neck. */
const [CUP, COLLAR, NECK] = [200, 250, (CUP_TOP[2] + 520) / -DOWN[1]];

/** The vacuum's head unit: the motor's round housing with the drive's disc just inside its rear,
 *  the domed exhaust cap behind it; the clear dust cup in front, in line with the wand, its
 *  cyclone's cone inside it. */
function vacuumHead(b: Builder, x: number, z: number): void {
  // prettier-ignore
  const housing: [number, number][] = [
    [-28, 0], [-26, 30], [-20, 42], [-4, 46], [2, 54], [20, 56], [124, 55], [130, 50], [132, 0],
  ];
  lathe(b, [x, 0, z], "y", housing, { nu: 48, roundV: [3 / 8] });
  b.lod = 1;
  for (const r of [16, 30]) b.circle([x, -24, z], r, "y", 32);
  for (let k = 0; k < 12; k++) {
    const t = (k / 12) * Math.PI * 2;
    b.seg(onCircle([x, 4, z], 55, t, "y"), onCircle([x, 22, z], 55, t, "y"));
  }
  b.lod = 0;
  latheAlong(b, onLine(x, -6), onLine(x, CUP), [
    [0, 40],
    [6, 56],
    [CUP - 30, 57],
    [CUP - 6, 52],
    [CUP, 30],
  ]);
  // The cyclone's cone inside the clear cup: it is what makes the cup read as the bin.
  rod(b, onLine(x, 20), onLine(x, CUP - 20), 42, 14);
}

/** The loop handle behind the motor, closed from the cap's top round to the battery's top, its
 *  grip the rear bar with the trigger at its top, pointing into the loop. */
function vacuumHandle(b: Builder, x: number): void {
  const at = spline([
    [-20, 362],
    [-70, 364],
    [-104, 356],
    [-108, 320],
    [-104, 284],
    [-70, 276],
    [-20, 278],
  ]);
  tubeAlong(b, (t) => [x, ...at(t)], 16, { nu: 48 });
  const trigger: [number, number][] = [[-96, 346], [-84, 344], [-80, 334], [-96, 330]]; // prettier-ignore
  for (const dx of [-5, 5]) b.poly(trigger.map(([y, zz]) => [x + dx, y, zz] as V3));
}

/** The floor head: a low, wide nozzle, its nose rounded, the brush roller in a slot on its top
 *  front, its neck up to the wand and its rear wheels. */
function floorHead(b: Builder, x: number): void {
  const n = onLine(x, NECK);
  const y0 = n[1] - 40;
  roundBox(b, [x - 84, y0 - 4, -600], [168, 114, 40], 0.35);
  // The roller's slot on the top, the roller seen in it.
  const slot: [number, number][] = [[-68, 54], [68, 54], [68, 88], [-68, 88]]; // prettier-ignore
  loop(
    b,
    slot.map(([dx, dy]) => [x + dx, y0 + dy, -560] as V3),
  );
  lathe(b, [n[0], n[1], -562], "z", [[0, 24], [6, 20], [36, 18], [44, 17]], { nu: 8, nv: 32 }); // prettier-ignore
  b.lod = 1;
  b.cyl([x - 68, y0 + 72, -578], 14, 136, "x", false);
  for (let i = 0; i < 7; i++) b.seg([x - 60 + i * 20, y0 + 58, -562], [x - 60 + i * 20, y0 + 86, -562]);
  for (const dx of [-72, 72]) b.circle([x + dx, y0 + 10, -588], 11, "x", 20);
  b.lod = 0;
}

/** The stick vacuum, drawn with its rear (the exhaust cap, where the motor's disc sits behind the
 *  motor) towards the viewer: its own drawing turned half round. The head unit at the top, the
 *  loop handle behind it and the battery under the handle, the clear cup and the wand on one line
 *  raked down and forward to the floor head. */
export function vacuum(b: Builder, m: MotorShape | null): ProductSpec {
  const len = Math.min(90, m ? proportions(m, 70).len : 50);
  b.origin = [160, 400, 0];
  b.facing = "turned";
  b.in("shell", 0);
  const [x, z] = [80, 320];
  vacuumHead(b, x, z);
  vacuumHandle(b, x);
  latheAlong(b, onLine(x, CUP), onLine(x, COLLAR), [
    [0, 30],
    [8, 26],
    [COLLAR - CUP - 8, 24],
    [COLLAR - CUP, 18],
  ]);
  latheAlong(
    b,
    onLine(x, COLLAR),
    onLine(x, NECK),
    [
      [0, 17],
      [NECK - COLLAR, 17],
    ],
    { nu: 4 },
  );
  floorHead(b, x);
  // The battery under the handle, its latch at the front.
  b.in("source", 0);
  roundBox(b, [x - 36, -120, 190], [72, 100, 76], 0.3);
  b.lod = 1;
  front(b, -20, x - 20, 206, x + 20, 236);
  b.lod = 0;
  b.in("shell", 0);
  b.origin = [0, 0, 0];
  b.facing = "up";
  // The motor in its housing, its rear at the drive's disc: the design's own kind on the flat
  // drawing, the model's where the model is drawn.
  if (m) {
    const { r } = proportions(m, 70);
    motorOf(b, [x, 366 - len, z], "y", r, len, m);
    b.in("shell", 0);
  }
  return {
    size: [300, 820, 980],
    motors: [],
    // The drive's disc behind the motor, in its housing, in the exhaust's air, where the model anchors it.
    board: vacuumForm(VAC.board_anchor),
    cables: [
      { from: "out", to: VAC.motor_terminal, kind: "phase", door: "motor" },
      { from: "input", to: VAC.battery_terminal, kind: "dc", door: "source" },
    ],
    doorOf: {},
    // Modelled in Blender (tools/model3d/vacuum_cleaner.py): each named part drawn as the group
    // the design's blocks light. The lines above stand in on the flat drawing.
    model: {
      id: "vacuum-cleaner",
      groups: {
        housing: "shell",
        handle: "shell",
        bin: "shell",
        wand: "shell",
        floor_head: "shell",
        battery: "source",
      },
    },
  };
}
