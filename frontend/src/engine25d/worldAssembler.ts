import * as THREE from 'three';
import { PainterlyTextureLibrary } from './painterlyTextures';
import {
  buildCustomCutoutBillboardProp,
  buildDynamicStoryProp,
  type DynamicPropHandle,
} from './propBuilder';
import { evaluateHorrorLightFlicker } from './lightingRig';
import {
  addInkContourEdges,
  buildColonialMansionExteriorDiorama,
  buildEnclosedInteriorDiorama,
  type DioramaDynamicHandles,
} from './architecturalSets';
import type {
  Custom3DBlockMaterial,
  Custom3DBlockShape,
  Custom3DBlockSpec,
  CustomSvgSceneryLayerSpec,
  DynamicPropSpec,
  ForegroundFrameStyle,
  PacingMode,
  StylePaletteId,
  WorldDesignSpec,
} from './types25d';

/**
 * Modular 3D World, Style Palette & Lighting Assembler (`worldAssembler.ts`)
 *
 * Data-driven 3D world builder that assembles completely distinct environments
 * from any `WorldDesignSpec` JSON:
 * - 7 Terrains: cobblestone_street, wooden_hall, canyon_earth, marble_palace,
 *               sci_fi_deck, grass_hill, water_dock
 * - 7 Backdrops: historical_pavilion, city_buildings, canyon_cliffs, laboratory_shelves,
 *                dark_forest, corporate_interior, cosmic_horizon
 * - 5 Genre Style Palettes: historical_warm, mystery_noir, science_vibrant,
 *                           horror_eerie, drama_golden (colored shadows — NEVER #000000!)
 * - Explicit `.dispose()` between scenes for M3 8GB RAM discipline.
 */

export interface StylePaletteConfig {
  id: StylePaletteId;
  skyTop: string;
  skyMid: string;
  skyHorizon: string;
  skyMood: 'sunset' | 'cosmos' | 'noir' | 'horror' | 'golden';
  fogColor: number;
  fogDensity: number;
  keyLightColor: number;
  keyIntensity: number;
  hemiSkyColor: number;
  shadowTintColor: number; // NEVER #000000!
  hemiIntensity: number;
  rimLightColor: number;
  rimIntensity: number;
  practicalColor: number;
  characterRimHex: string;
  characterTintHex: number;
  vignetteRgba: string;
}

export const STYLE_PALETTES: Record<StylePaletteId, StylePaletteConfig> = {
  historical_warm: {
    id: 'historical_warm',
    skyTop: '#242349',
    skyMid: '#73445E',
    skyHorizon: '#F7B464',
    skyMood: 'sunset',
    fogColor: 0x6b455b,
    fogDensity: 0.02,
    keyLightColor: 0xffd08a,
    keyIntensity: 2.5,
    hemiSkyColor: 0xffc688,
    shadowTintColor: 0x352a56,
    hemiIntensity: 1.25,
    rimLightColor: 0xff8a46,
    rimIntensity: 1.35,
    practicalColor: 0xffaa44,
    characterRimHex: '#FFD08A',
    characterTintHex: 0xfff3e0,
    vignetteRgba: 'rgba(42, 24, 52, 0.38)',
  },
  mystery_noir: {
    id: 'mystery_noir',
    skyTop: '#131932',
    skyMid: '#24355B',
    skyHorizon: '#5C6C8F',
    skyMood: 'noir',
    fogColor: 0x263252,
    fogDensity: 0.024,
    keyLightColor: 0xffca7a,
    keyIntensity: 2.25,
    hemiSkyColor: 0x8bb4f2,
    shadowTintColor: 0x20274c,
    hemiIntensity: 1.15,
    rimLightColor: 0x68b8ff,
    rimIntensity: 1.45,
    practicalColor: 0xffb347,
    characterRimHex: '#8CD4FF',
    characterTintHex: 0xe6effa,
    vignetteRgba: 'rgba(18, 26, 54, 0.44)',
  },
  science_vibrant: {
    id: 'science_vibrant',
    skyTop: '#0E163A',
    skyMid: '#28266B',
    skyHorizon: '#3FB4D6',
    skyMood: 'cosmos',
    fogColor: 0x22295c,
    fogDensity: 0.017,
    keyLightColor: 0xc2f2ff,
    keyIntensity: 2.4,
    hemiSkyColor: 0x7de8ff,
    shadowTintColor: 0x2b2461,
    hemiIntensity: 1.3,
    rimLightColor: 0xff70d9,
    rimIntensity: 1.5,
    practicalColor: 0x52f2ff,
    characterRimHex: '#7EF4FF',
    characterTintHex: 0xeaf9ff,
    vignetteRgba: 'rgba(20, 22, 66, 0.36)',
  },
  horror_eerie: {
    id: 'horror_eerie',
    skyTop: '#070B18',
    skyMid: '#0D1326',
    skyHorizon: '#1D2F4A',
    skyMood: 'horror',
    fogColor: 0x0d1326, // Deep midnight indigo-teal shadows (NEVER flat muddy green!)
    fogDensity: 0.022,
    keyLightColor: 0xffb454, // Warm amber golden key light pools carving dramatic contrast!
    keyIntensity: 2.35,
    hemiSkyColor: 0x6296c8,
    shadowTintColor: 0x0d1326,
    hemiIntensity: 0.92,
    rimLightColor: 0x7bc8ff, // Crisp cool moonlight cyan-blue rim!
    rimIntensity: 1.55,
    practicalColor: 0xffb454,
    characterRimHex: '#FFB454',
    characterTintHex: 0xdce6f5,
    vignetteRgba: 'rgba(13, 19, 38, 0.52)',
  },
  drama_golden: {
    id: 'drama_golden',
    skyTop: '#26244A',
    skyMid: '#6E4968',
    skyHorizon: '#FFBE76',
    skyMood: 'golden',
    fogColor: 0x5b4462,
    fogDensity: 0.019,
    keyLightColor: 0xffd596,
    keyIntensity: 2.55,
    hemiSkyColor: 0xffcf94,
    shadowTintColor: 0x2e2d5a,
    hemiIntensity: 1.25,
    rimLightColor: 0xff9a52,
    rimIntensity: 1.3,
    practicalColor: 0xffb854,
    characterRimHex: '#FFD594',
    characterTintHex: 0xfff4e4,
    vignetteRgba: 'rgba(36, 26, 56, 0.38)',
  },
};

export interface SceneryLayerInput {
  spec: CustomSvgSceneryLayerSpec;
  texture: THREE.CanvasTexture;
}

export interface WorldAssemblyExtras {
  custom3DBlocks?: Custom3DBlockSpec[];
  customSvgSceneryLayers?: SceneryLayerInput[];
  customBackdropTexture?: THREE.CanvasTexture | null;
  /** Suppresses preset static canyon rails when an animated `buckling_rail_track` actor owns the rails. */
  suppressStaticCanyonTrack?: boolean;
  /** Suppresses foreground framing props during wide/macro/custom-scenery shots so lens stays unobstructed. */
  suppressForegroundFraming?: boolean;
  /** When true, skips mounting `foreground` SVG layers in world space because `Story25DEngine` attaches them to camera lens space. */
  detachForegroundSvgToCamera?: boolean;
  /** Optional explicit architectural diorama hint (`colonial_mansion` | `enclosed_corridor` | `enclosed_moonlight_room`). */
  dioramaMode?: 'auto' | 'colonial_mansion' | 'enclosed_corridor' | 'enclosed_moonlight_room' | 'none';
  /** Optional Phase E.2 layered 3D foreground lens-framing edge (`doorframe` | `curtain` | `pillar`). */
  foregroundFrameStyle?: ForegroundFrameStyle;
  /** Phase F: mounts a warmly lit painterly wooden tabletop + velvet mat + paneled backdrop behind macro SVG actors (ZERO black voids!). */
  macroStageMode?: boolean;
  /** Phase F: optional midground PNG layer for the 3-depth 2.5D Illustrated Backdrop Plate workflow. */
  illustratedMidgroundTexture?: THREE.CanvasTexture | null;
}

export interface AssembledWorldHandle {
  group: THREE.Group;
  palette: StylePaletteConfig;
  primaryAnchor: THREE.Vector3;
  secondaryAnchor: THREE.Vector3;
  propAnchor: THREE.Vector3;
  customPropGroup: THREE.Group | null;
  texLib: PainterlyTextureLibrary;
  updateForTime: (timeSec: number) => void;
  dispose: () => void;
}

