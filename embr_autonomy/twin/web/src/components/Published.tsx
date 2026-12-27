import type { Envelope } from '../api/client';
import { num, percent } from '../lib/format';
import { RiskMap, RouteTable } from './SiteMaps';
import { Badge, Id, Num } from './Value';

export interface PublishedForecast {
  name: string; title: string; controller: string; rover: string; prior: string; code: string; started: string; task: string; note: string; risk_default: string | null; has_routes: boolean;
  scenarios: { name: string; title: string; episodes: Envelope; success: Envelope; ci90: Envelope; collision: Envelope; got_stuck: Envelope; against_nominal: Envelope }[];
  drivers: { name: string; clear: boolean; difference: Envelope; ci90: Envelope }[];
}

/** A committed study: the odds of each scenario over all plausible rovers and places. */
export function Published({ f }: { f: PublishedForecast }) {
  const rows = [...f.scenarios].sort((a, b) => (num(b.success) ?? 0) - (num(a.success) ?? 0));
  return (
    <article className="result" data-testid="published">
      <header className="pagehead"><div><h1>Quail Ridge odds: {f.task === 'mission' ? 'a whole search mission' : 'one drive'}</h1><p data-id>{f.title}</p>
        <p className="fine">Controller <Id>{f.controller}</Id>, rover range <Id>{f.rover}</Id>, world <Id>{f.prior}</Id>, code <Id>{f.code}</Id>, <Id>{f.started.slice(0, 10)}</Id></p></div></header>
      <h3>Success in each scenario <Badge of="COMPUTED" /></h3>
      <div className="outcomes">
        <div className="axis" aria-hidden="true">{[0, 25, 50, 75, 100].map((v) => <span key={v} data-id style={{ left: `${v}%` }}>{v}%</span>)}</div>
        {rows.map((r) => {
          const c = Array.isArray(r.ci90.value) ? (r.ci90.value as number[]) : null;
          return (
            <div key={r.name} className="orow">
              <span className="olabel" data-id>{r.title}</span>
              <div className="obars">{[0, 25, 50, 75, 100].map((v) => <u key={v} style={{ left: `${v}%` }} />)}
                <div className="obar" aria-label={`${r.title}: ${percent(r.success)}, range ${percent(r.ci90)}`}><b className="s0" style={{ width: `${100 * (num(r.success) ?? 0)}%` }} />
                  {c && <em style={{ left: `${100 * c[0]}%`, width: `${100 * (c[1] - c[0])}%` }} />}</div></div>
              <span className="oval"><Num e={r.success} as="percent" /></span>
            </div>
          );
        })}
      </div>
      <table className="wide"><thead><tr><th>Scenario</th><th className="r" data-id>90% range</th><th className="r">Hits something</th><th className="r">Stuck at some point</th><th className="r">Against a dry day</th><th className="r">{f.task === 'mission' ? 'Missions' : 'Drives'}</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.name}><td data-id>{r.title}</td><td className="r"><Num e={r.ci90} as="percent" /></td><td className="r"><Num e={r.collision} as="percent" /></td>
          <td className="r"><Num e={r.got_stuck} as="percent" /></td><td className="r">{r.against_nominal.value === null ? '' : <Num e={r.against_nominal} as="percent" />}</td><td className="r"><Num e={r.episodes} /></td></tr>)}</tbody></table>
      {f.has_routes && <RouteTable key={`r${f.name}`} f={f} />}
      {f.risk_default && <RiskMap key={f.name} f={f} />}
      {f.drivers.length > 0 && <><h3>What moves the odds most</h3>
        <table className="wide"><thead><tr><th>From its low third to its high third</th><th className="r">Change in success</th><th className="r" data-id>90% range</th></tr></thead>
          <tbody>{f.drivers.map((d) => <tr key={d.name}><td>{d.name}</td><td className="r"><Num e={d.difference} as="percent" /></td><td className="r"><Num e={d.ci90} as="percent" /></td></tr>)}</tbody></table></>}
      <blockquote data-id>{f.note}</blockquote>
    </article>
  );
}
