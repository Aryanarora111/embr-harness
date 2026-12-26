import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { get, loadTerrain, post, waitJob } from '../api/client';
import type { Comparison, Job, Replay as ReplayData, ReplayBrief, RoverModel, Series, Terrain, World } from '../api/client';
import { LineChart } from '../components/Chart';
import { Download } from '../components/Download';
import { Pause, Play } from '../components/Icons';
import { EventList, EventTicks } from '../components/Timeline';
import { Badge, Id, Num, Shared } from '../components/Value';
import { num, sentence } from '../lib/format';
import { AreaOutline, groundOf, INK, Marker, Path, TrailLayer } from '../scene/Overlays';
import { View } from '../scene/View';
import type { PoseSource } from '../scene/View';
import { loadTrails, useStore } from '../store';
import type { Camera } from '../store';
import { metricLabel } from './Live';

interface Loaded { r: ReplayData; s: Series; terrain: Terrain; world: World; rover: RoverModel }

async function load(id: string): Promise<Loaded> {
  const r = await get<ReplayData>(`/api/replays/${id}`);
  const [s, terrain, world, rover] = await Promise.all([get<Series>(`/api/replays/${id}/series?hz=10`), loadTerrain(r.terrain_id), get<World>(`/api/replays/${id}/world`), get<RoverModel>(`/api/rovers/${r.rover}/model`)]);
  return { r, s, terrain, world, rover };
}

const clockSubs = new Set<() => void>();

function sample(s: Series, t: number): { pos: number[]; quat: number[]; k: number } | null {
  const T = s.columns.t as number[];
  if (!T.length) return null;
  const at = T[0] + t;
  let lo = 0;
  let hi = T.length - 1;
  while (lo < hi) {
    const m = (lo + hi + 1) >> 1;
    if (T[m] <= at) lo = m;
    else hi = m - 1;
  }
  const b = Math.min(lo + 1, T.length - 1);
  const f = b > lo ? Math.min(1, Math.max(0, (at - T[lo]) / (T[b] - T[lo]))) : 0;
  const g = (c: string) => s.columns[c][lo]! * (1 - f) + s.columns[c][b]! * f;
  const q = ['qw', 'qx', 'qy', 'qz'].map(g);
  const n = Math.hypot(...q);
  return { pos: ['px', 'py', 'pz'].map(g), quat: q.map((v) => v / n), k: lo };
}

function Side({ which, d, time, t, camera }: { which: 'A' | 'B'; d: Loaded; time: React.RefObject<number>; t: number; camera: Camera }) {
  const { theme, layers, trails } = useStore();
  useEffect(loadTrails, []);
  const ground = useMemo(() => groundOf(d.terrain), [d]);
  const source = useMemo<PoseSource>(() => ({ pose: () => sample(d.s, time.current), moved: () => [], subscribe: (f) => { clockSubs.add(f); return () => clockSubs.delete(f); } }), [d, time]);
  const trail = useMemo(() => (d.s.columns.px as number[]).map((x, i) => [x, d.s.columns.py[i]!, d.s.columns.pz[i]! + 0.02] as [number, number, number]).filter((_, i) => i % 3 === 0), [d]);
  const k = sample(d.s, t)?.k ?? 0;
  const from = { provenance: 'SENSOR', source: d.s.source } as const;
  return (
    <section className={`side-by s${which === 'A' ? 0 : 1}`} data-testid={`replay-${which}`}>
      <header><h2><i className={which === 'A' ? 's0' : 's1'} />{which}: {sentence(d.r.controller)}</h2><Id>seed {d.r.seed}</Id><span className="pill" data-testid="recording-label">Recording</span>{d.r.result && <span className={d.r.result.success ? 'pill done' : 'pill failed'}>{sentence(d.r.result.success ? 'succeeded' : d.r.result.outcome)}</span>}<Download id={d.r.id} /></header>
      <div className="view">
        <View id={`replay${which}`} label={`Recorded episode ${which}`} source={source} terrain={d.terrain} world={d.world} rover={d.rover} theme={theme} camera={camera} layers={layers} active={false}>
          {trails && layers.trail && trails.crs === d.terrain.manifest.frame.crs && <TrailLayer routes={trails.routes} terrain={d.terrain} ground={ground} theme={theme} />}
          <Path points={trail} color={which === 'A' ? '#257de0' : '#f47230'} width={3} opacity={0.9} />
          {d.world.goal && <Marker x={d.world.goal[0]} y={d.world.goal[1]} r={0.35} ground={ground} color={INK[theme].goal} pin={1.1} />}
          {d.world.search_area && <AreaOutline area={d.world.search_area} ground={ground} theme={theme} />}
        </View>
        <dl className="hud"><div><dt>Speed</dt><dd><Shared v={d.s.columns.speed[k]} unit="m/s" from={from} /></dd></div><div><dt>Hottest</dt><dd><Shared v={d.s.columns.thermal_max[k]} unit="degC" from={from} digits={0} /></dd></div><div><dt>Driver</dt><dd>{sentence(d.s.columns.kind[k] ?? 'none')}</dd></div></dl>
      </div>
    </section>
  );
}

