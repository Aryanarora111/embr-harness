import { useEffect, useMemo, useRef, useState } from 'react';
import { get, loadTerrain } from '../api/client';
import type { CorridorBrief, CorridorDay, Terrain } from '../api/client';
import { HeightMap } from '../components/HeightMap';
import { Pause, Play } from '../components/Icons';
import { AreaLayers, crop, frameBox } from '../components/Minimap';
import type { Window } from '../components/Minimap';
import { Badge, Id, Num, Shared } from '../components/Value';
import { sentence } from '../lib/format';
import { loadTrails, useStore } from '../store';
import type { Theme } from '../store';

const NAMES: Record<string, string> = { nominal: 'Dry day', slippery: 'Wet or loose ground', poor_gps: 'Poor GPS under trees', deadfall: 'Many fallen logs', blocked_trail: 'Log across the way', extra_payload: 'Extra load on top', weak_drive: 'Weak drive', steep: 'Steep parts' };
const title = (s: string) => NAMES[s] ?? sentence(s);
const key = (b: CorridorBrief) => `${b.set}/${b.scenario}/${b.day}`;

function sampleAt(d: CorridorDay, t: number): { E: number; N: number; yaw: number | null; bE: number | null; bN: number | null; leg: number } {
  const k = d.track;
  if (!k) { // only the starts of the legs are known: stay at the last one
    const leg = [...d.legs].reverse().find((q) => q.t <= t) ?? d.legs[0];
    return { E: leg.at[0], N: leg.at[1], yaw: null, bE: null, bN: null, leg: d.legs.indexOf(leg) };
  }
  let lo = 0;
  let hi = k.t.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (k.t[m] <= t) lo = m; else hi = m - 1; }
  return { E: k.E[lo], N: k.N[lo], yaw: k.yaw[lo] ?? null, bE: k.E_believed[lo] ?? null, bN: k.N_believed[lo] ?? null, leg: k.leg[lo] ?? 0 };
}

/** One map of the trip: the trail, where the rover went, where it needed a person, and where it is at the chosen time. */
function TripMap({ d, m, t, theme, close }: { d: CorridorDay; m: Window; t: number; theme: Theme; close?: boolean }) {
  const { trails } = useStore();
  const px = ((m.nrow - 1) * m.dx) / 520;
  const u = (E: number) => E - m.west;
  const v = (N: number) => m.north - N;
  const path = useMemo(() => (d.track ? d.track.E.map((E, i) => `${(E - m.west).toFixed(2)},${(m.north - d.track!.N[i]).toFixed(2)}`).join(' ') : ''), [d, m]);
  const now = sampleAt(d, t);
  return (
    <HeightMap heights={m.heights} nrow={m.nrow} ncol={m.ncol} spacing={m.dx} theme={theme} contour={close ? 0.5 : 10} label={close ? 'Map around the rover, north up' : 'Map of the whole trail, north up'}>
      <AreaLayers m={m} trails={trails && trails.crs === d.crs ? { ...trails, routes: trails.routes.filter((r) => !r.alternative_to) } : null} theme={theme} />
      {close && d.obstacles.filter((o) => d.continuous || o.leg === undefined || o.leg === now.leg).map((o, i) => o.kind === 'log'
        ? <rect key={i} className="obst log" x={-(o.length ?? 0) / 2} y={-o.size / 2} width={o.length ?? 0} height={o.size} transform={`translate(${u(o.E)} ${v(o.N)}) rotate(${(-(o.yaw ?? 0) * 180) / Math.PI})`} />
        : <circle key={i} className={`obst ${o.kind}`} cx={u(o.E)} cy={v(o.N)} r={o.size / 2} />)}
      {path && <polyline className="driven" points={path} />}
      {!d.track && d.legs.map((q) => <circle key={q.t} className="legdot" cx={u(q.at[0])} cy={v(q.at[1])} r={3 * px} />)}
      {d.help_places.map((h, i) => <g key={i} className="help" transform={`translate(${u(h.at[0])} ${v(h.at[1])}) scale(${px})`}><path d="M0-9 8 6H-8Z" /><title>{`${sentence(h.outcome)}`}</title></g>)}
      {now.bE !== null && now.bN !== null && close && <circle className="believed" cx={u(now.bE)} cy={v(now.bN)} r={5 * px} />}
      <path className="here" data-testid={close ? 'trip-rover-close' : 'trip-rover'} data-e={now.E} data-n={now.N} d={now.yaw === null ? 'M-6 0a6 6 0 1 0 12 0a6 6 0 1 0-12 0Z' : 'M10 0-7-7-3 0-7 7Z'}
        transform={`translate(${u(now.E)} ${v(now.N)}) rotate(${(-(now.yaw ?? 0) * 180) / Math.PI}) scale(${px * 1.2})`} />
    </HeightMap>
  );
}

