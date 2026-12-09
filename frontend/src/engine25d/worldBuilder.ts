import * as THREE from 'three';
import { PainterlyTextureLibrary } from './painterlyTextures';

/**
 * 3D Layered World Builder — Golden-Hour Canyon Railroad Construction Site
 *
 * Builds genuine multi-piece 3D geometry (never flat boxes or plastic primitives):
 * - Sculpted canyon floor & raised railway gravel embankment
 * - Curving 3D wooden sleepers, iron tie-plates, and twin beveled steel I-rails
 * - Multi-piece 3D wooden trestle bridge piers with diagonal X-bracing & cap beams
 * - Multi-layered terraced red-rock canyon walls, monoliths, and boulders
 * - Hero glowing practical railway lantern on braced timber post near Character A
 * - Foreground framing props (3D-battened supply crates & weathered timber beam)
 *   positioned near the camera lens edge for dramatic parallax
 * - Painterly sunset sky dome + sunlit floating canyon dust motes
 */

export interface CanyonWorldHandle {
  group: THREE.Group;
  lanternLightPos: THREE.Vector3;
  engineerAnchor: THREE.Vector3;
  bossAnchor: THREE.Vector3;
  updateForTime: (timeSec: number) => void;
  dispose: () => void;
}

/** Centerline X offset of the curving canyon railway track as a function of Z. */
export function getTrackCenterX(z: number): number {
  return Math.sin(z * 0.085) * 0.95 - (z - 2.0) * 0.04;
}

/** Exact deterministic ground elevation for placing tracks, props, and character feet flush. */
export function getGroundHeight(x: number, z: number): number {
  const trackX = getTrackCenterX(z);
  const distFromTrack = Math.abs(x - trackX);
  // Flat raised gravel rail bed & engineer/boss work shoulder so feet plant solidly beside rails
  if (distFromTrack < 1.85) {
    return 0.14;
  }
  const shoulder = Math.min(1.0, (distFromTrack - 1.85) / 1.5);
  const ditch = 0.14 - shoulder * 0.22;
  const canyonRise = Math.max(0, distFromTrack - 4.2) * 0.42;
  const undulation = Math.sin(x * 0.55 + z * 0.35) * 0.05;
  return ditch + canyonRise + undulation;
}

function seededRand(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

/**
 * Creates a smooth sculpted painterly canyon rock formation using an INDEXED SphereGeometry
 * so `computeVertexNormals()` produces true silky smooth vertex normals (unlike non-indexed
 * IcosahedronGeometry which produces hard per-triangle creases) with zero low-poly faceting!
 */
function createSculptedRockGeometry(
  radiusX: number,
  radiusY: number,
  radiusZ: number,
  seed: number,
  segments = 28
): THREE.BufferGeometry {
  const rand = seededRand(seed);
  const wSeg = segments;
  const hSeg = Math.max(14, Math.round(segments * 0.72));
  const geo = new THREE.SphereGeometry(1.0, wSeg, hSeg);
  const pos = geo.attributes.position;
  const v = new THREE.Vector3();

  const p1 = rand() * Math.PI * 2;
  const p2 = rand() * Math.PI * 2;
  const p3 = rand() * Math.PI * 2;

  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i);
    // Purely continuous 3D spatial waves of (v.x, v.y, v.z) so the UV seam stays 100% watertight
    const strata =
      Math.sin(v.y * 6.4 + p1) * 0.075 +
      Math.sin(v.y * 12.5 + p2) * 0.025 +
      Math.cos(v.x * 2.8 + v.z * 2.5 + p3) * 0.09 +
      Math.sin(v.x * 4.2 - v.z * 3.6 + v.y * 2.0 + p1) * 0.045;
    // Softly beveled flat mesa top & grounded wider base skirt
    const flatTop = v.y > 0.55 ? 1.0 - (v.y - 0.55) * 0.34 : 1.0;
    const baseWide = v.y < -0.25 ? 1.0 + (-0.25 - v.y) * 0.32 : 1.0;
    const n = (1.0 + strata) * baseWide;
    pos.setXYZ(
      i,
      v.x * radiusX * n,
      v.y * radiusY * flatTop * (1.0 + strata * 0.22),
      v.z * radiusZ * n
    );
  }
  geo.computeVertexNormals();
  return geo;
}

/**
 * Builds a genuine multi-piece wooden supply crate (inner box + 12 perimeter battens + diagonal cross-braces).
 */
