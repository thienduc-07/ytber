import * as THREE from 'three';
import { PainterlyTextureLibrary } from './painterlyTextures';
import { createVolumetricLightShaft, evaluateHorrorLightFlicker } from './lightingRig';

/**
 * High-Detail Architectural Diorama Builder (`architecturalSets.ts`)
 *
 * Replaces bare boxy primitives with genuinely detailed @RicksClips3000-style
 * hand-painted 3D architectural dioramas:
 *  1. `buildColonialMansionExteriorDiorama`: 3-story French colonial Saigon mansion
 *     with recessed louvered-shutter windows, glowing attic dormer, terracotta pitched
 *     roof with eaves, arched veranda columns, wrought-iron gate, glowing streetlamps
 *     with 3D volumetric light cones, wet reflective moonlight puddles, and tree silhouettes.
 *  2. `buildEnclosedInteriorDiorama`: Fully 4-sided enclosed antique corridor / haunted
 *     room with ceiling timber beams (ZERO sky gaps!), wainscoted vintage wallpaper walls,
 *     baseboards, patterned antique Saigon tiles / planks, framed vintage portraits,
 *     heavy curtains, cobwebs, flickering brass oil sconces with volumetric glow, grounded
 *     antique console tables, recessed locked attic door or moonlight window (strictly
 *     behind characters — zero Z-bleed!), and subtle `#1A1614` ink contour edges.
 */

export interface DioramaDynamicHandles {
  flickerLights: THREE.PointLight[];
  flickerHalos: THREE.Sprite[];
  volumetricMeshes: THREE.Mesh[];
  tableAnchor: THREE.Vector3;
  update: (timeSec: number, isHorror: boolean) => void;
}

/** Adds subtle dark ink contour lines (`#1A1614`) to key 3D geometry so 3D sets match 2D cutouts. */
export function addInkContourEdges(
  mesh: THREE.Mesh,
  geometries: THREE.BufferGeometry[],
  materials: THREE.Material[],
  thresholdAngle = 34,
  opacity = 0.58
): void {
  const edgesGeo = new THREE.EdgesGeometry(mesh.geometry, thresholdAngle);
  const edgeMat = new THREE.LineBasicMaterial({
    color: 0x1a1614,
    transparent: opacity < 1,
    opacity,
  });
  geometries.push(edgesGeo);
  materials.push(edgeMat);
  const lines = new THREE.LineSegments(edgesGeo, edgeMat);
  mesh.add(lines);
}

