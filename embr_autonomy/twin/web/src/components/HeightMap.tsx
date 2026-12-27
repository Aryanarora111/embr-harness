import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';
import type { Theme } from '../store';

interface Props { heights: ArrayLike<number>; nrow: number; ncol: number; spacing: number; theme: Theme; label: string; contour?: number; onPick?: (u: number, v: number) => void; children?: ReactNode }

/** Hill-shaded map of a height grid, north up. Children are SVG in unit-less map coordinates (metres from the north-west corner). */
export function HeightMap({ heights, nrow, ncol, spacing, theme, label, contour, onPick, children }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current!;
    cv.width = ncol;
    cv.height = nrow;
    const ctx = cv.getContext('2d')!;
    const img = ctx.createImageData(ncol, nrow);
    let lo = Infinity;
    let hi = -Infinity;
    for (let i = 0; i < heights.length; i++) {
      lo = Math.min(lo, heights[i]);
      hi = Math.max(hi, heights[i]);
    }
    const [low, high] = theme === 'dark' ? [[52, 62, 50], [122, 114, 96]] : [[150, 166, 126], [222, 212, 188]];
    for (let r = 0, k = 0; r < nrow; r++) {
      for (let c = 0; c < ncol; c++, k++) {
        const gx = (heights[r * ncol + Math.min(c + 1, ncol - 1)] - heights[r * ncol + Math.max(c - 1, 0)]) / (2 * spacing);
        const gy = (heights[Math.max(r - 1, 0) * ncol + c] - heights[Math.min(r + 1, nrow - 1) * ncol + c]) / (2 * spacing);
        const n = Math.hypot(gx, gy, 1);
        const shade = Math.max(0, (0.5 * gx - 0.5 * gy + 0.7071) / n) / 0.7071; // light from the north-west
        const t = (heights[k] - lo) / Math.max(hi - lo, 1e-6);
        let f = 0.35 + 0.65 * Math.min(shade, 1.35);
        if (contour) {
          const b = Math.floor(heights[k] / contour);
          if ((c + 1 < ncol && Math.floor(heights[k + 1] / contour) !== b) || (r + 1 < nrow && Math.floor(heights[k + ncol] / contour) !== b)) f *= 0.82;
        }
        for (let q = 0; q < 3; q++) img.data[4 * k + q] = Math.min(255, (low[q] * (1 - t) + high[q] * t) * f);
        img.data[4 * k + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
  }, [heights, nrow, ncol, spacing, theme, contour]);
  const W = (ncol - 1) * spacing;
  const H = (nrow - 1) * spacing;
  return (
    <div className="map" style={{ aspectRatio: `${W} / ${H}`, maxWidth: `${(72 * W) / H}vh` }}>
      <canvas ref={ref} aria-label={label} role="img" />
      <svg viewBox={`0 0 ${W} ${H}`} className={onPick ? 'pick' : ''} onClick={(e) => { if (!onPick) return; const r = e.currentTarget.getBoundingClientRect(); onPick(((e.clientX - r.left) / r.width) * W, ((e.clientY - r.top) / r.height) * H); }}>{children}</svg>
    </div>
  );
}
