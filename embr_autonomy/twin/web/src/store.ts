import { create } from 'zustand';
import type { Controller, Coverage, DebugTruth, Health, Judged, RoverModel, Scenario, SessionInfo, SimEvent, StateMessage, Terrain, World, Worlds } from './api/client';

export type Tab = 'live' | 'lab' | 'forecast' | 'replay' | 'data';
export type Camera = 'chase' | 'top' | 'free';
export type Layer = 'lidar' | 'thermal' | 'tracks' | 'route' | 'coverage' | 'estimate' | 'contours' | 'objects' | 'collision' | 'truth';
export type Theme = 'light' | 'dark';

const params = new URLSearchParams(location.search);
const savedTheme = localStorage.getItem('embr-theme');
export const TABS: Tab[] = ['live', 'lab', 'forecast', 'replay', 'data'];
const tabFromHash = (): Tab => TABS.find((t) => location.hash === `#${t}`) ?? 'live';

interface State {
  theme: Theme;
  tab: Tab;
  health: Health | null;
  worlds: Worlds | null;
  scenarios: Scenario[];
  session: SessionInfo | null;
  terrain: Terrain | null;
  world: World | null;
  rover: RoverModel | null;
  controllers: Controller[];
  link: 'none' | 'connecting' | 'live' | 'lost';
  offline: boolean;
  state: StateMessage | null;
  events: SimEvent[];
  coverage: Coverage | null;
  truth: DebugTruth | null;
  debrief: { result: Judged; replay_id: string | null } | null;
  camera: Camera;
  layers: Record<Layer, boolean>;
  notice: string | null;
  starting: boolean;
  drawer: 'left' | 'right' | null;
  focusReplay: string | null;
  focusCampaign: { scenario: string } | null;
  set: (p: Partial<State>) => void;
  toggle: (l: Layer) => void;
  notify: (e: unknown) => void;
}

let noticeTimer = 0;

export const useStore = create<State>((set, get) => ({
  theme: (params.get('theme') ?? savedTheme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) as Theme,
  tab: tabFromHash(),
  health: null, worlds: null, scenarios: [], session: null, terrain: null, world: null, rover: null, controllers: [],
  link: 'none', offline: false, state: null, events: [], coverage: null, truth: null, debrief: null,
  camera: 'chase',
  layers: { lidar: true, thermal: true, tracks: true, route: true, coverage: true, estimate: true, contours: true, objects: true, collision: false, truth: false },
  notice: null, starting: false, drawer: null, focusReplay: null, focusCampaign: null,
  set,
  toggle: (l) => set({ layers: { ...get().layers, [l]: !get().layers[l] } }),
  notify: (e) => {
    clearTimeout(noticeTimer);
    set({ notice: e instanceof Error ? e.message : String(e) });
    noticeTimer = window.setTimeout(() => set({ notice: null }), 7000);
  },
}));

window.addEventListener('hashchange', () => useStore.setState({ tab: tabFromHash() }));
export const go = (t: Tab): void => {
  location.hash = t;
};
