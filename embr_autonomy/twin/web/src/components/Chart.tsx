import { useState } from 'react';
import type { Envelope, Prob } from '../api/client';
import { num, percent } from '../lib/format';
import { Num } from './Value';

export interface OutcomeRow { key: string; label: string; probs: (Prob | null)[] }

const ci = (e: Envelope): [number, number] | null => (Array.isArray(e.value) && e.value[0] !== null && e.value[1] !== null ? [e.value[0], e.value[1]] : null);

/** Share of episodes with 95% interval whiskers. One row per outcome, one thin bar per controller. */
export function OutcomeChart({ rows, series }: { rows: OutcomeRow[]; series: string[] }) {
  const [hover, setHover] = useState<string | null>(null);
  return (
    <div className="outcomes">
      {series.length > 1 && <ul className="key">{series.map((s, i) => <li key={s}><i className={`s${i}`} />{s}</li>)}</ul>}
      <div className="axis" aria-hidden="true">{[0, 25, 50, 75, 100].map((v) => <span key={v} data-id style={{ left: `${v}%` }}>{v}%</span>)}</div>
      {rows.map((r) => (
        <div key={r.key} className="orow">
          <span className="olabel">{r.label}</span>
          <div className="obars">
            {[0, 25, 50, 75, 100].map((v) => <u key={v} style={{ left: `${v}%` }} />)}
            {r.probs.map((p, i) => {
              if (!p) return <div key={i} className="obar" />;
              const v = 100 * (num(p.rate) ?? 0);
              const c = ci(p.ci95);
              const id = `${r.key}${i}`;
              return (
                <div key={i} className="obar" tabIndex={0} onPointerEnter={() => setHover(id)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(id)} onBlur={() => setHover(null)}
                  aria-label={`${series[i]}, ${r.label}: ${percent(p.rate)}, interval ${percent(p.ci95)}`}>
                  <b className={`s${i}`} style={{ width: `${v}%` }} />
                  {c && <em style={{ left: `${100 * c[0]}%`, width: `${100 * (c[1] - c[0])}%` }} />}
                  {hover === id && <div className="tip" style={{ left: `${Math.min(70, v)}%` }}><strong>{series[i]}</strong><span><Num e={p.count} /> episodes, <Num e={p.rate} as="percent" /></span><span>95% interval <Num e={p.ci95} as="percent" /></span></div>}
                </div>
              );
            })}
          </div>
          <span className="oval">{r.probs.map((p, i) => <Num key={i} e={p?.rate} as="percent" />)}</span>
        </div>
      ))}
    </div>
  );
}

/** One line over time with a crosshair. */
export function LineChart({ x, y, unit, cursor, onPick, mark, source }: { x: number[]; y: number[]; unit: string; cursor: number; onPick: (t: number) => void; mark: number | null; source: string }) {
  const W = 1000;
  const H = 120;
  const x1 = Math.max(x[x.length - 1] ?? 1, 1e-6);
  const top = Math.max(...y, 0.5) * 1.1;
  const step = [0.5, 1, 2, 5, 10, 20, 50].find((s) => top / s <= 4) ?? 100;
  const px = (t: number) => (W * t) / x1;
  const py = (v: number) => H - (H * v) / top;
  let k = x.findIndex((t) => t >= cursor);
  if (k < 0) k = x.length - 1;
  return (
    <div className="line">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" onPointerDown={(e) => { const r = e.currentTarget.getBoundingClientRect(); onPick(((e.clientX - r.left) / r.width) * x1); }}
        onPointerMove={(e) => { if (e.buttons) { const r = e.currentTarget.getBoundingClientRect(); onPick(((e.clientX - r.left) / r.width) * x1); } }}>
        {Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => <line key={i} className="gridline" x1="0" x2={W} y1={py(i * step)} y2={py(i * step)} />)}
        <path className="wash" d={`M0 ${H}${x.map((t, i) => `L${px(t).toFixed(1)} ${py(y[i]).toFixed(1)}`).join('')}L${px(x1)} ${H}Z`} />
        <path className="stroke" d={`M${x.map((t, i) => `${px(t).toFixed(1)} ${py(y[i]).toFixed(1)}`).join('L')}`} />
        {mark !== null && <line className="mark" x1={px(mark)} x2={px(mark)} y1="0" y2={H} />}
        <line className="cursor" x1={px(Math.min(cursor, x1))} x2={px(Math.min(cursor, x1))} y1="0" y2={H} />
      </svg>
      {Array.from({ length: Math.floor(top / step) + 1 }, (_, i) => <span key={i} className={i ? "ytick" : "ytick zero"} data-id style={{ top: `${(100 * py(i * step)) / H}%` }}>{i * step} {unit}</span>)}
      {k >= 0 && x.length > 0 && <div className="readat" style={{ left: `${Math.min(88, (100 * x[k]) / x1)}%` }}><Num e={{ value: y[k], unit, provenance: 'COMPUTED', source, t: x[k] }} /></div>}
    </div>
  );
}
