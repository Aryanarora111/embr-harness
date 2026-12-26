import { useEffect, useMemo, useState } from 'react';
import { loadTerrain } from '../api/client';
import type { Risk, StateMessage, Terrain, Trails, World } from '../api/client';
import { yawOf } from '../lib/frame';
import { halfSize, toMap } from '../lib/geo';
import { sentence } from '../lib/format';
import { useStore } from '../store';
import type { Theme } from '../store';
import { riskFill } from './Ground';
import { HeightMap } from './HeightMap';

export interface Window { west: number; north: number; nrow: number; ncol: number; dx: number; heights: Float32Array }

/** The part of a north-up grid that covers a box, in whole posts. */
export function crop(t: Terrain, w: number, s: number, e: number, n: number): Window {
  const g = t.manifest.grid;
  const c0 = Math.max(0, Math.floor((w - g.west_center_E) / g.dx));
  const c1 = Math.min(g.ncol - 1, Math.ceil((e - g.west_center_E) / g.dx));
  const r0 = Math.max(0, Math.floor((g.north_center_N - n) / g.dy));
  const r1 = Math.min(g.nrow - 1, Math.ceil((g.north_center_N - s) / g.dy));
  const ncol = Math.max(2, c1 - c0 + 1);
  const nrow = Math.max(2, r1 - r0 + 1);
  const heights = new Float32Array(nrow * ncol);
  for (let r = 0; r < nrow; r++) heights.set(t.heights.subarray((r0 + r) * g.ncol + c0, (r0 + r) * g.ncol + c0 + ncol), r * ncol);
  return { west: g.west_center_E + c0 * g.dx, north: g.north_center_N - r0 * g.dy, nrow, ncol, dx: g.dx, heights };
}

/** Box around points, with room to breathe, never thinner than `slim` times the other side. */
export function frameBox(pts: number[][], pad: number, slim = 0.7): [number, number, number, number] {
  let [w, s, e, n] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of pts) [w, s, e, n] = [Math.min(w, x), Math.min(s, y), Math.max(e, x), Math.max(n, y)];
  [w, s, e, n] = [w - pad, s - pad, e + pad, n + pad];
  const gx = Math.max(0, slim * (n - s) - (e - w)) / 2;
  const gy = Math.max(0, slim * (e - w) - (n - s)) / 2;
  return [w - gx, s - gy, e + gx, n + gy];
}

/** Lines, squares and names of the area, as SVG children of a HeightMap that shows the same window. */
export function AreaLayers({ m, trails, risk, theme, onCell }: { m: Pick<Window, 'west' | 'north'>; trails: Trails | null; risk?: Risk | null; theme: Theme; onCell?: (i: number | null) => void }) {
  const line = (xy: number[][]) => xy.map(([E, N]) => `${(E - m.west).toFixed(1)},${(m.north - N).toFixed(1)}`).join(' ');
  return (
    <>
      {risk?.cells.map((c, i) => <rect key={`${c.E},${c.N}`} className={c.share === null ? 'cell few' : 'cell'} x={c.E - m.west} y={m.north - c.N - risk.cell_m} width={risk.cell_m} height={risk.cell_m}
        fill={riskFill(c, theme)} tabIndex={onCell ? 0 : undefined} onPointerEnter={() => onCell?.(i)} onPointerLeave={() => onCell?.(null)} onFocus={() => onCell?.(i)} onBlur={() => onCell?.(null)} />)}
      {trails && [...trails.routes].sort((a, b) => Number(!a.alternative_to) - Number(!b.alternative_to)).map((r) => (
        <g key={r.name} className={r.alternative_to ? 'mapline other' : 'mapline'} data-route={r.name}><polyline className="casing" points={line(r.xy)} /><polyline points={line(r.xy)} /><title>{sentence(r.title)}</title></g>))}
    </>
  );
}