function Exact({ r, onDone }: { r: ReplayBrief; onDone: () => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const notify = useStore((q) => q.notify);
  const busy = job !== null && !['done', 'failed', 'cancelled', 'interrupted'].includes(job.state);
  const run = async () => {
    try {
      const { job_id } = await post<{ job_id: string }>(`/api/replays/${r.id}/verify`);
      setJob({ id: job_id, kind: 'verify', state: 'queued', message: null });
      setJob(await waitJob(job_id, setJob));
      onDone();
    } catch (e) {
      setJob(null);
      notify(e);
    }
  };
  const res = job?.result;
  return (
    <div className="exact"><button onClick={() => void run()} disabled={busy} data-testid="verify">{busy ? 'Running it again' : 'Check exact replay'}</button>
      {res ? <span data-testid="verify-result">{res.exact ? 'Exact.' : 'Not exact.'} Largest difference <Num e={res.max_position_error} digits={9} /> over <Num e={res.ticks_compared} /> ticks</span>
        : job?.state === 'failed' ? <span className="warn" data-id>{job.message}</span> : <span className="fine">{r.verified_exact === null ? 'Runs the recorded commands through physics again and compares every pose.' : r.verified_exact ? 'Checked before: exact.' : 'Checked before: not exact.'}</span>}</div>
  );
}

export function Replay() {
  const { scenarios, worlds, notify, focusReplay, set } = useStore();
  const [list, setList] = useState<ReplayBrief[] | null>(null);
  const [ids, setIds] = useState<[string | null, string | null]>([focusReplay, null]);
  const [a, setA] = useState<Loaded | null>(null);
  const [b, setB] = useState<Loaded | null>(null);
  const [cmp, setCmp] = useState<Comparison | null>(null);
  const [t, setT] = useState(0);
  const [playing, play] = useState(false);
  const [rate, setRate] = useState(4);
  const [camera, setCamera] = useState<Camera>('chase');
  const time = useRef(0);
  const [form, setForm] = useState({ scenario: 'quail-drive', seed: '11', controllers: 'both' });
  const [job, setJob] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    const l = await get<ReplayBrief[]>('/api/replays');
    setList(l);
    return l;
  }, []);
  useEffect(() => { refresh().then((l) => setIds(([x, y]) => [x ?? l[0]?.id ?? null, y])).catch(notify); set({ focusReplay: null }); }, [refresh, notify, set]);
  useEffect(() => { setA(null); if (ids[0]) load(ids[0]).then(setA).catch(notify); }, [ids[0], notify]); // eslint-disable-line
  useEffect(() => { setB(null); if (ids[1]) load(ids[1]).then(setB).catch(notify); }, [ids[1], notify]); // eslint-disable-line
  useEffect(() => { setCmp(null); if (ids[0] && ids[1]) get<Comparison>(`/api/replays/compare?a=${ids[0]}&b=${ids[1]}`).then(setCmp).catch(notify); }, [ids[0], ids[1], notify]); // eslint-disable-line
  const span = Math.max(num(a?.r.duration) ?? 0, num(b?.r.duration) ?? 0, 0.1);
  const seek = useCallback((v: number) => { time.current = v; setT(v); clockSubs.forEach((f) => f()); }, []);
  useEffect(() => { seek(0); play(false); }, [ids, seek]);
  useEffect(() => {
    if (!playing) return;
    let id = 0;
    let last = performance.now();
    let shown = 0;
    const f = (now: number) => {
      time.current = Math.min(span, time.current + ((now - last) / 1000) * rate);
      last = now;
      clockSubs.forEach((q) => q());
      if (now - shown > 100) { shown = now; setT(time.current); }
      if (time.current >= span) { setT(span); play(false); } else id = requestAnimationFrame(f);
    };
    id = requestAnimationFrame(f);
    return () => cancelAnimationFrame(id);
  }, [playing, span, rate]);
  const sc = scenarios.find((s) => s.id === form.scenario) ?? scenarios[0];
  const two = sc?.task === 'drive' && form.controllers === 'both';
  const record = async () => {
    try {
      const made: string[] = [];
      for (const c of two ? ['classical', 'baseline'] : [form.controllers === 'both' ? 'classical' : form.controllers]) {
        setJob(`Running ${sentence(c).toLowerCase()}`);
        const { job_id } = await post<{ job_id: string }>('/api/replays', { scenario: sc.id, scenario_version: sc.version, seed: Number(form.seed), controller: c });
        const j = await waitJob(job_id);
        if (!j.replay_id) throw new Error(j.message ?? 'The episode was not recorded');
        made.push(j.replay_id);
      }
      await refresh();
      setIds([made[0], made[1] ?? null]);
    } catch (e) {
      notify(e);
    } finally {
      setJob(null);
    }
  };
  const t0 = (d: Loaded) => (d.s.columns.t[0] as number) ?? 0;
  const option = (r: ReplayBrief) => <option key={r.id} value={r.id}>{r.title}, seed {r.seed}, {r.controller}{r.live ? ', live' : ''}, {r.created_utc.slice(5, 16).replace('T', ' ')}</option>;
  const keys = [...new Set([...Object.keys(a?.r.result?.metrics ?? {}), ...Object.keys(b?.r.result?.metrics ?? {})])];
  return (
    <main className="page split replay">
      <div className="rail">
        <form onSubmit={(e) => { e.preventDefault(); void record(); }}>
          <h2>Record an episode</h2><p className="fine">Runs in the background, faster than real time.</p>
          <label>Scenario<select value={sc?.id} onChange={(e) => setForm({ ...form, scenario: e.target.value })} data-testid="record-scenario">{scenarios.map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}</select></label>
          <div className="row"><label>World seed<input type="number" min={0} max={4999999} required value={form.seed} onChange={(e) => setForm({ ...form, seed: e.target.value })} data-testid="record-seed" /></label>
            <label>Driver<select value={sc?.task === 'drive' ? form.controllers : 'classical'} onChange={(e) => setForm({ ...form, controllers: e.target.value })} data-testid="record-driver">{sc?.task === 'drive' && <option value="both">Both, same world</option>}
              {(worlds?.controllers[sc?.task ?? 'drive'] ?? []).filter((c) => c.available && !['hold', 'manual'].includes(c.name)).map((c) => <option key={c.name} value={c.name}>{c.label}</option>)}</select></label></div>
          <button className="primary" disabled={!!job || !sc} data-testid="record">{job ?? 'Record'}</button>
        </form>
        <h2>Compare</h2>
        <label>Episode A<select value={ids[0] ?? ''} onChange={(e) => setIds([e.target.value || null, ids[1]])} data-testid="pick-a"><option value="">None</option>{list?.map(option)}</select></label>
        <label>Episode B<select value={ids[1] ?? ''} onChange={(e) => setIds([ids[0], e.target.value || null])} data-testid="pick-b"><option value="">None</option>{list?.map(option)}</select></label>
        {cmp && <div className={cmp.same_world ? 'verdict' : 'verdict bad'} data-testid="same-world"><strong>{cmp.same_world ? 'Same world' : 'Different worlds'}</strong><p>{cmp.note.replace(/^[^:]*: /, '').replace(/^./, (q) => q.toUpperCase())}</p></div>}
        {a && <Exact key={a.r.id} r={a.r} onDone={() => void refresh()} />}
      </div>
      <div className="body">
        {!a && <div className="blank"><h1>{ids[0] ? 'Loading the recording' : 'No recording yet'}</h1>{!ids[0] && <p>Every finished live session is recorded. You can also record an episode in the background, or two controllers in the same world.</p>}</div>}
        {a && (
          <>
            <div className={b ? 'views two' : 'views'}><Side key={a.r.id} which="A" d={a} time={time} t={t} camera={camera} />{b && <Side key={b.r.id} which="B" d={b} time={time} t={t} camera={camera} />}</div>
            <div className="transport">
              <button className="icon" aria-label={playing ? 'Pause' : 'Play'} onClick={() => { if (!playing && time.current >= span) seek(0); play(!playing); }} data-testid="play">{playing ? <Pause /> : <Play />}</button>
              <div className="track scrub"><div className="fill" style={{ width: `${(100 * t) / span}%` }} /><EventTicks events={a.r.events} t0={t0(a)} span={span} /><input type="range" min={0} max={span} step={0.1} value={t} aria-label="Time" onChange={(e) => seek(Number(e.target.value))} data-testid="scrub" /></div>
              <span className="clock"><Shared v={t} unit="s" as="clock" from={{ provenance: 'SIM_STATE', source: 'playback time' }} /></span>
              <div className="seg">{[1, 4, 10].map((r) => <button key={r} className={rate === r ? 'on' : ''} aria-pressed={rate === r} onClick={() => setRate(r)}><span data-id>{r}×</span></button>)}</div>
              <div className="seg">{(['chase', 'top', 'free'] as Camera[]).map((c) => <button key={c} className={camera === c ? 'on' : ''} aria-pressed={camera === c} onClick={() => setCamera(c)}>{sentence(c)}</button>)}</div>
            </div>
            {cmp && b && (
              <section className="sep"><header><h3>Distance between A and B</h3><p>{cmp.diverged_at.value === null ? <>They stay within <Num e={cmp.divergence_threshold} />.</> : <>More than <Num e={cmp.divergence_threshold} /> apart from <Num e={cmp.diverged_at} as="clock" /> on. Largest: <Num e={cmp.max_separation} digits={1} /></>} <Badge of="COMPUTED" /></p></header>
                <LineChart x={cmp.separation.time_s} y={cmp.separation.metres} unit="m" cursor={t} onPick={seek} mark={num(cmp.diverged_at)} source={cmp.separation.source} /></section>
            )}
            <div className="lower">
              {keys.length > 0 && <table className="wide" data-testid="metrics"><thead><tr><th>Judged after the end</th><th className="r"><i className="s0" />A</th>{b && <th className="r"><i className="s1" />B</th>}</tr></thead>
                <tbody>{keys.map((k) => <tr key={k}><td>{metricLabel(k)}</td><td className="r"><Num e={a.r.result?.metrics[k]} /></td>{b && <td className="r"><Num e={b.r.result?.metrics[k]} /></td>}</tr>)}</tbody></table>}
              <div className="logs"><section><h3>{b ? 'Events in A' : 'Events'}</h3><EventList events={a.r.events} t0={t0(a)} onPick={(v) => seek(Math.max(0, v))} /></section>{b && <section><h3>Events in B</h3><EventList events={b.r.events} t0={t0(b)} onPick={(v) => seek(Math.max(0, v))} /></section>}</div>
            </div>
          </>
        )}
      </div>
    </main>
  );
}
