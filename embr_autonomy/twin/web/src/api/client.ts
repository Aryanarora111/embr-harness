import type { components } from './schema';

type S = components['schemas'];
export type Envelope = S['Envelope'];
export type Provenance = Envelope['provenance'];
export type StateMessage = S['StateMessage'];
export type SimEvent = S['Event'];
export type Coverage = S['CoverageMessage'];
export type DebugTruth = S['DebugTruthMessage'];
export type SessionInfo = S['SessionInfo'];
export type Scenario = S['Scenario'];
export type ScenarioSpec = S['ScenarioSpec'];
export type RandomParameter = S['RandomParameter'];
export type PlacedObstacle = S['PlacedObstacle'];
export type Mode = S['ControlRequest']['mode'];
export type Track = S['Track'];

export interface Controller { name: Mode; label: string; available: boolean; reason: string | null; gate: string | null; gate_status: string | null }
export interface Manifest {
  id: string; provenance: Provenance; source: string; dataset: string;
  frame: { crs: string; vertical_datum: string; E0: number; N0: number; H0: number };
  grid: { west_center_E: number; north_center_N: number; dx: number; dy: number; nrow: number; ncol: number; row_order: 'north_up' };
  heights_file: string; heights_sha256: string; range_m: [number, number];
  sources: { name: string; url: string; licence: string; attribution: string; sha256: string | null; acquired: string | null; resolution_m: number }[];
  waypoints: { name: string; E: number; N: number; status: string }[]; aoi_status: string; processing: string[];
}
export interface World {
  provenance: Provenance; source: string; world_sha256: string; goal: [number, number] | null; search_area: [number, number, number, number] | null;
  trees: { x: number; y: number; z: number; dbh: number; height: number }[];
  rocks: { index: number; x: number; y: number; z: number; rx: number; ry: number; rz: number; yaw: number; free: boolean }[];
  logs: { x: number; y: number; z0: number; z1: number; length: number; radius: number; yaw: number }[];
}
export interface RoverGeom { name: string; body: string; type: string; size: number[]; pos: number[]; quat_wxyz: number[]; rgba: number[]; collides: boolean; mesh: string | null }
export interface RoverModel {
  preset: string; provenance: Provenance; source: string; notes: string;
  bodies: { name: string; parent: string; pos: number[]; quat_wxyz: number[] }[]; geoms: RoverGeom[]; sites: Record<string, number[]>;
}
export interface PriorParameter { name: string; distribution: string; source: string; estimate_by: string | null; provenance: Provenance; numbers: Record<string, number> }
export interface Worlds {
  terrains: Manifest[]; priors: { name: string; status: string; summary: string; terrain_id: string; parameters: PriorParameter[] }[];
  rovers: { name: string; notes: string }[]; controllers: Record<'drive' | 'search', Controller[]>; patch_half_size: Envelope;
}
export interface Health {
  commit: string | null; mujoco: string; registry: { id: string; calibration_state: string; parameters: Envelope; unknown: Envelope };
  terrains: { id: string; sha256: string; status: string }[]; sessions: string[];
}
export interface Prob { count: Envelope; rate: Envelope; ci95: Envelope; ci95_exact?: Envelope }
export interface CampaignResult {
  controller: string; requested: Envelope; finished: Envelope; success: Prob | null; outcomes: (Prob & { name: string })[];
  events: (Prob & { name: string; label: string })[]; conditioning: string | null; travel_time_p50: Envelope | null; seeds: { seed: number; outcome: string }[];
}
export interface Campaign {
  id: string; state: string; message: string | null; created_utc: string; seed_base: number; controllers: string[]; scenario: string; scenario_version: number;
  prior: string; title: string; current: string | null; results: CampaignResult[];
  paired: { a: string; b: string; pairs: Envelope; success_a: Envelope; success_b: Envelope; only_a: Envelope; only_b: Envelope; p_value: Envelope;
    difference: Envelope; difference_ci95: Envelope; note: string } | null;
}
export interface Judged { outcome: string; success: boolean; assisted: boolean; reason?: string; metrics: Record<string, Envelope> }
export interface ReplayBrief {
  id: string; scenario: string; scenario_version: number; title: string; task: 'drive' | 'search'; rover: string; seed: number; controller: string;
  duration: Envelope; result: Judged | null; world_sha256: string; commit: string | null; created_utc: string; live: boolean; verified_exact: boolean | null;
}
export interface Replay extends ReplayBrief { events: SimEvent[]; terrain_id: string }
export interface Series { replay_id: string; provenance: Provenance; source: string; columns: Record<string, (number | null)[]> & { kind: string[] } }
export interface Comparison {
  a: string; b: string; same_world: boolean; note: string; diverged_at: Envelope; divergence_threshold: Envelope; max_separation: Envelope;
  separation: { provenance: Provenance; source: string; time_s: number[]; metres: number[] };
}
export interface Job { id: string; kind: string; state: string; message: string | null; progress_s?: Envelope; replay_id?: string;
  result?: { exact: boolean; world_matches: boolean; ticks_compared: Envelope; ticks_recorded: Envelope; max_position_error: Envelope } }
