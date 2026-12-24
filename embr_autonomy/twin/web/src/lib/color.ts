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

/** Colour scale of the thermal views: from ambient to the hottest reading, at least `span` degrees wide. */
export function thermalScale(ambient: number, max: number, span = 40): (c: number) => number {
  const top = Math.max(max, ambient + span);
  return (c) => 0.12 + 0.88 * ((c - ambient) / (top - ambient));
}
