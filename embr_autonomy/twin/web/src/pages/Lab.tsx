import { useEffect, useMemo, useState } from 'react';
import { get, loadTerrain, post } from '../api/client';
import type { Envelope, PlacedObstacle, RandomParameter, Scenario, ScenarioSpec, Terrain } from '../api/client';
import { HeightMap } from '../components/HeightMap';
import { Badge, Id, Num, Shared } from '../components/Value';
import { sentence } from '../lib/format';
import { go, useStore } from '../store';
import { start } from '../stream';

type Tool = 'select' | 'goal' | 'hotspot' | 'rock' | 'log' | 'tree';
interface Patch { provenance: 'SOURCE'; source: string; spacing_m: number; half_size_m: number; nrow: number; ncol: number; heights: number[]; max_slope: Envelope }
type Picked = { kind: 'obstacle' | 'hotspot'; i: number } | null;

const spec = (s: Scenario): ScenarioSpec => {
  const { schema_version: _a, version: _b, status: _c, origin: _d, created_utc: _e, ...rest } = structuredClone(s);
  return rest;
};
const round = (v: number, d = 2): number => Number(v.toFixed(d));
const TOOLS: [Tool, string][] = [['select', 'Select'], ['goal', 'Goal'], ['hotspot', 'Hot spot'], ['rock', 'Rock'], ['log', 'Log'], ['tree', 'Tree']];
const NEW: Record<'rock' | 'log' | 'tree', Omit<PlacedObstacle, 'x' | 'y'>> = {
  rock: { kind: 'rock', size_m: 0.6, length_m: null, yaw_deg: 0 }, log: { kind: 'log', size_m: 0.3, length_m: 3, yaw_deg: 30 }, tree: { kind: 'tree', size_m: 0.35, length_m: 14, yaw_deg: 0 },
};

function Field({ label, value, onChange, step = 0.1, min }: { label: string; value: number; onChange: (v: number) => void; step?: number; min?: number }) {
  return <label>{label}<input type="number" step={step} min={min} value={value} onChange={(e) => e.target.value !== '' && onChange(Number(e.target.value))} /></label>;
}

