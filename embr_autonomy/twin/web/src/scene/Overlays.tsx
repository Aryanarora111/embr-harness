import { useFrame, useThree } from '@react-three/fiber';
import { useEffect, useLayoutEffect, useMemo, useRef } from 'react';
import type { RefObject } from 'react';
import * as THREE from 'three';
import { Line2 } from 'three/addons/lines/Line2.js';
import { LineGeometry } from 'three/addons/lines/LineGeometry.js';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import type { Coverage, DebugTruth, Route, StateMessage, Terrain, Track } from '../api/client';
import { inferno, thermalScale } from '../lib/color';
import { enuToThree, surfaceHeight } from '../lib/frame';
import { onPatch } from '../lib/geo';
import type { XY } from '../lib/geo';
import type { Theme } from '../store';
import { live } from '../stream';

export const INK: Record<Theme, Record<'route' | 'goal' | 'warm' | 'done' | 'estimate' | 'truth' | 'lidar' | 'seen' | 'area' | 'given', string>> = {
  light: { route: '#1864ab', goal: '#1864ab', warm: '#d9480f', done: '#2b8a3e', given: '#5b6573', estimate: '#1864ab', truth: '#7048e8', lidar: '#0b7285', seen: '#4dabf7', area: '#343a40' },
  dark: { route: '#74c0fc', goal: '#74c0fc', warm: '#ff7a3d', done: '#51cf66', given: '#8b97a6', estimate: '#74c0fc', truth: '#9775fa', lidar: '#66d9e8', seen: '#74c0fc', area: '#ced4da' },
};

export type Ground = (x: number, y: number, up?: number) => [number, number, number];
export const groundOf = (t: Terrain): Ground => (x, y, up = 0) => [x, y, surfaceHeight(t.heights, t.manifest.grid, x, y) + up];

/** A polyline with a width in pixels. */
export function Path({ points, color, width = 2, dashed = false, opacity = 1, name = '' }: { points: [number, number, number][]; color: string; width?: number; dashed?: boolean; opacity?: number; name?: string }) {
  const { size, invalidate } = useThree();
  const line = useMemo(() => new Line2(new LineGeometry(), new LineMaterial({ transparent: true })), []);
  useLayoutEffect(() => {
    if (points.length < 2) return void (line.visible = false);
    line.visible = true;
    line.geometry.dispose();
    line.geometry = new LineGeometry();
    line.geometry.setPositions(points.flat());
    line.computeLineDistances();
    invalidate();
  }, [points, line, invalidate]);
  useLayoutEffect(() => {
    const m = line.material;
    m.color.set(color);
    m.linewidth = width;
    m.opacity = opacity;
    if (m.dashed !== dashed) {
      m.dashed = dashed;
      m.needsUpdate = true;
    }
    m.dashSize = 0.22;
    m.gapSize = 0.16;
    m.resolution.set(size.width, size.height);
  }, [color, width, dashed, opacity, size, line]);
  useEffect(() => () => {
    line.geometry.dispose();
    line.material.dispose();
  }, [line]);
  return <primitive object={line} name={name} />;
}

function drape(g: Ground, pts: [number, number][], up: number, every = 0.4): [number, number, number][] {
  const out: [number, number, number][] = [];
  for (let i = 0; i + 1 < pts.length; i++) {
    const [a, b] = [pts[i], pts[i + 1]];
    const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / every));
    for (let k = 0; k < n; k++) out.push(g(a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n, up));
  }
  if (pts.length) out.push(g(...pts[pts.length - 1], up));
  return out;
}

const circle = (g: Ground, x: number, y: number, r: number, up = 0.05): [number, number, number][] =>
  Array.from({ length: 41 }, (_, i) => g(x + r * Math.cos((i * Math.PI) / 20), y + r * Math.sin((i * Math.PI) / 20), up));

