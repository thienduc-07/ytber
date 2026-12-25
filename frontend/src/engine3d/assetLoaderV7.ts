/**
 * Phase 3B — 2.5D Asset Layer (`frontend/src/engine3d/assetLoaderV7.ts`).
 *
 * Loads URL-based external assets resolved by the V7 asset pipeline:
 *   - `bg_plate`: PNG backdrop + optional depth map rendered behind the 3D world,
 *     matching the 9:16 frame with subtle shader UV parallax + Phase 3A mood grade.
 *   - `prop_25d`: RGBA cutout billboard anchored to floor with `alphaTest` anti-fringe.
 *   - `hero_glb`: GLB normalized by bounding box, grounded at `y = 0`, with light
 *     Phase 3A matte + ink edge outline treatment.
 *
 * Missing or failed assets NEVER fabricate yellow `#FACC15` fallback geometry — they
 * leave a clean empty slot and emit one controlled warning per asset.
 */

import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { BeatV7, StoryboardAssetV7, StoryboardV7 } from './typesV7';
import { addToonOutline, DisposableBag, LOOK_DEV_PALETTES, type LookDevMoodV7 } from './toonMaterials';

export interface AssetLoaderSummaryV7 {
  loaded: number;
  missing: number;
  warnings: string[];
}

type AssetKindV7 = 'bg_plate' | 'prop_25d' | 'hero_glb';

interface NormalizedAssetV7 {
  assetId: string;
  assetType: string;
  status: string;
  url: string | null;
  depthMapUrl: string | null;
  zoneId: string | null;
  position: [number, number, number];
  rotationY: number;
  height: number | null;
  scale: number | [number, number, number] | null;
  billboard: boolean;
  visibleBeatIds: string[] | null;
  assetKind: AssetKindV7 | null;
}

interface MountedBgPlateV7 {
  assetId: string;
  zoneId: string | null;
  group: THREE.Group;
  mesh: THREE.Mesh;
  material: THREE.ShaderMaterial;
  textureAspect: number;
}

interface MountedPropV7 {
  assetId: string;
  zoneId: string | null;
  visibleBeatIds: string[] | null;
  root: THREE.Group;
  material: THREE.MeshBasicMaterial;
  billboard: boolean;
  baseRotationY: number;
}

interface MountedHeroV7 {
  assetId: string;
  zoneId: string | null;
  visibleBeatIds: string[] | null;
  root: THREE.Group;
}

const PLATE_DISTANCE = 10.0;
const PLATE_OVERSCAN = 1.06;
const PROP_TINT_DAY = new THREE.Color('#FFF8EC');
const PROP_TINT_NIGHT = new THREE.Color('#DCE6FF');
const READY_STATUSES = new Set(['ready', 'resolved', 'ok', 'completed']);

function firstString(...values: unknown[]): string | null {
  for (const value of values) {
    if (typeof value === 'string' && value.trim()) return value.trim();
  }
  return null;
}

function parseVec3(value: unknown): [number, number, number] | null {
  if (!Array.isArray(value) || value.length < 3) return null;
  const nums = value.slice(0, 3).map((v) => Number(v));
  if (nums.some((n) => !Number.isFinite(n))) return null;
  return [nums[0], nums[1], nums[2]];
}

function normalizeAssetKind(rawType: string | null): AssetKindV7 | null {
  const value = (rawType || '').trim().toLowerCase();
  if (value === 'bg_plate' || value === 'prop_25d' || value === 'hero_glb') return value;
  return null;
}