function buildWoodenCrate(
  size: number,
  crateMat: THREE.Material,
  frameMat: THREE.Material,
  geometries: THREE.BufferGeometry[]
): THREE.Group {
  const crate = new THREE.Group();
  const coreGeo = new THREE.BoxGeometry(size * 0.9, size * 0.9, size * 0.9);
  geometries.push(coreGeo);
  const core = new THREE.Mesh(coreGeo, crateMat);
  core.castShadow = true;
  core.receiveShadow = true;
  crate.add(core);

  const b = size * 0.11;
  const h = size * 0.5;
  const edgeGeoX = new THREE.BoxGeometry(size, b, b);
  const edgeGeoY = new THREE.BoxGeometry(b, size, b);
  const edgeGeoZ = new THREE.BoxGeometry(b, b, size);
  const diagGeo = new THREE.BoxGeometry(size * 1.12, b * 0.72, b * 0.55);
  geometries.push(edgeGeoX, edgeGeoY, edgeGeoZ, diagGeo);

  for (const sy of [-1, 1]) {
    for (const sz of [-1, 1]) {
      const m = new THREE.Mesh(edgeGeoX, frameMat);
      m.position.set(0, sy * (h - b / 2), sz * (h - b / 2));
      m.castShadow = true;
      m.receiveShadow = true;
      crate.add(m);
    }
  }
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      const m = new THREE.Mesh(edgeGeoY, frameMat);
      m.position.set(sx * (h - b / 2), 0, sz * (h - b / 2));
      m.castShadow = true;
      m.receiveShadow = true;
      crate.add(m);
    }
  }
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      const m = new THREE.Mesh(edgeGeoZ, frameMat);
      m.position.set(sx * (h - b / 2), sy * (h - b / 2), 0);
      m.castShadow = true;
      m.receiveShadow = true;
      crate.add(m);
    }
  }

  // Diagonal front & back braces for crisp 3D silhouette
  for (const sz of [-1, 1]) {
    const diag = new THREE.Mesh(diagGeo, frameMat);
    diag.position.set(0, 0, sz * (h - b * 0.35));
    diag.rotation.z = sz * (Math.PI / 4);
    diag.castShadow = true;
    crate.add(diag);
  }

  return crate;
}

/**
 * Builds a multi-piece wooden barrel with stave body & 3 forged iron hoops.
 */
function buildWoodenBarrel(
  timberMat: THREE.Material,
  ironMat: THREE.Material,
  geometries: THREE.BufferGeometry[]
): THREE.Group {
  const g = new THREE.Group();
  const bodyGeo = new THREE.CylinderGeometry(0.32, 0.31, 0.88, 14);
  const rimGeo = new THREE.TorusGeometry(0.325, 0.024, 6, 16);
  geometries.push(bodyGeo, rimGeo);

  const body = new THREE.Mesh(bodyGeo, timberMat);
  body.position.y = 0.44;
  body.castShadow = true;
  body.receiveShadow = true;
  g.add(body);

  for (const hy of [0.14, 0.44, 0.74]) {
    const hoop = new THREE.Mesh(rimGeo, ironMat);
    hoop.rotation.x = Math.PI / 2;
    hoop.position.y = hy;
    hoop.castShadow = true;
    g.add(hoop);
  }
  return g;
}

/**
 * Builds a real 3D railway lantern hanging from a braced wooden bracket post.
 */
