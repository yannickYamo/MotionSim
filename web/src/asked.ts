import type { ControllerChoice } from "./controllerstate";

/** What the person asked of the design beyond its parts: the product's requirements and its controller. */
export interface Asked {
  requirements?: Record<string, number>; // what the product must do, entered: "<application>.<id>" to its figure
  controller?: ControllerChoice; // the controller in use; absent: the made-up one
}
