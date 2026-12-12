// The boards of the products that move, each drawn from its brief: the joint's ring behind its
// frameless motor, the tool's two rings at its motor's rear, the drone's stack in the frame's
// centre, the car's inverter stacked on its cold plate in the drive unit's housing.

import type { V3 } from "./build";
import type { BoardForm } from "./boardform";
import { arc, box, centredOn, ringHoles } from "./forms";

/** The joint's ring board: behind the frameless motor, round the hollow shaft, its power stages
 *  in one sector with the phase pads, its capacitors by the supply's pads, its controller and
 *  supplies in the other half (the joint's brief). */
export function jointForm(at: V3, R: number): BoardForm {
  const facing = "+x";
  const ring = { kind: "round" as const, r: R, hole: 15 };
  return {
    // Both faces of the ring, as such drives are built: the power face towards the motor with the
    // legs round the shaft, the link's ring and the phase pads at the rim; the control face behind
    // it with the controller, the encoder's chip at the shaft, the supply and the bus connector.
    panels: [
      { outline: ring, at: [0, 0, 0], roles: ["inverter", "out", "link", "front_end", "filter"], art: true },
      { outline: ring, at: [0, 0, 9], roles: ["control", "aux", "input"] },
    ],
    zones: {
      inverter: arc(20, R - 9, 200, 340),
      out: arc(R - 8, R - 2, 250, 330),
      link: arc(19, R - 3, 20, 190),
      filter: arc(19, R - 3, 340, 380),
      front_end: arc(19, R - 3, 340, 380),
      control: arc(17, R - 3, 200, 340),
      aux: arc(17, R - 3, 20, 120),
      input: arc(R - 10, R - 2, 130, 190),
    },
    caps: { kind: "mlcc" },
    at: centredOn(at, [R, R], facing),
    facing,
    enclosure: { at: [60, 75, 345], size: [210, 190, 190] },
    lift: [200, 0, 150],
    wires: true,
    holes: ringHoles(R, R - 4, [64, 120, 246, 345]),
    cooled: "housing",
    sensor: "encoder",
    parts: 2,
  };
}

/** The tool's two ring boards at the motor's rear, round the shaft: the power ring with its legs
 *  round the shaft and the motor's pads at its rim, and the control ring behind it on standoffs
 *  with the controller, the link's cans and the battery's pads (the tool's brief). */
export function toolForm(at: V3, R: number): BoardForm {
  const facing = "+y";
  const ring = { kind: "round" as const, r: R, hole: 6.5 };
  return {
    panels: [
      { outline: ring, at: [0, 0, 0], roles: ["inverter", "out", "front_end", "filter", "sense"], art: true },
      { outline: ring, at: [0, 0, 10], roles: ["control", "link", "input", "aux"] },
    ],
    zones: {
      inverter: arc(11, R - 1.5, -40, 250),
      sense: arc(7, 10.8, 0, 360),
      out: arc(R - 6, R - 1, 255, 315),
      front_end: arc(8, R - 1.5, -40, 250),
      filter: arc(R - 6, R - 1, 255, 315),
      control: arc(8, R - 1.5, 135, 225),
      link: arc(8, R - 1.5, -45, 75),
      input: arc(8, R - 1.5, 235, 305),
      aux: arc(8, R - 1.5, 85, 125),
    },
    caps: { kind: "can", r: 3.2, h: 7 },
    at: centredOn(at, [R, R], facing),
    facing,
    enclosure: { at: [-46, 160, 176], size: [92, 170, 92] },
    lift: [0, 110, 70],
    wires: true,
    holes: ringHoles(R, R - 2.5, [90, 210, 330]),
    cooled: "housing",
    sensor: "hall",
  };
}

/** The drone's stack in the frame's centre: the four-in-one speed controller, one channel a
 *  quadrant towards its arm, the battery's pads and the chip-capacitor bank between them; the
 *  flight controller's board above it on the same standoffs (the drone's brief). */
export function droneForm(z: number): BoardForm {
  return {
    panels: [
      { outline: { kind: "rect", w: 45, d: 45 }, at: [0, 0, 0], roles: [], art: true },
      { outline: { kind: "rect", w: 37, d: 37 }, at: [4, 4, 9], roles: ["control", "aux"] },
    ],
    zones: {
      inverter: [box(31, 11, 12, 23), box(11, 31, 23, 12), box(2, 11, 12, 23), box(11, 2, 23, 12)],
      link: box(15, 15, 15, 15),
      input: box(2, 2, 8, 8),
      out: box(35, 35, 8, 8),
      front_end: box(35, 2, 8, 8),
      filter: box(2, 35, 8, 8),
      control: box(3, 3, 31, 15),
      aux: box(3, 20, 31, 14),
    },
    caps: { kind: "mlcc" },
    at: [-22.5, -22.5, z],
    facing: "up",
    enclosure: { at: [-80, -80, 0], size: [160, 160, 46] },
    lift: [200, 200, 120],
    wires: true,
    holes: [
      [7.25, 7.25],
      [37.75, 7.25],
      [37.75, 37.75],
      [7.25, 37.75],
    ],
    cooled: "housing",
  };
}

/** The car's inverter in its housing on the drive unit: the cold plate carrying the film link
 *  and the half-bridge modules with the phase bars, the gate-driver board over the modules, the
 *  control board over all (the car's brief). */
export function carForm(at: V3): BoardForm {
  return {
    panels: [
      {
        outline: { kind: "rect", w: 340, d: 240 },
        at: [30, 50, 15],
        roles: ["link", "inverter", "out", "input", "front_end", "filter"],
        plate: "metal",
      },
      { outline: { kind: "rect", w: 200, d: 70 }, at: [148, 50, 60], roles: ["aux"], art: true },
      { outline: { kind: "rect", w: 300, d: 280 }, at: [40, 30, 100], roles: ["control"] },
    ],
    zones: {
      input: box(4, 4, 96, 40),
      link: box(4, 50, 96, 186),
      inverter: box(112, 8, 190, 224),
      out: box(306, 20, 30, 200),
      front_end: box(4, 4, 96, 40),
      filter: box(4, 4, 96, 40),
      aux: box(6, 6, 188, 58),
      control: box(110, 90, 120, 100),
    },
    caps: { kind: "film", h: 55 },
    at,
    facing: "up",
    enclosure: { at: [at[0] - 20, at[1] - 20, at[2] - 1], size: [440, 380, 150] },
    lift: [0, 0, 900],
    wires: false,
    cooled: "housing",
    holes: [
      [5, 5],
      [195, 5],
      [195, 65],
      [5, 65],
    ],
    parts: 2.2,
  };
}
