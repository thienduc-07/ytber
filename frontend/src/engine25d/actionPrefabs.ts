import * as THREE from 'three';
import { PainterlyTextureLibrary } from './painterlyTextures';
import { addInkContourEdges } from './architecturalSets';
import type { ActionPrefabKind, PhysicalEventType } from './types25d';

/**
 * Modular Painterly 3D Action Prefabs (`actionPrefabs.ts`)
 *
 * Reusable, richly painted low-poly 3D action actors that match our @RicksClips3000
 * aesthetic (Canvas painterly textures, warm/cool motivated shading, zero untextured
 * plastic look, strict `.dispose()` cleanup, and 100% deterministic animation hooks).
 *
 * Supported Prefabs:
 *  - `steam_train` (locomotive + tender + carriage, rotating wheels, headlamp halo, multi-car derailment)
 *  - `buckling_rail_track` (segmented steel rails + timber sleepers; thermal gap closing + snake kink)
 *  - `wooden_door_frame` (hinged paneled door + warm/eerie interior light reveal)
 *  - `sailing_ship` (wooden hull + billowing sail + mast)
 *  - `retro_car` (vintage sedan + rotating wheels + headlights)
 *  - `rocket_craft` (riveted rocket + fins + exhaust flame cone)
 *  - `animated_clock_dial` (macro Roman-numeral clock with spinning hands + pendulum)
 *  - `custom_svg_actor` (sanitized inline SVG cutout animated with full 3D motion/events)
 */

export interface ActionPrefabHandle {
  kind: ActionPrefabKind;
  group: THREE.Group;
  /** Local-space anchor for attached particles (e.g. chimney top, rail joint, rocket nozzle). */
  emitterAnchor: THREE.Object3D;
  /** True when the actor is a flat 2D cutout that should optionally face the camera on Y. */
  isBillboardCutout?: boolean;
  /** Rotate wheels / propellers deterministically from traveled distance (meters). */
  setWheelRoll: (distanceMeters: number) => void;
  /** Apply deterministic physical event progress `p` in [0..1] and scene time `t` (seconds). */
  setEventProgress: (eventType: PhysicalEventType, p: number, t: number) => void;
  dispose: () => void;
}

