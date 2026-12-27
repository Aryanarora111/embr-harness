// Map coordinates (E, N of the terrain's grid system) and the local frame of one patch of ground.
// Local x is east and y is north of the patch centre, the same frame MuJoCo and the rover pose use.
import type { Grid } from './frame';

export type XY = [number, number];
export interface Origin { crs: string; E0: number; N0: number }

export const toLocal = (o: Origin, E: number, N: number): XY => [E - o.E0, N - o.N0];
export const toMap = (o: Origin, x: number, y: number): XY => [x + o.E0, y + o.N0];
export const halfSize = (g: Grid): XY => [((g.ncol - 1) * g.dx) / 2, ((g.nrow - 1) * g.dy) / 2];

/** The parts of a mapped line that lie on the patch, cut at its edge, in local coordinates. */
export function onPatch(line: readonly (readonly number[])[], o: Origin, g: Grid): XY[][] {
  const [hx, hy] = halfSize(g);
  const runs: XY[][] = [];
  let run: XY[] = [];
  const close = () => { if (run.length > 1) runs.push(run); run = []; };
  for (let i = 0; i + 1 < line.length; i++) {
    const a = toLocal(o, line[i][0], line[i][1]);
    const b = toLocal(o, line[i + 1][0], line[i + 1][1]);
    const d: XY = [b[0] - a[0], b[1] - a[1]];
    let t0 = 0;
    let t1 = 1;
    let hit = true;
    for (const [p, q] of [[-d[0], a[0] + hx], [d[0], hx - a[0]], [-d[1], a[1] + hy], [d[1], hy - a[1]]]) { // Liang-Barsky
      if (p === 0) hit &&= q >= 0;
      else if (p < 0) t0 = Math.max(t0, q / p);
      else t1 = Math.min(t1, q / p);
    }
    if (!hit || t0 >= t1) { close(); continue; }
    if (t0 > 0) close();
    if (!run.length) run.push([a[0] + t0 * d[0], a[1] + t0 * d[1]]);
    run.push([a[0] + t1 * d[0], a[1] + t1 * d[1]]);
    if (t1 < 1) close();
  }
  close();
  return runs;
}

/** Steepness of the drawn ground at every post, in degrees, read over about a metre to each side: the size of the rover. */
export function slopes(h: ArrayLike<number>, g: Grid, reach = 1): Float32Array {
  const out = new Float32Array(g.nrow * g.ncol);
  const kc = Math.max(1, Math.round(reach / g.dx));
  const kr = Math.max(1, Math.round(reach / g.dy));
  for (let r = 0, i = 0; r < g.nrow; r++) {
    const [n, s] = [Math.max(r - kr, 0), Math.min(r + kr, g.nrow - 1)];
    for (let c = 0; c < g.ncol; c++, i++) {
      const [w, e] = [Math.max(c - kc, 0), Math.min(c + kc, g.ncol - 1)];
      const gx = (h[r * g.ncol + e] - h[r * g.ncol + w]) / ((e - w) * g.dx);
      const gy = (h[n * g.ncol + c] - h[s * g.ncol + c]) / ((s - n) * g.dy);
      out[i] = (Math.atan(Math.hypot(gx, gy)) * 180) / Math.PI;
    }
  }
  return out;
}

/** Index of the post closest to a local point, or -1 off the patch. */
export function postAt(g: Grid, x: number, y: number): number {
  const c = Math.round(x / g.dx + (g.ncol - 1) / 2);
  const r = Math.round((g.nrow - 1) / 2 - y / g.dy);
  return c < 0 || r < 0 || c >= g.ncol || r >= g.nrow ? -1 : r * g.ncol + c;
}

export interface Cell { E: number; N: number }
/** The square of a map grid that a point lies in. E, N of a square are its south-west corner. */
export const cellAt = <T extends Cell>(cells: T[], size: number, E: number, N: number): T | undefined =>
  cells.find((c) => E >= c.E && E < c.E + size && N >= c.N && N < c.N + size);
