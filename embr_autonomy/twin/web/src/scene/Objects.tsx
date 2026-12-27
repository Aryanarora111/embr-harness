import { useFrame } from '@react-three/fiber';
import { useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { World } from '../api/client';
import { wxyzToXyzw } from '../lib/frame';
import type { Theme } from '../store';
import type { PoseSource } from './View';

const M = new THREE.Matrix4();
const Q = new THREE.Quaternion();
const UP = new THREE.Vector3(0, 0, 1);
const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);

function Instances({ matrices, geometry, color, shadow = true }: { matrices: THREE.Matrix4[]; geometry: THREE.BufferGeometry; color: string; shadow?: boolean }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    matrices.forEach((m, i) => ref.current!.setMatrixAt(i, m));
    ref.current!.instanceMatrix.needsUpdate = true;
    ref.current!.computeBoundingSphere();
  }, [matrices]);
  return (
    <instancedMesh key={matrices.length} ref={ref} args={[geometry, undefined, matrices.length]} castShadow={shadow} receiveShadow>
      <meshStandardMaterial color={color} roughness={0.95} flatShading />
    </instancedMesh>
  );
}

/** Trees, rocks and logs with the shapes the physics model has (upper trunks and canopies are visual there too). */
export function WorldObjects({ world, theme, source }: { world: World; theme: Theme; source: PoseSource }) {
  const shapes = useMemo(() => ({
    trunk: new THREE.CylinderGeometry(1, 1, 1, 10).rotateX(Math.PI / 2),
    ball: new THREE.IcosahedronGeometry(1, 2),
    rock: new THREE.IcosahedronGeometry(1, 1),
    log: new THREE.CylinderGeometry(1, 1, 1, 10).rotateX(Math.PI / 2),
  }), []);
  const m = useMemo(() => {
    const still = Q.clone().identity();
    const lower = world.trees.map((t) => {
      const h = Math.min(3, t.height);
      return new THREE.Matrix4().compose(V(t.x, t.y, t.z + h / 2 - 0.2), still, V(t.dbh / 2, t.dbh / 2, h));
    });
    const upper = world.trees.map((t) => {
      const h0 = Math.min(3, t.height);
      const h = Math.max(t.height - h0, 0.1);
      return new THREE.Matrix4().compose(V(t.x, t.y, t.z + h0 + h / 2 - 0.2), still, V(0.4 * t.dbh, 0.4 * t.dbh, h));
    });
    const canopy = world.trees.map((t) => {
      const r = Math.max(1.2, 0.18 * t.height);
      return new THREE.Matrix4().compose(V(t.x, t.y, t.z + 0.62 * t.height), still, V(r, r, 0.35 * t.height));
    });
    const rock = (r: World['rocks'][number]) =>
      new THREE.Matrix4().compose(V(r.x, r.y, r.z), new THREE.Quaternion().setFromAxisAngle(UP, r.yaw), V(r.rx, r.ry, r.rz));
    const logs = world.logs.map((l) => {
      const dir = V(l.length * Math.cos(l.yaw), l.length * Math.sin(l.yaw), l.z1 - l.z0);
      return new THREE.Matrix4().compose(V(l.x, l.y, (l.z0 + l.z1) / 2), new THREE.Quaternion().setFromUnitVectors(UP, dir.clone().normalize()),
        V(l.radius, l.radius, dir.length()));
    });
    return { trunks: [...lower, ...upper], canopy, fixed: world.rocks.filter((r) => !r.free).map(rock), logs };
  }, [world]);

  const free = useMemo(() => world.rocks.filter((r) => r.free), [world]);
  const freeRef = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    free.forEach((r, i) => freeRef.current?.setMatrixAt(i, M.compose(V(r.x, r.y, r.z), Q.setFromAxisAngle(UP, r.yaw), V(r.rx, r.ry, r.rz))));
    if (freeRef.current) freeRef.current.instanceMatrix.needsUpdate = true;
  }, [free]);
  useFrame(() => {
    const moved = source.moved();
    if (!moved.length || !freeRef.current) return;
    for (const p of moved) {
      const i = free.findIndex((r) => r.index === p.index);
      if (i < 0) continue;
      const r = free[i];
      freeRef.current.setMatrixAt(i, M.compose(V(...p.pos_enu), Q.set(...wxyzToXyzw(p.quat_wxyz)), V(r.rx, r.ry, r.rz)));
    }
    freeRef.current.instanceMatrix.needsUpdate = true;
  });

  const dark = theme === 'dark';
  return (
    <group name="objects">
      {m.trunks.length > 0 && <Instances matrices={m.trunks} geometry={shapes.trunk} color={dark ? '#5d4b3a' : '#7a6350'} />}
      {m.canopy.length > 0 && <Instances matrices={m.canopy} geometry={shapes.ball} color={dark ? '#34493a' : '#5f7f5e'} />}
      {m.fixed.length > 0 && <Instances matrices={m.fixed} geometry={shapes.rock} color={dark ? '#7b7a76' : '#8f8d87'} />}
      {m.logs.length > 0 && <Instances matrices={m.logs} geometry={shapes.log} color={dark ? '#6b543e' : '#8b6f55'} />}
      {free.length > 0 && (
        <instancedMesh key={free.length} ref={freeRef} args={[shapes.rock, undefined, free.length]} castShadow receiveShadow frustumCulled={false}>
          <meshStandardMaterial color={dark ? '#9a917f' : '#aaa08d'} roughness={0.95} flatShading />
        </instancedMesh>
      )}
    </group>
  );
}