function createRadialGlowTexture(
  innerRgba: string,
  midRgba: string,
  outerRgba: string
): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d')!;
  const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 62);
  g.addColorStop(0.0, innerRgba);
  g.addColorStop(0.38, midRgba);
  g.addColorStop(1.0, outerRgba);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function createClockFaceTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  // Aged parchment dial
  const grad = ctx.createRadialGradient(256, 256, 30, 256, 256, 245);
  grad.addColorStop(0, '#FFF8E6');
  grad.addColorStop(0.8, '#EAD7B0');
  grad.addColorStop(1, '#B89668');
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(256, 256, 246, 0, Math.PI * 2);
  ctx.fill();

  // Outer ink rim & inner filigree ring
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 14;
  ctx.stroke();
  ctx.strokeStyle = '#6E4C2C';
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.arc(256, 256, 212, 0, Math.PI * 2);
  ctx.stroke();

  // 60 minute ticks
  for (let i = 0; i < 60; i++) {
    const ang = (i / 60) * Math.PI * 2 - Math.PI / 2;
    const major = i % 5 === 0;
    const r0 = major ? 194 : 202;
    const r1 = 212;
    ctx.strokeStyle = major ? '#1A1614' : '#524034';
    ctx.lineWidth = major ? 6 : 2.5;
    ctx.beginPath();
    ctx.moveTo(256 + Math.cos(ang) * r0, 256 + Math.sin(ang) * r0);
    ctx.lineTo(256 + Math.cos(ang) * r1, 256 + Math.sin(ang) * r1);
    ctx.stroke();
  }

  // Roman numerals
  const numerals = ['XII', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI'];
  ctx.fillStyle = '#1A1614';
  ctx.font = 'bold 34px Georgia, serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  numerals.forEach((txt, idx) => {
    const ang = (idx / 12) * Math.PI * 2 - Math.PI / 2;
    const r = 160;
    ctx.fillText(txt, 256 + Math.cos(ang) * r, 256 + Math.sin(ang) * r);
  });

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function buildSteamTrain(
  texLib: PainterlyTextureLibrary,
  tintHex?: string | null
): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_SteamTrain';

  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const textures: THREE.Texture[] = [];
  const wheels: THREE.Object3D[] = [];

  const steelTex = texLib.createSteelMetalTexturePair(2, 1, 901);
  const woodTex = texLib.createTimberTexturePair(2, 1, 902);

  const ironMat = new THREE.MeshStandardMaterial({
    map: steelTex.map,
    bumpMap: steelTex.bumpMap,
    bumpScale: 0.04,
    color: new THREE.Color(tintHex || '#3A3E4E'),
    roughness: 0.48,
    metalness: 0.58,
  });
  const crimsonMat = new THREE.MeshStandardMaterial({
    map: woodTex.map,
    color: new THREE.Color('#8E2B26'),
    roughness: 0.62,
    metalness: 0.14,
  });
  const brassMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#E8B852'),
    roughness: 0.3,
    metalness: 0.78,
  });
  const coalMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#272434'),
    roughness: 0.94,
    metalness: 0.05,
  });
  const windowGlowMat = new THREE.MeshBasicMaterial({ color: 0xffd27a });
  const wheelTireMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#2A2836'),
    roughness: 0.45,
    metalness: 0.7,
  });
  materials.push(ironMat, crimsonMat, brassMat, coalMat, windowGlowMat, wheelTireMat);

  // Reusable wheel helper (axis along X so wheels roll forward along +Z)
  const wheelOuterGeo = new THREE.CylinderGeometry(0.38, 0.38, 0.12, 16);
  wheelOuterGeo.rotateZ(Math.PI / 2);
  const wheelHubGeo = new THREE.CylinderGeometry(0.24, 0.24, 0.14, 12);
  wheelHubGeo.rotateZ(Math.PI / 2);
  const spokeGeo = new THREE.BoxGeometry(0.15, 0.62, 0.055);
  geometries.push(wheelOuterGeo, wheelHubGeo, spokeGeo);

  const addWheelPair = (parent: THREE.Group, zPos: number, radiusScale = 1.0) => {
    for (const sx of [-0.66, 0.66]) {
      const wg = new THREE.Group();
      wg.position.set(sx, 0.38 * radiusScale + 0.14, zPos);
      wg.scale.setScalar(radiusScale);
      const tire = new THREE.Mesh(wheelOuterGeo, wheelTireMat);
      tire.castShadow = true;
      const hub = new THREE.Mesh(wheelHubGeo, crimsonMat);
      const sp1 = new THREE.Mesh(spokeGeo, brassMat);
      const sp2 = new THREE.Mesh(spokeGeo, brassMat);
      sp2.rotation.x = Math.PI / 2;
      wg.add(tire, hub, sp1, sp2);
      parent.add(wg);
      wheels.push(wg);
    }
  };

  // --- 1. LOCOMOTIVE (Front faces +Z) ---
  const locoGroup = new THREE.Group();
  group.add(locoGroup);

  const chassisGeo = new THREE.BoxGeometry(1.42, 0.32, 3.6);
  const boilerGeo = new THREE.CylinderGeometry(0.56, 0.58, 2.25, 18);
  boilerGeo.rotateX(Math.PI / 2);
  const bandGeo = new THREE.TorusGeometry(0.575, 0.032, 8, 20);
  const chimneyGeo = new THREE.CylinderGeometry(0.22, 0.14, 0.85, 12);
  const chimneyRimGeo = new THREE.TorusGeometry(0.22, 0.035, 8, 16);
  chimneyRimGeo.rotateX(Math.PI / 2);
  const domeGeo = new THREE.SphereGeometry(0.24, 14, 10);
  const cabGeo = new THREE.BoxGeometry(1.52, 1.48, 1.24);
  const cabRoofGeo = new THREE.BoxGeometry(1.74, 0.14, 1.48);
  const cabWinGeo = new THREE.BoxGeometry(1.56, 0.48, 0.56);
  const cowCatcherGeo = new THREE.ConeGeometry(0.78, 0.82, 4);
  cowCatcherGeo.rotateX(Math.PI / 2);
  cowCatcherGeo.rotateZ(Math.PI / 4);
  const lampHousingGeo = new THREE.CylinderGeometry(0.16, 0.19, 0.28, 12);
  lampHousingGeo.rotateX(Math.PI / 2);
  const lampBulbGeo = new THREE.SphereGeometry(0.13, 10, 10);
  geometries.push(
    chassisGeo,
    boilerGeo,
    bandGeo,
    chimneyGeo,
    chimneyRimGeo,
    domeGeo,
    cabGeo,
    cabRoofGeo,
    cabWinGeo,
    cowCatcherGeo,
    lampHousingGeo,
    lampBulbGeo
  );

  const chassis = new THREE.Mesh(chassisGeo, ironMat);
  chassis.position.set(0, 0.56, 0.15);
  chassis.castShadow = true;
  chassis.receiveShadow = true;
  addInkContourEdges(chassis, geometries, materials, 34, 0.55);
  locoGroup.add(chassis);

  const boiler = new THREE.Mesh(boilerGeo, ironMat);
  boiler.position.set(0, 1.22, 0.58);
  boiler.castShadow = true;
  locoGroup.add(boiler);

  for (const bz of [-0.15, 0.55, 1.25]) {
    const band = new THREE.Mesh(bandGeo, brassMat);
    band.position.set(0, 1.22, bz);
    locoGroup.add(band);
  }

  const chimney = new THREE.Mesh(chimneyGeo, ironMat);
  chimney.position.set(0, 1.98, 1.28);
  chimney.castShadow = true;
  const chimneyRim = new THREE.Mesh(chimneyRimGeo, brassMat);
  chimneyRim.position.set(0, 2.4, 1.28);
  locoGroup.add(chimney, chimneyRim);

  // Smoke particle emitter sits right at the chimney mouth!
  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 2.48, 1.28);
  locoGroup.add(emitterAnchor);

  const dome = new THREE.Mesh(domeGeo, brassMat);
  dome.position.set(0, 1.78, 0.46);
  locoGroup.add(dome);

  const cab = new THREE.Mesh(cabGeo, crimsonMat);
  cab.position.set(0, 1.44, -1.04);
  cab.castShadow = true;
  addInkContourEdges(cab, geometries, materials, 34, 0.55);
  const cabRoof = new THREE.Mesh(cabRoofGeo, ironMat);
  cabRoof.position.set(0, 2.22, -1.04);
  addInkContourEdges(cabRoof, geometries, materials, 34, 0.55);
  const cabWin = new THREE.Mesh(cabWinGeo, windowGlowMat);
  cabWin.position.set(0, 1.66, -1.04);
  locoGroup.add(cab, cabRoof, cabWin);

  const cowCatcher = new THREE.Mesh(cowCatcherGeo, crimsonMat);
  cowCatcher.position.set(0, 0.44, 2.15);
  cowCatcher.scale.set(1.0, 0.72, 1.0);
  cowCatcher.castShadow = true;
  locoGroup.add(cowCatcher);

  const lampHousing = new THREE.Mesh(lampHousingGeo, brassMat);
  lampHousing.position.set(0, 1.56, 1.74);
  const lampBulb = new THREE.Mesh(lampBulbGeo, windowGlowMat);
  lampBulb.position.set(0, 1.56, 1.88);
  locoGroup.add(lampHousing, lampBulb);

  const lampHaloTex = createRadialGlowTexture(
    'rgba(255, 250, 224, 0.96)',
    'rgba(255, 198, 98, 0.56)',
    'rgba(255, 160, 60, 0.0)'
  );
  textures.push(lampHaloTex);
  const lampHaloMat = new THREE.SpriteMaterial({
    map: lampHaloTex,
    blending: THREE.AdditiveBlending,
    transparent: true,
    depthWrite: false,
    opacity: 0.42,
  });
  materials.push(lampHaloMat);
  const lampHalo = new THREE.Sprite(lampHaloMat);
  lampHalo.position.set(0, 1.56, 2.02);
  lampHalo.scale.set(0.95, 0.95, 1);
  locoGroup.add(lampHalo);

  addWheelPair(locoGroup, 1.15, 0.82);
  addWheelPair(locoGroup, 0.1, 1.05);
  addWheelPair(locoGroup, -0.98, 1.05);

  // --- 2. COAL TENDER (Trailing at z = -3.15) ---
  const tenderGroup = new THREE.Group();
  tenderGroup.position.set(0, 0, -3.15);
  group.add(tenderGroup);

  const tenderBodyGeo = new THREE.BoxGeometry(1.42, 0.92, 2.08);
  const coalMoundGeo = new THREE.SphereGeometry(0.68, 12, 8);
  geometries.push(tenderBodyGeo, coalMoundGeo);
  const tenderBody = new THREE.Mesh(tenderBodyGeo, ironMat);
  tenderBody.position.set(0, 0.92, 0);
  tenderBody.castShadow = true;
  const coalMound = new THREE.Mesh(coalMoundGeo, coalMat);
  coalMound.position.set(0, 1.34, 0);
  coalMound.scale.set(0.95, 0.45, 1.25);
  tenderGroup.add(tenderBody, coalMound);
  addWheelPair(tenderGroup, 0.62, 0.82);
  addWheelPair(tenderGroup, -0.62, 0.82);

  // --- 3. PASSENGER CARRIAGE (Trailing at z = -6.05) ---
  const carGroup = new THREE.Group();
  carGroup.position.set(0, 0, -6.05);
  group.add(carGroup);

  const carBodyGeo = new THREE.BoxGeometry(1.5, 1.38, 3.05);
  const carRoofGeo = new THREE.CylinderGeometry(0.84, 0.84, 3.16, 12, 1, false, 0, Math.PI);
  carRoofGeo.rotateZ(Math.PI / 2);
  carRoofGeo.rotateY(Math.PI / 2);
  const carWinGeo = new THREE.BoxGeometry(1.54, 0.44, 0.56);
  geometries.push(carBodyGeo, carRoofGeo, carWinGeo);

  const carBody = new THREE.Mesh(carBodyGeo, crimsonMat);
  carBody.position.set(0, 1.2, 0);
  carBody.castShadow = true;
  const carRoof = new THREE.Mesh(carRoofGeo, ironMat);
  carRoof.position.set(0, 1.88, 0);
  carRoof.scale.set(0.94, 0.34, 1.0);
  carGroup.add(carBody, carRoof);
  for (const wz of [-0.95, 0, 0.95]) {
    const w = new THREE.Mesh(carWinGeo, windowGlowMat);
    w.position.set(0, 1.34, wz);
    carGroup.add(w);
  }
  addWheelPair(carGroup, 0.98, 0.82);
  addWheelPair(carGroup, -0.98, 0.82);

  const setWheelRoll = (distanceMeters: number) => {
    const angle = distanceMeters / 0.38;
    for (const w of wheels) {
      w.rotation.x = angle;
    }
  };

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    const clamped = Math.max(0, Math.min(1, p));
    // Reset sub-cars cleanly each frame (100% deterministic!)
    locoGroup.position.set(0, 0, 0);
    locoGroup.rotation.set(0, 0, 0);
    tenderGroup.position.set(0, 0, -3.15);
    tenderGroup.rotation.set(0, 0, 0);
    carGroup.position.set(0, 0, -6.05);
    carGroup.rotation.set(0, 0, 0);

    // Subtle steam chug suspension vibration while running
    const chug = Math.sin(t * 24) * 0.018 * (1 - clamped * 0.7);
    locoGroup.position.y = chug;

    if (eventType === 'derail_tilt' && clamped > 0) {
      // Ease out cubic with slam bounce for dramatic multi-car derailment!
      const e = 1 - Math.pow(1 - clamped, 2.4);
      const slamHop = Math.sin(Math.min(1, clamped * 1.8) * Math.PI) * 0.32;
      // Locomotive lurches right, pitches nose down & rolls violently off the track
      locoGroup.position.set(e * 1.18, slamHop - e * 0.08, e * 0.25);
      locoGroup.rotation.set(e * 0.16, e * 0.34, -e * 0.64);

      // Tender jackknifes opposite yaw & tilts sharply
      const e2 = Math.max(0, Math.min(1, (clamped - 0.08) / 0.92));
      const hop2 = Math.sin(Math.min(1, e2 * 1.7) * Math.PI) * 0.22;
      tenderGroup.position.set(-e2 * 0.62, hop2, -3.15 + e2 * 0.35);
      tenderGroup.rotation.set(-e2 * 0.1, -e2 * 0.44, e2 * 0.38);

      // Carriage bucks sideways behind tender
      const e3 = Math.max(0, Math.min(1, (clamped - 0.18) / 0.82));
      carGroup.position.set(e3 * 0.42, Math.sin(e3 * Math.PI) * 0.12, -6.05 + e3 * 0.22);
      carGroup.rotation.set(0, e3 * 0.24, -e3 * 0.22);
    } else if (eventType === 'impact_jolt' && clamped > 0) {
      const damp = Math.exp(-clamped * 5.0);
      locoGroup.rotation.z = Math.sin(clamped * 28) * 0.18 * damp;
      locoGroup.position.y += Math.abs(Math.sin(clamped * 22)) * 0.16 * damp;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of textures) t.dispose();
    group.parent?.remove(group);
  };

  return { kind: 'steam_train', group, emitterAnchor, setWheelRoll, setEventProgress, dispose };
}

