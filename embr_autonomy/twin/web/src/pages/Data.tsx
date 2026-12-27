import { useEffect, useMemo, useState } from 'react';
import { get } from '../api/client';
import type { Registry } from '../api/client';
import { Badge, Id, Num, Shared } from '../components/Value';
import { AS_STORED, sentence } from '../lib/format';
import { useStore } from '../store';

export function Data() {
  const { worlds, notify } = useStore();
  const [reg, setReg] = useState<Registry | null>(null);
  const [q, setQ] = useState('');
  const [only, setOnly] = useState<'all' | 'unknown'>('all');
  const [prior, setPrior] = useState('quail_ridge_corridor_v2');
  useEffect(() => void get<Registry>('/api/registry').then(setReg).catch(notify), [notify]);
  const rows = useMemo(() => (reg?.parameters ?? []).filter((p) => (only === 'all' || (p.value.value === null && !p.text) || p.source_kind === 'UNKNOWN')
    && `${p.id} ${p.note} ${p.source_kind}`.toLowerCase().includes(q.toLowerCase())), [reg, q, only]);
  const pr = worlds?.priors.find((p) => p.name === prior) ?? worlds?.priors[0];
  return (
    <main className="page data">
      <section>
        <header className="pagehead"><div><h1>Rover parameters</h1><p>What is known about the physical rover, and where it comes from. {reg && <>Calibration: {sentence(reg.calibration_state)}.</>}</p></div>
          <div className="filters"><input type="search" placeholder="Find a parameter" aria-label="Find a parameter" value={q} onChange={(e) => setQ(e.target.value)} />
            <div className="seg">{(['all', 'unknown'] as const).map((k) => <button key={k} className={only === k ? 'on' : ''} aria-pressed={only === k} onClick={() => setOnly(k)}>{k === 'all' ? 'All' : 'Unknown only'}</button>)}</div></div></header>
        <div className="scroll">
          <table className="wide" data-testid="registry">
            <thead><tr><th>Parameter</th><th className="r">Value</th><th>Label</th><th>Source</th><th>Confidence</th><th>Calibration</th></tr></thead>
            <tbody>{rows.map((p) => (
              <tr key={p.id} title={p.note}><td><Id>{p.id}</Id></td>
                <td className="r">{p.text ? <span data-id className="text">{p.text}</span> : <Num e={p.value} digits={AS_STORED} />}</td>
                <td><Badge of={p.text && p.source_kind !== 'UNKNOWN' ? 'SOURCE' : p.value.provenance} /></td>
                <td>{sentence(p.source_kind)}<small data-id>{p.value.source}</small></td><td>{sentence(p.confidence)}</td><td>{sentence(p.calibration_status)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      </section>
      <section>
        <header className="pagehead"><div><h1>Terrain</h1><p>Height data the worlds are cut from. The outline of the area of interest and its waypoints are estimated.</p></div></header>
        <div className="cards">{worlds?.terrains.map((t) => (
          <article key={t.id}><h2 data-id>{t.sources[0].name}</h2>
            <dl><div><dt>Posts every</dt><dd><Shared v={t.grid.dx} unit="m" from={t} digits={0} /></dd></div><div><dt>Grid system</dt><dd><Id>{t.frame.crs}</Id></dd></div>
              <div><dt>Height datum</dt><dd data-id>{t.frame.vertical_datum}</dd></div><div><dt>Flown</dt><dd data-id>{t.sources[0].acquired ?? 'not stated'}</dd></div><div><dt>Licence</dt><dd data-id>{t.sources[0].licence}</dd></div>
              <div><dt>Fingerprint</dt><dd><Id title={t.heights_sha256}>{t.heights_sha256.slice(0, 12)}</Id></dd></div></dl>
            <p className="fine" data-id>{t.sources[0].attribution}</p></article>
        ))}</div>
      </section>
      <section>
        <header className="pagehead"><div><h1>World assumptions</h1><p data-id>{pr?.summary}</p></div>
          <select value={pr?.name} onChange={(e) => setPrior(e.target.value)} aria-label="Scene prior">{worlds?.priors.map((p) => <option key={p.name}>{p.name}</option>)}</select></header>
        <div className="scroll"><table className="wide">
          <thead><tr><th>Parameter</th><th>Distribution</th><th>Label</th><th>Basis</th><th>How to measure it</th></tr></thead>
          <tbody>{pr?.parameters.map((p) => (
            <tr key={p.name}><td><Id>{p.name}</Id></td>
              <td>{sentence(p.distribution)} {Object.entries(p.numbers).map(([k, v]) => <span key={k} className="kv">{k.replace('_', ' ')} <Shared v={v} unit="" from={p} /></span>)}</td>
              <td><Badge of={p.provenance} /></td><td data-id>{p.source}</td><td data-id>{p.estimate_by ?? 'not stated'}</td></tr>
          ))}</tbody></table></div>
      </section>
    </main>
  );
}