function createHaloSpriteTexture(innerRgba: string, midRgba: string, outerRgba: string): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d')!;
  const g = ctx.createRadialGradient(64, 64, 3, 64, 64, 62);
  g.addColorStop(0.0, innerRgba);
  g.addColorStop(0.32, midRgba);
  g.addColorStop(1.0, outerRgba);
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function createWainscotWallTexture(seed: number): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  // Upper vintage aged teal-slate damask wallpaper (lifted contrast so wainscoting & motifs read clearly!)
  const wallGrad = ctx.createLinearGradient(0, 0, 0, 320);
  wallGrad.addColorStop(0, '#2B3E56');
  wallGrad.addColorStop(0.55, '#3E546E');
  wallGrad.addColorStop(1, '#31445A');
  ctx.fillStyle = wallGrad;
  ctx.fillRect(0, 0, 512, 330);

  // Subtle vertical antique wallpaper stripes & diamond damask motif
  for (let x = 0; x < 512; x += 48) {
    ctx.fillStyle = 'rgba(14, 20, 34, 0.22)';
    ctx.fillRect(x, 0, 16, 330);
    for (let y = 36; y < 310; y += 64) {
      ctx.strokeStyle = 'rgba(130, 152, 168, 0.14)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(x + 24, y - 16);
      ctx.lineTo(x + 36, y);
      ctx.lineTo(x + 24, y + 16);
      ctx.lineTo(x + 12, y);
      ctx.closePath();
      ctx.stroke();
    }
  }

  // Painted water-stain & ambient occlusion near ceiling edge
  const topAO = ctx.createLinearGradient(0, 0, 0, 82);
  topAO.addColorStop(0, 'rgba(13, 19, 38, 0.72)');
  topAO.addColorStop(1, 'rgba(13, 19, 38, 0.0)');
  ctx.fillStyle = topAO;
  ctx.fillRect(0, 0, 512, 82);

  // Carved dark timber chair rail molding
  ctx.fillStyle = '#4A2F24';
  ctx.fillRect(0, 316, 512, 22);
  ctx.fillStyle = '#1A1614';
  ctx.fillRect(0, 314, 512, 4);
  ctx.fillRect(0, 336, 512, 5);

  // Lower dark mahogany wooden wainscoting panels with recessed bevel AO
  ctx.fillStyle = '#523428';
  ctx.fillRect(0, 340, 512, 172);
  for (let px = 16; px < 500; px += 124) {
    ctx.fillStyle = '#6A4434';
    ctx.fillRect(px, 354, 100, 120);
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 5;
    ctx.strokeRect(px, 354, 100, 120);
    ctx.strokeStyle = 'rgba(255, 196, 128, 0.16)';
    ctx.lineWidth = 2;
    ctx.strokeRect(px + 6, 360, 88, 108);
  }
  // Baseboard trim + floor AO shadow
  ctx.fillStyle = '#241614';
  ctx.fillRect(0, 484, 512, 28);

  // Painterly noise tooth
  let s = seed >>> 0;
  for (let i = 0; i < 650; i++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    const nx = (s % 512);
    s = (s * 1664525 + 1013904223) >>> 0;
    const ny = (s % 512);
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255, 224, 180, 0.05)' : 'rgba(13, 19, 38, 0.14)';
    ctx.fillRect(nx, ny, 10, 4);
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.repeat.set(3, 1);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function createSaigonTileFloorTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  // Classic colonial Saigon patterned cement tiles ("gạch bông") aged in moody twilight
  ctx.fillStyle = '#2A2530';
  ctx.fillRect(0, 0, 512, 512);
  const tile = 128;
  for (let y = 0; y < 512; y += tile) {
    for (let x = 0; x < 512; x += tile) {
      const even = ((x + y) / tile) % 2 === 0;
      ctx.fillStyle = even ? '#594C42' : '#323848';
      ctx.fillRect(x + 3, y + 3, tile - 6, tile - 6);
      // Geometric vintage rosette motif inside tile
      ctx.strokeStyle = even ? 'rgba(220, 192, 148, 0.35)' : 'rgba(138, 172, 188, 0.25)';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(x + tile / 2, y + 14);
      ctx.lineTo(x + tile - 14, y + tile / 2);
      ctx.lineTo(x + tile / 2, y + tile - 14);
      ctx.lineTo(x + 14, y + tile / 2);
      ctx.closePath();
      ctx.stroke();
      // Crisp dark grout seam AO
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 5;
      ctx.strokeRect(x + 2, y + 2, tile - 4, tile - 4);
    }
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(5, 8);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function createFramedPortraitTexture(variant: number): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 320;
  const ctx = c.getContext('2d')!;

  // Aged sepia/indigo oil portrait canvas
  const g = ctx.createRadialGradient(128, 130, 18, 128, 160, 180);
  g.addColorStop(0, variant % 2 === 0 ? '#6E5A4C' : '#4E5B6C');
  g.addColorStop(1, '#1A1826');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 320);

  // Silhouette bust of antique colonial ancestor
  ctx.fillStyle = '#1E1A22';
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 5;
  ctx.beginPath();
  ctx.ellipse(128, 295, 84, 92, 0, Math.PI, 0);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#D5BC9B';
  ctx.beginPath();
  ctx.ellipse(128, 132, 42, 52, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Moody shadowed eyes
  ctx.fillStyle = '#1A1614';
  ctx.beginPath();
  ctx.arc(112, 128, 4.5, 0, Math.PI * 2);
  ctx.arc(144, 128, 4.5, 0, Math.PI * 2);
  ctx.fill();

  // Inner ornate gold painting border
  ctx.strokeStyle = '#B88940';
  ctx.lineWidth = 10;
  ctx.strokeRect(8, 8, 240, 304);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function createCobwebTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 256;
  const ctx = c.getContext('2d')!;
  ctx.clearRect(0, 0, 256, 256);
  ctx.strokeStyle = 'rgba(205, 220, 232, 0.55)';
  ctx.lineWidth = 2.4;
  // Radial spokes from top-left corner (0,0)
  for (let a = 0; a <= 6; a++) {
    const ang = (a / 6) * (Math.PI * 0.5);
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(Math.cos(ang) * 245, Math.sin(ang) * 245);
    ctx.stroke();
  }
  for (let r = 42; r <= 220; r += 36) {
    ctx.beginPath();
    for (let a = 0; a < 6; a++) {
      const a0 = (a / 6) * (Math.PI * 0.5);
      const a1 = ((a + 1) / 6) * (Math.PI * 0.5);
      const x0 = Math.cos(a0) * r;
      const y0 = Math.sin(a0) * r;
      const x1 = Math.cos(a1) * r;
      const y1 = Math.sin(a1) * r;
      const mx = (x0 + x1) * 0.44;
      const my = (y0 + y1) * 0.44;
      if (a === 0) ctx.moveTo(x0, y0);
      ctx.quadraticCurveTo(mx, my, x1, y1);
    }
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Builds a rich, detailed multi-story French Colonial Saigon Mansion exterior diorama
 * ("Nhà Chú Hỏa" 99-door style) with recessed shuttered windows, glowing attic dormer,
 * tiled pitched roof with eaves, arched veranda columns, wrought-iron gate, glowing
 * streetlamps with 3D volumetric light cones, wet reflective puddles, and tree silhouettes.
 */
export function buildColonialMansionExteriorDiorama(
  parent: THREE.Group,
  texLib: PainterlyTextureLibrary,
  geometries: THREE.BufferGeometry[],
  materials: THREE.Material[],
  textures: THREE.Texture[],
  seed: number
): DioramaDynamicHandles {
  const flickerLights: THREE.PointLight[] = [];
  const flickerHalos: THREE.Sprite[] = [];
  const volumetricMeshes: THREE.Mesh[] = [];

  const stuccoTex = texLib.createCustomMaterialTexturePair('plaster', '#C2A882', seed + 1);
  const brickTex = texLib.createCustomMaterialTexturePair('brick', '#8C4332', seed + 2);
  const woodTex = texLib.createTimberTexturePair(1, 2, seed + 3);
  const roofTex = texLib.createCustomMaterialTexturePair('brick', '#7E3024', seed + 4);

  const stuccoMat = new THREE.MeshStandardMaterial({
    map: stuccoTex.map,
    bumpMap: stuccoTex.bumpMap,
    bumpScale: 0.08,
    color: 0xc8b28c,
    roughness: 0.86,
  });
  const trimMat = new THREE.MeshStandardMaterial({
    map: stuccoTex.map,
    color: 0xe6d6b8,
    roughness: 0.78,
  });
  const brickMat = new THREE.MeshStandardMaterial({
    map: brickTex.map,
    bumpMap: brickTex.bumpMap,
    bumpScale: 0.09,
    color: 0x8f4838,
    roughness: 0.88,
  });
  const roofMat = new THREE.MeshStandardMaterial({
    map: roofTex.map,
    bumpMap: roofTex.bumpMap,
    bumpScale: 0.1,
    color: 0x7a2f26,
    roughness: 0.78,
  });
  const shutterMat = new THREE.MeshStandardMaterial({
    map: woodTex.map,
    color: 0x284e46, // Classic Indochine louvered colonial green shutters!
    roughness: 0.72,
  });
  const ironMat = new THREE.MeshStandardMaterial({
    color: 0x1b212e,
    roughness: 0.45,
    metalness: 0.72,
  });
  const darkWindowMat = new THREE.MeshStandardMaterial({
    color: 0x131d32,
    emissive: 0x1e3556,
    emissiveIntensity: 0.35,
    roughness: 0.18,
    metalness: 0.3,
  });
  const atticGlowMat = new THREE.MeshStandardMaterial({
    color: 0xffd280,
    emissive: 0xffaa38,
    emissiveIntensity: 1.12, // Warm restrained glow (never white blowout!)
    roughness: 0.24,
  });
  const warmGlassMat = new THREE.MeshStandardMaterial({
    color: 0xffd48a,
    emissive: 0xff9e3c,
    emissiveIntensity: 0.88,
    roughness: 0.24,
  });
  const puddleMat = new THREE.MeshStandardMaterial({
    color: 0x203452,
    roughness: 0.06,
    metalness: 0.65,
    transparent: true,
    opacity: 0.78,
  });
  const treeMat = new THREE.MeshStandardMaterial({
    color: 0x141d2e,
    roughness: 0.94,
  });
  materials.push(
    stuccoMat,
    trimMat,
    brickMat,
    roofMat,
    shutterMat,
    ironMat,
    darkWindowMat,
    atticGlowMat,
    warmGlassMat,
    puddleMat,
    treeMat
  );

  const mansion = new THREE.Group();
  mansion.position.set(0, 0, -8.8);
  parent.add(mansion);

  // 1. Main 3-story French Colonial Mansion Body + Side Wings
  const mainBodyGeo = new THREE.BoxGeometry(9.6, 6.4, 3.8);
  const wingGeo = new THREE.BoxGeometry(3.2, 5.4, 3.2);
  const corniceGeo = new THREE.BoxGeometry(10.2, 0.28, 4.2);
  const plinthGeo = new THREE.BoxGeometry(10.4, 0.72, 4.4);
  geometries.push(mainBodyGeo, wingGeo, corniceGeo, plinthGeo);

  const mainBody = new THREE.Mesh(mainBodyGeo, stuccoMat);
  mainBody.position.set(0, 3.4, 0);
  mainBody.castShadow = true;
  mainBody.receiveShadow = true;
  addInkContourEdges(mainBody, geometries, materials, 40, 0.42);
  mansion.add(mainBody);

  for (const wx of [-5.8, 5.8]) {
    const wing = new THREE.Mesh(wingGeo, stuccoMat);
    wing.position.set(wx, 2.7, -0.4);
    wing.castShadow = true;
    addInkContourEdges(wing, geometries, materials, 40, 0.4);
    mansion.add(wing);
  }

  const plinth = new THREE.Mesh(plinthGeo, brickMat);
  plinth.position.set(0, 0.36, 0);
  mansion.add(plinth);

  for (const cy of [3.15, 6.55]) {
    const c = new THREE.Mesh(corniceGeo, trimMat);
    c.position.set(0, cy, 0);
    addInkContourEdges(c, geometries, materials, 40, 0.45);
    mansion.add(c);
  }

  // 2. Pitched Terracotta Tiled Roof with Overhanging Eaves + Glowing Haunted Attic Dormer!
  const roofMainGeo = new THREE.ConeGeometry(7.6, 2.9, 4);
  roofMainGeo.rotateY(Math.PI / 4);
  const dormerWallGeo = new THREE.BoxGeometry(2.1, 1.85, 1.9);
  const dormerRoofGeo = new THREE.ConeGeometry(1.75, 1.05, 4);
  dormerRoofGeo.rotateY(Math.PI / 4);
  geometries.push(roofMainGeo, dormerWallGeo, dormerRoofGeo);

  const roofMain = new THREE.Mesh(roofMainGeo, roofMat);
  roofMain.position.set(0, 7.95, 0);
  roofMain.scale.set(1.08, 1.0, 0.62);
  roofMain.castShadow = true;
  addInkContourEdges(roofMain, geometries, materials, 35, 0.55);
  mansion.add(roofMain);

  const dormer = new THREE.Mesh(dormerWallGeo, stuccoMat);
  dormer.position.set(0, 7.4, 1.35);
  addInkContourEdges(dormer, geometries, materials, 35, 0.55);
  const dormerRoof = new THREE.Mesh(dormerRoofGeo, roofMat);
  dormerRoof.position.set(0, 8.75, 1.35);
  addInkContourEdges(dormerRoof, geometries, materials, 35, 0.55);
  mansion.add(dormer, dormerRoof);

  // Helper: Recessed Colonial Window with louvered wooden shutters + mullions + optional warm glow
  const frameGeo = new THREE.BoxGeometry(1.18, 1.72, 0.22);
  const glassGeo = new THREE.PlaneGeometry(0.92, 1.44);
  const shutterGeo = new THREE.BoxGeometry(0.42, 1.56, 0.08);
  const mullionVGeo = new THREE.BoxGeometry(0.055, 1.48, 0.06);
  const mullionHGeo = new THREE.BoxGeometry(0.96, 0.055, 0.06);
  const sillGeo = new THREE.BoxGeometry(1.34, 0.14, 0.34);
  geometries.push(frameGeo, glassGeo, shutterGeo, mullionVGeo, mullionHGeo, sillGeo);

  const addColonialWindow = (
    x: number,
    y: number,
    z: number,
    glow: 'attic' | 'warm' | 'dark',
    scale = 1.0
  ) => {
    const wg = new THREE.Group();
    wg.position.set(x, y, z);
    wg.scale.setScalar(scale);

    const frame = new THREE.Mesh(frameGeo, trimMat);
    addInkContourEdges(frame, geometries, materials, 35, 0.52);
    const glass = new THREE.Mesh(
      glassGeo,
      glow === 'attic' ? atticGlowMat : glow === 'warm' ? warmGlassMat : darkWindowMat
    );
    glass.position.z = 0.115;
    const mv = new THREE.Mesh(mullionVGeo, ironMat);
    mv.position.z = 0.13;
    const mh = new THREE.Mesh(mullionHGeo, ironMat);
    mh.position.z = 0.13;
    const sill = new THREE.Mesh(sillGeo, trimMat);
    sill.position.set(0, -0.86, 0.08);

    // Pair of open/ajar Indochine green louvered shutters
    const shL = new THREE.Mesh(shutterGeo, shutterMat);
    shL.position.set(-0.76, 0, 0.15);
    shL.rotation.y = 0.28;
    addInkContourEdges(shL, geometries, materials, 35, 0.5);
    const shR = new THREE.Mesh(shutterGeo, shutterMat);
    shR.position.set(0.76, 0, 0.15);
    shR.rotation.y = -0.34;
    addInkContourEdges(shR, geometries, materials, 35, 0.5);

    wg.add(frame, glass, mv, mh, sill, shL, shR);
    mansion.add(wg);
  };

  // Haunted glowing attic window (focal point of the mansion!)
  addColonialWindow(0, 7.45, 2.26, 'attic', 0.85);
  // 2nd floor recessed colonial windows (center eerie dim, left warm candlelit, right dark)
  addColonialWindow(-2.85, 4.75, 1.9, 'dark', 1.0);
  addColonialWindow(0, 4.75, 1.9, 'warm', 1.05);
  addColonialWindow(2.85, 4.75, 1.9, 'dark', 1.0);
  // Ground floor veranda windows & grand entrance doorway
  addColonialWindow(-2.85, 1.85, 1.9, 'dark', 0.95);
  addColonialWindow(2.85, 1.85, 1.9, 'dark', 0.95);

  // Volumetric warm amber light shaft streaming out from the haunted attic window!
  const atticShaft = createVolumetricLightShaft({
    origin: new THREE.Vector3(0, 7.45, -6.4),
    target: new THREE.Vector3(0.8, 1.2, -1.2),
    colorHex: 0xffb454,
    topRadius: 0.45,
    bottomRadius: 2.6,
    opacity: 0.16,
  });
  geometries.push(atticShaft.geometry);
  materials.push(atticShaft.material);
  textures.push(atticShaft.texture);
  parent.add(atticShaft.mesh);
  volumetricMeshes.push(atticShaft.mesh);

  // 3. Classical Arched Ground-Floor Veranda Columns & Balcony Railings
  const colGeo = new THREE.CylinderGeometry(0.18, 0.22, 3.0, 12);
  const archGeo = new THREE.TorusGeometry(1.15, 0.15, 8, 18, Math.PI);
  const balFloorGeo = new THREE.BoxGeometry(8.8, 0.18, 1.35);
  const balRailGeo = new THREE.BoxGeometry(8.8, 0.12, 0.12);
  geometries.push(colGeo, archGeo, balFloorGeo, balRailGeo);

  for (const cx of [-3.6, -1.2, 1.2, 3.6]) {
    const col = new THREE.Mesh(colGeo, trimMat);
    col.position.set(cx, 1.75, 2.55);
    col.castShadow = true;
    addInkContourEdges(col, geometries, materials, 38, 0.35);
    mansion.add(col);
  }
  for (const ax of [-2.4, 0, 2.4]) {
    const ar = new THREE.Mesh(archGeo, trimMat);
    ar.position.set(ax, 2.35, 2.55);
    mansion.add(ar);
  }
  const balFloor = new THREE.Mesh(balFloorGeo, trimMat);
  balFloor.position.set(0, 3.25, 2.45);
  const balRail = new THREE.Mesh(balRailGeo, ironMat);
  balRail.position.set(0, 3.92, 3.02);
  mansion.add(balFloor, balRail);

  // 4. Midground Wrought-Iron Gate, Brick Gateposts & Glowing Vintage Streetlamps + Volumetric Cones!
  const postGeo = new THREE.BoxGeometry(0.68, 2.65, 0.68);
  const capGeo = new THREE.BoxGeometry(0.84, 0.18, 0.84);
  const barGeo = new THREE.CylinderGeometry(0.025, 0.025, 2.2, 6);
  const fenceRailGeo = new THREE.BoxGeometry(2.6, 0.08, 0.08);
  const lampStemGeo = new THREE.CylinderGeometry(0.06, 0.09, 2.9, 10);
  const lampBulbGeo = new THREE.SphereGeometry(0.18, 12, 10);
  geometries.push(postGeo, capGeo, barGeo, fenceRailGeo, lampStemGeo, lampBulbGeo);

  const haloTex = createHaloSpriteTexture(
    'rgba(255, 248, 224, 0.98)',
    'rgba(255, 180, 84, 0.65)',
    'rgba(255, 140, 48, 0.0)'
  );
  textures.push(haloTex);

  for (const gx of [-1.75, 1.75]) {
    const gp = new THREE.Mesh(postGeo, brickMat);
    gp.position.set(gx, 1.32, -1.85);
    gp.castShadow = true;
    addInkContourEdges(gp, geometries, materials, 35, 0.5);
    const cap = new THREE.Mesh(capGeo, trimMat);
    cap.position.set(gx, 2.72, -1.85);
    parent.add(gp, cap);

    // Wrought-iron fence wing extending outward from gatepost
    const wingDir = gx < 0 ? -1 : 1;
    for (let b = 0; b < 7; b++) {
      const bar = new THREE.Mesh(barGeo, ironMat);
      bar.position.set(gx + wingDir * (0.55 + b * 0.34), 1.15, -1.85);
      parent.add(bar);
    }
    const fRail = new THREE.Mesh(fenceRailGeo, ironMat);
    fRail.position.set(gx + wingDir * 1.65, 2.05, -1.85);
    parent.add(fRail);

    // Vintage glowing iron streetlamp beside gatepost!
    const lampX = gx + wingDir * 0.48;
    const lampZ = -1.25;
    const stem = new THREE.Mesh(lampStemGeo, ironMat);
    stem.position.set(lampX, 1.45, lampZ);
    stem.castShadow = true;
    const bulb = new THREE.Mesh(lampBulbGeo, atticGlowMat);
    bulb.position.set(lampX, 2.95, lampZ);
    parent.add(stem, bulb);

    const hMat = new THREE.SpriteMaterial({
      map: haloTex,
      blending: THREE.AdditiveBlending,
      transparent: true,
      depthWrite: false,
      opacity: 0.88,
    });
    materials.push(hMat);
    const halo = new THREE.Sprite(hMat);
    halo.position.set(lampX, 2.95, lampZ);
    halo.scale.set(1.9, 1.9, 1);
    parent.add(halo);
    flickerHalos.push(halo);

    const pl = new THREE.PointLight(0xffb454, 7.2, 11.5, 1.45);
    pl.position.set(lampX, 2.85, lampZ + 0.15);
    parent.add(pl);
    flickerLights.push(pl);

    // 3D Volumetric amber lamp cone pooling down onto wet cobblestones!
    const shaft = createVolumetricLightShaft({
      origin: new THREE.Vector3(lampX, 2.92, lampZ),
      target: new THREE.Vector3(lampX * 0.85, 0.05, lampZ + 0.4),
      colorHex: 0xffb454,
      topRadius: 0.18,
      bottomRadius: 1.55,
      opacity: 0.22,
    });
    geometries.push(shaft.geometry);
    materials.push(shaft.material);
    textures.push(shaft.texture);
    parent.add(shaft.mesh);
    volumetricMeshes.push(shaft.mesh);
  }

  // 5. Wet Reflective Moonlight Puddles on Courtyard Cobblestone
  const puddleGeo = new THREE.CircleGeometry(1.15, 20);
  puddleGeo.rotateX(-Math.PI / 2);
  geometries.push(puddleGeo);
  for (const [px, pz, sx, sz] of [
    [-0.45, 0.35, 1.15, 0.72],
    [0.95, -0.45, 0.85, 0.58],
    [-1.1, -3.5, 1.25, 0.65],
  ]) {
    const pud = new THREE.Mesh(puddleGeo, puddleMat);
    pud.position.set(px, 0.025, pz);
    pud.scale.set(sx, 1, sz);
    parent.add(pud);
  }

  // 6. Layered Silhouette Trees Framing the Mansion Edges
  const trunkGeo = new THREE.CylinderGeometry(0.18, 0.3, 5.2, 8);
  const crownGeo = new THREE.SphereGeometry(1.75, 14, 10);
  geometries.push(trunkGeo, crownGeo);
  for (const [tx, tz, sc] of [
    [-4.6, -4.4, 1.15],
    [4.8, -4.6, 1.1],
    [-6.2, -1.2, 0.95],
    [6.1, -1.0, 0.98],
  ]) {
    const tr = new THREE.Mesh(trunkGeo, treeMat);
    tr.position.set(tx, 2.5, tz);
    const cr = new THREE.Mesh(crownGeo, treeMat);
    cr.position.set(tx, 5.1, tz);
    cr.scale.set(sc * 1.15, sc * 0.85, sc);
    parent.add(tr, cr);
  }

  const update = (timeSec: number, isHorror: boolean) => {
    const flick = isHorror
      ? evaluateHorrorLightFlicker(timeSec)
      : { intensityFactor: 1.0 + 0.05 * Math.sin(timeSec * 7.2), colorHex: 0xffb454 };
    flickerLights.forEach((l, i) => {
      const phase = i === 0 ? flick.intensityFactor : 0.92 + 0.08 * Math.sin(timeSec * 9.5 + i);
      l.intensity = 7.0 * phase;
    });
    flickerHalos.forEach((h, i) => {
      const s = 1.85 * (i === 0 ? flick.intensityFactor : 1.0) + 0.1;
      h.scale.set(s, s, 1);
    });
  };

  return {
    flickerLights,
    flickerHalos,
    volumetricMeshes,
    tableAnchor: new THREE.Vector3(1.15, 0.02, -0.4),
    update,
  };
}

/**
 * Builds a fully 4-sided enclosed antique interior corridor or haunted room diorama:
 * ZERO empty sky gaps, ceiling beams, wainscoted walls, antique tiled/plank floor,
 * framed portraits, draped curtains, flickering oil sconces + volumetric glow,
 * cobwebs, grounded antique wooden table, and recessed locked door or moonlight window
 * (positioned strictly behind characters so window bars NEVER bleed through!).
 */
export function buildEnclosedInteriorDiorama(
  parent: THREE.Group,
  texLib: PainterlyTextureLibrary,
  geometries: THREE.BufferGeometry[],
  materials: THREE.Material[],
  textures: THREE.Texture[],
  seed: number,
  options?: {
    withMoonlightWindow?: boolean;
    withLockedDoor?: boolean;
    tiledFloor?: boolean;
  }
): DioramaDynamicHandles {
  const flickerLights: THREE.PointLight[] = [];
  const flickerHalos: THREE.Sprite[] = [];
  const volumetricMeshes: THREE.Mesh[] = [];

  const wallTex = createWainscotWallTexture(seed + 11);
  const woodTex = texLib.createTimberTexturePair(2, 4, seed + 12);
  const floorTex = options?.tiledFloor
    ? createSaigonTileFloorTexture()
    : texLib.createTimberTexturePair(4, 9, seed + 13).map;
  const cobwebTex = createCobwebTexture();
  const portTex1 = createFramedPortraitTexture(0);
  const portTex2 = createFramedPortraitTexture(1);
  textures.push(wallTex, cobwebTex, portTex1, portTex2);
  if (options?.tiledFloor) textures.push(floorTex);

  const wallMat = new THREE.MeshStandardMaterial({
    map: wallTex,
    roughness: 0.85,
    metalness: 0.04,
  });
  const woodMat = new THREE.MeshStandardMaterial({
    map: woodTex.map,
    bumpMap: woodTex.bumpMap,
    bumpScale: 0.06,
    color: 0x563526,
    roughness: 0.78,
  });
  const ceilingMat = new THREE.MeshStandardMaterial({
    color: 0x161d2e,
    roughness: 0.92,
  });
  const floorOverlayMat = new THREE.MeshStandardMaterial({
    map: floorTex,
    roughness: options?.tiledFloor ? 0.42 : 0.65,
    metalness: 0.08,
  });
  const curtainMat = new THREE.MeshStandardMaterial({
    color: 0x4b1d28,
    roughness: 0.92,
  });
  const brassMat = new THREE.MeshStandardMaterial({
    color: 0xdca84a,
    roughness: 0.32,
    metalness: 0.82,
  });
  const flameMat = new THREE.MeshStandardMaterial({
    color: 0xffe6a6,
    emissive: 0xffa438,
    emissiveIntensity: 1.15,
    roughness: 0.25,
  });
  const moonlightGlassMat = new THREE.MeshStandardMaterial({
    color: 0xa8e0ff,
    emissive: 0x6ec6ff,
    emissiveIntensity: 1.05,
    roughness: 0.2,
  });
  const cobwebMat = new THREE.MeshBasicMaterial({
    map: cobwebTex,
    transparent: true,
    opacity: 0.5,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  const portMat1 = new THREE.MeshStandardMaterial({ map: portTex1, roughness: 0.72 });
  const portMat2 = new THREE.MeshStandardMaterial({ map: portTex2, roughness: 0.72 });
  materials.push(
    wallMat,
    woodMat,
    ceilingMat,
    floorOverlayMat,
    curtainMat,
    brassMat,
    flameMat,
    moonlightGlassMat,
    cobwebMat,
    portMat1,
    portMat2
  );

  // 1. Enclosed 4-Sided Room Shell (`x in [-3.4, +3.4]`, `y in [0, 4.7]`, `z in [-6.8, +8.2]`)
  const sideWallGeo = new THREE.BoxGeometry(0.28, 4.8, 15.6);
  const backWallGeo = new THREE.BoxGeometry(7.2, 4.8, 0.32);
  const ceilingGeo = new THREE.BoxGeometry(7.2, 0.28, 15.6);
  const beamGeo = new THREE.BoxGeometry(6.9, 0.32, 0.34);
  const interiorFloorGeo = new THREE.PlaneGeometry(7.0, 15.2);
  interiorFloorGeo.rotateX(-Math.PI / 2);
  geometries.push(sideWallGeo, backWallGeo, ceilingGeo, beamGeo, interiorFloorGeo);

  const floor = new THREE.Mesh(interiorFloorGeo, floorOverlayMat);
  floor.position.set(0, 0.015, 0.6);
  floor.receiveShadow = true;
  parent.add(floor);

  for (const sx of [-3.45, 3.45]) {
    const sw = new THREE.Mesh(sideWallGeo, wallMat);
    sw.position.set(sx, 2.4, 0.6);
    sw.receiveShadow = true;
    parent.add(sw);
  }
  const backWall = new THREE.Mesh(backWallGeo, wallMat);
  backWall.position.set(0, 2.4, -6.85);
  backWall.receiveShadow = true;
  const frontWallBehindCam = new THREE.Mesh(backWallGeo, wallMat);
  frontWallBehindCam.position.set(0, 2.4, 8.2);
  const ceiling = new THREE.Mesh(ceilingGeo, ceilingMat);
  ceiling.position.set(0, 4.78, 0.6);
  parent.add(backWall, frontWallBehindCam, ceiling);

  // Heavy dark timber ceiling beams running across the corridor
  for (let bz = 5.4; bz >= -6.2; bz -= 1.95) {
    const bm = new THREE.Mesh(beamGeo, woodMat);
    bm.position.set(0, 4.5, bz);
    addInkContourEdges(bm, geometries, materials, 40, 0.5);
    parent.add(bm);
  }

  // 2. Corner Cobwebs tucked neatly near ceiling beams
  const webGeo = new THREE.PlaneGeometry(1.15, 1.15);
  geometries.push(webGeo);
  const webL = new THREE.Mesh(webGeo, cobwebMat);
  webL.position.set(-2.72, 3.95, -6.58);
  const webR = new THREE.Mesh(webGeo, cobwebMat);
  webR.position.set(2.72, 3.95, -6.58);
  webR.scale.x = -1;
  parent.add(webL, webR);

  // 3. Framed Vintage Ancestral Portraits & Heavy Curtains on Corridor Walls
  const pFrameGeo = new THREE.BoxGeometry(0.08, 1.24, 0.96);
  const pCanvasGeo = new THREE.PlaneGeometry(0.84, 1.12);
  const curtainGeo = new THREE.CylinderGeometry(0.18, 0.24, 3.85, 10);
  geometries.push(pFrameGeo, pCanvasGeo, curtainGeo);

  for (const [px, pz, rotY, pm] of [
    [-3.26, -2.4, Math.PI / 2, portMat1],
    [3.26, -3.2, -Math.PI / 2, portMat2],
    [-3.26, 1.4, Math.PI / 2, portMat2],
  ] as const) {
    const pf = new THREE.Mesh(pFrameGeo, woodMat);
    pf.position.set(px, 2.35, pz);
    addInkContourEdges(pf, geometries, materials, 38, 0.6);
    const pc = new THREE.Mesh(pCanvasGeo, pm);
    pc.position.set(px + (px < 0 ? 0.05 : -0.05), 2.35, pz);
    pc.rotation.y = rotY;
    parent.add(pf, pc);
  }

  // Draped heavy dark curtains framing the back wall corners
  for (const cx of [-2.85, 2.85]) {
    const cur = new THREE.Mesh(curtainGeo, curtainMat);
    cur.position.set(cx, 2.3, -6.48);
    cur.scale.set(1.25, 1, 0.72);
    parent.add(cur);
  }

  // Soft interior architectural moonlight-indigo fill so ceiling beams, portraits, wainscoting, and locked doors
  // stay clearly readable in deep indigo-teal shadow (NEVER crushed to flat black!)
  const hallFill = new THREE.PointLight(0x4a72a8, 9.5, 16.0, 1.2);
  hallFill.position.set(0, 3.6, -2.2);
  parent.add(hallFill);

  const doorRimLight = new THREE.PointLight(0xffb454, 7.5, 11.0, 1.35);
  doorRimLight.position.set(0.85, 2.35, -4.6);
  parent.add(doorRimLight);
  flickerLights.push(doorRimLight);

  // 4. Wall-Mounted Flickering Brass Oil Sconces + Warm Volumetric Glow Cones (visible in 9:16 corridor framing!)
  const sconceBackGeo = new THREE.BoxGeometry(0.1, 0.4, 0.18);
  const sconceGlassGeo = new THREE.CylinderGeometry(0.11, 0.08, 0.28, 10);
  geometries.push(sconceBackGeo, sconceGlassGeo);

  const haloTex = createHaloSpriteTexture(
    'rgba(255, 248, 224, 0.96)',
    'rgba(255, 180, 84, 0.62)',
    'rgba(255, 136, 44, 0.0)'
  );
  textures.push(haloTex);

  // Mount antique brass sconces flanking the back door / corridor walls right inside the 9:16 portrait view!
  for (const [sx, sz, isBackWall] of [
    [-1.48, -6.58, true],
    [1.48, -6.58, true],
    [-3.18, -1.2, false],
  ] as const) {
    const dir = sx < 0 ? 1 : -1;
    const bx = isBackWall ? sx : sx + dir * 0.18;
    const bz = isBackWall ? sz + 0.16 : sz;
    const sb = new THREE.Mesh(sconceBackGeo, brassMat);
    sb.position.set(sx, 2.38, sz);
    const sg = new THREE.Mesh(sconceGlassGeo, flameMat);
    sg.position.set(bx, 2.48, bz);
    parent.add(sb, sg);

    const hMat = new THREE.SpriteMaterial({
      map: haloTex,
      blending: THREE.AdditiveBlending,
      transparent: true,
      depthWrite: false,
      opacity: 0.85,
    });
    materials.push(hMat);
    const halo = new THREE.Sprite(hMat);
    halo.position.set(bx, 2.48, bz + 0.05);
    halo.scale.set(1.25, 1.25, 1);
    parent.add(halo);
    flickerHalos.push(halo);

    const pl = new THREE.PointLight(0xffb454, 7.2, 10.5, 1.4);
    pl.position.set(bx + (isBackWall ? 0 : dir * 0.4), 2.45, bz + 0.35);
    parent.add(pl);
    flickerLights.push(pl);

    const shaft = createVolumetricLightShaft({
      origin: new THREE.Vector3(bx, 2.45, bz),
      target: new THREE.Vector3(bx + (isBackWall ? dir * 0.25 : dir * 0.95), 0.05, bz + 0.65),
      colorHex: 0xffb454,
      topRadius: 0.16,
      bottomRadius: 1.25,
      opacity: 0.2,
    });
    geometries.push(shaft.geometry);
    materials.push(shaft.material);
    textures.push(shaft.texture);
    parent.add(shaft.mesh);
    volumetricMeshes.push(shaft.mesh);
  }

  // 5. Recessed Back-Wall Feature: Either Moonlight Attic Window OR Heavy Locked Door (strictly at z = -6.6 -> ZERO Z-bleed with characters!)
  if (options?.withMoonlightWindow) {
    const winFrameGeo = new THREE.BoxGeometry(2.1, 2.4, 0.18);
    const winGlassGeo = new THREE.PlaneGeometry(1.78, 2.08);
    const barVGeo = new THREE.BoxGeometry(0.06, 2.1, 0.08);
    const barHGeo = new THREE.BoxGeometry(1.8, 0.06, 0.08);
    geometries.push(winFrameGeo, winGlassGeo, barVGeo, barHGeo);

    const wf = new THREE.Mesh(winFrameGeo, woodMat);
    wf.position.set(0, 2.55, -6.64);
    addInkContourEdges(wf, geometries, materials, 35, 0.65);
    const wg = new THREE.Mesh(winGlassGeo, moonlightGlassMat);
    wg.position.set(0, 2.55, -6.54);
    const bv = new THREE.Mesh(barVGeo, woodMat);
    bv.position.set(0, 2.55, -6.51);
    const bh = new THREE.Mesh(barHGeo, woodMat);
    bh.position.set(0, 2.55, -6.51);
    parent.add(wf, wg, bv, bh);

    // Cool-blue Volumetric Moonlight Shaft streaming diagonally down onto floor!
    const moonShaft = createVolumetricLightShaft({
      origin: new THREE.Vector3(0, 2.75, -6.45),
      target: new THREE.Vector3(0.15, 0.04, -0.8),
      colorHex: 0x7bc8ff,
      topRadius: 0.72,
      bottomRadius: 2.35,
      opacity: 0.18,
    });
    geometries.push(moonShaft.geometry);
    materials.push(moonShaft.material);
    textures.push(moonShaft.texture);
    parent.add(moonShaft.mesh);
    volumetricMeshes.push(moonShaft.mesh);
  } else if (options?.withLockedDoor !== false) {
    // Heavy antique locked wooden bedroom door with brass keyhole & eerie under-door light crack!
    const dFrameGeo = new THREE.BoxGeometry(2.05, 3.05, 0.24);
    const dLeafGeo = new THREE.BoxGeometry(1.62, 2.78, 0.12);
    const dPanelGeo = new THREE.BoxGeometry(1.18, 0.88, 0.15);
    const lockPlateGeo = new THREE.BoxGeometry(0.12, 0.28, 0.05);
    const crackGlowGeo = new THREE.PlaneGeometry(1.6, 0.07);
    geometries.push(dFrameGeo, dLeafGeo, dPanelGeo, lockPlateGeo, crackGlowGeo);

    const df = new THREE.Mesh(dFrameGeo, woodMat);
    df.position.set(0, 1.52, -6.62);
    addInkContourEdges(df, geometries, materials, 35, 0.65);
    const dl = new THREE.Mesh(dLeafGeo, woodMat);
    dl.position.set(0, 1.48, -6.54);
    addInkContourEdges(dl, geometries, materials, 35, 0.6);
    const dp1 = new THREE.Mesh(dPanelGeo, woodMat);
    dp1.position.set(0, 2.15, -6.51);
    addInkContourEdges(dp1, geometries, materials, 35, 0.55);
    const dp2 = new THREE.Mesh(dPanelGeo, woodMat);
    dp2.position.set(0, 0.92, -6.51);
    addInkContourEdges(dp2, geometries, materials, 35, 0.55);
    const lp = new THREE.Mesh(lockPlateGeo, brassMat);
    lp.position.set(0.56, 1.32, -6.46);
    const crack = new THREE.Mesh(crackGlowGeo, flameMat);
    crack.position.set(0, 0.045, -6.46);
    parent.add(df, dl, dp1, dp2, lp, crack);
  }

  // 6. Grounded Antique Wooden Hallway Console Table (provides a REAL surface for props — NEVER floating!)
  const tableTopGeo = new THREE.BoxGeometry(1.22, 0.09, 0.68);
  const tableLegGeo = new THREE.BoxGeometry(0.08, 0.84, 0.08);
  geometries.push(tableTopGeo, tableLegGeo);

  const tableGroup = new THREE.Group();
  const tablePos = new THREE.Vector3(1.52, 0.02, -0.35);
  tableGroup.position.copy(tablePos);
  const tTop = new THREE.Mesh(tableTopGeo, woodMat);
  tTop.position.y = 0.84;
  tTop.castShadow = true;
  tTop.receiveShadow = true;
  addInkContourEdges(tTop, geometries, materials, 35, 0.6);
  tableGroup.add(tTop);
  for (const [lx, lz] of [
    [-0.52, -0.25],
    [0.52, -0.25],
    [-0.52, 0.25],
    [0.52, 0.25],
  ]) {
    const leg = new THREE.Mesh(tableLegGeo, woodMat);
    leg.position.set(lx, 0.42, lz);
    leg.castShadow = true;
    tableGroup.add(leg);
  }
  parent.add(tableGroup);

  const update = (timeSec: number, isHorror: boolean) => {
    const flick = isHorror
      ? evaluateHorrorLightFlicker(timeSec)
      : { intensityFactor: 1.0 + 0.05 * Math.sin(timeSec * 8.0), colorHex: 0xffb454 };
    flickerLights.forEach((l, i) => {
      const f = i === 0 ? flick.intensityFactor : 0.88 + 0.14 * Math.sin(timeSec * 11.4 + i);
      l.intensity = 6.2 * f;
      if (isHorror && i === 0) l.color.setHex(flick.colorHex);
    });
    flickerHalos.forEach((h, i) => {
      const s = 1.32 * (i === 0 ? flick.intensityFactor : 1.0) + 0.08;
      h.scale.set(s, s, 1);
    });
  };

  return {
    flickerLights,
    flickerHalos,
    volumetricMeshes,
    tableAnchor: new THREE.Vector3(tablePos.x, 0.88, tablePos.z),
    update,
  };
}
