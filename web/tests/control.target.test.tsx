// @vitest-environment happy-dom
// The law on a target: in the loop, with its step time said; live, set while it runs, and the
// gains as set taken into the design in one press. Not offered on the browser's own engine.
import { act, cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api";
import * as actions from "../src/control/actions";
import { control } from "../src/control/client";
import { OnTarget } from "../src/control/target";

const trace = (k: number) => ({ t: [0, 1e-3, 2e-3], wires: { "current.v_q": [0, k, 2 * k] } });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("the law on a target", () => {
  it("runs in the loop and says the time a step takes there", async () => {
    vi.spyOn(api, "mode").mockReturnValue("server");
    vi.spyOn(control, "pil").mockResolvedValue({
      ours: { series: trace(1) },
      theirs: { series: trace(1) },
      first_difference: null,
      compared: ["current.v_q"],
      said:
        "Your C steps as the lab's control does throughout; a step ran 1675 instructions on the emulated " +
        "Cortex-M4: at least 9.85 µs at the chip's 170 MHz, 19.7% of the period.",
      step_time: { median_us: 0.24, worst_us: 10.3, share_median: 0.005, share_worst: 0.21 },
    });
    const { container, getByRole } = render(<OnTarget />);
    fireEvent.click(getByRole("button", { name: /Run it in the loop on the target/ }));
    await waitFor(() => expect(container.textContent).toContain("at least 9.85 µs at the chip's 170 MHz"));
    expect(container.textContent).toContain("emulated Cortex-M4");
  });

  it("tunes live: set while running, stopped, and the gain taken into the design", async () => {
    vi.spyOn(api, "mode").mockReturnValue("server");
    const settable = [{ name: "current_kp_q", block: "current", param: "kp_q" }];
    vi.spyOn(control, "liveStart").mockResolvedValue({ wires: ["current.v_q"], settable, twin: trace(1) });
    vi.spyOn(control, "liveRead").mockResolvedValue({ ...trace(1.1), next: 3 });
    const set = vi.spyOn(control, "liveSet").mockResolvedValue({ was: 0.444, value: 4.44 });
    const edit = { block: "current", param: "kp_q", value: 4.44, was: 0.444 };
    vi.spyOn(control, "liveStop").mockResolvedValue({ said: "The board ran.", write_back: { edits: [edit] } });
    const setParam = vi.spyOn(actions, "setParam").mockImplementation(() => undefined);
    const { container, getByRole, getByLabelText } = render(<OnTarget />);
    fireEvent.click(getByRole("button", { name: /Tune it live on the board/ }));
    await waitFor(() => expect(getByLabelText("Its value")).toBeTruthy());
    fireEvent.change(getByLabelText("Its value"), { target: { value: "4.44" } });
    fireEvent.click(getByRole("button", { name: "Set on the board" }));
    await waitFor(() => expect(container.textContent).toContain("0.4440 → 4.440"));
    expect(set).toHaveBeenCalledWith({ name: "current_kp_q", value: 4.44 });
    await act(() => new Promise((done) => setTimeout(done, 300)));
    expect(container.querySelectorAll("path.series")).toHaveLength(2);
    fireEvent.click(getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(getByRole("button", { name: /Take this gain into the design/ })).toBeTruthy());
    fireEvent.click(getByRole("button", { name: /Take this gain into the design/ }));
    expect(setParam).toHaveBeenCalledWith("current", "kp_q", 4.44);
  });

  it("is not offered on the browser's own engine", () => {
    vi.spyOn(api, "mode").mockReturnValue("browser");
    expect(render(<OnTarget />).container.textContent).toBe("");
  });
});
