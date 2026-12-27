import { del, get, loadTerrain, post } from './api/client';
import type { Controller, Coverage, DebugTruth, Judged, Mode, RoverModel, SessionInfo, SimEvent, StateMessage, World } from './api/client';
import { useStore } from './store';

const PANEL_MS = 120; // the 3D view follows every message; text panels refresh at a readable rate
const TELEOP_MS = 80; // well inside the backend's deadman
const store = useStore;

/** Latest and previous message for the 3D view, outside React. */
export const live = { now: null as StateMessage | null, before: null as StateMessage | null, at: 0, every: 33 };
export const listeners = new Set<() => void>();
export const stick = { left: 0, right: 0, keys: new Set<string>() };

let socket: WebSocket | null = null;
let seq = 0;
let lastPanel = 0;
let retry = 0;

const send = (m: object): void => {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(m));
};

function onMessage(m: StateMessage | { type: 'events'; items: SimEvent[] } | Coverage | DebugTruth | { type: 'error'; reason: string }): void {
  if (m.type === 'state') {
    const t = performance.now();
    if (live.now) live.every = 0.9 * live.every + 0.1 * Math.min(t - live.at, 200);
    live.before = live.now ?? m;
    live.now = m;
    live.at = t;
    listeners.forEach((f) => f());
    const old = store.getState().state;
    const urgent = !old || old.supervisor.estop !== m.supervisor.estop || old.control.mode !== m.control.mode || old.control.paused !== m.control.paused;
    if (urgent || t - lastPanel > PANEL_MS) {
      lastPanel = t;
      store.setState({ state: m });
    }
    if (m.supervisor.terminal && !store.getState().debrief) void fetchDebrief();
  } else if (m.type === 'events') {
    const have = store.getState().events;
    const first = m.items[0]?.seq ?? 0;
    store.setState({ events: [...have.filter((e) => e.seq < first), ...m.items] });
  } else if (m.type === 'coverage') {
    store.setState({ coverage: m });
  } else if (m.type === 'debug_truth') {
    if (store.getState().layers.truth) store.setState({ truth: m }); // one may still be on its way after switching off
  } else if (m.type === 'error' && !/no fresh|stale sequence/.test(m.reason)) {
    store.getState().notify(m.reason);
  }
}

let debriefBusy = false;
async function fetchDebrief(): Promise<void> {
  const s = store.getState().session;
  if (!s || debriefBusy) return;
  debriefBusy = true;
  try {
    const d = await get<{ finished: boolean; result: Judged | null; replay_id: string | null }>(`/api/sessions/${s.session_id}/debrief`);
    if (d.finished && d.result && d.replay_id) store.setState({ debrief: { result: d.result, replay_id: d.replay_id } });
    else await new Promise((r) => setTimeout(r, 400));
  } catch {
    /* the session is gone; the link state says so */
  } finally {
    debriefBusy = false;
  }
}