function buildLanternPost(
  timberMat: THREE.Material,
  ironMat: THREE.Material,
  geometries: THREE.BufferGeometry[],
  materials: THREE.Material[],
  textures: THREE.Texture[]
): { group: THREE.Group; localLightOffset: THREE.Vector3; glowSprite: THREE.Sprite } {
  const g = new THREE.Group();

  // Main sturdy vertical timber post
  const postGeo = new THREE.CylinderGeometry(0.085, 0.105, 2.55, 8);
  const armGeo = new THREE.BoxGeometry(0.75, 0.095, 0.095);
  const braceGeo = new THREE.BoxGeometry(0.55, 0.075, 0.075);
  const capGeo = new THREE.ConeGeometry(0.18, 0.15, 8);
  const baseGeo = new THREE.CylinderGeometry(0.13, 0.15, 0.08, 8);
  const glassGeo = new THREE.CylinderGeometry(0.095, 0.085, 0.25, 10);
  const cageBarGeo = new THREE.CylinderGeometry(0.011, 0.011, 0.28, 5);
  const hookGeo = new THREE.CylinderGeometry(0.014, 0.014, 0.16, 6);
  geometries.push(postGeo, armGeo, braceGeo, capGeo, baseGeo, glassGeo, cageBarGeo, hookGeo);

  const post = new THREE.Mesh(postGeo, timberMat);
  post.position.y = 1.275;
  post.castShadow = true;
  post.receiveShadow = true;
  g.add(post);

  const arm = new THREE.Mesh(armGeo, timberMat);
  arm.position.set(0.3, 2.42, 0);
  arm.castShadow = true;
  g.add(arm);

  const brace = new THREE.Mesh(braceGeo, timberMat);
  brace.position.set(0.22, 2.18, 0);
  brace.rotation.z = Math.PI / 4;
  brace.castShadow = true;
  g.add(brace);

  // Hanging lantern assembly at end of arm (x = 0.58, y = 2.08)
  const lanternX = 0.58;
  const lanternY = 2.08;

  const hook = new THREE.Mesh(hookGeo, ironMat);
  hook.position.set(lanternX, lanternY + 0.26, 0);
  g.add(hook);

  const cap = new THREE.Mesh(capGeo, ironMat);
  cap.position.set(lanternX, lanternY + 0.15, 0);
  cap.castShadow = true;
  g.add(cap);

  const base = new THREE.Mesh(baseGeo, ironMat);
  base.position.set(lanternX, lanternY - 0.15, 0);
  base.castShadow = true;
  g.add(base);

  // Painted glowing incandescent lantern glass texture (hot white-gold flame core -> honey amber rims)
  const glassCanvas = document.createElement('canvas');
  glassCanvas.width = 128;
  glassCanvas.height = 128;
  const gctx = glassCanvas.getContext('2d')!;
  const gGrad = gctx.createLinearGradient(0, 0, 0, 128);
  gGrad.addColorStop(0.0, '#D46828');
  gGrad.addColorStop(0.25, '#FFBA54');
  gGrad.addColorStop(0.5, '#FFF8D6');
  gGrad.addColorStop(0.75, '#FFB44A');
  gGrad.addColorStop(1.0, '#C85A22');
  gctx.fillStyle = gGrad;
  gctx.fillRect(0, 0, 128, 128);
  // Bright flickering flame core highlight
  const flameGrad = gctx.createRadialGradient(64, 62, 6, 64, 62, 48);
  flameGrad.addColorStop(0.0, 'rgba(255, 255, 245, 0.98)');
  flameGrad.addColorStop(0.5, 'rgba(255, 232, 152, 0.55)');
  flameGrad.addColorStop(1.0, 'rgba(255, 170, 68, 0.0)');
  gctx.fillStyle = flameGrad;
  gctx.fillRect(0, 0, 128, 128);
  const glassTex = new THREE.CanvasTexture(glassCanvas);
  glassTex.colorSpace = THREE.SRGBColorSpace;
  textures.push(glassTex);

  const glassMat = new THREE.MeshBasicMaterial({ map: glassTex });
  materials.push(glassMat);
  const glass = new THREE.Mesh(glassGeo, glassMat);
  glass.position.set(lanternX, lanternY, 0);
  g.add(glass);

  // 4 cage guard bars around glowing glass
  for (let i = 0; i < 4; i++) {
    const ang = (i * Math.PI) / 2 + Math.PI / 4;
    const bar = new THREE.Mesh(cageBarGeo, ironMat);
    bar.position.set(
      lanternX + Math.cos(ang) * 0.115,
      lanternY,
      Math.sin(ang) * 0.115
    );
    g.add(bar);
  }

  // Dual layered additive radial glow sprites:
  // (a) Intense hot inner bulb bloom wrapping over the lantern cage
  // (b) Wide soft golden-amber atmospheric aura radiating into the twilight canyon air
  const haloCanvas = document.createElement('canvas');
  haloCanvas.width = 256;
  haloCanvas.height = 256;
  const hctx = haloCanvas.getContext('2d')!;
  const grad = hctx.createRadialGradient(128, 128, 6, 128, 128, 124);
  grad.addColorStop(0.0, 'rgba(255, 252, 224, 0.98)');
  grad.addColorStop(0.18, 'rgba(255, 214, 120, 0.78)');
  grad.addColorStop(0.45, 'rgba(255, 156, 62, 0.36)');
  grad.addColorStop(0.75, 'rgba(255, 114, 42, 0.12)');
  grad.addColorStop(1.0, 'rgba(255, 100, 36, 0.0)');
  hctx.fillStyle = grad;
  hctx.fillRect(0, 0, 256, 256);
  const haloTex = new THREE.CanvasTexture(haloCanvas);
  haloTex.colorSpace = THREE.SRGBColorSpace;
  textures.push(haloTex);

  const innerBloomMat = new THREE.SpriteMaterial({
    map: haloTex,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    depthTest: false,
    transparent: true,
    opacity: 0.92,
  });
  const outerAuraMat = new THREE.SpriteMaterial({
    map: haloTex,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    depthTest: true,
    transparent: true,
    opacity: 0.65,
  });
  materials.push(innerBloomMat, outerAuraMat);

  const glowSprite = new THREE.Sprite(innerBloomMat);
  glowSprite.position.set(lanternX, lanternY, 0);
  glowSprite.scale.set(0.95, 0.95, 1);
  glowSprite.renderOrder = 10;
  g.add(glowSprite);

  const auraSprite = new THREE.Sprite(outerAuraMat);
  auraSprite.position.set(lanternX, lanternY, 0);
  auraSprite.scale.set(2.45, 2.45, 1);
  auraSprite.renderOrder = 9;
  g.add(auraSprite);

  return {
    group: g,
    localLightOffset: new THREE.Vector3(lanternX, lanternY, 0),
    glowSprite,
  };
}

/**
 * Builds a multi-piece wooden railroad trestle bridge bent (cylindrical vertical timber piles,
 * horizontal cap beam, diagonal X-bracing, and bolted iron gusset plates).
 */
