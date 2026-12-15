import * as THREE from 'three';
import { PainterlyTextureLibrary } from '../engine25d/painterlyTextures';
import { addInkContourEdges } from '../engine25d/architecturalSets';
import { createVolumetricLightShaft, evaluateHorrorLightFlicker } from '../engine25d/lightingRig';
import { sanitizeSvgString } from '../engine25d/propBuilder';
import {
  buildFallbackPropSvgV3,
  clampPropAnimRotationRadV5,
  computeSafePropDimensionsV41,
  createCachedSvgTexture,
  resolveVisibleZoneIdsForBeat,
  resolveZoneShellTypeV3,
} from './svgPropRenderer';
import type {
  CustomParticleV3,
  DioramaLayerV2,
  PropAnimationV2,
  ShellTypeV3,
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

export interface ActiveDocumentShowcaseProp {
  id: string;
  label: string;
  svgMarkup: string;
  width: number;
  height: number;
  popScale: number;
  alpha: number;
}

const DOC_SHOWCASE_KEYWORD_RE =
  /newspaper|tờ báo|\bbáo\b|decree|mật lệnh|chiếu chỉ|contract|hợp đồng|document|tài liệu|hồ sơ|invoice|hóa đơn|notice|thông báo|letter|bức thư|poster|áp phích|map|bản đồ|biển chữ|biển nhỏ|bảng tin|trát|chứng từ/i;

interface InteractivePropHandle {
  id: string;
  kind: ZoneInteractiveProp['kind'];
  label?: string;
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
  baseSvgTexture?: THREE.CanvasTexture;
  customSvgRaw?: string;
  svgStates?: Record<string, string>;
  stateTextures?: Map<string, THREE.CanvasTexture>;
  defaultStateKey?: string;
  activeStateKey?: string;
  billboard?: boolean;
  defaultVisible: boolean;
  baseScale: number;
  basePos: THREE.Vector3;
  baseRotY: number;
  layerDepth: 'back' | 'mid' | 'front';
  propWidth: number;
  propHeight: number;
  slots: Record<string, THREE.Object3D>;
}

interface ZoneRuntimeHandle {
  spec: WorldZoneSpecV2;
  shellType: ShellTypeV3;
  hasCustomScenery: boolean;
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

/**
 * Bright hand-painted daytime urban storefront facade texture (NEVER black night boxes!).
 */
function createDaytimeShopfrontFacadeCanvas(wallHex: string, awningHex: string, seed: number): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  // Warm sunlit pastel plaster wall
  const g = ctx.createLinearGradient(0, 0, 0, 512);
  g.addColorStop(0, wallHex);
  g.addColorStop(1, '#EADEC8');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 512, 512);

  // Subtle horizontal stucco bands & pilasters
  ctx.fillStyle = 'rgba(26, 22, 20, 0.08)';
  ctx.fillRect(0, 210, 512, 12);
  ctx.fillRect(0, 488, 512, 24);

  // Upper floor daylight windows (sky reflection blue-cream — NEVER glowing night yellow!)
  for (const wx of [54, 198, 342]) {
    ctx.fillStyle = '#B8DCF2';
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.roundRect(wx, 48, 114, 128, 10);
    ctx.fill();
    ctx.stroke();
    // Crisp white window mullions + diagonal sunlight glint
    ctx.strokeStyle = '#FFFDF8';
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(wx + 57, 52);
    ctx.lineTo(wx + 57, 172);
    ctx.moveTo(wx + 4, 112);
    ctx.lineTo(wx + 110, 112);
    ctx.stroke();
    ctx.fillStyle = 'rgba(255, 255, 255, 0.35)';
    ctx.beginPath();
    ctx.moveTo(wx + 14, 58);
    ctx.lineTo(wx + 48, 58);
    ctx.lineTo(wx + 14, 104);
    ctx.closePath();
    ctx.fill();
  }

  // Ground-floor shopfront signboard fascia (mounted neatly above awning!)
  ctx.fillStyle = '#FFF9EC';
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.roundRect(36, 232, 440, 56, 10);
  ctx.fill();
  ctx.stroke();

  // Striped colorful shop awning
  const stripeW = 44;
  for (let x = 28, si = 0; x < 480; x += stripeW, si++) {
    ctx.fillStyle = si % 2 === 0 ? awningHex : '#FFF9F0';
    ctx.fillRect(x, 294, Math.min(stripeW, 484 - x), 42);
  }
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 6;
  ctx.strokeRect(28, 294, 456, 42);

  // Ground-floor bright glass display window + wooden shop door
  ctx.fillStyle = '#D6EEF8';
  ctx.fillRect(46, 352, 260, 132);
  ctx.strokeRect(46, 352, 260, 132);

  ctx.fillStyle = seed % 2 === 0 ? '#A46A44' : '#7C5840';
  ctx.fillRect(334, 344, 128, 162);
  ctx.strokeRect(334, 344, 128, 162);
  ctx.fillStyle = '#E8B84A';
  ctx.beginPath();
  ctx.arc(356, 428, 8, 0, Math.PI * 2);
  ctx.fill();

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Hand-painted warm traditional screen / mural wall for bright enclosed historical halls.
 */
function createTraditionalScreenWallCanvas(wallHex: string, trimHex: string): THREE.CanvasTexture {
  const c = document.createElement('canvas');
  c.width = 512;
  c.height = 512;
  const ctx = c.getContext('2d')!;

  ctx.fillStyle = wallHex;
  ctx.fillRect(0, 0, 512, 512);

  // Soft ink-wash mountain painting panel in upper half
  const skyG = ctx.createLinearGradient(0, 40, 0, 310);
  skyG.addColorStop(0, '#F7ECD5');
  skyG.addColorStop(1, '#E8D5B0');
  ctx.fillStyle = skyG;
  ctx.fillRect(28, 36, 456, 290);

  ctx.fillStyle = 'rgba(122, 138, 122, 0.35)';
  ctx.beginPath();
  ctx.moveTo(28, 326);
  ctx.quadraticCurveTo(140, 150, 260, 260);
  ctx.quadraticCurveTo(370, 130, 484, 326);
  ctx.closePath();
  ctx.fill();

  ctx.fillStyle = 'rgba(92, 108, 96, 0.32)';
  ctx.beginPath();
  ctx.moveTo(28, 326);
  ctx.quadraticCurveTo(210, 210, 355, 285);
  ctx.quadraticCurveTo(435, 220, 484, 326);
  ctx.closePath();
  ctx.fill();

  // Warm wooden wainscot & lattice grid
  ctx.fillStyle = trimHex;
  ctx.fillRect(0, 355, 512, 157);
  ctx.strokeStyle = '#1A1614';
  ctx.lineWidth = 6;
  ctx.strokeRect(28, 36, 456, 290);
  for (const x of [142, 256, 370]) {
    ctx.beginPath();
    ctx.moveTo(x, 36);
    ctx.lineTo(x, 326);
    ctx.stroke();
  }
  ctx.fillStyle = '#D9A443';
  ctx.fillRect(0, 344, 512, 14);
  ctx.strokeRect(0, 344, 512, 14);

  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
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
  private readonly customParticlesGroup = new THREE.Group();
  private pendingSvgMounts: Array<{
    svg: string;
    mat: THREE.MeshStandardMaterial | THREE.MeshBasicMaterial;
    size: number;
  }> = [];
  private pendingStateMounts: Array<{
    handle: InteractivePropHandle;
    stateKey: string;
    svg: string;
    size: number;
  }> = [];
  private pendingParticleSvgs: string[] = [];
  private customParticleSprites: THREE.Sprite[] = [];
  private particleTexCache = new Map<string, THREE.CanvasTexture>();

  // Global sky & atmospheric lighting handles
  private skyMat: THREE.ShaderMaterial | null = null;
  private skyDomeMesh: THREE.Mesh | null = null;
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
    this.customParticlesGroup.name = 'CustomParticlesV3';
    this.rootGroup.add(this.vfxGroup, this.customParticlesGroup);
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

    // Queue any custom_svg particles used across beats so they rasterize before frame 0
    for (const beat of storyboard.beats || []) {
      for (const pt of beat.customParticles || []) {
        if (pt.kind === 'custom_svg' && pt.svgMarkup) {
          this.pendingParticleSvgs.push(pt.svgMarkup);
        }
      }
    }

    this.buildAtmosphericVfxPools();
    this.buildCustomParticlePool();
  }

  /**
   * Asynchronously rasterizes ALL sanitized SVG diorama layers (`dioramaLayers[]`),
   * infinite V3 `svgMarkup` / `svgStates` props, and `custom_svg` particles at crisp `512px–1024px`!
   */
  public async prepareSvgAssets(): Promise<void> {
    const queue = this.pendingSvgMounts.splice(0, this.pendingSvgMounts.length);
    const stateQueue = this.pendingStateMounts.splice(0, this.pendingStateMounts.length);
    const ptSvgs = this.pendingParticleSvgs.splice(0, this.pendingParticleSvgs.length);

    await Promise.all([
      ...queue.map(async (item) => {
        const tex =
          item.size <= 512
            ? await createCachedSvgTexture(item.svg, item.size)
            : await rasterizeHighResSvgTexture(item.svg, item.size);
        if (tex) {
          this.textures.push(tex);
          item.mat.map = tex;
          item.mat.needsUpdate = true;
          for (const h of this.props.values()) {
            if (h.customSvgMat === item.mat) h.baseSvgTexture = tex;
          }
        }
      }),
      ...stateQueue.map(async (st) => {
        // V6 Opaque-Grey-Block Guard: if `svgStates[stateKey]` fails alpha sanity check, fall back cleanly to base SVG!
        let tex = await createCachedSvgTexture(st.svg, st.size);
        if (!tex && st.handle.customSvgRaw) {
          tex = await createCachedSvgTexture(st.handle.customSvgRaw, st.size);
        }
        if (tex) {
          this.textures.push(tex);
          if (!st.handle.stateTextures) st.handle.stateTextures = new Map();
          st.handle.stateTextures.set(st.stateKey, tex);
          if (
            st.handle.customSvgMat &&
            st.handle.activeStateKey === st.stateKey
          ) {
            st.handle.customSvgMat.map = tex;
            st.handle.customSvgMat.needsUpdate = true;
          }
        }
      }),
      ...ptSvgs.map(async (svg) => {
        const key = `custom_svg|${svg.slice(0, 64)}|${svg.length}`;
        if (this.particleTexCache.has(key)) return;
        const tex = await createCachedSvgTexture(svg, 256);
        if (tex) {
          this.textures.push(tex);
          this.particleTexCache.set(key, tex);
        }
      }),
    ]);
  }

  public getZoneWorldOffset(zoneId: string): THREE.Vector3 {
    const z = this.zones.get(zoneId);
    if (z) return z.worldOffset.clone();
    const first = this.zones.values().next().value;
    return first ? first.worldOffset.clone() : new THREE.Vector3(0, 0, 0);
  }

  public zoneHasCustomScenery(zoneId: string): boolean {
    return Boolean(this.zones.get(zoneId)?.hasCustomScenery);
  }

  public setAllZonesVisibleForOverlayPass(visible: boolean): void {
    for (const zHandle of this.zones.values()) {
      zHandle.group.visible = visible;
    }
  }

  public getPropLayerDepth(propId: string): 'back' | 'mid' | 'front' | null {
    const p = this.props.get(propId);
    return p ? p.layerDepth : null;
  }

  public getPropSvgInfo(propId: string | null | undefined): { svgMarkup: string | null; label: string } {
    if (!propId) return { svgMarkup: null, label: '' };
    const p = this.props.get(propId);
    if (!p) return { svgMarkup: null, label: '' };
    const activeSvg =
      (p.activeStateKey && p.svgStates?.[p.activeStateKey]) || p.customSvgRaw || null;
    return { svgMarkup: activeSvg, label: p.label || p.kind || '' };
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
    const firstShell = resolveZoneShellTypeV3(primaryZone);
    const hideStars = isDay || firstShell === 'enclosed_room' || primaryZone.skyStyle === 'interior_enclosed';
    this.skyMat = createSmoothGradientSkyMaterial(skyTop, skyMid, skyHor, !hideStars, isDay && !hideStars);
    this.geometries.push(skyGeo);
    this.materials.push(this.skyMat);
    const skyDome = new THREE.Mesh(skyGeo, this.skyMat);
    this.skyDomeMesh = skyDome;
    this.rootGroup.add(skyDome);

    // Motivated colored lighting calibrated so light skin/white shirts NEVER blow out with bloom!
    this.hemiLight = new THREE.HemisphereLight(
      isDay ? 0xfff0d8 : isHorror ? 0x7eaad8 : 0x9ec6ee,
      isDay ? 0x3b486b : 0x243050,
      isDay ? 1.18 : isHorror ? 1.05 : 1.08
    );
    this.rootGroup.add(this.hemiLight);

    this.dirLight = new THREE.DirectionalLight(
      isDay ? 0xffecd0 : isHorror ? 0xffba6c : 0xd4e8fa,
      isDay ? 1.72 : isHorror ? 1.48 : 1.58
    );
    this.dirLight.position.set(-14, 18, 16);
    this.dirLight.castShadow = true;
    this.dirLight.shadow.mapSize.set(1024, 1024);
    this.dirLight.shadow.bias = -0.0005;
    this.rootGroup.add(this.dirLight);

    this.rimLight = new THREE.DirectionalLight(
      isHorror ? 0x82c2f5 : isSciFi ? 0x5ce1ff : 0xffb86c,
      isHorror ? 1.15 : 0.92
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
    const shellType = resolveZoneShellTypeV3(spec);
    const hasCustomScenery = Boolean(
      (spec.backdropLayers &&
        (spec.backdropLayers.far_bg ||
          spec.backdropLayers.mid_bg ||
          spec.backdropLayers.floor_stage ||
          spec.backdropLayers.fg_frame)) ||
        (spec.backdropImagePath && spec.backdropImagePath.trim().length > 0)
    );
    const roadStripeMeshes: THREE.Mesh[] = [];
    let oceanMesh: THREE.Mesh | undefined;
    let oceanBaseY: Float32Array | undefined;

    // Zone-motivated local fill light (calibrated so pale faces/clothes never overexpose)
    const accentHex = spec.palette?.accent || spec.accentHex || '#FFBE6B';
    const accentLight = new THREE.PointLight(
      new THREE.Color(accentHex).getHex(),
      spec.lightingMood === 'oil_lamp_flicker' ? 3.8 : 2.6,
      15.0,
      1.5
    );
    accentLight.position.set(-1.6, 2.8, 1.8);
    group.add(accentLight);

    // V4.6 Tier 1 & Tier 2 Scenery Rule:
    // When `zone.backdropLayers` OR `zone.backdropImagePath` is active, COMPLETELY SKIP
    // legacy 3D procedural wall/box buildings so custom scenery shines cleanly with ZERO overlap!
    const isDayZone =
      spec.lightingMood === 'golden_daylight' ||
      spec.skyStyle === 'day_gradient' ||
      spec.skyStyle === 'sunset_warm';
    const isHorrorNightZone =
      spec.lightingMood === 'oil_lamp_flicker' ||
      spec.skyStyle === 'horror_indigo' ||
      spec.skyStyle === 'night_stars';

    if (!hasCustomScenery) {
      switch (spec.theme) {
        case 'village_wooden_house':
          if (!isHorrorNightZone && (shellType === 'outdoor_nature' || isDayZone)) {
            this.buildOpenCountrysideNatureZone(group, spec, seed);
          } else {
            this.buildVillageWoodenHouseZone(group, seed);
          }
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
          this.buildCityStreetZone(group, seed, spec);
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
          this.buildHistoricalHallZone(group, seed, spec);
          break;
        case 'science_lab':
          this.buildScienceLabZone(group, seed);
          break;
        case 'canyon_rail':
          this.buildCanyonRailZone(group, seed);
          break;
        case 'universal_diorama':
        case 'custom_procedural':
          this.buildUniversalDioramaZone(group, spec, seed, shellType);
          break;
        case 'dark_forest':
        default:
          if (shellType === 'enclosed_room') {
            this.buildUniversalDioramaZone(group, spec, seed, 'enclosed_room');
          } else if (shellType === 'outdoor_nature' && isDayZone) {
            this.buildOpenCountrysideNatureZone(group, spec, seed);
          } else {
            this.buildDarkForestZone(group, seed);
          }
          break;
      }

      if (
        (shellType === 'enclosed_room' || spec.skyStyle === 'interior_enclosed') &&
        spec.theme !== 'ancestral_altar' &&
        spec.theme !== 'historical_hall' &&
        spec.theme !== 'universal_diorama' &&
        spec.theme !== 'custom_procedural'
      ) {
        this.ensureEnclosedRoomEnvelope(group, spec, seed);
      }

      if (spec.dioramaLayers && spec.dioramaLayers.length > 0) {
        this.mountDioramaSvgLayers(group, spec.dioramaLayers);
      }
    }

    // Mount all declared interactive props inside this zone (built-in 3D + infinite V3 SVG props!)
    for (const pSpec of spec.props || []) {
      const handle = this.buildInteractiveProp(spec.id, pSpec, seed, spec, shellType);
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

    // V4.1 Hard Zone Isolation: EVERY zone starts hidden until explicitly activated by `updateForFrame()`!
    group.visible = false;
    this.rootGroup.add(group);
    this.zones.set(spec.id, {
      spec,
      shellType,
      hasCustomScenery,
      group,
      worldOffset: offset,
      accentLight,
      roadStripeMeshes,
      oceanMesh,
      oceanBaseY,
    });
  }

  // --- V4 BRIGHT OPEN COUNTRYSIDE / NATURE ZONE (ZERO WOODEN WALL OR WINDOW BOX BLOCKING SKY!) ---
  private buildOpenCountrysideNatureZone(group: THREE.Group, spec: WorldZoneSpecV2, seed: number): void {
    const grassTex = this.texLib.createGrassTexturePair(6, 6, seed + 411);
    const groundTex = this.texLib.createGroundTexturePair(4, 5, seed + 412);
    const floorHex = spec.palette?.floor || '#8FC46A';
    const pathHex = spec.palette?.trim || '#D9B98A';

    const meadowMat = new THREE.MeshStandardMaterial({
      map: grassTex.map,
      color: new THREE.Color(floorHex),
      roughness: 0.9,
    });
    const pathMat = new THREE.MeshStandardMaterial({
      map: groundTex.map,
      color: new THREE.Color(pathHex),
      roughness: 0.88,
    });
    const farHillMat = new THREE.MeshStandardMaterial({ color: 0x6ea87c, roughness: 0.92 });
    const midHillMat = new THREE.MeshStandardMaterial({ color: 0x5d9d62, roughness: 0.9 });
    const trunkMat = new THREE.MeshStandardMaterial({ color: 0x6c4830, roughness: 0.88 });
    const foliageLightMat = new THREE.MeshStandardMaterial({ color: 0x55a852, roughness: 0.86 });
    const foliageDeepMat = new THREE.MeshStandardMaterial({ color: 0x3b8443, roughness: 0.88 });
    const cloudMat = new THREE.MeshBasicMaterial({ color: 0xfffdf8, transparent: true, opacity: 0.82, fog: false });
    this.materials.push(
      meadowMat,
      pathMat,
      farHillMat,
      midHillMat,
      trunkMat,
      foliageLightMat,
      foliageDeepMat,
      cloudMat
    );

    const meadowGeo = new THREE.PlaneGeometry(34, 30);
    meadowGeo.rotateX(-Math.PI / 2);
    const pathGeo = new THREE.PlaneGeometry(4.6, 18);
    pathGeo.rotateX(-Math.PI / 2);
    const hillGeo = new THREE.SphereGeometry(5.8, 22, 14);
    const trunkGeo = new THREE.CylinderGeometry(0.14, 0.22, 3.6, 8);
    const crownGeo = new THREE.SphereGeometry(1.25, 12, 10);
    const cloudGeo = new THREE.SphereGeometry(1.4, 12, 10);
    this.geometries.push(meadowGeo, pathGeo, hillGeo, trunkGeo, crownGeo, cloudGeo);

    const meadow = new THREE.Mesh(meadowGeo, meadowMat);
    meadow.receiveShadow = true;
    const path = new THREE.Mesh(pathGeo, pathMat);
    path.position.set(0, 0.015, 0.5);
    path.receiveShadow = true;
    group.add(meadow, path);

    // Layered rolling sunlit hills in parallax distance (completely open sky above!)
    for (const [hx, hy, hz, sx, sy, mat] of [
      [-9.5, -2.1, -14.5, 1.85, 0.88, farHillMat],
      [8.8, -1.9, -15.5, 2.0, 0.95, farHillMat],
      [-5.6, -2.4, -10.8, 1.5, 0.72, midHillMat],
      [6.2, -2.5, -10.2, 1.55, 0.7, midHillMat],
    ] as const) {
      const hill = new THREE.Mesh(hillGeo, mat);
      hill.position.set(hx, hy, hz);
      hill.scale.set(sx, sy, 0.75);
      group.add(hill);
    }

    // Soft puffy cartoon clouds floating high in the sky
    for (const [cx, cy, cz, sc] of [
      [-5.2, 7.6, -15.0, 1.1],
      [3.8, 8.4, -16.5, 1.3],
      [-1.0, 6.8, -17.5, 0.9],
    ]) {
      const cg = new THREE.Group();
      cg.position.set(cx, cy, cz);
      cg.scale.set(sc * 1.4, sc * 0.65, sc * 0.6);
      const c1 = new THREE.Mesh(cloudGeo, cloudMat);
      const c2 = new THREE.Mesh(cloudGeo, cloudMat);
      c2.position.set(-1.0, -0.15, 0.1);
      c2.scale.setScalar(0.75);
      const c3 = new THREE.Mesh(cloudGeo, cloudMat);
      c3.position.set(1.05, -0.1, 0.1);
      c3.scale.setScalar(0.8);
      cg.add(c1, c2, c3);
      group.add(cg);
    }

    // Sunlit framing trees / village foliage strictly along outer edges (never blocking central characters!)
    for (const [tx, tz, sc, useLight] of [
      [-5.6, -4.2, 1.0, true],
      [5.8, -4.6, 1.08, false],
      [-6.8, -0.5, 0.92, false],
      [6.6, -0.8, 0.95, true],
    ] as const) {
      const tr = new THREE.Mesh(trunkGeo, trunkMat);
      tr.position.set(tx, 1.8 * sc, tz);
      tr.scale.setScalar(sc);
      const cr = new THREE.Mesh(crownGeo, useLight ? foliageLightMat : foliageDeepMat);
      cr.position.set(tx, 3.8 * sc, tz);
      cr.scale.set(sc * 1.15, sc * 0.95, sc);
      addInkContourEdges(cr, this.geometries, this.materials, 38, 0.36);
      group.add(tr, cr);
    }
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

  // --- THEME 5: CITY STREET (BRIGHT DAYTIME SHOPFRONTS WHEN DAYLIGHT/SUNSET!) ---
  private buildCityStreetZone(group: THREE.Group, seed: number, spec?: WorldZoneSpecV2): void {
    const isDay =
      !spec ||
      spec.lightingMood === 'golden_daylight' ||
      spec.skyStyle === 'day_gradient' ||
      spec.skyStyle === 'sunset_warm' ||
      spec.lightingMood === 'warm_interior';

    const roadTex = isDay
      ? this.texLib.createCobblestoneTexturePair(4, 5, seed + 30).map
      : createHighwayAsphaltTexture();
    if (!isDay) this.textures.push(roadTex);

    const wallHex = spec?.palette?.wall || '#F5E7CE';
    const accentHex = spec?.palette?.accent || '#D65A38';
    const facadeTexA = isDay
      ? createDaytimeShopfrontFacadeCanvas(wallHex, accentHex, seed + 31)
      : this.texLib.createArchitecturalFacadeTexture('city', seed + 31);
    const facadeTexB = isDay
      ? createDaytimeShopfrontFacadeCanvas('#E8EFE6', '#3A82B5', seed + 32)
      : facadeTexA;
    if (isDay) this.textures.push(facadeTexA, facadeTexB);

    const roadMat = new THREE.MeshStandardMaterial({
      map: roadTex,
      color: isDay ? 0xc8c0b4 : 0xffffff,
      roughness: 0.78,
    });
    const walkMat = new THREE.MeshStandardMaterial({
      color: isDay ? 0xe4d9c6 : 0x7a8090,
      roughness: 0.85,
    });
    const bldgMatA = new THREE.MeshStandardMaterial({ map: facadeTexA, roughness: 0.74 });
    const bldgMatB = new THREE.MeshStandardMaterial({ map: facadeTexB, roughness: 0.74 });
    this.materials.push(roadMat, walkMat, bldgMatA, bldgMatB);

    const roadGeo = new THREE.PlaneGeometry(16, 20);
    roadGeo.rotateX(-Math.PI / 2);
    const walkGeo = new THREE.BoxGeometry(3.6, 0.2, 20);
    this.geometries.push(roadGeo, walkGeo);
    const road = new THREE.Mesh(roadGeo, roadMat);
    road.receiveShadow = true;
    group.add(road);
    for (const sx of [-5.2, 5.2]) {
      const sw = new THREE.Mesh(walkGeo, walkMat);
      sw.position.set(sx, 0.1, 0);
      sw.receiveShadow = true;
      addInkContourEdges(sw, this.geometries, this.materials, 34, 0.45);
      group.add(sw);
    }

    // V4.5 Anti-Repetition Outdoor Urban Variants (Plaza vs Cafe vs Train Station vs Hash-Varied Street!)
    const zoneLabelLow = `${spec?.id || ''} ${spec?.name || ''} ${spec?.visualPrompt || ''}`.toLowerCase();
    const isPlaza = /quảng trường|plaza|square|tháp|eiffel|champ/.test(zoneLabelLow);
    const isCafe = /cà phê|cafe|coffee|bistro|quán/.test(zoneLabelLow);
    const isTrainStation = /sân ga|ga tàu|train|station|railway/.test(zoneLabelLow);

    if (isPlaza && isDay) {
      // Wide sunlit open plaza (ZERO narrow box corridor pinching the sky!) with distant trees & iron lamp posts
      const treeTrunkMat = new THREE.MeshStandardMaterial({ color: 0x6b4730, roughness: 0.88 });
      const treeLeafMat = new THREE.MeshStandardMaterial({ color: 0x4b9358, roughness: 0.86 });
      const lampPostMat = new THREE.MeshStandardMaterial({ color: 0x2d3748, roughness: 0.45, metalness: 0.6 });
      this.materials.push(treeTrunkMat, treeLeafMat, lampPostMat);
      const tGeo = new THREE.CylinderGeometry(0.14, 0.2, 2.6, 8);
      const cGeo = new THREE.SphereGeometry(1.15, 12, 10);
      const pGeo = new THREE.CylinderGeometry(0.06, 0.08, 3.8, 8);
      this.geometries.push(tGeo, cGeo, pGeo);
      for (const [tx, tz] of [[-4.8, -5.2], [4.8, -5.2], [-6.2, -9.8], [6.2, -9.8]]) {
        const tr = new THREE.Mesh(tGeo, treeTrunkMat);
        tr.position.set(tx, 1.3, tz);
        const cr = new THREE.Mesh(cGeo, treeLeafMat);
        cr.position.set(tx, 2.9, tz);
        addInkContourEdges(cr, this.geometries, this.materials, 36, 0.35);
        group.add(tr, cr);
      }
      for (const lx of [-3.4, 3.4]) {
        const lp = new THREE.Mesh(pGeo, lampPostMat);
        lp.position.set(lx, 1.9, -4.4);
        group.add(lp);
      }
      return;
    }

    if (isTrainStation && isDay) {
      // Classic iron train station arch roof + platform pillars (completely distinct from street buildings!)
      const ironMat = new THREE.MeshStandardMaterial({ color: 0x3b485b, roughness: 0.5, metalness: 0.55 });
      const boardMat = new THREE.MeshStandardMaterial({ color: 0x1e40af, roughness: 0.5 });
      this.materials.push(ironMat, boardMat);
      const archGeo = new THREE.TorusGeometry(6.2, 0.16, 8, 24, Math.PI);
      const pilGeo = new THREE.CylinderGeometry(0.18, 0.2, 4.4, 10);
      const signGeo = new THREE.BoxGeometry(2.6, 0.65, 0.14);
      this.geometries.push(archGeo, pilGeo, signGeo);
      for (const az of [-3.2, -7.8]) {
        const arch = new THREE.Mesh(archGeo, ironMat);
        arch.position.set(0, 2.0, az);
        group.add(arch);
      }
      for (const px of [-5.2, 5.2]) {
        const pil = new THREE.Mesh(pilGeo, ironMat);
        pil.position.set(px, 2.2, -4.2);
        addInkContourEdges(pil, this.geometries, this.materials, 36, 0.45);
        group.add(pil);
      }
      const sgn = new THREE.Mesh(signGeo, boardMat);
      sgn.position.set(0, 3.4, -5.8);
      addInkContourEdges(sgn, this.geometries, this.materials, 34, 0.5);
      group.add(sgn);
      return;
    }

    // Hash-varied buildings (plus striped cafe awning + bistro tables when `isCafe`)
    const hVar = ((seed * 37) % 100) / 100;
    const bldgs: Array<[number, number, number, number, boolean]> = isDay
      ? isCafe
        ? [
            [-5.2, 5.0, -4.6, 4.2, true],
            [5.6, 5.4, -5.2, 3.8, false],
            [0.0, 5.6, -9.8, 7.6, true],
          ]
        : [
            [-5.8, 5.1 + hVar * 1.4, -3.8, 3.5, true],
            [5.8, 6.1 - hVar * 1.1, -3.5, 3.5, false],
            [-3.1, 5.8 + hVar * 0.9, -9.2, 4.2, false],
            [3.1, 6.4 - hVar * 0.8, -9.2, 4.2, true],
          ]
      : [
          [-5.6, 8.4, -3.5, 3.4, true],
          [5.8, 9.2, -3.2, 3.4, false],
          [-3.2, 10.5, -9.2, 4.0, false],
          [3.6, 9.8, -9.4, 4.0, true],
        ];
    for (const [bx, bh, bz, bw, useA] of bldgs) {
      const geo = new THREE.BoxGeometry(bw, bh, 3.2);
      this.geometries.push(geo);
      const m = new THREE.Mesh(geo, useA ? bldgMatA : bldgMatB);
      m.position.set(bx, bh * 0.5, bz);
      m.receiveShadow = true;
      addInkContourEdges(m, this.geometries, this.materials, 34, 0.48);
      group.add(m);
    }
    if (isCafe && isDay) {
      const awnMat = new THREE.MeshStandardMaterial({ color: new THREE.Color(accentHex), roughness: 0.72 });
      const tblMat = new THREE.MeshStandardMaterial({ color: 0x7c4a2d, roughness: 0.78 });
      this.materials.push(awnMat, tblMat);
      const awnGeo = new THREE.BoxGeometry(6.8, 0.16, 1.45);
      const tblGeo = new THREE.CylinderGeometry(0.42, 0.42, 0.08, 14);
      const legGeo = new THREE.CylinderGeometry(0.05, 0.06, 0.72, 8);
      this.geometries.push(awnGeo, tblGeo, legGeo);
      const awn = new THREE.Mesh(awnGeo, awnMat);
      awn.position.set(0, 3.05, -7.6);
      awn.rotation.x = 0.28;
      addInkContourEdges(awn, this.geometries, this.materials, 34, 0.45);
      group.add(awn);
      for (const tx of [-2.4, 2.4]) {
        const top = new THREE.Mesh(tblGeo, tblMat);
        top.position.set(tx, 0.74, -4.6);
        const leg = new THREE.Mesh(legGeo, tblMat);
        leg.position.set(tx, 0.36, -4.6);
        group.add(top, leg);
      }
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

  // --- THEME 9: HISTORICAL HALL (WARM BRIGHT PALACE / COURT INTERIOR — ZERO NIGHT VOID!) ---
  private buildHistoricalHallZone(group: THREE.Group, seed: number, spec?: WorldZoneSpecV2): void {
    const floorTex = this.texLib.createTimberTexturePair(4, 4, seed + 71);
    const wallHex = spec?.palette?.wall || '#F2E5C9';
    const trimHex = spec?.palette?.trim || '#6E3B26';
    const screenTex = createTraditionalScreenWallCanvas(wallHex, trimHex);
    this.textures.push(screenTex);

    const floorMat = new THREE.MeshStandardMaterial({
      map: floorTex.map,
      color: new THREE.Color(spec?.palette?.floor || '#B88454'),
      roughness: 0.52,
    });
    const screenWallMat = new THREE.MeshStandardMaterial({ map: screenTex, roughness: 0.78 });
    const sideWallMat = new THREE.MeshStandardMaterial({ color: new THREE.Color(wallHex), roughness: 0.82 });
    const ceilMat = new THREE.MeshStandardMaterial({ color: 0x5e3422, roughness: 0.85 });
    const colMat = new THREE.MeshStandardMaterial({ color: 0xa42824, roughness: 0.5 });
    const goldMat = new THREE.MeshStandardMaterial({ color: 0xe6b84c, roughness: 0.34, metalness: 0.62 });
    this.materials.push(floorMat, screenWallMat, sideWallMat, ceilMat, colMat, goldMat);

    const floorGeo = new THREE.PlaneGeometry(12, 14);
    floorGeo.rotateX(-Math.PI / 2);
    const backWallGeo = new THREE.BoxGeometry(11.6, 5.2, 0.28);
    const sideWallGeo = new THREE.BoxGeometry(0.28, 5.2, 14.0);
    const ceilGeo = new THREE.PlaneGeometry(11.6, 14.0);
    ceilGeo.rotateX(Math.PI / 2);
    const colGeo = new THREE.CylinderGeometry(0.24, 0.28, 4.8, 12);
    const beamGeo = new THREE.BoxGeometry(10.6, 0.42, 0.48);
    this.geometries.push(floorGeo, backWallGeo, sideWallGeo, ceilGeo, colGeo, beamGeo);

    const fl = new THREE.Mesh(floorGeo, floorMat);
    fl.receiveShadow = true;
    const bw = new THREE.Mesh(backWallGeo, screenWallMat);
    bw.position.set(0, 2.6, -5.2);
    bw.receiveShadow = true;
    const lw = new THREE.Mesh(sideWallGeo, sideWallMat);
    lw.position.set(-5.6, 2.6, -0.5);
    const rw = new THREE.Mesh(sideWallGeo, sideWallMat);
    rw.position.set(5.6, 2.6, -0.5);
    const cl = new THREE.Mesh(ceilGeo, ceilMat);
    cl.position.set(0, 5.15, -0.5);
    group.add(fl, bw, lw, rw, cl);

    for (const cx of [-3.6, -1.7, 1.7, 3.6]) {
      const c = new THREE.Mesh(colGeo, colMat);
      c.position.set(cx, 2.4, -3.9);
      addInkContourEdges(c, this.geometries, this.materials, 36, 0.45);
      group.add(c);
    }
    const bm = new THREE.Mesh(beamGeo, goldMat);
    bm.position.set(0, 4.65, -3.9);
    addInkContourEdges(bm, this.geometries, this.materials, 34, 0.5);
    group.add(bm);

    // Warm golden palace ceiling fill light
    const hallLight = new THREE.PointLight(0xffe1a8, 2.6, 16, 1.35);
    hallLight.position.set(0, 4.2, -1.0);
    group.add(hallLight);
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

  // --- HARD ENCLOSED-ROOM ENVELOPE (WARM BRIGHT WALLS, ZERO NIGHT SKY / ZERO BLACK VOID INDOORS!) ---
  private ensureEnclosedRoomEnvelope(group: THREE.Group, spec: WorldZoneSpecV2, seed: number): void {
    const isHorror = spec.lightingMood === 'oil_lamp_flicker' || spec.skyStyle === 'horror_indigo';
    const wallHex = spec.palette?.wall || spec.universalStage?.wallColor || (isHorror ? '#382C26' : '#EFE3CE');
    const trimHex = spec.palette?.trim || '#6E4C36';
    const accHex = spec.palette?.accent || spec.accentHex || '#FFD48C';
    const wallTex = this.texLib.createCustomMaterialTexturePair('plaster', wallHex, seed + 501);
    const wallMat = new THREE.MeshStandardMaterial({ map: wallTex.map, color: new THREE.Color(wallHex), roughness: 0.86 });
    const ceilMat = new THREE.MeshStandardMaterial({ color: new THREE.Color(wallHex).multiplyScalar(0.84), roughness: 0.9 });
    const trimMat = new THREE.MeshStandardMaterial({ color: new THREE.Color(trimHex), roughness: 0.75 });
    const lampMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(accHex) });
    this.materials.push(wallMat, ceilMat, trimMat, lampMat);

    const sideGeo = new THREE.BoxGeometry(0.28, 5.4, 15.6);
    const backGeo = new THREE.BoxGeometry(11.4, 5.4, 0.28);
    const ceilGeo = new THREE.PlaneGeometry(11.4, 15.6);
    ceilGeo.rotateX(Math.PI / 2);
    const lampGeo = new THREE.CylinderGeometry(0.32, 0.44, 0.14, 14);
    const baseGeo = new THREE.BoxGeometry(11.0, 0.22, 0.12);
    this.geometries.push(sideGeo, backGeo, ceilGeo, lampGeo, baseGeo);

    for (const sx of [-5.55, 5.55]) {
      const sw = new THREE.Mesh(sideGeo, wallMat);
      sw.position.set(sx, 2.7, -1.8);
      group.add(sw);
    }
    const bw = new THREE.Mesh(backGeo, wallMat);
    bw.position.set(0, 2.7, -9.4);
    const ceil = new THREE.Mesh(ceilGeo, ceilMat);
    ceil.position.set(0, 5.35, -1.8);
    const lamp = new THREE.Mesh(lampGeo, lampMat);
    lamp.position.set(0, 5.2, -1.5);
    const baseboard = new THREE.Mesh(baseGeo, trimMat);
    baseboard.position.set(0, 0.11, -9.2);
    group.add(bw, ceil, lamp, baseboard);
  }

  // --- UNIVERSAL PARAMETRIC STAGE + LAYERED 2.5D SVG DIORAMA (ANY NOVEL TOPIC, ZERO AI IMAGES!) ---
  private buildUniversalDioramaZone(
    group: THREE.Group,
    spec: WorldZoneSpecV2,
    seed: number,
    shellType: ShellTypeV3
  ): void {
    const pal = spec.palette || {};
    const stage = spec.universalStage || {
      shell:
        shellType === 'outdoor_urban'
          ? ('street_exterior' as const)
          : shellType === 'outdoor_nature'
            ? ('open_nature' as const)
            : shellType === 'open_water'
              ? ('water_vessel' as const)
              : shellType === 'vehicle_interior'
                ? ('vehicle_cabin' as const)
                : ('indoor_room' as const),
      floorColor: pal.floor || '#333C4A',
      wallColor: pal.wall || '#222B3B',
      accentColor: pal.accent || spec.accentHex || '#FFB84D',
      weather: 'none' as const,
    };

    const isHorror = spec.lightingMood === 'oil_lamp_flicker' || spec.skyStyle === 'horror_indigo';
    const floorHex =
      pal.floor ||
      stage.floorColor ||
      (shellType === 'outdoor_nature' ? '#8EC468' : isHorror ? '#3A2E28' : '#C49A6C');
    const wallHex =
      pal.wall ||
      stage.wallColor ||
      (isHorror ? '#342A26' : '#F3E7D2');
    const trimHex = pal.trim || '#6B4832';
    const accentHex = pal.accent || stage.accentColor || spec.accentHex || '#FFB84D';

    if (shellType === 'outdoor_nature' && !isHorror) {
      this.buildOpenCountrysideNatureZone(group, spec, seed);
      return;
    }

    const floorTex =
      shellType === 'outdoor_nature'
        ? this.texLib.createGroundTexturePair(4, 4, seed + 201)
        : shellType === 'open_water'
          ? this.texLib.createWaterTexturePair(5, 6, seed + 202)
          : shellType === 'outdoor_urban'
            ? this.texLib.createCobblestoneTexturePair(4, 4, seed + 203)
            : this.texLib.createMarbleTexturePair(4, 4, seed + 204);
    const wallTex = this.texLib.createCustomMaterialTexturePair('plaster', wallHex, seed + 209);

    const floorMat = new THREE.MeshStandardMaterial({
      map: floorTex.map,
      color: new THREE.Color(floorHex),
      roughness: shellType === 'enclosed_room' ? 0.62 : 0.85,
    });
    const wallMat = new THREE.MeshStandardMaterial({
      map: wallTex.map,
      color: new THREE.Color(wallHex),
      roughness: 0.82,
    });
    const ceilMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(wallHex).multiplyScalar(0.86),
      roughness: 0.88,
    });
    const trimMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(trimHex),
      roughness: 0.72,
    });
    const accentMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(accentHex),
      emissive: new THREE.Color(accentHex),
      emissiveIntensity: 0.18,
      roughness: 0.45,
    });
    const frameArtMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(accentHex).lerp(new THREE.Color('#283244'), 0.55),
      roughness: 0.7,
    });
    this.materials.push(floorMat, wallMat, ceilMat, trimMat, accentMat, frameArtMat);

    const floorGeo = new THREE.PlaneGeometry(18, 22);
    floorGeo.rotateX(-Math.PI / 2);
    this.geometries.push(floorGeo);
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.receiveShadow = true;
    group.add(floor);

    if (shellType === 'enclosed_room' || shellType === 'vehicle_interior' || spec.skyStyle === 'interior_enclosed') {
      // Complete sealed 3D room shell (back, left, right, ceiling, baseboard trim, ceiling lamp & framed wall art!)
      // Guarantees ZERO starry night skies or black voids EVER leak through indoor walls!
      const sideWallGeo = new THREE.BoxGeometry(0.28, 5.4, 16.4);
      const backWallGeo = new THREE.BoxGeometry(11.6, 5.4, 0.3);
      const ceilGeo = new THREE.PlaneGeometry(11.6, 16.4);
      ceilGeo.rotateX(Math.PI / 2);
      const trimGeo = new THREE.BoxGeometry(11.2, 0.22, 0.1);
      const crownGeo = new THREE.BoxGeometry(11.2, 0.14, 0.14);
      const lampShadeGeo = new THREE.CylinderGeometry(0.28, 0.42, 0.18, 14);
      const lampBulbGeo = new THREE.SphereGeometry(0.11, 10, 8);
      const artFrameGeo = new THREE.BoxGeometry(1.5, 1.1, 0.08);
      const artInnerGeo = new THREE.PlaneGeometry(1.32, 0.92);
      this.geometries.push(
        sideWallGeo,
        backWallGeo,
        ceilGeo,
        trimGeo,
        crownGeo,
        lampShadeGeo,
        lampBulbGeo,
        artFrameGeo,
        artInnerGeo
      );

      for (const sx of [-5.6, 5.6]) {
        const sw = new THREE.Mesh(sideWallGeo, wallMat);
        sw.position.set(sx, 2.7, -2.2);
        sw.receiveShadow = true;
        group.add(sw);
      }
      const bw = new THREE.Mesh(backWallGeo, wallMat);
      bw.position.set(0, 2.7, -10.2);
      bw.receiveShadow = true;
      const ceil = new THREE.Mesh(ceilGeo, ceilMat);
      ceil.position.set(0, 5.35, -2.2);
      const baseboard = new THREE.Mesh(trimGeo, trimMat);
      baseboard.position.set(0, 0.11, -10.0);
      const crown = new THREE.Mesh(crownGeo, trimMat);
      crown.position.set(0, 5.18, -10.0);
      group.add(bw, ceil, baseboard, crown);

      // Practical overhead ceiling pendant fixture
      const shadeM = new THREE.Mesh(lampShadeGeo, trimMat);
      shadeM.position.set(0, 5.05, -2.0);
      const bulbM = new THREE.Mesh(lampBulbGeo, accentMat);
      bulbM.position.set(0, 4.92, -2.0);
      group.add(shadeM, bulbM);

      // Subtle framed wall window / artwork accents on back wall when no custom dioramaLayers already occupy the wall
      if (!spec.dioramaLayers || spec.dioramaLayers.length === 0) {
        for (const ax of [-2.8, 2.8]) {
          const fr = new THREE.Mesh(artFrameGeo, trimMat);
          fr.position.set(ax, 2.65, -9.98);
          addInkContourEdges(fr, this.geometries, this.materials, 34, 0.5);
          const inner = new THREE.Mesh(artInnerGeo, frameArtMat);
          inner.position.set(ax, 2.65, -9.92);
          group.add(fr, inner);
        }
      }

      // Soft warm indoor practical fill light (calibrated to avoid bloom burnout on light skin/shirts!)
      const roomLight = new THREE.PointLight(new THREE.Color(accentHex), 2.4, 15, 1.4);
      roomLight.position.set(0, 4.2, -1.2);
      group.add(roomLight);
    } else if (shellType === 'outdoor_urban') {
      // Bright daytime shopfronts when daylight/sunset; nocturnal skyline only for night scenes!
      const isDayUrban =
        spec.lightingMood === 'golden_daylight' ||
        spec.skyStyle === 'day_gradient' ||
        spec.skyStyle === 'sunset_warm' ||
        spec.lightingMood === 'warm_interior';
      const cityTex = isDayUrban
        ? createDaytimeShopfrontFacadeCanvas(wallHex, accentHex, seed + 215)
        : this.texLib.createArchitecturalFacadeTexture('city', seed + 215);
      if (isDayUrban) this.textures.push(cityTex);
      const bldgMat = new THREE.MeshStandardMaterial({ map: cityTex, roughness: 0.74 });
      this.materials.push(bldgMat);
      for (const [bx, bh, bz, bw] of isDayUrban
        ? [
            [-5.6, 5.4, -4.8, 3.6],
            [5.6, 5.6, -4.8, 3.6],
            [0.0, 5.8, -9.8, 8.8],
          ]
        : [
            [-5.8, 8.2, -5.5, 3.6],
            [5.8, 8.8, -5.5, 3.6],
            [0.0, 7.6, -10.2, 8.4],
          ]) {
        const bg = new THREE.BoxGeometry(bw, bh, 3.2);
        this.geometries.push(bg);
        const bm = new THREE.Mesh(bg, bldgMat);
        bm.position.set(bx, bh * 0.5, bz);
        addInkContourEdges(bm, this.geometries, this.materials, 36, 0.45);
        group.add(bm);
      }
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

  // --- INTERACTIVE 3D PROPS WITH REAL PIVOTS, ATTACH SLOTS & INFINITE V3 SVG PROPS ---
  private buildInteractiveProp(
    zoneId: string,
    spec: ZoneInteractiveProp,
    seed: number,
    zoneSpec?: WorldZoneSpecV2,
    shellType?: ShellTypeV3
  ): InteractivePropHandle {
    const root = new THREE.Group();
    root.name = `Prop_${spec.id}_${spec.kind}`;
    const depthBiasZ = spec.layerDepth === 'back' ? -0.65 : spec.layerDepth === 'front' ? 0.55 : 0;
    root.position.set(spec.localPos[0], spec.localPos[1], spec.localPos[2] + depthBiasZ);
    root.rotation.y = spec.rotationY || 0;
    const baseScale = spec.scale || 1.0;
    root.scale.setScalar(baseScale);
    const defaultVisible = spec.visible !== false;
    root.visible = defaultVisible;

    const handle: InteractivePropHandle = {
      id: spec.id,
      kind: spec.kind,
      label: spec.label,
      zoneId,
      root,
      basePos: root.position.clone(),
      baseRotY: root.rotation.y,
      baseScale,
      defaultVisible,
      layerDepth: spec.layerDepth || 'mid',
      propWidth: spec.width ?? 1.35,
      propHeight: spec.height ?? 1.35,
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

      // Engine V3 Urban Integration: in `outdoor_urban` / `city_street`, ALWAYS anchor doors into
      // a complete shopfront/building facade + awning + sign so NO door ever floats naked on asphalt!
      if (shellType === 'outdoor_urban' || zoneSpec?.theme === 'city_street') {
        const facadeWallMat = new THREE.MeshStandardMaterial({
          color: new THREE.Color(zoneSpec?.palette?.wall || '#5A4A42'),
          roughness: 0.8,
        });
        const awningMat = new THREE.MeshStandardMaterial({
          color: new THREE.Color(zoneSpec?.palette?.accent || '#C84B31'),
          roughness: 0.72,
        });
        this.materials.push(facadeWallMat, awningMat);
        const sideFacadeGeo = new THREE.BoxGeometry(1.55, 3.9, 0.42);
        const topFacadeGeo = new THREE.BoxGeometry(4.9, 1.25, 0.42);
        const awningGeo = new THREE.BoxGeometry(3.2, 0.22, 0.95);
        this.geometries.push(sideFacadeGeo, topFacadeGeo, awningGeo);
        for (const sx of [-1.68, 1.68]) {
          const sf = new THREE.Mesh(sideFacadeGeo, facadeWallMat);
          sf.position.set(sx, 1.95, -0.14);
          addInkContourEdges(sf, this.geometries, this.materials, 34, 0.55);
          root.add(sf);
        }
        const tf = new THREE.Mesh(topFacadeGeo, facadeWallMat);
        tf.position.set(0, 3.35, -0.14);
        addInkContourEdges(tf, this.geometries, this.materials, 34, 0.55);
        const awn = new THREE.Mesh(awningGeo, awningMat);
        awn.position.set(0, 2.95, 0.42);
        awn.rotation.x = 0.24;
        addInkContourEdges(awn, this.geometries, this.materials, 32, 0.6);
        root.add(tf, awn);
      }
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
      // V4 SVG Priority: when `framed_altar_portrait` provides `svgMarkup` / `customSvg` / `svgStates`,
      // ALWAYS render that exact custom SVG artwork instead of overwriting it with the default spooky face!
      const portraitSvg =
        (spec.svgStates && Object.values(spec.svgStates)[0]) || spec.svgMarkup || spec.customSvg || null;
      const frameGeo = new THREE.BoxGeometry(0.96, 1.18, 0.1);
      const artGeo = new THREE.PlaneGeometry(0.82, 1.02);
      const artMat = new THREE.MeshStandardMaterial({
        roughness: 0.62,
        transparent: Boolean(portraitSvg),
        alphaTest: portraitSvg ? 0.1 : 0,
      });
      if (portraitSvg) {
        handle.customSvgMat = artMat;
        handle.customSvgRaw = portraitSvg;
        this.pendingSvgMounts.push({ svg: portraitSvg, mat: artMat, size: 512 });
      } else {
        const pTex = createAltarPortraitTexture();
        this.textures.push(pTex);
        artMat.map = pTex;
      }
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
      // `sitting_chair` slot sits strictly IN FRONT of chair backrest (`z = +0.16` vs back at `z = -0.28`)
      // so the backrest ALWAYS renders behind a seated character's back (ZERO Z-order slicing!)
      const sitSlot = new THREE.Object3D();
      sitSlot.position.set(0, 0.02, 0.16);
      root.add(sitSlot);
      handle.slots['sitting_chair'] = sitSlot;
      handle.slots['default'] = sitSlot;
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
    } else {
      // ENGINE V3 INFINITE UNIVERSAL SVG PROP (accepts ANY free-form `kind`, `svgMarkup`, `svgStates`,
      // legacy `customSvg`, and auto-generates crisp vector fallback if SVG is omitted — ZERO invisible props!)
      const zAccent = zoneSpec?.palette?.accent || zoneSpec?.accentHex || '#FFB84D';
      const zWall = zoneSpec?.palette?.wall || '#243044';
      const statesMap = spec.svgStates && Object.keys(spec.svgStates).length > 0 ? spec.svgStates : undefined;
      const initStateKey =
        (spec.currentState && statesMap?.[spec.currentState] ? spec.currentState : undefined) ||
        (statesMap ? Object.keys(statesMap)[0] : undefined);
      const primarySvg =
        (initStateKey && statesMap?.[initStateKey]) ||
        spec.svgMarkup ||
        spec.customSvg ||
        buildFallbackPropSvgV3(spec.kind, spec.label, zAccent, zWall);

      // V4.1 / V5 Role-Based Prop Scale, Bottom-Anchor, Waist-Clearance & Safe Horizontal Edge Clamp!
      const safeDims = computeSafePropDimensionsV41(
        spec.kind,
        spec.label,
        spec.localPos[1],
        spec.width,
        spec.height,
        spec.layerDepth,
        spec.localPos[0]
      );
      const pw = safeDims.width;
      const ph = safeDims.height;
      handle.propWidth = pw;
      handle.propHeight = ph;
      const geo = new THREE.PlaneGeometry(pw, ph);
      const mat = new THREE.MeshStandardMaterial({
        transparent: true,
        alphaTest: 0.14,
        roughness: 0.65,
        side: THREE.DoubleSide,
      });
      this.geometries.push(geo);
      this.materials.push(mat);
      const mesh = new THREE.Mesh(geo, mat);

      // Keep foreground/midground props (animals, vehicles, documents) strictly inside safe 8%..92% bounds!
      if (spec.layerDepth !== 'back') {
        root.position.x = safeDims.clampedLocalX;
        handle.basePos.x = safeDims.clampedLocalX;
      }

      if (safeDims.isSignBanner && root.position.y < 2.45) {
        root.position.y = 2.65;
        handle.basePos.y = 2.65;
      } else if (safeDims.bottomAnchored) {
        mesh.position.y = ph * 0.5;
        if (root.position.y < 0) {
          root.position.y = 0;
          handle.basePos.y = 0;
        }
        // V5 Soft Oval Contact Shadow (`rgba(0,0,0,0.22)`) directly underneath grounded floor props!
        if (root.position.y <= 0.12 && spec.layerDepth !== 'back') {
          const shGeo = new THREE.CircleGeometry(Math.min(1.1, pw * 0.42), 16);
          shGeo.rotateX(-Math.PI / 2);
          shGeo.scale(1.0, 1.0, 0.36);
          const shMat = new THREE.MeshBasicMaterial({
            color: 0x000000,
            transparent: true,
            opacity: 0.22,
            depthWrite: false,
          });
          this.geometries.push(shGeo);
          this.materials.push(shMat);
          const sh = new THREE.Mesh(shGeo, shMat);
          sh.position.set(0, 0.012, 0);
          root.add(sh);
        }
      }
      root.add(mesh);

      handle.customSvgMat = mat;
      handle.customSvgRaw = primarySvg;
      handle.svgStates = statesMap;
      handle.defaultStateKey = initStateKey;
      handle.activeStateKey = initStateKey;
      handle.stateTextures = new Map();
      handle.billboard = spec.billboard !== false;

      // Also expose a generic `sitting_chair` slot on chair-like custom props so characters sit in front!
      const sitSlot = new THREE.Object3D();
      sitSlot.position.set(0, 0.02, 0.22);
      root.add(sitSlot);
      handle.slots['sitting_chair'] = sitSlot;
      handle.slots['default'] = sitSlot;

      this.pendingSvgMounts.push({ svg: primarySvg, mat, size: 512 });
      if (statesMap) {
        for (const [sk, sSvg] of Object.entries(statesMap)) {
          this.pendingStateMounts.push({ handle, stateKey: sk, svg: sSvg, size: 512 });
        }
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
      size: 0.085,
      transparent: true,
      opacity: 0.22, // V4: subtle dust glow (<= 0.28), NEVER harsh star-like white dots indoors!
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.geometries.push(dGeo);
    this.materials.push(dMat);
    this.dustPoints = new THREE.Points(dGeo, dMat);
    this.dustPoints.visible = false; // Hidden unless beat.vfx explicitly requests `light_dust_motes`!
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

  private buildCustomParticlePool(): void {
    this.customParticleSprites = [];
    for (let i = 0; i < 64; i++) {
      const mat = new THREE.SpriteMaterial({ transparent: true, opacity: 0.9, depthWrite: false });
      this.materials.push(mat);
      const sp = new THREE.Sprite(mat);
      sp.visible = false;
      this.customParticlesGroup.add(sp);
      this.customParticleSprites.push(sp);
    }
  }

  private getOrCreateParticleTexture(
    kind: CustomParticleV3['kind'],
    colorHex: string,
    svgMarkup?: string | null
  ): THREE.CanvasTexture {
    if (kind === 'custom_svg' && svgMarkup) {
      const svgKey = `custom_svg|${svgMarkup.slice(0, 64)}|${svgMarkup.length}`;
      const hitSvg = this.particleTexCache.get(svgKey);
      if (hitSvg) return hitSvg;
    }
    const key = `${kind}|${colorHex}`;
    const hit = this.particleTexCache.get(key);
    if (hit) return hit;

    const c = document.createElement('canvas');
    c.width = 96;
    c.height = 96;
    const ctx = c.getContext('2d')!;
    ctx.clearRect(0, 0, 96, 96);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    const col = /^#[0-9a-fA-F]{6}$/.test(colorHex) ? colorHex : '#1E1A1D';

    if (kind === 'strand') {
      // Curved hair / fiber tuft with crisp ink outline
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 14;
      ctx.beginPath();
      ctx.moveTo(20, 74);
      ctx.quadraticCurveTo(46, 20, 78, 36);
      ctx.stroke();
      ctx.strokeStyle = col;
      ctx.lineWidth = 9;
      ctx.stroke();
    } else if (kind === 'shard') {
      ctx.fillStyle = col;
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(48, 12);
      ctx.lineTo(82, 58);
      ctx.lineTo(42, 84);
      ctx.lineTo(18, 44);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (kind === 'droplet') {
      // V6 Crisp Petite Water Droplet (cool translucent cyan + crisp white specular glint — NEVER giant yellow leaves!)
      const dropCol = /^#[0-9a-fA-F]{6}$/.test(col) && col.toUpperCase() !== '#FFD166' && col.toUpperCase() !== '#FACC15'
        ? col
        : '#67E8F9';
      ctx.fillStyle = dropCol;
      ctx.strokeStyle = '#164E63';
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(48, 22);
      ctx.quadraticCurveTo(66, 52, 48, 72);
      ctx.quadraticCurveTo(30, 52, 48, 22);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Crisp white specular highlight glint on upper-left curve
      ctx.fillStyle = 'rgba(255, 255, 255, 0.92)';
      ctx.beginPath();
      ctx.ellipse(42, 48, 4.5, 8.5, -0.22, 0, Math.PI * 2);
      ctx.fill();
    } else if (kind === 'paper_note') {
      ctx.fillStyle = col;
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.roundRect(14, 24, 68, 46, 8);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = 'rgba(255,255,255,0.45)';
      ctx.beginPath();
      ctx.arc(48, 47, 11, 0, Math.PI * 2);
      ctx.fill();
    } else if (kind === 'leaf') {
      ctx.fillStyle = col;
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(16, 74);
      ctx.quadraticCurveTo(28, 18, 80, 20);
      ctx.quadraticCurveTo(72, 72, 16, 74);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (kind === 'heart') {
      ctx.fillStyle = col;
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(48, 80);
      ctx.bezierCurveTo(14, 56, 12, 24, 34, 20);
      ctx.bezierCurveTo(44, 18, 48, 28, 48, 32);
      ctx.bezierCurveTo(48, 28, 52, 18, 62, 20);
      ctx.bezierCurveTo(84, 24, 82, 56, 48, 80);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (kind === 'star') {
      ctx.fillStyle = col;
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 6;
      ctx.beginPath();
      for (let k = 0; k < 10; k++) {
        const r = k % 2 === 0 ? 36 : 16;
        const a = (k * Math.PI) / 5 - Math.PI / 2;
        const px = 48 + Math.cos(a) * r;
        const py = 48 + Math.sin(a) * r;
        if (k === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (kind === 'smoke_puff') {
      // V5 Crisp Cartoon Scalloped Dust Puff (creamy warm tan/off-white cloud with thin dark ink outline — ZERO muddy grey smudges!)
      ctx.fillStyle = '#F2E7D3';
      ctx.strokeStyle = '#3B3028';
      ctx.lineWidth = 4.5;
      ctx.beginPath();
      ctx.arc(36, 56, 18, Math.PI * 0.5, Math.PI * 1.55);
      ctx.arc(52, 42, 20, Math.PI * 1.05, Math.PI * 1.95);
      ctx.arc(68, 56, 16, Math.PI * 1.45, Math.PI * 0.55);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = 'rgba(255, 253, 248, 0.65)';
      ctx.beginPath();
      ctx.arc(48, 42, 10, 0, Math.PI * 2);
      ctx.fill();
    } else {
      // `spark` (crisp diamond glint)
      ctx.fillStyle = col;
      ctx.strokeStyle = '#1A1614';
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(48, 10);
      ctx.lineTo(62, 48);
      ctx.lineTo(48, 86);
      ctx.lineTo(34, 48);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.needsUpdate = true;
    this.textures.push(tex);
    this.particleTexCache.set(key, tex);
    return tex;
  }

  private activeDocumentShowcaseProps: ActiveDocumentShowcaseProp[] = [];

  public getActiveDocumentShowcaseProps(): ActiveDocumentShowcaseProp[] {
    return this.activeDocumentShowcaseProps;
  }

  private setPropSvgState(p: InteractivePropHandle, stateKey: string): void {
    if (!p.customSvgMat || !stateKey) return;
    const tex = p.stateTextures?.get(stateKey) || p.baseSvgTexture;
    if (tex) {
      p.customSvgMat.map = tex;
      p.customSvgMat.needsUpdate = true;
      p.activeStateKey = stateKey;
    }
  }

  /**
   * Evaluates ALL deterministic prop animations (including V3 sticky `swap_state` and 8 universal
   * physical motions), enclosed-room sky locking, custom SVG billboards, and `customParticles[]`.
   */
  public updateForFrame(
    beat: VisualBeatV2,
    beatProgress: number,
    globalSec: number,
    opts?: {
      storyboard?: StoryboardV2;
      beatLocalSec?: number;
      cameraWorldPos?: THREE.Vector3;
      resolveTargetWorldPos?: (targetId: string | null | undefined) => THREE.Vector3 | null;
    }
  ): void {
    const activeZone = this.zones.get(beat.zoneId);
    const zoneOffset = activeZone ? activeZone.worldOffset : new THREE.Vector3();

    // V4.1 HARD 100% ACTIVE ZONE ISOLATION (ZERO rear-zone bleed-through through building gaps!):
    // Strictly hide EVERY zone except `beat.zoneId`, allowing immediate `prevZone` ONLY during
    // `beatLocalSec < transitionDurationSec` for contiguous `dolly_through` / `smooth_fly_pan`.
    // For separated zones (`dist > 12m`), NEVER show both zones simultaneously (whip-cut swaps cleanly at midpoint!).
    const beatLocalSec = opts?.beatLocalSec ?? beatProgress * Math.max(0.1, beat.durationSec || 2.0);
    let visibleZoneIds = opts?.storyboard
      ? resolveVisibleZoneIdsForBeat(opts.storyboard.beats, beat.beatIndex, beatLocalSec)
      : new Set<string>([beat.zoneId]);
    if (visibleZoneIds.size > 1 && opts?.storyboard && beat.beatIndex > 0) {
      const prevBeat = opts.storyboard.beats[beat.beatIndex - 1];
      const prevZ = this.zones.get(prevBeat.zoneId);
      const curZ = this.zones.get(beat.zoneId);
      const separatedDist = prevZ && curZ ? prevZ.worldOffset.distanceTo(curZ.worldOffset) : 0;
      const whipDur = Math.min(0.18, (beat.durationSec || 2.0) * 0.22);
      if (separatedDist > 12.0 || (beat.camera.moveType !== 'dolly_through' && beat.camera.moveType !== 'smooth_fly_pan')) {
        visibleZoneIds = new Set<string>([beatLocalSec < whipDur * 0.5 ? prevBeat.zoneId : beat.zoneId]);
      }
    }
    for (const [zId, zHandle] of this.zones.entries()) {
      zHandle.group.visible = visibleZoneIds.has(zId);
    }

    // Dynamically match sky gradient, fog & directional light brightness to the ACTIVE zone!
    if (this.skyMat && activeZone) {
      const zSpec = activeZone.spec;
      if (activeZone.hasCustomScenery) {
        // V4.6 Tier 1/2 Scenery Mode: transparent WebGL backdrop so Multi-Layer Parallax SVG/Image shines behind!
        if (this.skyDomeMesh) this.skyDomeMesh.visible = false;
        this.scene.background = null;
        if (this.scene.fog instanceof THREE.FogExp2) {
          this.scene.fog.density = 0.0;
        }
      } else {
        const isEnclosed =
          activeZone.shellType === 'enclosed_room' || zSpec.skyStyle === 'interior_enclosed';
        const isDay =
          zSpec.lightingMood === 'golden_daylight' ||
          zSpec.skyStyle === 'day_gradient' ||
          (activeZone.shellType === 'outdoor_nature' && zSpec.lightingMood !== 'oil_lamp_flicker' && zSpec.skyStyle !== 'horror_indigo' && zSpec.skyStyle !== 'night_stars');
        const isSunset = zSpec.skyStyle === 'sunset_warm';
        const isHorror = zSpec.lightingMood === 'oil_lamp_flicker' || zSpec.skyStyle === 'horror_indigo';

        const skyTop = isDay ? '#3588E0' : isSunset ? '#4C5B9E' : isHorror ? '#0D1730' : '#182A4D';
        const skyMid = isDay ? '#88C8F6' : isSunset ? '#E69B72' : isHorror ? '#1D2F54' : '#2C436B';
        const skyHor = isDay ? '#FFF0C8' : isSunset ? '#FFE0A6' : isHorror ? '#2F466C' : '#6A84A8';

        (this.skyMat.uniforms.uTopColor.value as THREE.Color).set(skyTop);
        (this.skyMat.uniforms.uMidColor.value as THREE.Color).set(skyMid);
        (this.skyMat.uniforms.uHorColor.value as THREE.Color).set(skyHor);
        this.skyMat.uniforms.uShowStars.value =
          isEnclosed || isDay || isSunset || zSpec.skyStyle === 'storm_overcast' ? 0.0 : 1.0;
        this.skyMat.uniforms.uShowSun.value = !isEnclosed && (isDay || isSunset) ? 1.0 : 0.0;

        if (this.skyDomeMesh) {
          this.skyDomeMesh.visible = !isEnclosed;
        }
        if (isEnclosed) {
          const wallCol =
            zSpec.palette?.wall || zSpec.universalStage?.wallColor || (isHorror ? '#2B221E' : '#EFE3CE');
          this.scene.background = new THREE.Color(wallCol);
          if (this.scene.fog instanceof THREE.FogExp2) {
            this.scene.fog.color.set(wallCol);
            this.scene.fog.density = isHorror ? 0.011 : 0.003;
          }
        } else {
          const fogHex = isDay ? '#B8D9F2' : isSunset ? '#E8C49E' : isHorror ? '#16223C' : '#233552';
          this.scene.background = new THREE.Color(fogHex);
          if (this.scene.fog instanceof THREE.FogExp2) {
            this.scene.fog.color.set(fogHex);
            this.scene.fog.density = isHorror ? 0.013 : isDay ? 0.0045 : 0.007;
          }
        }
      }

      if (this.hemiLight && this.dirLight) {
        const isDayLight =
          zSpec.lightingMood === 'golden_daylight' ||
          zSpec.skyStyle === 'day_gradient' ||
          (activeZone.shellType === 'outdoor_nature' && zSpec.lightingMood !== 'oil_lamp_flicker' && zSpec.skyStyle !== 'horror_indigo' && zSpec.skyStyle !== 'night_stars');
        const isHorrorLight = zSpec.lightingMood === 'oil_lamp_flicker' || zSpec.skyStyle === 'horror_indigo';
        const isEnclosedLight = activeZone.shellType === 'enclosed_room' || zSpec.skyStyle === 'interior_enclosed';
        if (isDayLight || (!isHorrorLight && isEnclosedLight)) {
          this.hemiLight.color.setHex(0xfff5e4);
          this.hemiLight.groundColor.setHex(0x6d6258);
          this.hemiLight.intensity = isDayLight ? 1.28 : 1.15;
          this.dirLight.color.setHex(0xfff0d4);
          this.dirLight.intensity = isDayLight ? 1.82 : 1.55;
        } else {
          this.hemiLight.color.setHex(0x7eaad8);
          this.hemiLight.groundColor.setHex(0x243050);
          this.hemiLight.intensity = 1.05;
          this.dirLight.color.setHex(0xffba6c);
          this.dirLight.intensity = 1.45;
        }
      }
    }

    // Update ambient zone motion (highway lane scroll, ocean wave heave)
    for (const z of this.zones.values()) {
      if (z.roadStripeMeshes.length > 0) {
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

    // Compute sticky `swap_state` + V5.1 sticky `visible` inheritance across beats `0 .. beat.beatIndex - 1`
    const stickyStates = new Map<string, string>();
    const stickyVisibility = new Map<string, boolean>();
    if (opts?.storyboard) {
      for (let bi = 0; bi < beat.beatIndex && bi < opts.storyboard.beats.length; bi++) {
        const prevB = opts.storyboard.beats[bi];
        for (const po of prevB.propOverrides || []) {
          if (po.visible !== undefined) {
            stickyVisibility.set(po.propId, po.visible);
          }
        }
        for (const pa of prevB.propAnimations || []) {
          if (pa.type === 'swap_state') {
            const stKey = pa.targetState || (pa.toValue != null ? String(pa.toValue) : '');
            if (stKey) stickyStates.set(pa.propId, stKey);
          } else if (pa.type === 'exit_offscreen' || pa.type === 'fade_out') {
            stickyVisibility.set(pa.propId, false);
          } else if (pa.type === 'pop_in' || pa.type === 'enter_from_side' || pa.type === 'pass_across') {
            stickyVisibility.set(pa.propId, true);
          }
        }
      }
    }

    // Reset animated props deterministically to baseline + sticky SVG state + sticky visibility
    const camPos = opts?.cameraWorldPos;
    for (const p of this.props.values()) {
      p.root.position.copy(p.basePos);
      p.root.rotation.set(0, p.baseRotY, 0);
      p.root.scale.setScalar(p.baseScale);
      p.root.visible = stickyVisibility.has(p.id) ? Boolean(stickyVisibility.get(p.id)) : p.defaultVisible;
      if (p.customSvgMat) {
        p.customSvgMat.opacity = 1.0;
        const desiredState = stickyStates.get(p.id) || p.defaultStateKey;
        if (desiredState && desiredState !== p.activeStateKey) {
          this.setPropSvgState(p, desiredState);
        }
      }
      if (p.billboard && camPos) {
        const worldPos = new THREE.Vector3();
        p.root.getWorldPosition(worldPos);
        p.root.rotation.y = Math.atan2(camPos.x - worldPos.x, camPos.z - worldPos.z);
      }
      if (p.doorPivot) p.doorPivot.rotation.y = 0;
      if (p.lampLight) {
        const flick = evaluateHorrorLightFlicker(globalSec);
        p.lampLight.intensity = 3.8 * flick.intensityFactor;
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

    // V5.1 Apply current beat `propOverrides[]` (`visible`, `localPos`, `scale`) BEFORE animations!
    for (const po of beat.propOverrides || []) {
      const p = this.props.get(po.propId);
      if (!p) continue;
      if (po.visible !== undefined) p.root.visible = po.visible;
      if (po.localPos && po.localPos.length === 3) {
        p.root.position.set(po.localPos[0], po.localPos[1], po.localPos[2]);
      }
      if (po.scale !== undefined) {
        p.root.scale.setScalar(po.scale);
      }
    }

    for (const anim of beat.propAnimations || []) {
      this.applyPropAnimation(anim, beatProgress, globalSec);
    }

    // V5.1 Document Presentation Layer Extraction:
    // Any active visible non-background SVG prop containing `<text>`, matching document keywords
    // (newspaper/decree/contract/invoice), or triggered by `pop_in` is promoted cleanly to the
    // Foreground Document Showcase Layer (hidden in-world to prevent double drawing or hat occlusion!).
    this.activeDocumentShowcaseProps = [];
    const popInAnimsById = new Map<string, PropAnimationV2>();
    for (const pa of beat.propAnimations || []) {
      if (pa.type === 'pop_in') popInAnimsById.set(pa.propId, pa);
    }
    for (const p of this.props.values()) {
      if (p.zoneId !== beat.zoneId || p.layerDepth === 'back' || !p.root.visible) continue;
      const activeSvg =
        (p.activeStateKey && p.svgStates?.[p.activeStateKey]) || p.customSvgRaw || null;
      if (!activeSvg) continue;
      const hasSvgText = /<text\b/i.test(activeSvg);
      const isDocKw = DOC_SHOWCASE_KEYWORD_RE.test(`${p.kind} ${p.label || ''}`);
      const popAnim = popInAnimsById.get(p.id);
      if (hasSvgText || isDocKw || popAnim) {
        let popScale = 1.0;
        let alpha = p.customSvgMat?.opacity ?? 1.0;
        if (popAnim) {
          if (beatProgress < popAnim.triggerNorm) {
            p.root.visible = false;
            continue;
          }
          const lu = Math.max(
            0,
            Math.min(1, (beatProgress - popAnim.triggerNorm) / Math.max(0.05, popAnim.durationNorm))
          );
          popScale = lu < 0.65 ? (lu / 0.65) * 1.08 : 1.08 - ((lu - 0.65) / 0.35) * 0.08;
          alpha = Math.min(1.0, lu * 4.0);
        }
        this.activeDocumentShowcaseProps.push({
          id: p.id,
          label: p.label || p.kind,
          svgMarkup: activeSvg,
          width: p.propWidth,
          height: p.propHeight,
          popScale: Math.max(0.1, popScale),
          alpha: Math.max(0, Math.min(1, alpha)),
        });
        // Hide 3D plane so the crisp foreground showcase card draws ONCE without hat/shoulder clipping!
        p.root.visible = false;
      }
    }

    // V4.1 Closeup Face Anti-Occlusion Guard:
    // During `closeup_face` / `extreme_eyes` targeting a character, hide any non-backdrop prop
    // standing directly between the camera and the character's head so faces are 100% unobstructed!
    if (
      camPos &&
      (beat.camera.framing === 'closeup_face' || beat.camera.framing === 'extreme_eyes') &&
      beat.staging &&
      beat.staging.length > 0
    ) {
      const heroId = beat.camera.focusTargetId || beat.speech?.lipSyncTargetId || beat.staging[0].characterId;
      const heroPos = opts?.resolveTargetWorldPos?.(heroId);
      if (heroPos) {
        for (const p of this.props.values()) {
          if (p.zoneId !== beat.zoneId || p.layerDepth === 'back' || !p.root.visible) continue;
          const pWorld = new THREE.Vector3();
          p.root.getWorldPosition(pWorld);
          const betweenZ = pWorld.z > heroPos.z - 0.12 && pWorld.z < camPos.z - 0.15;
          const nearX = Math.abs(pWorld.x - heroPos.x) < 1.25;
          const topY = pWorld.y + p.propHeight;
          if (betweenZ && nearX && topY > heroPos.y - 0.55) {
            p.root.visible = false;
          }
        }
      }
    }

    // Position & update pooled Atmospheric VFX + Engine V3 Custom Particles!
    this.vfxGroup.position.copy(zoneOffset);
    this.updateVfx(beat.vfx || [], globalSec);
    this.updateCustomParticles(
      beat.customParticles || [],
      beatProgress,
      globalSec,
      zoneOffset,
      opts?.resolveTargetWorldPos
    );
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
      p.lampLight.intensity = 4.4 * flick.intensityFactor * anim.intensity;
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
      const deg = 135 - (curKmh / 120) * 270;
      p.speedometer.needlePivot.rotation.z = THREE.MathUtils.degToRad(deg);
      const disp = String(Math.round(curKmh)).padStart(2, '0');
      if (disp !== p.speedometer.lastVal) {
        drawSpeedometerCanvas(p.speedometer.readoutCtx, p.speedometer.label, disp);
        p.speedometer.readoutTex.needsUpdate = true;
        p.speedometer.lastVal = disp;
      }
    } else if (anim.type === 'scale_pop' || anim.type === 'scale_pulse') {
      const amp = anim.type === 'scale_pulse' ? 0.24 : 0.18;
      const cycles = anim.type === 'scale_pulse' ? 2 : 1;
      const pop = 1 + Math.abs(Math.sin(eased * Math.PI * cycles)) * amp * anim.intensity;
      p.root.scale.setScalar(p.baseScale * pop);
    } else if (anim.type === 'swap_state') {
      const targetKey = anim.targetState || (anim.toValue != null ? String(anim.toValue) : '');
      if (beatProgress >= anim.triggerNorm && targetKey) {
        this.setPropSvgState(p, targetKey);
        // Subtle 0.15s pop accent right on state transition
        const dt = beatProgress - anim.triggerNorm;
        if (dt < 0.15) {
          const bump = 1 + Math.sin((dt / 0.15) * Math.PI) * 0.14 * anim.intensity;
          p.root.scale.setScalar(p.baseScale * bump);
        }
      }
    } else if (anim.type === 'swing_use') {
      // V5 Safe Prop Rotation Clamp: strictly ±12° (±0.209 rad) so animals/props NEVER flip 45°-90° sideways!
      const swing = clampPropAnimRotationRadV5('swing_use', Math.sin(localU * Math.PI * 4) * 0.18 * anim.intensity);
      p.root.rotation.z = swing;
      p.root.position.x = p.basePos.x + Math.sin(localU * Math.PI * 4) * 0.08 * anim.intensity;
      p.root.position.y = p.basePos.y + Math.abs(Math.cos(localU * Math.PI * 4)) * 0.05 * anim.intensity;
    } else if (anim.type === 'shake_vibrate') {
      if (beatProgress >= anim.triggerNorm && localU < 1.0) {
        const amp = 0.045 * anim.intensity * (1 - localU * 0.25);
        p.root.position.x = p.basePos.x + Math.sin(globalSec * 74) * amp;
        p.root.position.y = p.basePos.y + Math.cos(globalSec * 82) * amp * 0.6;
        p.root.rotation.z = clampPropAnimRotationRadV5(
          'shake_vibrate',
          Math.sin(globalSec * 66) * 0.085 * anim.intensity
        );
      }
    } else if (anim.type === 'pop_in') {
      if (beatProgress < anim.triggerNorm) {
        p.root.visible = false;
      } else {
        p.root.visible = true;
        const sc =
          localU < 0.65
            ? (localU / 0.65) * 1.14
            : 1.14 - ((localU - 0.65) / 0.35) * 0.14;
        p.root.scale.setScalar(p.baseScale * Math.max(0.01, sc));
      }
    } else if (anim.type === 'fade_out') {
      if (localU >= 0.99) {
        p.root.visible = false;
      } else {
        const rem = 1 - eased;
        if (p.customSvgMat) p.customSvgMat.opacity = rem;
        p.root.scale.setScalar(p.baseScale * (0.65 + 0.35 * rem));
      }
    } else if (anim.type === 'detach_fall') {
      if (beatProgress >= anim.triggerNorm) {
        const drop = 0.5 * 4.8 * localU * localU * anim.intensity;
        p.root.position.y = Math.max(0.08, p.basePos.y - drop);
        p.root.position.x = p.basePos.x + Math.sin(localU * 5.0) * 0.16 * anim.intensity;
        p.root.rotation.z += localU * 2.9 * anim.intensity;
      }
    } else if (anim.type === 'move_to' && anim.targetPos) {
      p.root.position.set(
        THREE.MathUtils.lerp(p.basePos.x, anim.targetPos[0], eased),
        THREE.MathUtils.lerp(p.basePos.y, anim.targetPos[1], eased),
        THREE.MathUtils.lerp(p.basePos.z, anim.targetPos[2], eased)
      );
    } else if (anim.type === 'exit_offscreen') {
      // V5.1 Real Offscreen Exit: accelerates cleanly past frame edge then hides!
      const dir =
        String(anim.toValue || '').toLowerCase() === 'left'
          ? -1
          : String(anim.toValue || '').toLowerCase() === 'right'
            ? 1
            : p.basePos.x < -0.15
              ? -1
              : 1;
      if (beatProgress >= anim.triggerNorm) {
        if (localU >= 0.96) {
          p.root.visible = false;
        } else {
          p.root.visible = true;
          const accel = localU * localU;
          const travel = (5.4 + Math.abs(p.basePos.x)) * Math.max(0.8, anim.intensity);
          p.root.position.x = p.basePos.x + dir * travel * accel;
          p.root.position.y = p.basePos.y + Math.abs(Math.sin(localU * Math.PI * 5.0)) * 0.14 * anim.intensity;
          p.root.rotation.z = -dir * 0.085 * accel;
        }
      }
    } else if (anim.type === 'enter_from_side') {
      // V5.1 Real Side Entry: rushes in from outside frame boundary into basePos with bounce!
      const fromLeft =
        String(anim.fromValue || '').toLowerCase() === 'left'
          ? true
          : String(anim.fromValue || '').toLowerCase() === 'right'
            ? false
            : p.basePos.x <= 0;
      const startX = fromLeft ? -5.6 : 5.6;
      if (beatProgress < anim.triggerNorm) {
        p.root.visible = false;
      } else {
        p.root.visible = true;
        const easeOut = 1 - Math.pow(1 - localU, 3);
        p.root.position.x = THREE.MathUtils.lerp(startX, p.basePos.x, easeOut);
        p.root.position.y =
          p.basePos.y + Math.abs(Math.sin(localU * Math.PI * 4.0)) * 0.12 * (1 - localU) * anim.intensity;
        p.root.rotation.z = (fromLeft ? -1 : 1) * 0.07 * (1 - easeOut);
      }
    } else if (anim.type === 'pass_across') {
      // V5.1 High-Speed Chase Traverse: runs all the way across frame edge-to-edge with lively stride bounce!
      const rightToLeft = String(anim.fromValue || '').toLowerCase() === 'right';
      const startX = rightToLeft ? 4.9 : -4.9;
      const endX = rightToLeft ? -4.9 : 4.9;
      if (beatProgress < anim.triggerNorm || localU >= 0.99) {
        p.root.visible = false;
      } else {
        p.root.visible = true;
        p.root.position.x = THREE.MathUtils.lerp(startX, endX, localU);
        p.root.position.y = p.basePos.y + Math.abs(Math.sin(localU * Math.PI * 7.0)) * 0.16 * anim.intensity;
        p.root.rotation.z = (rightToLeft ? 1 : -1) * 0.085;
      }
    }
  }

  private updateCustomParticles(
    specs: CustomParticleV3[],
    beatProgress: number,
    globalSec: number,
    zoneOffset: THREE.Vector3,
    resolveTargetWorldPos?: (targetId: string | null | undefined) => THREE.Vector3 | null
  ): void {
    for (const sp of this.customParticleSprites) {
      sp.visible = false;
    }
    if (!specs || specs.length === 0 || this.customParticleSprites.length === 0) return;

    let poolIdx = 0;
    for (let sIdx = 0; sIdx < specs.length; sIdx++) {
      const spec = specs[sIdx];
      const tex = this.getOrCreateParticleTexture(spec.kind, spec.color || '#1E1A1D', spec.svgMarkup);
      const rawOrigin =
        resolveTargetWorldPos?.(spec.originTargetId) ||
        (spec.originTargetId ? this.getPropWorldPosition(spec.originTargetId) : null) ||
        new THREE.Vector3(zoneOffset.x, zoneOffset.y + 1.5, zoneOffset.z + 0.6);
      const origin = rawOrigin.clone();
      // V4.5 Particle Origin Fix: emit smoke/dust from character feet (never blasting across their face!)
      const isCharOrigin = Boolean(
        spec.originTargetId && !this.props.has(spec.originTargetId) && resolveTargetWorldPos?.(spec.originTargetId)
      );
      if (isCharOrigin && (spec.kind === 'smoke_puff' || spec.kind === 'leaf' || spec.motion === 'float_up')) {
        origin.y = Math.max(zoneOffset.y + 0.14, origin.y - 1.32);
      }

      const count = Math.min(spec.count ?? 16, this.customParticleSprites.length - poolIdx);
      const inten = spec.intensity ?? 0.8;

      for (let i = 0; i < count; i++) {
        const sp = this.customParticleSprites[poolIdx++];
        if (!sp) break;
        const mat = sp.material as THREE.SpriteMaterial;
        if (mat.map !== tex) {
          mat.map = tex;
          mat.needsUpdate = true;
        }
        sp.visible = true;

        // Deterministic per-particle hash seeds (ZERO Math.random()!)
        const h1 = Math.sin((i + 1) * 12.9898 + sIdx * 78.233) * 43758.5453;
        const r1 = h1 - Math.floor(h1);
        const h2 = Math.sin((i + 1) * 39.346 + sIdx * 11.135) * 24634.6345;
        const r2 = h2 - Math.floor(h2);
        const h3 = Math.sin((i + 1) * 73.156 + sIdx * 52.911) * 19532.1234;
        const r3 = h3 - Math.floor(h3);

        // Staggered looping life in [0..1]
        const life = (beatProgress * 1.15 + r1 * 0.85) % 1.0;
        let px = origin.x;
        let py = origin.y;
        let pz = origin.z + (r3 - 0.5) * 0.45;

        if (spec.kind === 'droplet') {
          // V6 Petite Water Droplets bursting outward sideways around head/body (NEVER piling over eyes!)
          const sideSign = i % 2 === 0 ? 1 : -1;
          const outDist = (0.38 + r2 * 0.58) * Math.max(0.75, inten) * (0.45 + 0.55 * life);
          px = origin.x + sideSign * outDist;
          py = origin.y + 0.16 + Math.sin(life * Math.PI) * 0.34 - 0.55 * life * life;
          pz = origin.z + 0.08;
        } else if (spec.kind === 'star') {
          // V5 Star Halo Arc: radiate stars along upper & side flanks (NEVER piling over character's face/crown!)
          const arcAng = Math.PI * 0.12 + (i / Math.max(1, count - 1)) * Math.PI * 0.76 + Math.sin(globalSec * 2.2 + i) * 0.12;
          const haloR = (0.72 + 0.32 * life) * Math.max(0.85, inten);
          px = origin.x + Math.cos(arcAng) * haloR;
          py = origin.y + 0.42 + Math.sin(arcAng) * haloR * 0.58;
          pz = origin.z - 0.08;
        } else if (spec.motion === 'fall_gravity') {
          px += (r2 - 0.5) * 0.95 * inten + Math.sin(globalSec * 3.5 + i * 1.7) * 0.14 * life;
          py += 0.25 - 0.5 * 3.4 * life * life * inten;
          py = Math.max(zoneOffset.y + 0.04, py);
        } else if (spec.motion === 'burst_out') {
          const ang = r2 * Math.PI * 2;
          const spd = (0.65 + r3 * 1.15) * inten;
          px += Math.cos(ang) * spd * life;
          py += Math.sin(ang) * spd * life - 0.8 * life * life;
        } else if (spec.motion === 'float_up') {
          px += (r2 - 0.5) * 0.85 + Math.sin(globalSec * 2.4 + i) * 0.16;
          py += life * (spec.kind === 'smoke_puff' ? 0.55 : 1.75) * inten;
        } else {
          // `swirl`
          const ang = globalSec * 3.4 + i * 0.9 + life * Math.PI * 2;
          const rad = (0.35 + 0.55 * life) * inten;
          px += Math.cos(ang) * rad;
          py += (r2 - 0.4) * 0.8 + Math.sin(life * Math.PI) * 0.45;
          pz += Math.sin(ang) * rad * 0.35;
        }

        sp.position.set(px, py, pz);
        const baseSz =
          spec.kind === 'droplet'
            ? 0.088
            : spec.kind === 'strand'
              ? 0.18
              : spec.kind === 'smoke_puff'
                ? 0.26
                : 0.21;
        const sz = baseSz * (0.75 + 0.45 * r3) * (spec.kind === 'smoke_puff' ? 0.85 + life * 0.6 : 1);
        sp.scale.set(sz, sz, 1);
        mat.rotation = spec.kind === 'smoke_puff' ? (r2 - 0.5) * 0.5 : (r2 - 0.5) * 3.2 + life * 2.6;
        mat.opacity = Math.sin(Math.min(1, life) * Math.PI) * (spec.kind === 'smoke_puff' ? 0.65 : 0.90);
      }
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

    const hasDust = vfxList.some((v) => v.kind === 'light_dust_motes');
    if (this.dustPoints && this.dustBasePos) {
      this.dustPoints.visible = hasDust;
      if (hasDust) {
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
    this.customParticleSprites = [];
    this.particleTexCache.clear();
    this.pendingSvgMounts = [];
    this.pendingStateMounts = [];
    this.pendingParticleSvgs = [];
    this.rainLines = null;
    this.dustPoints = null;
    this.skyDomeMesh = null;
    this.rootGroup.clear();
    this.vfxGroup.clear();
    this.customParticlesGroup.clear();
    this.rootGroup.add(this.vfxGroup, this.customParticlesGroup);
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