function buildBucklingRailTrack(texLib: PainterlyTextureLibrary): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_BucklingRailTrack';

  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];

  const timberTex = texLib.createTimberTexturePair(1, 1, 911);
  const steelTex = texLib.createSteelMetalTexturePair(1, 2, 912);

  const tieMat = new THREE.MeshStandardMaterial({
    map: timberTex.map,
    bumpMap: timberTex.bumpMap,
    bumpScale: 0.06,
    roughness: 0.88,
  });
  const railMat = new THREE.MeshStandardMaterial({
    map: steelTex.map,
    bumpMap: steelTex.bumpMap,
    bumpScale: 0.04,
    color: new THREE.Color('#B5C0D2'),
    emissive: new THREE.Color('#FF5A1F'),
    emissiveIntensity: 0.0,
    roughness: 0.34,
    metalness: 0.78,
  });
  const boltMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#D89A48'),
    roughness: 0.36,
    metalness: 0.72,
  });
  materials.push(tieMat, railMat, boltMat);

  // 18 timber sleepers & 18 pairs of segmented steel I-beam rail sections from z = -7.2 to +7.2
  const segCount = 18;
  const segLen = 0.82;
  const tieGeo = new THREE.BoxGeometry(2.15, 0.13, 0.24);
  const railSegGeo = new THREE.BoxGeometry(0.11, 0.14, segLen - 0.02);
  const railFootGeo = new THREE.BoxGeometry(0.19, 0.04, segLen - 0.02);
  const boltGeo = new THREE.CylinderGeometry(0.032, 0.032, 0.18, 8);
  boltGeo.rotateZ(Math.PI / 2);
  geometries.push(tieGeo, railSegGeo, railFootGeo, boltGeo);

  interface RailRow {
    baseZ: number;
    rowGroup: THREE.Group;
    leftRail: THREE.Group;
    rightRail: THREE.Group;
    isNorthHalf: boolean; // z >= 0 vs z < 0 for thermal expansion gap closing!
  }
  const rows: RailRow[] = [];

  for (let i = 0; i < segCount; i++) {
    const baseZ = (i - (segCount - 1) / 2) * segLen;
    const isNorthHalf = baseZ >= 0;
    const rowGroup = new THREE.Group();
    rowGroup.position.set(0, 0, baseZ);

    const tie = new THREE.Mesh(tieGeo, tieMat);
    tie.position.set(0, 0.07, 0);
    tie.receiveShadow = true;
    tie.castShadow = true;
    rowGroup.add(tie);

    const makeRailPiece = (xOff: number) => {
      const rg = new THREE.Group();
      rg.position.set(xOff, 0.19, 0);
      const head = new THREE.Mesh(railSegGeo, railMat);
      head.castShadow = true;
      const foot = new THREE.Mesh(railFootGeo, railMat);
      foot.position.y = -0.05;
      rg.add(head, foot);
      // Add prominent fishplate bolts right near the central expansion joint (`|baseZ| < 0.9`)
      if (Math.abs(baseZ) < 0.85) {
        const b = new THREE.Mesh(boltGeo, boltMat);
        b.position.set(0, -0.01, isNorthHalf ? -0.26 : 0.26);
        rg.add(b);
      }
      rowGroup.add(rg);
      return rg;
    };

    const leftRail = makeRailPiece(-0.64);
    const rightRail = makeRailPiece(0.64);
    group.add(rowGroup);
    rows.push({ baseZ, rowGroup, leftRail, rightRail, isNorthHalf });
  }

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 0.26, 0);
  group.add(emitterAnchor);

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    const clamped = Math.max(0, Math.min(1, p));
    if (eventType !== 'buckle_bend') {
      railMat.emissiveIntensity = 0;
      for (const r of rows) {
        r.rowGroup.position.set(0, 0, r.baseZ);
        r.rowGroup.rotation.set(0, 0, 0);
      }
      return;
    }

    // Phase 1 (p: 0..0.44): Thermal expansion gap visibly closes from 0.34m -> 0.0m,
    // steel heats up with subtle hot stress glint and micro-tremor.
    const gapClose = Math.min(1, clamped / 0.44);
    const remainingHalfGap = (1 - gapClose) * 0.17;
    const pressStrain = Math.max(0, Math.min(1, (clamped - 0.28) / 0.28));

    // Phase 2 (p: 0.44..1.0): Explosive S-curve snake kink sideways across the canyon track!
    const kinkPhase = Math.max(0, Math.min(1, (clamped - 0.44) / 0.56));
    const kinkEase = 1 - Math.pow(1 - kinkPhase, 2.2);
    const kinkAmp = kinkEase * 0.96;

    // Subtle warm thermal steel glint (preserves painted metallic steel look!)
    railMat.emissiveIntensity = pressStrain * 0.14 + kinkEase * 0.12;

    for (const r of rows) {
      const zShift = r.isNorthHalf ? remainingHalfGap : -remainingHalfGap;
      // Gaussian envelope concentrated around central 6 meters so far ends stay anchored
      const env = Math.exp(-(r.baseZ * r.baseZ) / 14.0);
      const snakeX = Math.sin(r.baseZ * 0.85 + 0.35) * kinkAmp * env;
      const dSnakeDz = Math.cos(r.baseZ * 0.85 + 0.35) * 0.85 * kinkAmp * env;
      const heaveY = Math.abs(Math.sin(r.baseZ * 0.9)) * kinkEase * 0.2 * env;
      const tremor =
        pressStrain > 0 && kinkPhase < 0.25
          ? Math.sin(t * 62 + r.baseZ * 4) * 0.012 * pressStrain * env
          : 0;

      r.rowGroup.position.set(snakeX + tremor, heaveY, r.baseZ + zShift);
      r.rowGroup.rotation.set(0, Math.atan(dSnakeDz) * 0.85, snakeX * 0.18);
    }

    // Track central joint emitter with the buckling kink
    emitterAnchor.position.set(Math.sin(0.35) * kinkAmp, 0.28 + kinkEase * 0.18, 0);
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'buckling_rail_track',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

