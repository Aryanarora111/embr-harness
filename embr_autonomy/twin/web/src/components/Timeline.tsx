import { useEffect, useRef } from 'react';
import type { SimEvent, StateMessage } from '../api/client';
import { num } from '../lib/format';
import { pause, step } from '../stream';
import { Pause, Play, Step } from './Icons';
import { Num, Shared } from './Value';

export const KIND: Record<SimEvent['kind'], [string, string]> = {
  session: ['note', 'Session'], episode: ['note', 'Episode'], mode: ['mode', 'Control'], estop: ['danger', 'E-stop'], fault: ['danger', 'Fault'], rearm: ['mode', 'Re-arm'],
  intervention: ['warn', 'Safety'], mission: ['mission', 'Mission'], detection: ['heat', 'Heat'], probe: ['heat', 'Probe'],
};
const CLOCK = { provenance: 'SIM_STATE', source: 'simulation clock' } as const;

export function EventList({ events, t0, onPick, follow = false }: { events: SimEvent[]; t0: number; onPick?: (t: number) => void; follow?: boolean }) {
  const box = useRef<HTMLOListElement>(null);
  const n = events.length;
  useEffect(() => {
    if (follow && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [n, follow]);
  return (
    <ol className="events" ref={box} tabIndex={0} aria-label="Event log">
      {events.map((e) => (
        <li key={e.seq} className={`k-${KIND[e.kind][0]}`}>
          <Shared v={Math.max(0, e.t - t0)} unit="s" from={CLOCK} as="clock" />
          <b>{KIND[e.kind][1]}</b>
          {onPick ? <button data-id onClick={() => onPick(e.t - t0)}>{e.text}</button> : <span data-id>{e.text}</span>}
        </li>
      ))}
    </ol>
  );
}

export function EventTicks({ events, t0, span }: { events: SimEvent[]; t0: number; span: number }) {
  return <>{events.map((e) => <i key={e.seq} className={`tick k-${KIND[e.kind][0]}`} style={{ left: `${Math.min(100, Math.max(0, (100 * (e.t - t0)) / span))}%` }} title={e.text} />)}</>;
}

export function Timeline({ s, events }: { s: StateMessage; events: SimEvent[] }) {
  const time = num(s.values.sim_time) ?? 0;
  const budget = num(s.values.time_budget) ?? time;
  const t0 = s.t - time;
  const over = !!s.supervisor.terminal;
  const span = over ? Math.max(time, 1) : Math.max(budget, time, 1);
  return (
    <section className="timeline" aria-label="Timeline">
      <div className="transport">
        <button className="icon" aria-label={s.control.paused ? 'Resume' : 'Pause'} title={s.control.paused ? 'Resume' : 'Pause'} onClick={() => pause(!s.control.paused)} data-testid="pause">
          {s.control.paused ? <Play /> : <Pause />}
        </button>
        <button className="icon" aria-label="Single step" title="Run one control period" disabled={!s.control.paused} onClick={step}><Step /></button>
        <div className="track"><div className="fill" style={{ width: `${(100 * time) / span}%` }} /><EventTicks events={events} t0={t0} span={span} /></div>
        <span className="clock"><Num e={s.values.sim_time} as="clock" /><span className="of">of</span><Num e={s.values.time_budget} as="clock" /></span>
      </div>
      <EventList events={events} t0={t0} follow />
    </section>
  );
}
