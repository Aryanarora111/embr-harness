import { useEffect, useMemo, useRef, useState } from 'react';
import type { Mode, Terrain } from '../api/client';
import { Close, Layers as LayersIcon } from '../components/Icons';
import { ControlPanel, EStopButton, MissionPanel, RobotPanel, SensorPanel } from '../components/Panels';
import { Download } from '../components/Download';
import { GroundLegend, useTint } from '../components/Ground';
import { Minimap } from '../components/Minimap';
import { Timeline } from '../components/Timeline';
import { Badge, Id, Num, Shared } from '../components/Value';
import { sentence } from '../lib/format';
import { AreaOutline, CoverageLayer, EstimateLayer, groundOf, Marker, INK, RouteLayer, SensorRays, TagProjector, TrackLayer, TrailLayer, TruthLayer } from '../scene/Overlays';
import { high } from '../scene/quality';
import { View } from '../scene/View';
import type { PoseSource } from '../scene/View';
import { onPatch } from '../lib/geo';
import { go, loadTrails, useStore } from '../store';
import type { Camera, Layer, Shade } from '../store';
import { listeners, live, setTruth, start } from '../stream';

/** Between two messages the drawn pose is interpolated, one message behind, so motion looks even. */
const liveSource: PoseSource = {
  pose: () => {
    const { now, before, at, every } = live;
    if (!now || now.robot.pos_enu.some((v) => v === null)) return null;
    const f = before && !now.control.paused ? Math.min(1, (performance.now() - at) / Math.max(every, 8)) : 1;
    const a = before?.robot ?? now.robot;
    const mix = (p: readonly (number | null)[], q: readonly (number | null)[]) => {
      const sign = p.length === 4 && p.reduce((sum: number, v, i) => sum + v! * q[i]!, 0) < 0 ? -1 : 1;
      return q.map((v, i) => sign * p[i]! * (1 - f) + v! * f);
    };
    const quat = mix(a.quat_wxyz, now.robot.quat_wxyz);
    const n = Math.hypot(...quat);
    return { pos: mix(a.pos_enu, now.robot.pos_enu), quat: quat.map((v) => v / n) };
  },
  moved: () => live.now?.robot.moved_rocks ?? [],
  subscribe: (f) => {
    listeners.add(f);
    return () => listeners.delete(f);
  },
};

const LAYERS: [Layer, string][] = [['route', 'Planned route and goal'], ['trail', 'Pine Trail and other ways'], ['minimap', 'Small map'], ['tracks', 'Hot spots found'], ['coverage', 'Ground already seen'], ['estimate', 'Rover position estimate'],
  ['lidar', 'Lidar'], ['thermal', 'Thermal readings'], ['objects', 'Trees, rocks and logs'], ['contours', 'Contours and grid'], ['collision', 'Collision shapes']];
const SHADES: [Shade, string][] = [['height', 'Height'], ['slope', 'Slope'], ['risk', 'Forecast risk']];

function LayerMenu() {
  const { layers, toggle, shade, set } = useStore();
  const [open, setOpen] = useState(false);
  return (
    <div className="menu">
      <button aria-expanded={open} onClick={() => setOpen(!open)} data-testid="layers"><LayersIcon />Layers</button>
      {open && (
        <div className="pop">
          {LAYERS.map(([k, label]) => <label key={k}><input type="checkbox" checked={layers[k]} onChange={() => toggle(k)} />{label}</label>)}
          <fieldset className="shades"><legend>Colour the ground by</legend><div className="seg">{SHADES.map(([k, label]) => <button type="button" key={k} className={shade === k ? 'on' : ''} aria-pressed={shade === k} onClick={() => set({ shade: k })} data-testid={`shade-${k}`}>{label}</button>)}</div></fieldset>
          <hr />
          <label className="truth"><input type="checkbox" checked={layers.truth} onChange={(e) => setTruth(e.target.checked)} data-testid="truth-toggle" />Ground truth (debug)</label>
          <p className="fine">The rover, terrain and objects are drawn where the simulation has them. Contour lines are <span data-id>0.25 m</span> apart, the grid <span data-id>10 m</span>.</p>
          {!high && <p className="fine">Software renderer: shadows, fine rover detail and full sharpness are off.</p>}
        </div>
      )}
    </div>
  );
}

