import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef } from 'react';
import type { ReactNode } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { RoverModel, StateMessage, Terrain, World } from '../api/client';
import { ENU_ROOT_QUATERNION, enuToThree, wxyzToXyzw, yawOf } from '../lib/frame';
import type { Camera, Layer, Theme } from '../store';
import { WorldObjects } from './Objects';
import { high, lowDpr } from './quality';
import { RoverMesh } from './Rover';
import { TerrainMesh } from './Terrain';
import type { Tint } from './Terrain';

export interface Pose { pos: number[]; quat: number[] }
/** Where the rover is right now: the live stream, or a point in a recording. */
export interface PoseSource {
  pose: () => Pose | null;
  moved: () => StateMessage['robot']['moved_rocks'];
  subscribe: (f: () => void) => () => void;
}

const SKY: Record<Theme, string> = { light: '#e4e9ee', dark: '#10151b' };

function Follow({ source, camera, home }: { source: PoseSource; camera: Camera; home: number }) {
  const { camera: cam, gl, invalidate } = useThree();
  const controls = useMemo(() => new OrbitControls(cam, gl.domElement), [cam, gl]);
  const state = useRef({ mode: '' as string, yaw: 0, last: new THREE.Vector3(), ready: false });
  useEffect(() => {
    controls.enableDamping = false;
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.minDistance = 1.2;
    controls.maxDistance = 140;
    const f = () => invalidate();
    controls.addEventListener('change', f);
    return () => {
      controls.removeEventListener('change', f);
      controls.dispose();
    };
  }, [controls, invalidate]);
  useFrame((_, dt) => {
    const p = source.pose();
    if (!p) return;
    const s = state.current;
    const at = new THREE.Vector3(...enuToThree(p.pos[0], p.pos[1], p.pos[2] + 0.15));
    const yaw = yawOf(p.quat);
    if (s.mode !== `${camera}${home}`) {
      s.mode = `${camera}${home}`;
      const [d, h] = camera === 'top' ? [0.02, 22] : camera === 'chase' ? [4.6, 2.5] : [11, 7];
      const side = camera === 'free' ? 0.7 : camera === 'chase' ? 0.32 : 0;
      controls.target.copy(at);
      cam.position.copy(at).add(new THREE.Vector3(...enuToThree(-d * Math.cos(yaw + side), -d * Math.sin(yaw + side), h)));
      s.yaw = yaw;
    } else if (camera !== 'free') {
      cam.position.add(at.clone().sub(s.last));
      controls.target.copy(at);
      if (camera === 'chase') {
        let turn = Math.atan2(Math.sin(yaw - s.yaw), Math.cos(yaw - s.yaw));
        turn *= 1 - Math.exp(-Math.min(dt, 0.1) * 2.2);
        cam.position.sub(at).applyAxisAngle(new THREE.Vector3(0, 1, 0), turn).add(at);
        s.yaw += turn;
        if (Math.abs(turn) > 1e-4) invalidate();
      }
    }
    s.last.copy(at);
    controls.update();
  });
  return null;
}

function Moving({ source, children }: { source: PoseSource; children: ReactNode }) {
  const ref = useRef<THREE.Group>(null);
  useFrame(() => {
    const p = source.pose();
    if (!p || !ref.current) return;
    ref.current.visible = true;
    ref.current.position.set(p.pos[0], p.pos[1], p.pos[2]);
    ref.current.quaternion.set(...wxyzToXyzw(p.quat));
  }, -1);
  return <group ref={ref} name="rover" visible={false}>{children}</group>;
}

