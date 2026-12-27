// A software renderer (no GPU) gets a lighter scene. The choice is visible in the layers menu.
const forced = new URLSearchParams(location.search).get('quality');

function rendererName(): string {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return 'none';
  const ext = gl.getExtension('WEBGL_debug_renderer_info');
  const name = String(gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  gl.getExtension('WEBGL_lose_context')?.loseContext();
  return name;
}

export const renderer = rendererName();
export const software = /swiftshader|llvmpipe|software|basic render/i.test(renderer);
export const high = forced ? forced === 'high' : !software;
/** Pixel density for software rendering: every pixel costs CPU time there. */
export const lowDpr = Number(new URLSearchParams(location.search).get('dpr') ?? 0.75);