function Trip({ d }: { d: CorridorDay }) {
  const { theme, trails, notify } = useStore();
  const [area, setArea] = useState<Terrain | null>(null);
  const [t, seek] = useState(0);
  const [playing, play] = useState(false);
  const [rate, setRate] = useState(60);
  const at = useRef(0);
  const span = Math.max(d.duration.value as number, 1);
  useEffect(() => { loadTerrain('hrdem1m', '?stride=2').then(setArea).catch(notify); }, [notify]);
  useEffect(() => { at.current = 0; seek(0); play(false); }, [d]);
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const id = setInterval(() => {
      const now = performance.now();
      at.current = Math.min(span, at.current + ((now - last) / 1000) * rate);
      last = now;
      seek(at.current);
      if (at.current >= span) play(false);
    }, 60);
    return () => clearInterval(id);
  }, [playing, rate, span]);
  const same = area?.manifest.frame.crs === d.crs;
  const whole = useMemo(() => {
    const line = trails?.routes.find((r) => !r.alternative_to)?.xy;
    return area && same && line ? crop(area, ...frameBox([...line, ...d.help_places.map((h) => h.at)], 40, 0.5)) : null;
  }, [area, same, trails, d]);
  const now = sampleAt(d, t);
  const [ce, cn] = [Math.round(now.E / 10) * 10, Math.round(now.N / 10) * 10]; // the close map moves in steps, so it is not redrawn all the time
  const near = useMemo(() => (area && same ? crop(area, ce - 30, cn - 30, ce + 30, cn + 30) : null), [area, same, ce, cn]);
  const from = { provenance: d.provenance, source: d.source };
  const go = (v: number) => { at.current = v; seek(v); };
  return (
    <article className="trip" data-testid="trip">
      <header className="pagehead"><div><h1>{title(d.scenario)}, trip <Id>{d.day + 1}</Id></h1><p>Set <Id>{d.set}</Id>, seed <Id>{d.seed}</Id>{d.controller && <>, controller <Id>{d.controller}</Id></>}{d.code && <>, code <Id>{d.code.slice(0, 12)}</Id></>}</p></div></header>
      <dl className="tripfacts">
        <div><dt>Helps from a person</dt><dd><Num e={d.helps} /></dd></div><div><dt>Distance along the trail</dt><dd><Num e={d.distance} digits={0} /></dd></div><div><dt>Time driving</dt><dd><Num e={d.duration} as="clock" /></dd></div>
        <div><dt>Helps per km</dt><dd><Num e={d.helps_per_km} digits={1} /></dd></div><div><dt>Pieces with a long lean on an obstacle</dt><dd><Num e={d.leaning_legs} /></dd></div>
      </dl>
      <div className="transport">
        <button className="icon" aria-label={playing ? 'Pause' : 'Play'} onClick={() => { if (!playing && t >= span) go(0); play(!playing); }} data-testid="trip-play">{playing ? <Pause /> : <Play />}</button>
        <div className="track scrub"><div className="fill" style={{ width: `${(100 * t) / span}%` }} />{d.help_places.map((h, i) => <i key={i} className="helptick" style={{ left: `${(100 * h.t) / span}%` }} />)}<input type="range" min={0} max={span} step={1} value={t} aria-label="Time" onChange={(e) => go(Number(e.target.value))} data-testid="trip-scrub" /></div>
        <span className="clock"><Shared v={t} unit="s" as="clock" from={{ provenance: 'SIM_STATE', source: 'playback time' }} /></span>
        <div className="seg">{[10, 60, 300].map((r) => <button key={r} className={rate === r ? 'on' : ''} aria-pressed={rate === r} onClick={() => setRate(r)}><span data-id>{r}×</span></button>)}</div>
      </div>
      <div className="tripmaps">
        <figure>{whole && <TripMap d={d} m={whole} t={t} theme={theme} />}<figcaption>The whole trail</figcaption></figure>
        <div>
          <figure>{near && <TripMap d={d} m={near} t={t} theme={theme} close />}<figcaption>Around the rover, <span data-id>60 m</span> wide. The ground is the lidar map; the simulated ground differs from it by a sampled error.</figcaption></figure>
          <ul className="key tripkey"><li><i className="k driven" />Driven</li><li><i className="k trailline" />Pine Trail</li><li><i className="k tri" />A person helped</li>{d.track && <li><i className="k ring" />Where it thinks it is</li>}</ul>
        </div>
      </div>
      {!d.track && <p className="warn" data-testid="no-track">This run did not store its path. Dots mark where each piece began, and a help is shown at the start of its piece.</p>}
      <p className="fine" data-id>{d.note}</p>
      <h3>Where it needed help <Badge of="COMPUTED" /></h3>
      {d.help_places.length === 0 ? <p>Nowhere. It went the whole way alone.</p> : (
        <table className="wide" data-testid="trip-helps"><thead><tr><th>Why</th><th className="r">Along the trail</th><th className="r">Time</th><th /></tr></thead>
          <tbody>{d.help_places.map((h, i) => <tr key={i}><td>{sentence(h.outcome)}</td><td className="r"><Shared v={h.along_m} unit="m" digits={0} from={from} /></td><td className="r"><Shared v={h.t} unit="s" as="clock" from={from} /></td><td className="r"><button onClick={() => go(Math.max(0, h.t - 5))}>Show</button></td></tr>)}</tbody></table>
      )}
      {trails && area && <p className="fine" data-id>Ground: {area.manifest.sources.map((q) => q.attribution).join('; ')}. Pine Trail: {trails.attribution}, {trails.licence}.</p>}
    </article>
  );
}

