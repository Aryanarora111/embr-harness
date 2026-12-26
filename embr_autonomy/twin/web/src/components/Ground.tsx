import { useEffect, useMemo, useState } from 'react';
import { get } from '../api/client';
import type { Risk, RiskCell, Terrain } from '../api/client';
import { ramp, rampCss, rampGradient, SLOPE_TOP_DEG } from '../lib/color';
import { sentence } from '../lib/format';
import { cellAt, halfSize, postAt, slopes, toMap } from '../lib/geo';
import type { Tint } from '../scene/Terrain';
import { loadRisk, useStore } from '../store';
import type { Shade, Theme } from '../store';
import type { PublishedForecast } from './Published';
import { Badge, Shared } from './Value';

export const riskFill = (c: RiskCell, theme: Theme): string => (c.share === null ? 'var(--note)' : rampCss('risk', c.share, theme));

/** How a square did, in words and with its counts. */
export function CellFacts({ c, risk }: { c: RiskCell; risk: Risk }) {
  return (
    <>
      <span><Shared v={c.failed} unit="count" from={risk} /> of <Shared v={c.drives} unit="count" from={risk} /> drives failed</span>
      {c.ci90 ? <span><span data-id>90%</span> range <Shared v={100 * c.ci90[0]} unit="%" from={risk} /> to <Shared v={100 * c.ci90[1]} unit="%" from={risk} /></span> : <span>Too few drives for a colour</span>}
      {c.mostly && <span>Mostly: {sentence(c.mostly).toLowerCase()}</span>}
    </>
  );
}

/** Colour of the ground in the live view, and the slope of every post. */
export function useTint(terrain: Terrain | null, shade: Shade, risk: Risk | null, theme: Theme): { tint: Tint | null; steep: Float32Array | null } {
  const steep = useMemo(() => (terrain && shade === 'slope' ? slopes(terrain.heights, terrain.manifest.grid) : null), [terrain, shade]);
  const tint = useMemo<Tint | null>(() => {
    if (!terrain) return null;
    const { grid: g, frame } = terrain.manifest;
    if (steep) return (i) => ramp('slope', steep[i] / SLOPE_TOP_DEG, theme);
    if (shade !== 'risk' || !risk || risk.crs !== frame.crs) return null;
    const [hx, hy] = halfSize(g);
    return (i) => {
      const [E, N] = toMap(frame, (i % g.ncol) * g.dx - hx, hy - Math.floor(i / g.ncol) * g.dy);
      const c = cellAt(risk.cells, risk.cell_m, E, N);
      return c && c.share !== null ? ramp('risk', c.share, theme) : null;
    };
  }, [terrain, steep, shade, risk, theme]);
  return { tint, steep };
}

/** Chooses which finished study colours the ground. */
function RiskPicker({ risk }: { risk: Risk | null }) {
  const notify = useStore((q) => q.notify);
  const [studies, setStudies] = useState<PublishedForecast[]>([]);
  useEffect(() => {
    get<PublishedForecast[]>('/api/forecasts').then((all) => {
      const usable = all.filter((f) => f.risk_default);
      setStudies(usable);
      const first = usable.find((f) => f.name.includes('trail')) ?? usable[0];
      if (!useStore.getState().risk && first) loadRisk(first.name, first.risk_default!).catch(notify);
    }).catch(notify);
  }, [notify]);
  if (!risk) return <p className="fine">{studies.length ? 'Loading' : 'No finished study stored its places.'}</p>;
  return (
    <div className="pick2">
      <select aria-label="Study" value={risk.study} data-testid="risk-study" onChange={(e) => loadRisk(e.target.value, studies.find((f) => f.name === e.target.value)!.risk_default!).catch(notify)}>
        {studies.map((f) => <option key={f.name} value={f.name}>{f.name.replace(/_/g, ' ')}</option>)}</select>
      <select aria-label="Scenario" value={risk.scenario} data-testid="risk-scenario" onChange={(e) => loadRisk(risk.study, e.target.value).catch(notify)}>
        <option value="all">All scenarios together</option>{studies.find((f) => f.name === risk.study)?.scenarios.map((s) => <option key={s.name} value={s.name}>{s.title}</option>)}</select>
    </div>
  );
}

export function RiskScale({ risk, theme }: { risk: Risk; theme: Theme }) {
  return (
    <>
      <div className="legend"><span data-id>0%</span><i style={{ background: rampGradient('risk', theme) }} /><span data-id>100% failed</span></div>
      <p className="fine"><i className="swatch" /> fewer than <Shared v={risk.min_drives} unit="count" from={{ provenance: 'SOURCE', source: 'display rule (DESIGN)' }} /> drives</p>
    </>
  );
}

/** What the ground colours mean, and the value under the rover. */
export function GroundLegend({ terrain, steep }: { terrain: Terrain; steep: Float32Array | null }) {
  const { shade, risk, theme, state } = useStore();
  if (shade === 'height') return null;
  const [x, y] = state?.robot.pos_enu ?? [null, null];
  const here = x === null || y === null ? -1 : postAt(terrain.manifest.grid, x, y);
  if (shade === 'slope') {
    return (
      <aside className="ground" data-testid="slope-legend">
        <header><strong>Slope of the ground</strong><Badge of="COMPUTED" /></header>
        <div className="legend"><span data-id>0°</span><i style={{ background: rampGradient('slope', theme) }} /><span data-id>{SLOPE_TOP_DEG}° or more</span></div>
        <p>Under the rover <span data-testid="slope-here"><Shared v={steep && here >= 0 ? steep[here] : null} unit="deg" digits={0} from={{ provenance: 'COMPUTED', source: 'slope of the simulated ground over about a metre to each side' }} /></span></p>
      </aside>
    );
  }
  const f = terrain.manifest.frame;
  const [E, N] = toMap(f, x ?? 0, y ?? 0);
  const cell = risk && x !== null ? cellAt(risk.cells, risk.cell_m, E, N) : undefined;
  return (
    <aside className="ground" data-testid="risk-legend">
      <header><strong>Failed forecast drives</strong><Badge of="COMPUTED" /></header>
      <RiskPicker risk={risk} />
      {risk && <>
        <RiskScale risk={risk} theme={theme} />
        <p className="facts" data-testid="risk-here">{risk.crs !== f.crs ? 'This study uses another map grid.' : cell ? <><strong>Where the rover is</strong><CellFacts c={cell} risk={risk} /></> : 'No forecast drive started where the rover is.'}</p>
        <p className="fine" data-id>{risk.note}</p>
      </>}
    </aside>
  );
}
