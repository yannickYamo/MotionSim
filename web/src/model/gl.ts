// Whether the machine draws WebGL in hardware: the drawing is WebGL there, flat where it is not.

/** WebGL where the machine draws it in hardware; the flat drawing where it does not. Asked once
 *  a page: each ask opened a WebGL context of its own, one more for every drawing built again. */
let hardware: boolean | null = null;
export function hardwareGl(): boolean {
  if (hardware !== null) return hardware;
  const gl = document.createElement("canvas").getContext("webgl2");
  if (!gl) return (hardware = false);
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  const name = info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return (hardware = !/swiftshader|llvmpipe|software/i.test(name));
}