export function TrailDrive() {
  const notify = useStore((q) => q.notify);
  const [list, setList] = useState<CorridorBrief[] | null>(null);
  const [sel, select] = useState<string | null>(null);
  const [d, setD] = useState<CorridorDay | null>(null);
  useEffect(loadTrails, []);
  useEffect(() => { get<CorridorBrief[]>('/api/corridors').then((l) => { setList(l); select((s) => s ?? (l[0] ? key(l[0]) : null)); }).catch(notify); }, [notify]);
  useEffect(() => { setD(null); if (sel) get<CorridorDay>(`/api/corridors/${sel}`).then(setD).catch(notify); }, [sel, notify]);
  return (
    <main className="page split">
      <div className="rail">
        <h2>Trips along Pine Trail</h2>
        <p className="fine">From Upper Cascades to Quail Ridge in one go. Each trip is one simulated rover, ground and weather.</p>
        <ul className="list">{list?.map((b) => <li key={key(b)}><button className={sel === key(b) ? 'on' : ''} onClick={() => select(key(b))} data-testid="trip-pick"><b>{title(b.scenario)}, trip <Id>{b.day + 1}</Id></b><span><Num e={b.helps} /> {b.helps.value === 1 ? 'help' : 'helps'} in <Num e={b.distance} digits={0} />, <Id>{b.set}</Id></span></button></li>)}</ul>
        <p className="fine">New trips appear here when their run finishes: <code data-id>python -m embr_twin.eval.corridor --days 1 --out runs/corridor</code></p>
      </div>
      <div className="body">{d ? <Trip key={`${d.set}${d.scenario}${d.day}`} d={d} /> : <div className="blank"><h1>{list && !list.length ? 'No trips yet' : 'Loading'}</h1>{list && !list.length && <p>Run the command on the left. It takes several minutes for each trip.</p>}</div>}</div>
    </main>
  );
}