function normalizeAssetV7(raw: StoryboardAssetV7, index: number): NormalizedAssetV7 {
  const record = raw as Record<string, unknown>;
  const metadata =
    record.metadata && typeof record.metadata === 'object'
      ? (record.metadata as Record<string, unknown>)
      : {};
  const assetType = firstString(record.assetType, record.asset_type) || '';
  const assetId =
    firstString(record.assetId, record.asset_id, metadata.assetId) || `${assetType || 'asset'}_${index}`;
  const url = firstString(
    record.assetUrl,
    record.artifactUrl,
    record.artifact_url,
    record.url,
    metadata.artifactUrl,
    metadata.url
  );
  const depthMapUrl = firstString(
    record.depthMapUrl,
    record.depth_map_url,
    metadata.depthMapUrl,
    metadata.depth_map_url
  );
  const zoneId = firstString(record.zoneId, record.zone_id, metadata.zoneId, metadata.zone_id);
  const status = (firstString(record.status, metadata.status) || (url ? 'ready' : 'missing')).toLowerCase();
  const position = parseVec3(record.position) || parseVec3(metadata.position) || [0, 0, 0];
  const rotationY = Number(
    record.rotationY ?? record.rotation_y ?? metadata.rotationY ?? metadata.rotation_y ?? 0
  );
  const rawHeight = Number(record.height ?? metadata.height);
  const height = Number.isFinite(rawHeight) && rawHeight > 0 ? rawHeight : null;
  let scale: number | [number, number, number] | null = null;
  const rawScale = record.scale ?? metadata.scale;
  if (typeof rawScale === 'number' && Number.isFinite(rawScale) && rawScale > 0) {
    scale = rawScale;
  } else {
    const vecScale = parseVec3(rawScale);
    if (vecScale && vecScale.every((n) => n > 0)) scale = vecScale;
  }
  const rawBeats = record.visibleBeatIds ?? metadata.visibleBeatIds ?? metadata.visible_beat_ids;
  const visibleBeatIds = Array.isArray(rawBeats)
    ? rawBeats.filter((id): id is string => typeof id === 'string' && id.length > 0)
    : null;
  const billboardRaw = record.billboard ?? metadata.billboard;
  const billboard = typeof billboardRaw === 'boolean' ? billboardRaw : true;

  return {
    assetId,
    assetType,
    status,
    url,
    depthMapUrl,
    zoneId,
    position,
    rotationY: Number.isFinite(rotationY) ? rotationY : 0,
    height,
    scale,
    billboard,
    visibleBeatIds,
    assetKind: normalizeAssetKind(assetType),
  };
}

function isBeatAllowed(visibleBeatIds: string[] | null, beatId: string): boolean {
  if (!visibleBeatIds || visibleBeatIds.length === 0) return true;
  return visibleBeatIds.some((id) => id === beatId || beatId.startsWith(`${id}_`));
}

function hexToSrgbVec3(hex: string): THREE.Vector3 {
  const clean = hex.replace('#', '').trim();
  const normalized =
    clean.length === 3
      ? clean
          .split('')
          .map((c) => c + c)
          .join('')
      : clean.padEnd(6, '0').slice(0, 6);
  const value = Number.parseInt(normalized, 16);
  if (!Number.isFinite(value)) return new THREE.Vector3(1, 1, 1);
  return new THREE.Vector3(
    ((value >> 16) & 0xff) / 255,
    ((value >> 8) & 0xff) / 255,
    (value & 0xff) / 255
  );
}

