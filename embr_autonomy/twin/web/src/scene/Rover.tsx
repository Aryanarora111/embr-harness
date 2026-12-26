import { useEffect, useMemo, useState } from 'react';
import * as THREE from 'three';
import { binary } from '../api/client';
import type { RoverGeom, RoverModel } from '../api/client';
import { wxyzToXyzw } from '../lib/frame';
import type { Theme } from '../store';
import { high } from './quality';

const cache = new Map<string, Promise<THREE.BufferGeometry>>();

function loadMesh(url: string): Promise<THREE.BufferGeometry> {
  const path = `${url}?cell_mm=${high ? 0 : 12}`;
  let p = cache.get(path);
  if (!p) {
    p = binary(path).then((buf) => {
      const [nv, nf] = new Uint32Array(buf, 0, 2);
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(buf, 8, nv * 3), 3));
      g.setIndex(new THREE.BufferAttribute(new Uint32Array(buf, 8 + nv * 12, nf * 3), 1));
      return g;
    });
    p.catch(() => cache.delete(path));
    cache.set(path, p);
  }
  return p;
}

/** MuJoCo primitives have their long axis along z and half sizes; three.js uses y and full sizes. */
function primitive(g: RoverGeom): THREE.BufferGeometry | null {
  const [a, b, c] = g.size;
  if (g.type === 'box') return new THREE.BoxGeometry(2 * a, 2 * b, 2 * c);
  if (g.type === 'sphere') return new THREE.SphereGeometry(a, 20, 14);
  if (g.type === 'cylinder') return new THREE.CylinderGeometry(a, a, 2 * b, 32).rotateX(Math.PI / 2);
  if (g.type === 'capsule') return new THREE.CapsuleGeometry(a, 2 * b, 6, 14).rotateX(Math.PI / 2);
  return null;
}

function Geom({ g, collision, theme }: { g: RoverGeom; collision: boolean; theme: Theme }) {
  const [mesh, setMesh] = useState<THREE.BufferGeometry | null>(null);
  useEffect(() => {
    let on = true;
    if (g.mesh) loadMesh(g.mesh).then((m) => on && setMesh(m)).catch(() => undefined);
    return () => void (on = false);
  }, [g.mesh]);
  const shape = useMemo(() => (g.mesh ? null : primitive(g)), [g]);
  const geometry = g.mesh ? mesh : shape;
  if (!geometry) return null;
  const pose = { position: g.pos as [number, number, number], quaternion: wxyzToXyzw(g.quat_wxyz) };
  if (g.mesh) {
    return (
      <mesh {...pose} geometry={geometry} castShadow receiveShadow>
        <meshStandardMaterial color={theme === 'dark' ? '#d3d8de' : '#5c6570'} metalness={0} roughness={0.55} flatShading />
      </mesh>
    );
  }
  if (!g.collides) {
    return <mesh {...pose} geometry={geometry}><meshStandardMaterial color="#2B8A3E" roughness={0.6} /></mesh>;
  }
  return collision ? (
    <mesh {...pose} geometry={geometry}><meshBasicMaterial color="#1c7ed6" wireframe transparent opacity={0.55} /></mesh>
  ) : null;
}

/** The rover from the compiled MuJoCo model: the CAD mesh, and on request the shapes physics collides with. */
export function RoverMesh({ model, collision, theme }: { model: RoverModel; collision: boolean; theme: Theme }) {
  return (
    <>
      {model.bodies.map((b) => (
        <group key={b.name} name={b.name} position={b.pos as [number, number, number]} quaternion={wxyzToXyzw(b.quat_wxyz)}>
          {model.geoms.filter((g) => g.body === b.name).map((g) => <Geom key={g.name} g={g} collision={collision} theme={theme} />)}
        </group>
      ))}
    </>
  );
}
