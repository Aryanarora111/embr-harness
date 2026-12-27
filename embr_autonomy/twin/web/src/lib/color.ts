// Inferno, sampled every eighth: perceptually uniform, dark = cool, bright = hot.
const INFERNO = [[0, 0, 4], [40, 11, 84], [101, 21, 110], [159, 42, 99], [212, 72, 66], [245, 125, 21], [250, 193, 39], [252, 255, 164]];

export function inferno(t: number): [number, number, number] {
  const x = Math.min(Math.max(t, 0), 1) * (INFERNO.length - 1);
  const i = Math.min(Math.floor(x), INFERNO.length - 2);
  const f = x - i;
  return [0, 1, 2].map((k) => INFERNO[i][k] * (1 - f) + INFERNO[i + 1][k] * f) as [number, number, number];
}

export const infernoCss = (t: number): string => `rgb(${inferno(t).map(Math.round).join(' ')})`;
export const INFERNO_GRADIENT = `linear-gradient(90deg, ${INFERNO.map((c, i) => `rgb(${c.join(' ')}) ${(100 * i) / (INFERNO.length - 1)}%`).join(', ')})`;

// One hue each. "Little" recedes towards the ground colour of the theme, so a small share does not look alarming.
const RAMPS = {
  slope: { light: ['#eeebf7', '#c5bde6', '#9485cc', '#65529f', '#3f2e6e'], dark: ['#35323f', '#57497f', '#8171b4', '#b3a7da', '#eeebf7'] },
  risk: { light: ['#f6eceb', '#f2b3b2', '#e27273', '#b83c3d', '#741c1e'], dark: ['#3d3233', '#743839', '#b34a4b', '#ea7778', '#fdd8d8'] },
};
export type Ramp = keyof typeof RAMPS;
export const SLOPE_TOP_DEG = 30;
const hex = (c: string): [number, number, number] => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)) as [number, number, number];

export function ramp(name: Ramp, t: number, theme: 'light' | 'dark'): [number, number, number] {
  const stops = RAMPS[name][theme];
  const x = Math.min(Math.max(t, 0), 1) * (stops.length - 1);
  const i = Math.min(Math.floor(x), stops.length - 2);
  const [a, b] = [hex(stops[i]), hex(stops[i + 1])];
  return [0, 1, 2].map((k) => a[k] + (b[k] - a[k]) * (x - i)) as [number, number, number];
}
export const rampCss = (name: Ramp, t: number, theme: 'light' | 'dark'): string => `rgb(${ramp(name, t, theme).map(Math.round).join(' ')})`;
export const rampGradient = (name: Ramp, theme: 'light' | 'dark'): string => `linear-gradient(90deg, ${[0, 0.25, 0.5, 0.75, 1].map((t) => rampCss(name, t, theme)).join(', ')})`;

/** Colour scale of the thermal views: from ambient to the hottest reading, at least `span` degrees wide. */
export function thermalScale(ambient: number, max: number, span = 40): (c: number) => number {
  const top = Math.max(max, ambient + span);
  return (c) => 0.12 + 0.88 * ((c - ambient) / (top - ambient));
}
