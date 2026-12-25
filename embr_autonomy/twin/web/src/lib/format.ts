import type { Envelope } from '../api/client';

export const MISSING = '--';
/** Pass as `digits` to show a parameter as it is stored, up to five significant digits. */
export const AS_STORED = -1;
const DIGITS: Record<string, number> = { m: 2, 'm/s': 2, deg: 1, 'deg/s': 1, degC: 1, 'N m': 2, 'rad/s': 2, s: 1, '%': 0, x: 2, count: 0, ticks: 0, A: 2, Hz: 1 };
const UNITS: Record<string, string> = { degC: '°C', deg: '°', 'deg/s': '°/s', 'N m': 'N·m', count: '', ticks: '', '1': '', x: '×', 'N*m': 'N·m', 'kg*m^2': 'kg·m²' };

export const unitLabel = (u: string): string => UNITS[u] ?? u;

export function formatNumber(v: number, unit: string, digits?: number): string {
  const d = digits ?? DIGITS[unit];
  if (d === undefined || d < 0) return String(Math.abs(v) < 1e-12 ? 0 : Number(v.toPrecision(5))) /* rounding dust from CAD exports */;
  const s = v.toFixed(d);
  return Number(s) === 0 ? (0).toFixed(d) : s;
}

export function formatEnvelope(e: Envelope | null | undefined, digits?: number): string {
  if (!e || e.value === null || e.value === undefined) return MISSING;
  if (Array.isArray(e.value)) return e.value.map((v) => (v === null ? MISSING : formatNumber(v, e.unit, digits))).join(', ');
  return formatNumber(e.value, e.unit, digits);
}

export const percent = (e: Envelope | null | undefined): string =>
  !e || e.value === null ? MISSING
    : Array.isArray(e.value) ? `${Math.round(100 * (e.value[0] ?? NaN))} to ${Math.round(100 * (e.value[1] ?? NaN))}%`
    : `${Math.round(100 * e.value)}%`;

export function clock(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return MISSING;
  const s = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

export const words = (s: string): string => s.replace(/_/g, ' ').toLowerCase();
export const sentence = (s: string): string => {
  const w = words(s).replace(/\b(ubco|cad|gnss|imu|dtm|dem|rl)\b/g, (a) => a.toUpperCase());
  return w.charAt(0).toUpperCase() + w.slice(1);
};
export const num = (e: Envelope | null | undefined): number | null => (e && typeof e.value === 'number' ? e.value : null);