function buildWoodenDoorFrame(
  texLib: PainterlyTextureLibrary,
  tintHex?: string | null
): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_WoodenDoorFrame';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];

  const woodTex = texLib.createTimberTexturePair(1, 2, 921);
  const frameMat = new THREE.MeshStandardMaterial({
    map: woodTex.map,
    bumpMap: woodTex.bumpMap,
    bumpScale: 0.05,
    color: new THREE.Color('#5A3828'),
    roughness: 0.82,
  });
  const doorMat = new THREE.MeshStandardMaterial({
    map: woodTex.map,
    bumpMap: woodTex.bumpMap,
    bumpScale: 0.05,
    color: new THREE.Color(tintHex || '#7D4E35'),
    roughness: 0.74,
  });
  const brassMat = new THREE.MeshStandardMaterial({ color: 0xe6b850, roughness: 0.3, metalness: 0.78 });
  const portalMat = new THREE.MeshBasicMaterial({
    color: new THREE.Color('#FFE09E'),
    transparent: true,
    opacity: 0.75,
  });
  materials.push(frameMat, doorMat, brassMat, portalMat);

  const postGeo = new THREE.BoxGeometry(0.18, 2.52, 0.24);
  const lintelGeo = new THREE.BoxGeometry(1.66, 0.2, 0.28);
  const leafGeo = new THREE.BoxGeometry(1.24, 2.34, 0.08);
  const panelGeo = new THREE.BoxGeometry(0.86, 0.78, 0.11);
  const knobGeo = new THREE.SphereGeometry(0.065, 10, 10);
  const portalGeo = new THREE.PlaneGeometry(1.24, 2.34);
  geometries.push(postGeo, lintelGeo, leafGeo, panelGeo, knobGeo, portalGeo);

  for (const sx of [-0.72, 0.72]) {
    const post = new THREE.Mesh(postGeo, frameMat);
    post.position.set(sx, 1.26, 0);
    post.castShadow = true;
    group.add(post);
  }
  const lintel = new THREE.Mesh(lintelGeo, frameMat);
  lintel.position.set(0, 2.48, 0);
  lintel.castShadow = true;
  group.add(lintel);

  // Glowing reveal plane right behind doorway
  const portal = new THREE.Mesh(portalGeo, portalMat);
  portal.position.set(0, 1.18, -0.1);
  group.add(portal);

  // Hinged door leaf pivoted at left jamb (-0.62)
  const hingeGroup = new THREE.Group();
  hingeGroup.position.set(-0.62, 0, 0.02);
  const leaf = new THREE.Mesh(leafGeo, doorMat);
  leaf.position.set(0.62, 1.18, 0);
  leaf.castShadow = true;
  const pTop = new THREE.Mesh(panelGeo, frameMat);
  pTop.position.set(0.62, 1.72, 0.01);
  const pBot = new THREE.Mesh(panelGeo, frameMat);
  pBot.position.set(0.62, 0.68, 0.01);
  const knob = new THREE.Mesh(knobGeo, brassMat);
  knob.position.set(1.06, 1.12, 0.07);
  hingeGroup.add(leaf, pTop, pBot, knob);
  group.add(hingeGroup);

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 1.2, 0.08);
  group.add(emitterAnchor);

  const setEventProgress = (eventType: PhysicalEventType, p: number) => {
    const c = Math.max(0, Math.min(1, p));
    if (eventType === 'hinge_open') {
      const ease = c * c * (3 - 2 * c);
      hingeGroup.rotation.y = -ease * 1.42; // Swings open smoothly inward
      portalMat.opacity = 0.25 + ease * 0.7;
    } else {
      hingeGroup.rotation.y = 0;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'wooden_door_frame',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

function buildSailingShip(
  texLib: PainterlyTextureLibrary,
  tintHex?: string | null
): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_SailingShip';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];

  const woodTex = texLib.createTimberTexturePair(2, 1, 931);
  const hullMat = new THREE.MeshStandardMaterial({
    map: woodTex.map,
    color: new THREE.Color(tintHex || '#764830'),
    roughness: 0.78,
  });
  const sailMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#F5E8CE'),
    roughness: 0.88,
    side: THREE.DoubleSide,
  });
  const flagMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#C83B2E'),
    roughness: 0.8,
    side: THREE.DoubleSide,
  });
  materials.push(hullMat, sailMat, flagMat);

  const hullGroup = new THREE.Group();
  group.add(hullGroup);

  const hullGeo = new THREE.BoxGeometry(1.42, 0.72, 3.2);
  const bowGeo = new THREE.ConeGeometry(0.95, 1.25, 4);
  bowGeo.rotateX(Math.PI / 2);
  bowGeo.rotateZ(Math.PI / 4);
  const mastGeo = new THREE.CylinderGeometry(0.065, 0.09, 3.4, 10);
  const yardGeo = new THREE.CylinderGeometry(0.04, 0.04, 2.2, 8);
  yardGeo.rotateZ(Math.PI / 2);
  const sailGeo = new THREE.PlaneGeometry(2.05, 1.85, 8, 8);
  // Gently billow sail forward
  const sPos = sailGeo.attributes.position;
  for (let i = 0; i < sPos.count; i++) {
    const x = sPos.getX(i);
    const y = sPos.getY(i);
    const billow = Math.cos((x / 2.05) * Math.PI) * Math.cos((y / 1.85) * Math.PI) * 0.32;
    sPos.setZ(i, billow);
  }
  sailGeo.computeVertexNormals();
  const flagGeo = new THREE.PlaneGeometry(0.7, 0.28);
  geometries.push(hullGeo, bowGeo, mastGeo, yardGeo, sailGeo, flagGeo);

  const hull = new THREE.Mesh(hullGeo, hullMat);
  hull.position.set(0, 0.42, 0);
  hull.castShadow = true;
  const bow = new THREE.Mesh(bowGeo, hullMat);
  bow.position.set(0, 0.48, 2.15);
  bow.scale.set(1.0, 0.65, 1.0);
  const mast = new THREE.Mesh(mastGeo, hullMat);
  mast.position.set(0, 2.1, 0.2);
  const yard = new THREE.Mesh(yardGeo, hullMat);
  yard.position.set(0, 3.25, 0.25);
  const sail = new THREE.Mesh(sailGeo, sailMat);
  sail.position.set(0, 2.35, 0.34);
  sail.castShadow = true;
  const flag = new THREE.Mesh(flagGeo, flagMat);
  flag.position.set(0.35, 3.72, 0.2);
  hullGroup.add(hull, bow, mast, yard, sail, flag);

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 0.15, 2.2);
  hullGroup.add(emitterAnchor);

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    hullGroup.rotation.z = Math.sin(t * 2.1) * 0.08;
    hullGroup.rotation.x = Math.cos(t * 1.6) * 0.05;
    hullGroup.position.y = Math.sin(t * 2.4) * 0.09;
    sail.scale.z = 1.0 + Math.sin(t * 3.1) * 0.14;
    if (eventType === 'derail_tilt' || eventType === 'impact_jolt') {
      const c = Math.max(0, Math.min(1, p));
      hullGroup.rotation.z += c * 0.48;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'sailing_ship',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

function buildRetroCar(
  texLib: PainterlyTextureLibrary,
  tintHex?: string | null
): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_RetroCar';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const wheels: THREE.Object3D[] = [];

  const metalTex = texLib.createSteelMetalTexturePair(1, 1, 941);
  const bodyMat = new THREE.MeshStandardMaterial({
    map: metalTex.map,
    color: new THREE.Color(tintHex || '#3B7EA8'),
    roughness: 0.4,
    metalness: 0.35,
  });
  const roofMat = new THREE.MeshStandardMaterial({ color: 0xf4ecd8, roughness: 0.52 });
  const glassMat = new THREE.MeshStandardMaterial({
    color: 0x8ad8f5,
    emissive: 0x3a6486,
    emissiveIntensity: 0.4,
    roughness: 0.2,
  });
  const tireMat = new THREE.MeshStandardMaterial({ color: 0x24222c, roughness: 0.85 });
  const chromeMat = new THREE.MeshStandardMaterial({ color: 0xdbe3ee, roughness: 0.25, metalness: 0.85 });
  const lampMat = new THREE.MeshBasicMaterial({ color: 0xfff0b2 });
  materials.push(bodyMat, roofMat, glassMat, tireMat, chromeMat, lampMat);

  const carBody = new THREE.Group();
  group.add(carBody);

  const lowerGeo = new THREE.BoxGeometry(1.56, 0.56, 3.28);
  const cabinGeo = new THREE.BoxGeometry(1.38, 0.58, 1.56);
  const bumperGeo = new THREE.BoxGeometry(1.66, 0.16, 0.16);
  const lampGeo = new THREE.SphereGeometry(0.11, 10, 10);
  const tireGeo = new THREE.CylinderGeometry(0.32, 0.32, 0.22, 14);
  tireGeo.rotateZ(Math.PI / 2);
  const hubGeo = new THREE.CylinderGeometry(0.16, 0.16, 0.24, 10);
  hubGeo.rotateZ(Math.PI / 2);
  geometries.push(lowerGeo, cabinGeo, bumperGeo, lampGeo, tireGeo, hubGeo);

  const lower = new THREE.Mesh(lowerGeo, bodyMat);
  lower.position.set(0, 0.56, 0);
  lower.castShadow = true;
  const cabin = new THREE.Mesh(cabinGeo, roofMat);
  cabin.position.set(0, 1.06, -0.15);
  cabin.castShadow = true;
  const wind = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.44, 1.38), glassMat);
  geometries.push(wind.geometry);
  wind.position.set(0, 1.06, -0.15);
  const frontBump = new THREE.Mesh(bumperGeo, chromeMat);
  frontBump.position.set(0, 0.36, 1.66);
  const rearBump = new THREE.Mesh(bumperGeo, chromeMat);
  rearBump.position.set(0, 0.36, -1.66);
  carBody.add(lower, cabin, wind, frontBump, rearBump);

  for (const lx of [-0.52, 0.52]) {
    const l = new THREE.Mesh(lampGeo, lampMat);
    l.position.set(lx, 0.62, 1.66);
    carBody.add(l);
  }

  for (const wz of [1.02, -1.02]) {
    for (const wx of [-0.8, 0.8]) {
      const wg = new THREE.Group();
      wg.position.set(wx, 0.32, wz);
      const t = new THREE.Mesh(tireGeo, tireMat);
      t.castShadow = true;
      const h = new THREE.Mesh(hubGeo, chromeMat);
      wg.add(t, h);
      carBody.add(wg);
      wheels.push(wg);
    }
  }

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 0.22, -1.75);
  carBody.add(emitterAnchor);

  const setWheelRoll = (dist: number) => {
    const ang = dist / 0.32;
    for (const w of wheels) w.rotation.x = ang;
  };

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    carBody.position.set(0, Math.sin(t * 22) * 0.015, 0);
    carBody.rotation.set(0, 0, 0);
    const c = Math.max(0, Math.min(1, p));
    if (eventType === 'impact_jolt' && c > 0) {
      const damp = Math.exp(-c * 5);
      carBody.rotation.x = -Math.sin(c * 24) * 0.15 * damp;
      carBody.rotation.z = Math.cos(c * 20) * 0.12 * damp;
    } else if (eventType === 'derail_tilt' && c > 0) {
      carBody.rotation.y = c * 0.55;
      carBody.rotation.z = -c * 0.32;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    group.parent?.remove(group);
  };

  return { kind: 'retro_car', group, emitterAnchor, setWheelRoll, setEventProgress, dispose };
}