function buildTrestleBent(
  height: number,
  width: number,
  timberMat: THREE.Material,
  ironMat: THREE.Material,
  geometries: THREE.BufferGeometry[]
): THREE.Group {
  const bent = new THREE.Group();
  const postGeo = new THREE.CylinderGeometry(0.14, 0.17, height, 8);
  const capGeo = new THREE.BoxGeometry(width + 0.8, 0.28, 0.32);
  const crossLen = Math.hypot(width * 0.88, height * 0.72);
  const crossGeo = new THREE.BoxGeometry(crossLen, 0.14, 0.14);
  const plateGeo = new THREE.BoxGeometry(0.32, 0.32, 0.36);
  geometries.push(postGeo, capGeo, crossGeo, plateGeo);

  // 4 timber piles (outer ones battered outward for authentic railway trestle look)
  const xs = [-width * 0.48, -width * 0.18, width * 0.18, width * 0.48];
  xs.forEach((px, idx) => {
    const post = new THREE.Mesh(postGeo, timberMat);
    post.position.set(px, -height * 0.5, 0);
    if (idx === 0) post.rotation.z = -0.11;
    if (idx === 3) post.rotation.z = 0.11;
    post.castShadow = true;
    post.receiveShadow = true;
    bent.add(post);
  });

  // Heavy horizontal cap beam
  const cap = new THREE.Mesh(capGeo, timberMat);
  cap.position.set(0, 0, 0);
  cap.castShadow = true;
  cap.receiveShadow = true;
  bent.add(cap);

  // Diagonal X-bracing timbers
  const diagAngle = Math.atan2(height * 0.72, width * 0.88);
  for (const sgn of [-1, 1]) {
    const brace = new THREE.Mesh(crossGeo, timberMat);
    brace.position.set(0, -height * 0.46, sgn * 0.14);
    brace.rotation.z = sgn * diagAngle;
    brace.castShadow = true;
    bent.add(brace);
  }

  // Iron bolted gusset plates at joints
  for (const gx of [-width * 0.36, width * 0.36]) {
    const plate = new THREE.Mesh(plateGeo, ironMat);
    plate.position.set(gx, -0.02, 0);
    bent.add(plate);
  }

  return bent;
}

