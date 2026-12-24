/**
 * Universal 5-Topology 3D Environment Builder (`frontend/src/engine3d/topologyBuilder.ts`).
 *
 * ZERO hardcoded story themes — every space on earth is constructed purely from
 * `TopologySpecV7` + `AtmosphereSpecV7`:
 *   1. `enclosed_box`       — 4 walls with punched-out transparent window/door `openings[]`,
 *                             ceiling (`flat | arched | truss_beams | domed | open_rafters`)
 *   2. `open_horizon`       — infinite ground (`flat | rolling_hills | water_ripples | road_marked`)
 *                             + 3D horizon silhouette (`mountains | city_skyline | sand_dunes | coastline | forest`)
 *   3. `corridor_tunnel`    — repeating architectural bays along `-Z` with overhead frames & lights
 *   4. `aerial_void`        — 3-stop sky dome + colored fog + animated 3D `floatingElements`
 *   5. `windowed_interior`  — cabin wall with real punched `oval`/`rect` window opening onto
 *                             a continuously scrolling exterior 3D sky/cloud/horizon world!
 */

import * as THREE from 'three';
import type { AtmosphereSpecV7, EnvironmentSpecV7, OpeningSpecV7, TopologySpecV7, ZoneV7 } from './typesV7';
import {
  addToonOutline,
  createToonMaterial,
  DisposableBag,
  getThreeBandToonGradient,
  LOOK_DEV_PALETTES,
  LOOK_DEV_STYLE,
  seededRand,
  type LookDevMoodV7,
} from './toonMaterials';

/**
 * Floor/ground apron extending toward +Z (camera side). Staged portrait framing backs
 * the camera far behind the authored room/corridor depth; without this apron the frame
 * bottom exposes the bare sky/background colour.
 */
const FLOOR_FRONT_APRON = 80;
/** Symmetric horizon ground span (within sky dome radius 90) for open_horizon. */
const OPEN_GROUND_SPAN = 180;

export interface BuiltTopologyV7 {
  group: THREE.Group;
  update: (localTimeSec: number, beatNorm: number) => void;
  applyEnvironment: (
    targetEnv: EnvironmentSpecV7 | null | undefined,
    prevEnv: EnvironmentSpecV7 | null | undefined,
    lerpT: number,
    timeSec: number
  ) => { fogColor: string; fogDensity: number; bgColor: string; starfieldOpacity: number };
  applyLookDevLighting: (options: {
    mood: LookDevMoodV7;
    cameraPosition: THREE.Vector3;
  }) => void;
  setBackdropMode: (enabled: boolean) => void;
}

interface DynamicSkyHandle {
  mesh: THREE.Mesh;
  redraw: (skyTop: string, skyHorizon: string, skyBottom: string, starOpacity: number, timeSec: number) => void;
}

