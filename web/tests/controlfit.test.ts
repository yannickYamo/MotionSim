// The control lab's explorations fitted to the drive: those its load and situation ask for,
// each with why; the others said not to fit, and why.
import { describe, expect, it } from "vitest";
import { fitOf } from "../src/control/fit";

const x = (id: string, applies = true, why_not: string | null = null) => ({ id, applies, why_not });
const washer = { application: "drum", sensorless: false };
const compressor = { application: "compressor", sensorless: true };

describe("an exploration fitted to the drive", () => {
  it("keeps the observer's questions for a product with no rotor sensor, and says why", () => {
    expect(fitOf(x("observer_choice"), compressor)).toEqual({
      fits: true,
      own: true,
      why: "a compressor: it runs with no rotor sensor, so its observer carries the drive",
    });
    expect(fitOf(x("observer_choice"), washer)).toEqual({
      fits: false,
      why: "a washer's direct drive: it reads its rotor with a sensor: there is no observer to weigh",
    });
  });

  it("asks a washer what its load asks: a load that steps, the spin past base speed, slow turns under load", () => {
    const fitting = ["load_rejection", "fw_by_voltage", "low_speed_hold", "switching_frequency", "mpc_weight"].filter(
      (id) => fitOf(x(id), washer).fits,
    );
    expect(fitting).toEqual(["load_rejection", "fw_by_voltage", "low_speed_hold", "switching_frequency"]);
    expect(fitOf(x("mpc_weight"), washer).why).toContain("a model-based one buys nothing its load asks");
    expect(fitOf(x("compressor_turn"), compressor).fits).toBe(true);
    expect(fitOf(x("compressor_turn"), washer).fits).toBe(false);
  });

  it("gives every drive the questions every drive weighs", () => {
    expect(fitOf({ ...x("switching_frequency"), group: "losses" }, compressor)).toEqual({
      fits: true,
      why: "every drive pays its switching loss against its ripple",
    });
  });

  it("puts one the engine cannot run with the others, with the engine's reason", () => {
    expect(
      fitOf(x("mpc_loss_weighting", false, "no device is chosen"), { application: "joint", sensorless: false }),
    ).toEqual({ fits: false, why: "no device is chosen" });
  });

  it("keeps every exploration for a drive it knows no practice of, but the observer's by its scheme", () => {
    const own = { application: "", sensorless: false };
    expect(fitOf(x("move_shaped"), own).fits).toBe(true);
    expect(fitOf(x("move_shaped"), own).why).toBe("asked where it moves a load that swings after each move");
    expect(fitOf(x("observer_choice"), own).fits).toBe(false);
    expect(fitOf(x("observer_choice"), { ...own, sensorless: true }).fits).toBe(true);
  });
});