function seededRand(seed: number): () => number {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function createSmoothMesaGeo(rx: number, ry: number, rz: number, seed: number): THREE.BufferGeometry {
  const rand = seededRand(seed);
  const geo = new THREE.SphereGeometry(1.0, 26, 18);
  const pos = geo.attributes.position;
  const v = new THREE.Vector3();
  const p1 = rand() * Math.PI * 2;
  const p2 = rand() * Math.PI * 2;
  for (let i = 0; i < pos.count; i++) {
    v.fromBufferAttribute(pos, i);
    const strata =
      Math.sin(v.y * 6.2 + p1) * 0.075 +
      Math.cos(v.x * 2.8 + v.z * 2.5 + p2) * 0.085;
    const flatTop = v.y > 0.55 ? 1.0 - (v.y - 0.55) * 0.32 : 1.0;
    const baseWide = v.y < -0.25 ? 1.0 + (-0.25 - v.y) * 0.28 : 1.0;
    const n = (1.0 + strata) * baseWide;
    pos.setXYZ(i, v.x * rx * n, v.y * ry * flatTop * (1.0 + strata * 0.2), v.z * rz * n);
  }
  geo.computeVertexNormals();
  return geo;
}

function addGlowingPracticalLamp(
  parent: THREE.Group,
  pos: THREE.Vector3,
  colorHex: number,
  style: 'lantern' | 'streetlamp' | 'scifi_beacon',
  geometries: THREE.BufferGeometry[],
  materials: THREE.Material[],
  textures: THREE.Texture[]
): THREE.Sprite {
  const g = new THREE.Group();
  g.position.copy(pos);

  const postMat = new THREE.MeshStandardMaterial({
    color: style === 'scifi_beacon' ? 0x3b4d6e : 0x42302c,
    roughness: 0.6,
    metalness: 0.45,
  });
  const bulbMat = new THREE.MeshBasicMaterial({ color: colorHex });
  materials.push(postMat, bulbMat);

  const postGeo = new THREE.CylinderGeometry(0.07, 0.1, 2.5, 8);
  const bulbGeo =
    style === 'lantern'
      ? new THREE.SphereGeometry(0.18, 12, 10)
      : new THREE.CylinderGeometry(0.11, 0.11, 0.34, 10);
  geometries.push(postGeo, bulbGeo);

  const post = new THREE.Mesh(postGeo, postMat);
  post.position.y = 1.25;
  post.castShadow = true;
  g.add(post);

  const bulb = new THREE.Mesh(bulbGeo, bulbMat);
  bulb.position.y = 2.48;
  g.add(bulb);

  // Additive radial halo bloom
  const hCanvas = document.createElement('canvas');
  hCanvas.width = 128;
  hCanvas.height = 128;
  const hctx = hCanvas.getContext('2d')!;
  const col = new THREE.Color(colorHex);
  const r = Math.round(col.r * 255);
  const gr = Math.round(col.g * 255);
  const b = Math.round(col.b * 255);
  const grad = hctx.createRadialGradient(64, 64, 4, 64, 64, 62);
  grad.addColorStop(0.0, 'rgba(255, 255, 240, 0.96)');
  grad.addColorStop(0.3, `rgba(${r}, ${gr}, ${b}, 0.65)`);
  grad.addColorStop(1.0, `rgba(${r}, ${gr}, ${b}, 0.0)`);
  hctx.fillStyle = grad;
  hctx.fillRect(0, 0, 128, 128);
  const hTex = new THREE.CanvasTexture(hCanvas);
  hTex.colorSpace = THREE.SRGBColorSpace;
  textures.push(hTex);

  const hMat = new THREE.SpriteMaterial({
    map: hTex,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    transparent: true,
    opacity: 0.36,
  });
  materials.push(hMat);
  const halo = new THREE.Sprite(hMat);
  halo.position.y = 2.48;
  halo.scale.set(1.08, 1.08, 1);
  g.add(halo);

  parent.add(g);
  return halo;
}

const VALID_BLOCK_SHAPES = new Set<Custom3DBlockShape>([
  'box',
  'cylinder',
  'cone',
  'sphere',
  'arch',
  'plane',
]);
const VALID_BLOCK_MATERIALS = new Set<Custom3DBlockMaterial>([
  'wood',
  'stone',
  'metal',
  'brick',
  'plaster',
  'water',
  'ice',
  'foliage',
  'organic',
  'glow',
]);

function clampNum(v: number, lo: number, hi: number, fallback = 0): number {
  return typeof v === 'number' && Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : fallback;
}

function createCustomBlockGeometry(shape: Custom3DBlockShape): THREE.BufferGeometry {
  switch (shape) {
    case 'cylinder':
      return new THREE.CylinderGeometry(0.5, 0.5, 1.0, 16);
    case 'cone':
      return new THREE.ConeGeometry(0.55, 1.0, 14);
    case 'sphere':
      return new THREE.SphereGeometry(0.5, 20, 14);
    case 'arch':
      return new THREE.TorusGeometry(0.5, 0.14, 12, 24, Math.PI);
    case 'plane':
      return new THREE.PlaneGeometry(1.0, 1.0);
    case 'box':
    default:
      return new THREE.BoxGeometry(1.0, 1.0, 1.0);
  }
}

function createCustomBlockMaterial(
  materialKind: Custom3DBlockMaterial,
  colorHex: string,
  texLib: PainterlyTextureLibrary,
  seed: number
): THREE.Material {
  const safeColor = /^#[0-9a-fA-F]{6}$/.test(colorHex) ? colorHex : '#A67858';
  if (materialKind === 'glow') {
    return new THREE.MeshStandardMaterial({
      color: new THREE.Color(safeColor),
      emissive: new THREE.Color(safeColor),
      emissiveIntensity: 1.15,
      roughness: 0.25,
      metalness: 0.08,
    });
  }
  if (materialKind === 'wood') {
    const tex = texLib.createTimberTexturePair(1, 1, seed);
    return new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.06,
      color: new THREE.Color(safeColor),
      roughness: 0.82,
      metalness: 0.05,
    });
  }
  if (materialKind === 'stone') {
    const tex = texLib.createCanyonRockTexturePair(1, 1, seed);
    return new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.1,
      color: new THREE.Color(safeColor),
      roughness: 0.88,
      metalness: 0.05,
    });
  }
  if (materialKind === 'metal') {
    const tex = texLib.createSteelMetalTexturePair(1, 1, seed);
    return new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.05,
      color: new THREE.Color(safeColor),
      roughness: 0.42,
      metalness: 0.65,
    });
  }
  if (materialKind === 'water') {
    const tex = texLib.createWaterTexturePair(2, 2, seed);
    return new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.07,
      color: new THREE.Color(safeColor),
      roughness: 0.26,
      metalness: 0.18,
    });
  }
  // brick | plaster | ice | foliage | organic
  const tex = texLib.createCustomMaterialTexturePair(materialKind, safeColor, seed);
  return new THREE.MeshStandardMaterial({
    map: tex.map,
    bumpMap: tex.bumpMap,
    bumpScale: materialKind === 'ice' ? 0.03 : 0.08,
    roughness: materialKind === 'ice' ? 0.22 : materialKind === 'organic' ? 0.62 : 0.84,
    metalness: materialKind === 'ice' ? 0.25 : 0.05,
    emissive: materialKind === 'organic' ? new THREE.Color(safeColor) : new THREE.Color(0x000000),
    emissiveIntensity: materialKind === 'organic' ? 0.14 : 0.0,
    side: THREE.DoubleSide,
  });
}