function createDynamicSkyDome(atmo: AtmosphereSpecV7, bag: DisposableBag): DynamicSkyHandle {
  const W = 2048;
  const H = 1024;
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d')!;

  // Pre-seed deterministic crisp pinpoint starfield packed across camera-visible upper sky (`y: 60..530`)
  const rng = seededRand(9941);
  const stars: Array<{ x: number; y: number; r: number; phase: number; tint: string; sparkle: boolean }> = [];
  const starTints = ['#FFFFFF', '#E0F2FE', '#FEF08A', '#C7D2FE', '#FDE68A'];
  for (let i = 0; i < 650; i++) {
    // Pack 72% into the horizon-to-mid-sky elevation band (`240..525`) visible in 9:16 portrait camera!
    const inHorizonBand = i < 468;
    const y = inHorizonBand ? 240 + rng() * 285 : 44 + rng() * 200;
    stars.push({
      x: rng() * W,
      y,
      r: (i % 14 === 0 ? 2.4 : 1.0) + rng() * 1.4,
      phase: rng() * Math.PI * 2,
      tint: starTints[i % starTints.length],
      sparkle: i % 16 === 0,
    });
  }

  // Soft daytime cartoon clouds on sky dome (fade cleanly to 0 when `starOpacity` rises!)
  const clouds: Array<{ x: number; y: number; s: number }> = [
    { x: 280, y: 410, s: 1.8 },
    { x: 840, y: 370, s: 2.1 },
    { x: 1420, y: 400, s: 1.7 },
    { x: 1840, y: 380, s: 1.9 },
  ];

  const tex = bag.trackTexture(new THREE.CanvasTexture(canvas));
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;

  const redraw = (
    skyTop: string,
    skyHorizon: string,
    skyBottom: string,
    starOpacity: number,
    timeSec: number
  ) => {
    const grad = ctx.createLinearGradient(0, 0, 0, H);
    grad.addColorStop(0.0, skyTop || '#0284C7');
    grad.addColorStop(0.54, skyHorizon || '#7DD3FC');
    grad.addColorStop(1.0, skyBottom || '#E0F2FE');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    const clampedOp = Math.max(0, Math.min(1, starOpacity));

    // Soft bright daytime clouds ONLY when sky is bright (vanish cleanly as sky goes pitch-black!)
    const cloudAlpha = Math.max(0, 1 - clampedOp * 2.5);
    if (cloudAlpha > 0.04) {
      ctx.save();
      ctx.globalAlpha = cloudAlpha * 0.72;
      ctx.fillStyle = '#FFFFFF';
      for (const cl of clouds) {
        const cx = (cl.x + timeSec * 9.0) % W;
        const cy = cl.y;
        const s = cl.s;
        ctx.beginPath();
        ctx.arc(cx - 24 * s, cy, 16 * s, 0, Math.PI * 2);
        ctx.arc(cx, cy - 8 * s, 22 * s, 0, Math.PI * 2);
        ctx.arc(cx + 26 * s, cy, 15 * s, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    if (clampedOp > 0.02) {
      // Subtle cosmic indigo nebula ribbon across upper dark sky
      const neb = ctx.createRadialGradient(W * 0.5, 380, 40, W * 0.5, 380, 820);
      neb.addColorStop(0, `rgba(99, 102, 241, ${(clampedOp * 0.24).toFixed(3)})`);
      neb.addColorStop(1, 'rgba(3, 7, 18, 0)');
      ctx.fillStyle = neb;
      ctx.fillRect(0, 0, W, 620);

      for (const s of stars) {
        const twinkle = 0.65 + 0.35 * Math.sin(timeSec * 3.6 + s.phase);
        ctx.globalAlpha = clampedOp * twinkle;
        ctx.fillStyle = s.tint;
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
        ctx.fill();

        if (s.sparkle) {
          // Crisp delicate 4-point star flare (sharp & pinpoint in 9:16 video!)
          ctx.strokeStyle = s.tint;
          ctx.lineWidth = 1.3;
          const arm = s.r * 3.4;
          ctx.beginPath();
          ctx.moveTo(s.x - arm, s.y);
          ctx.lineTo(s.x + arm, s.y);
          ctx.moveTo(s.x, s.y - arm);
          ctx.lineTo(s.x, s.y + arm);
          ctx.stroke();
        }
      }
      ctx.globalAlpha = 1.0;
    }
    tex.needsUpdate = true;
  };

  redraw(atmo.skyTop || '#0284C7', atmo.skyHorizon || '#7DD3FC', atmo.skyBottom || '#E0F2FE', 0, 0);

  const geo = bag.trackGeometry(new THREE.SphereGeometry(90, 28, 18));
  const mat = bag.trackMaterial(
    new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, depthWrite: false, fog: false })
  );
  const sky = new THREE.Mesh(geo, mat);
  sky.name = '__sky_dome';
  return { mesh: sky, redraw };
}

/**
 * Builds a wall mesh (`width x height`) with real punched-out transparent openings (`rect | oval | arch`)
 * plus dark cel-shaded frames and mullions!
 */
function buildPunchedWall(
  wallW: number,
  wallH: number,
  openings: OpeningSpecV7[],
  wallMat: THREE.Material,
  bag: DisposableBag
): THREE.Group {
  const wallGroup = new THREE.Group();
  const shape = new THREE.Shape();
  shape.moveTo(-wallW / 2, 0);
  shape.lineTo(wallW / 2, 0);
  shape.lineTo(wallW / 2, wallH);
  shape.lineTo(-wallW / 2, wallH);
  shape.closePath();

  const frameGroup = new THREE.Group();

  for (const op of openings) {
    const cx = op.position?.[0] ?? 0;
    const cy = op.position?.[1] ?? wallH * 0.5;
    const ow = Math.min(wallW * 0.85, Math.max(0.5, op.size?.[0] ?? 2.2));
    const oh = Math.min(wallH * 0.85, Math.max(0.5, op.size?.[1] ?? 2.0));

    const hole = new THREE.Path();
    if (op.shape === 'oval') {
      hole.absellipse(cx, cy, ow / 2, oh / 2, 0, Math.PI * 2, false, 0);
      // Thick cel-shaded oval frame ring
      const frameRingGeo = bag.trackGeometry(
        new THREE.TorusGeometry((ow + oh) * 0.25, 0.09, 10, 32)
      );
      const frameMat = createToonMaterial(op.frameColor || '#CBD5E1', bag);
      const ring = new THREE.Mesh(frameRingGeo, frameMat);
      ring.scale.set(ow / ((ow + oh) * 0.5), oh / ((ow + oh) * 0.5), 1.0);
      ring.position.set(cx, cy, 0.14);
      addToonOutline(ring, bag, { thresholdDeg: 35 });
      frameGroup.add(ring);
    } else if (op.shape === 'arch') {
      const r = ow / 2;
      const straightH = Math.max(0.1, oh - r);
      hole.moveTo(cx - r, cy - oh / 2);
      hole.lineTo(cx + r, cy - oh / 2);
      hole.lineTo(cx + r, cy - oh / 2 + straightH);
      hole.absarc(cx, cy - oh / 2 + straightH, r, 0, Math.PI, false);
      hole.closePath();
    } else {
      const x0 = cx - ow / 2;
      const y0 = cy - oh / 2;
      hole.moveTo(x0, y0);
      hole.lineTo(x0 + ow, y0);
      hole.lineTo(x0 + ow, y0 + oh);
      hole.lineTo(x0, y0 + oh);
      hole.closePath();

      // Crisp window frame & mullions
      const frameMat = createToonMaterial(op.frameColor || '#1E293B', bag);
      const barT = 0.11;
      const topBar = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(ow + barT * 2, barT, 0.22)), frameMat);
      topBar.position.set(cx, y0 + oh, 0.11);
      const botBar = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(ow + barT * 2, barT, 0.22)), frameMat);
      botBar.position.set(cx, y0, 0.11);
      const leftBar = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(barT, oh, 0.22)), frameMat);
      leftBar.position.set(x0, cy, 0.11);
      const rightBar = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(barT, oh, 0.22)), frameMat);
      rightBar.position.set(x0 + ow, cy, 0.11);
      frameGroup.add(topBar, botBar, leftBar, rightBar);

      const mullions = op.mullions ?? 2;
      for (let m = 1; m <= mullions; m++) {
        const mx = x0 + (ow * m) / (mullions + 1);
        const mbar = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(0.06, oh, 0.16)), frameMat);
        mbar.position.set(mx, cy, 0.1);
        frameGroup.add(mbar);
      }
      // Faint reflective sky glass pane
      const glassMat = bag.trackMaterial(
        new THREE.MeshBasicMaterial({
          color: 0xe0f2fe,
          transparent: true,
          opacity: 0.22,
          side: THREE.DoubleSide,
        })
      );
      const glass = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(ow, oh)), glassMat);
      glass.position.set(cx, cy, 0.08);
      frameGroup.add(glass);
    }
    shape.holes.push(hole);
  }

  const wallGeo = bag.trackGeometry(
    new THREE.ExtrudeGeometry(shape, { depth: 0.24, bevelEnabled: false })
  );
  // Normalize UVs smoothly so surface patterns tile naturally
  const uv = wallGeo.attributes.uv;
  for (let i = 0; i < uv.count; i++) {
    uv.setXY(i, uv.getX(i) / Math.max(4, wallW * 0.5), uv.getY(i) / Math.max(4, wallH * 0.5));
  }
  uv.needsUpdate = true;

  const wallMesh = new THREE.Mesh(wallGeo, wallMat);
  wallMesh.receiveShadow = true;
  wallMesh.castShadow = false;
  addToonOutline(wallMesh, bag, { thresholdDeg: 30 });
  wallGroup.add(wallMesh);
  wallGroup.add(frameGroup);
  return wallGroup;
}