const BG_PLATE_VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const BG_PLATE_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  uniform sampler2D uColorMap;
  uniform sampler2D uDepthMap;
  uniform float uHasDepth;
  uniform float uMood;
  uniform vec2 uUvScale;
  uniform vec2 uParallax;
  uniform vec3 uKeyDay;
  uniform vec3 uShadowDay;
  uniform vec3 uKeyNight;
  uniform vec3 uShadowNight;

  varying vec2 vUv;

  vec3 linearToSrgb(vec3 c) {
    vec3 clamped = max(c, vec3(0.0));
    vec3 lo = clamped * 12.92;
    vec3 hi = 1.055 * pow(max(clamped, vec3(0.0001)), vec3(1.0 / 2.4)) - 0.055;
    return mix(lo, hi, step(vec3(0.0031308), clamped));
  }

  void main() {
    // Slight inward crop keeps edge texels clean while parallax shifts UVs.
    vec2 coverUv = (vUv - 0.5) * uUvScale * 0.94 + 0.5;
    vec2 baseUv = clamp(coverUv, vec2(0.003), vec2(0.997));

    vec3 baseLinear = texture2D(uColorMap, baseUv).rgb;
    float depth = 0.5;
    if (uHasDepth > 0.5) {
      depth = texture2D(uDepthMap, baseUv).r;
    } else {
      // Optional depth map absent: derive gentle pseudo-depth from luminance.
      vec3 baseSrgb = linearToSrgb(baseLinear);
      float luma = dot(baseSrgb, vec3(0.2126, 0.7152, 0.0722));
      depth = clamp(0.25 + luma * 0.6, 0.0, 1.0);
    }

    vec2 shiftedUv = clamp(
      coverUv + uParallax * (0.25 + depth * 0.75) * 0.55,
      vec2(0.003),
      vec2(0.997)
    );
    vec3 linearCol = texture2D(uColorMap, shiftedUv).rgb;
    vec3 col = linearToSrgb(linearCol);

    float lum = dot(col, vec3(0.2126, 0.7152, 0.0722));
    vec3 key = mix(uKeyDay, uKeyNight, uMood);
    vec3 shadow = mix(uShadowDay, uShadowNight, uMood);
    float shadowW = 1.0 - smoothstep(0.08, 0.58, lum);
    float highlightW = smoothstep(0.52, 0.95, lum);

    // Phase 3A split-tone palette: keep day airy, push night_noir cool/noir.
    col = mix(col, col * mix(vec3(1.0), shadow, 0.30), shadowW * mix(0.35, 0.72, uMood));
    col = mix(col, col * mix(vec3(1.0), key, 0.32), highlightW * mix(0.45, 0.68, uMood));

    float saturation = mix(1.04, 0.86, uMood);
    float contrast = mix(1.04, 1.14, uMood);
    col = mix(vec3(lum), col, saturation);
    col = (col - 0.5) * contrast + 0.5;

    // Night-noir palette wash keeps shadows violet-cyan while day stays warm-neutral.
    vec3 nightWash = mix(shadow, vec3(0.55, 0.72, 1.0), 0.35);
    col *= mix(vec3(1.0), nightWash, 0.32 * uMood);

    vec2 vignetteUv = vUv - 0.5;
    float vignette = smoothstep(0.28, 0.82, length(vignetteUv));
    col *= 1.0 - vignette * mix(0.02, 0.19, uMood);
    col *= mix(1.02, 0.90, uMood);

    gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
  }
