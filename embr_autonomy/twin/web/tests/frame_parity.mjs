// Runs the drawing code of the web app on numbers from stdin and prints where things end up.
// The Python check compares the answers with MuJoCo. Usage: node tests/frame_parity.mjs < in.json
import { readFileSync } from 'node:fs';
import * as THREE from 'three';
import { ENU_ROOT_QUATERNION, quatEnuToThree, surfaceHeight, terrainMesh, wxyzToXyzw, yawOf } from '../src/lib/frame.ts';

const q = JSON.parse(readFileSync(0, 'utf8'));
const bytes = Buffer.from(q.heights_b64, 'base64');
const h = new Float32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);

// Terrain exactly as the 3D view builds it, then rays straight down through the scene graph.
const m = terrainMesh(h, q.grid);
const g = new THREE.BufferGeometry();
g.setAttribute('position', new THREE.BufferAttribute(m.positions, 3));
g.setIndex(new THREE.BufferAttribute(m.indices, 1));
const root = new THREE.Group();
root.quaternion.set(...ENU_ROOT_QUATERNION);
const mesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
root.add(mesh);
const rover = new THREE.Group();
root.add(rover);
root.updateMatrixWorld(true);
const ray = new THREE.Raycaster();
const down = new THREE.Vector3(0, -1, 0);
const drawn = q.points.map(([x, y], i) => {
  if (i >= q.raycasts) return null; // brute force through every triangle, so only some of them
  ray.set(new THREE.Vector3(x, 500, -y), down);
  return ray.intersectObject(mesh)[0]?.point.y ?? null;
});
const formula = q.points.map(([x, y]) => surfaceHeight(h, q.grid, x, y));

const v = new THREE.Vector3();
const poses = q.poses.map(({ pos, quat, offsets }) => {
  rover.position.set(...pos);
  rover.quaternion.set(...wxyzToXyzw(quat));
  root.updateMatrixWorld(true);
  const ahead = v.set(1, 0, 0).transformDirection(rover.matrixWorld).clone();
  const direct = new THREE.Quaternion(...quatEnuToThree(quat));
  return {
    points: offsets.map((o) => v.set(...o).applyMatrix4(rover.matrixWorld).toArray()),
    heading: Math.atan2(-ahead.z, ahead.x), // screen axes back to a compass angle
    yaw: yawOf(quat),
    up: v.set(0, 0, 1).transformDirection(rover.matrixWorld).toArray(),
    up_direct: v.set(0, 1, 0).applyQuaternion(direct).toArray(),
  };
});
console.log(JSON.stringify({ drawn, formula, poses }));
