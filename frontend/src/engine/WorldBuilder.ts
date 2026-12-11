import * as THREE from 'three';
import { PainterlyTextureLibrary } from '../engine25d/painterlyTextures';
import { addInkContourEdges } from '../engine25d/architecturalSets';
import { createVolumetricLightShaft, evaluateHorrorLightFlicker } from '../engine25d/lightingRig';
import { sanitizeSvgString } from '../engine25d/propBuilder';
import type {
  DioramaLayerV2,
  PropAnimationV2,
  StoryboardV2,
  VfxCueV2,
  VisualBeatV2,
  WorldZoneSpecV2,
  ZoneInteractiveProp,
} from '../schema/storyboardV2';

/**
 * Engine V2 Persistent Shared Multi-Zone 3D World Builder (`src/engine/WorldBuilder.ts`)
 *
 * Builds ONE unified Three.js Scene Graph containing ALL `world.zones[]` placed at their
 * real 3D `worldOffset: [x, y, z]` coordinates (ZERO scene teardown between beats!).
 *
 * Features:
 *  - Rich hand-painted Canvas textures + `#1A1614` ink contour edges (`addInkContourEdges`)
 *    across 12+ generalized dynamic themes (NEVER bare flat boxes!).
 *  - True 3D Interactive Props with deterministic keyframe physics (`hinge_door`, `flip_counter`,
 *    `wheel_spin`, `chair_slide`, `clock_hands`, `oil_lamp_flicker`, `gravity_shatter`, `ship_pitch`).
 *  - Attachment Anchor Registry (`driver_seat`, `behind_desk`, `on_balcony`, `standing`) so
 *    `CharacterRig25D` sits physically inside cars or behind desks/altars/railings with genuine
 *    hardware Z-depth occlusion.
 *  - Atmospheric VFX layer (`slanted_rain`, `drifting_fog`, `light_dust_motes`, `incense_smoke`,
 *    `vehicle_exhaust_smoke`, `ship_funnel_smoke`, `sparks_burst`, `metal_glint`).
 *  - Strict `.dispose()` cleanup for M3 8GB RAM discipline.
 */

export interface AttachmentSlotTransform {
  worldPos: THREE.Vector3;
  rotationY: number;
}

interface InteractivePropHandle {
  id: string;
  kind: ZoneInteractiveProp['kind'];
  zoneId: string;
  root: THREE.Group;
  doorPivot?: THREE.Group;
  wheels?: THREE.Object3D[];
  clockHands?: { hour: THREE.Object3D; min: THREE.Object3D; sec: THREE.Object3D };
  lampLight?: THREE.PointLight;
  lampHalo?: THREE.Sprite;
  lampFlame?: THREE.Mesh;
  flipBoard?: {
    canvas: HTMLCanvasElement;
    ctx: CanvasRenderingContext2D;
    texture: THREE.CanvasTexture;
    flapMesh: THREE.Mesh;
    label: string;
    lastRenderedText: string;
  };
  speedometer?: {
    needlePivot: THREE.Group;
    readoutCanvas: HTMLCanvasElement;
    readoutCtx: CanvasRenderingContext2D;
    readoutTex: THREE.CanvasTexture;
    label: string;
    lastVal: string;
  };
  customSvgMat?: THREE.MeshStandardMaterial;
  customSvgRaw?: string;
  basePos: THREE.Vector3;
  baseRotY: number;
  slots: Record<string, THREE.Object3D>;
}

interface ZoneRuntimeHandle {
  spec: WorldZoneSpecV2;
  group: THREE.Group;
  worldOffset: THREE.Vector3;
  accentLight: THREE.PointLight;
  roadStripeMeshes: THREE.Mesh[];
  oceanMesh?: THREE.Mesh;
  oceanBaseY?: Float32Array;
}

