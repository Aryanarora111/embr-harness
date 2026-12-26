import { useEffect, useMemo, useState } from 'react';
import { get, loadTerrain } from '../api/client';
import type { Risk, RouteComparison, Terrain } from '../api/client';
import { num } from '../lib/format';
import { loadTrails, useStore } from '../store';
import { CellFacts, RiskScale } from './Ground';
import { HeightMap } from './HeightMap';
import { AreaLayers, crop, frameBox } from './Minimap';
import type { PublishedForecast } from './Published';
import { Badge, Num, Shared } from './Value';

/** Where the drives of a study failed, on the ground they were driven on. */
export function RiskMap({ f }: { f: PublishedForecast }) {
  const { theme, trails, notify } = useStore();
  const [scenario, setScenario] = useState(f.risk_default!);
  const [risk, setRisk] = useState<Risk | null>(null);
  const [area, setArea] = useState<Terrain | null>(null);
  const [over, hover] = useState<number | null>(null);
  useEffect(loadTrails, []);
  useEffect(() => { loadTerrain('hrdem1m', '?stride=10').then(setArea).catch(notify); }, [notify]);
  useEffect(() => { hover(null); get<Risk>(`/api/forecasts/${f.name}/risk?scenario=${scenario}`).then(setRisk).catch(notify); }, [f.name, scenario, notify]);
  const same = !!risk && area?.manifest.frame.crs === risk.crs;
  const ways = trails && trails.crs === risk?.crs ? trails : null;
  const m = useMemo(() => {
    if (!area || !risk || !same) return null;
    const pts = [...risk.cells.flatMap((c) => [[c.E, c.N], [c.E + risk.cell_m, c.N + risk.cell_m]]), ...(ways?.routes.flatMap((r) => r.xy) ?? [])];
    return crop(area, ...frameBox(pts, 40, 0.8));
  }, [area, risk, same, ways]);
  if (!risk) return <p className="empty">Loading the places</p>;
  if (area && !same) return <p className="empty">This study uses another map grid than the terrain.</p>;
  const c = over === null ? undefined : risk.cells[over];
  return (
    <section className="riskmap" data-testid="risk-map">
      <h3>Where drives failed <Badge of="COMPUTED" /></h3>
      <div className="two">
        {m && <HeightMap heights={m.heights} nrow={m.nrow} ncol={m.ncol} spacing={m.dx} theme={theme} label="Map of the share of failed drives" contour={10}><AreaLayers m={m} trails={ways} risk={risk} theme={theme} onCell={hover} /></HeightMap>}
        <div className="aside">
          <label>Scenario<select value={scenario} onChange={(e) => setScenario(e.target.value)} data-testid="risk-map-scenario"><option value="all">All scenarios together</option>{f.scenarios.map((s) => <option key={s.name} value={s.name}>{s.title}</option>)}</select></label>
          <RiskScale risk={risk} theme={theme} />
          <p className="facts" data-testid="risk-cell">{c ? <><strong>This square</strong><CellFacts c={c} risk={risk} /><span>Average slope <Shared v={c.slope_deg} unit="deg" digits={0} from={risk} /></span></> : <span>Point at a square to see its drives. Each is <Shared v={risk.cell_m} unit="m" digits={0} from={risk} /> wide.</span>}</p>
          <p className="fine" data-id>{risk.note}</p>
          {ways && <p className="fine" data-id>Thick line: Pine Trail. Thin lines: other mapped ways. {ways.attribution}, {ways.licence}.</p>}
          <details><summary>Squares as a table</summary><table className="wide"><thead><tr><th>East, north of the square</th><th className="r">Failed</th><th className="r">Drives</th><th className="r" data-id>90% range</th></tr></thead>
            <tbody>{risk.cells.map((q) => <tr key={`${q.E},${q.N}`}><td data-id>{q.E}, {q.N}</td><td className="r"><Shared v={q.failed} unit="count" from={risk} /></td><td className="r"><Shared v={q.drives} unit="count" from={risk} /></td>
              <td className="r">{q.ci90 ? <><Shared v={100 * q.ci90[0]} unit="%" from={risk} /> to <Shared v={100 * q.ci90[1]} unit="%" from={risk} /></> : 'too few'}</td></tr>)}</tbody></table></details>
        </div>
      </div>
    </section>
  );
}

const WEATHER: Record<string, string> = { dry: 'Dry day', wet: 'Wet or loose ground' };

/** The mapped ways to the same place, side by side. */
export function RouteTable({ f }: { f: PublishedForecast }) {
  const notify = useStore((q) => q.notify);
  const [d, setD] = useState<RouteComparison | null>(null);
  useEffect(() => { get<RouteComparison>(`/api/forecasts/${f.name}/routes`).then(setD).catch(notify); }, [f.name, notify]);
  if (!d) return null;
  const weathers = [...new Set(d.routes.flatMap((r) => r.weather.map((w) => w.weather)))];
  return (
    <section data-testid="route-table"><h3>The ways compared <Badge of="COMPUTED" /></h3>
      <table className="wide"><thead><tr><th>Way</th><th className="r">Length</th><th className="r">Climb</th><th className="r">Steepest</th></tr></thead>
        <tbody>{d.routes.map((r) => <tr key={r.route}><td>{r.title}</td><td className="r"><Num e={r.length} digits={0} /></td><td className="r"><Num e={r.climb} digits={0} /></td><td className="r"><Num e={r.steepest} digits={0} /></td></tr>)}</tbody></table>
      {weathers.map((w) => (
        <div key={w}><h4>{WEATHER[w] ?? w}</h4>
          <table className="wide"><thead><tr><th>Way</th><th className="r">Legs that succeed</th><th className="r" data-id>90% range</th><th className="r">Failures per km</th><th className="r" data-id>90% range</th><th className="r">Against Pine Trail</th><th className="r">Legs</th></tr></thead>
            <tbody>{d.routes.map((r) => { const q = r.weather.find((v) => v.weather === w); return q && (
              <tr key={r.route}><td>{r.title}</td><td className="r"><Num e={q.success} as="percent" /></td><td className="r"><Num e={q.ci90} as="percent" /></td><td className="r"><Num e={q.failures_per_km} digits={0} /></td><td className="r"><Num e={q.failures_ci90} digits={0} /></td>
                <td className="r">{num(q.against_base) === null ? '' : <span title={q.clear ? undefined : 'The range includes zero'}><Num e={q.against_base} as="percent" /> (<Num e={q.against_base_ci90} as="percent" />){q.clear ? '' : ', no clear difference'}</span>}</td><td className="r"><Num e={q.legs} /></td></tr>); })}</tbody></table></div>
      ))}
      <blockquote data-id>{d.note}</blockquote></section>
  );
}