function buildHorizonSilhouette(
  profile: string,
  atmo: AtmosphereSpecV7,
  bag: DisposableBag
): THREE.Group {
  const g = new THREE.Group();
  if (!profile || profile === 'none') return g;
  const rng = seededRand(profile.length * 409 + 19);

  if (profile === 'mountains') {
    const matFar = createToonMaterial('#64748B', bag);
    const matMid = createToonMaterial('#475569', bag);
    for (let i = 0; i < 14; i++) {
      const ang = (i / 14) * Math.PI * 2;
      const dist = 36 + rng() * 14;
      const h = 8 + rng() * 11;
      const r = 6 + rng() * 6;
      const cone = new THREE.Mesh(bag.trackGeometry(new THREE.ConeGeometry(r, h, 5)), i % 2 === 0 ? matFar : matMid);
      cone.position.set(Math.cos(ang) * dist, h * 0.45, Math.sin(ang) * dist);
      addToonOutline(cone, bag, { thresholdDeg: 28 });
      g.add(cone);
    }
  } else if (profile === 'city_skyline') {
    const colors = ['#94A3B8', '#CBD5E1', '#64748B', '#E2E8F0'];
    for (let i = -9; i <= 9; i++) {
      const bw = 2.6 + rng() * 2.2;
      const bh = 6.0 + rng() * 14.0;
      const bz = -24.0 - rng() * 12.0;
      const bmat = createToonMaterial(colors[Math.abs(i) % colors.length], bag, {
        surface: {
          pattern: 'tiles',
          baseColor: colors[Math.abs(i) % colors.length],
          accentColor: '#38BDF8',
          scale: 1.4,
        },
      });
      const bldg = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(bw, bh, bw)), bmat);
      bldg.position.set(i * 3.2 + (rng() - 0.5) * 1.1, bh / 2, bz);
      addToonOutline(bldg, bag, { thresholdDeg: 28 });
      g.add(bldg);
    }
  } else if (profile === 'sand_dunes') {
    const duneMat = createToonMaterial('#F59E0B', bag);
    for (let i = -5; i <= 5; i++) {
      const hill = new THREE.Mesh(bag.trackGeometry(new THREE.SphereGeometry(8 + rng() * 4, 16, 10)), duneMat);
      hill.scale.set(1.8, 0.35, 1.0);
      hill.position.set(i * 9.5, -0.8, -26 - rng() * 10);
      g.add(hill);
    }
  } else if (profile === 'forest') {
    const trunkMat = createToonMaterial('#78350F', bag);
    const leafMat = createToonMaterial('#15803D', bag);
    for (let i = -10; i <= 10; i++) {
      const x = i * 2.7 + (rng() - 0.5) * 1.4;
      const z = -18 - rng() * 14;
      const trunk = new THREE.Mesh(bag.trackGeometry(new THREE.CylinderGeometry(0.24, 0.32, 2.6, 7)), trunkMat);
      trunk.position.set(x, 1.3, z);
      const crown = new THREE.Mesh(bag.trackGeometry(new THREE.ConeGeometry(1.6, 4.2, 7)), leafMat);
      crown.position.set(x, 3.8, z);
      addToonOutline(crown, bag, { thresholdDeg: 35 });
      g.add(trunk, crown);
    }
  } else if (profile === 'coastline') {
    const seaMat = createToonMaterial(atmo.skyTop || '#0284C7', bag);
    const sea = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(140, 60)), seaMat);
    sea.rotation.x = -Math.PI / 2;
    sea.position.set(0, -0.05, -45);
    g.add(sea);
  }
  return g;
}

function buildAmbientParticles(
  topoType: TopologySpecV7['type'],
  atmo: AtmosphereSpecV7,
  bag: DisposableBag
): { points: THREE.Points | null; update: (t: number) => void } {
  let kind = atmo.ambientParticles || 'none';
  // Zero-Regression Rule 7.1: NEVER render stars indoors!
  if (
    kind === 'stars' &&
    (topoType === 'enclosed_box' || topoType === 'windowed_interior' || topoType === 'corridor_tunnel')
  ) {
    kind = 'none';
  }
  if (kind === 'none') {
    return { points: null, update: () => {} };
  }

  const count = kind === 'rain' ? 140 : kind === 'bubbles' ? 85 : 65;
  const positions = new Float32Array(count * 3);
  const basePos = new Float32Array(count * 3);
  const rng = seededRand(count * 313 + kind.length * 71);
  for (let i = 0; i < count; i++) {
    const x = (rng() - 0.5) * 20;
    const y = rng() * 10;
    const z = (rng() - 0.5) * 20;
    positions[i * 3] = x;
    positions[i * 3 + 1] = y;
    positions[i * 3 + 2] = z;
    basePos[i * 3] = x;
    basePos[i * 3 + 1] = y;
    basePos[i * 3 + 2] = z;
  }
  const geo = bag.trackGeometry(new THREE.BufferGeometry());
  geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));

  const opacity =
    kind === 'dust'
      ? Math.min(0.24, atmo.particleOpacity ?? 0.18)
      : Math.min(0.45, atmo.particleOpacity ?? 0.28);

  const mat = bag.trackMaterial(
    new THREE.PointsMaterial({
      color: new THREE.Color(atmo.particleColor || (kind === 'bubbles' ? '#BAE6FD' : '#FFFFFF')),
      size: kind === 'bubbles' ? 0.22 : kind === 'rain' ? 0.14 : 0.11,
      transparent: true,
      opacity,
      depthWrite: false,
    })
  );

  const points = new THREE.Points(geo, mat);
  points.name = `__ambient_particles_${kind}`;

  const update = (t: number) => {
    const attr = geo.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < count; i++) {
      const bx = basePos[i * 3];
      const by = basePos[i * 3 + 1];
      const bz = basePos[i * 3 + 2];
      if (kind === 'bubbles' || kind === 'embers') {
        const ny = (by + t * 1.4) % 10;
        attr.setXYZ(i, bx + Math.sin(t * 2.2 + i) * 0.25, ny, bz);
      } else if (kind === 'rain' || kind === 'snow') {
        const speed = kind === 'rain' ? 9.0 : 1.4;
        const ny = ((by - t * speed) % 10 + 10) % 10;
        attr.setXYZ(i, bx + (kind === 'snow' ? Math.sin(t * 1.5 + i) * 0.4 : 0), ny, bz);
      } else {
        attr.setXYZ(i, bx + Math.sin(t * 0.6 + i) * 0.35, by + Math.cos(t * 0.5 + i) * 0.2, bz);
      }
    }
    attr.needsUpdate = true;
  };

  return { points, update };
}