export function buildCanyonRailroadWorld(
  scene: THREE.Scene,
  texLib: PainterlyTextureLibrary
): CanyonWorldHandle {
  const group = new THREE.Group();
  group.name = 'CanyonRailroadWorld';

  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const extraTextures: THREE.Texture[] = [];

  // Painterly texture sets
  const timberTex = texLib.createTimberTexturePair(1, 1, 101);
  const darkTimberTex = texLib.createTimberTexturePair(1, 2, 177);
  const rockTex = texLib.createCanyonRockTexturePair(2, 2, 202);
  const rockFarTex = texLib.createCanyonRockTexturePair(3, 2, 289);
  const groundTex = texLib.createGroundTexturePair(8, 16, 303);
  const steelTex = texLib.createSteelMetalTexturePair(1, 4, 404);
  const crateTex = texLib.createCrateTexturePair(505);
  const skyTex = texLib.createSunsetSkyTexture(606);

  const timberMat = new THREE.MeshStandardMaterial({
    map: timberTex.map,
    bumpMap: timberTex.bumpMap,
    bumpScale: 0.04,
    roughnessMap: timberTex.roughnessMap,
    roughness: 0.85,
    metalness: 0.04,
  });
  const darkTimberMat = new THREE.MeshStandardMaterial({
    map: darkTimberTex.map,
    bumpMap: darkTimberTex.bumpMap,
    bumpScale: 0.05,
    color: new THREE.Color(0xc9a89a),
    roughness: 0.9,
    metalness: 0.04,
  });
  const crateMat = new THREE.MeshStandardMaterial({
    map: crateTex.map,
    bumpMap: crateTex.bumpMap,
    bumpScale: 0.035,
    roughness: 0.84,
    metalness: 0.03,
  });
  // Smooth-shaded painterly canyon rock materials (ZERO flatShading low-poly faceting!)
  const rockMat = new THREE.MeshStandardMaterial({
    map: rockTex.map,
    bumpMap: rockTex.bumpMap,
    bumpScale: 0.18,
    roughness: 0.9,
    metalness: 0.02,
    flatShading: false,
  });
  const rockFarMat = new THREE.MeshStandardMaterial({
    map: rockFarTex.map,
    bumpMap: rockFarTex.bumpMap,
    bumpScale: 0.12,
    color: new THREE.Color(0xc88d94),
    roughness: 0.94,
    metalness: 0.0,
    flatShading: false,
  });
  const groundMat = new THREE.MeshStandardMaterial({
    map: groundTex.map,
    bumpMap: groundTex.bumpMap,
    bumpScale: 0.08,
    roughness: 0.94,
    metalness: 0.02,
  });
  const steelMat = new THREE.MeshStandardMaterial({
    map: steelTex.map,
    bumpMap: steelTex.bumpMap,
    bumpScale: 0.03,
    roughness: 0.42,
    metalness: 0.68,
  });
  const brassBoltMat = new THREE.MeshStandardMaterial({
    color: 0xe6b562,
    roughness: 0.35,
    metalness: 0.78,
  });
  const skyMat = new THREE.MeshBasicMaterial({
    map: skyTex,
    side: THREE.BackSide,
    fog: false,
    depthWrite: false,
  });

  materials.push(
    timberMat,
    darkTimberMat,
    crateMat,
    rockMat,
    rockFarMat,
    groundMat,
    steelMat,
    brassBoltMat,
    skyMat
  );

  // 1. Painterly Sunset Sky Dome
  const skyGeo = new THREE.SphereGeometry(68, 32, 20);
  geometries.push(skyGeo);
  const skyDome = new THREE.Mesh(skyGeo, skyMat);
  skyDome.rotation.y = Math.PI * 0.5; // Orient sun glow directly down the canyon vista (-Z)
  group.add(skyDome);

  // 2. Sculpted Canyon Ground & Raised Rail Embankment
  const groundGeo = new THREE.PlaneGeometry(46, 62, 54, 72);
  groundGeo.rotateX(-Math.PI / 2);
  const gPos = groundGeo.attributes.position;
  for (let i = 0; i < gPos.count; i++) {
    const gx = gPos.getX(i);
    const gz = gPos.getZ(i) - 8; // Shift terrain range toward canyon vista
    gPos.setZ(i, gz);
    // Drop canyon chasm smoothly under the trestle bridge beyond z = -6.5
    let gy = getGroundHeight(gx, gz);
    if (gz < -6.2) {
      const chasmDrop = Math.min(1.0, (-6.2 - gz) / 5.5);
      const centerFactor = Math.max(0, 1.0 - Math.abs(gx - getTrackCenterX(gz)) / 6.5);
      gy -= chasmDrop * centerFactor * 5.2;
    }
    gPos.setY(i, gy);
  }
  groundGeo.computeVertexNormals();
  geometries.push(groundGeo);
  const groundMesh = new THREE.Mesh(groundGeo, groundMat);
  groundMesh.receiveShadow = true;
  group.add(groundMesh);

  // 3. Real 3D Railroad Track: Wooden Sleepers + Iron Tie-Plates + Twin Beveled Steel I-Rails
  const sleeperGeo = new THREE.BoxGeometry(2.15, 0.14, 0.24);
  const plateGeo = new THREE.BoxGeometry(0.24, 0.03, 0.22);
  geometries.push(sleeperGeo, plateGeo);
  const trackRand = seededRand(881);

  const railGaugeHalf = 0.68;
  const leftRailPts: THREE.Vector3[] = [];
  const rightRailPts: THREE.Vector3[] = [];

  for (let z = 11.0; z >= -23.0; z -= 0.72) {
    const cx = getTrackCenterX(z);
    const dx = getTrackCenterX(z - 0.5) - getTrackCenterX(z + 0.5);
    const yaw = Math.atan2(dx, -1.0);
    const trackY = 0.14;

    const tie = new THREE.Mesh(sleeperGeo, darkTimberMat);
    tie.position.set(cx + (trackRand() - 0.5) * 0.04, trackY + 0.06, z);
    tie.rotation.y = yaw + (trackRand() - 0.5) * 0.035;
    tie.rotation.z = (trackRand() - 0.5) * 0.015;
    tie.castShadow = true;
    tie.receiveShadow = true;
    group.add(tie);

    // Iron tie-plates under each rail
    for (const side of [-1, 1]) {
      const plate = new THREE.Mesh(plateGeo, steelMat);
      plate.position.set(
        cx + Math.cos(yaw) * side * railGaugeHalf,
        trackY + 0.14,
        z - Math.sin(yaw) * side * railGaugeHalf
      );
      plate.rotation.y = yaw;
      group.add(plate);
    }

    leftRailPts.push(new THREE.Vector3(cx - railGaugeHalf, trackY + 0.18, z));
    rightRailPts.push(new THREE.Vector3(cx + railGaugeHalf, trackY + 0.18, z));
  }

  // Build real beveled multi-part steel I-rails (base flange + raised railhead tube) along spline curves
  for (const pts of [leftRailPts, rightRailPts]) {
    const curve = new THREE.CatmullRomCurve3(pts);
    const baseGeo = new THREE.TubeGeometry(curve, 76, 0.062, 6, false);
    const headCurve = new THREE.CatmullRomCurve3(
      pts.map((p) => new THREE.Vector3(p.x, p.y + 0.075, p.z))
    );
    const headGeo = new THREE.TubeGeometry(headCurve, 76, 0.048, 6, false);
    geometries.push(baseGeo, headGeo);

    const baseRail = new THREE.Mesh(baseGeo, steelMat);
    baseRail.scale.set(1.25, 0.6, 1.0);
    baseRail.castShadow = true;
    baseRail.receiveShadow = true;
    group.add(baseRail);

    const headRail = new THREE.Mesh(headGeo, steelMat);
    headRail.castShadow = true;
    headRail.receiveShadow = true;
    group.add(headRail);
  }

  // Hero storytelling detail: loosened gleaming iron rail splice plate near Character A
  const spliceGeo = new THREE.BoxGeometry(0.12, 0.09, 0.44);
  const boltGeo = new THREE.CylinderGeometry(0.025, 0.025, 0.16, 6);
  geometries.push(spliceGeo, boltGeo);
  const spliceZ = 1.65;
  const spliceX = getTrackCenterX(spliceZ) - railGaugeHalf - 0.07;
  const spliceMesh = new THREE.Mesh(spliceGeo, brassBoltMat);
  spliceMesh.position.set(spliceX, 0.34, spliceZ);
  spliceMesh.rotation.z = 0.28; // Visibly tilted loose!
  group.add(spliceMesh);

  // 4. Multi-Story Wooden Trestle Bridge Piers Spanning the Canyon Chasm (z = -6.5..-22)
  const stringerGeo = new THREE.BoxGeometry(0.32, 0.38, 16.5);
  geometries.push(stringerGeo);
  for (const sx of [-0.72, 0.72]) {
    const stringer = new THREE.Mesh(stringerGeo, timberMat);
    stringer.position.set(getTrackCenterX(-14) + sx, -0.05, -14.2);
    stringer.castShadow = true;
    stringer.receiveShadow = true;
    group.add(stringer);
  }

  for (const bz of [-6.8, -10.5, -14.2, -17.9, -21.6]) {
    const bent = buildTrestleBent(5.8, 3.2, timberMat, steelMat, geometries);
    bent.position.set(getTrackCenterX(bz), -0.18, bz);
    group.add(bent);
  }

  // Tall trestle wooden handrail safety posts along the bridge edge for rich silhouette against sunset
  const railPostGeo = new THREE.BoxGeometry(0.11, 1.15, 0.11);
  const railBarGeo = new THREE.BoxGeometry(0.08, 0.08, 16.0);
  geometries.push(railPostGeo, railBarGeo);
  for (const side of [-1.42, 1.42]) {
    for (let pz = -6.5; pz >= -21.5; pz -= 2.5) {
      const rp = new THREE.Mesh(railPostGeo, darkTimberMat);
      rp.position.set(getTrackCenterX(pz) + side, 0.65, pz);
      rp.castShadow = true;
      group.add(rp);
    }
    const bar = new THREE.Mesh(railBarGeo, timberMat);
    bar.position.set(getTrackCenterX(-14) + side, 1.08, -14.0);
    bar.castShadow = true;
    group.add(bar);
  }

  // 5. Layered Multi-Piece 3D Red-Rock Canyon Walls, Buttes & Boulders
  // Spaced cleanly to reveal the painted golden-hour sunset sky & 3D wooden trestle bridge vista!
  const canyonSpecs: Array<{
    pos: [number, number, number];
    scale: [number, number, number];
    rotY: number;
    far?: boolean;
    seed: number;
  }> = [
    // Left canyon cliff wall (foreground -> deep canyon)
    { pos: [-7.2, 2.1, 4.2], scale: [2.7, 3.3, 3.2], rotY: 0.4, seed: 11 },
    { pos: [-8.4, 3.6, -1.6], scale: [3.4, 4.9, 4.0], rotY: 1.1, seed: 12 },
    { pos: [-9.2, 4.8, -9.0], scale: [4.0, 6.2, 4.8], rotY: 2.0, seed: 13 },
    { pos: [-11.0, 6.2, -18.5], scale: [5.2, 8.0, 5.8], rotY: 0.8, far: true, seed: 14 },
    // Right canyon cliff wall (foreground -> deep canyon)
    { pos: [7.6, 2.3, 4.6], scale: [2.8, 3.5, 3.2], rotY: -0.6, seed: 21 },
    { pos: [8.4, 3.8, -2.2], scale: [3.5, 5.2, 4.4], rotY: -1.4, seed: 22 },
    { pos: [9.6, 5.2, -10.5], scale: [4.4, 6.8, 5.2], rotY: 0.5, seed: 23 },
    { pos: [11.6, 6.8, -19.5], scale: [5.6, 8.6, 6.2], rotY: 1.8, far: true, seed: 24 },
    // Towering distant cathedral canyon spires framing the golden sunset horizon
    { pos: [-11.8, 7.6, -32.0], scale: [6.8, 10.5, 5.8], rotY: 0.3, far: true, seed: 31 },
    { pos: [12.2, 8.2, -33.5], scale: [7.4, 11.2, 6.2], rotY: -0.9, far: true, seed: 32 },
    { pos: [1.4, 3.8, -42.0], scale: [6.6, 5.4, 4.2], rotY: 0.2, far: true, seed: 33 },
    // Midground & foreground rocky outcrops & boulders flanking the rail embankment
    { pos: [-3.4, 0.35, 0.8], scale: [0.95, 0.65, 1.1], rotY: 0.9, seed: 41 },
    { pos: [3.35, 0.42, 0.2], scale: [1.15, 0.78, 1.05], rotY: -0.5, seed: 42 },
    { pos: [-3.8, 0.55, -4.4], scale: [1.45, 1.05, 1.3], rotY: 1.4, seed: 43 },
    { pos: [3.85, 0.6, -4.8], scale: [1.55, 1.1, 1.4], rotY: -1.1, seed: 44 },
    { pos: [-2.9, 0.22, 4.8], scale: [0.75, 0.48, 0.85], rotY: 0.2, seed: 45 },
  ];

  for (const spec of canyonSpecs) {
    const geo = createSculptedRockGeometry(
      spec.scale[0],
      spec.scale[1],
      spec.scale[2],
      spec.seed,
      spec.far ? 22 : 30
    );
    geometries.push(geo);
    const rock = new THREE.Mesh(geo, spec.far ? rockFarMat : rockMat);
    rock.position.set(...spec.pos);
    rock.rotation.y = spec.rotY;
    rock.castShadow = !spec.far;
    rock.receiveShadow = true;
    group.add(rock);
  }

  // 6. Hero Practical Glowing Railway Lantern on Timber Post beside Character A
  const lanternBuild = buildLanternPost(timberMat, steelMat, geometries, materials, extraTextures);
  const lanternBasePos = new THREE.Vector3(-2.12, getGroundHeight(-2.12, 2.55), 2.55);
  lanternBuild.group.position.copy(lanternBasePos);
  lanternBuild.group.rotation.y = 0.24; // Arm reaches warmly toward Character A's face!
  group.add(lanternBuild.group);

  // Compute exact world position of the glowing lantern core for the PointLight
  lanternBuild.group.updateMatrixWorld(true);
  const lanternLightPos = lanternBuild.localLightOffset
    .clone()
    .applyMatrix4(lanternBuild.group.matrixWorld);

  // 7. Foreground Lens-Edge Framing Props (Strong 3D depth parallax as camera glides in Beat 1!)
  // Left foreground stacked weathered crates positioned so their 3D silhouette frames left edge at t=0..2.2s
  const fgCrateA = buildWoodenCrate(0.95, crateMat, darkTimberMat, geometries);
  fgCrateA.position.set(-1.38, getGroundHeight(-1.38, 4.95) + 0.47, 4.95);
  fgCrateA.rotation.y = 0.34;
  group.add(fgCrateA);

  const fgCrateB = buildWoodenCrate(0.68, crateMat, timberMat, geometries);
  fgCrateB.position.set(-1.32, getGroundHeight(-1.38, 4.95) + 1.28, 4.92);
  fgCrateB.rotation.y = -0.22;
  group.add(fgCrateB);

  // Right foreground weathered timber post + angled brace + barrel near camera entry lens edge
  const fgBeamGeo = new THREE.BoxGeometry(0.24, 2.85, 0.24);
  geometries.push(fgBeamGeo);
  const fgBeam = new THREE.Mesh(fgBeamGeo, darkTimberMat);
  fgBeam.position.set(1.62, getGroundHeight(1.62, 5.15) + 1.22, 5.15);
  fgBeam.rotation.z = 0.07;
  fgBeam.rotation.y = -0.35;
  fgBeam.castShadow = true;
  fgBeam.receiveShadow = true;
  group.add(fgBeam);

  const fgBarrel = buildWoodenBarrel(timberMat, steelMat, geometries);
  fgBarrel.position.set(1.38, getGroundHeight(1.38, 4.65), 4.65);
  group.add(fgBarrel);

  // 8. Midground Construction Site Props (framing Character B & canyon depth)
  const mgCrate = buildWoodenCrate(0.85, crateMat, darkTimberMat, geometries);
  mgCrate.position.set(2.15, getGroundHeight(2.15, -2.35) + 0.42, -2.35);
  mgCrate.rotation.y = -0.45;
  group.add(mgCrate);

  const mgBarrel = buildWoodenBarrel(timberMat, steelMat, geometries);
  mgBarrel.position.set(-1.85, getGroundHeight(-1.85, -2.1), -2.1);
  group.add(mgBarrel);

  // Stacked spare timber sleepers beside Character B
  const spareTieGeo = new THREE.BoxGeometry(1.75, 0.16, 0.22);
  geometries.push(spareTieGeo);
  for (let row = 0; row < 3; row++) {
    for (let col = 0; col < 2; col++) {
      const st = new THREE.Mesh(spareTieGeo, timberMat);
      st.position.set(
        2.35 + col * 0.26,
        getGroundHeight(2.35, -0.4) + 0.08 + row * 0.16,
        -0.35 + (row % 2) * 0.06
      );
      st.rotation.y = 1.48;
      st.castShadow = true;
      st.receiveShadow = true;
      group.add(st);
    }
  }

  // Classic railway signal semaphore pole silhouetted against the golden canyon sky
  const semPoleGeo = new THREE.CylinderGeometry(0.065, 0.095, 5.4, 8);
  const semBladeGeo = new THREE.BoxGeometry(1.15, 0.24, 0.06);
  geometries.push(semPoleGeo, semBladeGeo);
  const semPole = new THREE.Mesh(semPoleGeo, darkTimberMat);
  semPole.position.set(-2.35, 2.5, -5.6);
  semPole.castShadow = true;
  group.add(semPole);

  const semBladeMat = new THREE.MeshStandardMaterial({
    color: 0xd9483b,
    roughness: 0.7,
    metalness: 0.1,
  });
  materials.push(semBladeMat);
  const semBlade = new THREE.Mesh(semBladeGeo, semBladeMat);
  semBlade.position.set(-1.85, 4.7, -5.6);
  semBlade.rotation.z = 0.22;
  group.add(semBlade);

  // 9. Floating Golden Sunset Dust Motes (soft circular bokeh texture — never hard pixel squares!)
  const moteCanvas = document.createElement('canvas');
  moteCanvas.width = 64;
  moteCanvas.height = 64;
  const mctx = moteCanvas.getContext('2d')!;
  const mgrad = mctx.createRadialGradient(32, 32, 2, 32, 32, 30);
  mgrad.addColorStop(0.0, 'rgba(255, 240, 190, 0.95)');
  mgrad.addColorStop(0.35, 'rgba(255, 200, 120, 0.45)');
  mgrad.addColorStop(1.0, 'rgba(255, 180, 100, 0.0)');
  mctx.fillStyle = mgrad;
  mctx.fillRect(0, 0, 64, 64);
  const moteTex = new THREE.CanvasTexture(moteCanvas);
  moteTex.colorSpace = THREE.SRGBColorSpace;
  extraTextures.push(moteTex);

  const moteCount = 65;
  const motePositions = new Float32Array(moteCount * 3);
  const moteBase = new Float32Array(moteCount * 3);
  const moteRand = seededRand(909);
  for (let i = 0; i < moteCount; i++) {
    const mx = (moteRand() - 0.5) * 9.5;
    const my = 1.4 + moteRand() * 3.8;
    const mz = -9.5 + moteRand() * 13.5;
    motePositions[i * 3] = mx;
    motePositions[i * 3 + 1] = my;
    motePositions[i * 3 + 2] = mz;
    moteBase[i * 3] = mx;
    moteBase[i * 3 + 1] = my;
    moteBase[i * 3 + 2] = mz;
  }
  const moteGeo = new THREE.BufferGeometry();
  moteGeo.setAttribute('position', new THREE.BufferAttribute(motePositions, 3));
  geometries.push(moteGeo);

  const moteMat = new THREE.PointsMaterial({
    map: moteTex,
    color: 0xffdf99,
    size: 0.14,
    transparent: true,
    opacity: 0.55,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  materials.push(moteMat);
  const dustMotes = new THREE.Points(moteGeo, moteMat);
  group.add(dustMotes);

  scene.add(group);

  // Character world anchors: planted cleanly on the gravel work shoulders BESIDE the steel rails!
  // Track center at z=2.35 is x≈+0.17 (left rail at -0.51) -> Engineer cleanly at x=-1.04!
  const engX = -1.04;
  const engZ = 2.35;
  const engineerAnchor = new THREE.Vector3(engX, getGroundHeight(engX, engZ), engZ);

  // Track center at z=-1.55 is x≈+0.02 (right rail at +0.70) -> Boss cleanly at x=+1.18!
  const bossX = 1.18;
  const bossZ = -1.55;
  const bossAnchor = new THREE.Vector3(bossX, getGroundHeight(bossX, bossZ), bossZ);

  const updateForTime = (timeSec: number) => {
    // Gentle organic lantern bloom shimmer
    const glowScale = 1.02 + 0.06 * Math.sin(timeSec * 8.5);
    lanternBuild.glowSprite.scale.set(glowScale, glowScale, 1);

    // Subtle sunlit dust mote drift
    const attr = moteGeo.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < moteCount; i++) {
      const phase = i * 0.73;
      attr.setXYZ(
        i,
        moteBase[i * 3] + Math.sin(timeSec * 0.45 + phase) * 0.18,
        moteBase[i * 3 + 1] + Math.cos(timeSec * 0.35 + phase) * 0.11,
        moteBase[i * 3 + 2]
      );
    }
    attr.needsUpdate = true;
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of extraTextures) t.dispose();
    scene.remove(group);
  };

  return {
    group,
    lanternLightPos,
    engineerAnchor,
    bossAnchor,
    updateForTime,
    dispose,
  };
}
