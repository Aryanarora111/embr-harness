import { useEffect, useState } from 'react';
import { get } from './api/client';
import type { Health, Scenario, SessionInfo, Worlds } from './api/client';
import { Close, Info, Moon, Panel, Sun } from './components/Icons';
import { EStopButton } from './components/Panels';
import { Badge, Id, Num } from './components/Value';
import { Data } from './pages/Data';
import { Forecast } from './pages/Forecast';
import { Lab } from './pages/Lab';
import { Live } from './pages/Live';
import { Replay } from './pages/Replay';
import { TrailDrive } from './pages/TrailDrive';
import { go, useStore } from './store';
import type { Tab } from './store';
import { attach, bindKeyboard, setMode, stop } from './stream';

const TAB_NAMES: [Tab, string][] = [['live', 'Live'], ['lab', 'Scenario Lab'], ['forecast', 'Forecast'], ['trail', 'Trail drive'], ['replay', 'Replay & Compare'], ['data', 'Data']];

function Help({ onClose }: { onClose: () => void }) {
  return (
    <div className="modal" role="dialog" aria-label="How to use" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()}>
        <header><h2>Keys and labels</h2><button className="icon" aria-label="Close" onClick={onClose} autoFocus><Close /></button></header>
        <dl className="keys">
          <dt><kbd>Space</kbd></dt><dd>Emergency stop, on every tab</dd>
          <dt><kbd>W</kbd><kbd>A</kbd><kbd>S</kbd><kbd>D</kbd> or arrows</dt><dd>Drive while held, in manual</dd>
          <dt><kbd>M</kbd></dt><dd>Take over by hand</dd>
          <dt><kbd>H</kbd></dt><dd>Hold</dd>
        </dl>
        <p>Every number has a label that says where it comes from.</p>
        <ul className="badges">
          <li><Badge of="SENSOR" /> a simulated sensor reading</li><li><Badge of="COMPUTED" /> calculated from other values</li>
          <li><Badge of="SIM_STATE" /> the simulator's own state, which a real rover could not know</li><li><Badge of="SOURCE" /> a document, data sheet or setting</li>
          <li><Badge of="ILLUSTRATIVE" /> assumed, not measured</li><li><Badge of="UNKNOWN" /> not measured and not modelled</li>
        </ul>
        <p>This is a simulation. No command reaches a real rover.</p>
      </div>
    </div>
  );
}

function Header() {
  const { session, health, theme, link, offline, tab, set, drawer } = useStore();
  const [help, setHelp] = useState(false);
  const status = offline ? 'No backend' : link === 'live' ? 'Simulation' : link === 'lost' ? 'Reconnecting' : link === 'connecting' ? 'Connecting' : 'No session';
  return (
    <header className="top">
      <a className="brand" href="#live" aria-label="EMBR Mission Control, live view"><svg viewBox="0 0 32 32" aria-hidden="true"><path d="M7 6h18v4.4H12v3.3h11v4.5H12v3.4h13V26H7z" /></svg><b>EMBR</b><span>Mission Control</span></a>
      {session && tab === 'live' && <button className="icon drawer" aria-label="Mission and control" onClick={() => set({ drawer: drawer === 'left' ? null : 'left' })}><Panel side="left" /></button>}
      <div className="where">
        {session && <><span className="title">{session.title}</span><Id>seed {session.seed}</Id><button className="quiet" onClick={() => void stop()} data-testid="end-session">End session</button></>}
      </div>
      {tab !== 'live' && session && <EStopButton compact />}
      <span className={`link is-${offline ? 'lost' : link}`} data-testid="link"><i />{status}</span>
      {health?.commit && <Id title="Commit of the running backend">{health.commit.slice(0, 7)}</Id>}
      <button className="icon" aria-label={theme === 'dark' ? 'Light theme' : 'Dark theme'} onClick={() => set({ theme: theme === 'dark' ? 'light' : 'dark' })} data-testid="theme">{theme === 'dark' ? <Sun /> : <Moon />}</button>
      <button className="icon" aria-label="Keys and labels" onClick={() => setHelp(true)}><Info /></button>
      {session && tab === 'live' && <button className="icon drawer" aria-label="Rover and sensors" onClick={() => set({ drawer: drawer === 'right' ? null : 'right' })}><Panel side="right" /></button>}
      {help && <Help onClose={() => setHelp(false)} />}
    </header>
  );
}

function Footer() {
  const { tab, terrain, worlds, health } = useStore();
  const m = terrain?.manifest ?? worlds?.terrains[0];
  return (
    <footer className="bottom">
      <nav aria-label="Views">{TAB_NAMES.map(([k, label]) => <button key={k} className={tab === k ? 'on' : ''} aria-current={tab === k ? 'page' : undefined} onClick={() => go(k)} data-testid={`tab-${k}`}>{label}</button>)}</nav>
      <p>
        {m && <span data-id title={m.sources[0].attribution}>{m.sources[0].name} · {m.sources[0].licence}</span>}
        {health && <span>Registry: <Num e={health.registry.parameters} /> parameters, <Num e={health.registry.unknown} /> unknown, {health.registry.calibration_state.toLowerCase()}</span>}
      </p>
    </footer>
  );
}

export function App() {
  const { theme, tab, notice, set, notify } = useStore();
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('embr-theme', theme);
  }, [theme]);
  useEffect(() => {
    const unbind = bindKeyboard();
    const keys = (e: KeyboardEvent) => {
      const st = useStore.getState();
      if (st.tab !== 'live' || !st.session || e.repeat || e.ctrlKey || e.metaKey || (e.target as HTMLElement).closest?.('input:not([type=radio]):not([type=checkbox]), textarea, select')) return;
      if (e.code === 'KeyM') void setMode('manual');
      if (e.code === 'KeyH') void setMode('hold');
    };
    window.addEventListener('keydown', keys);
    let again = 0;
    const load = async (): Promise<void> => {
      try {
        const [health, worlds, scenarios, sessions] = await Promise.all([get<Health>('/api/health'), get<Worlds>('/api/worlds'), get<Scenario[]>('/api/scenarios'), get<SessionInfo[]>('/api/sessions')]);
        set({ health, worlds, scenarios, offline: false });
        if (sessions.length && !useStore.getState().session) await attach(sessions[sessions.length - 1]);
      } catch (e) {
        if (!useStore.getState().offline) notify(e);
        set({ offline: true });
        again = window.setTimeout(() => void load(), 3000);
      }
    };
    void load();
    return () => {
      clearTimeout(again);
      unbind();
      window.removeEventListener('keydown', keys);
    };
  }, [set, notify]);
  return (
    <>
      <Header />
      {tab === 'live' && <Live />}
      {tab === 'lab' && <Lab />}
      {tab === 'forecast' && <Forecast />}
      {tab === 'trail' && <TrailDrive />}
      {tab === 'replay' && <Replay />}
      {tab === 'data' && <Data />}
      <Footer />
      {notice && <div className="notice" role="alert" data-testid="notice"><span data-id>{notice}</span><button className="icon" aria-label="Dismiss" onClick={() => set({ notice: null })}><Close /></button></div>}
    </>
  );
}
