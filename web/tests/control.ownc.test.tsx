// @vitest-environment happy-dom
// "Run your own C against this design": choosing the files runs them against the design beside
// the lab's control; the two runs come back on one chart with where they part marked, and what
// was found in one sentence; a refusal is said in words. Not offered on the browser's own engine.
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../src/api";
import { control } from "../src/control/client";
import { OwnCPress, type OwnC } from "../src/control/ownc";

const series = (k: number) => ({ t: [0, 1e-3, 2e-3], wires: { "current.v_q": [0, 10 * k, 20 * k] } });
const parted: OwnC = {
  ours: { level: "good", series: series(1) },
  theirs: { level: "good", series: series(0.9) },
  first_difference: { wire: "current.v_q", unit: "V", t: 1e-3, ours: 10, theirs: 9 },
  compared: ["current.v_q"],
  said: "The runs first part at t = 0.001 s on current.v_q: 10 in the lab's run, 9 in yours.",
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function chosen(container: HTMLElement): void {
  const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
  const file = new File(["void motionsim_ctrl_step(void) {}"], "motionsim_ctrl.c", { type: "text/x-c" });
  fireEvent.change(input, { target: { files: [file] } });
}

describe("your own C against the design", () => {
  it("runs the files chosen and draws both runs with where they part", async () => {
    vi.spyOn(api, "mode").mockReturnValue("server");
    const own = vi.spyOn(control, "own").mockResolvedValue(parted);
    const { container, getByRole } = render(<OwnCPress />);
    expect(getByRole("button", { name: /Run your own C against this design/ })).toBeTruthy();
    chosen(container);
    await waitFor(() => expect(container.textContent).toContain("The runs first part at t = 0.001 s"));
    const asked = own.mock.calls[0][0] as { files: Record<string, string> };
    expect(Object.keys(asked.files)).toEqual(["motionsim_ctrl.c"]);
    expect(container.querySelector(".lab-mark")).toBeTruthy();
    expect(container.querySelectorAll("path.series")).toHaveLength(2);
    expect(container.querySelector("[data-parted]")!.getAttribute("data-parted")).toBe("yes");
  });

  it("says a refusal in words", async () => {
    vi.spyOn(api, "mode").mockReturnValue("server");
    vi.spyOn(control, "own").mockRejectedValue(new Error("the C did not compile: x.c:1: error: expected ';'"));
    const { container } = render(<OwnCPress />);
    chosen(container);
    await waitFor(() => expect(container.textContent).toContain("Your C was not run: the C did not compile"));
  });

  it("is not offered on the browser's own engine", () => {
    vi.spyOn(api, "mode").mockReturnValue("browser");
    const { container } = render(<OwnCPress />);
    expect(container.textContent).toBe("");
  });
});