export function assembleDynamic3DWorld(
  scene: THREE.Scene,
  spec: WorldDesignSpec,
  propSpec?: DynamicPropSpec | null,
  pacingMode: PacingMode = 'fast_viral',
  customPropTexture?: THREE.CanvasTexture | null,
  extras?: WorldAssemblyExtras
): AssembledWorldHandle {
  const palette = STYLE_PALETTES[spec.stylePalette] || STYLE_PALETTES.drama_golden;
  const isSlowDread = pacingMode === 'slow_dread' || spec.stylePalette === 'horror_eerie';
  const seed = spec.seed ?? 1337;
  const rand = seededRand(seed);
  const customBlocks = (extras?.custom3DBlocks ?? []).slice(0, 30);
  const svgLayers = (extras?.customSvgSceneryLayers ?? []).slice(0, 3);
  const worldSvgLayers = extras?.detachForegroundSvgToCamera
    ? svgLayers.filter((l) => l.spec.depth !== 'foreground')
    : svgLayers;
  const hasCustomScenery =
    customBlocks.length >= 3 || worldSvgLayers.length > 0 || Boolean(extras?.customBackdropTexture);

  // Detect automatic high-detail architectural diorama mode (colonial mansion exterior vs enclosed 4-sided interior!)
  const moodLow = `${spec.eraLabel || ''} ${spec.moodSummary || ''}`.toLowerCase();
  let dioramaMode = extras?.dioramaMode ?? 'auto';
  if (dioramaMode === 'auto' && !hasCustomScenery) {
    if (
      (spec.stylePalette === 'horror_eerie' || spec.stylePalette === 'mystery_noir') &&
      spec.terrain === 'cobblestone_street'
    ) {
      dioramaMode = 'colonial_mansion';
    } else if (
      (spec.stylePalette === 'horror_eerie' || spec.stylePalette === 'mystery_noir') &&
      (spec.terrain === 'wooden_hall' || spec.backdrop === 'corporate_interior')
    ) {
      dioramaMode = moodLow.includes('moon') || moodLow.includes('ghost') || moodLow.includes('trăng') || moodLow.includes('cửa sổ')
        ? 'enclosed_moonlight_room'
        : 'enclosed_corridor';
    } else if (
      spec.terrain === 'wooden_hall' &&
      (spec.backdrop === 'dark_forest' || spec.backdrop === 'historical_pavilion')
    ) {
      // Any indoor wooden hall scene automatically gets a full 4-sided ceiling-beamed room (zero sky gaps!)
      dioramaMode = 'enclosed_corridor';
    } else if (
      (moodLow.includes('biệt thự') || moodLow.includes('mansion') || moodLow.includes('chú hỏa') || moodLow.includes('họ hứa') || moodLow.includes('ngôi nhà')) &&
      spec.terrain !== 'wooden_hall'
    ) {
      dioramaMode = 'colonial_mansion';
    } else if (
      spec.stylePalette === 'horror_eerie' &&
      spec.terrain === 'cobblestone_street' &&
      spec.backdrop === 'dark_forest'
    ) {
      dioramaMode = 'colonial_mansion';
    } else {
      dioramaMode = 'none';
    }
  }
  const usesArchitecturalDiorama = dioramaMode !== 'none' && dioramaMode !== 'auto';

  const group = new THREE.Group();
  group.name = `World_${spec.terrain}_${spec.backdrop}`;

  const texLib = new PainterlyTextureLibrary();
  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const extraTextures: THREE.Texture[] = [];

  // --- 1. ATMOSPHERE, SKY DOME & MOTIVATED COLORED LIGHTING (ZERO #000000 SHADOWS!) ---
  scene.background = new THREE.Color(palette.fogColor);
  // Denser eerie colored depth fog in `slow_dread` horror mode!
  const effectiveFogDensity = isSlowDread ? palette.fogDensity * 1.48 : palette.fogDensity;
  scene.fog = new THREE.FogExp2(palette.fogColor, effectiveFogDensity);

  const skyTex = texLib.createStyleSkyTexture(
    palette.skyTop,
    palette.skyMid,
    palette.skyHorizon,
    palette.skyMood,
    seed + 17
  );
  const skyGeo = new THREE.SphereGeometry(68, 28, 18);
  const skyMat = new THREE.MeshBasicMaterial({
    map: skyTex,
    side: THREE.BackSide,
    fog: false,
    depthWrite: false,
  });
  geometries.push(skyGeo);
  materials.push(skyMat);
  const skyDome = new THREE.Mesh(skyGeo, skyMat);
  skyDome.rotation.y = Math.PI * 0.5;
  group.add(skyDome);

  // Colored hemisphere fill + low key sun/moon + rim light + practical light pool
  const hemi = new THREE.HemisphereLight(
    palette.hemiSkyColor,
    palette.shadowTintColor,
    palette.hemiIntensity
  );
  hemi.position.set(0, 18, 0);
  group.add(hemi);

  const keyLight = new THREE.DirectionalLight(palette.keyLightColor, palette.keyIntensity);
  keyLight.position.set(-9.5, 8.2, -9.5);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.width = 1024;
  keyLight.shadow.mapSize.height = 1024;
  keyLight.shadow.camera.near = 1;
  keyLight.shadow.camera.far = 38;
  keyLight.shadow.camera.left = -11;
  keyLight.shadow.camera.right = 11;
  keyLight.shadow.camera.top = 11;
  keyLight.shadow.camera.bottom = -11;
  keyLight.shadow.bias = -0.0005;
  keyLight.shadow.normalBias = 0.025;
  group.add(keyLight);

  const bounceLight = new THREE.DirectionalLight(palette.shadowTintColor, 1.05);
  bounceLight.position.set(10, 5, 9);
  group.add(bounceLight);

  const rimLight = new THREE.DirectionalLight(palette.rimLightColor, palette.rimIntensity);
  rimLight.position.set(4, 5.2, -14);
  group.add(rimLight);

  const practicalPos = new THREE.Vector3(-2.15, 2.35, 2.15);
  const practicalLight = new THREE.PointLight(palette.practicalColor, 6.0, 10.5, 1.5);
  practicalLight.position.copy(practicalPos);
  group.add(practicalLight);

  const lampStyle =
    spec.backdrop === 'cosmic_horizon' || spec.backdrop === 'laboratory_shelves'
      ? 'scifi_beacon'
      : spec.backdrop === 'historical_pavilion'
        ? 'lantern'
        : 'streetlamp';
  const lampHalo =
    hasCustomScenery ||
    usesArchitecturalDiorama ||
    spec.terrain === 'open_ocean' ||
    Boolean(extras?.macroStageMode)
      ? null
      : addGlowingPracticalLamp(
          group,
          new THREE.Vector3(-2.15, 0.0, 2.15),
          palette.practicalColor,
          lampStyle,
          geometries,
          materials,
          extraTextures
        );

  // --- 2. TERRAIN / FLOOR MODULE (7 distinct painterly 3D terrains) ---
  const floorGeo = new THREE.PlaneGeometry(44, 56, 36, 44);
  floorGeo.rotateX(-Math.PI / 2);
  let floorMat: THREE.MeshStandardMaterial;

  let oceanWaveMesh: THREE.Mesh | null = null;
  let oceanBaseY: Float32Array | null = null;

  if (spec.terrain === 'cobblestone_street') {
    const tex = texLib.createCobblestoneTexturePair(6, 10, seed + 1);
    floorMat = new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.09,
      roughness: 0.72,
      metalness: 0.08,
    });
    // Raised sidewalks & stone curbs along both sides
    const curbGeo = new THREE.BoxGeometry(2.6, 0.24, 40);
    geometries.push(curbGeo);
    for (const sx of [-3.4, 3.4]) {
      const curb = new THREE.Mesh(curbGeo, floorMat);
      curb.position.set(sx, 0.12, -4);
      curb.receiveShadow = true;
      group.add(curb);
    }
  } else if (spec.terrain === 'wooden_hall') {
    const tex = texLib.createTimberTexturePair(5, 9, seed + 2);
    floorMat = new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.05,
      roughness: 0.62,
      metalness: 0.05,
    });
    // Ceremonial red/gold woven hall runner carpet
    const rugGeo = new THREE.BoxGeometry(2.4, 0.03, 30);
    const rugMat = new THREE.MeshStandardMaterial({ color: 0x8f2626, roughness: 0.92 });
    const trimGeo = new THREE.BoxGeometry(2.62, 0.025, 30);
    const trimMat = new THREE.MeshStandardMaterial({ color: 0xdca846, roughness: 0.7 });
    geometries.push(rugGeo, trimGeo);
    materials.push(rugMat, trimMat);
    const rug = new THREE.Mesh(rugGeo, rugMat);
    rug.position.set(0, 0.02, -4);
    rug.receiveShadow = true;
    const trim = new THREE.Mesh(trimGeo, trimMat);
    trim.position.set(0, 0.015, -4);
    group.add(rug, trim);
  } else if (spec.terrain === 'marble_palace') {
    const tex = texLib.createMarbleTexturePair(6, 10, seed + 3);
    floorMat = new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.04,
      roughness: 0.36,
      metalness: 0.08,
    });
    // Imperial stepped marble terrace + gold-capped balustrade posts
    const stepGeo = new THREE.BoxGeometry(10.5, 0.22, 6.5);
    const postGeo = new THREE.CylinderGeometry(0.11, 0.13, 1.1, 10);
    const railGeo = new THREE.BoxGeometry(0.16, 0.12, 16);
    geometries.push(stepGeo, postGeo, railGeo);
    const step = new THREE.Mesh(stepGeo, floorMat);
    step.position.set(0, 0.11, -7.8);
    step.receiveShadow = true;
    group.add(step);
    for (const sx of [-3.3, 3.3]) {
      const rail = new THREE.Mesh(railGeo, floorMat);
      rail.position.set(sx, 0.98, -2);
      group.add(rail);
      for (let pz = 5; pz >= -10; pz -= 2.5) {
        const p = new THREE.Mesh(postGeo, floorMat);
        p.position.set(sx, 0.55, pz);
        p.castShadow = true;
        group.add(p);
      }
    }
  } else if (spec.terrain === 'sci_fi_deck') {
    const tex = texLib.createSciFiDeckTexturePair(6, 10, seed + 4);
    floorMat = new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.06,
      roughness: 0.38,
      metalness: 0.55,
    });
    // Glowing recessed floor strips & steel catwalk guardrails
    const stripGeo = new THREE.BoxGeometry(0.14, 0.03, 36);
    const stripMat = new THREE.MeshBasicMaterial({ color: 0x4ceeff });
    const railMat = new THREE.MeshStandardMaterial({
      color: 0x526486,
      roughness: 0.4,
      metalness: 0.72,
    });
    const rBarGeo = new THREE.CylinderGeometry(0.04, 0.04, 24, 8);
    rBarGeo.rotateX(Math.PI / 2);
    geometries.push(stripGeo, rBarGeo);
    materials.push(stripMat, railMat);
    for (const sx of [-1.7, 1.7]) {
      const st = new THREE.Mesh(stripGeo, stripMat);
      st.position.set(sx, 0.02, -6);
      group.add(st);
    }
    for (const sx of [-3.2, 3.2]) {
      const rb = new THREE.Mesh(rBarGeo, railMat);
      rb.position.set(sx, 0.95, -4);
      group.add(rb);
    }
  } else if (spec.terrain === 'grass_hill') {
    const tex = texLib.createGrassTexturePair(6, 10, seed + 5);
    floorMat = new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.08,
      roughness: 0.94,
    });
    // Gentle rolling hillside contour outside flat character center
    const fPos = floorGeo.attributes.position;
    for (let i = 0; i < fPos.count; i++) {
      const x = fPos.getX(i);
      const z = fPos.getZ(i);
      const dist = Math.max(0, Math.hypot(x, z) - 3.0);
      fPos.setY(i, Math.sin(x * 0.25 + z * 0.2) * 0.25 + dist * 0.08);
    }
    floorGeo.computeVertexNormals();
  } else if (spec.terrain === 'open_ocean') {
    // Phase F: Genuine Open North Atlantic / Deep Moonlit Ocean — ZERO wooden pier planks!
    const waterTex = texLib.createWaterTexturePair(8, 12, seed + 61);
    floorMat = new THREE.MeshStandardMaterial({
      map: waterTex.map,
      bumpMap: waterTex.bumpMap,
      bumpScale: 0.14,
      color: new THREE.Color(0x1b3a5c),
      roughness: 0.24,
      metalness: 0.36,
    });
    // Pre-shape gentle painterly wave swells and cache base Y for deterministic ripple animation
    const fPos = floorGeo.attributes.position;
    oceanBaseY = new Float32Array(fPos.count);
    for (let i = 0; i < fPos.count; i++) {
      const x = fPos.getX(i);
      const z = fPos.getZ(i);
      const h = Math.sin(x * 0.45 + z * 0.28) * 0.11 + Math.cos(x * 0.22 - z * 0.55) * 0.08;
      fPos.setY(i, h);
      oceanBaseY[i] = h;
    }
    floorGeo.computeVertexNormals();

    // Subtle moonlit reflection sheen path stretching to horizon (never white blowout!)
    const sheenCanvas = document.createElement('canvas');
    sheenCanvas.width = 256;
    sheenCanvas.height = 512;
    const sctx = sheenCanvas.getContext('2d')!;
    const sg = sctx.createLinearGradient(0, 0, 0, 512);
    sg.addColorStop(0.0, 'rgba(170, 214, 245, 0.36)');
    sg.addColorStop(0.45, 'rgba(140, 194, 232, 0.18)');
    sg.addColorStop(1.0, 'rgba(90, 145, 195, 0.0)');
    sctx.fillStyle = sg;
    for (let y = 16; y < 490; y += 18) {
      const w = 18 + Math.sin(y * 0.14) * 14 + (1 - y / 512) * 58;
      sctx.fillRect(128 - w * 0.5, y, w, 6);
    }
    const sheenTex = new THREE.CanvasTexture(sheenCanvas);
    sheenTex.colorSpace = THREE.SRGBColorSpace;
    extraTextures.push(sheenTex);
    const sheenGeo = new THREE.PlaneGeometry(8.5, 36);
    sheenGeo.rotateX(-Math.PI / 2);
    const sheenMat = new THREE.MeshBasicMaterial({
      map: sheenTex,
      transparent: true,
      opacity: 0.52,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });
    geometries.push(sheenGeo);
    materials.push(sheenMat);
    const sheenMesh = new THREE.Mesh(sheenGeo, sheenMat);
    sheenMesh.position.set(1.2, 0.06, -15.5);
    group.add(sheenMesh);
  } else if (spec.terrain === 'water_dock' || spec.terrain === 'harbor_dock') {
    const waterTex = texLib.createWaterTexturePair(5, 9, seed + 6);
    floorMat = new THREE.MeshStandardMaterial({
      map: waterTex.map,
      bumpMap: waterTex.bumpMap,
      bumpScale: 0.08,
      roughness: 0.28,
      metalness: 0.22,
    });
    // Harbor pier strictly along the LEFT shoreline (`x = -4.2`) leaving open water across center & right!
    const woodTex = texLib.createTimberTexturePair(2, 6, seed + 66);
    const pierMat = new THREE.MeshStandardMaterial({
      map: woodTex.map,
      bumpMap: woodTex.bumpMap,
      bumpScale: 0.06,
      roughness: 0.85,
    });
    materials.push(pierMat);
    const deckGeo = new THREE.BoxGeometry(4.0, 0.22, 24);
    const pilingGeo = new THREE.CylinderGeometry(0.18, 0.2, 1.8, 10);
    geometries.push(deckGeo, pilingGeo);
    const deck = new THREE.Mesh(deckGeo, pierMat);
    deck.position.set(-4.2, 0.02, -3);
    deck.receiveShadow = true;
    deck.castShadow = true;
    addInkContourEdges(deck, geometries, materials, 34, 0.5);
    group.add(deck);
    for (const px of [-6.05, -2.35]) {
      for (let pz = 5; pz >= -13; pz -= 3.0) {
        const pile = new THREE.Mesh(pilingGeo, pierMat);
        pile.position.set(px, 0.45, pz);
        pile.castShadow = true;
        group.add(pile);
      }
    }
  } else {
    // canyon_earth + real curving 3D railroad track (skipped when animated buckling_rail_track actor owns the track!)
    const tex = texLib.createGroundTexturePair(7, 12, seed + 7);
    floorMat = new THREE.MeshStandardMaterial({
      map: tex.map,
      bumpMap: tex.bumpMap,
      bumpScale: 0.08,
      roughness: 0.94,
    });
    if (!extras?.suppressStaticCanyonTrack && !hasCustomScenery) {
      const timberTex = texLib.createTimberTexturePair(1, 1, seed + 71);
      const steelTex = texLib.createSteelMetalTexturePair(1, 4, seed + 72);
      const tieMat = new THREE.MeshStandardMaterial({ map: timberTex.map, roughness: 0.88 });
      const railMat = new THREE.MeshStandardMaterial({
        map: steelTex.map,
        roughness: 0.4,
        metalness: 0.68,
      });
      materials.push(tieMat, railMat);
      const tieGeo = new THREE.BoxGeometry(2.0, 0.12, 0.22);
      const railGeo = new THREE.BoxGeometry(0.1, 0.11, 28);
      geometries.push(tieGeo, railGeo);
      for (let z = 8; z >= -18; z -= 0.78) {
        const t = new THREE.Mesh(tieGeo, tieMat);
        t.position.set(0.2, 0.06, z);
        t.receiveShadow = true;
        group.add(t);
      }
      for (const rx of [-0.45, 0.85]) {
        const r = new THREE.Mesh(railGeo, railMat);
        r.position.set(rx, 0.16, -5);
        r.castShadow = true;
        group.add(r);
      }
    }
  }

  geometries.push(floorGeo);
  materials.push(floorMat);
  const floorMesh = new THREE.Mesh(floorGeo, floorMat);
  floorMesh.position.y =
    spec.terrain === 'water_dock' || spec.terrain === 'harbor_dock' ? -0.35 : 0;
  floorMesh.receiveShadow = true;
  if (spec.terrain === 'open_ocean') {
    oceanWaveMesh = floorMesh;
  }
  group.add(floorMesh);

  // --- 3. BACKDROP & ARCHITECTURE MODULE (High-detail Dioramas OR 7 preset kits — bypassed when custom any-topic scenery owns the set!) ---
  let orbitingPlanet: THREE.Mesh | null = null;
  let dioramaHandle: DioramaDynamicHandles | null = null;

  if (usesArchitecturalDiorama) {
    if (dioramaMode === 'colonial_mansion') {
      dioramaHandle = buildColonialMansionExteriorDiorama(
        group,
        texLib,
        geometries,
        materials,
        extraTextures,
        seed + 201
      );
    } else {
      dioramaHandle = buildEnclosedInteriorDiorama(
        group,
        texLib,
        geometries,
        materials,
        extraTextures,
        seed + 202,
        {
          withMoonlightWindow: dioramaMode === 'enclosed_moonlight_room',
          withLockedDoor: dioramaMode !== 'enclosed_moonlight_room',
          tiledFloor: seed % 2 === 0,
        }
      );
    }
  } else if (hasCustomScenery) {
    // Suppress preset backdrop geometry so bespoke `custom3DBlocks`, `customSvgSceneryLayers`,
    // or user-uploaded curved cyclorama backdrop owns the stage cleanly without occlusion!
  } else if (spec.backdrop === 'historical_pavilion') {
    const facadeTex = texLib.createArchitecturalFacadeTexture('palace', seed + 11);
    const pillarMat = new THREE.MeshStandardMaterial({
      color: 0x9b2a26,
      roughness: 0.55,
      metalness: 0.08,
    });
    const roofMat = new THREE.MeshStandardMaterial({
      color: 0x3b485c,
      roughness: 0.72,
      metalness: 0.12,
    });
    const goldTrimMat = new THREE.MeshStandardMaterial({
      color: 0xe6b44c,
      roughness: 0.36,
      metalness: 0.72,
    });
    const wallMat = new THREE.MeshStandardMaterial({ map: facadeTex, roughness: 0.7 });
    materials.push(pillarMat, roofMat, goldTrimMat, wallMat);

    const colGeo = new THREE.CylinderGeometry(0.24, 0.28, 4.6, 12);
    const beamGeo = new THREE.BoxGeometry(9.6, 0.42, 0.52);
    const roofGeo = new THREE.ConeGeometry(7.2, 2.2, 4);
    roofGeo.rotateY(Math.PI / 4);
    const backWallGeo = new THREE.BoxGeometry(8.8, 4.2, 0.4);
    geometries.push(colGeo, beamGeo, roofGeo, backWallGeo);

    for (const cx of [-3.6, -1.6, 1.6, 3.6]) {
      for (const cz of [-4.6, -8.8]) {
        const col = new THREE.Mesh(colGeo, pillarMat);
        col.position.set(cx, 2.3, cz);
        col.castShadow = true;
        group.add(col);
      }
    }
    const beam = new THREE.Mesh(beamGeo, goldTrimMat);
    beam.position.set(0, 4.65, -4.6);
    group.add(beam);

    // Tiered curved imperial pavilion roof
    const roof1 = new THREE.Mesh(roofGeo, roofMat);
    roof1.position.set(0, 5.9, -6.5);
    const roof2 = new THREE.Mesh(roofGeo, roofMat);
    roof2.position.set(0, 7.3, -6.5);
    roof2.scale.set(0.68, 0.72, 0.68);
    group.add(roof1, roof2);

    const wall = new THREE.Mesh(backWallGeo, wallMat);
    wall.position.set(0, 2.1, -9.2);
    group.add(wall);

    // Hanging glowing paper lanterns under pavilion eaves
    const lanGeo = new THREE.SphereGeometry(0.24, 10, 10);
    const lanMat = new THREE.MeshBasicMaterial({ color: 0xffc864 });
    geometries.push(lanGeo);
    materials.push(lanMat);
    for (const lx of [-2.6, 0, 2.6]) {
      const l = new THREE.Mesh(lanGeo, lanMat);
      l.position.set(lx, 4.1, -4.4);
      l.scale.set(0.9, 1.25, 0.9);
      group.add(l);
    }
  } else if (spec.backdrop === 'city_buildings') {
    const facadeTex = texLib.createArchitecturalFacadeTexture('city', seed + 12);
    const bldgMat = new THREE.MeshStandardMaterial({
      map: facadeTex,
      roughness: 0.72,
      metalness: 0.14,
    });
    materials.push(bldgMat);
    const specs: Array<[number, number, number, number, number]> = [
      [-6.5, 4.5, -3.5, 3.8, 9.0],
      [6.5, 4.8, -3.2, 3.8, 9.6],
      [-5.2, 6.2, -11.5, 4.6, 12.4],
      [5.4, 5.8, -12.0, 4.6, 11.6],
      [0.2, 7.2, -18.5, 5.8, 14.4],
      [-8.5, 7.6, -19.0, 5.2, 15.2],
      [8.6, 8.2, -19.5, 5.4, 16.4],
    ];
    for (const [x, y, z, w, h] of specs) {
      const geo = new THREE.BoxGeometry(w, h, w * 0.9);
      geometries.push(geo);
      const m = new THREE.Mesh(geo, bldgMat);
      m.position.set(x, y, z);
      m.castShadow = true;
      m.receiveShadow = true;
      group.add(m);
    }
  } else if (spec.backdrop === 'laboratory_shelves') {
    const labTex = texLib.createArchitecturalFacadeTexture('lab', seed + 13);
    const wallMat = new THREE.MeshStandardMaterial({ map: labTex, roughness: 0.52, metalness: 0.35 });
    const shelfMat = new THREE.MeshStandardMaterial({ color: 0x3b4968, roughness: 0.45, metalness: 0.6 });
    const glowCyan = new THREE.MeshBasicMaterial({ color: 0x52f2ff });
    const glowMag = new THREE.MeshBasicMaterial({ color: 0xff62c8 });
    const glowLime = new THREE.MeshBasicMaterial({ color: 0x64ff9e });
    materials.push(wallMat, shelfMat, glowCyan, glowMag, glowLime);

    const wallGeo = new THREE.BoxGeometry(14, 7.2, 0.5);
    const rackGeo = new THREE.BoxGeometry(2.6, 0.1, 0.65);
    const flaskGeo = new THREE.CylinderGeometry(0.08, 0.16, 0.36, 10);
    const screenGeo = new THREE.PlaneGeometry(3.4, 1.9);
    geometries.push(wallGeo, rackGeo, flaskGeo, screenGeo);

    const backWall = new THREE.Mesh(wallGeo, wallMat);
    backWall.position.set(0, 3.6, -6.5);
    group.add(backWall);

    // Glowing holographic central lab monitor
    const scr = new THREE.Mesh(screenGeo, glowCyan);
    scr.position.set(0, 3.1, -6.15);
    group.add(scr);

    // Side laboratory racks stocked with glowing flasks
    const flaskMats = [glowCyan, glowMag, glowLime];
    for (const sx of [-3.6, 3.6]) {
      for (const sy of [1.2, 2.2, 3.2]) {
        const rack = new THREE.Mesh(rackGeo, shelfMat);
        rack.position.set(sx, sy, -5.8);
        group.add(rack);
        for (let f = -1; f <= 1; f++) {
          const fl = new THREE.Mesh(flaskGeo, flaskMats[(Math.abs(f) + Math.round(sy)) % 3]);
          fl.position.set(sx + f * 0.65, sy + 0.24, -5.75);
          group.add(fl);
        }
      }
    }
  } else if (spec.backdrop === 'dark_forest') {
    const barkTex = texLib.createTimberTexturePair(1, 3, seed + 14);
    const barkMat = new THREE.MeshStandardMaterial({
      map: barkTex.map,
      color: 0x564d68,
      roughness: 0.94,
    });
    const leafMat = new THREE.MeshStandardMaterial({
      color: 0x243b42,
      roughness: 0.92,
    });
    materials.push(barkMat, leafMat);

    const trunkGeo = new THREE.CylinderGeometry(0.24, 0.42, 6.2, 8);
    const crownGeo = new THREE.SphereGeometry(1.7, 14, 10);
    geometries.push(trunkGeo, crownGeo);

    const treePos: Array<[number, number, number]> = [
      [-4.2, 2.8, 1.2],
      [4.4, 3.0, 0.6],
      [-5.6, 3.2, -4.5],
      [5.5, 3.4, -4.8],
      [-2.8, 3.1, -8.5],
      [3.1, 3.3, -9.2],
      [-6.8, 3.8, -12.5],
      [6.4, 3.6, -13.0],
      [0.2, 3.6, -14.5],
    ];
    for (const [tx, ty, tz] of treePos) {
      const trunk = new THREE.Mesh(trunkGeo, barkMat);
      trunk.position.set(tx, ty, tz);
      trunk.rotation.z = (rand() - 0.5) * 0.14;
      trunk.castShadow = true;
      group.add(trunk);

      const crown = new THREE.Mesh(crownGeo, leafMat);
      crown.position.set(tx, ty + 2.6, tz);
      crown.scale.set(1.2, 0.85, 1.1);
      group.add(crown);
    }
  } else if (spec.backdrop === 'corporate_interior') {
    const wallTex = texLib.createArchitecturalFacadeTexture('office', seed + 15);
    const cityTex = texLib.createArchitecturalFacadeTexture('city', seed + 155);
    const wallMat = new THREE.MeshStandardMaterial({ map: wallTex, roughness: 0.65 });
    const windowMat = new THREE.MeshBasicMaterial({ map: cityTex });
    const tableMat = new THREE.MeshStandardMaterial({ color: 0x4c342b, roughness: 0.42, metalness: 0.12 });
    materials.push(wallMat, windowMat, tableMat);

    const sideWallGeo = new THREE.BoxGeometry(0.4, 6.4, 16);
    const windowGeo = new THREE.PlaneGeometry(11, 5.6);
    const mullionGeo = new THREE.BoxGeometry(0.18, 5.8, 0.22);
    const deskGeo = new THREE.BoxGeometry(3.8, 0.14, 1.6);
    geometries.push(sideWallGeo, windowGeo, mullionGeo, deskGeo);

    for (const sx of [-4.8, 4.8]) {
      const sw = new THREE.Mesh(sideWallGeo, wallMat);
      sw.position.set(sx, 3.2, -1);
      group.add(sw);
    }
    const win = new THREE.Mesh(windowGeo, windowMat);
    win.position.set(0, 3.2, -7.8);
    group.add(win);
    for (const mx of [-3.2, 0, 3.2]) {
      const mul = new THREE.Mesh(mullionGeo, tableMat);
      mul.position.set(mx, 3.2, -7.65);
      group.add(mul);
    }
    const desk = new THREE.Mesh(deskGeo, tableMat);
    desk.position.set(0, 0.92, -4.6);
    desk.castShadow = true;
    group.add(desk);
  } else if (spec.backdrop === 'cosmic_horizon') {
    // Orbital space station arches + massive painted ringed planet hovering in the cosmic vista!
    const hullMat = new THREE.MeshStandardMaterial({
      color: 0x354469,
      roughness: 0.42,
      metalness: 0.64,
    });
    const neonMat = new THREE.MeshBasicMaterial({ color: 0x52f2ff });
    const planetMat = new THREE.MeshStandardMaterial({
      color: 0x5e78e8,
      emissive: 0x2a2468,
      emissiveIntensity: 0.55,
      roughness: 0.65,
    });
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xffb874,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.72,
    });
    materials.push(hullMat, neonMat, planetMat, ringMat);

    const archGeo = new THREE.TorusGeometry(4.8, 0.28, 10, 28, Math.PI);
    const planetGeo = new THREE.SphereGeometry(5.6, 28, 22);
    const ringGeo = new THREE.RingGeometry(7.2, 10.6, 40);
    ringGeo.rotateX(Math.PI * 0.42);
    geometries.push(archGeo, planetGeo, ringGeo);

    for (const az of [-3.2, -7.8]) {
      const arch = new THREE.Mesh(archGeo, hullMat);
      arch.position.set(0, 0.5, az);
      group.add(arch);
    }

    orbitingPlanet = new THREE.Mesh(planetGeo, planetMat);
    orbitingPlanet.position.set(1.8, 6.2, -24.5);
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.rotation.z = 0.28;
    orbitingPlanet.add(ring);
    group.add(orbitingPlanet);

    // Glowing holographic orbital console pillars
    const pilGeo = new THREE.BoxGeometry(0.45, 3.6, 0.45);
    const stripGeo = new THREE.BoxGeometry(0.1, 3.2, 0.48);
    geometries.push(pilGeo, stripGeo);
    for (const px of [-3.4, 3.4]) {
      const p = new THREE.Mesh(pilGeo, hullMat);
      p.position.set(px, 1.8, -3.5);
      const s = new THREE.Mesh(stripGeo, neonMat);
      s.position.set(px, 1.8, -3.5);
      group.add(p, s);
    }
  } else if (spec.backdrop === 'open_sea_horizon') {
    // Starry moonlit ocean horizon with pale distant moon & misty blue-slate sea haze (NEVER pitch-black!)
    const moonGeo = new THREE.CircleGeometry(1.65, 28);
    const moonMat = new THREE.MeshBasicMaterial({
      color: 0xdbeeff,
      transparent: true,
      opacity: 0.84,
      fog: false,
    });
    const mistBandGeo = new THREE.PlaneGeometry(58, 9.5);
    const mistCanvas = document.createElement('canvas');
    mistCanvas.width = 256;
    mistCanvas.height = 128;
    const mctx2 = mistCanvas.getContext('2d')!;
    const mg2 = mctx2.createLinearGradient(0, 0, 0, 128);
    mg2.addColorStop(0.0, 'rgba(32, 56, 88, 0.0)');
    mg2.addColorStop(0.58, 'rgba(68, 108, 148, 0.42)');
    mg2.addColorStop(1.0, 'rgba(22, 42, 72, 0.68)');
    mctx2.fillStyle = mg2;
    mctx2.fillRect(0, 0, 256, 128);
    const mistTex = new THREE.CanvasTexture(mistCanvas);
    mistTex.colorSpace = THREE.SRGBColorSpace;
    extraTextures.push(mistTex);
    const mistMat = new THREE.MeshBasicMaterial({
      map: mistTex,
      transparent: true,
      depthWrite: false,
      fog: false,
    });
    geometries.push(moonGeo, mistBandGeo);
    materials.push(moonMat, mistMat);

    const moon = new THREE.Mesh(moonGeo, moonMat);
    moon.position.set(2.4, 11.4, -34);
    const mist = new THREE.Mesh(mistBandGeo, mistMat);
    mist.position.set(0, 2.8, -28);
    group.add(moon, mist);

    // Subtle crisp starlight pinpoints high in upper sky
    const starCount = 95;
    const starPos = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i++) {
      starPos[i * 3] = (rand() - 0.5) * 44;
      starPos[i * 3 + 1] = 6.2 + rand() * 14.5;
      starPos[i * 3 + 2] = -36 - rand() * 8;
    }
    const starGeo = new THREE.BufferGeometry();
    starGeo.setAttribute('position', new THREE.BufferAttribute(starPos, 3));
    const starMat = new THREE.PointsMaterial({
      color: 0xdceeff,
      size: 0.14,
      transparent: true,
      opacity: 0.72,
      fog: false,
    });
    geometries.push(starGeo);
    materials.push(starMat);
    group.add(new THREE.Points(starGeo, starMat));
  } else {
    // canyon_cliffs (smooth indexed sculpted mesas — zero low-poly faceting!)
    const rockTex = texLib.createCanyonRockTexturePair(2, 2, seed + 16);
    const rockMat = new THREE.MeshStandardMaterial({
      map: rockTex.map,
      bumpMap: rockTex.bumpMap,
      bumpScale: 0.16,
      roughness: 0.9,
      flatShading: false,
    });
    materials.push(rockMat);
    const cliffSpecs: Array<[number, number, number, number, number, number]> = [
      [-6.8, 2.6, 2.5, 2.8, 3.8, 3.2],
      [7.0, 2.8, 2.2, 2.9, 4.0, 3.2],
      [-7.8, 4.2, -5.2, 3.8, 5.8, 4.4],
      [8.0, 4.4, -5.8, 3.9, 6.0, 4.4],
      [-9.8, 6.5, -16.0, 5.4, 8.6, 5.6],
      [10.2, 6.8, -17.0, 5.6, 9.0, 5.8],
    ];
    cliffSpecs.forEach(([x, y, z, rx, ry, rz], idx) => {
      const geo = createSmoothMesaGeo(rx, ry, rz, seed + 100 + idx);
      geometries.push(geo);
      const m = new THREE.Mesh(geo, rockMat);
      m.position.set(x, y, z);
      m.castShadow = true;
      m.receiveShadow = true;
      group.add(m);
    });
  }

  // --- 3B. UNIVERSAL ANY-TOPIC SCENERY: `custom3DBlocks`, `customSvgSceneryLayers`, Curved Cyclorama ---
  if (customBlocks.length > 0) {
    customBlocks.forEach((blk, idx) => {
      const shape: Custom3DBlockShape = VALID_BLOCK_SHAPES.has(blk.shape) ? blk.shape : 'box';
      const matKind: Custom3DBlockMaterial = VALID_BLOCK_MATERIALS.has(blk.material)
        ? blk.material
        : 'stone';
      const posX = clampNum(blk.position?.[0], -22, 22, 0);
      const posY = clampNum(blk.position?.[1], -4, 18, 1);
      const posZ = clampNum(blk.position?.[2], -28, 12, -4);

      // PHASE F ZERO-TOLERANCE RULE: NEVER render blinding floating `glow` spheres or planes in mid-air!
      // Convert them into real motivated `PointLight` illumination (or a tasteful distant moon disk if high in sky).
      if (matKind === 'glow' && (shape === 'sphere' || shape === 'plane')) {
        const gCol = new THREE.Color(/^#[0-9a-fA-F]{6}$/.test(blk.color) ? blk.color : '#FFD08A');
        if (idx < 4) {
          const pl = new THREE.PointLight(gCol, 2.4, 9.0, 1.6);
          pl.position.set(posX, posY, posZ);
          group.add(pl);
        }
        if (posZ <= -10 && posY >= 4.0) {
          // Tasteful distant moon disk in sky — soft, restrained, zero bloom blowout!
          const moonGeo = new THREE.CircleGeometry(clampNum(blk.scale?.[0], 0.4, 2.2, 1.0), 24);
          const moonMat = new THREE.MeshBasicMaterial({
            color: gCol.clone().lerp(new THREE.Color(0xc8dcf0), 0.35),
            transparent: true,
            opacity: 0.72,
            fog: true,
          });
          geometries.push(moonGeo);
          materials.push(moonMat);
          const moon = new THREE.Mesh(moonGeo, moonMat);
          moon.position.set(posX, posY, posZ);
          group.add(moon);
        }
        return;
      }

      const geo = createCustomBlockGeometry(shape);
      const mat = createCustomBlockMaterial(matKind, blk.color, texLib, seed + 400 + idx * 7);
      geometries.push(geo);
      materials.push(mat);

      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(posX, posY, posZ);
      if (blk.rotation) {
        mesh.rotation.set(
          clampNum(blk.rotation[0], -Math.PI * 2, Math.PI * 2, 0),
          clampNum(blk.rotation[1], -Math.PI * 2, Math.PI * 2, 0),
          clampNum(blk.rotation[2], -Math.PI * 2, Math.PI * 2, 0)
        );
      }
      mesh.scale.set(
        clampNum(blk.scale?.[0], 0.05, 18, 1),
        clampNum(blk.scale?.[1], 0.05, 18, 1),
        clampNum(blk.scale?.[2], 0.05, 18, 1)
      );
      mesh.castShadow = blk.castShadow !== false && matKind !== 'glow';
      mesh.receiveShadow = matKind !== 'glow';
      // Subtle dark ink contour edges harmonize custom 3D blocks with 2D ink-outlined characters!
      if (shape !== 'sphere' && shape !== 'plane' && matKind !== 'glow' && matKind !== 'water') {
        addInkContourEdges(mesh, geometries, materials, 38, 0.48);
      }
      group.add(mesh);

      // If architectural `glow` block (e.g., lamp pane / console strip), add soft local point light
      if (matKind === 'glow' && idx < 4) {
        const gCol = new THREE.Color(/^#[0-9a-fA-F]{6}$/.test(blk.color) ? blk.color : '#FFD08A');
        const pl = new THREE.PointLight(gCol, 2.2, 7.5, 1.6);
        pl.position.copy(mesh.position);
        group.add(pl);
      }
    });
  }

  if (worldSvgLayers.length > 0) {
    // 2.5D Pop-Up Book Layers placed at authentic 3D Z-depths for parallax during camera orbits!
    const depthConfig: Record<'foreground' | 'midground' | 'background', { z: number; size: number; yBase: number }> = {
      background: { z: -10.8, size: 11.6, yBase: 3.4 },
      midground: { z: -3.2, size: 6.4, yBase: 2.3 },
      foreground: { z: 2.35, size: 3.8, yBase: 1.5 },
    };
    for (const layer of worldSvgLayers) {
      const cfg = depthConfig[layer.spec.depth] ?? depthConfig.midground;
      const sc = clampNum(layer.spec.scale ?? 1.0, 0.3, 2.4, 1.0);
      const yOff = clampNum(layer.spec.yOffset ?? 0, -4, 6, 0);
      const planeGeo = new THREE.PlaneGeometry(cfg.size * sc, cfg.size * sc);
      const planeMat = new THREE.MeshLambertMaterial({
        map: layer.texture,
        alphaTest: 0.32,
        transparent: false,
        depthWrite: true,
        side: THREE.DoubleSide,
        emissive: new THREE.Color(0xffffff),
        emissiveMap: layer.texture,
        emissiveIntensity: layer.spec.depth === 'background' ? 0.56 : 0.42,
        fog: true,
      });
      geometries.push(planeGeo);
      materials.push(planeMat);
      extraTextures.push(layer.texture);

      const mesh = new THREE.Mesh(planeGeo, planeMat);
      mesh.position.set(0, cfg.yBase + yOff, cfg.z);
      mesh.castShadow = layer.spec.depth !== 'background';
      group.add(mesh);
    }
  }

  if (extras?.customBackdropTexture) {
    // Optional curved 3D cyclorama backdrop dome behind the 3D set, characters, lights, and particles!
    const cycGeo = new THREE.CylinderGeometry(16, 16, 16, 36, 1, true, Math.PI * 0.55, Math.PI * 0.9);
    // Flip horizontal UVs so inner face reads left-to-right naturally
    const uvAttr = cycGeo.attributes.uv;
    for (let i = 0; i < uvAttr.count; i++) {
      uvAttr.setX(i, 1 - uvAttr.getX(i));
    }
    const cycMat = new THREE.MeshBasicMaterial({
      map: extras.customBackdropTexture,
      color: new THREE.Color(palette.characterTintHex), // Subtle scene atmospheric tint integration!
      side: THREE.BackSide,
      fog: true,
    });
    geometries.push(cycGeo);
    materials.push(cycMat);
    extraTextures.push(extras.customBackdropTexture);
    const cyc = new THREE.Mesh(cycGeo, cycMat);
    cyc.position.set(0, 5.2, -1.5);
    group.add(cyc);
  }

  if (extras?.illustratedMidgroundTexture) {
    // Phase F 2.5D Illustrated Plate Midground Layer at z = -3.4 for authentic 3D parallax!
    const mgGeo = new THREE.PlaneGeometry(7.2, 7.2);
    const mgMat = new THREE.MeshLambertMaterial({
      map: extras.illustratedMidgroundTexture,
      alphaTest: 0.25,
      transparent: false,
      depthWrite: true,
      side: THREE.DoubleSide,
      emissive: new THREE.Color(0xffffff),
      emissiveMap: extras.illustratedMidgroundTexture,
      emissiveIntensity: 0.38,
      color: new THREE.Color(palette.characterTintHex),
      fog: true,
    });
    geometries.push(mgGeo);
    materials.push(mgMat);
    extraTextures.push(extras.illustratedMidgroundTexture);
    const mgMesh = new THREE.Mesh(mgGeo, mgMat);
    mgMesh.position.set(0, 2.55, -3.4);
    mgMesh.castShadow = true;
    group.add(mgMesh);
  }

  if (extras?.macroStageMode) {
    // Phase F Anti-Black-Void Rule: Grounded Painterly Wooden Tabletop + Velvet Mat + Softly Lit Paneled Wall
    // behind macro custom SVG props so hero details NEVER float in an empty `#000000` void!
    const oakTex = texLib.createTimberTexturePair(2, 2, seed + 881);
    const oakMat = new THREE.MeshStandardMaterial({
      map: oakTex.map,
      bumpMap: oakTex.bumpMap,
      bumpScale: 0.05,
      color: 0x8c5d40,
      emissive: 0x1e130c,
      roughness: 0.62,
    });
    const velvetMat = new THREE.MeshStandardMaterial({
      color: 0x522a3e,
      emissive: 0x180c16,
      roughness: 0.88,
      metalness: 0.05,
    });
    const wallPanelTex = texLib.createTimberTexturePair(3, 2, seed + 882);
    const wallPanelMat = new THREE.MeshStandardMaterial({
      map: wallPanelTex.map,
      color: 0x6c5448,
      emissive: 0x261d24, // Warm moody lit wainscoting — NEVER near-black!
      roughness: 0.78,
    });
    const tableGeo = new THREE.BoxGeometry(5.8, 0.24, 3.8);
    const matGeo = new THREE.BoxGeometry(2.6, 0.05, 1.85);
    const backWallGeo = new THREE.BoxGeometry(8.2, 5.8, 0.24);
    geometries.push(tableGeo, matGeo, backWallGeo);
    materials.push(oakMat, velvetMat, wallPanelMat);

    const table = new THREE.Mesh(tableGeo, oakMat);
    table.position.set(0, 0.02, 0.0);
    table.receiveShadow = true;
    addInkContourEdges(table, geometries, materials, 34, 0.55);
    const velvet = new THREE.Mesh(matGeo, velvetMat);
    velvet.position.set(0, 0.15, 0.0);
    velvet.receiveShadow = true;
    const panelWall = new THREE.Mesh(backWallGeo, wallPanelMat);
    panelWall.position.set(0, 2.35, -2.15);
    panelWall.receiveShadow = true;
    group.add(table, velvet, panelWall);

    // Warm intimate desk-lamp pool lighting BOTH the hero prop AND the wooden paneled backdrop!
    const macroKey = new THREE.PointLight(0xffd088, 12.0, 12.0, 1.3);
    macroKey.position.set(-1.15, 2.25, 2.15);
    const macroBackWash = new THREE.PointLight(0xffb86c, 8.5, 10.0, 1.3);
    macroBackWash.position.set(0.35, 1.95, -0.65);
    const macroFill = new THREE.PointLight(0x6da4e8, 4.5, 10.0, 1.4);
    macroFill.position.set(1.85, 1.65, 1.8);
    group.add(macroKey, macroBackWash, macroFill);
  }

  // --- 4. FOREGROUND DEPTH FRAMING PROPS (Creates strong 3D parallax across camera moves!) ---
  const fgStyle = extras?.foregroundFrameStyle ?? 'none';
  if (!extras?.suppressForegroundFraming && fgStyle !== 'none') {
    // Phase E.2 Architectural Lens-Framing Edge (doorframe / curtain / pillar positioned safely at frame perimeter!)
    const frameColor =
      fgStyle === 'curtain' ? 0x3a1420 : fgStyle === 'doorframe' ? 0x261712 : 0x222638;
    const fgArchMat = new THREE.MeshStandardMaterial({
      color: frameColor,
      roughness: fgStyle === 'curtain' ? 0.92 : 0.78,
      metalness: 0.06,
    });
    materials.push(fgArchMat);
    if (fgStyle === 'doorframe') {
      const jambGeo = new THREE.BoxGeometry(0.28, 4.4, 0.36);
      const lintelGeo = new THREE.BoxGeometry(3.8, 0.34, 0.38);
      geometries.push(jambGeo, lintelGeo);
      const leftJamb = new THREE.Mesh(jambGeo, fgArchMat);
      leftJamb.position.set(-1.72, 2.2, 3.25);
      addInkContourEdges(leftJamb, geometries, materials, 32, 0.6);
      const rightJamb = new THREE.Mesh(jambGeo, fgArchMat);
      rightJamb.position.set(1.78, 2.2, 3.25);
      addInkContourEdges(rightJamb, geometries, materials, 32, 0.6);
      const lintel = new THREE.Mesh(lintelGeo, fgArchMat);
      lintel.position.set(0.03, 4.18, 3.25);
      group.add(leftJamb, rightJamb, lintel);
    } else if (fgStyle === 'curtain') {
      const drapeGeo = new THREE.CylinderGeometry(0.24, 0.34, 4.4, 10);
      geometries.push(drapeGeo);
      const leftDrape = new THREE.Mesh(drapeGeo, fgArchMat);
      leftDrape.position.set(-1.68, 2.2, 3.15);
      leftDrape.rotation.z = -0.04;
      const rightDrape = new THREE.Mesh(drapeGeo, fgArchMat);
      rightDrape.position.set(1.74, 2.2, 3.15);
      rightDrape.rotation.z = 0.04;
      group.add(leftDrape, rightDrape);
    } else if (fgStyle === 'pillar') {
      const colGeo = new THREE.CylinderGeometry(0.22, 0.26, 4.6, 12);
      geometries.push(colGeo);
      const colL = new THREE.Mesh(colGeo, fgArchMat);
      colL.position.set(-1.76, 2.3, 3.35);
      addInkContourEdges(colL, geometries, materials, 34, 0.55);
      group.add(colL);
    }
  } else if (!extras?.suppressForegroundFraming && !hasCustomScenery && !usesArchitecturalDiorama) {
    const fgMat = new THREE.MeshStandardMaterial({
      color: palette.shadowTintColor,
      roughness: 0.88,
    });
    materials.push(fgMat);
    const fgPostGeo = new THREE.BoxGeometry(0.28, 2.6, 0.28);
    const fgCrateGeo = new THREE.BoxGeometry(0.85, 0.85, 0.85);
    geometries.push(fgPostGeo, fgCrateGeo);
    const fgPost = new THREE.Mesh(fgPostGeo, fgMat);
    fgPost.position.set(2.05, 1.3, 5.35);
    fgPost.rotation.z = 0.06;
    const fgCrate = new THREE.Mesh(fgCrateGeo, fgMat);
    fgCrate.position.set(-2.25, 0.42, 5.15);
    fgCrate.rotation.y = 0.35;
    group.add(fgPost, fgCrate);
  }

  // --- 5. SOFT FLOATING ATMOSPHERIC BOKEH DUST / FIREFLIES ---
  const moteCanvas = document.createElement('canvas');
  moteCanvas.width = 64;
  moteCanvas.height = 64;
  const mctx = moteCanvas.getContext('2d')!;
  const mg = mctx.createRadialGradient(32, 32, 2, 32, 32, 30);
  mg.addColorStop(0, 'rgba(255, 250, 224, 0.95)');
  mg.addColorStop(0.4, 'rgba(255, 220, 150, 0.45)');
  mg.addColorStop(1, 'rgba(255, 200, 120, 0.0)');
  mctx.fillStyle = mg;
  mctx.fillRect(0, 0, 64, 64);
  const moteTex = new THREE.CanvasTexture(moteCanvas);
  moteTex.colorSpace = THREE.SRGBColorSpace;
  extraTextures.push(moteTex);

  const moteCount = 50;
  const motePos = new Float32Array(moteCount * 3);
  const moteBase = new Float32Array(moteCount * 3);
  for (let i = 0; i < moteCount; i++) {
    const mx = (rand() - 0.5) * 9.5;
    const my = 1.0 + rand() * 3.8;
    const mz = -9.0 + rand() * 13.5;
    motePos[i * 3] = mx;
    motePos[i * 3 + 1] = my;
    motePos[i * 3 + 2] = mz;
    moteBase[i * 3] = mx;
    moteBase[i * 3 + 1] = my;
    moteBase[i * 3 + 2] = mz;
  }
  const moteGeo = new THREE.BufferGeometry();
  moteGeo.setAttribute('position', new THREE.BufferAttribute(motePos, 3));
  geometries.push(moteGeo);
  const moteMat = new THREE.PointsMaterial({
    map: moteTex,
    color: palette.practicalColor,
    size: 0.14,
    transparent: true,
    opacity: 0.52,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  materials.push(moteMat);
  group.add(new THREE.Points(moteGeo, moteMat));

  // --- 6. STRICTLY GROUNDED DYNAMIC PROP OR CUSTOM SVG/PNG CUTOUT (NEVER FLOATING MID-AIR!) ---
  const groundedPropAnchor = dioramaHandle
    ? new THREE.Vector3(dioramaHandle.tableAnchor.x, dioramaHandle.tableAnchor.y, dioramaHandle.tableAnchor.z)
    : new THREE.Vector3(0.72, 0.84, 0.45);

  const propAnchor = customPropTexture
    ? groundedPropAnchor
    : propSpec?.placement === 'foreground'
      ? new THREE.Vector3(1.55, 0.02, 1.05)
      : propSpec?.placement === 'hero_pedestal'
        ? new THREE.Vector3(1.15, 0.02, 0.35)
        : new THREE.Vector3(1.38, 0.02, -0.35);

  let dynamicProp: DynamicPropHandle | null = null;
  let customPropGroup: THREE.Group | null = null;
  if (customPropTexture) {
    // If not already placed on an architectural diorama table, build a real grounded wooden side-table underneath!
    if (!dioramaHandle) {
      const standMat = new THREE.MeshStandardMaterial({ color: 0x4b2f24, roughness: 0.82 });
      const topGeo = new THREE.BoxGeometry(0.92, 0.08, 0.56);
      const legGeo = new THREE.BoxGeometry(0.07, 0.82, 0.07);
      geometries.push(topGeo, legGeo);
      materials.push(standMat);
      const standTop = new THREE.Mesh(topGeo, standMat);
      standTop.position.set(propAnchor.x, propAnchor.y - 0.04, propAnchor.z);
      standTop.castShadow = true;
      standTop.receiveShadow = true;
      addInkContourEdges(standTop, geometries, materials, 35, 0.55);
      group.add(standTop);
      for (const [lx, lz] of [[-0.38, -0.2], [0.38, -0.2], [-0.38, 0.2], [0.38, 0.2]]) {
        const lg = new THREE.Mesh(legGeo, standMat);
        lg.position.set(propAnchor.x + lx, (propAnchor.y - 0.04) * 0.5, propAnchor.z + lz);
        lg.castShadow = true;
        group.add(lg);
      }
    }
    dynamicProp = buildCustomCutoutBillboardProp(customPropTexture, propAnchor, 0.86);
    customPropGroup = dynamicProp.group;
    group.add(dynamicProp.group);
  } else if (propSpec) {
    dynamicProp = buildDynamicStoryProp(propSpec, propAnchor);
    dynamicProp.group.rotation.y = -0.32;
    group.add(dynamicProp.group);
  }

  scene.add(group);

  // Auto-safe depth-staged character anchors (cleanly inside central 65% of 9:16 frame, strictly forward of back-wall windows!)
  const primaryAnchor = new THREE.Vector3(-0.22, 0.04, 1.42);
  const secondaryAnchor = new THREE.Vector3(0.56, 0.04, -0.45);

  const updateForTime = (timeSec: number) => {
    dioramaHandle?.update(timeSec, isSlowDread);
    if (isSlowDread) {
      // Haunted warm-orange / cold-blue practical light flicker curve!
      const flick = evaluateHorrorLightFlicker(timeSec);
      practicalLight.intensity = 6.2 * flick.intensityFactor;
      practicalLight.color.setHex(flick.colorHex);
      if (lampHalo) {
        const pulse = 1.65 * flick.intensityFactor + 0.35;
        lampHalo.scale.set(pulse, pulse, 1);
        (lampHalo.material as THREE.SpriteMaterial).color.setHex(flick.colorHex);
      }
    } else {
      if (lampHalo) {
        const pulse = 1.05 + 0.05 * Math.sin(timeSec * 6.5);
        lampHalo.scale.set(pulse, pulse, 1);
      }
      practicalLight.intensity = 5.4 + 0.3 * Math.sin(timeSec * 8.2);
    }
    if (oceanWaveMesh && oceanBaseY) {
      const fPos = oceanWaveMesh.geometry.attributes.position as THREE.BufferAttribute;
      for (let i = 0; i < fPos.count; i++) {
        const x = fPos.getX(i);
        const z = fPos.getZ(i);
        const dy = Math.sin(timeSec * 1.45 + x * 0.42 + z * 0.32) * 0.07;
        fPos.setY(i, oceanBaseY[i] + dy);
      }
      fPos.needsUpdate = true;
    }
    if (orbitingPlanet) {
      orbitingPlanet.rotation.y = timeSec * 0.06;
    }
    const attr = moteGeo.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < moteCount; i++) {
      const ph = i * 0.77;
      attr.setXYZ(
        i,
        moteBase[i * 3] + Math.sin(timeSec * 0.45 + ph) * 0.18,
        moteBase[i * 3 + 1] + Math.cos(timeSec * 0.35 + ph) * 0.12,
        moteBase[i * 3 + 2]
      );
    }
    attr.needsUpdate = true;
    dynamicProp?.updateForTime(timeSec);
  };

  const dispose = () => {
    dynamicProp?.dispose();
    keyLight.shadow.map?.dispose();
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of extraTextures) t.dispose();
    texLib.dispose();
    scene.remove(group);
  };

  return {
    group,
    palette,
    primaryAnchor,
    secondaryAnchor,
    propAnchor,
    customPropGroup,
    texLib,
    updateForTime,
    dispose,
  };
}
