import { useCallback, useEffect, useState } from 'react';
import { get, post } from '../api/client';
import type { Campaign } from '../api/client';
import { OutcomeChart } from '../components/Chart';
import type { OutcomeRow } from '../components/Chart';
import { Published } from '../components/Published';
import type { PublishedForecast } from '../components/Published';
import { Badge, Id, Num } from '../components/Value';
import { num, sentence } from '../lib/format';
import { useStore } from '../store';

const ACTIVE = ['queued', 'running'];
const NAMES: Record<string, string> = { classical: 'Classical', baseline: 'Heading baseline', ppo: 'PPO', sac: 'SAC', hybrid: 'Hybrid' };

function Result({ c, onCancel }: { c: Campaign; onCancel: () => void }) {
  const series = c.results.map((r) => NAMES[r.controller]);
  const names = [...new Set(c.results.flatMap((r) => r.outcomes.map((o) => o.name)))].sort((a, b) => Number(b === 'success') - Number(a === 'success'));
  const outcomes: OutcomeRow[] = names.map((n) => ({ key: n, label: sentence(n), probs: c.results.map((r) => r.outcomes.find((o) => o.name === n) ?? null) }));
  const events: OutcomeRow[] = (c.results.find((r) => r.events.length)?.events ?? []).filter((e) => e.name !== 'timeout')
    .map((e) => ({ key: e.name, label: e.label, probs: c.results.map((r) => r.events.find((q) => q.name === e.name) ?? null) }));
  const done = c.results.reduce((s, r) => s + (num(r.finished) ?? 0), 0);
  const all = c.results.reduce((s, r) => s + (num(r.requested) ?? 0), 0);
  return (
    <article className="result" data-testid="campaign">
      <header className="pagehead"><div><h1>{c.title}</h1><p><Id>{c.scenario} v{c.scenario_version}</Id>, worlds from seed <Id>{c.seed_base}</Id> on, parameters <Id>{c.prior}</Id></p></div>
        <div className="statebox"><span className={`pill ${c.state}`} data-testid="campaign-state">{sentence(c.state)}</span>{ACTIVE.includes(c.state) && <button onClick={onCancel} data-testid="campaign-cancel">Cancel</button>}</div></header>
      {ACTIVE.includes(c.state) && <div className="meter tall" role="progressbar" aria-valuemin={0} aria-valuemax={all} aria-valuenow={done}><i style={{ width: `${(100 * done) / Math.max(all, 1)}%` }} /></div>}
      {c.message && <p className="warn" data-id>{c.message}</p>}
      <div className="heads">
        {c.results.map((r, i) => (
          <div key={r.controller} className="head"><h2><i className={`s${i}`} />{NAMES[r.controller]}</h2>
            <p className="hero"><Num e={r.success?.rate} as="percent" /><span>of episodes succeeded</span></p>
            <p><Num e={r.success?.count} /> of <Num e={r.finished} /> finished{num(r.finished) !== num(r.requested) && <>, <Num e={r.requested} /> requested</>}. 95% interval <Num e={r.success?.ci95} as="percent" /> <Badge of="COMPUTED" /></p>
            {r.travel_time_p50?.value != null && <p>Median time when it succeeds: <Num e={r.travel_time_p50} digits={0} /></p>}</div>
        ))}
      </div>
      {outcomes.length > 0 && <><h3>How episodes ended</h3><OutcomeChart rows={outcomes} series={series} /></>}
      {events.length > 0 && <><h3>What happened along the way</h3><OutcomeChart rows={events} series={series} /></>}
      {c.results.map((r) => r.conditioning && <blockquote key={r.controller} data-id data-testid="conditioning">{r.conditioning}</blockquote>)}
      {c.paired && (
        <section className="paired" data-testid="paired"><h3>Same worlds, {NAMES[c.paired.a]} against {NAMES[c.paired.b]}</h3>
          <table className="wide"><tbody>
            <tr><th>Worlds driven by both</th><td className="r"><Num e={c.paired.pairs} /></td></tr>
            <tr><th>Only {NAMES[c.paired.a]} succeeded</th><td className="r"><Num e={c.paired.only_a} /></td></tr>
            <tr><th>Only {NAMES[c.paired.b]} succeeded</th><td className="r"><Num e={c.paired.only_b} /></td></tr>
            <tr><th>Difference in success, 95% interval</th><td className="r"><Num e={c.paired.difference} as="percent" /> (<Num e={c.paired.difference_ci95} as="percent" />)</td></tr>
            <tr><th>Exact McNemar p-value</th><td className="r"><Num e={c.paired.p_value} digits={3} /></td></tr>
          </tbody></table><p className="fine">{c.paired.note}</p></section>
      )}
      {c.results.some((r) => r.seeds.length > 0) && (
        <details><summary>Episodes one by one</summary><table className="wide"><thead><tr><th>Seed</th>{series.map((n) => <th key={n}>{n}</th>)}</tr></thead>
          <tbody>{[...new Set(c.results.flatMap((r) => r.seeds.map((s) => s.seed)))].map((seed) => <tr key={seed}><td><Id>{seed}</Id></td>{c.results.map((r) => <td key={r.controller}>{sentence(r.seeds.find((s) => s.seed === seed)?.outcome ?? 'not run')}</td>)}</tr>)}</tbody></table></details>
      )}
    </article>
  );
}

