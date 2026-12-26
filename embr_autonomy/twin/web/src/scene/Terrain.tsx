import { useEffect, useMemo } from 'react';
import * as THREE from 'three';
import type { Terrain as TerrainData } from '../api/client';
import { terrainMesh } from '../lib/frame';
import type { Theme } from '../store';

/** Colour per post, 0 to 255; null leaves the map colouring. Shown nearly unshaded, so that it can be read against its legend. */
export type Tint = (post: number) => [number, number, number] | null;

// Map colouring, not measurement: valley green, dry grass, bare soil. Dark mode is the same map at dusk.
const RAMP: Record<Theme, [number, string][]> = {
  light: [[0, '#8d9d76'], [0.45, '#b3ad82'], [0.8, '#c4b594'], [1, '#d2c9b4']],
  dark: [[0, '#43503f'], [0.45, '#595a45'], [0.8, '#686150'], [1, '#787262']],
};

export function TerrainMesh({ terrain, theme, contours, tint }: { terrain: TerrainData; theme: Theme; contours: boolean; tint?: Tint | null }) {
  const { manifest, heights } = terrain;
  const geometry = useMemo(() => {
    const m = terrainMesh(heights, manifest.grid);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(m.positions, 3));
    g.setIndex(new THREE.BufferAttribute(m.indices, 1));
    g.computeVertexNormals();
    const [lo, hi] = manifest.range_m;
    const stops = RAMP[theme].map(([t, c]) => [t, new THREE.Color(c)] as const);
    const colors = new Float32Array(heights.length * 3);
    const c = new THREE.Color();
    for (let i = 0; i < heights.length; i++) {
      const over = tint?.(i);
      if (over) {
        c.setRGB(over[0] / 255, over[1] / 255, over[2] / 255, THREE.SRGBColorSpace).toArray(colors, 3 * i);
        continue;
      }
      const t = (heights[i] - lo) / Math.max(hi - lo, 1e-6);
      const k = Math.max(1, stops.findIndex((s) => s[0] >= t));
      const [t0, a] = stops[k - 1];
      const [t1, b] = stops[k];
      c.copy(a).lerp(b, (t - t0) / (t1 - t0)).toArray(colors, 3 * i);
    }
    g.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    return g;
  }, [heights, manifest, theme, tint]);
  useEffect(() => () => geometry.dispose(), [geometry]);

  const flat = !!tint;
  const material = useMemo(() => {
    const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, metalness: 0, toneMapped: !flat });
    m.onBeforeCompile = (s) => {
      s.uniforms.uContour = { value: contours ? 1 : 0 };
      s.uniforms.uInk = { value: new THREE.Color(theme === 'dark' ? '#d9d2ba' : '#4a4632') };
      s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vEnu;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvEnu = position;');
      s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
varying vec3 vEnu; uniform float uContour; uniform vec3 uInk;
float ink(float v, float step, float w) { float f = v / step; float d = abs(fract(f - 0.5) - 0.5) / max(fwidth(f), 1e-5); return 1.0 - smoothstep(w - 0.6, w + 0.6, d); }`)
        .replace('#include <color_fragment>', `#include <color_fragment>
float fade = exp(-length(vViewPosition) / 45.0);
float line = max(0.20 * ink(vEnu.z, 0.25, 0.5), 0.42 * ink(vEnu.z, 1.0, 0.8)) * (0.35 + 0.65 * fade);
float grid = 0.10 * max(ink(vEnu.x, 10.0, 0.6), ink(vEnu.y, 10.0, 0.6));
diffuseColor.rgb = mix(diffuseColor.rgb, uInk, uContour * max(line, grid));`)
        .replace('#include <opaque_fragment>', `${flat ? 'outgoingLight = mix(outgoingLight, diffuseColor.rgb, 0.85);' : ''}\n#include <opaque_fragment>`);
    };
    m.customProgramCacheKey = () => (flat ? 'embr-tint' : 'embr');
    return m;
  }, [contours, theme, flat]);
  useEffect(() => () => material.dispose(), [material]);

  return <mesh name="terrain" geometry={geometry} material={material} receiveShadow />;
}