`;

export class V7AssetLoader {
  readonly root = new THREE.Group();

  private readonly texturePromises = new Map<string, Promise<THREE.Texture | null>>();
  private readonly glbPromises = new Map<string, Promise<THREE.Group | null>>();
  private readonly textures = new Set<THREE.Texture>();
  private readonly geometries = new Set<THREE.BufferGeometry>();
  private readonly materials = new Set<THREE.Material>();
  private readonly outlineBag = new DisposableBag();
  private readonly gltfLoader = new GLTFLoader();
  private readonly warnedKeys = new Set<string>();
  private readonly warningLog: string[] = [];
  private readonly plates: MountedBgPlateV7[] = [];
  private readonly props: MountedPropV7[] = [];
  private readonly heroes: MountedHeroV7[] = [];
  private fallbackDepthTexture: THREE.DataTexture | null = null;
  private disposed = false;

  constructor() {
    this.root.name = '__v7_asset_layer';
  }

  private warnOnce(key: string, message: string): void {
    if (this.warnedKeys.has(key)) return;
    this.warnedKeys.add(key);
    this.warningLog.push(message);
    console.warn(`[V7AssetLoader] ${message}`);
  }

  private trackTexture<T extends THREE.Texture>(texture: T): T {
    this.textures.add(texture);
    return texture;
  }

  private trackGeometry<T extends THREE.BufferGeometry>(geometry: T): T {
    this.geometries.add(geometry);
    return geometry;
  }

  private trackMaterial<T extends THREE.Material>(material: T): T {
    this.materials.add(material);
    return material;
  }

  private getFallbackDepthTexture(): THREE.DataTexture {
    if (!this.fallbackDepthTexture) {
      const data = new Uint8Array([128, 128, 128, 255]);
      const tex = new THREE.DataTexture(data, 1, 1, THREE.RGBAFormat);
      tex.minFilter = THREE.LinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.needsUpdate = true;
      this.fallbackDepthTexture = this.trackTexture(tex);
    }
    return this.fallbackDepthTexture;
  }

  private loadTexture(url: string, colorSpace: THREE.ColorSpace): Promise<THREE.Texture | null> {
    const key = `${colorSpace}:${url}`;
    const cached = this.texturePromises.get(key);
    if (cached) return cached;

    const promise = new Promise<THREE.Texture | null>((resolve) => {
      const loader = new THREE.TextureLoader();
      loader.setCrossOrigin('anonymous');
      loader.load(
        url,
        (texture) => {
          if (this.disposed) {
            texture.dispose();
            resolve(null);
            return;
          }
          texture.colorSpace = colorSpace;
          texture.wrapS = THREE.ClampToEdgeWrapping;
          texture.wrapT = THREE.ClampToEdgeWrapping;
          if (colorSpace === THREE.SRGBColorSpace) {
            texture.minFilter = THREE.LinearMipmapLinearFilter;
            texture.magFilter = THREE.LinearFilter;
            texture.generateMipmaps = true;
          } else {
            texture.minFilter = THREE.LinearFilter;
            texture.magFilter = THREE.LinearFilter;
            texture.generateMipmaps = false;
          }
          texture.anisotropy = 4;
          texture.needsUpdate = true;
          this.trackTexture(texture);
          resolve(texture);
        },
        undefined,
        () => resolve(null)
      );
    });
    this.texturePromises.set(key, promise);
    return promise;
  }

  private normalizeGlbTemplate(gltf: { scene?: THREE.Group; scenes?: THREE.Group[] }): THREE.Group | null {
    const raw = gltf.scene || (gltf.scenes && gltf.scenes[0]);
    if (!raw) return null;
    raw.updateMatrixWorld(true);
    const bounds = new THREE.Box3().setFromObject(raw);
    if (bounds.isEmpty()) return null;
    const size = new THREE.Vector3();
    bounds.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 0.001);
    const normalizeScale = 1.8 / maxDim;
    raw.scale.multiplyScalar(normalizeScale);
    raw.updateMatrixWorld(true);
    const normalizedBounds = new THREE.Box3().setFromObject(raw);
    const center = new THREE.Vector3();
    normalizedBounds.getCenter(center);
    raw.position.x -= center.x;
    raw.position.z -= center.z;
    raw.position.y -= normalizedBounds.min.y;
    raw.updateMatrixWorld(true);

    // Light Phase 3A matte treatment + crisp ink edge outline (no heavy hull on arbitrary GLB).
    raw.traverse((node) => {
      const mesh = node as THREE.Mesh;
      if (!mesh.isMesh) return;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      if (mesh.geometry) {
        this.trackGeometry(mesh.geometry);
      }
      const materialList = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materialList) {
        if (!material) continue;
        this.trackMaterial(material);
        const standard = material as THREE.MeshStandardMaterial;
        if (typeof standard.roughness === 'number') {
          standard.roughness = Math.min(0.92, Math.max(0.68, standard.roughness));
        }
        if (typeof standard.metalness === 'number') {
          standard.metalness = Math.min(0.18, Math.max(0, standard.metalness));
        }
        standard.needsUpdate = true;
      }
      if (mesh.geometry) {
        const positionAttr = mesh.geometry.getAttribute('position');
        if (positionAttr && positionAttr.count > 0 && positionAttr.count <= 5000) {
          try {
            addToonOutline(mesh, this.outlineBag, { useHull: false, thresholdDeg: 32 });
          } catch {
            // Outline is optional; keep the mesh even if edges cannot be extracted.
          }
        }
      }
    });

    const template = new THREE.Group();
    template.name = '__v7_hero_glb_template';
    template.add(raw);
    return template;
  }

  private loadGlbTemplate(url: string): Promise<THREE.Group | null> {
    const cached = this.glbPromises.get(url);
    if (cached) return cached;
    const promise = new Promise<THREE.Group | null>((resolve) => {
      this.gltfLoader.load(
        url,
        (gltf) => {
          if (this.disposed) {
            resolve(null);
            return;
          }
          try {
            resolve(this.normalizeGlbTemplate(gltf));
          } catch {
            resolve(null);
          }
        },
        undefined,
        () => resolve(null)
      );
    });
    this.glbPromises.set(url, promise);
    return promise;
  }

  private mountEmptySlot(asset: NormalizedAssetV7): void {
    const slot = new THREE.Group();
    slot.name = `asset_slot_${asset.assetType || 'unknown'}_${asset.assetId}`;
    slot.userData = { assetId: asset.assetId, assetType: asset.assetType, missing: true };
    this.root.add(slot);
  }

  private async mountBgPlate(asset: NormalizedAssetV7): Promise<boolean> {
    if (!asset.url) return false;
    const colorTexture = await this.loadTexture(asset.url, THREE.SRGBColorSpace);
    if (!colorTexture) {
      this.warnOnce(
        `bg:${asset.assetId}`,
        `bg_plate "${asset.assetId}" failed to load (${asset.url}); leaving clean empty background slot.`
      );
      return false;
    }
    let depthTexture: THREE.Texture | null = null;
    if (asset.depthMapUrl) {
      depthTexture = await this.loadTexture(asset.depthMapUrl, THREE.NoColorSpace);
      if (!depthTexture) {
        this.warnOnce(
          `depth:${asset.assetId}`,
          `bg_plate "${asset.assetId}" depth map unavailable (${asset.depthMapUrl}); using synthetic luminance parallax.`
        );
      }
    }
    const image = colorTexture.image as { width?: number; height?: number } | null;
    const texW = Math.max(1, Number(image?.width) || 9);
    const texH = Math.max(1, Number(image?.height) || 16);

    const dayPalette = LOOK_DEV_PALETTES.day_dramatic;
    const nightPalette = LOOK_DEV_PALETTES.night_noir;
    const material = this.trackMaterial(
      new THREE.ShaderMaterial({
        uniforms: {
          uColorMap: { value: colorTexture },
          uDepthMap: { value: depthTexture || this.getFallbackDepthTexture() },
          uHasDepth: { value: depthTexture ? 1.0 : 0.0 },
          uMood: { value: 0.0 },
          uUvScale: { value: new THREE.Vector2(1, 1) },
          uParallax: { value: new THREE.Vector2(0, 0) },
          uKeyDay: { value: hexToSrgbVec3(dayPalette.keyHex) },
          uShadowDay: { value: hexToSrgbVec3(dayPalette.shadowHex) },
          uKeyNight: { value: hexToSrgbVec3(nightPalette.keyHex) },
          uShadowNight: { value: hexToSrgbVec3(nightPalette.shadowHex) },
        },
        vertexShader: BG_PLATE_VERTEX_SHADER,
        fragmentShader: BG_PLATE_FRAGMENT_SHADER,
        depthTest: false,
        depthWrite: false,
        transparent: false,
        fog: false,
      })
    );
    const geometry = this.trackGeometry(new THREE.PlaneGeometry(1, 1));
    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = `bg_plate_${asset.assetId}`;
    mesh.renderOrder = -1000;
    mesh.frustumCulled = false;

    const group = new THREE.Group();
    group.name = `bg_plate_root_${asset.assetId}`;
    group.add(mesh);
    group.visible = false;
    this.root.add(group);
    this.plates.push({
      assetId: asset.assetId,
      zoneId: asset.zoneId,
      group,
      mesh,
      material,
      textureAspect: texW / texH,
    });
    return true;
  }

  private async mountProp25d(asset: NormalizedAssetV7): Promise<boolean> {
    if (!asset.url) return false;
    const texture = await this.loadTexture(asset.url, THREE.SRGBColorSpace);
    if (!texture) {
      this.warnOnce(
        `prop:${asset.assetId}`,
        `prop_25d "${asset.assetId}" failed to load (${asset.url}); leaving clean empty prop slot.`
      );
      return false;
    }
    const image = texture.image as { width?: number; height?: number } | null;
    const texW = Math.max(1, Number(image?.width) || 1);
    const texH = Math.max(1, Number(image?.height) || 1);
    const aspect = texW / texH;
    let height = asset.height ?? 1.6;
    if (typeof asset.scale === 'number' && asset.scale > 0) height *= asset.scale;
    height = Math.min(6.0, Math.max(0.2, height));
    const width = height * aspect;

    const geometry = this.trackGeometry(new THREE.PlaneGeometry(1, 1));
    const material = this.trackMaterial(
      new THREE.MeshBasicMaterial({
        map: texture,
        color: PROP_TINT_DAY.clone(),
        transparent: false,
        alphaTest: 0.3,
        depthWrite: true,
        side: THREE.DoubleSide,
        toneMapped: false,
        polygonOffset: true,
        polygonOffsetFactor: -1,
        polygonOffsetUnits: -1,
      })
    );
    const mesh = new THREE.Mesh(geometry, material);
    mesh.name = `prop_25d_mesh_${asset.assetId}`;
    mesh.scale.set(width, height, 1);
    // Anchor bottom edge on the floor (`y = 0` in local pivot space).
    mesh.position.set(0, height / 2, 0);

    const root = new THREE.Group();
    root.name = `prop_25d_${asset.assetId}`;
    root.position.set(asset.position[0], asset.position[1] + 0.01, asset.position[2]);
    root.rotation.y = asset.rotationY;
    root.add(mesh);
    root.visible = false;
    this.root.add(root);
    this.props.push({
      assetId: asset.assetId,
      zoneId: asset.zoneId,
      visibleBeatIds: asset.visibleBeatIds,
      root,
      material,
      billboard: asset.billboard,
      baseRotationY: asset.rotationY,
    });
    return true;
  }

  private async mountHeroGlb(asset: NormalizedAssetV7): Promise<boolean> {
    if (!asset.url) return false;
    const template = await this.loadGlbTemplate(asset.url);
    if (!template) {
      this.warnOnce(
        `hero:${asset.assetId}`,
        `hero_glb "${asset.assetId}" failed to load (${asset.url}); leaving clean empty hero slot.`
      );
      return false;
    }
    const root = new THREE.Group();
    root.name = `hero_glb_${asset.assetId}`;
    const instance = template.clone(true);
    root.add(instance);
    root.position.set(asset.position[0], asset.position[1], asset.position[2]);
    if (Array.isArray(asset.scale)) {
      root.scale.set(asset.scale[0], asset.scale[1], asset.scale[2]);
    } else if (typeof asset.scale === 'number' && asset.scale > 0) {
      root.scale.setScalar(asset.scale);
    }
    root.rotation.y = asset.rotationY;
    root.visible = false;
    this.root.add(root);
    this.heroes.push({
      assetId: asset.assetId,
      zoneId: asset.zoneId,
      visibleBeatIds: asset.visibleBeatIds,
      root,
    });
    return true;
  }

  async mountStoryboard(storyboard: StoryboardV7): Promise<AssetLoaderSummaryV7> {
    const rawAssets = Array.isArray(storyboard.assets) ? storyboard.assets : [];
    let loaded = 0;
    let missing = 0;

    for (let index = 0; index < rawAssets.length; index++) {
      if (this.disposed) break;
      const raw = rawAssets[index];
      if (!raw || typeof raw !== 'object') continue;
      const asset = normalizeAssetV7(raw, index);
      if (!asset.assetKind) {
        this.warnOnce(
          `type:${asset.assetId}`,
          `asset "${asset.assetId}" has unsupported type "${asset.assetType || 'unknown'}"; skipped.`
        );
        missing += 1;
        continue;
      }
      if (!READY_STATUSES.has(asset.status)) {
        this.warnOnce(
          `status:${asset.assetId}`,
          `${asset.assetKind} "${asset.assetId}" is missing (status=${asset.status}); leaving clean empty slot.`
        );
        this.mountEmptySlot(asset);
        missing += 1;
        continue;
      }
      if (!asset.url) {
        this.warnOnce(
          `url:${asset.assetId}`,
          `${asset.assetKind} "${asset.assetId}" has no artifact URL; leaving clean empty slot.`
        );
        this.mountEmptySlot(asset);
        missing += 1;
        continue;
      }

      let ok = false;
      if (asset.assetKind === 'bg_plate') ok = await this.mountBgPlate(asset);
      else if (asset.assetKind === 'prop_25d') ok = await this.mountProp25d(asset);
      else if (asset.assetKind === 'hero_glb') ok = await this.mountHeroGlb(asset);

      if (ok) {
        loaded += 1;
      } else {
        this.mountEmptySlot(asset);
        missing += 1;
      }
    }

    return { loaded, missing, warnings: this.warningLog.slice() };
  }

  hasActiveBgPlate(zoneId: string): boolean {
    const hasZoneSpecific = this.plates.some((plate) => plate.zoneId === zoneId);
    return this.plates.some(
      (plate) =>
        plate.group.visible &&
        plate.mesh.visible &&
        (plate.zoneId === zoneId || (plate.zoneId === null && !hasZoneSpecific))
    );
  }

  hasBackdropFor(zoneId: string): boolean {
    const hasZoneSpecific = this.plates.some((plate) => plate.zoneId === zoneId);
    return hasZoneSpecific || this.plates.some((plate) => plate.zoneId === null && !hasZoneSpecific);
  }

  update(options: {
    timeSec: number;
    beat: BeatV7;
    camera: THREE.PerspectiveCamera;
    mood: LookDevMoodV7;
    activeZoneId?: string;
    focusPosition?: THREE.Vector3;
  }): void {
    if (this.disposed) return;
    const { beat, camera, mood } = options;
    const activeZoneId = options.activeZoneId || beat.zoneId || '';
    const moodValue = mood === 'night_noir' ? 1.0 : 0.0;

    // 1. Background plates: camera-following 9:16 cover plane behind the whole scene.
    const hasZonePlate = this.plates.some(
      (plate) => plate.zoneId !== null && plate.zoneId === activeZoneId
    );
    const camAspect = Math.max(0.1, camera.aspect || 9 / 16);
    const plateHeight =
      2 * Math.tan(THREE.MathUtils.degToRad(camera.fov * 0.5)) * PLATE_DISTANCE * PLATE_OVERSCAN;
    const plateWidth = plateHeight * camAspect;
    const focusDistance = options.focusPosition
      ? Math.max(0.1, camera.position.distanceTo(options.focusPosition))
      : PLATE_DISTANCE;
    // Keep the 2.5D backdrop moving subtly with the subject's camera dolly.
    // The existing shader clamp and inward crop keep the image edge-to-edge.
    const plateZoom = THREE.MathUtils.clamp(PLATE_DISTANCE / focusDistance, 0.94, 1.12);
    const parallaxX = THREE.MathUtils.clamp(camera.position.x * 0.016, -0.045, 0.045);
    const parallaxY = THREE.MathUtils.clamp(
      (camera.position.y - 3.0) * 0.012 + (camera.position.z - 8.0) * 0.004,
      -0.04,
      0.04
    );

    for (const plate of this.plates) {
      const visible = plate.zoneId === activeZoneId || (plate.zoneId === null && !hasZonePlate);
      plate.group.visible = visible;
      if (!visible) continue;
      plate.group.position.copy(camera.position);
      plate.group.quaternion.copy(camera.quaternion);
      plate.mesh.position.set(0, 0, -PLATE_DISTANCE);
      plate.mesh.scale.set(plateWidth, plateHeight, 1);
      const uniforms = plate.material.uniforms;
      uniforms.uMood.value = moodValue * 0.28;
      (uniforms.uParallax.value as THREE.Vector2).set(parallaxX, parallaxY);
      const uvScale = uniforms.uUvScale.value as THREE.Vector2;
      if (camAspect > plate.textureAspect) {
        uvScale.set(1 / plateZoom, (plate.textureAspect / camAspect) / plateZoom);
      } else {
        uvScale.set((camAspect / plate.textureAspect) / plateZoom, 1 / plateZoom);
      }
    }

    // 2. 2.5D prop billboards: floor-anchored, beat/zone gated, subtle per-mood light tint.
    const propTint = mood === 'night_noir' ? PROP_TINT_NIGHT : PROP_TINT_DAY;
    for (const prop of this.props) {
      const zoneMatch = prop.zoneId === null || prop.zoneId === activeZoneId;
      const beatMatch = isBeatAllowed(prop.visibleBeatIds, beat.beatId);
      prop.root.visible = zoneMatch && beatMatch;
      if (!prop.root.visible) continue;
      if (prop.billboard) {
        const dx = camera.position.x - prop.root.position.x;
        const dz = camera.position.z - prop.root.position.z;
        prop.root.rotation.y = Math.atan2(dx, dz) + prop.baseRotationY;
      }
      prop.material.color.copy(propTint);
    }

    // 3. Hero GLB instances: static grounded placement, beat/zone gated.
    for (const hero of this.heroes) {
      const zoneMatch = hero.zoneId === null || hero.zoneId === activeZoneId;
      const beatMatch = isBeatAllowed(hero.visibleBeatIds, beat.beatId);
      hero.root.visible = zoneMatch && beatMatch;
    }
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.root.removeFromParent();
    this.root.clear();
    this.plates.length = 0;
    this.props.length = 0;
    this.heroes.length = 0;
    this.texturePromises.clear();
    this.glbPromises.clear();
    this.outlineBag.disposeAll();
    for (const texture of this.textures) texture.dispose();
    this.textures.clear();
    for (const geometry of this.geometries) geometry.dispose();
    this.geometries.clear();
    for (const material of this.materials) material.dispose();
    this.materials.clear();
    this.fallbackDepthTexture = null;
  }
}