function buildRocketCraft(
  texLib: PainterlyTextureLibrary,
  tintHex?: string | null
): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_RocketCraft';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];

  const metalTex = texLib.createSteelMetalTexturePair(1, 2, 951);
  const hullMat = new THREE.MeshStandardMaterial({
    map: metalTex.map,
    color: new THREE.Color('#E8ECF4'),
    roughness: 0.36,
    metalness: 0.42,
  });
  const accentMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color(tintHex || '#D43D32'),
    roughness: 0.42,
    metalness: 0.25,
  });
  const portMat = new THREE.MeshBasicMaterial({ color: 0x62f2ff });
  const flameMat = new THREE.MeshBasicMaterial({
    color: 0xffb848,
    transparent: true,
    opacity: 0.92,
  });
  materials.push(hullMat, accentMat, portMat, flameMat);

  const bodyGeo = new THREE.CylinderGeometry(0.42, 0.48, 2.2, 16);
  const noseGeo = new THREE.ConeGeometry(0.42, 0.95, 16);
  const nozzleGeo = new THREE.CylinderGeometry(0.24, 0.36, 0.38, 12);
  const finGeo = new THREE.BoxGeometry(0.08, 0.85, 0.52);
  const portGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.14, 14);
  portGeo.rotateX(Math.PI / 2);
  const flameGeo = new THREE.ConeGeometry(0.32, 1.35, 12);
  flameGeo.rotateX(Math.PI);
  geometries.push(bodyGeo, noseGeo, nozzleGeo, finGeo, portGeo, flameGeo);

  const body = new THREE.Mesh(bodyGeo, hullMat);
  body.position.y = 1.45;
  body.castShadow = true;
  const nose = new THREE.Mesh(noseGeo, accentMat);
  nose.position.y = 3.02;
  const nozzle = new THREE.Mesh(nozzleGeo, accentMat);
  nozzle.position.y = 0.22;
  const port = new THREE.Mesh(portGeo, portMat);
  port.position.set(0, 1.85, 0.4);
  const flame = new THREE.Mesh(flameGeo, flameMat);
  flame.position.y = -0.62;
  group.add(body, nose, nozzle, port, flame);

  for (let i = 0; i < 4; i++) {
    const a = (i * Math.PI) / 2;
    const fin = new THREE.Mesh(finGeo, accentMat);
    fin.position.set(Math.sin(a) * 0.56, 0.65, Math.cos(a) * 0.56);
    fin.rotation.y = a;
    group.add(fin);
  }

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, -0.35, 0);
  group.add(emitterAnchor);

  const setEventProgress = (_eventType: PhysicalEventType, p: number, t: number) => {
    const pulse = 0.9 + Math.sin(t * 36) * 0.24 + p * 0.45;
    flame.scale.set(1.0 + p * 0.25, pulse, 1.0 + p * 0.25);
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'rocket_craft',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

function buildAnimatedClockDial(): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_AnimatedClockDial';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const textures: THREE.Texture[] = [];

  const dialTex = createClockFaceTexture();
  textures.push(dialTex);

  const brassMat = new THREE.MeshStandardMaterial({ color: 0xdca848, roughness: 0.32, metalness: 0.78 });
  const faceMat = new THREE.MeshStandardMaterial({ map: dialTex, roughness: 0.65 });
  const handMat = new THREE.MeshStandardMaterial({ color: 0x1a1614, roughness: 0.4 });
  const secHandMat = new THREE.MeshStandardMaterial({ color: 0xc83228, roughness: 0.4 });
  materials.push(brassMat, faceMat, handMat, secHandMat);

  const caseGeo = new THREE.CylinderGeometry(0.86, 0.86, 0.24, 28);
  caseGeo.rotateX(Math.PI / 2);
  const rimGeo = new THREE.TorusGeometry(0.84, 0.08, 12, 32);
  const faceGeo = new THREE.CircleGeometry(0.79, 28);
  const hourGeo = new THREE.BoxGeometry(0.065, 0.42, 0.03);
  hourGeo.translate(0, 0.18, 0);
  const minGeo = new THREE.BoxGeometry(0.048, 0.62, 0.03);
  minGeo.translate(0, 0.27, 0);
  const secGeo = new THREE.BoxGeometry(0.025, 0.68, 0.025);
  secGeo.translate(0, 0.28, 0);
  const pinGeo = new THREE.SphereGeometry(0.06, 10, 10);
  geometries.push(caseGeo, rimGeo, faceGeo, hourGeo, minGeo, secGeo, pinGeo);

  const casing = new THREE.Mesh(caseGeo, brassMat);
  casing.position.y = 1.1;
  casing.castShadow = true;
  const rim = new THREE.Mesh(rimGeo, brassMat);
  rim.position.set(0, 1.1, 0.12);
  const face = new THREE.Mesh(faceGeo, faceMat);
  face.position.set(0, 1.1, 0.13);
  const pin = new THREE.Mesh(pinGeo, brassMat);
  pin.position.set(0, 1.1, 0.19);

  const hourHand = new THREE.Mesh(hourGeo, handMat);
  hourHand.position.set(0, 1.1, 0.155);
  const minHand = new THREE.Mesh(minGeo, handMat);
  minHand.position.set(0, 1.1, 0.17);
  const secHand = new THREE.Mesh(secGeo, secHandMat);
  secHand.position.set(0, 1.1, 0.185);

  group.add(casing, rim, face, hourHand, minHand, secHand, pin);

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 1.1, 0.2);
  group.add(emitterAnchor);

  const setEventProgress = (_eventType: PhysicalEventType, p: number, t: number) => {
    const accel = 1 + p * 6.5;
    secHand.rotation.z = -(t * 2.2 * accel);
    minHand.rotation.z = -(t * 0.45 * accel);
    hourHand.rotation.z = -(t * 0.08 * accel) - 0.8;
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of textures) t.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'animated_clock_dial',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