function createPainterlyWoodWallCanvas(baseHex: string, plankHex: string, seed: number): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 512, 512);

  // Hand-painted vertical wooden wall planks with warm/cool brush grain & dark ink gaps
  const plankW = 64;
  let s = seed >>> 0;
  const rand = () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
  for (let x = 0; x < 512; x += plankW) {
    ctx.fillStyle = rand() > 0.5 ? baseHex : plankHex;
    ctx.fillRect(x + 2, 0, plankW - 4, 512);
    // Subtle wood grain lines
    ctx.strokeStyle = 'rgba(26, 22, 20, 0.24)';
    ctx.lineWidth = 2;
    for (let g = 0; g < 6; g++) {
      const gx = x + 8 + g * 9 + (rand() - 0.5) * 4;
      ctx.beginPath();
      ctx.moveTo(gx, 0);
      ctx.bezierCurveTo(gx + 4, 170, gx - 4, 340, gx, 512);
      ctx.stroke();
    }
    // Crisp dark ink plank gap
    ctx.fillStyle = '#1A1614';
    ctx.fillRect(x, 0, 3.5, 512);
  }
  // Horizontal timber beam shadow at top & bottom AO
  const topAO = ctx.createLinearGradient(0, 0, 0, 96);
  topAO.addColorStop(0, 'rgba(13, 19, 38, 0.65)');
  topAO.addColorStop(1, 'rgba(13, 19, 38, 0)');
  ctx.fillStyle = topAO;
  ctx.fillRect(0, 0, 512, 96);

  const botAO = ctx.createLinearGradient(0, 420, 0, 512);
  botAO.addColorStop(0, 'rgba(13, 19, 38, 0)');
  botAO.addColorStop(1, 'rgba(13, 19, 38, 0.68)');
  ctx.fillStyle = botAO;
  ctx.fillRect(0, 420, 512, 92);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.repeat.set(2, 1);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function createHighwayAsphaltTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#313644';
  ctx.fillRect(0, 0, 512, 512);

  // Subtle painted asphalt grain
  let s = 77112 >>> 0;
  for (let i = 0; i < 1400; i++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    const x = s % 512;
    s = (s * 1664525 + 1013904223) >>> 0;
    const y = s % 512;
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255,255,255,0.04)' : 'rgba(15,18,28,0.12)';
    ctx.fillRect(x, y, 4, 8);
  }
  // Solid outer shoulder lines + dashed yellow center lane markings
  ctx.fillStyle = '#EAE6D8';
  ctx.fillRect(28, 0, 12, 512);
  ctx.fillRect(472, 0, 12, 512);
  ctx.fillStyle = '#F2B830';
  for (let y = 20; y < 512; y += 112) {
    ctx.fillRect(172, y, 10, 64);
    ctx.fillRect(330, y, 10, 64);
  }

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(1, 7);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function createAltarPortraitTexture(): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 320;
  const ctx = c.getContext('2d')!;
  // Sepia aged vintage photo background
  const g = ctx.createRadialGradient(128, 120, 14, 128, 160, 185);
  g.addColorStop(0, '#7D6A56');
  g.addColorStop(0.7, '#3E332C');
  g.addColorStop(1, '#1A1618');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 320);

  // Antique Vietnamese áo dài silhouette & eerie pale portrait face
  ctx.fillStyle = '#1E1B24';
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.ellipse(128, 290, 82, 95, 0, Math.PI, 0);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#D9C5A9';
  ctx.beginPath();
  ctx.ellipse(128, 132, 42, 54, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Traditional bun hair
  ctx.fillStyle = '#241F26';
  ctx.beginPath();
  ctx.arc(128, 72, 24, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Intense staring dark eyes with subtle unsettling glint
  for (const ex of [110, 146]) {
    ctx.fillStyle = '#F3EAD8';
    ctx.beginPath();
    ctx.ellipse(ex, 128, 11, 8, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 3;
    ctx.stroke();
    ctx.fillStyle = '#1A1614';
    ctx.beginPath();
    ctx.arc(ex, 128, 4.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#FFE4A8';
    ctx.beginPath();
    ctx.arc(ex - 1.5, 126.5, 1.8, 0, Math.PI * 2);
    ctx.fill();
  }

  // Subtle crack line across portrait glass
  ctx.strokeStyle = 'rgba(235, 224, 200, 0.35)';
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(42, 24);
  ctx.lineTo(94, 112);
  ctx.lineTo(138, 198);
  ctx.lineTo(192, 290);
  ctx.stroke();

  // Ornate carved gold-lacquer inner border
  ctx.strokeStyle = '#C9953B';
  ctx.lineWidth = 12;
  ctx.strokeRect(8, 8, 240, 304);
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 5;
  ctx.strokeRect(14, 14, 228, 292);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

function drawFlipCounterCanvas(
  ctx: CanvasRenderingContext2D,
  label: string,
  valueStr: string,
  flipPhase: number // 0..1 mid-flip shadow cue
): void {
  const w = 512;
  const h = 320;
  // Dark steel mechanical housing
  ctx.fillStyle = '#1F2430';
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 14;
  ctx.strokeRect(7, 7, w - 14, h - 14);

  // Header stripe
  ctx.fillStyle = '#D9822B';
  ctx.fillRect(20, 20, w - 40, 58);
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 5;
  ctx.strokeRect(20, 20, w - 40, 58);
  ctx.fillStyle = '#1A1614';
  ctx.font = '900 32px "Montserrat", Arial, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText((label || 'SỐ LƯỢNG').toUpperCase().slice(0, 18), w / 2, 50);

  // 3 mechanical split-flap cards
  const chars = valueStr.padStart(3, '0').slice(-3).split('');
  const cardW = 134;
  const cardH = 192;
  const startX = 34;
  const cardY = 98;

  chars.forEach((ch, idx) => {
    const cx = startX + idx * (cardW + 20);
    // Card background with split-flap shading
    const g = ctx.createLinearGradient(0, cardY, 0, cardY + cardH);
    g.addColorStop(0.0, '#FFF8E8');
    g.addColorStop(0.49, '#EFE4CC');
    g.addColorStop(0.51, '#DFD2B6');
    g.addColorStop(1.0, '#F6ECD8');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.roundRect(cx, cardY, cardW, cardH, 14);
    ctx.fill();
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 7;
    ctx.stroke();

    // Subtle soft split crease BEHIND the digit (NEVER an opaque black bar cutting through the number!)
    ctx.fillStyle = 'rgba(26, 22, 20, 0.14)';
    ctx.fillRect(cx + 6, cardY + cardH * 0.5 - 1, cardW - 12, 2);

    // Big bold vintage mechanical digit (100% unobstructed!)
    ctx.fillStyle = '#1A1614';
    ctx.font = '900 124px "Montserrat", "Arial Black", sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(ch, cx + cardW * 0.5, cardY + cardH * 0.52);

    if (flipPhase > 0.05 && flipPhase < 0.95) {
      const shade = Math.sin(flipPhase * Math.PI) * 0.22;
      ctx.fillStyle = `rgba(20, 24, 42, ${shade.toFixed(2)})`;
      ctx.fillRect(cx + 3, cardY + cardH * 0.5 + 2, cardW - 6, cardH * 0.5 - 5);
    }
  });
}

function createHighwaySignTexture(label: string): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 1024;
  c.height = 280;
  const ctx = c.getContext('2d')!;
  ctx.fillStyle = '#156A46';
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.strokeStyle = '#FFFFFF';
  ctx.lineWidth = 16;
  ctx.strokeRect(18, 18, c.width - 36, c.height - 36);
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 8;
  ctx.strokeRect(4, 4, c.width - 8, c.height - 8);

  const txt = (label || 'CAO TỐC ĐÔ THỊ · 80 KM/H').toUpperCase().slice(0, 28);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 54px "Montserrat", Arial, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(txt, c.width * 0.5, 112);

  // Clean downward lane arrows
  ctx.fillStyle = '#FFE169';
  for (const ax of [260, 512, 764]) {
    ctx.beginPath();
    ctx.moveTo(ax, 232);
    ctx.lineTo(ax - 26, 194);
    ctx.lineTo(ax - 10, 194);
    ctx.lineTo(ax - 10, 168);
    ctx.lineTo(ax + 10, 168);
    ctx.lineTo(ax + 10, 194);
    ctx.lineTo(ax + 26, 194);
    ctx.closePath();
    ctx.fill();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function drawSpeedometerCanvas(ctx: CanvasRenderingContext2D, label: string, kmhStr: string): void {
  const w = 512;
  const h = 512;
  ctx.clearRect(0, 0, w, h);
  const cx = 256;
  const cy = 256;

  // Metallic dark bezel
  ctx.fillStyle = '#1D2432';
  ctx.beginPath();
  ctx.arc(cx, cy, 240, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 14;
  ctx.stroke();

  // Cream/charcoal analog dial face
  const g = ctx.createRadialGradient(cx, cy - 30, 18, cx, cy, 212);
  g.addColorStop(0, '#283244');
  g.addColorStop(1, '#151B26');
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(cx, cy, 212, 0, Math.PI * 2);
  ctx.fill();

  // Red danger zone arc (90–120 km/h)
  ctx.strokeStyle = '#E63946';
  ctx.lineWidth = 18;
  ctx.beginPath();
  ctx.arc(cx, cy, 178, -Math.PI * 0.15, Math.PI * 0.22);
  ctx.stroke();

  // Tick marks & numbers 0..120
  for (let i = 0; i <= 12; i++) {
    const t = i / 12;
    const ang = THREE.MathUtils.degToRad(135 + t * 270);
    const x0 = cx + Math.cos(ang) * 155;
    const y0 = cy + Math.sin(ang) * 155;
    const x1 = cx + Math.cos(ang) * 190;
    const y1 = cy + Math.sin(ang) * 190;
    ctx.strokeStyle = i >= 9 ? '#FF6B6B' : '#F4EFE4';
    ctx.lineWidth = i % 2 === 0 ? 7 : 4;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    if (i % 2 === 0) {
      ctx.fillStyle = '#F4EFE4';
      ctx.font = '800 28px "Montserrat", Arial, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(i * 10), cx + Math.cos(ang) * 124, cy + Math.sin(ang) * 124);
    }
  }

  // Digital readout pill at bottom
  ctx.fillStyle = '#0D131D';
  ctx.beginPath();
  ctx.roundRect(cx - 88, cy + 72, 176, 68, 12);
  ctx.fill();
  ctx.strokeStyle = '#FFB84D';
  ctx.lineWidth = 4;
  ctx.stroke();
  ctx.fillStyle = '#FFE169';
  ctx.font = '900 44px "Montserrat", Arial, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(kmhStr.slice(0, 4), cx, cy + 106);

  ctx.fillStyle = '#9EC5E8';
  ctx.font = '800 22px "Montserrat", Arial, sans-serif';
  ctx.fillText((label || 'KM/H').toUpperCase().slice(0, 12), cx, cy + 168);
}

async function rasterizeHighResSvgTexture(rawSvg: string, size = 1024): Promise<THREE.CanvasTexture | null> {
  const safe = sanitizeSvgString(rawSvg);
  if (!safe) return null;
  const blob = new Blob([safe], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = (e) => reject(e);
      el.src = url;
    });
    const c = document.createElement('canvas');
    c.width = size;
    c.height = size;
    const ctx = c.getContext('2d')!;
    ctx.clearRect(0, 0, size, size);
    ctx.drawImage(img, 0, 0, size, size);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    tex.needsUpdate = true;
    return tex;
  } catch {
    return null;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function createSmoothGradientSkyMaterial(
  topHex: string,
  midHex: string,
  horHex: string,
  showStars: boolean,
  showSun: boolean
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    uniforms: {
      uTopColor: { value: new THREE.Color(topHex) },
      uMidColor: { value: new THREE.Color(midHex) },
      uHorColor: { value: new THREE.Color(horHex) },
      uShowStars: { value: showStars ? 1.0 : 0.0 },
      uShowSun: { value: showSun ? 1.0 : 0.0 },
    },
    vertexShader: `
      varying vec3 vWorldDir;
      void main() {
        vWorldDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uTopColor;
      uniform vec3 uMidColor;
      uniform vec3 uHorColor;
      uniform float uShowStars;
      uniform float uShowSun;
      varying vec3 vWorldDir;

      float hash21(vec2 p) {
        p = fract(p * vec2(123.34, 456.21));
        p += dot(p, p + 45.32);
        return fract(p.x * p.y);
      }

      void main() {
        vec3 d = normalize(vWorldDir);
        float h = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);
        // Ultra-smooth 3-stop atmospheric sky gradient (ZERO banding, ZERO pixel blocks!)
        vec3 col = mix(uHorColor, uMidColor, smoothstep(0.46, 0.66, h));
        col = mix(col, uTopColor, smoothstep(0.64, 0.96, h));

        // Soft stylized cloud bands in upper-mid sky
        float cloudBand = sin(d.x * 6.5 + d.z * 3.2) * cos(d.z * 5.1 - d.x * 2.4);
        float cloudMask = smoothstep(0.52, 0.72, h) * (1.0 - smoothstep(0.75, 0.94, h));
        col += vec3(0.08, 0.07, 0.06) * smoothstep(0.25, 0.85, cloudBand) * cloudMask * (0.4 + 0.6 * uShowSun);

        // Crisp procedural pinprick stars for night/horror/cosmos skies
        if (uShowStars > 0.5 && d.y > 0.08) {
          vec2 uv = floor((d.xz / (d.y + 0.35)) * 180.0);
          float r = hash21(uv);
          if (r > 0.994) {
            col += vec3(0.85, 0.92, 1.0) * smoothstep(0.08, 0.35, d.y);
          }
        }

        // Soft warm atmospheric solar glow near horizon
        if (uShowSun > 0.5) {
          vec3 sunDir = normalize(vec3(-0.35, 0.24, -0.9));
          float sd = max(0.0, dot(d, sunDir));
          col += vec3(1.0, 0.86, 0.58) * pow(sd, 18.0) * 0.45;
        }

        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
}

function createSoftHaloTexture(innerRgba: string, outerRgba: string): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext('2d')!;
  const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 62);
  g.addColorStop(0.0, innerRgba);
  g.addColorStop(0.45, outerRgba);
  g.addColorStop(1.0, 'rgba(0,0,0,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

export class WorldBuilder {
  public readonly rootGroup = new THREE.Group();
  public readonly texLib = new PainterlyTextureLibrary();

  private readonly geometries: THREE.BufferGeometry[] = [];
  private readonly materials: THREE.Material[] = [];
  private readonly textures: THREE.Texture[] = [];

  private readonly zones = new Map<string, ZoneRuntimeHandle>();
  private readonly props = new Map<string, InteractivePropHandle>();
  private readonly vfxGroup = new THREE.Group();
  private pendingSvgMounts: Array<{ svg: string; mat: THREE.MeshStandardMaterial | THREE.MeshBasicMaterial; size: number }> = [];

  // Global sky & atmospheric lighting handles
  private skyMat: THREE.ShaderMaterial | null = null;
  private hemiLight: THREE.HemisphereLight | null = null;
  private dirLight: THREE.DirectionalLight | null = null;
  private rimLight: THREE.DirectionalLight | null = null;

  // Pooled atmospheric VFX particles
  private rainLines: THREE.LineSegments | null = null;
  private rainBasePos: Float32Array | null = null;
  private dustPoints: THREE.Points | null = null;
  private dustBasePos: Float32Array | null = null;
  private smokeSprites: THREE.Sprite[] = [];

  constructor(private readonly scene: THREE.Scene) {
    this.rootGroup.name = 'PersistentSharedWorldV2';
    this.vfxGroup.name = 'AtmosphericVfxV2';
    this.rootGroup.add(this.vfxGroup);
    this.scene.add(this.rootGroup);
  }

  /**
   * Builds ALL `world.zones[]` once into the persistent 3D Scene Graph at their real
   * `worldOffset: [x, y, z]` coordinates so the camera can fly seamlessly across the world!
   */
  public buildWorld(storyboard: StoryboardV2): void {
    this.clear();

    const firstZone = storyboard.world.zones[0];
    this.setupGlobalAtmosphere(firstZone);

    for (let i = 0; i < storyboard.world.zones.length; i++) {
      const zSpec = storyboard.world.zones[i];
      this.buildZone(zSpec, i);
    }

    this.buildAtmosphericVfxPools();
  }

  /**
   * Asynchronously rasterizes ALL sanitized SVG diorama layers (`dioramaLayers[]`) and
   * bespoke `custom_svg_prop` meshes at crisp 1024px resolution BEFORE frame 0 renders!
   */
  public async prepareSvgAssets(): Promise<void> {
    const queue = this.pendingSvgMounts.splice(0, this.pendingSvgMounts.length);
    await Promise.all(
      queue.map(async (item) => {
        const tex = await rasterizeHighResSvgTexture(item.svg, item.size);
        if (tex) {
          this.textures.push(tex);
          item.mat.map = tex;
          item.mat.needsUpdate = true;
        }
      })
    );
  }

  public getZoneWorldOffset(zoneId: string): THREE.Vector3 {
    const z = this.zones.get(zoneId);
    if (z) return z.worldOffset.clone();
    const first = this.zones.values().next().value;
    return first ? first.worldOffset.clone() : new THREE.Vector3(0, 0, 0);
  }

  public getPropWorldPosition(propId: string): THREE.Vector3 | null {
    const p = this.props.get(propId);
    if (!p) return null;
    const out = new THREE.Vector3();
    p.root.getWorldPosition(out);
    if (p.kind === 'flip_counter_board') out.y += 0.25;
    else if (p.kind === 'framed_altar_portrait') out.y += 0.1;
    else if (p.kind === 'oil_lamp') out.y += 0.18;
    else out.y += 0.9;
    return out;
  }

  /**
   * Resolves exact world-space attachment transform for `CharacterRig25D` (`attachedTo` + `attachSlot`)
   * so characters sit physically INSIDE cars or BEHIND desks/altars/railings with genuine Z-depth occlusion!
   */
  public getAttachmentTransform(
    zoneId: string,
    propId: string | null | undefined,
    attachSlot: string | undefined,
    fallbackLocalPos: [number, number, number]
  ): AttachmentSlotTransform {
    if (propId) {
      const p = this.props.get(propId);
      if (p) {
        const slotObj = (attachSlot && p.slots[attachSlot]) || p.slots['default'];
        if (slotObj) {
          p.root.updateMatrixWorld(true);
          const worldPos = new THREE.Vector3();
          slotObj.getWorldPosition(worldPos);
          return { worldPos, rotationY: p.root.rotation.y };
        }
      }
    }
    const zOff = this.getZoneWorldOffset(zoneId);
    return {
      worldPos: new THREE.Vector3(
        zOff.x + fallbackLocalPos[0],
        zOff.y + fallbackLocalPos[1],
        zOff.z + fallbackLocalPos[2]
      ),
      rotationY: 0,
    };
  }

  private setupGlobalAtmosphere(primaryZone: WorldZoneSpecV2): void {
    const mood = primaryZone.lightingMood;
    const isDay = mood === 'golden_daylight';
    const isHorror = mood === 'oil_lamp_flicker' || mood === 'moonlit_cold';
    const isSciFi = mood === 'neon_sci_fi';

    const fogHex = isDay ? 0x9ec0df : isHorror ? 0x16223c : isSciFi ? 0x14243e : 0x18253e;
    this.scene.background = new THREE.Color(fogHex);
    this.scene.fog = new THREE.FogExp2(fogHex, isHorror ? 0.014 : 0.0075);

    // Smooth GLSL Shader Gradient Sky Dome (ZERO pixelation / ZERO blocky skybox artifacts!)
    const skyTop = isDay ? '#2666C2' : isHorror ? '#0C1630' : isSciFi ? '#0D1838' : '#121D38';
    const skyMid = isDay ? '#76B4EA' : isHorror ? '#1C2E52' : isSciFi ? '#1E355B' : '#263B60';
    const skyHor = isDay ? '#FDE4BA' : isHorror ? '#2F466C' : isSciFi ? '#2E6282' : '#6A84A8';
    const skyGeo = new THREE.SphereGeometry(185, 36, 24);
    this.skyMat = createSmoothGradientSkyMaterial(skyTop, skyMid, skyHor, !isDay, isDay);
    this.geometries.push(skyGeo);
    this.materials.push(this.skyMat);
    const skyDome = new THREE.Mesh(skyGeo, this.skyMat);
    this.rootGroup.add(skyDome);

    // Motivated colored lighting (ZERO #000000 crushed night shadows! Cool moonlight rim keeps night wood legible!)
    this.hemiLight = new THREE.HemisphereLight(
      isDay ? 0xfff2dc : isHorror ? 0x82b2e6 : 0xa6d0fa,
      isDay ? 0x3b486b : 0x243050,
      isDay ? 1.48 : isHorror ? 1.25 : 1.28
    );
    this.rootGroup.add(this.hemiLight);

    this.dirLight = new THREE.DirectionalLight(
      isDay ? 0xfff0cc : isHorror ? 0xffbe70 : 0xd8ecff,
      isDay ? 2.45 : isHorror ? 1.85 : 2.15
    );
    this.dirLight.position.set(-14, 18, 16);
    this.dirLight.castShadow = true;
    this.dirLight.shadow.mapSize.set(1024, 1024);
    this.dirLight.shadow.bias = -0.0005;
    this.rootGroup.add(this.dirLight);

    this.rimLight = new THREE.DirectionalLight(
      isHorror ? 0x8acbff : isSciFi ? 0x5ce1ff : 0xffbe74,
      isHorror ? 1.65 : 1.35
    );
    this.rimLight.position.set(12, 11, -18);
    this.rootGroup.add(this.rimLight);
  }

  private buildZone(spec: WorldZoneSpecV2, idx: number): void {
    const group = new THREE.Group();
    group.name = `Zone_${spec.id}_${spec.theme}`;
    const offset = new THREE.Vector3(spec.worldOffset[0], spec.worldOffset[1], spec.worldOffset[2]);
    group.position.copy(offset);

    const seed = 1000 + idx * 173;
    const roadStripeMeshes: THREE.Mesh[] = [];
    let oceanMesh: THREE.Mesh | undefined;
    let oceanBaseY: Float32Array | undefined;

    // Zone-motivated local fill light
    const accentHex = spec.accentHex ? new THREE.Color(spec.accentHex).getHex() : 0xffbe6b;
    const accentLight = new THREE.PointLight(
      accentHex,
      spec.lightingMood === 'oil_lamp_flicker' ? 5.2 : 3.8,
      15.0,
      1.5
    );
    accentLight.position.set(-1.6, 2.8, 1.8);
    group.add(accentLight);

    // Theme-specific detailed architectural geometry (NEVER empty single-color boxes!)
    switch (spec.theme) {
      case 'village_wooden_house':
        this.buildVillageWoodenHouseZone(group, seed);
        break;
      case 'ancestral_altar':
        this.buildAncestralAltarRoomZone(group, seed);
        break;
      case 'highway_traffic':
        this.buildHighwayTrafficZone(group, seed, roadStripeMeshes);
        break;
      case 'car_interior':
        this.buildCarInteriorZone(group, seed, roadStripeMeshes);
        break;
      case 'city_street':
        this.buildCityStreetZone(group, seed);
        break;
      case 'office_balcony':
        this.buildOfficeBalconyZone(group, seed);
        break;
      case 'ocean_ship': {
        const res = this.buildOceanShipZone(group, seed);
        oceanMesh = res.oceanMesh;
        oceanBaseY = res.oceanBaseY;
        break;
      }
      case 'courtroom':
        this.buildCourtroomZone(group, seed);
        break;
      case 'historical_hall':
        this.buildHistoricalHallZone(group, seed);
        break;
      case 'science_lab':
        this.buildScienceLabZone(group, seed);
        break;
      case 'canyon_rail':
        this.buildCanyonRailZone(group, seed);
        break;
      case 'universal_diorama':
      case 'custom_procedural':
        this.buildUniversalDioramaZone(group, spec, seed);
        break;
      case 'dark_forest':
      default:
        this.buildDarkForestZone(group, seed);
        break;
    }

    // Mount any layered 2.5D SVG diorama parallax planes (supports ANY zone or Universal Stage!)
    if (spec.dioramaLayers && spec.dioramaLayers.length > 0) {
      this.mountDioramaSvgLayers(group, spec.dioramaLayers);
    }

    // Mount all declared interactive props inside this zone
    for (const pSpec of spec.props || []) {
      const handle = this.buildInteractiveProp(spec.id, pSpec, seed);
      group.add(handle.root);
      this.props.set(pSpec.id, handle);
    }

    // Optional declarative custom 3D blocks (blocking floating glow spheres!)
    for (const blk of (spec.custom3DBlocks || []).slice(0, 30)) {
      if (blk.material === 'glow' && (blk.shape === 'sphere' || blk.shape === 'plane')) {
        const pl = new THREE.PointLight(new THREE.Color(blk.color), 2.5, 9, 1.6);
        pl.position.set(blk.position[0], blk.position[1], blk.position[2]);
        group.add(pl);
        continue;
      }
      const geo =
        blk.shape === 'cylinder'
          ? new THREE.CylinderGeometry(0.5, 0.5, 1, 14)
          : blk.shape === 'cone'
            ? new THREE.ConeGeometry(0.55, 1, 12)
            : blk.shape === 'sphere'
              ? new THREE.SphereGeometry(0.5, 16, 12)
              : new THREE.BoxGeometry(1, 1, 1);
      const texPair =
        blk.material === 'wood'
          ? this.texLib.createTimberTexturePair(1, 1, seed + 55)
          : blk.material === 'stone'
            ? this.texLib.createCanyonRockTexturePair(1, 1, seed + 55)
            : blk.material === 'metal'
              ? this.texLib.createSteelMetalTexturePair(1, 1, seed + 55)
              : this.texLib.createCustomMaterialTexturePair(
                  blk.material === 'water' || blk.material === 'glow' ? 'plaster' : blk.material,
                  blk.color,
                  seed + 55
                );
      const mat = new THREE.MeshStandardMaterial({
        map: texPair.map,
        bumpMap: texPair.bumpMap,
        bumpScale: 0.05,
        roughness: 0.78,
      });
      this.geometries.push(geo);
      this.materials.push(mat);
      const m = new THREE.Mesh(geo, mat);
      m.position.set(blk.position[0], blk.position[1], blk.position[2]);
      m.scale.set(blk.scale[0], blk.scale[1], blk.scale[2]);
      if (blk.rotation) m.rotation.set(blk.rotation[0], blk.rotation[1], blk.rotation[2]);
      m.castShadow = blk.castShadow !== false;
      m.receiveShadow = true;
      addInkContourEdges(m, this.geometries, this.materials, 36, 0.5);
      group.add(m);
    }

    this.rootGroup.add(group);
    this.zones.set(spec.id, { spec, group, worldOffset: offset, accentLight, roadStripeMeshes, oceanMesh, oceanBaseY });
  }

  // --- THEME 1: VIETNAMESE VILLAGE WOODEN HOUSE EXTERIOR ---
  private buildVillageWoodenHouseZone(group: THREE.Group, seed: number): void {
    const stoneTex = this.texLib.createCobblestoneTexturePair(4, 4, seed + 1);
    const woodWallTex = createPainterlyWoodWallCanvas('#4B3328', '#3E2920', seed + 2);
    const roofTex = this.texLib.createCustomMaterialTexturePair('brick', '#6D2E25', seed + 3);
    this.textures.push(woodWallTex);

    const groundMat = new THREE.MeshStandardMaterial({ map: stoneTex.map, bumpMap: stoneTex.bumpMap, bumpScale: 0.08, color: 0x454e5e, roughness: 0.72 });
    const wallMat = new THREE.MeshStandardMaterial({ map: woodWallTex, roughness: 0.84 });
    const timberMat = new THREE.MeshStandardMaterial({ color: 0x2e1e18, roughness: 0.85 });
    const roofMat = new THREE.MeshStandardMaterial({ map: roofTex.map, color: 0x6c2d24, roughness: 0.76 });
    const foliageMat = new THREE.MeshStandardMaterial({ color: 0x1b3336, roughness: 0.92 });
    this.materials.push(groundMat, wallMat, timberMat, roofMat, foliageMat);

    // Wet courtyard stone floor + raised wooden porch
    const floorGeo = new THREE.PlaneGeometry(16, 14);
    floorGeo.rotateX(-Math.PI / 2);
    const porchGeo = new THREE.BoxGeometry(8.4, 0.34, 2.8);
    const leftWallGeo = new THREE.BoxGeometry(3.0, 3.8, 0.32);
    const lintelWallGeo = new THREE.BoxGeometry(8.4, 1.35, 0.34);
    const pillarGeo = new THREE.CylinderGeometry(0.14, 0.16, 3.6, 10);
    const roofGeo = new THREE.ConeGeometry(6.8, 2.4, 4);
    roofGeo.rotateY(Math.PI / 4);
    this.geometries.push(floorGeo, porchGeo, leftWallGeo, lintelWallGeo, pillarGeo, roofGeo);

    const floor = new THREE.Mesh(floorGeo, groundMat);
    floor.receiveShadow = true;
    const porch = new THREE.Mesh(porchGeo, wallMat);
    porch.position.set(0, 0.17, -2.2);
    porch.receiveShadow = true;
    addInkContourEdges(porch, this.geometries, this.materials, 34, 0.58);
    group.add(floor, porch);

    // Left & Right front timber walls leaving a REAL open center doorway (`x in [-0.9, +0.9]`) so `dolly_through` enters seamlessly!
    for (const sx of [-2.45, 2.45]) {
      const w = new THREE.Mesh(leftWallGeo, wallMat);
      w.position.set(sx, 2.1, -3.2);
      w.castShadow = true;
      w.receiveShadow = true;
      addInkContourEdges(w, this.geometries, this.materials, 34, 0.55);
      group.add(w);
    }
    const lintel = new THREE.Mesh(lintelWallGeo, wallMat);
    lintel.position.set(0, 3.65, -3.2);
    addInkContourEdges(lintel, this.geometries, this.materials, 34, 0.55);
    group.add(lintel);

    // Porch carved pillars
    for (const px of [-3.6, -1.35, 1.35, 3.6]) {
      const p = new THREE.Mesh(pillarGeo, timberMat);
      p.position.set(px, 2.0, -1.05);
      p.castShadow = true;
      addInkContourEdges(p, this.geometries, this.materials, 36, 0.55);
      group.add(p);
    }

    // Sloped Vietnamese yin-yang terracotta tiled roof overhanging the porch
    const roof = new THREE.Mesh(roofGeo, roofMat);
    roof.position.set(0, 5.15, -2.5);
    roof.scale.set(1.25, 0.85, 0.92);
    addInkContourEdges(roof, this.geometries, this.materials, 32, 0.55);
    group.add(roof);

    // Flanking village bamboo / tropical tree silhouettes
    const trunkGeo = new THREE.CylinderGeometry(0.14, 0.22, 5.2, 8);
    const crownGeo = new THREE.SphereGeometry(1.5, 12, 10);
    this.geometries.push(trunkGeo, crownGeo);
    for (const [tx, tz] of [[-5.2, -1.8], [5.4, -2.2], [-4.6, 2.0]]) {
      const tr = new THREE.Mesh(trunkGeo, timberMat);
      tr.position.set(tx, 2.5, tz);
      const cr = new THREE.Mesh(crownGeo, foliageMat);
      cr.position.set(tx, 4.9, tz);
      group.add(tr, cr);
    }
  }

  // --- THEME 2: VIETNAMESE ANCESTRAL ALTAR WOODEN ROOM ---
  private buildAncestralAltarRoomZone(group: THREE.Group, seed: number): void {
    const woodWallTex = createPainterlyWoodWallCanvas('#4B3226', '#3C271E', seed + 11);
    const floorTex = this.texLib.createTimberTexturePair(4, 5, seed + 12);
    this.textures.push(woodWallTex);

    const wallMat = new THREE.MeshStandardMaterial({ map: woodWallTex, roughness: 0.84 });
    const floorMat = new THREE.MeshStandardMaterial({ map: floorTex.map, bumpMap: floorTex.bumpMap, bumpScale: 0.05, color: 0x5c3c2c, roughness: 0.75 });
    const beamMat = new THREE.MeshStandardMaterial({ color: 0x261814, roughness: 0.86 });
    const redScrollMat = new THREE.MeshStandardMaterial({ color: 0x7c1f1e, roughness: 0.78 });
    const goldMat = new THREE.MeshStandardMaterial({ color: 0xdca546, roughness: 0.38, metalness: 0.65 });
    this.materials.push(wallMat, floorMat, beamMat, redScrollMat, goldMat);

    // 3-sided enclosed wooden room (front +Z left open for unobstructed camera sightlines!)
    const floorGeo = new THREE.PlaneGeometry(8.2, 9.6);
    floorGeo.rotateX(-Math.PI / 2);
    const backWallGeo = new THREE.BoxGeometry(8.2, 4.8, 0.28);
    const sideWallGeo = new THREE.BoxGeometry(0.28, 4.8, 9.6);
    const ceilingGeo = new THREE.BoxGeometry(8.2, 0.24, 9.6);
    const beamGeo = new THREE.BoxGeometry(7.9, 0.28, 0.3);
    this.geometries.push(floorGeo, backWallGeo, sideWallGeo, ceilingGeo, beamGeo);

    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.receiveShadow = true;
    const backWall = new THREE.Mesh(backWallGeo, wallMat);
    backWall.position.set(0, 2.4, -3.45);
    backWall.receiveShadow = true;
    const leftWall = new THREE.Mesh(sideWallGeo, wallMat);
    leftWall.position.set(-4.0, 2.4, 1.0);
    const rightWall = new THREE.Mesh(sideWallGeo, wallMat);
    rightWall.position.set(4.0, 2.4, 1.0);
    const ceiling = new THREE.Mesh(ceilingGeo, beamMat);
    ceiling.position.set(0, 4.8, 1.0);
    group.add(floor, backWall, leftWall, rightWall, ceiling);

    // Timber rafters & parallel red-gold ancestral scrolls (Hoành phi câu đối) on back wall!
    for (let bz = 3.2; bz >= -3.0; bz -= 1.8) {
      const bm = new THREE.Mesh(beamGeo, beamMat);
      bm.position.set(0, 4.52, bz);
      addInkContourEdges(bm, this.geometries, this.materials, 36, 0.55);
      group.add(bm);
    }
    const plaqueGeo = new THREE.BoxGeometry(2.6, 0.52, 0.1);
    const scrollGeo = new THREE.BoxGeometry(0.38, 2.35, 0.08);
    this.geometries.push(plaqueGeo, scrollGeo);
    const plaque = new THREE.Mesh(plaqueGeo, redScrollMat);
    plaque.position.set(0, 3.25, -3.26);
    addInkContourEdges(plaque, this.geometries, this.materials, 32, 0.65);
    group.add(plaque);
    for (const sx of [-1.75, 1.75]) {
      const sc = new THREE.Mesh(scrollGeo, redScrollMat);
      sc.position.set(sx, 2.0, -3.26);
      addInkContourEdges(sc, this.geometries, this.materials, 32, 0.6);
      group.add(sc);
    }
    // Warm volumetric shaft descending near the altar
    const shaft = createVolumetricLightShaft({
      origin: new THREE.Vector3(-0.9, 4.1, -1.9),
      target: new THREE.Vector3(-0.3, 0.3, -1.7),
      colorHex: 0xffae52,
      topRadius: 0.24,
      bottomRadius: 1.55,
      opacity: 0.15,
    });
    this.geometries.push(shaft.geometry);
    this.materials.push(shaft.material);
    this.textures.push(shaft.texture);
    group.add(shaft.mesh);
  }

  // --- THEME 3: HIGHWAY TRAFFIC (RICK CLIPS EXPLAINER STYLE) ---
  private buildHighwayTrafficZone(group: THREE.Group, seed: number, stripesOut: THREE.Mesh[]): void {
    const roadTex = createHighwayAsphaltTexture();
    const cityTex = this.texLib.createArchitecturalFacadeTexture('city', seed + 21);
    this.textures.push(roadTex);

    const roadMat = new THREE.MeshStandardMaterial({ map: roadTex, roughness: 0.78 });
    const concreteMat = new THREE.MeshStandardMaterial({ color: 0x9aa4b4, roughness: 0.85 });
    const grassMat = new THREE.MeshStandardMaterial({ color: 0x3b6e4c, roughness: 0.92 });
    const bldgMat = new THREE.MeshStandardMaterial({ map: cityTex, roughness: 0.72 });
    const signGreenMat = new THREE.MeshStandardMaterial({ color: 0x1e6b4a, roughness: 0.5 });
    const steelMat = new THREE.MeshStandardMaterial({ color: 0x5d6778, roughness: 0.45, metalness: 0.55 });
    this.materials.push(roadMat, concreteMat, grassMat, bldgMat, signGreenMat, steelMat);

    // Multi-lane highway + green verges + concrete jersey barriers
    const roadGeo = new THREE.PlaneGeometry(9.2, 26);
    roadGeo.rotateX(-Math.PI / 2);
    const vergeGeo = new THREE.PlaneGeometry(24, 26);
    vergeGeo.rotateX(-Math.PI / 2);
    const barrierGeo = new THREE.BoxGeometry(0.35, 0.65, 26);
    this.geometries.push(roadGeo, vergeGeo, barrierGeo);

    const verge = new THREE.Mesh(vergeGeo, grassMat);
    verge.position.y = -0.05;
    verge.receiveShadow = true;
    const road = new THREE.Mesh(roadGeo, roadMat);
    road.receiveShadow = true;
    group.add(verge, road);

    for (const bx of [-4.75, 4.75]) {
      const bar = new THREE.Mesh(barrierGeo, concreteMat);
      bar.position.set(bx, 0.32, 0);
      addInkContourEdges(bar, this.geometries, this.materials, 34, 0.55);
      group.add(bar);
    }

    // Animated rushing highway lane dashes for `tracking_follow` speed cue!
    const dashGeo = new THREE.BoxGeometry(0.16, 0.02, 1.45);
    const dashMat = new THREE.MeshBasicMaterial({ color: 0xf7c948 });
    this.geometries.push(dashGeo);
    this.materials.push(dashMat);
    for (let z = -10; z <= 10; z += 3.2) {
      for (const lx of [-1.55, 1.55]) {
        const d = new THREE.Mesh(dashGeo, dashMat);
        d.position.set(lx, 0.02, z);
        group.add(d);
        stripesOut.push(d);
      }
    }

    // Overhead highway gantry bridge (dynamic `highway_sign` prop mounts cleanly onto this beam!)
    const postGeo = new THREE.CylinderGeometry(0.14, 0.16, 4.6, 10);
    const crossGeo = new THREE.BoxGeometry(10.6, 0.24, 0.28);
    this.geometries.push(postGeo, crossGeo);
    for (const px of [-5.1, 5.1]) {
      const p = new THREE.Mesh(postGeo, steelMat);
      p.position.set(px, 2.3, -4.75);
      group.add(p);
    }
    const cross = new THREE.Mesh(crossGeo, steelMat);
    cross.position.set(0, 4.45, -4.75);
    group.add(cross);

    // Sculpted background traffic cars with sloped windshields, round wheels, white headlights & GLOWING EMISSIVE RED BRAKE LIGHTS!
    const bgColors = [0xd6483e, 0x3b78b8, 0xe8b43c, 0x5c687c, 0xc75c38];
    const bgCarBodyGeo = new THREE.BoxGeometry(1.62, 0.56, 3.1);
    const bgCarTopGeo = new THREE.BoxGeometry(1.36, 0.46, 1.5);
    const bgGlassGeo = new THREE.BoxGeometry(1.32, 0.36, 0.12);
    const bgWheelGeo = new THREE.CylinderGeometry(0.32, 0.32, 0.2, 14);
    bgWheelGeo.rotateZ(Math.PI / 2);
    const bgLightGeo = new THREE.BoxGeometry(0.32, 0.14, 0.08);
    const bgGlassMat = new THREE.MeshStandardMaterial({ color: 0x1b2838, roughness: 0.2, metalness: 0.5 });
    const bgTireMat = new THREE.MeshStandardMaterial({ color: 0x181a22, roughness: 0.9 });
    const bgHeadMat = new THREE.MeshStandardMaterial({ color: 0xfff3cc, emissive: 0xffe49c, emissiveIntensity: 1.4 });
    const bgBrakeMat = new THREE.MeshStandardMaterial({ color: 0xff2a30, emissive: 0xff1e24, emissiveIntensity: 2.3 });
    this.geometries.push(bgCarBodyGeo, bgCarTopGeo, bgGlassGeo, bgWheelGeo, bgLightGeo);
    this.materials.push(bgGlassMat, bgTireMat, bgHeadMat, bgBrakeMat);

    const bgPositions: Array<[number, number, number]> = [
      [-2.85, 0, -4.4],
      [2.85, 0, -3.1],
      [-2.85, 0, -9.0],
      [0.05, 0, -6.5],
      [2.85, 0, -8.4],
    ];
    bgPositions.forEach(([cx, , cz], bi) => {
      const carG = new THREE.Group();
      carG.position.set(cx, 0, cz);
      const cMat = new THREE.MeshStandardMaterial({ color: bgColors[bi % bgColors.length], roughness: 0.42, metalness: 0.28 });
      this.materials.push(cMat);
      const b1 = new THREE.Mesh(bgCarBodyGeo, cMat);
      b1.position.set(0, 0.52, 0);
      b1.castShadow = true;
      addInkContourEdges(b1, this.geometries, this.materials, 34, 0.58);
      const b2 = new THREE.Mesh(bgCarTopGeo, cMat);
      b2.position.set(0, 0.98, -0.18);
      addInkContourEdges(b2, this.geometries, this.materials, 34, 0.55);
      // Sloped windshield panel
      const ws = new THREE.Mesh(bgGlassGeo, bgGlassMat);
      ws.position.set(0, 0.96, 0.62);
      ws.rotation.x = -0.45;
      carG.add(b1, b2, ws);
      // 4 circular tires
      for (const wx of [-0.82, 0.82]) {
        for (const wz of [0.95, -0.95]) {
          const wh = new THREE.Mesh(bgWheelGeo, bgTireMat);
          wh.position.set(wx, 0.32, wz);
          carG.add(wh);
        }
      }
      // White front headlights & glowing RED tail/brake lights facing camera along the traffic wave!
      for (const lx of [-0.52, 0.52]) {
        const hl = new THREE.Mesh(bgLightGeo, bgHeadMat);
        hl.position.set(lx, 0.58, 1.56);
        const tl = new THREE.Mesh(bgLightGeo, bgBrakeMat);
        tl.position.set(lx, 0.64, -1.56);
        // Also glow brake light reflection on rear fender corner visible from front-3/4 view!
        const brkAccent = new THREE.Mesh(bgLightGeo, bgBrakeMat);
        brkAccent.position.set(lx, 0.86, 0.56);
        brkAccent.scale.set(0.55, 0.45, 0.6);
        carG.add(hl, tl, brkAccent);
      }
      group.add(carG);
    });

    // Distant skyline silhouettes
    for (const [bx, bh, bz] of [[-7.2, 8.2, -11.5], [7.4, 9.4, -12.0], [1.2, 7.6, -13.5]]) {
      const bGeo = new THREE.BoxGeometry(3.4, bh, 3.0);
      this.geometries.push(bGeo);
      const bm = new THREE.Mesh(bGeo, bldgMat);
      bm.position.set(bx, bh * 0.5, bz);
      addInkContourEdges(bm, this.geometries, this.materials, 36, 0.45);
      group.add(bm);
    }
  }

  // --- THEME 4: CAR INTERIOR (COCKPIT WITH REAL RUSHING ROAD OUTSIDE) ---
  private buildCarInteriorZone(group: THREE.Group, seed: number, stripesOut: THREE.Mesh[]): void {
    // Highway road floor scrolling beneath & ahead of the car cockpit!
    const roadTex = createHighwayAsphaltTexture();
    this.textures.push(roadTex);
    const roadMat = new THREE.MeshStandardMaterial({ map: roadTex, roughness: 0.8 });
    const roadGeo = new THREE.PlaneGeometry(14, 24);
    roadGeo.rotateX(-Math.PI / 2);
    this.geometries.push(roadGeo);
    const road = new THREE.Mesh(roadGeo, roadMat);
    road.position.y = -0.02;
    group.add(road);

    // Passing roadside lightposts & lane dashes outside the windows
    const postGeo = new THREE.CylinderGeometry(0.08, 0.1, 4.2, 8);
    const postMat = new THREE.MeshStandardMaterial({ color: 0x4b5568, roughness: 0.5 });
    const treeMat = new THREE.MeshStandardMaterial({ color: 0x2c6444, roughness: 0.9 });
    const crownGeo = new THREE.SphereGeometry(1.1, 10, 8);
    this.geometries.push(postGeo, crownGeo);
    this.materials.push(roadMat, postMat, treeMat);
    for (let z = -8; z <= 6; z += 4.5) {
      for (const sx of [-4.2, 4.2]) {
        const p = new THREE.Mesh(postGeo, postMat);
        p.position.set(sx, 2.1, z);
        const c = new THREE.Mesh(crownGeo, treeMat);
        c.position.set(sx * 1.3, 2.6, z);
        group.add(p, c);
        stripesOut.push(p, c);
      }
    }
    void seed;
  }

  // --- THEME 5: CITY STREET ---
  private buildCityStreetZone(group: THREE.Group, seed: number): void {
    const roadTex = createHighwayAsphaltTexture();
    const cityTex = this.texLib.createArchitecturalFacadeTexture('city', seed + 31);
    this.textures.push(roadTex);

    const roadMat = new THREE.MeshStandardMaterial({ map: roadTex, roughness: 0.74 });
    const walkMat = new THREE.MeshStandardMaterial({ color: 0x7a8090, roughness: 0.88 });
    const bldgMat = new THREE.MeshStandardMaterial({ map: cityTex, roughness: 0.72 });
    this.materials.push(roadMat, walkMat, bldgMat);

    const roadGeo = new THREE.PlaneGeometry(14, 18);
    roadGeo.rotateX(-Math.PI / 2);
    const walkGeo = new THREE.BoxGeometry(3.2, 0.22, 18);
    this.geometries.push(roadGeo, walkGeo);
    const road = new THREE.Mesh(roadGeo, roadMat);
    road.receiveShadow = true;
    group.add(road);
    for (const sx of [-5.2, 5.2]) {
      const sw = new THREE.Mesh(walkGeo, walkMat);
      sw.position.set(sx, 0.11, 0);
      addInkContourEdges(sw, this.geometries, this.materials, 34, 0.5);
      group.add(sw);
    }

    for (const [bx, bh, bz, bw] of [[-5.6, 8.4, -3.5, 3.4], [5.8, 9.2, -3.2, 3.4], [-3.2, 10.5, -9.2, 4.0], [3.6, 9.8, -9.4, 4.0]]) {
      const geo = new THREE.BoxGeometry(bw, bh, 3.4);
      this.geometries.push(geo);
      const m = new THREE.Mesh(geo, bldgMat);
      m.position.set(bx, bh * 0.5, bz);
      addInkContourEdges(m, this.geometries, this.materials, 34, 0.52);
      group.add(m);
    }
  }

  // --- THEME 6: OFFICE BALCONY (OPEN PANORAMIC CITY SKYLINE VISTA) ---
  private buildOfficeBalconyZone(group: THREE.Group, seed: number): void {
    const floorTex = this.texLib.createMarbleTexturePair(4, 4, seed + 41);
    const cityTex = this.texLib.createArchitecturalFacadeTexture('city', seed + 42);
    const floorMat = new THREE.MeshStandardMaterial({ map: floorTex.map, roughness: 0.45 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0x3b4860, roughness: 0.65 });
    const copingMat = new THREE.MeshStandardMaterial({ color: 0xced6e2, roughness: 0.55 });
    const bldgMat = new THREE.MeshStandardMaterial({ map: cityTex, roughness: 0.7 });
    const potMat = new THREE.MeshStandardMaterial({ color: 0x6b4534, roughness: 0.82 });
    const plantMat = new THREE.MeshStandardMaterial({ color: 0x2d6b47, roughness: 0.85 });
    this.materials.push(floorMat, colMat, copingMat, bldgMat, potMat, plantMat);

    const deckGeo = new THREE.BoxGeometry(7.8, 0.32, 5.8);
    const colGeo = new THREE.BoxGeometry(0.45, 4.4, 0.45);
    const beamGeo = new THREE.BoxGeometry(7.8, 0.32, 0.45);
    const potGeo = new THREE.CylinderGeometry(0.32, 0.24, 0.48, 10);
    const leafGeo = new THREE.SphereGeometry(0.42, 10, 8);
    this.geometries.push(deckGeo, colGeo, beamGeo, potGeo, leafGeo);

    const deck = new THREE.Mesh(deckGeo, floorMat);
    deck.position.set(0, -0.16, 0);
    deck.receiveShadow = true;
    addInkContourEdges(deck, this.geometries, this.materials, 34, 0.52);
    group.add(deck);

    // Sleek open-air terrace corner columns + overhead canopy beam (NEVER blocks the skyline behind!)
    for (const cx of [-3.65, 3.65]) {
      const col = new THREE.Mesh(colGeo, colMat);
      col.position.set(cx, 2.2, -2.55);
      addInkContourEdges(col, this.geometries, this.materials, 34, 0.52);
      group.add(col);
    }
    const beam = new THREE.Mesh(beamGeo, copingMat);
    beam.position.set(0, 4.28, -2.55);
    group.add(beam);

    // Potted terrace greenery for warm Rick Clips framing
    for (const px of [-2.4, 2.4]) {
      const pot = new THREE.Mesh(potGeo, potMat);
      pot.position.set(px, 0.24, -1.9);
      const lf = new THREE.Mesh(leafGeo, plantMat);
      lf.position.set(px, 0.74, -1.9);
      addInkContourEdges(pot, this.geometries, this.materials, 35, 0.5);
      group.add(pot, lf);
    }

    // Wide panoramic city skyline vista clearly visible behind the terrace!
    for (const [bx, bh, bz] of [
      [-6.8, 11.5, -10.5],
      [-2.4, 9.8, -12.5],
      [2.2, 12.2, -11.5],
      [6.5, 10.6, -10.0],
    ]) {
      const geo = new THREE.BoxGeometry(3.2, bh, 2.8);
      this.geometries.push(geo);
      const b = new THREE.Mesh(geo, bldgMat);
      b.position.set(bx, bh * 0.5 - 3.6, bz);
      addInkContourEdges(b, this.geometries, this.materials, 36, 0.48);
      group.add(b);
    }
  }

  // --- THEME 7: OCEAN SHIP ---
  private buildOceanShipZone(group: THREE.Group, seed: number): { oceanMesh: THREE.Mesh; oceanBaseY: Float32Array } {
    const waterTex = this.texLib.createWaterTexturePair(6, 8, seed + 51);
    const floorGeo = new THREE.PlaneGeometry(24, 24, 24, 24);
    floorGeo.rotateX(-Math.PI / 2);
    const pos = floorGeo.attributes.position;
    const baseY = new Float32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      const h = Math.sin(pos.getX(i) * 0.45 + pos.getZ(i) * 0.35) * 0.1;
      pos.setY(i, h);
      baseY[i] = h;
    }
    floorGeo.computeVertexNormals();
    const waterMat = new THREE.MeshStandardMaterial({
      map: waterTex.map,
      bumpMap: waterTex.bumpMap,
      bumpScale: 0.12,
      color: 0x1b3c5e,
      roughness: 0.25,
      metalness: 0.35,
    });
    this.geometries.push(floorGeo);
    this.materials.push(waterMat);
    const ocean = new THREE.Mesh(floorGeo, waterMat);
    group.add(ocean);

    // Pale moon disk high in sky
    const moonGeo = new THREE.CircleGeometry(1.4, 24);
    const moonMat = new THREE.MeshBasicMaterial({ color: 0xdbeeff, transparent: true, opacity: 0.82, fog: false });
    this.geometries.push(moonGeo);
    this.materials.push(moonMat);
    const moon = new THREE.Mesh(moonGeo, moonMat);
    moon.position.set(2.2, 8.8, -16);
    group.add(moon);
    return { oceanMesh: ocean, oceanBaseY: baseY };
  }

  // --- THEME 8: COURTROOM ---
  private buildCourtroomZone(group: THREE.Group, seed: number): void {
    const woodTex = createPainterlyWoodWallCanvas('#5A3828', '#4B2E21', seed + 61);
    const floorTex = this.texLib.createTimberTexturePair(4, 4, seed + 62);
    this.textures.push(woodTex);
    const wallMat = new THREE.MeshStandardMaterial({ map: woodTex, roughness: 0.78 });
    const floorMat = new THREE.MeshStandardMaterial({ map: floorTex.map, color: 0x624230, roughness: 0.68 });
    this.materials.push(wallMat, floorMat);
    const floorGeo = new THREE.PlaneGeometry(10, 10);
    floorGeo.rotateX(-Math.PI / 2);
    const backGeo = new THREE.BoxGeometry(10, 5.0, 0.3);
    this.geometries.push(floorGeo, backGeo);
    const fl = new THREE.Mesh(floorGeo, floorMat);
    const bw = new THREE.Mesh(backGeo, wallMat);
    bw.position.set(0, 2.5, -4.0);
    group.add(fl, bw);
  }

  // --- THEME 9: HISTORICAL HALL ---
  private buildHistoricalHallZone(group: THREE.Group, seed: number): void {
    const floorTex = this.texLib.createMarbleTexturePair(4, 4, seed + 71);
    const floorMat = new THREE.MeshStandardMaterial({ map: floorTex.map, roughness: 0.45 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0x8f2422, roughness: 0.56 });
    const goldMat = new THREE.MeshStandardMaterial({ color: 0xe2b24a, roughness: 0.36, metalness: 0.68 });
    this.materials.push(floorMat, colMat, goldMat);

    const floorGeo = new THREE.PlaneGeometry(12, 12);
    floorGeo.rotateX(-Math.PI / 2);
    const colGeo = new THREE.CylinderGeometry(0.24, 0.28, 4.6, 12);
    const beamGeo = new THREE.BoxGeometry(9.4, 0.4, 0.48);
    this.geometries.push(floorGeo, colGeo, beamGeo);
    group.add(new THREE.Mesh(floorGeo, floorMat));
    for (const cx of [-3.4, -1.5, 1.5, 3.4]) {
      const c = new THREE.Mesh(colGeo, colMat);
      c.position.set(cx, 2.3, -3.5);
      addInkContourEdges(c, this.geometries, this.materials, 36, 0.5);
      group.add(c);
    }
    const bm = new THREE.Mesh(beamGeo, goldMat);
    bm.position.set(0, 4.5, -3.5);
    addInkContourEdges(bm, this.geometries, this.materials, 34, 0.55);
    group.add(bm);
  }

  // --- THEME 10: SCIENCE LAB ---
  private buildScienceLabZone(group: THREE.Group, seed: number): void {
    const deckTex = this.texLib.createSciFiDeckTexturePair(4, 4, seed + 81);
    const labTex = this.texLib.createArchitecturalFacadeTexture('lab', seed + 82);
    const floorMat = new THREE.MeshStandardMaterial({ map: deckTex.map, roughness: 0.4, metalness: 0.5 });
    const wallMat = new THREE.MeshStandardMaterial({ map: labTex, roughness: 0.55, metalness: 0.3 });
    this.materials.push(floorMat, wallMat);
    const flGeo = new THREE.PlaneGeometry(11, 11);
    flGeo.rotateX(-Math.PI / 2);
    const wallGeo = new THREE.BoxGeometry(11, 4.8, 0.3);
    this.geometries.push(flGeo, wallGeo);
    const fl = new THREE.Mesh(flGeo, floorMat);
    const bw = new THREE.Mesh(wallGeo, wallMat);
    bw.position.set(0, 2.4, -4.0);
    group.add(fl, bw);
  }

  // --- THEME 11: CANYON RAIL ---
  private buildCanyonRailZone(group: THREE.Group, seed: number): void {
    const groundTex = this.texLib.createGroundTexturePair(4, 5, seed + 91);
    const rockTex = this.texLib.createCanyonRockTexturePair(2, 2, seed + 92);
    const flMat = new THREE.MeshStandardMaterial({ map: groundTex.map, roughness: 0.92 });
    const rockMat = new THREE.MeshStandardMaterial({ map: rockTex.map, roughness: 0.88 });
    this.materials.push(flMat, rockMat);
    const flGeo = new THREE.PlaneGeometry(14, 16);
    flGeo.rotateX(-Math.PI / 2);
    const mesaGeo = new THREE.SphereGeometry(3.2, 18, 12);
    this.geometries.push(flGeo, mesaGeo);
    group.add(new THREE.Mesh(flGeo, flMat));
    for (const [mx, mz] of [[-5.5, -4.5], [5.8, -5.0]]) {
      const m = new THREE.Mesh(mesaGeo, rockMat);
      m.position.set(mx, 2.4, mz);
      m.scale.set(1.1, 1.35, 1.0);
      group.add(m);
    }
  }

  // --- UNIVERSAL PARAMETRIC STAGE + LAYERED 2.5D SVG DIORAMA (ANY NOVEL TOPIC, ZERO AI IMAGES!) ---
  private buildUniversalDioramaZone(group: THREE.Group, spec: WorldZoneSpecV2, seed: number): void {
    const stage = spec.universalStage || {
      shell: 'indoor_room' as const,
      floorColor: '#2B3848',
      wallColor: '#1B2838',
      accentColor: '#5CE1FF',
      weather: 'none' as const,
    };

    const floorTex =
      stage.shell === 'open_nature'
        ? this.texLib.createGroundTexturePair(4, 4, seed + 201)
        : stage.shell === 'water_vessel'
          ? this.texLib.createWaterTexturePair(5, 6, seed + 202)
          : stage.shell === 'street_exterior'
            ? this.texLib.createCobblestoneTexturePair(4, 4, seed + 203)
            : this.texLib.createMarbleTexturePair(4, 4, seed + 204);

    const floorMat = new THREE.MeshStandardMaterial({
      map: floorTex.map,
      color: new THREE.Color(stage.floorColor),
      roughness: stage.shell === 'indoor_room' ? 0.55 : 0.85,
    });
    const wallMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(stage.wallColor),
      roughness: 0.78,
    });
    const trimMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(stage.accentColor),
      emissive: new THREE.Color(stage.accentColor),
      emissiveIntensity: 0.35,
      roughness: 0.45,
    });
    this.materials.push(floorMat, wallMat, trimMat);

    const floorGeo = new THREE.PlaneGeometry(18, 22);
    floorGeo.rotateX(-Math.PI / 2);
    this.geometries.push(floorGeo);
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.receiveShadow = true;
    group.add(floor);

    if (stage.shell === 'indoor_room' || stage.shell === 'vehicle_cabin') {
      // Enclosed 3D side walls + ceiling + subtle accent strip (keeps camera completely framed inside room!)
      const sideWallGeo = new THREE.BoxGeometry(0.28, 5.2, 16);
      const backWallGeo = new THREE.BoxGeometry(11.6, 5.2, 0.3);
      const ceilGeo = new THREE.PlaneGeometry(11.6, 16);
      ceilGeo.rotateX(Math.PI / 2);
      const trimGeo = new THREE.BoxGeometry(11.2, 0.08, 0.08);
      this.geometries.push(sideWallGeo, backWallGeo, ceilGeo, trimGeo);

      for (const sx of [-5.6, 5.6]) {
        const sw = new THREE.Mesh(sideWallGeo, wallMat);
        sw.position.set(sx, 2.6, -2.5);
        group.add(sw);
      }
      const bw = new THREE.Mesh(backWallGeo, wallMat);
      bw.position.set(0, 2.6, -10.4);
      const ceil = new THREE.Mesh(ceilGeo, wallMat);
      ceil.position.set(0, 5.15, -2.5);
      const strip = new THREE.Mesh(trimGeo, trimMat);
      strip.position.set(0, 4.75, -9.2);
      group.add(bw, ceil, strip);

      // Motivated practical overhead light for indoor room clarity
      const roomLight = new THREE.PointLight(new THREE.Color(stage.accentColor), 3.6, 14, 1.4);
      roomLight.position.set(0, 4.1, -1.2);
      group.add(roomLight);
    }
  }

  private mountDioramaSvgLayers(group: THREE.Group, layers: DioramaLayerV2[]): void {
    const defaultZ: Record<DioramaLayerV2['depthBand'], number> = {
      far_backdrop: -10.0,
      mid_architecture: -5.5,
      set_props: -2.5,
      foreground_frame: 1.5,
    };
    const defaultSize: Record<DioramaLayerV2['depthBand'], [number, number]> = {
      far_backdrop: [9.2, 7.6],
      mid_architecture: [7.4, 6.2],
      set_props: [5.4, 4.0],
      foreground_frame: [5.8, 5.6],
    };

    for (const layer of layers.slice(0, 4)) {
      const z = layer.z ?? defaultZ[layer.depthBand] ?? -5.5;
      const [bw, bh] = defaultSize[layer.depthBand] ?? [6.5, 5.2];
      const sc = layer.scale ?? 1.0;
      const geo = new THREE.PlaneGeometry(bw * sc, bh * sc);
      const mat = new THREE.MeshStandardMaterial({
        transparent: true,
        alphaTest: 0.12,
        roughness: 0.72,
        side: THREE.DoubleSide,
      });
      this.geometries.push(geo);
      this.materials.push(mat);
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(0, layer.yOffset ?? bh * sc * 0.45, z);
      mesh.receiveShadow = layer.depthBand !== 'foreground_frame';
      group.add(mesh);

      this.pendingSvgMounts.push({
        svg: layer.svg,
        mat,
        size: layer.depthBand === 'far_backdrop' ? 1024 : 768,
      });
    }
  }

  // --- THEME 12: DARK FOREST ---
  private buildDarkForestZone(group: THREE.Group, seed: number): void {
    const grassTex = this.texLib.createGrassTexturePair(4, 5, seed + 101);
    const barkTex = this.texLib.createTimberTexturePair(1, 3, seed + 102);
    const flMat = new THREE.MeshStandardMaterial({ map: grassTex.map, color: 0x26383e, roughness: 0.94 });
    const barkMat = new THREE.MeshStandardMaterial({ map: barkTex.map, color: 0x3b354a, roughness: 0.92 });
    const leafDarkMat = new THREE.MeshStandardMaterial({ color: 0x1b333d, roughness: 0.9 });
    const leafRimMat = new THREE.MeshStandardMaterial({ color: 0x274754, roughness: 0.88 });
    this.materials.push(flMat, barkMat, leafDarkMat, leafRimMat);

    const flGeo = new THREE.PlaneGeometry(16, 16);
    flGeo.rotateX(-Math.PI / 2);
    const trunkGeo = new THREE.CylinderGeometry(0.18, 0.34, 5.2, 8);
    const tier1Geo = new THREE.ConeGeometry(1.75, 2.6, 9);
    const tier2Geo = new THREE.ConeGeometry(1.35, 2.3, 9);
    const tier3Geo = new THREE.ConeGeometry(0.9, 1.9, 9);
    const fencePostGeo = new THREE.BoxGeometry(0.14, 1.05, 0.14);
    const fenceRailGeo = new THREE.BoxGeometry(8.6, 0.1, 0.08);
    this.geometries.push(flGeo, trunkGeo, tier1Geo, tier2Geo, tier3Geo, fencePostGeo, fenceRailGeo);
    const fl = new THREE.Mesh(flGeo, flMat);
    fl.receiveShadow = true;
    group.add(fl);

    // Rustic bamboo/wood village fence in midground for depth
    for (let fx = -4.0; fx <= 4.0; fx += 1.6) {
      const fp = new THREE.Mesh(fencePostGeo, barkMat);
      fp.position.set(fx, 0.52, -3.2);
      addInkContourEdges(fp, this.geometries, this.materials, 35, 0.5);
      group.add(fp);
    }
    for (const ry of [0.42, 0.84]) {
      const fr = new THREE.Mesh(fenceRailGeo, barkMat);
      fr.position.set(0, ry, -3.2);
      group.add(fr);
    }

    for (const [tx, tz, sc] of [
      [-3.6, -2.8, 1.05],
      [3.8, -3.1, 1.15],
      [-5.2, 0.2, 0.95],
      [5.0, -0.2, 1.0],
      [-0.4, -5.8, 1.2],
      [2.1, -6.2, 0.95],
    ]) {
      const tree = new THREE.Group();
      tree.position.set(tx, 0, tz);
      tree.scale.setScalar(sc);
      const tr = new THREE.Mesh(trunkGeo, barkMat);
      tr.position.y = 2.4;
      const t1 = new THREE.Mesh(tier1Geo, leafDarkMat);
      t1.position.y = 3.1;
      const t2 = new THREE.Mesh(tier2Geo, leafRimMat);
      t2.position.y = 4.4;
      const t3 = new THREE.Mesh(tier3Geo, leafDarkMat);
      t3.position.y = 5.6;
      addInkContourEdges(t1, this.geometries, this.materials, 36, 0.45);
      addInkContourEdges(t2, this.geometries, this.materials, 36, 0.45);
      tree.add(tr, t1, t2, t3);
      group.add(tree);
    }
  }

  // --- INTERACTIVE 3D PROPS WITH REAL PIVOTS, ATTACH SLOTS & Z-DEPTH OCCLUDERS ---
  private buildInteractiveProp(zoneId: string, spec: ZoneInteractiveProp, seed: number): InteractivePropHandle {
    const root = new THREE.Group();
    root.name = `Prop_${spec.id}_${spec.kind}`;
    root.position.set(spec.localPos[0], spec.localPos[1], spec.localPos[2]);
    root.rotation.y = spec.rotationY || 0;
    root.scale.setScalar(spec.scale || 1.0);

    const handle: InteractivePropHandle = {
      id: spec.id,
      kind: spec.kind,
      zoneId,
      root,
      basePos: root.position.clone(),
      baseRotY: root.rotation.y,
      slots: {},
    };

    const woodTex = this.texLib.createTimberTexturePair(1, 2, seed + 301);
    const woodMat = new THREE.MeshStandardMaterial({ map: woodTex.map, color: 0x5c3626, roughness: 0.78 });
    const darkWoodMat = new THREE.MeshStandardMaterial({ color: 0x2e1c16, roughness: 0.84 });
    const brassMat = new THREE.MeshStandardMaterial({ color: 0xdca84a, roughness: 0.34, metalness: 0.75 });
    this.materials.push(woodMat, darkWoodMat, brassMat);

    if (spec.kind === 'wooden_door') {
      const jambGeo = new THREE.BoxGeometry(0.18, 2.75, 0.24);
      const headGeo = new THREE.BoxGeometry(1.88, 0.2, 0.26);
      const panelGeo = new THREE.BoxGeometry(1.52, 2.58, 0.1);
      const knobGeo = new THREE.SphereGeometry(0.075, 10, 10);
      this.geometries.push(jambGeo, headGeo, panelGeo, knobGeo);

      for (const jx of [-0.85, 0.85]) {
        const j = new THREE.Mesh(jambGeo, darkWoodMat);
        j.position.set(jx, 1.375, 0);
        addInkContourEdges(j, this.geometries, this.materials, 34, 0.6);
        root.add(j);
      }
      const hd = new THREE.Mesh(headGeo, darkWoodMat);
      hd.position.set(0, 2.7, 0);
      root.add(hd);

      // True left-edge hinge pivot!
      const pivot = new THREE.Group();
      pivot.position.set(-0.76, 0, 0);
      const panel = new THREE.Mesh(panelGeo, woodMat);
      panel.position.set(0.76, 1.3, 0);
      panel.castShadow = true;
      addInkContourEdges(panel, this.geometries, this.materials, 32, 0.65);
      const knob = new THREE.Mesh(knobGeo, brassMat);
      knob.position.set(1.36, 1.18, 0.08);
      pivot.add(panel, knob);
      root.add(pivot);
      handle.doorPivot = pivot;
    } else if (spec.kind === 'ancestral_altar_table') {
      // Carved Vietnamese wooden altar table + brass incense bowl + red candles
      const topGeo = new THREE.BoxGeometry(2.85, 0.16, 1.15);
      const apronGeo = new THREE.BoxGeometry(2.65, 0.88, 0.96);
      const burnerGeo = new THREE.CylinderGeometry(0.18, 0.14, 0.22, 14);
      const candleGeo = new THREE.CylinderGeometry(0.04, 0.045, 0.28, 10);
      const redMat = new THREE.MeshStandardMaterial({ color: 0xa62624, roughness: 0.6 });
      this.geometries.push(topGeo, apronGeo, burnerGeo, candleGeo);
      this.materials.push(redMat);

      const top = new THREE.Mesh(topGeo, woodMat);
      top.position.set(0, 1.0, 0);
      top.castShadow = true;
      top.receiveShadow = true;
      addInkContourEdges(top, this.geometries, this.materials, 32, 0.65);
      const apron = new THREE.Mesh(apronGeo, darkWoodMat);
      apron.position.set(0, 0.48, 0);
      addInkContourEdges(apron, this.geometries, this.materials, 34, 0.58);
      const burner = new THREE.Mesh(burnerGeo, brassMat);
      burner.position.set(0, 1.18, 0.05);
      addInkContourEdges(burner, this.geometries, this.materials, 36, 0.5);
      root.add(top, apron, burner);

      for (const cx of [-0.62, 0.62]) {
        const cd = new THREE.Mesh(candleGeo, redMat);
        cd.position.set(cx, 1.22, 0.1);
        root.add(cd);
      }

      // Attachment slot behind altar table -> altar table physically occludes character's legs!
      const behindSlot = new THREE.Object3D();
      behindSlot.position.set(0, 0, -0.78);
      const standSlot = new THREE.Object3D();
      standSlot.position.set(-0.35, 0, 1.25);
      root.add(behindSlot, standSlot);
      handle.slots['behind_desk'] = behindSlot;
      handle.slots['standing'] = standSlot;
    } else if (spec.kind === 'framed_altar_portrait') {
      const pTex = createAltarPortraitTexture();
      this.textures.push(pTex);
      const frameGeo = new THREE.BoxGeometry(0.92, 1.14, 0.1);
      const artGeo = new THREE.PlaneGeometry(0.78, 0.98);
      const artMat = new THREE.MeshStandardMaterial({ map: pTex, roughness: 0.62 });
      this.geometries.push(frameGeo, artGeo);
      this.materials.push(artMat);
      const frame = new THREE.Mesh(frameGeo, darkWoodMat);
      addInkContourEdges(frame, this.geometries, this.materials, 32, 0.68);
      const art = new THREE.Mesh(artGeo, artMat);
      art.position.z = 0.055;
      root.add(frame, art);
    } else if (spec.kind === 'oil_lamp') {
      const baseGeo = new THREE.CylinderGeometry(0.09, 0.14, 0.16, 12);
      const glassGeo = new THREE.CylinderGeometry(0.08, 0.11, 0.24, 12);
      const flameGeo = new THREE.ConeGeometry(0.04, 0.12, 8);
      const glassMat = new THREE.MeshStandardMaterial({ color: 0xffe4b5, transparent: true, opacity: 0.45, roughness: 0.15 });
      const flameMat = new THREE.MeshBasicMaterial({ color: 0xffd67a });
      const haloTex = createSoftHaloTexture('rgba(255, 226, 150, 0.72)', 'rgba(255, 148, 52, 0.22)');
      this.textures.push(haloTex);
      const haloMat = new THREE.SpriteMaterial({ map: haloTex, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false, opacity: 0.55 });
      this.geometries.push(baseGeo, glassGeo, flameGeo);
      this.materials.push(glassMat, flameMat, haloMat);

      const base = new THREE.Mesh(baseGeo, brassMat);
      base.position.y = 0.08;
      const glass = new THREE.Mesh(glassGeo, glassMat);
      glass.position.y = 0.28;
      const flame = new THREE.Mesh(flameGeo, flameMat);
      flame.position.y = 0.24;
      const halo = new THREE.Sprite(haloMat);
      halo.position.y = 0.26;
      halo.scale.set(0.95, 0.95, 1);
      const pl = new THREE.PointLight(0xffa944, 4.8, 7.5, 1.5);
      pl.position.y = 0.34;
      root.add(base, glass, flame, halo, pl);

      // Ground any elevated oil lamp outside an altar room on a rustic wooden lantern post (NEVER floating!)
      if (spec.localPos[1] > 0.25 && !zoneId.includes('altar')) {
        const postH = spec.localPos[1];
        const postGeo = new THREE.CylinderGeometry(0.065, 0.085, postH, 8);
        const shelfGeo = new THREE.BoxGeometry(0.32, 0.06, 0.32);
        this.geometries.push(postGeo, shelfGeo);
        const post = new THREE.Mesh(postGeo, darkWoodMat);
        post.position.y = -postH * 0.5;
        const shelf = new THREE.Mesh(shelfGeo, woodMat);
        shelf.position.y = -0.03;
        addInkContourEdges(shelf, this.geometries, this.materials, 34, 0.55);
        root.add(post, shelf);
      }

      handle.lampLight = pl;
      handle.lampHalo = halo;
      handle.lampFlame = flame;
    } else if (spec.kind === 'flip_counter_board') {
      // Mechanical split-flap counter board with live animated flipping cards!
      const canvas = document.createElement('canvas');
      canvas.width = 512;
      canvas.height = 320;
      const ctx = canvas.getContext('2d')!;
      const initVal = spec.initialValue || '001';
      drawFlipCounterCanvas(ctx, spec.label || 'SỐ LƯỢNG', initVal, 0);
      const tex = new THREE.CanvasTexture(canvas);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = 4;
      this.textures.push(tex);

      const caseGeo = new THREE.BoxGeometry(2.35, 1.48, 0.24);
      const faceGeo = new THREE.PlaneGeometry(2.24, 1.38);
      const flapGeo = new THREE.PlaneGeometry(2.1, 0.62);
      const caseMat = new THREE.MeshStandardMaterial({ color: 0x262c3a, roughness: 0.52, metalness: 0.45 });
      const faceMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.55 });
      const flapMat = new THREE.MeshStandardMaterial({ color: 0xf0e4cc, side: THREE.DoubleSide, transparent: true, opacity: 0.0 });
      this.geometries.push(caseGeo, faceGeo, flapGeo);
      this.materials.push(caseMat, faceMat, flapMat);

      const casing = new THREE.Mesh(caseGeo, caseMat);
      casing.castShadow = true;
      addInkContourEdges(casing, this.geometries, this.materials, 32, 0.72);
      const face = new THREE.Mesh(faceGeo, faceMat);
      face.position.z = 0.125;
      const flap = new THREE.Mesh(flapGeo, flapMat);
      flap.position.set(0, 0.0, 0.145);
      root.add(casing, face, flap);

      handle.flipBoard = {
        canvas,
        ctx,
        texture: tex,
        flapMesh: flap,
        label: spec.label || 'SỐ LƯỢNG',
        lastRenderedText: initVal,
      };
    } else if (spec.kind === 'sedan_car') {
      // Detailed multi-part painterly 3D sedan with OPEN cabin & dashboard/door OCCLUDERS in front of `driver_seat`!
      const bodyMat = new THREE.MeshStandardMaterial({ color: 0x2c6e9e, roughness: 0.38, metalness: 0.32 });
      const trimMat = new THREE.MeshStandardMaterial({ color: 0x232834, roughness: 0.65 });
      const chromeMat = new THREE.MeshStandardMaterial({ color: 0xdce4ee, roughness: 0.25, metalness: 0.78 });
      const tireMat = new THREE.MeshStandardMaterial({ color: 0x1c1e26, roughness: 0.88 });
      const seatMat = new THREE.MeshStandardMaterial({ color: 0x4b3832, roughness: 0.85 });
      const lampMat = new THREE.MeshBasicMaterial({ color: 0xffe49c });
      this.materials.push(bodyMat, trimMat, chromeMat, tireMat, seatMat, lampMat);

      const chassisGeo = new THREE.BoxGeometry(1.92, 0.52, 3.85);
      const hoodGeo = new THREE.BoxGeometry(1.86, 0.42, 1.25);
      const dashGeo = new THREE.BoxGeometry(1.74, 0.62, 0.55);
      const doorGeo = new THREE.BoxGeometry(0.14, 0.78, 1.85);
      const roofGeo = new THREE.BoxGeometry(1.82, 0.11, 1.85);
      const pillarGeo = new THREE.BoxGeometry(0.07, 1.06, 0.07);
      const wheelGeo = new THREE.CylinderGeometry(0.35, 0.35, 0.22, 16);
      wheelGeo.rotateZ(Math.PI / 2);
      const steerGeo = new THREE.TorusGeometry(0.22, 0.032, 8, 20);
      const seatBackGeo = new THREE.BoxGeometry(0.62, 0.95, 0.16);
      this.geometries.push(chassisGeo, hoodGeo, dashGeo, doorGeo, roofGeo, pillarGeo, wheelGeo, steerGeo, seatBackGeo);

      const chassis = new THREE.Mesh(chassisGeo, bodyMat);
      chassis.position.set(0, 0.52, 0);
      chassis.castShadow = true;
      addInkContourEdges(chassis, this.geometries, this.materials, 32, 0.65);

      const hood = new THREE.Mesh(hoodGeo, bodyMat);
      hood.position.set(0, 0.86, 1.28);
      addInkContourEdges(hood, this.geometries, this.materials, 32, 0.6);

      // REAL 3D DASHBOARD & STEERING WHEEL sitting strictly at `z = +0.62` (IN FRONT of driver at `z = +0.05`!)
      // Guarantees hardware Z-depth occlusion covering the seated character's lower torso & legs!
      const dash = new THREE.Mesh(dashGeo, trimMat);
      dash.position.set(0, 1.02, 0.62);
      addInkContourEdges(dash, this.geometries, this.materials, 32, 0.65);

      const steeringWheel = new THREE.Mesh(steerGeo, trimMat);
      steeringWheel.position.set(-0.36, 1.18, 0.44);
      steeringWheel.rotation.x = -0.35;

      // Side doors & cabin pillars framing the driver cleanly
      for (const sx of [-0.88, 0.88]) {
        const dr = new THREE.Mesh(doorGeo, bodyMat);
        dr.position.set(sx, 0.96, -0.05);
        addInkContourEdges(dr, this.geometries, this.materials, 32, 0.62);
        root.add(dr);
      }
      for (const [px, pz] of [[-0.88, 0.72], [0.88, 0.72], [-0.88, -0.88], [0.88, -0.88]]) {
        const pil = new THREE.Mesh(pillarGeo, trimMat);
        pil.position.set(px, 1.62, pz);
        root.add(pil);
      }
      const roof = new THREE.Mesh(roofGeo, bodyMat);
      roof.position.set(0, 2.15, -0.08);
      addInkContourEdges(roof, this.geometries, this.materials, 32, 0.62);

      // Driver seat behind character
      const seatBack = new THREE.Mesh(seatBackGeo, seatMat);
      seatBack.position.set(-0.36, 1.15, -0.35);
      addInkContourEdges(seatBack, this.geometries, this.materials, 34, 0.55);

      // Spinning wheels
      const wheels: THREE.Object3D[] = [];
      for (const wx of [-0.96, 0.96]) {
        for (const wz of [1.18, -1.18]) {
          const wg = new THREE.Group();
          wg.position.set(wx, 0.36, wz);
          const t = new THREE.Mesh(wheelGeo, tireMat);
          const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.18, 0.24, 12).rotateZ(Math.PI / 2), chromeMat);
          this.geometries.push(hub.geometry);
          wg.add(t, hub);
          root.add(wg);
          wheels.push(wg);
        }
      }
      handle.wheels = wheels;

      // Front headlights + glowing emissive RED rear brake/tail lights!
      const hlGeo = new THREE.BoxGeometry(0.32, 0.16, 0.1);
      const brakeMat = new THREE.MeshStandardMaterial({ color: 0xff2228, emissive: 0xff1e24, emissiveIntensity: 2.2 });
      const wsGlassGeo = new THREE.BoxGeometry(1.66, 0.72, 0.05);
      const wsGlassMat = new THREE.MeshStandardMaterial({ color: 0x8ad0ff, transparent: true, opacity: 0.18, roughness: 0.1 });
      this.geometries.push(hlGeo, wsGlassGeo);
      this.materials.push(brakeMat, wsGlassMat);
      for (const hx of [-0.66, 0.66]) {
        const hl = new THREE.Mesh(hlGeo, lampMat);
        hl.position.set(hx, 0.72, 1.93);
        const tl = new THREE.Mesh(hlGeo, brakeMat);
        tl.position.set(hx, 0.72, -1.93);
        root.add(hl, tl);
      }
      const wsPane = new THREE.Mesh(wsGlassGeo, wsGlassMat);
      wsPane.position.set(0, 1.56, 0.76);
      wsPane.rotation.x = -0.22;
      root.add(wsPane);

      root.add(chassis, hood, dash, steeringWheel, roof, seatBack);

      // Authentic seated `driver_seat` slot inside the cabin (behind dashboard & door occluders,
      // elevated so driver's full head & mouth stay cleanly ABOVE the steering wheel rim!)
      const driverSlot = new THREE.Object3D();
      driverSlot.position.set(-0.34, 0.50, 0.02);
      const passSlot = new THREE.Object3D();
      passSlot.position.set(0.38, 0.50, 0.02);
      root.add(driverSlot, passSlot);
      handle.slots['driver_seat'] = driverSlot;
      handle.slots['passenger_seat'] = passSlot;
      handle.slots['default'] = driverSlot;
    } else if (spec.kind === 'balcony_railing') {
      // Steel & glass balcony railing positioned strictly in front of `on_balcony` slot for Z-depth leg occlusion!
      const steelMat = new THREE.MeshStandardMaterial({ color: 0x242c3b, roughness: 0.42, metalness: 0.65 });
      const glassMat = new THREE.MeshStandardMaterial({ color: 0x8cc2e8, transparent: true, opacity: 0.34, roughness: 0.15 });
      this.materials.push(steelMat, glassMat);
      const topBarGeo = new THREE.BoxGeometry(5.6, 0.1, 0.12);
      const glassGeo = new THREE.BoxGeometry(5.4, 0.96, 0.06);
      const postGeo = new THREE.BoxGeometry(0.09, 1.12, 0.1);
      this.geometries.push(topBarGeo, glassGeo, postGeo);

      const topBar = new THREE.Mesh(topBarGeo, steelMat);
      topBar.position.set(0, 1.08, 0);
      addInkContourEdges(topBar, this.geometries, this.materials, 32, 0.62);
      const glass = new THREE.Mesh(glassGeo, glassMat);
      glass.position.set(0, 0.56, 0);
      root.add(topBar, glass);
      for (const px of [-2.6, -0.9, 0.9, 2.6]) {
        const p = new THREE.Mesh(postGeo, steelMat);
        p.position.set(px, 0.56, 0);
        root.add(p);
      }
      const balSlot = new THREE.Object3D();
      balSlot.position.set(0, 0, -0.45);
      root.add(balSlot);
      handle.slots['on_balcony'] = balSlot;
      handle.slots['default'] = balSlot;
    } else if (spec.kind === 'office_chair') {
      const chairMat = new THREE.MeshStandardMaterial({ color: 0x2b3242, roughness: 0.68 });
      this.materials.push(chairMat);
      const seatGeo = new THREE.BoxGeometry(0.68, 0.12, 0.65);
      const backGeo = new THREE.BoxGeometry(0.66, 0.88, 0.12);
      const stemGeo = new THREE.CylinderGeometry(0.05, 0.05, 0.52, 8);
      this.geometries.push(seatGeo, backGeo, stemGeo);
      const seat = new THREE.Mesh(seatGeo, chairMat);
      seat.position.y = 0.52;
      const back = new THREE.Mesh(backGeo, chairMat);
      back.position.set(0, 0.98, -0.28);
      const stem = new THREE.Mesh(stemGeo, brassMat);
      stem.position.y = 0.26;
      addInkContourEdges(back, this.geometries, this.materials, 34, 0.55);
      root.add(seat, back, stem);
    } else if (spec.kind === 'grandfather_clock') {
      const bodyGeo = new THREE.BoxGeometry(0.76, 2.5, 0.48);
      const dialGeo = new THREE.CircleGeometry(0.28, 20);
      const dialMat = new THREE.MeshStandardMaterial({ color: 0xf5ead2, roughness: 0.6 });
      const handMat = new THREE.MeshBasicMaterial({ color: 0x1a1614 });
      const hrGeo = new THREE.BoxGeometry(0.03, 0.16, 0.02);
      hrGeo.translate(0, 0.07, 0);
      const mnGeo = new THREE.BoxGeometry(0.022, 0.23, 0.02);
      mnGeo.translate(0, 0.1, 0);
      this.geometries.push(bodyGeo, dialGeo, hrGeo, mnGeo);
      this.materials.push(dialMat, handMat);

      const body = new THREE.Mesh(bodyGeo, woodMat);
      body.position.y = 1.25;
      addInkContourEdges(body, this.geometries, this.materials, 34, 0.6);
      const dial = new THREE.Mesh(dialGeo, dialMat);
      dial.position.set(0, 1.98, 0.25);
      const hour = new THREE.Mesh(hrGeo, handMat);
      hour.position.set(0, 1.98, 0.265);
      const min = new THREE.Mesh(mnGeo, handMat);
      min.position.set(0, 1.98, 0.27);
      const sec = new THREE.Mesh(mnGeo, new THREE.MeshBasicMaterial({ color: 0xc83228 }));
      sec.position.set(0, 1.98, 0.275);
      this.materials.push(sec.material as THREE.Material);
      root.add(body, dial, hour, min, sec);
      handle.clockHands = { hour, min, sec };
    } else if (spec.kind === 'judge_bench') {
      const benchGeo = new THREE.BoxGeometry(3.4, 1.18, 1.1);
      const topGeo = new THREE.BoxGeometry(3.6, 0.14, 1.25);
      this.geometries.push(benchGeo, topGeo);
      const b = new THREE.Mesh(benchGeo, woodMat);
      b.position.y = 0.59;
      addInkContourEdges(b, this.geometries, this.materials, 32, 0.65);
      const t = new THREE.Mesh(topGeo, darkWoodMat);
      t.position.y = 1.22;
      root.add(b, t);
      const slot = new THREE.Object3D();
      slot.position.set(0, 0, -0.78);
      root.add(slot);
      handle.slots['behind_desk'] = slot;
      handle.slots['default'] = slot;
    } else if (spec.kind === 'ocean_liner_hull') {
      // Compact 4-funnel ocean liner for multi-zone ocean stories
      const hullMat = new THREE.MeshStandardMaterial({ color: 0x1a2232, roughness: 0.52 });
      const superMat = new THREE.MeshStandardMaterial({ color: 0xe6dcc8, roughness: 0.66 });
      const ochreMat = new THREE.MeshStandardMaterial({ color: 0xd09446, roughness: 0.56 });
      this.materials.push(hullMat, superMat, ochreMat);
      const hullGeo = new THREE.BoxGeometry(1.5, 1.0, 5.4);
      const superGeo = new THREE.BoxGeometry(1.24, 0.55, 3.8);
      const funGeo = new THREE.CylinderGeometry(0.18, 0.2, 0.95, 12);
      this.geometries.push(hullGeo, superGeo, funGeo);
      const hull = new THREE.Mesh(hullGeo, hullMat);
      hull.position.y = 0.45;
      addInkContourEdges(hull, this.geometries, this.materials, 34, 0.62);
      const sup = new THREE.Mesh(superGeo, superMat);
      sup.position.y = 1.22;
      addInkContourEdges(sup, this.geometries, this.materials, 34, 0.58);
      root.add(hull, sup);
      for (const fz of [1.1, 0.35, -0.4, -1.15]) {
        const fn = new THREE.Mesh(funGeo, ochreMat);
        fn.position.set(0, 1.92, fz);
        fn.rotation.x = -0.14;
        addInkContourEdges(fn, this.geometries, this.materials, 36, 0.5);
        root.add(fn);
      }
    } else if (spec.kind === 'highway_sign') {
      const signTex = createHighwaySignTexture(spec.label || 'CAO TỐC ĐÔ THỊ · 80 KM/H');
      this.textures.push(signTex);
      const boardGeo = new THREE.BoxGeometry(4.4, 1.18, 0.16);
      const faceGeo = new THREE.PlaneGeometry(4.32, 1.12);
      const backMat = new THREE.MeshStandardMaterial({ color: 0x165e3f, roughness: 0.55 });
      const faceMat = new THREE.MeshStandardMaterial({ map: signTex, roughness: 0.45 });
      this.geometries.push(boardGeo, faceGeo);
      this.materials.push(backMat, faceMat);
      const b = new THREE.Mesh(boardGeo, backMat);
      addInkContourEdges(b, this.geometries, this.materials, 32, 0.65);
      const f = new THREE.Mesh(faceGeo, faceMat);
      f.position.z = 0.086;
      root.add(b, f);
    } else if (spec.kind === 'speedometer') {
      const c = document.createElement('canvas');
      c.width = 512;
      c.height = 512;
      const ctx = c.getContext('2d')!;
      const initStr = spec.initialValue || '80';
      drawSpeedometerCanvas(ctx, spec.label || 'KM/H', initStr);
      const tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = 4;
      this.textures.push(tex);

      const discGeo = new THREE.CylinderGeometry(0.72, 0.72, 0.12, 28);
      discGeo.rotateX(Math.PI / 2);
      const faceGeo = new THREE.CircleGeometry(0.69, 28);
      const needleGeo = new THREE.BoxGeometry(0.04, 0.52, 0.03);
      needleGeo.translate(0, 0.2, 0);
      const capGeo = new THREE.CylinderGeometry(0.08, 0.08, 0.06, 14);
      capGeo.rotateX(Math.PI / 2);
      const bezelMat = new THREE.MeshStandardMaterial({ color: 0x1e2533, roughness: 0.4, metalness: 0.6 });
      const faceMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.45 });
      const needleMat = new THREE.MeshStandardMaterial({ color: 0xff3b42, emissive: 0xd9262e, emissiveIntensity: 0.9 });
      this.geometries.push(discGeo, faceGeo, needleGeo, capGeo);
      this.materials.push(bezelMat, faceMat, needleMat);

      const bezel = new THREE.Mesh(discGeo, bezelMat);
      addInkContourEdges(bezel, this.geometries, this.materials, 36, 0.6);
      const face = new THREE.Mesh(faceGeo, faceMat);
      face.position.z = 0.065;
      const needlePivot = new THREE.Group();
      needlePivot.position.set(0, 0, 0.085);
      const needle = new THREE.Mesh(needleGeo, needleMat);
      const cap = new THREE.Mesh(capGeo, bezelMat);
      needlePivot.add(needle, cap);
      root.add(bezel, face, needlePivot);

      handle.speedometer = {
        needlePivot,
        readoutCanvas: c,
        readoutCtx: ctx,
        readoutTex: tex,
        label: spec.label || 'KM/H',
        lastVal: initStr,
      };
    } else if (spec.kind === 'custom_svg_prop' && spec.customSvg) {
      const geo = new THREE.PlaneGeometry(1.75, 1.35);
      const mat = new THREE.MeshStandardMaterial({
        transparent: true,
        alphaTest: 0.14,
        roughness: 0.58,
        side: THREE.DoubleSide,
      });
      this.geometries.push(geo);
      this.materials.push(mat);
      const mesh = new THREE.Mesh(geo, mat);
      root.add(mesh);
      handle.customSvgMat = mat;
      handle.customSvgRaw = spec.customSvg;
      this.pendingSvgMounts.push({ svg: spec.customSvg, mat, size: 768 });
    } else if (spec.kind === 'iceberg') {
      const iceMat = new THREE.MeshStandardMaterial({ color: 0x9cd4ee, roughness: 0.34, flatShading: true });
      this.materials.push(iceMat);
      for (const [px, py, pz, r, h] of [[0, 1.4, 0, 1.4, 2.8], [-1.0, 0.9, 0.3, 1.0, 1.9], [1.0, 0.8, -0.2, 1.1, 1.7]]) {
        const g = new THREE.ConeGeometry(r, h, 6);
        this.geometries.push(g);
        const m = new THREE.Mesh(g, iceMat);
        m.position.set(px, py, pz);
        addInkContourEdges(m, this.geometries, this.materials, 28, 0.48);
        root.add(m);
      }
    }

    return handle;
  }

  private buildAtmosphericVfxPools(): void {
    // 1. Slanted rain streak lines (lightweight deterministic pool)
    const rainCount = 90;
    const rainPos = new Float32Array(rainCount * 6);
    this.rainBasePos = new Float32Array(rainCount * 3);
    let s = 31337 >>> 0;
    const rand = () => {
      s = (s * 1664525 + 1013904223) >>> 0;
      return s / 4294967296;
    };
    for (let i = 0; i < rainCount; i++) {
      const rx = (rand() - 0.5) * 9.0;
      const ry = rand() * 6.5;
      const rz = (rand() - 0.5) * 7.5;
      this.rainBasePos[i * 3] = rx;
      this.rainBasePos[i * 3 + 1] = ry;
      this.rainBasePos[i * 3 + 2] = rz;
      rainPos[i * 6] = rx;
      rainPos[i * 6 + 1] = ry;
      rainPos[i * 6 + 2] = rz;
      rainPos[i * 6 + 3] = rx - 0.14;
      rainPos[i * 6 + 4] = ry - 0.62;
      rainPos[i * 6 + 5] = rz;
    }
    const rGeo = new THREE.BufferGeometry();
    rGeo.setAttribute('position', new THREE.BufferAttribute(rainPos, 3));
    const rMat = new THREE.LineBasicMaterial({ color: 0xbcd8f5, transparent: true, opacity: 0.42 });
    this.geometries.push(rGeo);
    this.materials.push(rMat);
    this.rainLines = new THREE.LineSegments(rGeo, rMat);
    this.rainLines.visible = false;
    this.vfxGroup.add(this.rainLines);

    // 2. Fine atmospheric dust motes
    const dustCount = 48;
    const dustPos = new Float32Array(dustCount * 3);
    this.dustBasePos = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
      const dx = (rand() - 0.5) * 7.5;
      const dy = 0.6 + rand() * 3.8;
      const dz = (rand() - 0.5) * 6.5;
      dustPos[i * 3] = dx;
      dustPos[i * 3 + 1] = dy;
      dustPos[i * 3 + 2] = dz;
      this.dustBasePos[i * 3] = dx;
      this.dustBasePos[i * 3 + 1] = dy;
      this.dustBasePos[i * 3 + 2] = dz;
    }
    const dGeo = new THREE.BufferGeometry();
    dGeo.setAttribute('position', new THREE.BufferAttribute(dustPos, 3));
    const moteTex = createSoftHaloTexture('rgba(255,244,210,0.9)', 'rgba(255,200,120,0.2)');
    this.textures.push(moteTex);
    const dMat = new THREE.PointsMaterial({
      map: moteTex,
      size: 0.11,
      transparent: true,
      opacity: 0.48,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.geometries.push(dGeo);
    this.materials.push(dMat);
    this.dustPoints = new THREE.Points(dGeo, dMat);
    this.vfxGroup.add(this.dustPoints);

    // 3. Delicate rising smoke/incense sprite pool (12 soft wisps — NEVER giant blobs!)
    const smokeTex = createSoftHaloTexture('rgba(218, 226, 238, 0.42)', 'rgba(180, 195, 215, 0.14)');
    this.textures.push(smokeTex);
    for (let i = 0; i < 12; i++) {
      const smMat = new THREE.SpriteMaterial({ map: smokeTex, transparent: true, opacity: 0.34, depthWrite: false });
      this.materials.push(smMat);
      const sp = new THREE.Sprite(smMat);
      sp.visible = false;
      this.vfxGroup.add(sp);
      this.smokeSprites.push(sp);
    }
  }

  /**
   * Evaluates ALL deterministic prop animations, lighting flickers, ocean waves, highway
   * motion, and atmospheric VFX cleanly for `(activeBeat, beatProgress, globalSec)`.
   */
  public updateForFrame(beat: VisualBeatV2, beatProgress: number, globalSec: number): void {
    const activeZone = this.zones.get(beat.zoneId);
    const zoneOffset = activeZone ? activeZone.worldOffset : new THREE.Vector3();

    // Update ambient zone motion (highway lane scroll, ocean wave heave, lamp flicker)
    for (const z of this.zones.values()) {
      if (z.roadStripeMeshes.length > 0) {
        // Purely deterministic position from globalSec (ZERO stateful drift!)
        z.roadStripeMeshes.forEach((st, si) => {
          const baseZ = ((si * 3.1 + globalSec * 9.5) % 22) - 11;
          st.position.z = baseZ;
        });
      }
      if (z.oceanMesh && z.oceanBaseY) {
        const pos = z.oceanMesh.geometry.attributes.position as THREE.BufferAttribute;
        for (let i = 0; i < pos.count; i++) {
          pos.setY(i, z.oceanBaseY[i] + Math.sin(globalSec * 1.6 + pos.getX(i) * 0.4) * 0.07);
        }
        pos.needsUpdate = true;
      }
    }

    // Reset animated props gently to baseline, then apply active beat's `propAnimations[]`
    for (const p of this.props.values()) {
      if (p.doorPivot) p.doorPivot.rotation.y = 0;
      if (p.kind === 'office_chair') p.root.position.copy(p.basePos);
      if (p.lampLight) {
        const flick = evaluateHorrorLightFlicker(globalSec);
        p.lampLight.intensity = 4.6 * flick.intensityFactor;
        if (p.lampFlame) {
          const sc = 0.88 + 0.24 * flick.intensityFactor;
          p.lampFlame.scale.set(1, sc, 1);
        }
        if (p.lampHalo) {
          const hs = 0.85 + 0.22 * flick.intensityFactor;
          p.lampHalo.scale.set(hs, hs, 1);
        }
      }
      if (p.wheels) {
        for (const w of p.wheels) w.rotation.x = globalSec * 4.5;
      }
      if (p.clockHands) {
        p.clockHands.sec.rotation.z = -globalSec * 1.4;
        p.clockHands.min.rotation.z = -globalSec * 0.18;
        p.clockHands.hour.rotation.z = -globalSec * 0.04 - 0.6;
      }
    }

    for (const anim of beat.propAnimations || []) {
      this.applyPropAnimation(anim, beatProgress, globalSec);
    }

    // Position & update pooled Atmospheric VFX centered on the active zone!
    this.vfxGroup.position.copy(zoneOffset);
    this.updateVfx(beat.vfx || [], globalSec);
  }

  private applyPropAnimation(anim: PropAnimationV2, beatProgress: number, globalSec: number): void {
    const p = this.props.get(anim.propId);
    if (!p) return;
    const localU = Math.max(0, Math.min(1, (beatProgress - anim.triggerNorm) / Math.max(0.05, anim.durationNorm)));
    const eased = localU < 0.5 ? 4 * localU * localU * localU : 1 - Math.pow(-2 * localU + 2, 3) / 2;

    if (anim.type === 'hinge_door' && p.doorPivot) {
      const deg0 = Number(anim.fromValue ?? 0);
      const deg1 = Number(anim.toValue ?? 78);
      p.doorPivot.rotation.y = THREE.MathUtils.degToRad(deg0 + (deg1 - deg0) * eased);
    } else if (anim.type === 'flip_counter' && p.flipBoard) {
      const raw0 = parseInt(String(anim.fromValue ?? '1').replace(/\D/g, ''), 10) || 1;
      const raw1 = parseInt(String(anim.toValue ?? '148').replace(/\D/g, ''), 10) || 148;
      const curNum = Math.round(raw0 + (raw1 - raw0) * eased);
      const suffix = String(anim.toValue ?? '').replace(/[0-9]/g, '');
      const displayStr = suffix ? `${String(curNum).padStart(2, '0')}${suffix}` : String(curNum).padStart(3, '0');
      const flipPhase = (eased * 6) % 1;
      if (displayStr !== p.flipBoard.lastRenderedText || flipPhase > 0.05) {
        drawFlipCounterCanvas(p.flipBoard.ctx, p.flipBoard.label, displayStr, flipPhase);
        p.flipBoard.texture.needsUpdate = true;
        p.flipBoard.lastRenderedText = displayStr;
      }
      // Subtle physical flap tilt while numbers tick!
      const isFlipping = localU > 0.02 && localU < 0.96;
      (p.flipBoard.flapMesh.material as THREE.MeshStandardMaterial).opacity = isFlipping ? 0.55 : 0.0;
      p.flipBoard.flapMesh.rotation.x = -flipPhase * Math.PI;
    } else if (anim.type === 'wheel_spin' && p.wheels) {
      for (const w of p.wheels) w.rotation.x = globalSec * 7.5 * anim.intensity;
      p.root.position.y = p.basePos.y + Math.sin(globalSec * 18) * 0.015 * anim.intensity;
    } else if (anim.type === 'chair_slide') {
      p.root.position.z = p.basePos.z - eased * 0.65 * anim.intensity;
      p.root.rotation.y = p.baseRotY + eased * 0.45;
    } else if (anim.type === 'oil_lamp_flicker' && p.lampLight) {
      const flick = evaluateHorrorLightFlicker(globalSec * 1.45);
      p.lampLight.intensity = 5.6 * flick.intensityFactor * anim.intensity;
    } else if (anim.type === 'clock_hands' && p.clockHands) {
      const mult = 1 + eased * 4.5 * anim.intensity;
      p.clockHands.sec.rotation.z = -globalSec * 2.2 * mult;
      p.clockHands.min.rotation.z = -globalSec * 0.55 * mult;
    } else if (anim.type === 'ship_pitch') {
      p.root.rotation.z = Math.sin(globalSec * 0.9) * 0.04 + eased * 0.14 * anim.intensity;
      p.root.rotation.x = eased * 0.08 * anim.intensity;
    } else if (anim.type === 'needle_sweep' && p.speedometer) {
      const v0 = parseFloat(String(anim.fromValue ?? '80').replace(/[^0-9.]/g, '')) || 80;
      const v1 = parseFloat(String(anim.toValue ?? '0').replace(/[^0-9.]/g, '')) || 0;
      const curKmh = Math.max(0, Math.min(120, v0 + (v1 - v0) * eased));
      // 0 km/h => +135deg, 120 km/h => -135deg clockwise rotation!
      const deg = 135 - (curKmh / 120) * 270;
      p.speedometer.needlePivot.rotation.z = THREE.MathUtils.degToRad(deg);
      const disp = String(Math.round(curKmh)).padStart(2, '0');
      if (disp !== p.speedometer.lastVal) {
        drawSpeedometerCanvas(p.speedometer.readoutCtx, p.speedometer.label, disp);
        p.speedometer.readoutTex.needsUpdate = true;
        p.speedometer.lastVal = disp;
      }
    } else if (anim.type === 'scale_pop') {
      const pop = 1 + Math.sin(eased * Math.PI) * 0.18 * anim.intensity;
      p.root.scale.setScalar(pop);
    }
  }

  private updateVfx(vfxList: VfxCueV2[], globalSec: number): void {
    const hasRain = vfxList.some((v) => v.kind === 'slanted_rain');
    const hasSmoke = vfxList.some((v) => v.kind === 'incense_smoke' || v.kind === 'vehicle_exhaust_smoke' || v.kind === 'ship_funnel_smoke');
    const isIncense = vfxList.some((v) => v.kind === 'incense_smoke');

    if (this.rainLines && this.rainBasePos) {
      this.rainLines.visible = hasRain;
      if (hasRain) {
        const attr = this.rainLines.geometry.attributes.position as THREE.BufferAttribute;
        const count = this.rainBasePos.length / 3;
        for (let i = 0; i < count; i++) {
          const bx = this.rainBasePos[i * 3];
          const by = this.rainBasePos[i * 3 + 1];
          const bz = this.rainBasePos[i * 3 + 2];
          const y = ((by - globalSec * 9.5) % 6.5 + 6.5) % 6.5;
          attr.setXYZ(i * 2, bx, y, bz);
          attr.setXYZ(i * 2 + 1, bx - 0.16, y - 0.65, bz);
        }
        attr.needsUpdate = true;
      }
    }

    if (this.dustPoints && this.dustBasePos) {
      const attr = this.dustPoints.geometry.attributes.position as THREE.BufferAttribute;
      const count = this.dustBasePos.length / 3;
      for (let i = 0; i < count; i++) {
        attr.setXYZ(
          i,
          this.dustBasePos[i * 3] + Math.sin(globalSec * 0.55 + i) * 0.22,
          this.dustBasePos[i * 3 + 1] + Math.cos(globalSec * 0.42 + i * 0.7) * 0.14,
          this.dustBasePos[i * 3 + 2]
        );
      }
      attr.needsUpdate = true;
    }

    for (let i = 0; i < this.smokeSprites.length; i++) {
      const sp = this.smokeSprites[i];
      sp.visible = hasSmoke;
      if (hasSmoke) {
        const life = ((globalSec * 0.42 + i / this.smokeSprites.length) % 1);
        const baseY = isIncense ? 1.25 : 0.45;
        const baseZ = isIncense ? -2.35 : -1.8;
        sp.position.set(
          Math.sin(life * 5.2 + i) * (isIncense ? 0.18 : 0.45),
          baseY + life * (isIncense ? 1.9 : 2.8),
          baseZ - life * 0.4
        );
        const sc = (isIncense ? 0.28 : 0.55) + life * (isIncense ? 0.52 : 1.15);
        sp.scale.set(sc, sc, 1);
        (sp.material as THREE.SpriteMaterial).opacity = Math.sin(life * Math.PI) * (isIncense ? 0.28 : 0.34);
      }
    }
  }

  public clear(): void {
    this.zones.clear();
    this.props.clear();
    this.smokeSprites = [];
    this.rainLines = null;
    this.dustPoints = null;
    while (this.rootGroup.children.length > 0) {
      const ch = this.rootGroup.children[0];
      if (ch !== this.vfxGroup) {
        this.rootGroup.remove(ch);
      } else {
        break;
      }
    }
    this.rootGroup.clear();
    this.vfxGroup.clear();
    this.rootGroup.add(this.vfxGroup);
    for (const g of this.geometries) g.dispose();
    for (const m of this.materials) m.dispose();
    for (const t of this.textures) t.dispose();
    this.geometries.length = 0;
    this.materials.length = 0;
    this.textures.length = 0;
  }

  public dispose(): void {
    this.clear();
    this.texLib.dispose();
    this.scene.remove(this.rootGroup);
  }
}
