import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import type { Mode, StateMessage } from '../api/client';
import { INFERNO_GRADIENT, infernoCss, thermalScale } from '../lib/color';
import { num, sentence, words } from '../lib/format';
import { useStore } from '../store';
import { estop, press, rearm, resetEstop, setMode, setSpeed, stick } from '../stream';
import { Arrow } from './Icons';
import { Badge, Id, Num, Shared, ValueReadout } from './Value';

export const Section = ({ title, aside, children, className = '' }: { title: string; aside?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`section ${className}`}>
    <header><h2>{title}</h2>{aside}</header>
    {children}
  </section>
);

// ---- mission ---------------------------------------------------------------------------------------
const PHASES = [['SEARCH', 'Search'], ['CONFIRM', 'Confirm'], ['APPROACH', 'Approach'], ['INSPECT', 'Inspect'], ['REGISTER', 'Register'], ['RETURN', 'Return']] as const;
const PHASE_OF: Record<string, string> = { STOW: 'REGISTER', RESUME: 'SEARCH', HOME_CHECK: 'RETURN', COMPLETE: 'RETURN' };

export function MissionPanel({ s }: { s: StateMessage }) {
  const session = useStore((q) => q.session)!;
  const m = s.mission;
  const v = s.values;
  const phase = m ? (PHASE_OF[m.state] ?? m.state) : null;
  const time = num(v.sim_time);
  const budget = num(v.time_budget);
  const title = s.supervisor.terminal ? sentence(s.supervisor.terminal) : m ? sentence(m.state) : s.control.mode === 'auto' ? sentence(s.route.status ?? 'driving') : sentence(s.control.mode);
  return (
    <Section title="Mission" aside={<Id>{session.scenario} v{session.scenario_version}</Id>}>
      <p className="state" data-testid="mission-state">{title}</p>
      {m && (
        <ol className="phases" aria-label="Mission phases">
          {PHASES.map(([k, label]) => <li key={k} className={phase === k ? 'on' : ''} aria-current={phase === k ? 'step' : undefined}>{label}</li>)}
        </ol>
      )}
      {m?.reason && m.reason !== 'continue' && <p className="reason" data-id>{m.reason}</p>}
      <div className="grid2">
        {m && <ValueReadout big label="Hot spots registered" e={v.hotspots_registered} />}
        {m && <ValueReadout big label="Area seen" e={v.area_seen} />}
        {!m && <ValueReadout big label="Distance to goal" e={v.distance_to_goal} digits={1} />}
        {!m && <ValueReadout big label="Driven" e={v.distance_driven} digits={1} />}
      </div>
      <ValueReadout label="Elapsed" e={v.sim_time} as="clock" note={<><span className="of">of</span><Num e={v.time_budget} as="clock" /></>} />
      {time !== null && budget !== null && <div className="meter" role="presentation"><i style={{ width: `${Math.min(100, (100 * time) / budget)}%` }} /></div>}
      {m && <ValueReadout label="Distance home" e={v.distance_home} digits={1} />}
      {m && <ValueReadout label="Repeats rejected" e={v.repeats_rejected} />}
      {m && s.tracks.registered.length > 0 && (
        <table className="mini">
          <thead><tr><th>Spot</th><th>Probe</th><th>Position ±</th><th>Seen</th></tr></thead>
          <tbody>
            {s.tracks.registered.map((t) => (
              <tr key={t.key}><td><Id>#{t.key}</Id></td><td><Shared v={t.temp_c} unit="degC" from={{ ...s.tracks, provenance: 'SENSOR' }} digits={0} /></td>
                <td><Shared v={t.sigma_m} unit="m" from={s.tracks} /></td><td><Shared v={t.sightings} unit="x" from={s.tracks} digits={0} /></td></tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  );
}

// ---- control ---------------------------------------------------------------------------------------
export function EStopButton({ compact = false }: { compact?: boolean }) {
  const latched = useStore((q) => q.state?.supervisor.estop ?? false);
  const has = useStore((q) => !!q.session);
  if (latched) {
    return (
      <div className={compact ? 'estop latched compact' : 'estop latched'}>
        <strong role="status">Stopped</strong>
        <button onClick={() => void resetEstop()} data-testid="estop-reset">Reset e-stop</button>
      </div>
    );
  }
  return (
    <button className={compact ? 'estop compact' : 'estop'} disabled={!has} onClick={estop} data-testid="estop" title="Emergency stop (Space)">
      E-STOP{!compact && <kbd>Space</kbd>}
    </button>
  );
}

function DrivePad() {
  const [, tick] = useState(0);
  useEffect(() => {
    const f = () => tick((n) => n + 1);
    window.addEventListener('embr-stick', f);
    return () => window.removeEventListener('embr-stick', f);
  }, []);
  const key = (dir: 'up' | 'down' | 'left' | 'right', name: string, letter: string) => (
    <button className={`key ${dir} ${stick.keys.has(dir) ? 'on' : ''}`} aria-label={name} onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); press(dir, true); }}
      onPointerUp={() => press(dir, false)} onPointerCancel={() => press(dir, false)} onLostPointerCapture={() => press(dir, false)}>
      <Arrow dir={dir} /><span>{letter}</span>
    </button>
  );
  return (
    <div className="pad" data-testid="drive-pad">
      {key('up', 'Drive forward', 'W')}{key('left', 'Turn left', 'A')}{key('down', 'Drive backward', 'S')}{key('right', 'Turn right', 'D')}
      <p>Hold a key to drive. The rover stops when you let go.</p>
    </div>
  );
}

const DRIVERS: Mode[] = ['hold', 'manual', 'classical', 'baseline', 'ppo', 'sac', 'hybrid'];

export function ControlPanel({ s }: { s: StateMessage }) {
  const controllers = useStore((q) => q.controllers);
  const speed = useStore((q) => q.session?.speed);
  const [asked, setAsked] = useState<number | null>(null);
  const current: Mode = s.control.mode === 'auto' ? (s.control.controller as Mode) : s.control.mode;
  const locked = s.supervisor.estop || !!s.supervisor.terminal;
  const now = asked ?? num(speed) ?? 1;
  const usable = controllers.filter((c) => c.available || !c.gate);
  const gated = controllers.filter((c) => !c.available && c.gate);
  return (
    <Section title="Control">
      <fieldset className="modes" disabled={locked}>
        <legend className="sr">Who drives</legend>
        {DRIVERS.flatMap((n) => usable.filter((c) => c.name === n)).map((c) => (
          <label key={c.name} className={current === c.name ? 'on' : ''} title={c.reason ?? undefined} aria-disabled={!c.available}>
            <input type="radio" name="mode" value={c.name} checked={current === c.name} disabled={!c.available} onChange={() => { if (c.name === 'manual') setAsked(1); void setMode(c.name); }} />
            <span>{c.label}</span>
            {c.name === 'classical' && <small>{s.mission ? 'search mission' : 'local planner'}</small>}
          </label>
        ))}
        {gated.length > 0 && (
          <div className="gated">
            {gated.map((c) => (
              <label key={c.name} aria-disabled="true" data-testid={`mode-${c.name}`}>
                <input type="radio" name="mode" value={c.name} disabled checked={false} readOnly /><span>{c.label}</span>
                <small data-id>off: {c.gate} not verified</small>
              </label>
            ))}
            <p>Learned policies may drive only after their gate is verified.</p>
          </div>
        )}
      </fieldset>
      {current === 'manual' && !locked && <DrivePad />}
      <EStopButton />
      {s.supervisor.fault && (
        <div className="fault" role="alert"><p>Safety fault: {words(s.supervisor.fault)}. The rover holds until you re-arm it.</p>
          <button onClick={() => void rearm()}>Re-arm</button></div>
      )}
      {current !== 'manual' && !locked && (
        <div className="speeds" role="group" aria-label="Simulation speed"><span className="label">Run at</span>
          {[1, 2, 4].map((v) => <button key={v} className={now === v ? 'on' : ''} aria-pressed={now === v} onClick={() => { setAsked(v); void setSpeed(v); }}><span data-id>{v}×</span></button>)}
          <span className="right"><Num e={s.values.real_time_factor} digits={1} /></span>
        </div>
      )}
    </Section>
  );
}

// ---- robot -----------------------------------------------------------------------------------------
function Tilt({ label, e, slow, stop, side }: { label: string; e: StateMessage['values'][string]; slow: number | null; stop: number | null; side: boolean }) {
  const a = num(e);
  const tone = a === null ? 'none' : stop !== null && Math.abs(a) >= stop ? 'danger' : slow !== null && Math.abs(a) >= slow ? 'warn' : 'ok';
  const ticks = (d: number | null, cls: string) => d === null ? null : [d, -d].flatMap((q) => [0, 180].map((side2) =>
    <line key={`${cls}${q}${side2}`} className={cls} x1="29" x2="34" y1="0" y2="0" transform={`rotate(${side2 - q})`} />));
  return (
    <figure className="tilt">
      <svg viewBox="-40 -24 80 48" aria-hidden="true">
        <line className="level" x1="-36" y1="0" x2="-28" y2="0" /><line className="level" x1="28" y1="0" x2="36" y2="0" />
        {ticks(slow, 'slow')}{ticks(stop, 'halt')}
        <g className={`body ${tone}`} transform={`rotate(${-(a ?? 0)})`} opacity={a === null ? 0.25 : 1}>
          {side ? <><rect x="-23" y="-5" width="46" height="6" rx="1.5" /><circle cx="-17" cy="4" r="5" /><circle cx="17" cy="4" r="5" /><path d="M23 -5v-5h-4" fill="none" strokeWidth="1.6" stroke="currentColor" /></>
            : <><rect x="-15" y="-5" width="30" height="6" rx="1.5" /><rect x="-21" y="-3" width="5" height="12" rx="1.5" /><rect x="16" y="-3" width="5" height="12" rx="1.5" /></>}
        </g>
      </svg>
      <figcaption><span className="label">{label}</span><Num e={e} /></figcaption>
    </figure>
  );
}

export function RobotPanel({ s }: { s: StateMessage }) {
  const v = s.values;
  const speed = num(v.speed);
  const lim = num(v.speed_limit);
  const tlim = num(v.wheel_torque_limit);
  const slow = num(v.tilt_slow_limit);
  const stop = num(v.tilt_stop_limit);
  const wheels = [['front_left', 'Front left'], ['front_right', 'Front right'], ['rear_left', 'Rear left'], ['rear_right', 'Rear right']] as const;
  return (
    <Section title="Rover" aside={<Id>{useStore((q) => q.session?.rover)}</Id>}>
      <ValueReadout big label="Speed" e={v.speed} />
      {lim !== null && <div className="bar center" title="Share of the speed limit"><i style={speed === null ? { width: 0 } : { left: `${50 + 50 * Math.min(0, Math.max(-1, speed / lim))}%`, width: `${50 * Math.min(1, Math.abs(speed / lim))}%` }} /></div>}
      <div className="tilts"><Tilt label="Pitch" e={v.pitch} slow={slow} stop={stop} side /><Tilt label="Roll" e={v.roll} slow={slow} stop={stop} side={false} /></div>
      <p className="fine">Speed is cut above <Num e={v.tilt_slow_limit} digits={0} />, motion stops above <Num e={v.tilt_stop_limit} digits={0} />.</p>
      <ValueReadout label="Heading" e={v.heading} digits={0} />
      <ValueReadout label="Position ±" e={v.position_sigma} />
      <ValueReadout label="Battery" e={v.battery} />
      <ValueReadout label="Motor current" e={v.motor_current} />
      <div className="wheels" aria-label="Wheels">
        {wheels.map(([k, label]) => {
          const t = num(v[`wheel_torque.${k}`]);
          return (
            <div key={k}><span className="label">{label}</span>
              <div className="bar center"><i style={t === null || !tlim ? { width: 0 } : { left: `${50 + 50 * Math.min(0, Math.max(-1, t / tlim))}%`, width: `${50 * Math.min(1, Math.abs(t / tlim))}%` }} /></div>
              <span className="pair"><Num e={v[`wheel_torque.${k}`]} digits={1} /><Num e={v[`wheel_speed.${k}`]} digits={1} /></span></div>
          );
        })}
      </div>
      <p className="fine">Torque <Badge of="SIM_STATE" /> and wheel speed <Badge of="SENSOR" /></p>
    </Section>
  );
}

// ---- sensors ---------------------------------------------------------------------------------------
export function SensorPanel({ s }: { s: StateMessage }) {
  const v = s.values;
  const { lidar, thermal } = s.sensors;
  const amb = num(v.ambient);
  const max = num(v.thermal_max);
  const reach = lidar.max_range_m ?? 8;
  const S = 92 / reach;
  const at = (r: number, a: number): string => `${(-r * Math.sin(a) * S).toFixed(1)} ${(-r * Math.cos(a) * S).toFixed(1)}`;
  const pts = lidar.ranges_m.flatMap((r, i) => (r === null || lidar.angles_rad[i] === null ? [] : [[r, lidar.angles_rad[i]!] as const]));
  const scale = amb !== null && max !== null ? thermalScale(amb, max) : null;
  const half = thermal.angles_rad.length > 1 ? Math.abs((thermal.angles_rad[1] ?? 0) - (thermal.angles_rad[0] ?? 0)) / 2 : 0;
  const stopAt = num(v.obstacle_stop_range);
  return (
    <Section title="Sensors">
      <svg className="fan" viewBox="-84 -96 168 106" role="img" aria-label="Lidar range and thermal readings ahead of the rover">
        {[2, 4, 6, 8].filter((r) => r <= reach).map((r) => <path key={r} className="ring" d={`M${at(r, 1.05)}A${r * S} ${r * S} 0 0 1 ${at(r, -1.05)}`} />)}
        {pts.length > 1 && <path className="lidar" d={`M0 0L${pts.map(([r, a]) => at(r, a)).join('L')}Z`} />}
        {stopAt !== null && <path className="stop" d={`M${at(stopAt, 1.05)}A${stopAt * S} ${stopAt * S} 0 0 1 ${at(stopAt, -1.05)}`} />}
        {scale && thermal.temps_c.map((t, i) => {
          const a = thermal.angles_rad[i];
          const r = thermal.ranges_m[i];
          if (t === null || a === null || r === null) return null;
          return <path key={i} d={`M${at(Math.max(0, r - 0.5), a - half)}L${at(r, a - half)}L${at(r, a + half)}L${at(Math.max(0, r - 0.5), a + half)}Z`} fill={infernoCss(scale(t))} />;
        })}
        <path className="rover" d="M-5 6V-4L0-9 5-4V6Z" />
      </svg>
      {!lidar.valid && <p className="warn" role="alert">No lidar scan: {words(lidar.fault ?? 'invalid')}</p>}
      <div className="legend"><Num e={v.ambient} digits={0} /><i style={{ background: INFERNO_GRADIENT }} /><Shared v={amb === null || max === null ? null : Math.max(max, amb + 40)} unit="degC" digits={0} from={{ provenance: 'COMPUTED', source: 'top of the colour scale: hottest reading, at least 40 above ambient' }} /></div>
      <ValueReadout big label="Hottest reading" e={v.thermal_max} />
      <ValueReadout label="Nearest obstacle" e={v.lidar_min} />
      <ValueReadout label={`Probe, ${words(s.sensors.probe_state)}`} e={v.probe_temp} />
      <p className="fine">A row of temperature bins, as the simulator models them.</p>
      <div className="nocamera" data-testid="camera"><ValueReadout label="Robot camera" e={v.camera} /><p className="fine" data-id>Unavailable. The simulated rover has no camera, and the 3D view is not one.</p></div>
    </Section>
  );
}