function buildCustomSvgActor(texture: THREE.CanvasTexture | null): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_CustomSvgActor';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];

  const geo = new THREE.PlaneGeometry(1.35, 1.35);
  geo.translate(0, 0.68, 0);
  geometries.push(geo);

  const mat = new THREE.MeshLambertMaterial({
    map: texture ?? undefined,
    color: texture ? 0xffffff : 0xe05252,
    alphaTest: texture ? 0.35 : 0.0,
    transparent: false,
    depthWrite: true,
    side: THREE.DoubleSide,
    emissive: texture ? new THREE.Color(0xffffff) : new THREE.Color(0x521818),
    emissiveMap: texture ?? undefined,
    emissiveIntensity: texture ? 0.42 : 0.2,
    fog: true,
  });
  materials.push(mat);

  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  group.add(mesh);

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 0.68, 0);
  group.add(emitterAnchor);

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    const c = Math.max(0, Math.min(1, p));
    mesh.position.set(0, 0, 0);
    mesh.rotation.set(0, 0, 0);
    mesh.scale.set(1, 1, 1);

    if (eventType === 'float_glide') {
      mesh.position.y = Math.sin(t * 2.4) * 0.14;
      mesh.rotation.z = Math.sin(t * 1.7) * 0.12;
    } else if (eventType === 'derail_tilt' && c > 0) {
      mesh.rotation.z = -c * 0.65;
    } else if (eventType === 'fall_drop' && c > 0) {
      mesh.position.y = -c * c * 1.4;
      mesh.rotation.z = c * 0.45;
    } else if (eventType === 'scale_pop' && c > 0) {
      const s = 1 + Math.sin(Math.min(1, c * 2.2) * Math.PI) * 0.28;
      mesh.scale.set(s, s, 1);
      // Keep scale_pop anchored around the plane center (y = 0.68) so macro cutouts stay centered!
      mesh.position.y = -(s - 1) * 0.68;
    } else if (eventType === 'impact_jolt' && c > 0) {
      const damp = Math.exp(-c * 5.0);
      mesh.rotation.z = Math.sin(c * 32) * 0.25 * damp;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    if (texture) texture.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'custom_svg_actor',
    group,
    emitterAnchor,
    isBillboardCutout: true,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

function createOceanLinerHullTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 1024;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  // Dark riveted steel upper hull + crimson anti-fouling lower keel
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0.0, '#1B2130');
  g.addColorStop(0.68, '#141925');
  g.addColorStop(0.71, '#E6D6B0'); // Crisp gold/cream sheer stripe
  g.addColorStop(0.74, '#7D2224'); // Classic crimson Titanic waterline hull
  g.addColorStop(1.0, '#4E1418');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 1024, 512);

  // Riveted horizontal hull plating seams
  ctx.strokeStyle = 'rgba(10, 12, 18, 0.55)';
  ctx.lineWidth = 3;
  for (let y = 40; y < 350; y += 44) {
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(1024, y);
    ctx.stroke();
  }
  // Vertical plate joins
  ctx.strokeStyle = 'rgba(255, 232, 200, 0.06)';
  ctx.lineWidth = 2;
  for (let x = 32; x < 1024; x += 64) {
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, 360);
    ctx.stroke();
  }

  // Two authentic rows of warm illuminated cabin portholes (subtle amber — never white blowout!)
  for (const rowY of [96, 178, 256]) {
    for (let x = 54; x < 980; x += 38) {
      if ((x + rowY) % 5 === 0) continue; // Some dark cabins for natural realism
      ctx.fillStyle = '#E8B86A';
      ctx.beginPath();
      ctx.arc(x, rowY, 6.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 2.2;
      ctx.stroke();
    }
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function createPainterlyIceTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  // Rich glacial gradient: frosty snow crest -> translucent cyan-aquamarine -> deep cerulean base
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0.0, '#DCEEF7');
  g.addColorStop(0.28, '#A9D6EC');
  g.addColorStop(0.62, '#4A89AD');
  g.addColorStop(1.0, '#1D4466');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 512, 512);

  // Diagonal painted glacial ridges & fracture striations
  let s = 918273 >>> 0;
  for (let i = 0; i < 160; i++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    const x = s % 512;
    s = (s * 1664525 + 1013904223) >>> 0;
    const y = s % 512;
    s = (s * 1664525 + 1013904223) >>> 0;
    const len = 35 + (s % 120);
    ctx.strokeStyle =
      i % 3 === 0 ? 'rgba(235, 248, 255, 0.36)' : 'rgba(18, 44, 72, 0.32)';
    ctx.lineWidth = 3 + (i % 5);
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + len * 0.4, y + len);
    ctx.stroke();
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Multi-deck Titanic-grade historic 4-funnel `ocean_liner` prefab.
 * Features tapered riveted steel hull with crimson waterline, glowing porthole rows,
 * cream superstructure promenade decks, 4 iconic slanted black-topped ochre funnels,
 * bridge wheelhouse, bow & stern masts, lifeboats, crisp `#1A1614` ink contour edges,
 * chimney smoke emitter anchor, and deterministic pitch/roll + collision list animation.
 */