export function Lab() {
  const { scenarios, worlds, theme, set, notify, starting } = useStore();
  const [base, setBase] = useState<Scenario | null>(null);
  const [d, setD] = useState<ScenarioSpec | null>(null);
  const [aoi, setAoi] = useState<Terrain | null>(null);
  const [patch, setPatch] = useState<Patch | null>(null);
  const [tool, setTool] = useState<Tool>('select');
  const [picked, pick] = useState<Picked>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [filter, setFilter] = useState('');
  const open = (s: Scenario) => { setBase(s); setD(spec(s)); pick(null); setTool('select'); };
  useEffect(() => { if (!d && scenarios.length) open(scenarios[0]); }, [scenarios, d]);
  const terrainId = d?.terrain_id;
  const [trails, setTrails] = useState<{ attribution: string; licence: string; routes: { name: string; xy: number[][] }[] } | null>(null);
  useEffect(() => { get<typeof trails>('/api/trails/quail_ridge').then(setTrails).catch(() => setTrails(null)); }, []);
  useEffect(() => { if (terrainId) loadTerrain(terrainId, `?stride=${terrainId === 'cop30' ? 1 : 10}`).then(setAoi).catch(notify); }, [terrainId, notify]);
  const E = d?.start?.mode === 'fixed' ? d.start.E : null;
  const N = d?.start?.mode === 'fixed' ? d.start.N : null;
  useEffect(() => {
    if (!terrainId || E == null || N == null) return setPatch(null);
    get<Patch>(`/api/terrain/${terrainId}/patch?E=${E}&N=${N}`).then(setPatch).catch((e) => { setPatch(null); notify(e); });
  }, [terrainId, E, N, notify]);
  useEffect(() => {
    if (!d) return;
    const t = setTimeout(() => post<{ ok: boolean; problem: string | null }>('/api/scenarios/validate', d).then((r) => setProblem(r.problem)).catch((e) => setProblem(e.message)), 250);
    return () => clearTimeout(t);
  }, [d]);
  const prior = useMemo(() => worlds?.priors.find((p) => p.name === d?.prior), [worlds, d?.prior]);
  if (!d || !base) return <main className="page"><p className="empty">Waiting for scenarios</p></main>;

  const patchD = (p: Partial<ScenarioSpec>) => setD({ ...d, ...p });
  const spots = d.hotspots ?? [];
  const things = d.obstacles ?? [];
  const params = d.random_parameters ?? [];
  const changed = JSON.stringify(d) !== JSON.stringify(spec(base));
  const builtIn = scenarios.some((s) => s.id === d.id && s.origin === 'built_in');
  const place = (u: number, v: number) => {
    if (!patch) return;
    const x = round(u - patch.half_size_m);
    const y = round(patch.half_size_m - v);
    if (tool === 'goal' && d.task === 'drive') patchD({ goal: { mode: 'fixed', x, y } });
    else if (tool === 'hotspot') { patchD({ hotspots: [...spots, { x, y, peak_c: 250, sigma_m: 0.35, buried: false }], ...(d.task === 'search' ? { hotspot_count: null } : {}) }); pick({ kind: 'hotspot', i: spots.length }); }
    else if (tool === 'rock' || tool === 'log' || tool === 'tree') { patchD({ obstacles: [...things, { ...NEW[tool], x, y }] }); pick({ kind: 'obstacle', i: things.length }); }
    else pick(null);
  };
  const save = async (): Promise<Scenario | null> => {
    try {
      const s = await post<Scenario>('/api/scenarios', d);
      set({ scenarios: await get<Scenario[]>('/api/scenarios') });
      open(s);
      return s;
    } catch (e) {
      notify(e);
      return null;
    }
  };
  const setParam = (name: string, p: RandomParameter | null) => patchD({ random_parameters: [...params.filter((q) => q.name !== name), ...(p ? [p] : [])] });
  const o = picked?.kind === 'obstacle' ? things[picked.i] : null;
  const h = picked?.kind === 'hotspot' ? spots[picked.i] : null;
  const setO = (p: Partial<PlacedObstacle>) => patchD({ obstacles: things.map((q, i) => (i === picked!.i ? { ...q, ...p } : q)) });
  const g = aoi?.manifest.grid;
  const line = (xy: number[][]) => xy.map(([e, n]) => `${e - g!.west_center_E},${g!.north_center_N - n}`).join(' ');

  return (
    <main className="page lab">
      <div className="rail">
        <h2>Scenarios</h2>
        <ul className="list" data-testid="scenario-list">{scenarios.map((s) => <li key={s.id}><button className={base.id === s.id ? 'on' : ''} onClick={() => open(s)}><b>{s.title}</b><span>{s.origin === 'built_in' ? 'Built in' : 'Yours'}, <Id>v{s.version}</Id>, {s.task}</span></button></li>)}</ul>
      </div>
      <div className="maps">
        <section>
          <header className="pagehead"><div><h1>Where it starts</h1><p>{d.start?.mode === 'fixed' ? 'Fixed point. Click the map to move it.' : 'Sampled from the seed. Click the map to fix the start instead.'}</p></div>
            {d.start?.mode === 'fixed' && <button onClick={() => patchD({ start: { mode: 'sampled' }, obstacles: [], hotspots: [], goal: d.task === 'drive' ? { mode: 'sampled' } : { mode: 'none' }, ...(d.task === 'search' && spots.length ? { hotspot_count: spots.length } : {}) })}>Sample the start</button>}</header>
          {aoi && g && (
            <HeightMap heights={aoi.heights} nrow={g.nrow} ncol={g.ncol} spacing={g.dx} theme={theme} label="Map of the area of interest" onPick={(u, v) => patchD({ start: { mode: 'fixed', E: round(g.west_center_E + u, 1), N: round(g.north_center_N - v, 1), yaw_deg: null } })}>
              {trails?.routes.map((r) => <polyline key={r.name} className="trail" points={line(r.xy)}><title>{sentence(r.name)}</title></polyline>)}
              {aoi.manifest.waypoints.map((w) => { const x = w.E - g.west_center_E; const y = g.north_center_N - w.N; return <g key={w.name} className="way"><circle cx={x} cy={y} r="26" /><text x={x + 42} y={y + 24}>{sentence(w.name.replace('_est', ''))}</text></g>; })}
              {E != null && N != null && <g className="startpt"><circle cx={E - g.west_center_E} cy={g.north_center_N - N} r="60" /><circle className="dot" cx={E - g.west_center_E} cy={g.north_center_N - N} r="16" /></g>}
            </HeightMap>
          )}
          <p className="fine">{aoi && <><Num e={{ value: ((g!.ncol - 1) * g!.dx) / 1000, unit: 'km', provenance: 'SOURCE', source: aoi.manifest.source }} digits={1} /> wide. </>}Waypoints are estimated, not surveyed.{trails && <span data-id data-testid="trail-credit"> Pine Trail (line): {trails.attribution}, {trails.licence}.</span>}</p>
        </section>
        <section>
          <header className="pagehead"><div><h1>What stands there</h1><p>{patch ? <>Steepest slope on this patch <Num e={patch.max_slope} digits={0} />. Sampled trees and rocks are added on top.</> : 'Fix the start to place things by hand.'}</p></div></header>
          {patch && (
            <>
              <div className="seg tools">{TOOLS.filter(([t]) => t !== 'goal' || d.task === 'drive').map(([t, label]) => <button key={t} className={tool === t ? 'on' : ''} aria-pressed={tool === t} onClick={() => setTool(t)}>{label}</button>)}
                <button disabled title="The physics world has one ground friction for the whole patch. Set ground.friction below.">Slippery zone</button></div>
              <HeightMap heights={patch.heights} nrow={patch.nrow} ncol={patch.ncol} spacing={patch.spacing_m} theme={theme} label="Map of the start patch" contour={0.5} onPick={place}>
                <g transform={`translate(${patch.half_size_m} ${patch.half_size_m}) scale(1 -1)`}>
                  {d.search_area && <rect className="area" x={d.search_area[0]} y={d.search_area[1]} width={d.search_area[2] - d.search_area[0]} height={d.search_area[3] - d.search_area[1]} />}
                  <path className="rovermark" d="M-0.7 -0.47H0.7V0.47H-0.7Z" /><circle className="clear" r="1.6" />
                  {d.goal?.mode === 'fixed' && <g className="goalmark"><circle cx={d.goal.x!} cy={d.goal.y!} r="1" /><circle className="dot" cx={d.goal.x!} cy={d.goal.y!} r="0.3" /></g>}
                  {things.map((q, i) => {
                    const p = { className: `thing ${q.kind} ${picked?.kind === 'obstacle' && picked.i === i ? 'on' : ''}`, onClick: (e: React.MouseEvent) => { e.stopPropagation(); setTool('select'); pick({ kind: 'obstacle', i }); } };
                    return q.kind === 'log' ? <g key={i} {...p} transform={`translate(${q.x} ${q.y}) rotate(${q.yaw_deg ?? 0})`}><rect x={-(q.length_m ?? 0) / 2} y={-q.size_m / 2} width={q.length_m ?? 0} height={q.size_m} rx={q.size_m / 2} /><rect className="hit" x={-(q.length_m ?? 0) / 2} y={-0.8} width={q.length_m ?? 0} height={1.6} /></g>
                      : <g key={i} {...p}>{q.kind === 'tree' && <circle className="crown" cx={q.x} cy={q.y} r={Math.max(1.2, 0.18 * (q.length_m ?? 0))} />}<circle cx={q.x} cy={q.y} r={Math.max(q.size_m / 2, 0.25)} /><circle className="hit" cx={q.x} cy={q.y} r="1" /></g>;
                  })}
                  {spots.map((q, i) => <g key={i} className={`thing heat ${picked?.kind === 'hotspot' && picked.i === i ? 'on' : ''}`} onClick={(e) => { e.stopPropagation(); setTool('select'); pick({ kind: 'hotspot', i }); }}><circle className="glow" cx={q.x} cy={q.y} r={2 * q.sigma_m} /><circle cx={q.x} cy={q.y} r="0.35" /><circle className="hit" cx={q.x} cy={q.y} r="1" /></g>)}
                </g>
              </HeightMap>
            </>
          )}
          {o && <div className="inspect"><h3>{sentence(o.kind)}</h3><Field label="East, m" value={o.x} onChange={(x) => setO({ x })} /><Field label="North, m" value={o.y} onChange={(y) => setO({ y })} /><Field label={o.kind === 'tree' ? 'Trunk, m' : 'Diameter, m'} value={o.size_m} step={0.05} min={0.08} onChange={(size_m) => setO({ size_m })} />
            {o.kind !== 'rock' && <Field label={o.kind === 'log' ? 'Length, m' : 'Height, m'} value={o.length_m ?? 1} step={0.5} min={0.5} onChange={(length_m) => setO({ length_m })} />}{o.kind === 'log' && <Field label="Angle, °" value={o.yaw_deg ?? 0} step={5} onChange={(yaw_deg) => setO({ yaw_deg })} />}
            <button onClick={() => { patchD({ obstacles: things.filter((_, i) => i !== picked!.i) }); pick(null); }}>Remove</button></div>}
          {h && <div className="inspect"><h3>Hot spot</h3><Field label="Peak above air, °C" value={h.peak_c} step={10} min={30} onChange={(peak_c) => patchD({ hotspots: spots.map((q, i) => (i === picked!.i ? { ...q, peak_c } : q)) })} /><Field label="Size, m" value={h.sigma_m} step={0.05} min={0.05} onChange={(sigma_m) => patchD({ hotspots: spots.map((q, i) => (i === picked!.i ? { ...q, sigma_m } : q)) })} />
            <label className="check"><input type="checkbox" checked={h.buried ?? false} onChange={(e) => patchD({ hotspots: spots.map((q, i) => (i === picked!.i ? { ...q, buried: e.target.checked } : q)) })} />Buried</label>
            <button onClick={() => { const rest = spots.filter((_, i) => i !== picked!.i); patchD({ hotspots: rest, ...(d.task === 'search' && !rest.length ? { hotspot_count: 3 } : {}) }); pick(null); }}>Remove</button></div>}
        </section>
      </div>
      <form className="props" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <h2>Settings</h2>
        <label>Name<input value={d.title} onChange={(e) => patchD({ title: e.target.value })} data-testid="scenario-title" /></label>
        <label>Id<input value={d.id} onChange={(e) => patchD({ id: e.target.value })} data-testid="scenario-id" /></label>
        <label>Task<select value={d.task} onChange={(e) => patchD(e.target.value === 'search' ? { task: 'search', goal: { mode: 'none' }, hotspot_count: spots.length ? null : 3, search_area: [-7, -6, 7, 6], time_budget_s: 1500 } : { task: 'drive', goal: { mode: 'sampled' }, hotspot_count: null, search_area: null, time_budget_s: 150 })}><option value="search">Search for hot spots</option><option value="drive">Drive to a point</option></select></label>
        <label>Rover<select value={d.rover} onChange={(e) => patchD({ rover: e.target.value })}>{worlds?.rovers.map((r) => <option key={r.name}>{r.name}</option>)}</select></label>
        <label>World assumptions<select value={d.prior} onChange={(e) => { const p = worlds!.priors.find((q) => q.name === e.target.value)!; patchD({ prior: p.name, terrain_id: p.terrain_id as ScenarioSpec['terrain_id'], random_parameters: [] }); }}>{worlds?.priors.map((p) => <option key={p.name}>{p.name}</option>)}</select></label>
        <div className="row">
          <Field label="Time budget, s" value={d.time_budget_s ?? 150} step={10} min={30} onChange={(time_budget_s) => patchD({ time_budget_s })} />
          {d.task === 'search' && !spots.length && <Field label="Hot spots" value={d.hotspot_count ?? 0} step={1} min={0} onChange={(hotspot_count) => patchD({ hotspot_count })} />}
        </div>
        <label className="check"><input type="checkbox" checked={d.sensor_degradation?.gnss_outage ?? false} onChange={(e) => patchD({ sensor_degradation: e.target.checked ? { gnss_outage: true } : {} })} />No satellite position during the run</label>
        <div className={problem ? 'verdict bad' : 'verdict'} role="status" data-testid="validation">{problem ? <span data-id>{problem}</span> : 'Valid'}</div>
        {builtIn && changed && <p className="fine">Built-in scenarios stay as they are. Change the id to save yours.</p>}
        <div className="buttons">
          <button className="primary" disabled={!!problem || builtIn} data-testid="scenario-save">{scenarios.some((s) => s.id === d.id) && !builtIn ? 'Save as new version' : 'Save scenario'}</button>
          <button type="button" disabled={changed || starting} title={changed ? 'Save first' : undefined} onClick={() => { go('live'); void start(base.id, 1, 'classical', base.version); }}>Start</button>
          <button type="button" disabled={changed} title={changed ? 'Save first' : undefined} onClick={() => { set({ focusCampaign: { scenario: base.id } }); go('forecast'); }}>Forecast</button>
        </div>
        <h2>Distributions <Badge of="ILLUSTRATIVE" /></h2>
        <input type="search" placeholder="Find a parameter" aria-label="Find a parameter" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <div className="dists">
          {prior?.parameters.filter((p) => p.name.includes(filter.toLowerCase()) && p.distribution !== 'allometric').map((p) => {
            const mine = params.find((q) => q.name === p.name);
            return (
              <div key={p.name} className={mine ? 'dist mine' : 'dist'}>
                <div><Id>{p.name}</Id>{mine ? <button type="button" onClick={() => setParam(p.name, null)}>Undo</button>
                  : <button type="button" onClick={() => { const n = p.numbers; const lo = n.low ?? n.min ?? n.value ?? 0; const hi = n.high ?? n.max ?? n.value ?? (n.median ?? 1) * 2; setParam(p.name, { name: p.name, distribution: 'uniform', low: lo, high: hi, source: 'ASSUMED: set in the scenario lab' }); }}>Change</button>}</div>
                {mine ? (
                  <div className="edit"><select value={mine.distribution} aria-label="Distribution" onChange={(e) => { const k = e.target.value as RandomParameter['distribution']; const lo = mine.low ?? mine.value ?? 0; const hi = mine.high ?? mine.value ?? 1;
                    setParam(p.name, { name: p.name, source: mine.source, distribution: k, ...(k === 'uniform' ? { low: lo, high: hi } : k === 'fixed' ? { value: (lo + hi) / 2 } : { mean: (lo + hi) / 2, sd: (hi - lo) / 4, low: lo, high: hi }) }); }}><option value="uniform">Uniform</option><option value="normal">Normal, clipped</option><option value="fixed">Fixed</option></select>
                    {(mine.distribution === 'uniform' ? (['low', 'high'] as const) : mine.distribution === 'fixed' ? (['value'] as const) : (['mean', 'sd', 'low', 'high'] as const)).map((k) => <label key={k}>{k}<input type="number" step="any" value={mine[k] ?? ''} onChange={(e) => setParam(p.name, { ...mine, [k]: e.target.value === '' ? null : Number(e.target.value) })} /></label>)}
                    <label className="src">Basis<input value={mine.source} onChange={(e) => setParam(p.name, { ...mine, source: e.target.value })} /></label></div>
                ) : <p className="fine">{sentence(p.distribution)} {Object.entries(p.numbers).map(([k, v]) => <span key={k} className="kv">{k} <Shared v={v} unit="" from={p} /></span>)}</p>}
              </div>
            );
          })}
        </div>
      </form>
    </main>
  );
}