/** Lidar rays and thermal bins, in the rover's body frame, updated with every message. */
export function SensorRays({ site, lidar, thermal, theme }: { site: number[]; lidar: boolean; thermal: boolean; theme: Theme }) {
  const rays = useMemo(() => new THREE.BufferGeometry(), []);
  const hits = useMemo(() => new THREE.BufferGeometry(), []);
  const fan = useMemo(() => new THREE.BufferGeometry(), []);
  const seen = useRef(-1);
  useFrame(() => {
    const m = live.now;
    if (!m || m.seq === seen.current) return;
    seen.current = m.seq;
    const l = m.sensors.lidar;
    const seg: number[] = [];
    const pts: number[] = [];
    l.ranges_m.forEach((r, i) => {
      const a = l.angles_rad[i];
      if (r === null || a === null) return;
      const p = [site[0] + r * Math.cos(a), site[1] + r * Math.sin(a), site[2]];
      seg.push(...site, ...p);
      if (l.max_range_m !== null && r < 0.98 * l.max_range_m) pts.push(...p);
    });
    rays.setAttribute('position', new THREE.Float32BufferAttribute(seg, 3));
    hits.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
    const th = m.sensors.thermal;
    const amb = m.values.ambient.value;
    const max = m.values.thermal_max.value;
    const pos: number[] = [];
    const col: number[] = [];
    if (typeof amb === 'number' && typeof max === 'number') {
      const scale = thermalScale(amb, max);
      const half = th.angles_rad.length > 1 ? Math.abs((th.angles_rad[1] ?? 0) - (th.angles_rad[0] ?? 0)) / 2 : 0.1;
      th.temps_c.forEach((t, i) => {
        const a = th.angles_rad[i];
        const r = th.ranges_m[i];
        if (t === null || a === null || r === null) return;
        const c = inferno(scale(t)).map((v) => (v / 255) ** 2.2);
        const at = (rr: number, aa: number) => [rr * Math.cos(aa), rr * Math.sin(aa), -0.02];
        const [p, q, u, v] = [at(r - 0.18, a - half * 0.86), at(r + 0.12, a - half * 0.86), at(r + 0.12, a + half * 0.86), at(r - 0.18, a + half * 0.86)];
        pos.push(...p, ...q, ...u, ...p, ...u, ...v);
        for (let k = 0; k < 6; k++) col.push(...c);
      });
    }
    fan.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    fan.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  });
  useEffect(() => () => [rays, hits, fan].forEach((g) => g.dispose()), [rays, hits, fan]);
  return (
    <>
      <lineSegments geometry={rays} visible={lidar} frustumCulled={false}><lineBasicMaterial color={INK[theme].lidar} transparent opacity={0.22} depthWrite={false} /></lineSegments>
      <points geometry={hits} visible={lidar} frustumCulled={false}><pointsMaterial color={INK[theme].lidar} size={6} sizeAttenuation={false} /></points>
      <mesh geometry={fan} visible={thermal} frustumCulled={false}><meshBasicMaterial vertexColors transparent opacity={0.9} side={THREE.DoubleSide} depthTest={false} /></mesh>
    </>
  );
}

/** Cells the thermal sensor has looked at, draped on the ground. */
export function CoverageLayer({ coverage, ground, theme }: { coverage: Coverage; ground: Ground; theme: Theme }) {
  const { nx, ny, area } = coverage;
  const geometry = useMemo(() => {
    const g = new THREE.PlaneGeometry(1, 1, 28, 24);
    const p = g.getAttribute('position');
    for (let i = 0; i < p.count; i++) {
      const x = area[0] + (p.getX(i) + 0.5) * (area[2] - area[0]);
      const y = area[1] + (p.getY(i) + 0.5) * (area[3] - area[1]);
      p.setXYZ(i, ...ground(x, y, 0.045));
    }
    return g;
  }, [area[0], area[1], area[2], area[3], ground]); // eslint-disable-line
  const texture = useMemo(() => {
    const t = new THREE.DataTexture(new Uint8Array(nx * ny * 4), nx, ny);
    t.magFilter = THREE.LinearFilter;
    return t;
  }, [nx, ny]);
  const { invalidate } = useThree();
  useLayoutEffect(() => {
    const c = new THREE.Color(INK[theme].seen);
    const d = texture.image.data as Uint8Array;
    for (let i = 0; i < nx * ny; i++) d.set([255 * c.r, 255 * c.g, 255 * c.b, coverage.seen[i] === '1' ? (theme === 'dark' ? 46 : 58) : 0], 4 * i);
    texture.needsUpdate = true;
    invalidate();
  }, [coverage, texture, theme, nx, ny, invalidate]);
  return <mesh geometry={geometry} renderOrder={1}><meshBasicMaterial map={texture} transparent depthWrite={false} /></mesh>;
}

export function AreaOutline({ area, ground, theme }: { area: readonly number[]; ground: Ground; theme: Theme }) {
  const [x0, y0, x1, y1] = area;
  const pts = useMemo(() => drape(ground, [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]], 0.06), [x0, y0, x1, y1, ground]);
  return <Path points={pts} color={INK[theme].area} width={1.6} dashed opacity={0.8} />;
}

export function Marker({ x, y, r, ground, color, width = 2.4, pin = 0, dashed = false }: { x: number; y: number; r: number; ground: Ground; color: string; width?: number; pin?: number; dashed?: boolean }) {
  const ring = useMemo(() => circle(ground, x, y, r), [x, y, r, ground]);
  const post = useMemo(() => [ground(x, y, 0.02), ground(x, y, pin)] as [number, number, number][], [x, y, pin, ground]);
  return (
    <>
      <Path points={ring} color={color} width={width} dashed={dashed} />
      {pin > 0 && <Path points={post} color={color} width={width} />}
    </>
  );
}

const TRAIL_UP = 0.09; // drawn this far above the ground, so the ground does not cover it