/** Where on the site the rover is. Everything is placed by map coordinates, the rover included. */
export function Minimap({ terrain, world, s }: { terrain: Terrain; world: World | null; s: StateMessage | null }) {
  const { trails, risk, shade, layers, theme, notify } = useStore();
  const [near, zoom] = useState(false);
  const [area, setArea] = useState<Terrain | null>(null);
  const base = terrain.manifest.dataset.split('@')[0];
  useEffect(() => { loadTerrain(base, `?stride=${base === 'cop30' ? 1 : 10}`).then(setArea).catch(notify); }, [base, notify]);
  const { frame, grid } = terrain.manifest;
  const [hx, hy] = halfSize(grid);
  const drawn = trails && trails.crs === frame.crs && layers.trail ? trails : null;
  const wide = useMemo(() => {
    if (!area) return null;
    const pts = [[frame.E0 - hx, frame.N0 - hy], [frame.E0 + hx, frame.N0 + hy], ...(drawn?.routes.flatMap((r) => r.xy) ?? [])];
    return crop(area, ...frameBox(pts, 60));
  }, [area, drawn, frame, hx, hy]);
  const m: Window | null = near ? { west: frame.E0 - hx, north: frame.N0 + hy, nrow: grid.nrow, ncol: grid.ncol, dx: grid.dx, heights: terrain.heights } : wide;
  if (!m) return null;
  const at = (x: number, y: number): [number, number] => { const [E, N] = toMap(frame, x, y); return [E - m.west, m.north - N]; };
  const size = Math.max((m.ncol - 1) * m.dx, (m.nrow - 1) * m.dx);
  const k = size / 220; // metres per pixel at the usual size
  const [x, y] = s?.robot.pos_enu ?? [null, null];
  const [u, v] = at(x ?? 0, y ?? 0);
  const [bx, by] = at(-hx, hy);
  const bar = near ? 20 : 200;
  return (
    <figure className="minimap" data-testid="minimap">
      <HeightMap heights={m.heights} nrow={m.nrow} ncol={m.ncol} spacing={m.dx} theme={theme} label={near ? 'Map of the ground being simulated, north up' : 'Map of the site, north up'} contour={near ? 1 : 10}>
        <AreaLayers m={m} trails={drawn} risk={shade === 'risk' && risk?.crs === frame.crs ? risk : null} theme={theme} />
        {!near && <rect className="patch" x={bx} y={by} width={2 * hx} height={2 * hy} />}
        {near && world?.search_area && <rect className="patch" x={at(world.search_area[0], world.search_area[3])[0]} y={at(world.search_area[0], world.search_area[3])[1]} width={world.search_area[2] - world.search_area[0]} height={world.search_area[3] - world.search_area[1]} />}
        {near && layers.tracks && s?.tracks.registered.map((t) => { const [p, q] = at(t.x, t.y); return <circle key={t.key} className="found" cx={p} cy={q} r={4 * k} />; })}
        {near && layers.route && s?.route.goal && (() => { const [p, q] = at(s.route.goal[0], s.route.goal[1]); return <circle className="goal" cx={p} cy={q} r={4.5 * k} />; })()}
        {x !== null && y !== null && s && <path className="here" data-testid="minimap-rover" data-e={u + m.west} data-n={m.north - v} transform={`translate(${u} ${v}) rotate(${(-yawOf(s.robot.quat_wxyz as number[]) * 180) / Math.PI}) scale(${k})`} d="M9 0-6-6-3 0-6 6Z" />}
        <g className="scale" transform={`translate(${8 * k} ${(m.nrow - 1) * m.dx - 9 * k})`}><path d={`M0 ${-3 * k}V0H${bar}V${-3 * k}`} /></g>
      </HeightMap>
      <figcaption><span data-id>{near ? '20 m bar' : '200 m bar'}</span><button type="button" onClick={() => zoom(!near)} data-testid="minimap-zoom">{near ? 'Whole site' : 'Around the rover'}</button></figcaption>
    </figure>
  );
}