export interface RegistryEntry { id: string; value: Envelope; text: string | null; source_kind: string; confidence: string; calibration_status: string; uncertainty: string | null; note: string; used_by: string[] }
export interface Registry { registry_id: string; calibration_state: string; parameters: RegistryEntry[] }

export interface Route { name: string; title: string; status: string; alternative_to: string | null; length: Envelope; xy: [number, number][] }
export interface Trails { site: string; crs: string; attribution: string; licence: string; provenance: Provenance; source: string; routes: Route[] }
export interface RiskCell { E: number; N: number; drives: number; failed: number; places: number; share: number | null; ci90: [number, number] | null; mostly: string | null; slope_deg: number }
export interface Risk { study: string; scenario: string; title: string; crs: string; provenance: Provenance; source: string; cell_m: number; min_drives: number; cells: RiskCell[]; note: string }
export interface RouteWeather { weather: string; legs: Envelope; success: Envelope; ci90: Envelope; failures_per_km: Envelope; failures_ci90: Envelope; against_base: Envelope; against_base_ci90: Envelope; clear: boolean }
export interface RouteComparison { study: string; note: string; routes: { route: string; title: string; length: Envelope; climb: Envelope; steepest: Envelope; weather: RouteWeather[] }[] }

export interface CorridorBrief { set: string; scenario: string; day: number; seed: number; code: string | null; controller: string | null; distance: Envelope; helps: Envelope; helps_per_km: Envelope; duration: Envelope; off_trail: Envelope; leaning_legs: Envelope; has_track: boolean }
export interface CorridorDay extends CorridorBrief {
  crs: string; provenance: Provenance; source: string; note: string; continuous: boolean;
  legs: { t: number; from_m: number; at: [number, number]; outcome: string; duration_s: number; path_m: number; off_trail_m: number | null; longest_contact_s: number | null }[];
  help_places: { t: number; at: [number, number]; exact: boolean; outcome: string; along_m: number }[];
  track: Record<'t' | 'E' | 'N' | 'yaw' | 'E_believed' | 'N_believed' | 'leg', number[]> | null;
  obstacles: { kind: string; E: number; N: number; size: number; length?: number | null; yaw?: number | null; leg?: number }[];
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function call(path: string, init?: RequestInit): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(path, init);
  } catch {
    throw new ApiError('The backend does not answer. Is it still running?', 0);
  }
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    throw new ApiError(body?.error ?? `The backend refused ${path}`, r.status);
  }
  return r;
}

export const get = async <T>(path: string): Promise<T> => (await call(path)).json();
export const post = async <T>(path: string, body?: unknown): Promise<T> =>
  (await call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}) })).json();
export const del = async (path: string): Promise<void> => void (await call(path, { method: 'DELETE' }));
export const binary = async (path: string): Promise<ArrayBuffer> => (await call(path)).arrayBuffer();

export interface Terrain { manifest: Manifest; heights: Float32Array }

/** Manifest and heights of one terrain, checked against the hash in the manifest. */
export async function loadTerrain(id: string, query = ''): Promise<Terrain> {
  const [manifest, buf] = await Promise.all([get<Manifest>(`/api/terrain/${id}/manifest${query}`), binary(`/api/terrain/${id}/heights${query}`)]);
  const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', buf))].map((b) => b.toString(16).padStart(2, '0')).join('');
  if (digest !== manifest.heights_sha256) throw new ApiError(`Heights of ${id} do not match their manifest`, 0);
  return { manifest, heights: new Float32Array(buf) };
}

export async function waitJob(id: string, onTick?: (j: Job) => void, cancelled?: () => boolean): Promise<Job> {
  for (;;) {
    const j = await get<Job>(`/api/jobs/${id}`);
    onTick?.(j);
    if (['done', 'failed', 'cancelled', 'interrupted'].includes(j.state)) return j;
    if (cancelled?.()) return j;
    await new Promise((r) => setTimeout(r, 400));
  }
}