export function Forecast() {
  const { scenarios, worlds, notify, focusCampaign, set } = useStore();
  const [list, setList] = useState<Campaign[]>([]);
  const [studies, setStudies] = useState<PublishedForecast[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [id, setId] = useState(focusCampaign?.scenario ?? 'quail-drive');
  const [n, setN] = useState('20');
  const [base, setBase] = useState('2000000');
  const [who, setWho] = useState<string[]>(['classical', 'baseline']);
  const load = useCallback(() => get<Campaign[]>('/api/campaigns').then(setList).catch(notify), [notify]);
  const s = scenarios.find((q) => q.id === id) ?? scenarios[0];
  const busy = list.some((c) => ACTIVE.includes(c.state));
  useEffect(() => { set({ focusCampaign: null }); void load(); get<PublishedForecast[]>('/api/forecasts').then(setStudies).catch(notify); }, [load, set, notify]);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => void load(), 1200);
    return () => clearInterval(t);
  }, [busy, load]);
  const options = (worlds?.controllers[s?.task ?? 'drive'] ?? []).filter((c) => !['hold', 'manual'].includes(c.name));
  const chosen = who.filter((w) => options.find((o) => o.name === w)?.available);
  const run = async () => {
    try {
      const r = await post<{ id: string }>('/api/campaigns', { scenario: s.id, scenario_version: s.version, n: Number(n), controllers: chosen, seed_base: Number(base) });
      setSel(r.id);
      await load();
    } catch (e) {
      notify(e);
    }
  };
  const study = studies.find((f) => f.name === sel) ?? (sel ? undefined : studies[0]);
  const shown = study ? undefined : list.find((c) => c.id === sel) ?? list[0];
  return (
    <main className="page split">
      <div className="rail">
        <form onSubmit={(e) => { e.preventDefault(); void run(); }}>
          <h2>New campaign</h2>
          <p className="fine">Runs many sampled worlds in the background and counts how each one ends.</p>
          <label>Scenario<select value={s?.id} onChange={(e) => setId(e.target.value)}>{scenarios.map((q) => <option key={q.id} value={q.id}>{q.title}</option>)}</select></label>
          <div className="row"><label>Worlds<input type="number" min={1} max={500} value={n} onChange={(e) => setN(e.target.value)} required data-testid="campaign-n" /></label>
            <label>First seed<input type="number" min={0} max={4999999} value={base} onChange={(e) => setBase(e.target.value)} required /></label></div>
          <fieldset><legend>Controllers, at most two</legend>
            {options.map((o) => <label key={o.name} title={o.reason ?? undefined} aria-disabled={!o.available}><input type="checkbox" disabled={!o.available || (!chosen.includes(o.name) && chosen.length >= 2)} checked={chosen.includes(o.name)}
              onChange={(e) => setWho(e.target.checked ? [...chosen, o.name] : chosen.filter((w) => w !== o.name))} />{o.label}{o.gate && !o.available && <small data-id>off: {o.gate} not verified</small>}</label>)}</fieldset>
          <button className="primary" disabled={!s || !chosen.length} data-testid="campaign-run">Run campaign</button>
        </form>
        {studies.length > 0 && <><h2>Finished studies</h2>
          <ul className="list">{studies.map((f) => <li key={f.name}><button className={study?.name === f.name ? 'on' : ''} onClick={() => setSel(f.name)} data-testid="study"><b data-id>{f.name.replace(/_/g, ' ')}</b><span data-id>{f.started.slice(0, 10)}, {f.controller}</span></button></li>)}</ul></>}
        <h2>Campaigns</h2>
        {list.length === 0 && <p className="empty">None yet. Run one to see how often a controller succeeds.</p>}
        <ul className="list">{list.map((c) => <li key={c.id}><button className={shown?.id === c.id ? 'on' : ''} onClick={() => setSel(c.id)}><b>{c.title}</b>
          <span>{sentence(c.state)}, {c.results.map((r, i) => <span key={r.controller}>{i > 0 && ' and '}<Num e={r.finished} /></span>)} of <Num e={c.results[0]?.requested} /></span></button></li>)}</ul>
      </div>
      <div className="body">{study ? <Published f={study} /> : shown ? <Result c={shown} onCancel={() => void post(`/api/campaigns/${shown.id}/cancel`).then(load).catch(notify)} />
        : <div className="blank"><h1>How often would it work?</h1><p>A campaign repeats a scenario in many sampled worlds. You get the share of episodes that end well, with an interval that shows how sure the count is. It says nothing about the real rover until the model is calibrated.</p></div>}</div>
    </main>
  );
}