function StartCard() {
  const { scenarios, starting, worlds, offline } = useStore();
  const [id, setId] = useState('');
  const [seed, setSeed] = useState('11');
  const [mode, setMode] = useState<Mode>('classical');
  const s = scenarios.find((q) => q.id === id) ?? scenarios[0];
  if (!s) return offline ? <div className="start" data-testid="offline"><h1>No backend</h1><p className="about">This page shows nothing until the simulation server answers. Start it with ./run_demo.sh, then wait here.</p></div>
    : <p className="empty">Waiting for the backend</p>;
  const options = (worlds?.controllers[s.task] ?? []).filter((c) => c.available && c.name !== 'baseline');
  return (
    <form className="start" onSubmit={(e) => { e.preventDefault(); void start(s.id, Number(seed), mode); }}>
      <h1>Start a simulation</h1>
      <label>Scenario
        <select value={s.id} onChange={(e) => setId(e.target.value)} data-testid="start-scenario">{scenarios.map((q) => <option key={q.id} value={q.id}>{q.title}</option>)}</select>
      </label>
      <p className="about" data-id>{s.description}</p>
      <div className="row">
        <label>World seed<input type="number" min={0} max={4999999} step={1} value={seed} onChange={(e) => setSeed(e.target.value)} required data-testid="start-seed" /></label>
        <label>First driver<select value={mode} onChange={(e) => setMode(e.target.value as Mode)} data-testid="start-mode">{options.map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}</select></label>
      </div>
      <button className="primary" disabled={starting} data-testid="start">{starting ? 'Building the world' : 'Start'}</button>
      <p className="fine">The same seed always builds the same world. To change what is in it, open the <a href="#lab">Scenario Lab</a>.</p>
    </form>
  );
}

const METRICS: Record<string, string> = {
  time: 'Time', path_length: 'Path length', hotspots_found: 'Hot spots found', hotspots_present: 'Hot spots present', false_registrations: 'False records', double_registrations: 'Listed twice',
  repeats_rejected: 'Repeats rejected', home_error: 'Distance from home', area_seen: 'Area seen', max_tilt: 'Largest tilt', longest_contact: 'Longest contact with an obstacle', obstacle_contact_time: 'Time touching obstacles',
  distance_to_goal: 'Distance to goal', position_estimate_error: 'Position estimate error', safety_interventions: 'Control ticks limited by safety',
};
export const metricLabel = (k: string): string => METRICS[k] ?? sentence(k);

function Debrief() {
  const d = useStore((q) => q.debrief);
  const set = useStore((q) => q.set);
  const [closed, close] = useState<string | null>(null);
  if (!d || closed === d.replay_id) return null;
  const r = d.result;
  return (
    <aside className="debrief" data-testid="debrief">
      <header><h2>{r.success ? 'Episode succeeded' : 'Episode did not succeed'}</h2><button className="icon" aria-label="Close" onClick={() => close(d.replay_id)}><Close /></button></header>
      <p data-id>{sentence(r.outcome)}{r.reason ? `: ${r.reason}` : ''}. {r.assisted ? 'A person drove part of it.' : 'No one took over.'}</p>
      <dl>{Object.entries(r.metrics).map(([k, e]) => <div key={k}><dt>{metricLabel(k)}</dt><dd><Num e={e} /></dd></div>)}</dl>
      <footer><span className="fine">Judged on simulator truth after the end <Badge of="COMPUTED" /></span>
        {d.replay_id && <Download id={d.replay_id} />}
        <button onClick={() => { set({ focusReplay: d.replay_id }); go('replay'); }}>Open replay</button></footer>
    </aside>
  );
}

