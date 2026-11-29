// The limits of the design: what has to be built around the device, what the device can
// drive, and what to measure first on the bench, each under its own heading on one tab.

import { capabilityTab } from "./capability";
import { settingsTab } from "./build";
import { labTab } from "./lab";
import { focused } from "../../store";
import { notReady } from "./ready";

export function limitsTab(): string {
  if (!focused()?.result) return notReady();
  return (
    `<section class="tab-section" aria-labelledby="limits-build"><h3 id="limits-build">What to build</h3>` +
    `${settingsTab()}</section>\n` +
    `<section class="tab-section" aria-labelledby="limits-drive"><h3 id="limits-drive">What it can drive</h3>` +
    `${capabilityTab()}</section>\n` +
    `<section class="tab-section" aria-labelledby="limits-lab">` +
    `<h3 id="limits-lab">Lab plan: what to measure, in order</h3>` +
    `${labTab()}</section>`
  );
}
