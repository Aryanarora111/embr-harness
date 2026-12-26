import { create } from 'zustand';
import { get as fetchJson } from './api/client';
import type { Controller, Coverage, DebugTruth, Health, Judged, Risk, RoverModel, Scenario, SessionInfo, SimEvent, StateMessage, Terrain, Trails, World, Worlds } from './api/client';

export type Tab = 'live' | 'lab' | 'forecast' | 'trail' | 'replay' | 'data';
export type Camera = 'chase' | 'top' | 'free';
export type Layer = 'lidar' | 'thermal' | 'tracks' | 'route' | 'coverage' | 'estimate' | 'contours' | 'objects' | 'collision' | 'truth' | 'trail' | 'minimap';
/** What the ground is coloured by. */
export type Shade = 'height' | 'slope' | 'risk';
export type Theme = 'light' | 'dark';

const params = new URLSearchParams(location.search);
const savedTheme = localStorage.getItem('embr-theme');
export const TABS: Tab[] = ['live', 'lab', 'forecast', 'trail', 'replay', 'data'];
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
  shade: Shade;
  trails: Trails | null;
  risk: Risk | null;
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
  theme: (params.get('theme') ?? savedTheme ?? 'dark') as Theme,
  tab: tabFromHash(),
  health: null, worlds: null, scenarios: [], session: null, terrain: null, world: null, rover: null, controllers: [],
  link: 'none', offline: false, state: null, events: [], coverage: null, truth: null, debrief: null,
  camera: 'chase',
  layers: { lidar: true, thermal: true, tracks: true, route: true, coverage: true, estimate: true, contours: true, objects: true, collision: false, truth: false, trail: true, minimap: true },
  shade: 'height', trails: null, risk: null,
  notice: null, starting: false, drawer: null, focusReplay: null, focusCampaign: null,
  set,
  toggle: (l) => set({ layers: { ...get().layers, [l]: !get().layers[l] } }),
  notify: (e) => {
    clearTimeout(noticeTimer);
    set({ notice: e instanceof Error ? e.message : String(e) });
    noticeTimer = window.setTimeout(() => set({ notice: null }), 7000);
  },
}));

/** The mapped ways never change while the server runs, so one request is enough. */
export const loadTrails = (): void => {
  if (!useStore.getState().trails) fetchJson<Trails>('/api/trails/quail_ridge').then((trails) => useStore.setState({ trails })).catch(() => undefined);
};
export const loadRisk = async (study: string, scenario: string): Promise<void> =>
  useStore.setState({ risk: await fetchJson<Risk>(`/api/forecasts/${encodeURIComponent(study)}/risk?scenario=${encodeURIComponent(scenario)}`) });

window.addEventListener('hashchange', () => useStore.setState({ tab: tabFromHash() }));
export const go = (t: Tab): void => {
  location.hash = t;
};