function LiveView({ terrain }: { terrain: Terrain }) {
  const { state: s, world, rover, layers, camera, theme, coverage, truth, set, shade, risk, trails } = useStore();
  const tagBox = useRef<HTMLDivElement>(null);
  const [home, recentre] = useState(0);
  const ground = useMemo(() => groundOf(terrain), [terrain]);
  useEffect(loadTrails, []);
  const { tint, steep } = useTint(terrain, shade, risk, theme);
  const ways = trails && trails.crs === terrain.manifest.frame.crs && layers.trail ? trails : null;
  const trailHere = useMemo(() => !!ways?.routes.some((r) => onPatch(r.xy, terrain.manifest.frame, terrain.manifest.grid).length), [ways, terrain]);
  const tags = useMemo(() => {
    if (!s) return [];
    const out: { key: string; at: [number, number, number]; cls: string; node: React.ReactNode }[] = [];
    if (layers.tracks) {
      s.tracks.registered.forEach((t) => out.push({ key: `r${t.key}`, at: ground(t.x, t.y, 1.25), cls: 'done', node: <><Id>#{t.key}</Id> <Shared v={t.temp_c} unit="degC" digits={0} from={{ ...s.tracks, provenance: 'SENSOR' }} /></> }));
      s.tracks.candidates.forEach((t) => out.push({ key: `c${t.key}`, at: ground(t.x, t.y, 0.95), cls: 'warm', node: <>Heat <Shared v={t.temp_c} unit="degC" digits={0} from={{ ...s.tracks, provenance: 'SENSOR' }} /></> }));
    }
    if (layers.route && s.route.goal && s.route.goal_kind && s.route.goal_kind !== 'hot spot') out.push({ key: 'goal', at: ground(...(s.route.goal as [number, number]), 1.15), cls: 'goal', node: sentence(s.route.goal_kind) });
    if (truth) truth.hotspots.forEach((h, i) => out.push({ key: `t${i}`, at: ground(h.x, h.y, 0.75), cls: 'truth', node: <>True spot <Shared v={h.peak_c} unit="degC" digits={0} from={truth} />{h.buried ? ' buried' : ''}</> }));
    return out;
  }, [s, truth, ground, layers.tracks, layers.route]);
  if (!rover) return null;
  const moving = !!s && !s.control.paused && (s.control.mode !== 'hold' || Math.abs(s.robot.vel_body[0] ?? 0) > 0.01);
  return (
    <div className={truth ? 'view has-truth' : 'view'} data-testid="view">
      <View id="live" label="Three-dimensional view of the rover on the terrain" source={liveSource} terrain={terrain} world={world} rover={rover} theme={theme} camera={camera} home={home} layers={layers} active={moving} tint={tint}
        onRover={<SensorRays site={rover.sites.lidar} lidar={layers.lidar} thermal={layers.thermal} theme={theme} />}>
        {ways && <TrailLayer routes={ways.routes} terrain={terrain} ground={ground} theme={theme} />}
        {world?.search_area && layers.coverage && <AreaOutline area={world.search_area} ground={ground} theme={theme} />}
        {coverage && layers.coverage && <CoverageLayer coverage={coverage} ground={ground} theme={theme} />}
        {world?.goal && layers.route && !s?.route.goal && <Marker x={world.goal[0]} y={world.goal[1]} r={0.35} ground={ground} color={INK[theme].goal} pin={1.1} />}
        {s && layers.route && <RouteLayer route={s.route} ground={ground} theme={theme} />}
        {s && layers.estimate && <EstimateLayer e={s.estimate} ground={ground} theme={theme} />}
        {s && layers.tracks && <TrackLayer tracks={s.tracks} ground={ground} theme={theme} />}
        {truth && <TruthLayer truth={truth} ground={ground} theme={theme} />}
        <TagProjector tags={tags} layer={tagBox} />
      </View>
      <div className="tags" ref={tagBox}>{tags.map((t) => <span key={t.key} data-tag={t.key} className={`tag ${t.cls}`}>{t.node}</span>)}</div>
      <div className="viewbar">
        <div className="seg" role="group" aria-label="Camera">
          {(['chase', 'top', 'free'] as Camera[]).map((c) => <button key={c} aria-pressed={camera === c} className={camera === c ? 'on' : ''} onClick={() => { set({ camera: c }); recentre((n) => n + 1); }}>{sentence(c)}</button>)}
        </div>
        <LayerMenu />
      </div>
      {truth && (
        <div className="truthbar" data-testid="truth-banner"><strong>Ground truth (debug)</strong><span>Hidden from the rover</span>
          <span>Estimate off by <Shared v={truth.estimate_error_m} unit="m" from={truth} /></span><span>Ground friction <Shared v={truth.ground_friction} unit="1" digits={2} from={truth} /></span></div>
      )}
      <div className="mapstack">
        {layers.minimap && <Minimap terrain={terrain} world={world} s={s} />}
        {ways && <p className="credit" data-id data-testid="trail-credit">{trailHere ? 'Pine Trail' : 'Pine Trail is not on this ground'} · {ways.attribution}, {ways.licence}</p>}
      </div>
      <GroundLegend terrain={terrain} steep={steep} />
      <Debrief />
    </div>
  );
}

export function Live() {
  const { session, state: s, terrain, events, starting, drawer, link } = useStore();
  if (!session || !terrain) return <main className="live idle">{starting ? <div className="start"><h1>Building the world</h1><p className="about">Sampling ground, trees, rocks and hot spots, then setting the rover down.</p></div> : <StartCard />}</main>;
  return (
    <main className="live">
      <div className={drawer === 'left' ? 'side left open' : 'side left'}>{s ? <><MissionPanel s={s} /><ControlPanel s={s} /></> : <p className="empty">Waiting for the first message</p>}</div>
      <div className="centre">
        {link === 'lost' && <p className="lost" role="alert">Connection lost. Values are old. Trying again.</p>}
        <LiveView terrain={terrain} />
        {s && <Timeline s={s} events={events} />}
        <div className="phone"><EStopButton /></div>
      </div>
      <div className={drawer === 'right' ? 'side right open' : 'side right'}>{s && <><RobotPanel s={s} /><SensorPanel s={s} /></>}</div>
    </main>
  );
}