function buildOceanLiner(
  texLib: PainterlyTextureLibrary,
  tintHex?: string | null
): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_OceanLiner';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const textures: THREE.Texture[] = [];

  const shipRoot = new THREE.Group();
  group.add(shipRoot);

  const hullTex = createOceanLinerHullTexture();
  textures.push(hullTex);
  const deckTex = texLib.createTimberTexturePair(2, 6, 971);

  const hullMat = new THREE.MeshStandardMaterial({
    map: hullTex,
    color: tintHex ? new THREE.Color(tintHex) : new THREE.Color(0xffffff),
    roughness: 0.52,
    metalness: 0.38,
  });
  const keelMat = new THREE.MeshStandardMaterial({
    color: 0x6c1d20,
    roughness: 0.65,
    metalness: 0.18,
  });
  const superMat = new THREE.MeshStandardMaterial({
    color: 0xe6dcc8, // Vintage cream painted steel superstructure
    roughness: 0.68,
    metalness: 0.12,
  });
  const deckWoodMat = new THREE.MeshStandardMaterial({
    map: deckTex.map,
    color: 0xc29a6c,
    roughness: 0.76,
  });
  const funnelOchreMat = new THREE.MeshStandardMaterial({
    color: 0xd09446, // White Star buff-ochre funnel paint
    roughness: 0.56,
    metalness: 0.2,
  });
  const funnelTopMat = new THREE.MeshStandardMaterial({
    color: 0x1a1c24,
    roughness: 0.52,
    metalness: 0.32,
  });
  const portholeStripMat = new THREE.MeshStandardMaterial({
    color: 0xffd284,
    emissive: 0xe6a648,
    emissiveIntensity: 0.72, // Warm deck-window glow, strictly below bloom blowout!
    roughness: 0.25,
  });
  const mastMat = new THREE.MeshStandardMaterial({
    color: 0x9b7444,
    roughness: 0.72,
  });
  const lifeboatMat = new THREE.MeshStandardMaterial({
    color: 0xf0ebe0,
    roughness: 0.68,
  });
  materials.push(
    hullMat,
    keelMat,
    superMat,
    deckWoodMat,
    funnelOchreMat,
    funnelTopMat,
    portholeStripMat,
    mastMat,
    lifeboatMat
  );

  // 1. Main long riveted hull body (runs along Z axis: +Z = sharp bow, -Z = rounded stern)
  const midHullGeo = new THREE.BoxGeometry(1.52, 1.05, 5.4);
  const bowGeo = new THREE.ConeGeometry(1.06, 2.35, 4);
  bowGeo.rotateY(Math.PI / 4);
  bowGeo.rotateX(Math.PI / 2);
  const sternGeo = new THREE.CylinderGeometry(0.76, 0.68, 1.05, 14);
  const keelGeo = new THREE.BoxGeometry(1.44, 0.26, 6.2);
  geometries.push(midHullGeo, bowGeo, sternGeo, keelGeo);

  const midHull = new THREE.Mesh(midHullGeo, hullMat);
  midHull.position.set(0, 0.42, -0.1);
  midHull.castShadow = true;
  midHull.receiveShadow = true;
  addInkContourEdges(midHull, geometries, materials, 32, 0.62);
  shipRoot.add(midHull);

  const bow = new THREE.Mesh(bowGeo, hullMat);
  bow.position.set(0, 0.44, 3.68);
  bow.scale.set(0.98, 0.72, 1.0);
  bow.castShadow = true;
  addInkContourEdges(bow, geometries, materials, 34, 0.58);
  shipRoot.add(bow);

  const stern = new THREE.Mesh(sternGeo, hullMat);
  stern.position.set(0, 0.42, -2.85);
  stern.scale.set(1.0, 1.0, 1.35);
  stern.castShadow = true;
  shipRoot.add(stern);

  const keel = new THREE.Mesh(keelGeo, keelMat);
  keel.position.set(0, 0.02, 0.15);
  shipRoot.add(keel);

  // 2. Fore & Aft wooden well-decks + cream forecastle & poop deck
  const deckGeo = new THREE.BoxGeometry(1.48, 0.12, 6.4);
  const superTier1Geo = new THREE.BoxGeometry(1.34, 0.46, 3.95);
  const superTier2Geo = new THREE.BoxGeometry(1.16, 0.36, 3.35);
  const bridgeGeo = new THREE.BoxGeometry(1.56, 0.32, 0.48);
  const winBandGeo = new THREE.BoxGeometry(1.37, 0.12, 3.65);
  geometries.push(deckGeo, superTier1Geo, superTier2Geo, bridgeGeo, winBandGeo);

  const mainDeck = new THREE.Mesh(deckGeo, deckWoodMat);
  mainDeck.position.set(0, 0.96, 0.05);
  shipRoot.add(mainDeck);

  const tier1 = new THREE.Mesh(superTier1Geo, superMat);
  tier1.position.set(0, 1.24, -0.05);
  tier1.castShadow = true;
  addInkContourEdges(tier1, geometries, materials, 34, 0.58);
  const winBand1 = new THREE.Mesh(winBandGeo, portholeStripMat);
  winBand1.position.set(0, 1.26, -0.05);
  shipRoot.add(tier1, winBand1);

  const tier2 = new THREE.Mesh(superTier2Geo, superMat);
  tier2.position.set(0, 1.62, -0.05);
  tier2.castShadow = true;
  addInkContourEdges(tier2, geometries, materials, 34, 0.55);
  shipRoot.add(tier2);

  // Iconic winged Navigation Bridge near front of boat deck
  const bridge = new THREE.Mesh(bridgeGeo, superMat);
  bridge.position.set(0, 1.72, 1.56);
  addInkContourEdges(bridge, geometries, materials, 34, 0.6);
  const bridgeWin = new THREE.Mesh(new THREE.BoxGeometry(1.58, 0.1, 0.18), portholeStripMat);
  geometries.push(bridgeWin.geometry);
  bridgeWin.position.set(0, 1.76, 1.72);
  shipRoot.add(bridge, bridgeWin);

  // 3. FOUR iconic raked Titanic funnels (ochre body + black top band)
  const funnelBodyGeo = new THREE.CylinderGeometry(0.19, 0.21, 0.92, 14);
  const funnelTopGeo = new THREE.CylinderGeometry(0.195, 0.195, 0.26, 14);
  geometries.push(funnelBodyGeo, funnelTopGeo);

  const funnelZs = [1.05, 0.28, -0.48, -1.24];
  funnelZs.forEach((fz, idx) => {
    const fg = new THREE.Group();
    fg.position.set(0, 1.82, fz);
    fg.rotation.x = -0.14; // Authentic slight aft rake!
    const fBody = new THREE.Mesh(funnelBodyGeo, funnelOchreMat);
    fBody.position.y = 0.44;
    fBody.castShadow = true;
    addInkContourEdges(fBody, geometries, materials, 38, 0.48);
    const fTop = new THREE.Mesh(funnelTopGeo, funnelTopMat);
    fTop.position.y = 0.96;
    fg.add(fBody, fTop);
    shipRoot.add(fg);
    if (idx === 0) {
      // Attach chimney smoke emitter right to funnel #1!
    }
  });

  // 4. Rows of white lifeboats along both port & starboard boat deck sides
  const boatGeo = new THREE.BoxGeometry(0.14, 0.12, 0.36);
  geometries.push(boatGeo);
  for (const sx of [-0.66, 0.66]) {
    for (const bz of [1.1, 0.55, -0.55, -1.1]) {
      const lb = new THREE.Mesh(boatGeo, lifeboatMat);
      lb.position.set(sx, 1.82, bz);
      addInkContourEdges(lb, geometries, materials, 36, 0.5);
      shipRoot.add(lb);
    }
  }

  // 5. Foremast (with Crow's Nest!) & Aft mast
  const mastGeo = new THREE.CylinderGeometry(0.032, 0.048, 2.35, 8);
  const crowNestGeo = new THREE.CylinderGeometry(0.12, 0.09, 0.18, 10);
  geometries.push(mastGeo, crowNestGeo);

  const foreMast = new THREE.Mesh(mastGeo, mastMat);
  foreMast.position.set(0, 2.1, 2.48);
  foreMast.rotation.x = -0.1;
  const crowNest = new THREE.Mesh(crowNestGeo, superMat);
  crowNest.position.set(0, 2.38, 2.42);
  addInkContourEdges(crowNest, geometries, materials, 34, 0.6);
  const aftMast = new THREE.Mesh(mastGeo, mastMat);
  aftMast.position.set(0, 1.98, -2.28);
  aftMast.rotation.x = -0.1;
  shipRoot.add(foreMast, crowNest, aftMast);

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 2.94, 0.92);
  shipRoot.add(emitterAnchor);

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    const c = Math.max(0, Math.min(1, p));
    // Heavy authentic North Atlantic liner swell
    let pitch = Math.sin(t * 0.85) * 0.018;
    let roll = Math.cos(t * 0.68) * 0.026;
    let heaveY = Math.sin(t * 0.92) * 0.055;
    let yaw = 0;

    if (eventType === 'impact_jolt' && c > 0) {
      const damp = Math.exp(-c * 3.5);
      roll += -0.12 * Math.sin(c * 14) * damp - c * 0.08; // Scraping shudder + beginning starboard list!
      pitch += c * 0.045;
      yaw += -c * 0.09; // Turning hard-a-starboard away from iceberg
    } else if (eventType === 'derail_tilt' && c > 0) {
      // Dramatic bow-down sinking list!
      pitch += c * 0.24;
      roll += -c * 0.18;
      heaveY -= c * 0.35;
    }

    shipRoot.position.set(0, heaveY, 0);
    shipRoot.rotation.set(pitch, yaw, roll);
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of textures) t.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'ocean_liner',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