/** Mapped ways, draped on the ground. Same local frame as the rover pose: map coordinates minus the patch centre. */
export function TrailLayer({ routes, terrain, ground, theme }: { routes: Route[]; terrain: Terrain; ground: Ground; theme: Theme }) {
  const runs = useMemo(() => routes.flatMap((r) => onPatch(r.xy, terrain.manifest.frame, terrain.manifest.grid).map((run, i) => ({ key: `${r.name}${i}`, main: !r.alternative_to, pts: drape(ground, run as XY[], TRAIL_UP), under: drape(ground, run as XY[], 0.03) }))), [routes, terrain, ground]);
  const casing = theme === 'dark' ? '#10151b' : '#ffffff';
  return (
    <>
      {runs.map((r) => (
        <group key={r.key}>
          <Path points={r.under} color={casing} width={r.main ? 7 : 5} opacity={0.75} />
          <Path points={r.pts} color={theme === 'dark' ? '#ff7a3d' : '#d9480f'} width={r.main ? 3.6 : 2} name={r.main ? 'trail' : 'alternative'} />
        </group>
      ))}
    </>
  );
}

export function RouteLayer({ route, ground, theme }: { route: StateMessage['route']; ground: Ground; theme: Theme }) {
  const key = route.path.map((p) => p.map((v) => v.toFixed(2)).join()).join(';');
  const pts = useMemo(() => drape(ground, route.path as [number, number][], 0.08), [key, ground]); // eslint-disable-line
  return (
    <>
      <Path points={pts} color={INK[theme].route} width={3} />
      {route.goal && route.goal_kind !== 'hot spot' && <Marker x={route.goal[0]} y={route.goal[1]} r={0.35} ground={ground} color={INK[theme].goal} pin={route.goal_kind === 'viewpoint' ? 0 : 1.1} />}
    </>
  );
}

/** What the rover believes about its own position: heading tick and one-sigma circle. */
export function EstimateLayer({ e, ground, theme }: { e: StateMessage['estimate']; ground: Ground; theme: Theme }) {
  if (e.x === null || e.y === null || e.yaw === null) return null;
  const tip: [number, number] = [e.x + 1.15 * Math.cos(e.yaw), e.y + 1.15 * Math.sin(e.yaw)];
  return (
    <>
      <Marker x={e.x} y={e.y} r={Math.max(e.sigma_m ?? 0, 0.05)} ground={ground} color={INK[theme].estimate} width={1.6} />
      <Path points={drape(ground, [[e.x, e.y], tip], 0.07)} color={INK[theme].estimate} width={1.6} />
    </>
  );
}

export function TrackLayer({ tracks, ground, theme }: { tracks: StateMessage['tracks']; ground: Ground; theme: Theme }) {
  const c = INK[theme];
  const ring = (t: Track, color: string, r: number, pin: number, dashed = false) =>
    <Marker key={`${t.key}-${color}`} x={t.x} y={t.y} r={r} ground={ground} color={color} pin={pin} dashed={dashed} width={t.active ? 3.4 : 2.4} />;
  return (
    <>
      {tracks.candidates.map((t) => ring(t, c.warm, 0.45, 0.9))}
      {tracks.registered.map((t) => ring(t, c.done, Math.max(0.35, t.sigma_m ?? 0), 1.2))}
      {tracks.unconfirmed.map((t) => ring(t, c.given, 0.45, 0, true))}
    </>
  );
}

export function TruthLayer({ truth, ground, theme }: { truth: DebugTruth; ground: Ground; theme: Theme }) {
  return (
    <>
      {truth.hotspots.map((h, i) => (
        <group key={i}>
          <Marker x={h.x} y={h.y} r={h.sigma_m} ground={ground} color={INK[theme].truth} dashed width={2.6} pin={0.7} />
          <Marker x={h.x} y={h.y} r={2 * h.sigma_m} ground={ground} color={INK[theme].truth} dashed width={1.2} />
        </group>
      ))}
    </>
  );
}

/** Moves DOM labels with the points they belong to. */
export function TagProjector({ tags, layer }: { tags: { key: string; at: [number, number, number] }[]; layer: RefObject<HTMLDivElement | null> }) {
  const { camera, size } = useThree();
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    for (const t of tags) {
      const el = layer.current?.querySelector<HTMLElement>(`[data-tag="${t.key}"]`);
      if (!el) continue;
      v.set(...enuToThree(...t.at)).project(camera);
      const on = v.z < 1 && Math.abs(v.x) < 1.05 && Math.abs(v.y) < 1.05;
      el.style.visibility = on ? 'visible' : 'hidden';
      el.style.transform = `translate(-50%, -100%) translate(${((v.x + 1) / 2) * size.width}px, ${((1 - v.y) / 2) * size.height}px)`;
    }
  });
  return null;
}