export function buildZoneTopologyV7(
  zone: ZoneV7,
  bag: DisposableBag,
  svgCache?: Map<string, HTMLImageElement>
): BuiltTopologyV7 {
  const group = new THREE.Group();
  group.name = `topology_${zone.id}`;

  const topo = zone.topology || ({ type: 'enclosed_box' } as TopologySpecV7);
  const atmo = zone.atmosphere || ({} as AtmosphereSpecV7);
  const dims = topo.dimensions || [16, 8, 18];
  const W = Math.max(6, dims[0] || 16);
  const H = Math.max(4, dims[1] || 8);
  const D = Math.max(6, dims[2] || 18);

  const updaters: Array<(t: number, beatNorm: number) => void> = [];

  // Dynamic live-lerpable Sky Dome + Starfield!
  const skyHandle = createDynamicSkyDome(atmo, bag);
  group.add(skyHandle.mesh);

  const groundType = String(zone.environment?.groundType || (topo as any).groundType || '');

  const corridorBays = Math.max(3, topo.bayCount || 6);
  const corridorBayLen = Math.max(1.8, topo.bayLength || 3.4);
  const corridorTotalLen = corridorBays * corridorBayLen;
  const floorTextSpan =
    topo.type === 'corridor_tunnel'
      ? corridorTotalLen + 8 + FLOOR_FRONT_APRON * 0.5
      : topo.type === 'enclosed_box' || topo.type === 'windowed_interior'
        ? D + FLOOR_FRONT_APRON * 0.5
        : topo.type === 'open_horizon'
          ? OPEN_GROUND_SPAN
          : D;

  // Floor & Wall materials
  const floorMat = createToonMaterial(topo.floorSurface?.baseColor || '#8B8177', bag, {
    surface: topo.floorSurface || {
      pattern: 'concrete_stripes',
      baseColor: '#8B8177',
      accentColor: '#A89D91',
      scale: 1.5,
    },
    svgCache,
    repeatX: Math.max(2, Math.round(W / 4)),
    repeatY: Math.max(2, Math.round(floorTextSpan / 4)),
  });
  const wallMat = createToonMaterial(topo.wallSurface?.baseColor || '#77716B', bag, {
    surface: topo.wallSurface || {
      pattern: 'metal_panels',
      baseColor: '#77716B',
      accentColor: '#938B82',
      scale: 1.4,
    },
    svgCache,
    repeatX: 2,
    repeatY: 1,
  });

  if (topo.type === 'enclosed_box') {
    // Floor extends forward (+Z) so a back-off staged camera never exposes a bare bottom edge.
    const floorGeo = bag.trackGeometry(new THREE.PlaneGeometry(W, D + FLOOR_FRONT_APRON));
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.z = FLOOR_FRONT_APRON / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const openings = topo.openings || [];
    const backOps = openings.filter((o) => o.wall === 'back');
    const leftOps = openings.filter((o) => o.wall === 'left');
    const rightOps = openings.filter((o) => o.wall === 'right');

    // Back wall with punched windows
    const backWall = buildPunchedWall(W, H, backOps, wallMat, bag);
    backWall.position.set(0, 0, -D / 2);
    group.add(backWall);

    // Left wall
    const leftWall = buildPunchedWall(D, H, leftOps, wallMat, bag);
    leftWall.rotation.y = Math.PI / 2;
    leftWall.position.set(-W / 2, 0, 0);
    group.add(leftWall);

    // Right wall
    const rightWall = buildPunchedWall(D, H, rightOps, wallMat, bag);
    rightWall.rotation.y = -Math.PI / 2;
    rightWall.position.set(W / 2, 0, 0);
    group.add(rightWall);

    // Ceiling & overhead structure
    const ceilMat = createToonMaterial(topo.ceilingSurface?.baseColor || '#162B4D', bag, {
      surface: topo.ceilingSurface,
      svgCache,
    });
    if (topo.ceilingStyle !== 'open_rafters') {
      const ceil = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(W, D)), ceilMat);
      ceil.rotation.x = Math.PI / 2;
      ceil.position.y = H;
      group.add(ceil);
    }

    if (topo.ceilingStyle === 'truss_beams') {
      const beamMat = createToonMaterial('#1E3A5F', bag);
      const beamCount = 4;
      for (let i = 0; i < beamCount; i++) {
        const bz = -D / 2 + ((i + 0.7) / beamCount) * D;
        const mainBeam = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(W, 0.36, 0.34)), beamMat);
        mainBeam.position.set(0, H - 0.35, bz);
        addToonOutline(mainBeam, bag);
        group.add(mainBeam);

        const lowerChord = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(W, 0.2, 0.22)), beamMat);
        lowerChord.position.set(0, H - 1.1, bz);
        addToonOutline(lowerChord, bag);
        group.add(lowerChord);

        // Hanging industrial cel-shaded light fixture
        const lamp = new THREE.Mesh(
          bag.trackGeometry(new THREE.ConeGeometry(0.42, 0.36, 8)),
          createToonMaterial('#FACC15', bag)
        );
        lamp.position.set(0, H - 1.4, bz);
        addToonOutline(lamp, bag);
        group.add(lamp);
      }
    } else if (topo.ceilingStyle === 'open_rafters') {
      // Open roof rafters only: no ceiling slab, no lower truss chord, and no forced hanging lamps.
      const rafterMat = createToonMaterial(
        topo.ceilingSurface?.accentColor || topo.wallSurface?.accentColor || '#475569',
        bag
      );
      const rafterCount = Math.max(4, Math.min(10, Math.round(D / 3.2)));
      for (let i = 0; i < rafterCount; i++) {
        const bz = -D / 2 + ((i + 0.5) / rafterCount) * D;
        const rafter = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(W, 0.24, 0.22)), rafterMat);
        rafter.position.set(0, H - 0.18, bz);
        addToonOutline(rafter, bag);
        group.add(rafter);
      }
      const ridge = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(0.26, 0.26, D)), rafterMat);
      ridge.position.set(0, H - 0.08, 0);
      addToonOutline(ridge, bag);
      group.add(ridge);
    } else if (topo.ceilingStyle === 'arched' || topo.ceilingStyle === 'domed') {
      const archGeo = bag.trackGeometry(
        new THREE.CylinderGeometry(W / 2, W / 2, D, 18, 1, true, 0, Math.PI)
      );
      const archMesh = new THREE.Mesh(archGeo, ceilMat);
      archMesh.rotation.z = Math.PI / 2;
      archMesh.rotation.y = Math.PI / 2;
      archMesh.position.y = H * 0.65;
      group.add(archMesh);
    }
  } else if (topo.type === 'open_horizon') {
    const segs = topo.groundStyle === 'rolling_hills' ? 40 : 8;
    const gGeo = bag.trackGeometry(
      new THREE.PlaneGeometry(OPEN_GROUND_SPAN, OPEN_GROUND_SPAN, segs, segs)
    );
    if (topo.groundStyle === 'rolling_hills') {
      const pos = gGeo.attributes.position;
      const amp = Math.max(0.6, topo.heightNoise || 1.2);
      for (let i = 0; i < pos.count; i++) {
        const px = pos.getX(i);
        const py = pos.getY(i);
        // Keep central staging zone flat so characters stand cleanly on y=0
        const distFromCenter = Math.hypot(px, py);
        const fade = Math.min(1.0, Math.max(0.0, (distFromCenter - 8.0) / 16.0));
        const h = (Math.sin(px * 0.14) * Math.cos(py * 0.14) + 0.5 * Math.sin(px * 0.08 + py * 0.1)) * amp * fade;
        pos.setZ(i, h);
      }
      gGeo.computeVertexNormals();
    }
    const ground = new THREE.Mesh(gGeo, floorMat);
    ground.rotation.x = -Math.PI / 2;
    ground.receiveShadow = true;
    group.add(ground);

    if (topo.groundStyle === 'road_marked') {
      const roadLength = OPEN_GROUND_SPAN;
      const roadMat = createToonMaterial('#334155', bag, {
        surface: { pattern: 'road_asphalt', baseColor: '#334155', accentColor: '#FACC15', scale: 1.0 },
        repeatX: 1,
        repeatY: Math.max(16, Math.round((16 * roadLength) / 120)),
      });
      const road = new THREE.Mesh(
        bag.trackGeometry(new THREE.PlaneGeometry(8.5, roadLength)),
        roadMat
      );
      road.rotation.x = -Math.PI / 2;
      road.position.y = 0.02;
      road.receiveShadow = true;
      group.add(road);
    }

    if (topo.groundStyle === 'water_ripples' && floorMat.map) {
      const wmap = floorMat.map;
      updaters.push((t) => {
        wmap.offset.y = (t * 0.18) % 1.0;
      });
    }

    if (groundType === 'beach_sand_ocean' || groundType === 'water_lake' || topo.horizonProfile === 'coastline') {
      // Real beach sand / emerald lake water with animated ripples!
      const isLake = groundType === 'water_lake';
      const oceanCanvas = document.createElement('canvas');
      oceanCanvas.width = 512;
      oceanCanvas.height = 512;
      const octx = oceanCanvas.getContext('2d')!;
      const ograd = octx.createLinearGradient(0, 0, 0, 512);
      ograd.addColorStop(0, isLake ? '#0F766E' : '#0369A1');
      ograd.addColorStop(0.55, isLake ? '#0E7490' : '#0284C7');
      ograd.addColorStop(0.88, isLake ? '#14B8A6' : '#38BDF8');
      ograd.addColorStop(1, isLake ? '#99F6E4' : '#E0F2FE');
      octx.fillStyle = ograd;
      octx.fillRect(0, 0, 512, 512);
      // Sparkling white cartoon seafoam wave bands
      octx.strokeStyle = isLake ? 'rgba(204, 251, 241, 0.72)' : 'rgba(248, 250, 252, 0.85)';
      octx.lineWidth = 7;
      for (let row = 0; row < 10; row++) {
        const wy = 44 + row * 48;
        octx.beginPath();
        for (let wx = 0; wx <= 512; wx += 32) {
          const yOff = Math.sin((wx / 512) * Math.PI * 6 + row * 1.4) * 7;
          if (wx === 0) octx.moveTo(wx, wy + yOff);
          else octx.lineTo(wx, wy + yOff);
        }
        octx.stroke();
      }
      const oceanTex = bag.trackTexture(new THREE.CanvasTexture(oceanCanvas));
      oceanTex.wrapS = THREE.RepeatWrapping;
      oceanTex.wrapT = THREE.RepeatWrapping;
      oceanTex.repeat.set(6, 2);
      oceanTex.colorSpace = THREE.SRGBColorSpace;
      const oceanMat = bag.trackMaterial(
        new THREE.MeshToonMaterial({
          map: oceanTex,
          gradientMap: getThreeBandToonGradient(),
          emissive: new THREE.Color(isLake ? '#0F766E' : '#0369A1'),
          emissiveIntensity: 0.05,
          polygonOffset: true,
          polygonOffsetFactor: 1.1,
          polygonOffsetUnits: 1.1,
        })
      );
      const oceanPlane = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(160, 88)), oceanMat);
      oceanPlane.rotation.x = -Math.PI / 2;
      oceanPlane.position.set(0, 0.03, isLake ? -34 : -50);
      oceanPlane.receiveShadow = true;
      group.add(oceanPlane);

      // Shoreline foam strip right where water kisses shore (`z = -6.2`)
      const foamMat = bag.trackMaterial(new THREE.MeshBasicMaterial({ color: isLake ? 0x99f6e4 : 0xf8fafc, transparent: true, opacity: isLake ? 0.55 : 0.9 }));
      const foam = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(160, 1.35)), foamMat);
      foam.rotation.x = -Math.PI / 2;
      foam.position.set(0, 0.045, -6.2);
      group.add(foam);

      updaters.push((t) => {
        oceanTex.offset.y = -(t * 0.14) % 1.0;
        foam.position.z = -6.2 + Math.sin(t * 2.4) * 0.45;
      });
      if (isLake) {
        group.add(buildHorizonSilhouette(topo.horizonProfile || 'mountains', atmo, bag));
      }
    } else if (groundType === 'cracked_earth') {
      // Dramatic jagged tectonic chasm cracks across the ground!
      const crackMat = bag.trackMaterial(new THREE.MeshBasicMaterial({ color: 0x0f172a }));
      for (let ci = -3; ci <= 3; ci++) {
        const crack = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(0.32 + Math.abs(ci % 2) * 0.16, 22)), crackMat);
        crack.rotation.x = -Math.PI / 2;
        crack.rotation.z = ci * 0.28 + 0.12;
        crack.position.set(ci * 2.1, 0.035, -3.5);
        group.add(crack);
      }
      group.add(buildHorizonSilhouette(topo.horizonProfile || 'mountains', atmo, bag));
    } else {
      group.add(buildHorizonSilhouette(topo.horizonProfile || 'mountains', atmo, bag));
    }
  } else if (topo.type === 'corridor_tunnel') {
    const bays = corridorBays;
    const bayLen = corridorBayLen;
    const totalLen = corridorTotalLen;
    // Extend the corridor floor forward (+Z) while keeping the authored deep end fixed.
    const floorLength = totalLen + 8 + FLOOR_FRONT_APRON;
    const floor = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(W, floorLength)), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.z = -totalLen * 0.35 + FLOOR_FRONT_APRON / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const ribMat = createToonMaterial(topo.wallSurface?.accentColor || '#334155', bag);
    const lampMat = bag.trackMaterial(new THREE.MeshBasicMaterial({ color: 0xfef08a }));

    for (let i = 0; i < bays; i++) {
      const z = 4.0 - i * bayLen;
      // Left & Right bay wall panels
      const lw = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(0.35, H, bayLen - 0.12)), wallMat);
      lw.position.set(-W / 2, H / 2, z);
      lw.receiveShadow = true;
      addToonOutline(lw, bag);

      const rw = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(0.35, H, bayLen - 0.12)), wallMat);
      rw.position.set(W / 2, H / 2, z);
      rw.receiveShadow = true;
      addToonOutline(rw, bag);

      // Overhead structural arch/rib
      const topRib = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(W + 0.4, 0.36, 0.42)), ribMat);
      topRib.position.set(0, H, z);
      addToonOutline(topRib, bag);

      // Hanging street/corridor lantern
      const lamp = new THREE.Mesh(bag.trackGeometry(new THREE.SphereGeometry(0.24, 10, 8)), lampMat);
      lamp.position.set(0, H - 0.45, z);
      group.add(lw, rw, topRib, lamp);
    }
  } else if (topo.type === 'aerial_void') {
    // 3D floating clouds / islands / bubbles / planets drifting continuously!
    const floatSpecs = topo.floatingElements?.length
      ? topo.floatingElements
      : [{ kind: 'cloud' as const, count: 12, color: '#FFFFFF', accentColor: '#E0F2FE', spread: [22, 10, 22] as [number, number, number], speed: 1.0, seed: 42 }];

    const animItems: Array<{ mesh: THREE.Object3D; basePos: THREE.Vector3; speed: number; kind: string; idx: number }> = [];

    for (const fs of floatSpecs) {
      const count = Math.min(48, Math.max(1, fs.count ?? 10));
      const spread = fs.spread || [22, 10, 22];
      const rng = seededRand(fs.seed ?? 42);
      const matMain = createToonMaterial(fs.color || '#FFFFFF', bag, {
        transparent: fs.kind === 'bubble',
        opacity: fs.kind === 'bubble' ? 0.52 : 1.0,
      });
      const matAcc = createToonMaterial(fs.accentColor || '#38BDF8', bag);

      for (let i = 0; i < count; i++) {
        const item = new THREE.Group();
        const px = (rng() - 0.5) * spread[0];
        const py = (rng() - 0.35) * spread[1];
        const pz = -2.0 - rng() * spread[2];

        if (fs.kind === 'cloud') {
          for (let p = 0; p < 3; p++) {
            const puff = new THREE.Mesh(
              bag.trackGeometry(new THREE.SphereGeometry(0.9 + rng() * 0.7, 12, 10)),
              matMain
            );
            puff.position.set((p - 1) * 0.95, (p === 1 ? 0.35 : 0), 0);
            puff.scale.set(1.2, 0.72, 0.9);
            item.add(puff);
          }
        } else if (fs.kind === 'island') {
          const rock = new THREE.Mesh(bag.trackGeometry(new THREE.ConeGeometry(1.8, 2.4, 7)), matAcc);
          rock.rotation.x = Math.PI;
          rock.position.y = -1.2;
          const top = new THREE.Mesh(bag.trackGeometry(new THREE.CylinderGeometry(1.9, 1.8, 0.55, 8)), matMain);
          addToonOutline(top, bag);
          item.add(rock, top);
        } else if (fs.kind === 'bubble' || fs.kind === 'planet' || fs.kind === 'cell') {
          const r = fs.kind === 'bubble' ? 0.25 + rng() * 0.38 : 0.9 + rng() * 0.8;
          const orb = new THREE.Mesh(bag.trackGeometry(new THREE.SphereGeometry(r, 14, 12)), matMain);
          if (fs.kind !== 'bubble') addToonOutline(orb, bag, { useHull: true, hullScale: 1.05 });
          item.add(orb);
        } else {
          const box = new THREE.Mesh(bag.trackGeometry(new THREE.OctahedronGeometry(0.45 + rng() * 0.3)), matMain);
          addToonOutline(box, bag);
          item.add(box);
        }

        item.position.set(px, py, pz);
        group.add(item);
        animItems.push({
          mesh: item,
          basePos: new THREE.Vector3(px, py, pz),
          speed: fs.speed ?? 0.8,
          kind: fs.kind,
          idx: i,
        });
      }
    }

    updaters.push((t) => {
      for (const a of animItems) {
        if (a.kind === 'bubble') {
          a.mesh.position.y = ((a.basePos.y + t * a.speed * 1.4 + 6) % 14) - 6;
          a.mesh.position.x = a.basePos.x + Math.sin(t * 2.0 + a.idx) * 0.3;
        } else {
          const span = 28;
          a.mesh.position.x = ((a.basePos.x - t * a.speed * 1.2 + span / 2) % span + span) % span - span / 2;
          a.mesh.position.y = a.basePos.y + Math.sin(t * 0.8 + a.idx) * 0.22;
        }
      }
    });
  } else if (topo.type === 'windowed_interior') {
    // Generic interior: data-authored openings are respected. Without them, use a
    // broad flat architectural window (never an aircraft porthole or cabin props).
    const floor = new THREE.Mesh(
      bag.trackGeometry(new THREE.PlaneGeometry(W, D + FLOOR_FRONT_APRON)),
      floorMat
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.z = FLOOR_FRONT_APRON / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const ops = topo.openings?.length
      ? topo.openings
      : [{
          wall: 'back' as const,
          shape: 'rect' as const,
          position: [0, H * 0.56] as [number, number],
          size: [W * 0.58, H * 0.48] as [number, number],
          frameColor: topo.wallSurface?.accentColor || '#64748B',
          mullions: 2,
        }];

    const backWall = buildPunchedWall(W, H, ops.filter((opening) => opening.wall === 'back'), wallMat, bag);
    // Keep architecture behind set objects/characters so it cannot swallow the 9:16 foreground.
    backWall.position.set(0, 0, -D / 2);
    group.add(backWall);
  }

  // Ambient 3D Particles
  const particles = buildAmbientParticles(topo.type, atmo, bag);
  if (particles.points) {
    group.add(particles.points);
    updaters.push((t) => particles.update(t));
  }

  // Look-Dev 2.5D lighting rig: palette-split Key + Hemisphere/Fill + camera-relative Rim
  const sunDir = atmo.sunDirection || [8, 14, 10];
  const baseSunColor = new THREE.Color(atmo.sunColor || '#FFFBEB');
  const baseHemiSkyColor = new THREE.Color(atmo.hemiSkyColor || '#E0F2FE');
  const baseHemiGroundColor = new THREE.Color(atmo.hemiGroundColor || '#475569');
  const sun = new THREE.DirectionalLight(baseSunColor.clone(), atmo.sunIntensity ?? 1.6);
  sun.name = '__lookdev_key_light';
  sun.position.set(sunDir[0], sunDir[1], sunDir[2]);
  sun.castShadow = true;
  const previewShadowPx = LOOK_DEV_STYLE.shadowMapPx.preview;
  sun.shadow.mapSize.width = previewShadowPx;
  sun.shadow.mapSize.height = previewShadowPx;
  sun.shadow.camera.near = 1;
  sun.shadow.camera.far = 45;
  sun.shadow.camera.left = -14;
  sun.shadow.camera.right = 14;
  sun.shadow.camera.top = 14;
  sun.shadow.camera.bottom = -14;
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.025;
  group.add(sun);

  const hemi = new THREE.HemisphereLight(
    baseHemiSkyColor.clone(),
    baseHemiGroundColor.clone(),
    0.88
  );
  hemi.name = '__lookdev_hemi_light';
  group.add(hemi);

  // Shadow-palette fill light keeps dark sides colored (never crushed black).
  const fill = new THREE.DirectionalLight(
    new THREE.Color(LOOK_DEV_PALETTES.day_dramatic.shadowHex),
    0.34
  );
  fill.name = '__lookdev_fill_light';
  fill.position.set(-sunDir[0] * 0.75, Math.max(3.5, sunDir[1] * 0.35), -sunDir[2] * 0.25 + 4);
  group.add(fill);

  // Camera-relative rim light separates 2D ink characters from the 3D background.
  const rim = new THREE.DirectionalLight(0xfff7ed, 0.42);
  rim.name = '__lookdev_rim_light';
  rim.position.set(-sunDir[0] * 0.7, 6, -sunDir[2] * 0.7);
  group.add(rim);

  const baseEnv: Required<EnvironmentSpecV7> = {
    skyTop: zone.environment?.skyTop || atmo.skyTop || '#0284C7',
    skyBottom: zone.environment?.skyBottom || atmo.skyBottom || '#E0F2FE',
    horizonColor: zone.environment?.horizonColor || atmo.skyHorizon || '#7DD3FC',
    starfieldOpacity: zone.environment?.starfieldOpacity ?? (atmo.ambientParticles === 'stars' ? 1.0 : 0.0),
    groundType: groundType || 'wood_interior',
    groundColor: zone.environment?.groundColor || topo.floorSurface?.baseColor || '#CBD5E1',
    ambientLight: zone.environment?.ambientLight ?? 0.88,
    sunIntensity: zone.environment?.sunIntensity ?? (atmo.sunIntensity ?? 1.6),
    fogDensity: zone.environment?.fogDensity ?? (atmo.fogDensity ?? 0.005),
  };

  const cA = new THREE.Color();
  const cB = new THREE.Color();
  const lerpHex = (hexA: string, hexB: string, t: number): string => {
    try {
      cA.set(hexA);
      cB.set(hexB);
      cA.lerp(cB, t);
      return `#${cA.getHexString()}`;
    } catch {
      return hexB;
    }
  };

  const applyEnvironment = (
    targetEnv: EnvironmentSpecV7 | null | undefined,
    prevEnv: EnvironmentSpecV7 | null | undefined,
    lerpT: number,
    timeSec: number
  ) => {
    const t = Math.max(0, Math.min(1, lerpT));
    const fromTop = prevEnv?.skyTop || baseEnv.skyTop;
    const fromHor = prevEnv?.horizonColor || baseEnv.horizonColor;
    const fromBot = prevEnv?.skyBottom || baseEnv.skyBottom;
    const fromStar = prevEnv?.starfieldOpacity ?? baseEnv.starfieldOpacity;
    const fromSun = prevEnv?.sunIntensity ?? baseEnv.sunIntensity;
    const fromAmb = prevEnv?.ambientLight ?? baseEnv.ambientLight;
    const fromFog = prevEnv?.fogDensity ?? baseEnv.fogDensity;

    const toTop = targetEnv?.skyTop || baseEnv.skyTop;
    const toHor = targetEnv?.horizonColor || baseEnv.horizonColor;
    const toBot = targetEnv?.skyBottom || baseEnv.skyBottom;
    const toStar = targetEnv?.starfieldOpacity ?? baseEnv.starfieldOpacity;
    const toSun = targetEnv?.sunIntensity ?? baseEnv.sunIntensity;
    const toAmb = targetEnv?.ambientLight ?? baseEnv.ambientLight;
    const toFog = targetEnv?.fogDensity ?? baseEnv.fogDensity;

    const curTop = lerpHex(fromTop, toTop, t);
    const curHor = lerpHex(fromHor, toHor, t);
    const curBot = lerpHex(fromBot, toBot, t);
    const curStar = fromStar + (toStar - fromStar) * t;
    const curSun = fromSun + (toSun - fromSun) * t;
    const curAmb = fromAmb + (toAmb - fromAmb) * t;
    const curFog = fromFog + (toFog - fromFog) * t;

    skyHandle.redraw(curTop, curHor, curBot, curStar, timeSec);
    // Keep faces luminous: slightly lower key, lifted hemi/fill/rim so shadows stay painted.
    sun.intensity = curSun * 0.88;
    hemi.intensity = Math.max(0.42, curAmb * 0.84);
    fill.intensity = 0.30 + curAmb * 0.14;
    rim.intensity = 0.34 + curAmb * 0.20;

    return {
      fogColor: curHor,
      fogDensity: curFog,
      bgColor: curHor,
      starfieldOpacity: curStar,
    };
  };

  const paletteKeyColor = new THREE.Color();
  const paletteShadowColor = new THREE.Color();
  const rimWhite = new THREE.Color('#FFFFFF');
  const tempDir = new THREE.Vector3();

  const applyLookDevLighting = (options: {
    mood: LookDevMoodV7;
    cameraPosition: THREE.Vector3;
  }) => {
    const mood = options.mood || 'day_dramatic';
    const palette = LOOK_DEV_PALETTES[mood] || LOOK_DEV_PALETTES.day_dramatic;
    paletteKeyColor.set(palette.keyHex);
    paletteShadowColor.set(palette.shadowHex);

    // Palette split: warm/cool key + tinted shadow fill (day_dramatic / night_noir).
    sun.color.copy(baseSunColor).lerp(paletteKeyColor, 0.58);
    hemi.color.copy(baseHemiSkyColor).lerp(paletteKeyColor, 0.16);
    hemi.groundColor.copy(baseHemiGroundColor).lerp(paletteShadowColor, 0.5);
    fill.color.copy(paletteShadowColor);
    rim.color.copy(paletteKeyColor).lerp(rimWhite, 0.28);

    const cam = options.cameraPosition || tempDir.set(0, 3, 8);
    const cx = Number.isFinite(cam.x) ? cam.x : 0;
    const cy = Number.isFinite(cam.y) ? cam.y : 3;
    const cz = Number.isFinite(cam.z) ? cam.z : 8;

    // Fill comes from camera-left / opposite key, low angle, no shadow.
    tempDir.set(
      -cx * 0.55 - sunDir[0] * 0.45,
      Math.max(3.2, cy * 0.45),
      -cz * 0.35 - sunDir[2] * 0.25
    );
    if (tempDir.lengthSq() < 1e-4) tempDir.set(-6, 6, 4);
    fill.position.copy(tempDir.normalize().multiplyScalar(14));

    // Rim stays behind the subject opposite the camera for a crisp edge highlight.
    tempDir.set(-cx, Math.max(4.5, cy * 0.55 + 2.4), -cz);
    if (tempDir.lengthSq() < 1e-4) tempDir.set(-4, 6, -8);
    rim.position.copy(tempDir.normalize().multiplyScalar(16));
  };

  const backdropObjectVisibility = new Map<THREE.Object3D, boolean>();
  const setBackdropMode = (enabled: boolean) => {
    group.traverse((object) => {
      if (object.userData.v7BackdropShadowCatcher) {
        object.visible = enabled;
        return;
      }
      const renderable = object as THREE.Mesh & THREE.Points;
      if (!renderable.isMesh && !renderable.isPoints) return;
      if (!backdropObjectVisibility.has(object)) {
        backdropObjectVisibility.set(object, object.visible);
      }
      object.visible = enabled ? false : backdropObjectVisibility.get(object)!;
    });
  };

  return {
    group,
    update: (localTimeSec: number, beatNorm: number) => {
      for (const fn of updaters) fn(localTimeSec, beatNorm);
    },
    applyEnvironment,
    applyLookDevLighting,
    setBackdropMode,
  };
}