/**
 * Multi-peak sculpted painterly `iceberg_mass` floating in `open_ocean`.
 * Features glacial cyan-to-frost painted texture, waterline surf foam collar,
 * `#1A1614` ink contour edges, and slow heavy ocean bobbing.
 */
function buildIcebergMass(tintHex?: string | null): ActionPrefabHandle {
  const group = new THREE.Group();
  group.name = 'Prefab_IcebergMass';
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const textures: THREE.Texture[] = [];

  const bergRoot = new THREE.Group();
  group.add(bergRoot);

  const iceTex = createPainterlyIceTexture();
  textures.push(iceTex);

  const iceMat = new THREE.MeshStandardMaterial({
    map: iceTex,
    color: tintHex ? new THREE.Color(tintHex) : new THREE.Color(0xdaf0fc),
    roughness: 0.34,
    metalness: 0.14,
    emissive: new THREE.Color(0x1b4668),
    emissiveIntensity: 0.28, // Subtle moonlight subsurface cyan glow (never over-bloomed!)
    flatShading: true,
  });
  const foamMat = new THREE.MeshBasicMaterial({
    color: 0xcbe8f6,
    transparent: true,
    opacity: 0.42,
    depthWrite: false,
  });
  materials.push(iceMat, foamMat);

  // Sculpted asymmetric multi-spire glacial peaks
  const peaks: Array<[number, number, number, number, number, number, number]> = [
    [0.0, 1.35, 0.0, 1.55, 2.95, 1.35, 0.2],
    [-1.15, 0.92, 0.35, 1.15, 2.05, 1.05, 0.85],
    [1.18, 0.78, -0.25, 1.25, 1.75, 1.1, -0.55],
    [0.35, 0.58, 0.95, 1.05, 1.25, 0.95, 1.2],
    [-0.55, 0.62, -0.85, 1.1, 1.35, 0.95, -1.1],
  ];
  peaks.forEach(([px, py, pz, rx, ry, rz, rotY], idx) => {
    const geo = new THREE.ConeGeometry(1.0, 2.0, idx % 2 === 0 ? 7 : 6);
    // Displace vertices deterministically for rugged natural glacial planes
    const pos = geo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const vx = pos.getX(i);
      const vy = pos.getY(i);
      const vz = pos.getZ(i);
      const n = 1.0 + Math.sin(vx * 3.1 + idx * 1.7) * 0.14 + Math.cos(vy * 2.5 + vz * 2.9) * 0.11;
      pos.setXYZ(i, vx * rx * n, vy * (ry * 0.5), vz * rz * n);
    }
    geo.computeVertexNormals();
    geometries.push(geo);
    const mesh = new THREE.Mesh(geo, iceMat);
    mesh.position.set(px, py, pz);
    mesh.rotation.y = rotY;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    addInkContourEdges(mesh, geometries, materials, 28, 0.42);
    bergRoot.add(mesh);
  });

  // Waterline ocean surf foam ring
  const foamGeo = new THREE.RingGeometry(1.75, 2.55, 24);
  foamGeo.rotateX(-Math.PI / 2);
  geometries.push(foamGeo);
  const foam = new THREE.Mesh(foamGeo, foamMat);
  foam.position.y = 0.04;
  bergRoot.add(foam);

  const emitterAnchor = new THREE.Object3D();
  emitterAnchor.position.set(0, 1.0, 1.2);
  bergRoot.add(emitterAnchor);

  const setEventProgress = (eventType: PhysicalEventType, p: number, t: number) => {
    const c = Math.max(0, Math.min(1, p));
    bergRoot.position.y = Math.sin(t * 0.62) * 0.06;
    bergRoot.rotation.z = Math.cos(t * 0.5) * 0.015;
    if (eventType === 'impact_jolt' && c > 0) {
      const damp = Math.exp(-c * 4.5);
      bergRoot.rotation.z += Math.sin(c * 18) * 0.05 * damp;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of textures) t.dispose();
    group.parent?.remove(group);
  };

  return {
    kind: 'iceberg_mass',
    group,
    emitterAnchor,
    setWheelRoll: () => {},
    setEventProgress,
    dispose,
  };
}

export function createActionPrefab(
  kind: ActionPrefabKind,
  texLib: PainterlyTextureLibrary,
  options?: { colorTint?: string | null; customSvgTexture?: THREE.CanvasTexture | null }
): ActionPrefabHandle {
  switch (kind) {
    case 'steam_train':
      return buildSteamTrain(texLib, options?.colorTint);
    case 'buckling_rail_track':
      return buildBucklingRailTrack(texLib);
    case 'wooden_door_frame':
      return buildWoodenDoorFrame(texLib, options?.colorTint);
    case 'sailing_ship':
      return buildSailingShip(texLib, options?.colorTint);
    case 'ocean_liner':
      return buildOceanLiner(texLib, options?.colorTint);
    case 'iceberg_mass':
      return buildIcebergMass(options?.colorTint);
    case 'retro_car':
      return buildRetroCar(texLib, options?.colorTint);
    case 'rocket_craft':
      return buildRocketCraft(texLib, options?.colorTint);
    case 'animated_clock_dial':
      return buildAnimatedClockDial();
    case 'custom_svg_actor':
    default:
      return buildCustomSvgActor(options?.customSvgTexture ?? null);
  }
}