function connect(s: SessionInfo): void {
  store.setState({ link: 'connecting' });
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${s.ws}`);
  socket = ws;
  ws.onopen = () => {
    retry = 0;
    store.setState({ link: 'live' });
    if (store.getState().layers.truth) send({ type: 'debug_truth', on: true });
  };
  ws.onmessage = (e) => onMessage(JSON.parse(e.data));
  ws.onclose = (e) => {
    if (socket !== ws) return;
    socket = null;
    if (e.code === 4404 || e.code === 1000) {
      store.setState({ link: 'none', session: null, state: null });
      return;
    }
    store.setState({ link: 'lost' });
    if (retry++ < 20) setTimeout(() => store.getState().session?.session_id === s.session_id && !socket && connect(s), 1000);
  };
}

export async function attach(s: SessionInfo): Promise<void> {
  const [terrain, world, rover, controllers] = await Promise.all([
    loadTerrain(s.terrain_id), get<World>(`/api/sessions/${s.session_id}/world`), get<RoverModel>(`/api/rovers/${s.rover}/model`),
    get<Controller[]>(`/api/sessions/${s.session_id}/controllers`),
  ]);
  live.now = live.before = null;
  store.setState({ session: s, terrain, world, rover, controllers, events: s.events, state: null, coverage: null, truth: null, debrief: null });
  connect(s);
}

export async function start(scenario: string, seed: number, controller: Mode, version?: number): Promise<void> {
  const st = store.getState();
  store.setState({ starting: true, notice: null });
  try {
    await stop();
    const s = await post<SessionInfo>('/api/sessions', { scenario, scenario_version: version ?? null, seed, controller });
    await attach(s);
  } catch (e) {
    st.notify(e);
  } finally {
    store.setState({ starting: false });
  }
}

export async function stop(): Promise<void> {
  const s = store.getState().session;
  if (!s) return;
  const ws = socket;
  socket = null;
  ws?.close();
  await del(`/api/sessions/${s.session_id}`).catch(() => undefined);
  live.now = live.before = null;
  store.setState({ session: null, state: null, terrain: null, world: null, events: [], coverage: null, truth: null, debrief: null, link: 'none' });
}

const act = async (path: string, body?: unknown): Promise<void> => {
  const s = store.getState().session;
  if (!s) return;
  try {
    await post(`/api/sessions/${s.session_id}/${path}`, body);
  } catch (e) {
    store.getState().notify(e);
  }
};

export const setMode = (mode: Mode): Promise<void> => act('control', { mode });
export const setSpeed = (v: number): Promise<void> => act(`speed?speed=${v}`);
export const resetEstop = (): Promise<void> => act('reset_estop');
export const rearm = (): Promise<void> => act('rearm');
export const pause = (on: boolean): void => send({ type: on ? 'pause' : 'resume' });
export const step = (): void => send({ type: 'step' });
export const setTruth = (on: boolean): void => {
  send({ type: 'debug_truth', on });
  store.setState((s) => ({ layers: { ...s.layers, truth: on }, truth: on ? s.truth : null }));
};
/** Both ways at once: the socket is faster, the request also works while the socket reconnects. */
export const estop = (): void => {
  release();
  send({ type: 'estop' });
  void act('estop');
};

// ---- keyboard driving -----------------------------------------------------------------------------
export const DRIVE_KEYS: Record<string, 'up' | 'down' | 'left' | 'right'> = {
  KeyW: 'up', ArrowUp: 'up', KeyS: 'down', ArrowDown: 'down', KeyA: 'left', ArrowLeft: 'left', KeyD: 'right', ArrowRight: 'right',
};
let timer = 0;

function update(): void {
  const k = stick.keys;
  const fwd = (k.has('up') ? 1 : 0) - (k.has('down') ? 1 : 0);
  const turn = (k.has('left') ? 1 : 0) - (k.has('right') ? 1 : 0); // left is counter-clockwise
  const clamp = (v: number) => Math.max(-1, Math.min(1, v));
  stick.left = clamp(fwd - turn);
  stick.right = clamp(fwd + turn);
  window.dispatchEvent(new Event('embr-stick'));
  const on = k.size > 0;
  if (on && !timer) {
    const beat = () => {
      const s = store.getState();
      if (s.state?.control.mode === 'manual') send({ type: 'teleop', left: stick.left, right: stick.right, seq: ++seq });
    };
    beat();
    timer = window.setInterval(beat, TELEOP_MS);
  } else if (!on && timer) {
    clearInterval(timer);
    timer = 0;
    if (store.getState().state?.control.mode === 'manual') send({ type: 'teleop', left: 0, right: 0, seq: ++seq });
  }
}

export function press(dir: string, down: boolean): void {
  if (down === stick.keys.has(dir)) return;
  if (down) stick.keys.add(dir);
  else stick.keys.delete(dir);
  update();
}

export function release(): void {
  if (stick.keys.size) {
    stick.keys.clear();
    update();
  }
}

const typing = (e: KeyboardEvent): boolean => e.target instanceof HTMLElement && !!e.target.closest('input:not([type=radio], [type=checkbox]), textarea, select, [contenteditable]');

export function bindKeyboard(): () => void {
  const down = (e: KeyboardEvent) => {
    if (e.code === 'Space' && store.getState().session && !(typing(e) && ['text', 'search', 'textarea'].includes((e.target as HTMLInputElement).type))) {
      e.preventDefault(); // never also "click" the focused button
      if (!e.repeat) estop();
      return;
    }
    const dir = DRIVE_KEYS[e.code];
    if (!dir || typing(e) || e.ctrlKey || e.metaKey || e.altKey || store.getState().tab !== 'live' || store.getState().state?.control.mode !== 'manual') return;
    e.preventDefault();
    press(dir, true);
  };
  const up = (e: KeyboardEvent) => {
    if (e.code === 'Space' && store.getState().session) e.preventDefault();
    const dir = DRIVE_KEYS[e.code];
    if (dir) press(dir, false);
  };
  window.addEventListener('keydown', down);
  window.addEventListener('keyup', up);
  window.addEventListener('blur', release);
  document.addEventListener('visibilitychange', release);
  return () => {
    window.removeEventListener('keydown', down);
    window.removeEventListener('keyup', up);
    window.removeEventListener('blur', release);
    document.removeEventListener('visibilitychange', release);
  };
}
