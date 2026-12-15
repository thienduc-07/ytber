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
import type { AtmosphereSpecV7, OpeningSpecV7, TopologySpecV7, ZoneV7 } from './typesV7';
import {
  addToonOutline,
  createBrandBadgeMesh,
  createToonMaterial,
  DisposableBag,
  seededRand,
} from './toonMaterials';

export interface BuiltTopologyV7 {
  group: THREE.Group;
  update: (localTimeSec: number, beatNorm: number) => void;
}

function createSkyDome(atmo: AtmosphereSpecV7, bag: DisposableBag): THREE.Mesh {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 512;
  const ctx = canvas.getContext('2d')!;
  const grad = ctx.createLinearGradient(0, 0, 0, 512);
  grad.addColorStop(0.0, atmo.skyTop || '#0284C7');
  grad.addColorStop(0.55, atmo.skyHorizon || '#7DD3FC');
  grad.addColorStop(1.0, atmo.skyBottom || '#E0F2FE');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, 64, 512);

  const tex = bag.trackTexture(new THREE.CanvasTexture(canvas));
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;

  const geo = bag.trackGeometry(new THREE.SphereGeometry(90, 24, 16));
  const mat = bag.trackMaterial(
    new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, depthWrite: false, fog: false })
  );
  const sky = new THREE.Mesh(geo, mat);
  sky.name = '__sky_dome';
  return sky;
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
  channelBrand: string,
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

  // Always add sky dome (visible through windows, outdoors, or aerial void)
  group.add(createSkyDome(atmo, bag));

  // Floor & Wall materials
  const floorMat = createToonMaterial(topo.floorSurface?.baseColor || '#5B7B8C', bag, {
    surface: topo.floorSurface || {
      pattern: 'concrete_stripes',
      baseColor: '#5B7B8C',
      accentColor: '#FACC15',
      scale: 1.5,
    },
    svgCache,
    repeatX: Math.max(2, Math.round(W / 4)),
    repeatY: Math.max(2, Math.round(D / 4)),
  });
  const wallMat = createToonMaterial(topo.wallSurface?.baseColor || '#234876', bag, {
    surface: topo.wallSurface || {
      pattern: 'metal_panels',
      baseColor: '#234876',
      accentColor: '#1E3A5F',
      scale: 1.4,
    },
    svgCache,
    repeatX: 2,
    repeatY: 1,
  });

  if (topo.type === 'enclosed_box') {
    // Floor
    const floorGeo = bag.trackGeometry(new THREE.PlaneGeometry(W, D));
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.rotation.x = -Math.PI / 2;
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

    // Ceiling & Steel Truss Beams (matches hangar look in `video_1.mp4`)
    const ceilMat = createToonMaterial(topo.ceilingSurface?.baseColor || '#162B4D', bag, {
      surface: topo.ceilingSurface,
      svgCache,
    });
    const ceil = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(W, D)), ceilMat);
    ceil.rotation.x = Math.PI / 2;
    ceil.position.y = H;
    group.add(ceil);

    if (topo.ceilingStyle === 'truss_beams' || topo.ceilingStyle === 'open_rafters') {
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

      // Diegetic channel branding sign mounted cleanly on the rear truss!
      const sign = createBrandBadgeMesh(channelBrand.toUpperCase(), bag, 2.8, 0.65, '#0F172A', '#FACC15');
      sign.position.set(0, H - 1.45, -D / 2 + 0.45);
      group.add(sign);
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
    const segs = topo.groundStyle === 'rolling_hills' ? 32 : 8;
    const gGeo = bag.trackGeometry(new THREE.PlaneGeometry(140, 140, segs, segs));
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
      const roadMat = createToonMaterial('#334155', bag, {
        surface: { pattern: 'road_asphalt', baseColor: '#334155', accentColor: '#FACC15', scale: 1.0 },
        repeatX: 1,
        repeatY: 16,
      });
      const road = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(8.5, 120)), roadMat);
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

    group.add(buildHorizonSilhouette(topo.horizonProfile || 'mountains', atmo, bag));
  } else if (topo.type === 'corridor_tunnel') {
    const bays = Math.max(3, topo.bayCount || 6);
    const bayLen = Math.max(1.8, topo.bayLength || 3.4);
    const totalLen = bays * bayLen;
    const floor = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(W, totalLen + 8)), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.z = -totalLen * 0.35;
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
    // Cabin floor + punched window wall + overhead bin + continuously scrolling exterior sky & clouds!
    const floor = new THREE.Mesh(bag.trackGeometry(new THREE.PlaneGeometry(W, D)), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.receiveShadow = true;
    group.add(floor);

    const ops = topo.openings?.length
      ? topo.openings
      : [{ wall: 'back' as const, shape: 'oval' as const, position: [0, 2.35] as [number, number], size: [1.9, 2.4] as [number, number], frameColor: '#CBD5E1', mullions: 0 }];

    const cabinWall = buildPunchedWall(W, H, ops, wallMat, bag);
    cabinWall.position.set(0, 0, -1.5);
    group.add(cabinWall);

    // Overhead cabin compartment
    const binMat = createToonMaterial('#F1F5F9', bag);
    const bin = new THREE.Mesh(bag.trackGeometry(new THREE.BoxGeometry(W, 0.85, 1.4)), binMat);
    bin.position.set(0, H - 0.55, -0.8);
    addToonOutline(bin, bag);
    group.add(bin);

    // Exterior 3D scrolling sky clouds & wing-tip glimpsed right outside the oval cutout!
    const extGroup = new THREE.Group();
    extGroup.position.set(0, 0, -4.5);
    const cloudMat = createToonMaterial('#FFFFFF', bag);
    const extClouds: THREE.Object3D[] = [];
    for (let i = 0; i < 8; i++) {
      const c = new THREE.Mesh(bag.trackGeometry(new THREE.SphereGeometry(0.95, 12, 10)), cloudMat);
      c.scale.set(1.8, 0.7, 0.8);
      c.position.set(-10 + i * 3.2, 2.4 + Math.sin(i * 1.7) * 0.7, -2.5 - (i % 3));
      extGroup.add(c);
      extClouds.push(c);
    }
    // Exterior flexing silhouette beam visible through window
    const extWing = new THREE.Mesh(
      bag.trackGeometry(new THREE.BoxGeometry(6.5, 0.22, 1.4)),
      createToonMaterial('#E2E8F0', bag)
    );
    extWing.position.set(0.8, 1.65, -2.4);
    addToonOutline(extWing, bag);
    extGroup.add(extWing);
    group.add(extGroup);

    const scrollSpeed = topo.exteriorScrollSpeed ?? 3.5;
    updaters.push((t) => {
      for (let i = 0; i < extClouds.length; i++) {
        const c = extClouds[i];
        c.position.x = ((-10 + i * 3.2 - t * scrollSpeed) % 24 + 24) % 24 - 12;
      }
      extWing.rotation.z = Math.sin(t * 5.2) * 0.08 + 0.06;
    });
  }

  // Ambient 3D Particles
  const particles = buildAmbientParticles(topo.type, atmo, bag);
  if (particles.points) {
    group.add(particles.points);
    updaters.push((t) => particles.update(t));
  }

  // Dedicated zone lighting rig (Directional + Hemisphere + Fill)
  const sunDir = atmo.sunDirection || [8, 14, 10];
  const sun = new THREE.DirectionalLight(new THREE.Color(atmo.sunColor || '#FFFBEB'), atmo.sunIntensity ?? 1.6);
  sun.position.set(sunDir[0], sunDir[1], sunDir[2]);
  sun.castShadow = true;
  sun.shadow.mapSize.width = 2048;
  sun.shadow.mapSize.height = 2048;
  sun.shadow.camera.near = 1;
  sun.shadow.camera.far = 45;
  sun.shadow.camera.left = -14;
  sun.shadow.camera.right = 14;
  sun.shadow.camera.top = 14;
  sun.shadow.camera.bottom = -14;
  sun.shadow.bias = -0.0005;
  group.add(sun);

  const hemi = new THREE.HemisphereLight(
    new THREE.Color(atmo.hemiSkyColor || '#E0F2FE'),
    new THREE.Color(atmo.hemiGroundColor || '#475569'),
    0.88
  );
  group.add(hemi);

  const rim = new THREE.DirectionalLight(0xfff7ed, 0.35);
  rim.position.set(-sunDir[0] * 0.7, 6, -sunDir[2] * 0.7);
  group.add(rim);

  return {
    group,
    update: (localTimeSec: number, beatNorm: number) => {
      for (const fn of updaters) fn(localTimeSec, beatNorm);
    },
  };
}
