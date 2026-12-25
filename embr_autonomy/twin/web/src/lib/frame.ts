// The one place where simulator coordinates become scene coordinates.
// Simulator (ENU): x east, y north, z up. three.js: x right, y up, z towards the viewer.
// (x, y, z) -> (x, z, -y) is a proper rotation, so attitudes map the same way.

export type Vec3 = [number, number, number];
export type Quat = [number, number, number, number];

export function enuToThree(x: number, y: number, z: number): Vec3 {
  return [x, z, -y];
}

/** MuJoCo (w, x, y, z) in ENU to three.js (x, y, z, w). */
export function quatEnuToThree(q: readonly number[]): Quat {
  return [q[1], q[3], -q[2], q[0]];
}

/** Rotation of the scene root: everything below it is written in plain ENU coordinates. */
export const ENU_ROOT_QUATERNION: Quat = [-Math.SQRT1_2, 0, 0, Math.SQRT1_2];

/** MuJoCo (w, x, y, z) to the (x, y, z, w) order of three.js, for objects below the ENU root. */
export function wxyzToXyzw(q: readonly number[]): Quat {
  return [q[1], q[2], q[3], q[0]];
}

export interface Grid {
  nrow: number;
  ncol: number;
  dx: number;
  dy: number;
}

/** Terrain mesh in local ENU, origin at the grid centre. Heights are row by row, row 0 north.
 *  Each cell is split along the north-east to south-west diagonal, as MuJoCo splits its heightfield,
 *  so the drawn surface and the collision surface agree between the grid posts too. */
export function terrainMesh(h: Float32Array, g: Grid): { positions: Float32Array; indices: Uint32Array } {
  if (h.length !== g.nrow * g.ncol) throw new Error(`expected ${g.nrow * g.ncol} heights, got ${h.length}`);
  const positions = new Float32Array(h.length * 3);
  const x0 = (-(g.ncol - 1) * g.dx) / 2;
  const y0 = ((g.nrow - 1) * g.dy) / 2;
  for (let r = 0, k = 0; r < g.nrow; r++) {
    for (let c = 0; c < g.ncol; c++, k++) {
      positions[3 * k] = x0 + c * g.dx;
      positions[3 * k + 1] = y0 - r * g.dy;
      positions[3 * k + 2] = h[k];
    }
  }
  const indices = new Uint32Array((g.nrow - 1) * (g.ncol - 1) * 6);
  let i = 0;
  for (let r = 0; r < g.nrow - 1; r++) {
    for (let c = 0; c < g.ncol - 1; c++) {
      const nw = r * g.ncol + c;
      const ne = nw + 1;
      const sw = nw + g.ncol;
      const se = sw + 1;
      indices.set([nw, sw, ne, ne, sw, se], i);
      i += 6;
    }
  }
  return { positions, indices };
}

/** Height of the drawn surface at local (x, y): the same triangles as `terrainMesh`. */
export function surfaceHeight(h: Float32Array, g: Grid, x: number, y: number): number {
  const c = Math.min(Math.max(x / g.dx + (g.ncol - 1) / 2, 0), g.ncol - 1);
  const r = Math.min(Math.max((g.nrow - 1) / 2 - y / g.dy, 0), g.nrow - 1);
  const c0 = Math.min(Math.floor(c), g.ncol - 2);
  const r0 = Math.min(Math.floor(r), g.nrow - 2);
  const u = c - c0;
  const v = r - r0;
  const nw = h[r0 * g.ncol + c0];
  const ne = h[r0 * g.ncol + c0 + 1];
  const sw = h[(r0 + 1) * g.ncol + c0];
  const se = h[(r0 + 1) * g.ncol + c0 + 1];
  return u + v <= 1 ? nw + u * (ne - nw) + v * (sw - nw) : se + (1 - u) * (sw - se) + (1 - v) * (ne - se);
}

/** Yaw in ENU (radians, counter-clockwise from east) of a MuJoCo quaternion. */
export function yawOf(q: readonly number[]): number {
  const [w, x, y, z] = q;
  return Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z));
}