function Sun({ source, theme }: { source: PoseSource; theme: Theme }) {
  const ref = useRef<THREE.DirectionalLight>(null);
  const { scene } = useThree();
  useEffect(() => {
    const l = ref.current!;
    scene.add(l.target);
    return () => void scene.remove(l.target);
  }, [scene]);
  useFrame(() => {
    const p = source.pose();
    if (!p || !ref.current) return;
    const at = enuToThree(p.pos[0], p.pos[1], p.pos[2]);
    ref.current.target.position.set(...at);
    ref.current.position.set(at[0] - 14, at[1] + 20, at[2] - 10);
  });
  return (
    <directionalLight ref={ref} intensity={theme === 'dark' ? 2.4 : 2.6} color={theme === 'dark' ? '#cfd8e6' : '#fff6e6'} castShadow={high}
      shadow-mapSize={[2048, 2048]} shadow-bias={-0.0004} shadow-normalBias={0.03} shadow-camera-left={-14} shadow-camera-right={14}
      shadow-camera-top={14} shadow-camera-bottom={-14} shadow-camera-far={60} />
  );
}

/** Measures frame times and exposes the drawn rover pose, for the end-to-end checks. */
function Probe({ id }: { id: string }) {
  const { scene, gl } = useThree();
  const times = useRef<number[]>([]);
  useEffect(() => {
    const w = window as unknown as { __embr?: Record<string, unknown> };
    w.__embr = { ...w.__embr, [id]: {
      frames: () => times.current.splice(0),
      calls: () => gl.info.render.calls,
      roverMatrix: () => {
        const r = scene.getObjectByName('rover');
        r?.updateWorldMatrix(true, false);
        return r ? [...r.matrixWorld.elements] : null;
      },
      trail: () => {
        const out: number[][] = [];
        scene.traverse((o) => {
          if (o.name !== 'trail') return;
          o.updateWorldMatrix(true, false);
          const p = (o as THREE.Mesh).geometry.getAttribute('instanceStart');
          for (let i = 0; p && i < p.count; i++) out.push(new THREE.Vector3().fromBufferAttribute(p, i).applyMatrix4(o.matrixWorld).toArray());
        });
        return out;
      },
      terrainPosts: () => (scene.getObjectByName('terrain') as THREE.Mesh | undefined)?.geometry.getAttribute('position').count ?? null,
    } };
  }, [gl, id, scene]);
  useFrame(() => {
    times.current.push(performance.now());
    if (times.current.length > 2000) times.current.splice(0, 1000);
  });
  return null;
}

function Wake({ source, always }: { source: PoseSource; always: boolean }) {
  const { invalidate } = useThree();
  useEffect(() => (always ? undefined : source.subscribe(() => invalidate())), [always, invalidate, source]);
  return null;
}

interface Props {
  id: string; label: string; source: PoseSource; terrain: Terrain; world: World | null; rover: RoverModel; theme: Theme; camera: Camera; home?: number;
  layers: Record<Layer, boolean>; active: boolean; tint?: Tint | null; onRover?: ReactNode; children?: ReactNode;
}

export function View({ id, label, source, terrain, world, rover, theme, camera, home = 0, layers, active, tint, onRover, children }: Props) {
  return (
    <Canvas key={theme} shadows={high ? 'percentage' : false} dpr={high ? [1, 2] : lowDpr} frameloop={active ? 'always' : 'demand'} aria-label={label} role="img"
      gl={{ antialias: high, powerPreference: 'high-performance' }} camera={{ fov: 42, near: 0.05, far: 400, position: [6, 5, 6] }}>
      <color attach="background" args={[SKY[theme]]} />
      <fog attach="fog" args={[SKY[theme], 45, 130]} />
      <hemisphereLight args={theme === 'dark' ? ['#b4c4da', '#6a6656', 2.6] : ['#e6eef8', '#a39a7c', 2.1]} />
      <Sun source={source} theme={theme} />
      <Follow source={source} camera={camera} home={home} />
      <Wake source={source} always={active} />
      <Probe id={id} />
      <group quaternion={ENU_ROOT_QUATERNION}>
        <TerrainMesh terrain={terrain} theme={theme} contours={layers.contours} tint={tint} />
        {world && layers.objects && <WorldObjects world={world} theme={theme} source={source} />}
        <Moving source={source}>
          <RoverMesh model={rover} collision={layers.collision} theme={theme} />
          {onRover}
        </Moving>
        {children}
      </group>
    </Canvas>
  );
}
