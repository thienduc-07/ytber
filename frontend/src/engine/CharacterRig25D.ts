import * as THREE from 'three';
import type {
  CastMemberV2,
  CharacterActionV2,
  CharacterPoseV2,
  FaceEffectV3,
  LookAtTarget,
} from '../schema/storyboardV2';
import type { FrameLipSyncState, MouthShapeV2 } from './AudioSyncManager';
import {
  createCachedSvgTexture,
  getCachedSvgImageSync,
  type StickyCharacterAppearance,
} from './svgPropRenderer';

/**
 * Engine V2 2.5D Hybrid Articulated Character Rig (`src/engine/CharacterRig25D.ts`)
 *
 * Hierarchical `THREE.Group` with exact anatomical pivot points (hips, shoulders, elbows, neck)
 * so arms & legs swing naturally during `walk`, `drive`, `point`, `whisper`, `startled`,
 * `work_tool`, `clutch_lantern`, and `sit` — NEVER detaching from the torso!
 *
 * Key Guarantees:
 *  1. Bold `#1A1614` ink-outlined 2D Rick Clips aesthetic with crisp 512×512 expressive head
 *     (pupils tracking `lookAtTarget`, blinks, brows, sweat, pale horror tint, all 10 outfits).
 *  2. Hardware 3D Z-depth occlusion (`depthTest: true, depthWrite: true, alphaTest: 0.45`):
 *     sitting inside a 3D car (`attachedTo: driver_seat`) or standing behind an ancestral altar
 *     or balcony railing naturally occludes the character's lower torso/legs!
 *  3. RENDER-LEVEL LIP-SYNC LOCK:
 *       If `lipSync.activeLipSyncTargetId !== this.dna.id`, the mouth is ALWAYS drawn in static
 *       closed/emotional rest state — ZERO lip-sync movement during third-person narration!
 */

const INK = '#1A1614';

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function parseRgb(colorStr: string): [number, number, number] {
  const s = (colorStr || '#445566').trim();
  const m = s.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (m) return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10)];
  const hex = s.replace('#', '').padEnd(6, '0').slice(0, 6);
  const n = parseInt(hex, 16);
  if (Number.isNaN(n)) return [72, 82, 98];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function shade(colorStr: string, factor: number): string {
  const [r, g, b] = parseRgb(colorStr);
  return `rgb(${clamp(Math.round(r * factor), 18, 255)}, ${clamp(Math.round(g * factor), 16, 255)}, ${clamp(Math.round(b * factor), 24, 255)})`;
}

function createBodyPartMesh(
  canvas: HTMLCanvasElement,
  widthM: number,
  heightM: number,
  pivotOffsetX: number,
  pivotOffsetY: number,
  zBias: number,
  geometries: THREE.BufferGeometry[],
  materials: THREE.Material[],
  textures: THREE.Texture[]
): { mesh: THREE.Mesh; texture: THREE.CanvasTexture } {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  textures.push(tex);

  const geo = new THREE.PlaneGeometry(widthM, heightM);
  geo.translate(pivotOffsetX, pivotOffsetY, zBias);
  geometries.push(geo);

  // `depthTest: true` + `depthWrite: true` + `alphaTest: 0.45` ensures real 3D Z-depth occlusion
  // behind car dashboards, altar tables, judge benches, chairs, and balcony railings!
  // Low `emissiveIntensity: 0.08` prevents light skin / white shirts from blowing out under Bloom!
  const mat = new THREE.MeshLambertMaterial({
    map: tex,
    alphaTest: 0.45,
    transparent: false,
    depthTest: true,
    depthWrite: true,
    side: THREE.DoubleSide,
    emissive: new THREE.Color(0xffffff),
    emissiveMap: tex,
    emissiveIntensity: 0.08,
    fog: true,
  });
  materials.push(mat);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  return { mesh, texture: tex };
}

function drawTorsoCanvas(
  dna: CastMemberV2,
  overrideOutfitStyle?: string,
  overrideOutfitTint?: string,
  targetCanvas?: HTMLCanvasElement
): HTMLCanvasElement {
  const c = targetCanvas ?? document.createElement('canvas');
  if (!targetCanvas) {
    c.width = 384;
    c.height = 448;
  }
  const ctx = c.getContext('2d')!;
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const cx = 192;
  const wScale = dna.bodyBuild === 'stocky' ? 1.18 : dna.bodyBuild === 'slim' ? 0.88 : 1.0;
  const tw = Math.round(92 * wScale);
  const topY = 48;
  const botY = 396;
  const effOutfit = overrideOutfitStyle || dna.outfitStyle;
  const effPrimary = overrideOutfitTint || dna.primaryColor;
  const baseCol = effOutfit === 'lab_coat' ? '#DFE8F0' : effPrimary;
  const rimCol = dna.rimLightColor || '#FFD08A';

  // Neck stub so neck pivot connects cleanly without seam!
  ctx.fillStyle = dna.skinTone;
  ctx.strokeStyle = INK;
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.roundRect(cx - 28, 6, 56, 62, 16);
  ctx.fill();
  ctx.stroke();

  // V4 Smooth Cartoon Pill Torso (clean rounded outline ~3px equivalent, zero rigid box/seam breaks!)
  const traceTorso = () => {
    ctx.beginPath();
    ctx.moveTo(cx - tw * 0.56, topY + 6);
    ctx.quadraticCurveTo(cx, topY - 8, cx + tw * 0.56, topY + 6);
    ctx.bezierCurveTo(cx + tw * 0.98, topY + 26, cx + tw * 1.04, 210, cx + tw * 0.9, botY - 22);
    ctx.quadraticCurveTo(cx + tw * 0.8, botY + 12, cx, botY + 12);
    ctx.quadraticCurveTo(cx - tw * 0.8, botY + 12, cx - tw * 0.9, botY - 22);
    ctx.bezierCurveTo(cx - tw * 1.04, 210, cx - tw * 0.98, topY + 26, cx - tw * 0.56, topY + 6);
    ctx.closePath();
  };

  const grad = ctx.createRadialGradient(cx - tw * 0.4, 150, 24, cx, 230, tw * 2.1);
  grad.addColorStop(0.0, shade(baseCol, 1.15));
  grad.addColorStop(0.6, baseCol);
  grad.addColorStop(1.0, shade(baseCol, 0.68));
  ctx.fillStyle = grad;
  traceTorso();
  ctx.fill();

  ctx.save();
  traceTorso();
  ctx.clip();

  // Outfit-specific hand-drawn details across all 10 Engine V2 outfits
  if (dna.outfitStyle === 'traditional_ao_ba_ba') {
    // Classic Vietnamese rural Áo Bà Ba: center button placket + two lower pockets + soft shawl collar
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(cx, topY + 8);
    ctx.lineTo(cx, botY);
    ctx.stroke();
    ctx.fillStyle = dna.secondaryColor;
    for (const by of [118, 174, 230, 286]) {
      ctx.beginPath();
      ctx.arc(cx + 12, by, 7, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    // Two stitched front pockets
    ctx.fillStyle = shade(baseCol, 0.88);
    for (const px of [cx - tw * 0.62, cx + tw * 0.2]) {
      ctx.beginPath();
      ctx.roundRect(px, 286, 48, 56, 10);
      ctx.fill();
      ctx.stroke();
    }
    // Warm traditional scarf (Khăn rằn / collar trim)
    ctx.strokeStyle = dna.accentColor;
    ctx.lineWidth = 14;
    ctx.beginPath();
    ctx.moveTo(cx - 44, topY + 12);
    ctx.quadraticCurveTo(cx, topY + 42, cx + 44, topY + 12);
    ctx.stroke();
  } else if (dna.outfitStyle === 'modern_suit' || dna.outfitStyle === 'sailor_uniform') {
    // Crisp white shirt V + tie/neckerchief + brass double-breasted buttons
    ctx.fillStyle = dna.secondaryColor;
    ctx.beginPath();
    ctx.moveTo(cx - 38, topY);
    ctx.lineTo(cx + 38, topY);
    ctx.lineTo(cx, topY + 112);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.stroke();

    ctx.fillStyle = dna.accentColor;
    ctx.beginPath();
    ctx.moveTo(cx - 12, topY + 12);
    ctx.lineTo(cx + 12, topY + 12);
    ctx.lineTo(cx + 18, topY + 106);
    ctx.lineTo(cx, topY + 132);
    ctx.lineTo(cx - 18, topY + 106);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    for (const by of [200, 258, 316]) {
      for (const bx of [cx - 26, cx + 26]) {
        ctx.fillStyle = dna.outfitStyle === 'sailor_uniform' ? '#E8BE54' : dna.secondaryColor;
        ctx.beginPath();
        ctx.arc(bx, by, 8.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }
  } else if (dna.outfitStyle === 'historical_tunic' || dna.outfitStyle === 'armor_uniform') {
    // Crossover collar + embroidered sash belt
    ctx.strokeStyle = dna.accentColor;
    ctx.lineWidth = 16;
    ctx.beginPath();
    ctx.moveTo(cx - 42, topY + 8);
    ctx.quadraticCurveTo(cx + 12, topY + 95, cx + tw * 0.8, topY + 195);
    ctx.stroke();
    ctx.fillStyle = dna.accentColor;
    ctx.fillRect(cx - tw, 240, tw * 2, 36);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.strokeRect(cx - tw, 240, tw * 2, 36);
  } else if (dna.outfitStyle === 'lab_coat') {
    ctx.fillStyle = dna.primaryColor;
    ctx.fillRect(cx - 32, topY, 64, botY - topY);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.strokeRect(cx - 32, topY, 64, botY - topY);
    ctx.fillStyle = dna.accentColor;
    ctx.fillRect(cx + 38, 165, 34, 24);
    ctx.strokeRect(cx + 38, 165, 34, 24);
  } else if (dna.outfitStyle === 'judge_robe') {
    ctx.fillStyle = '#F2EDE2';
    ctx.beginPath();
    ctx.moveTo(cx - 36, topY + 4);
    ctx.lineTo(cx + 36, topY + 4);
    ctx.lineTo(cx + 22, topY + 94);
    ctx.lineTo(cx - 22, topY + 94);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.stroke();
  } else if (dna.outfitStyle === 'worker_vest') {
    // Suspenders & inner shirt
    ctx.fillStyle = dna.secondaryColor;
    ctx.beginPath();
    ctx.moveTo(cx - 34, topY);
    ctx.lineTo(cx + 34, topY);
    ctx.lineTo(cx, topY + 86);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.stroke();
    ctx.fillStyle = dna.accentColor;
    for (const sx of [cx - 48, cx + 32]) {
      ctx.fillRect(sx, topY, 18, botY - topY);
      ctx.strokeRect(sx, topY, 18, botY - topY);
    }
  } else {
    // casual_street / hooded_cloak: modern jacket zipper + inner tee collar
    ctx.fillStyle = dna.secondaryColor;
    ctx.beginPath();
    ctx.moveTo(cx - 36, topY);
    ctx.lineTo(cx + 36, topY);
    ctx.lineTo(cx + 22, botY);
    ctx.lineTo(cx - 22, botY);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.stroke();
  }

  // Warm key rim-light edge along left contour
  ctx.strokeStyle = rimCol;
  ctx.globalAlpha = 0.62;
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.moveTo(cx - tw + 6, topY + 58);
  ctx.quadraticCurveTo(cx - tw + 2, 230, cx - tw * 0.84, botY - 22);
  ctx.stroke();
  ctx.restore();

  // Crisp outer ink outline (~3px equivalent on screen)
  ctx.strokeStyle = INK;
  ctx.lineWidth = 8.5;
  traceTorso();
  ctx.stroke();

  return c;
}

function drawLimbSegmentCanvas(
  fillColor: string,
  tipColor: string,
  isLeg: boolean,
  isForearmWithHand: boolean,
  skinTone: string
): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = 160;
  c.height = 280;
  const ctx = c.getContext('2d')!;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const cx = 80;
  const wTop = isLeg ? 30 : 21;
  const wBot = isLeg ? 24 : 18;
  const topY = 40;
  const botY = isLeg ? 216 : 190;

  // V4 Smooth Tapered Cartoon Capsule Limb (rounded organic stroke, zero stiff tube joint!)
  const g = ctx.createLinearGradient(cx - wTop, topY, cx + wTop, topY);
  g.addColorStop(0.0, shade(fillColor, 1.1));
  g.addColorStop(0.65, fillColor);
  g.addColorStop(1.0, shade(fillColor, 0.78));

  ctx.fillStyle = g;
  ctx.strokeStyle = INK;
  ctx.lineWidth = 8;
  ctx.beginPath();
  ctx.moveTo(cx - wTop, topY);
  ctx.quadraticCurveTo(cx, topY - wTop * 0.95, cx + wTop, topY);
  ctx.quadraticCurveTo(cx + (wTop + wBot) * 0.52, (topY + botY) * 0.5, cx + wBot, botY);
  ctx.quadraticCurveTo(cx, botY + wBot * 0.85, cx - wBot, botY);
  ctx.quadraticCurveTo(cx - (wTop + wBot) * 0.52, (topY + botY) * 0.5, cx - wTop, topY);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  if (isLeg) {
    // Clean soft rounded cartoon shoe
    ctx.fillStyle = tipColor;
    ctx.beginPath();
    ctx.ellipse(cx + 8, botY + 24, wTop * 1.08, 20, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (isForearmWithHand) {
    // Expressive rounded mitten hand with subtle thumb nub
    ctx.fillStyle = skinTone;
    ctx.beginPath();
    ctx.ellipse(cx, botY + 24, 21, 22, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.ellipse(cx - 16, botY + 18, 9, 7, -0.4, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  return c;
}

type ArmCurveVariantV51 =
  | 'relaxed_hang'
  | 'pockets_tuck'
  | 'behind_back'
  | 'akimbo_hip'
  | 'crossed_chest'
  | 'chin_rest'
  | 'open_palm'
  | 'gesture_point'
  | 'hands_on_head'
  | 'startled_tuck'
  | 'work_reach'
  | 'drive_steer';

interface CurvedArmHandAnchor {
  localX: number;
  localY: number;
}

/**
 * V6 Continuous Quadratic Bezier Curved Arm Drawer (10 Distinct Expressive Hand/Arm Poses!):
 * Eliminates monotonous repeated bent-arm poses and straight elbow cuts:
 *  - `idle`: `relaxed_hang` / `pockets_tuck` / `behind_back` (alternates naturally across beats!)
 *  - `smug` / `proud`: `crossed_chest` / `akimbo_hip`
 *  - `thinking`: `chin_rest` (1 curved hand touching chin!)
 *  - `explaining` / `pointing`: `open_palm` (alternating left/right by `beatIndex`!)
 *  - `shocked_sweat` / `terrified_pale`: `hands_on_head` / `startled_tuck`
 */
function drawCurvedArmCanvasV51(
  side: 'left' | 'right',
  variant: ArmCurveVariantV51,
  sleeveColor: string,
  skinTone: string,
  targetCanvas?: HTMLCanvasElement
): { canvas: HTMLCanvasElement; handAnchor: CurvedArmHandAnchor } {
  const c = targetCanvas ?? document.createElement('canvas');
  if (!targetCanvas) {
    c.width = 256;
    c.height = 320;
  }
  const ctx = c.getContext('2d')!;
  ctx.clearRect(0, 0, c.width, c.height);
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const dir = side === 'left' ? -1 : 1;
  const sx = 128;
  const sy = 56;

  let cx = sx + dir * 22;
  let cy = sy + 112;
  let hx = sx + dir * 4;
  let hy = sy + 208;
  let hideMitten = false;

  if (variant === 'pockets_tuck') {
    // Relaxed casual hand tucked neatly into trouser pocket!
    cx = sx + dir * 32;
    cy = sy + 118;
    hx = sx - dir * 8;
    hy = sy + 196;
    hideMitten = true;
  } else if (variant === 'behind_back') {
    // Dignified/calm hands clasped behind back!
    cx = sx + dir * 26;
    cy = sy + 110;
    hx = sx - dir * 28;
    hy = sy + 178;
    hideMitten = true;
  } else if (variant === 'akimbo_hip') {
    cx = sx + dir * 56;
    cy = sy + 114;
    hx = sx - dir * 10;
    hy = sy + 186;
  } else if (variant === 'crossed_chest') {
    cx = sx + dir * 22;
    cy = sy + 114;
    hx = sx - dir * 50;
    hy = sy + 146;
  } else if (variant === 'chin_rest') {
    // Thoughtful elbow bent upward, hand resting softly near chin/jaw!
    cx = sx + dir * 36;
    cy = sy + 118;
    hx = sx - dir * 24;
    hy = sy + 12;
  } else if (variant === 'open_palm') {
    // Natural open-hand storytelling gesture outward at mid-chest height (not awkwardly high!)
    cx = sx + dir * 48;
    cy = sy + 118;
    hx = sx + dir * 66;
    hy = sy + 72;
  } else if (variant === 'gesture_point') {
    cx = sx + dir * 52;
    cy = sy + 88;
    hx = sx + dir * 72;
    hy = sy + 24;
  } else if (variant === 'hands_on_head') {
    // Expressive panicked hands framing temples/head!
    cx = sx + dir * 64;
    cy = sy + 46;
    hx = sx + dir * 14;
    hy = sy - 24;
  } else if (variant === 'startled_tuck') {
    cx = sx + dir * 44;
    cy = sy + 102;
    hx = sx + dir * 16;
    hy = sy + 26;
  } else if (variant === 'work_reach') {
    cx = sx + dir * 58;
    cy = sy + 96;
    hx = sx + dir * 64;
    hy = sy + 42;
  } else if (variant === 'drive_steer') {
    cx = sx + dir * 32;
    cy = sy + 98;
    hx = sx - dir * 12;
    hy = sy + 132;
  }

  // 1. Thick outer `#1A1614` dark ink contour along continuous Quadratic Bezier curve
  ctx.strokeStyle = INK;
  ctx.lineWidth = 46;
  ctx.beginPath();
  ctx.moveTo(sx, sy);
  ctx.quadraticCurveTo(cx, cy, hx, hy);
  ctx.stroke();

  // 2. Smooth shaded sleeve fill along the EXACT same Quadratic Bezier curve (ZERO elbow seam!)
  const grad = ctx.createLinearGradient(sx - 30, sy, hx + 30, hy);
  grad.addColorStop(0.0, shade(sleeveColor, 1.12));
  grad.addColorStop(0.65, sleeveColor);
  grad.addColorStop(1.0, shade(sleeveColor, 0.78));
  ctx.strokeStyle = grad;
  ctx.lineWidth = 31;
  ctx.beginPath();
  ctx.moveTo(sx, sy);
  ctx.quadraticCurveTo(cx, cy, hx, hy);
  ctx.stroke();

  // 3. Rounded cartoon mitten hand (hidden when tucked behind back or in pockets!)
  if (!hideMitten) {
    ctx.fillStyle = skinTone;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 7.5;
    ctx.beginPath();
    ctx.ellipse(hx, hy, variant === 'open_palm' ? 22 : 19, variant === 'open_palm' ? 18 : 20, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.beginPath();
    ctx.ellipse(hx - dir * 14, hy - 6, 8, 6, dir * 0.45, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  const planeW = 0.56;
  const planeH = 0.70;
  const localX = ((hx - 128) / 256) * planeW;
  const localY = -((hy - 56) / 320) * planeH;
  return { canvas: c, handAnchor: { localX, localY } };
}

export class CharacterRig25D {
  public readonly dna: CastMemberV2;
  public readonly rootGroup = new THREE.Group();

  private readonly pelvisGroup = new THREE.Group();
  private readonly torsoGroup = new THREE.Group();
  private readonly neckPivot = new THREE.Group();

  private readonly leftHipPivot = new THREE.Group();
  private readonly rightHipPivot = new THREE.Group();
  private readonly leftShoulderPivot = new THREE.Group();
  private readonly leftElbowPivot = new THREE.Group();
  private readonly rightShoulderPivot = new THREE.Group();
  private readonly rightElbowPivot = new THREE.Group();
  private readonly sleeveCol: string;
  private readonly leftArmCanvas: HTMLCanvasElement;
  private readonly leftArmTexture: THREE.CanvasTexture;
  private readonly rightArmCanvas: HTMLCanvasElement;
  private readonly rightArmTexture: THREE.CanvasTexture;
  private lastLeftArmVariant: ArmCurveVariantV51 = 'relaxed_hang';
  private lastRightArmVariant: ArmCurveVariantV51 = 'relaxed_hang';
  private seatedDeskGroup: THREE.Group | null = null;
  private contactShadowMesh: THREE.Mesh | null = null;
  private hangingPropPivot: THREE.Group | null = null;
  private customPropMesh: THREE.Mesh | null = null;
  private customPropMat: THREE.MeshStandardMaterial | null = null;
  private heldPropTextureMap = new Map<string, THREE.CanvasTexture>();
  private lastHeldPropSvg: string | null = null;
  private bodyPartMaterials: THREE.MeshStandardMaterial[] = [];
  private readonly charPhaseHash: number;

  private readonly torsoCanvas: HTMLCanvasElement;
  private readonly torsoTexture: THREE.CanvasTexture;
  private lastTorsoSignature = '';

  private readonly headCanvas: HTMLCanvasElement;
  private readonly headCtx: CanvasRenderingContext2D;
  private readonly headTexture: THREE.CanvasTexture;
  private lastHeadSignature = '';

  private readonly geometries: THREE.BufferGeometry[] = [];
  private readonly materials: THREE.Material[] = [];
  private readonly textures: THREE.Texture[] = [];

  constructor(dna: CastMemberV2) {
    this.dna = dna;
    this.rootGroup.name = `CharRig25D_${dna.id}`;
    // Deterministic per-character phase hash for natural out-of-phase blink & breathing (V4.5)
    let h = 17;
    for (let i = 0; i < dna.id.length; i++) {
      h = (h * 31 + dna.id.charCodeAt(i)) % 997;
    }
    this.charPhaseHash = h / 997;

    // Scale height subtly by bodyBuild
    const hScale = dna.bodyBuild === 'tall' ? 1.07 : dna.bodyBuild === 'slim' ? 0.96 : 1.0;
    this.rootGroup.scale.setScalar(hScale);

    // V5 Soft Oval Contact Shadow (`rgba(0, 0, 0, 0.22)`) grounded directly under character soles!
    {
      const sc = document.createElement('canvas');
      sc.width = 128;
      sc.height = 64;
      const sctx = sc.getContext('2d')!;
      const sg = sctx.createRadialGradient(64, 32, 8, 64, 32, 56);
      sg.addColorStop(0.0, 'rgba(0, 0, 0, 0.26)');
      sg.addColorStop(0.58, 'rgba(0, 0, 0, 0.16)');
      sg.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
      sctx.fillStyle = sg;
      sctx.fillRect(0, 0, 128, 64);
      const sTex = new THREE.CanvasTexture(sc);
      const sGeo = new THREE.PlaneGeometry(0.86, 0.34);
      sGeo.rotateX(-Math.PI / 2);
      const sMat = new THREE.MeshBasicMaterial({
        map: sTex,
        transparent: true,
        depthWrite: false,
        opacity: 1.0,
      });
      this.geometries.push(sGeo);
      this.materials.push(sMat);
      this.textures.push(sTex);
      const shadowMesh = new THREE.Mesh(sGeo, sMat);
      shadowMesh.position.set(0, 0.015, 0);
      this.rootGroup.add(shadowMesh);
      this.contactShadowMesh = shadowMesh;
    }

    this.pelvisGroup.position.set(0, 0.72, 0);
    this.rootGroup.add(this.pelvisGroup);

    // 1. V5 Clean Seamless Hip-to-Leg Silhouette (NO bulky dark-grey pelvis lump poking out at thighs!)
    const trouserCol =
      dna.outfitStyle === 'traditional_ao_ba_ba'
        ? '#26232C'
        : dna.outfitStyle === 'modern_suit' || dna.outfitStyle === 'sailor_uniform'
          ? shade(dna.primaryColor, 0.76)
          : dna.outfitStyle === 'historical_tunic'
            ? shade(dna.secondaryColor, 0.72)
            : '#3D4250';

    const leftLegCanvas = drawLimbSegmentCanvas(trouserCol, '#2E2324', true, false, dna.skinTone);
    const rightLegCanvas = drawLimbSegmentCanvas(shade(trouserCol, 0.92), '#2E2324', true, false, dna.skinTone);

    // Legs sit cleanly tucked behind the extended shirt/coat hem (z = -0.02) so zero thigh lump or gap appears!
    this.leftHipPivot.position.set(-0.115, 0.02, -0.02);
    this.rightHipPivot.position.set(0.115, 0.02, -0.02);
    this.pelvisGroup.add(this.leftHipPivot, this.rightHipPivot);

    const lLeg = createBodyPartMesh(leftLegCanvas, 0.31, 0.76, 0, -0.30, 0, this.geometries, this.materials, this.textures);
    const rLeg = createBodyPartMesh(rightLegCanvas, 0.31, 0.76, 0, -0.30, 0, this.geometries, this.materials, this.textures);
    this.leftHipPivot.add(lLeg.mesh);
    this.rightHipPivot.add(rLeg.mesh);

    // 2. Seamless Torso Coat/Shirt draping cleanly over the upper hips (covers leg join cleanly!)
    this.torsoGroup.position.set(0, 0.0, 0);
    this.pelvisGroup.add(this.torsoGroup);
    this.torsoCanvas = drawTorsoCanvas(dna);
    const torsoBuilt = createBodyPartMesh(this.torsoCanvas, 0.70, 0.86, 0, 0.29, 0.004, this.geometries, this.materials, this.textures);
    this.torsoTexture = torsoBuilt.texture;
    this.lastTorsoSignature = `${dna.outfitStyle}|${dna.primaryColor}`;
    this.torsoGroup.add(torsoBuilt.mesh);

    // 3. V5.1 Continuous Quadratic Bezier Curved Arms (ZERO straight elbow cuts or rigid joints!)
    this.sleeveCol =
      dna.outfitStyle === 'lab_coat'
        ? '#DFE8F0'
        : dna.outfitStyle === 'worker_vest'
          ? dna.secondaryColor
          : dna.primaryColor;

    const shoulderX = dna.bodyBuild === 'stocky' ? 0.175 : 0.148;
    this.leftShoulderPivot.position.set(-shoulderX, 0.525, 0.015);
    this.rightShoulderPivot.position.set(shoulderX, 0.525, 0.015);
    this.torsoGroup.add(this.leftShoulderPivot, this.rightShoulderPivot);

    const initLeft = drawCurvedArmCanvasV51('left', 'relaxed_hang', this.sleeveCol, dna.skinTone);
    this.leftArmCanvas = initLeft.canvas;
    const lArmBuilt = createBodyPartMesh(
      this.leftArmCanvas,
      0.56,
      0.70,
      0,
      -0.228,
      0,
      this.geometries,
      this.materials,
      this.textures
    );
    this.leftArmTexture = lArmBuilt.texture;
    this.leftShoulderPivot.add(lArmBuilt.mesh);
    this.leftElbowPivot.position.set(initLeft.handAnchor.localX, initLeft.handAnchor.localY, 0.014);
    this.leftShoulderPivot.add(this.leftElbowPivot);

    const initRight = drawCurvedArmCanvasV51('right', 'relaxed_hang', this.sleeveCol, dna.skinTone);
    this.rightArmCanvas = initRight.canvas;
    const rArmBuilt = createBodyPartMesh(
      this.rightArmCanvas,
      0.56,
      0.70,
      0,
      -0.228,
      0,
      this.geometries,
      this.materials,
      this.textures
    );
    this.rightArmTexture = rArmBuilt.texture;
    this.rightShoulderPivot.add(rArmBuilt.mesh);
    this.rightElbowPivot.position.set(initRight.handAnchor.localX, initRight.handAnchor.localY, 0.014);
    this.rightShoulderPivot.add(this.rightElbowPivot);

    // Gravity-aligned handheld lantern (ALWAYS hangs vertically straight down from left mitten hand!)
    if (dna.heldProp === 'lantern') {
      const hangPivot = new THREE.Group();
      hangPivot.position.set(0, -0.02, 0.055);
      const wireGeo = new THREE.TorusGeometry(0.045, 0.009, 6, 12);
      const cageGeo = new THREE.CylinderGeometry(0.06, 0.075, 0.16, 10);
      const capGeo = new THREE.ConeGeometry(0.095, 0.065, 10);
      const baseGeo = new THREE.CylinderGeometry(0.078, 0.085, 0.04, 10);
      const bulbMat = new THREE.MeshBasicMaterial({ color: 0xffd67a });
      const cageMat = new THREE.MeshStandardMaterial({ color: 0x3b2c26, roughness: 0.6 });
      this.geometries.push(wireGeo, cageGeo, capGeo, baseGeo);
      this.materials.push(bulbMat, cageMat);
      const ring = new THREE.Mesh(wireGeo, cageMat);
      ring.position.y = -0.02;
      const cap = new THREE.Mesh(capGeo, cageMat);
      cap.position.y = -0.075;
      const bulb = new THREE.Mesh(cageGeo, bulbMat);
      bulb.position.y = -0.17;
      const base = new THREE.Mesh(baseGeo, cageMat);
      base.position.y = -0.26;
      hangPivot.add(ring, cap, bulb, base);
      this.leftElbowPivot.add(hangPivot);
      this.hangingPropPivot = hangPivot;
    } else if (dna.heldProp === 'flashlight') {
      const flGroup = new THREE.Group();
      flGroup.position.set(0, -0.02, 0.06);
      const bodyGeo = new THREE.CylinderGeometry(0.032, 0.028, 0.18, 10);
      bodyGeo.rotateX(Math.PI / 2);
      const lensGeo = new THREE.CylinderGeometry(0.046, 0.034, 0.04, 10);
      lensGeo.rotateX(Math.PI / 2);
      const bodyMat = new THREE.MeshStandardMaterial({ color: 0x262d3a, roughness: 0.45, metalness: 0.55 });
      const lensMat = new THREE.MeshBasicMaterial({ color: 0xfff4c2 });
      this.geometries.push(bodyGeo, lensGeo);
      this.materials.push(bodyMat, lensMat);
      const body = new THREE.Mesh(bodyGeo, bodyMat);
      const lens = new THREE.Mesh(lensGeo, lensMat);
      lens.position.z = 0.095;
      flGroup.add(body, lens);
      this.rightElbowPivot.add(flGroup);
    }

    // Dynamic V3/V6 Handheld SVG Prop Mount: strictly capped `<= 32%` of head width (`0.22m` vs `0.72m` head!)
    // so held objects stay naturally proportioned in palm instead of ballooning like giant balls!
    {
      const pGeo = new THREE.PlaneGeometry(0.22, 0.22);
      const pMat = new THREE.MeshStandardMaterial({
        transparent: true,
        alphaTest: 0.14,
        roughness: 0.62,
        side: THREE.DoubleSide,
      });
      this.geometries.push(pGeo);
      this.materials.push(pMat);
      const pMesh = new THREE.Mesh(pGeo, pMat);
      if (dna.customPropAnchor === 'head') {
        pMesh.position.set(0, 0.55, 0.04);
        this.neckPivot.add(pMesh);
      } else if (dna.heldProp === 'stethoscope' && !dna.heldPropSvg) {
        pMesh.position.set(0, 0.42, 0.032);
        this.torsoGroup.add(pMesh);
      } else {
        pMesh.position.set(0.0, 0.0, 0.038);
        this.rightElbowPivot.add(pMesh);
      }
      pMesh.visible = Boolean(dna.heldPropSvg || dna.customPropSvg);
      this.customPropMesh = pMesh;
      this.customPropMat = pMat;
    }

    // V6 Foreground Seated Furniture (`action === 'sit'`): crisp ink-outlined foreground desk + warm desk lamp
    // covering cleanly from waist downward so seated characters genuinely sit behind a desk instead of floating!
    {
      const dc = document.createElement('canvas');
      dc.width = 512;
      dc.height = 384;
      const dctx = dc.getContext('2d')!;
      dctx.clearRect(0, 0, 512, 384);
      dctx.lineJoin = 'round';
      dctx.lineCap = 'round';
      // Wooden/metal interrogation/office tabletop + front panel
      dctx.fillStyle = '#8C5E3C';
      dctx.strokeStyle = INK;
      dctx.lineWidth = 9;
      dctx.beginPath();
      dctx.roundRect(12, 118, 488, 42, 10);
      dctx.fill();
      dctx.stroke();
      dctx.fillStyle = '#633F26';
      dctx.beginPath();
      dctx.roundRect(24, 160, 464, 214, 6);
      dctx.fill();
      dctx.stroke();
      // Sleek tabletop desk lamp on far left edge (never blocks face!)
      dctx.fillStyle = '#2B3242';
      dctx.fillRect(46, 102, 56, 16);
      dctx.strokeRect(46, 102, 56, 16);
      dctx.strokeStyle = INK;
      dctx.lineWidth = 10;
      dctx.beginPath();
      dctx.moveTo(74, 102);
      dctx.lineTo(54, 48);
      dctx.lineTo(96, 26);
      dctx.stroke();
      dctx.fillStyle = '#F2C14E';
      dctx.lineWidth = 7;
      dctx.beginPath();
      dctx.moveTo(86, 18);
      dctx.lineTo(132, 38);
      dctx.lineTo(104, 58);
      dctx.closePath();
      dctx.fill();
      dctx.stroke();
      // Small ceramic mug / folder on right corner
      dctx.fillStyle = '#F8F4EA';
      dctx.beginPath();
      dctx.roundRect(412, 82, 34, 36, 6);
      dctx.fill();
      dctx.stroke();

      const deskBuilt = createBodyPartMesh(dc, 1.48, 1.10, 0, 0.44, 0.16, this.geometries, this.materials, this.textures);
      const deskGrp = new THREE.Group();
      deskGrp.add(deskBuilt.mesh);
      deskGrp.visible = false;
      this.rootGroup.add(deskGrp);
      this.seatedDeskGroup = deskGrp;
    }

    // 4. High-Resolution Expressive 2D Head (512×512 canvas pivoted snugly at neck!)
    this.neckPivot.position.set(0, 0.615, 0.026);
    this.torsoGroup.add(this.neckPivot);
    this.headCanvas = document.createElement('canvas');
    this.headCanvas.width = 512;
    this.headCanvas.height = 512;
    this.headCtx = this.headCanvas.getContext('2d')!;
    const headBuilt = createBodyPartMesh(this.headCanvas, 0.72, 0.72, 0, 0.265, 0, this.geometries, this.materials, this.textures);
    this.headTexture = headBuilt.texture;
    this.neckPivot.add(headBuilt.mesh);

    // Track standard body materials for V4.2 rear-row crowd depth dimming & V4.6 ambient lighting tint
    for (const m of this.materials) {
      if (m instanceof THREE.MeshStandardMaterial) {
        this.bodyPartMaterials.push(m);
      }
    }

    // Initial neutral closed-mouth draw
    this.redrawHead('neutral', 'camera', false, 'closed', 0);
  }

  /**
   * V4.2 / V4.6 Depth Dimming & Subtle Ambient Tint (e.g. `0.88` for back-row crowd extras
   * plus subtle `6–10%` scene lighting color blend so 2D characters sit naturally in any backdrop!).
   */
  public setVisualTint(dimmingFactor = 1.0, ambientHex?: string, ambientMix = 0.08): void {
    const dim = clamp(dimmingFactor, 0.65, 1.05);
    const baseCol = new THREE.Color(dim, dim, dim);
    if (ambientHex && /^#[0-9a-fA-F]{6}$/.test(ambientHex)) {
      baseCol.lerp(new THREE.Color(ambientHex).multiplyScalar(dim), clamp(ambientMix, 0, 0.14));
    }
    for (const mat of this.bodyPartMaterials) {
      mat.color.copy(baseCol);
    }
  }

  public getHeadTopWorldPosition(): THREE.Vector3 {
    const effHeadgear = this.dna.headgear || 'none';
    const extraHatH = effHeadgear !== 'none' ? 0.22 : 0.06;
    const out = new THREE.Vector3(0, 0.56 + extraHatH, 0);
    this.neckPivot.updateMatrixWorld(true);
    return this.neckPivot.localToWorld(out);
  }

  public async prepareCustomProp(extraHeldSvgs: Array<string | null | undefined> = []): Promise<void> {
    const allSvgs = new Set<string>();
    if (this.dna.heldPropSvg) allSvgs.add(this.dna.heldPropSvg);
    if (this.dna.customPropSvg) allSvgs.add(this.dna.customPropSvg);
    for (const s of extraHeldSvgs) {
      if (s) allSvgs.add(s);
    }
    await Promise.all(
      Array.from(allSvgs).map(async (svg) => {
        if (this.heldPropTextureMap.has(svg)) return;
        const tex = await createCachedSvgTexture(svg, 512);
        if (tex) {
          this.textures.push(tex);
          this.heldPropTextureMap.set(svg, tex);
        }
      })
    );
    const initialSvg = this.dna.heldPropSvg || this.dna.customPropSvg || null;
    if (initialSvg && this.customPropMat && this.customPropMesh) {
      const tex = this.heldPropTextureMap.get(initialSvg);
      if (tex) {
        this.customPropMat.map = tex;
        this.customPropMat.needsUpdate = true;
        this.customPropMesh.visible = true;
        this.lastHeldPropSvg = initialSvg;
      }
    }
  }

  public getEyeWorldPosition(): THREE.Vector3 {
    const out = new THREE.Vector3(0, 0.30, 0);
    this.neckPivot.updateMatrixWorld(true);
    return this.neckPivot.localToWorld(out);
  }

  /**
   * Updates articulated joints, world placement, subtle breathing, eye blinks, pupil tracking,
   * AND enforces the HARD RENDER-LEVEL LIP-SYNC GATE!
   */
  public updateAnimation(params: {
    action: CharacterActionV2;
    pose: CharacterPoseV2;
    lookAtTarget: LookAtTarget;
    lipSync: FrameLipSyncState;
    globalSec: number;
    beatProgress: number;
    worldPos: THREE.Vector3;
    facingYaw: number;
    cameraWorldPos: THREE.Vector3;
    isSeatedAttached?: boolean;
    isChairSeated?: boolean;
    appearance?: StickyCharacterAppearance;
    /** V5.1 Anti-Hand-Holding Guard: true when another character stands within `< 1.1m` horizontally! */
    hasCloseNeighbor?: boolean;
    /** V6 Beat index for natural alternating arm/hand pose variety across consecutive beats! */
    beatIndex?: number;
  }): void {
    const {
      action,
      pose,
      lookAtTarget,
      lipSync,
      globalSec,
      beatProgress,
      worldPos,
      facingYaw,
      cameraWorldPos,
      isSeatedAttached,
      isChairSeated,
      appearance,
      hasCloseNeighbor,
      beatIndex = 0,
    } = params;

    this.rootGroup.position.copy(worldPos);
    // Face softly toward camera on Y-axis so 2D face stays readable while respecting 3D depth!
    const dx = cameraWorldPos.x - worldPos.x;
    const dz = cameraWorldPos.z - worldPos.z;
    const camYaw = Math.atan2(dx, dz);
    this.rootGroup.rotation.y = isSeatedAttached ? facingYaw : camYaw + facingYaw * 0.25;

    // Update sticky torso outfit override if changed
    const effOutfit = appearance?.outfitStyle || this.dna.outfitStyle;
    const effTint = appearance?.outfitTint || this.dna.primaryColor;
    const torsoSig = `${effOutfit}|${effTint}`;
    if (torsoSig !== this.lastTorsoSignature) {
      drawTorsoCanvas(this.dna, effOutfit, effTint, this.torsoCanvas);
      this.torsoTexture.needsUpdate = true;
      this.lastTorsoSignature = torsoSig;
    }

    // Update sticky dynamic handheld SVG prop (`heldPropSvg`) cleanly on right hand!
    const activeHeldSvg = appearance?.heldPropSvg ?? this.dna.heldPropSvg ?? this.dna.customPropSvg ?? null;
    if (this.customPropMesh && this.customPropMat) {
      if (activeHeldSvg) {
        if (activeHeldSvg !== this.lastHeldPropSvg) {
          const tex = this.heldPropTextureMap.get(activeHeldSvg);
          if (tex) {
            this.customPropMat.map = tex;
            this.customPropMat.needsUpdate = true;
            this.lastHeldPropSvg = activeHeldSvg;
          }
        }
        this.customPropMesh.visible = Boolean(this.customPropMat.map);
      } else {
        this.customPropMesh.visible = false;
      }
    }

    // Hide legs & ground shadow cleanly when physically seated inside a vehicle cabin;
    // Show built-in foreground desk/table cleanly when `action === 'sit'` (not inside a car)!
    const isSittingChair = Boolean(isChairSeated || action === 'sit');
    const hideLegs = Boolean(isSeatedAttached);
    this.leftHipPivot.visible = !hideLegs;
    this.rightHipPivot.visible = !hideLegs;
    if (this.contactShadowMesh) this.contactShadowMesh.visible = !hideLegs;
    if (this.seatedDeskGroup) this.seatedDeskGroup.visible = isSittingChair && !isSeatedAttached;

    // Reset all joint pivots deterministically (ZERO Math.random()!)
    this.pelvisGroup.position.set(0, isSeatedAttached ? 0.36 : isSittingChair ? 0.56 : 0.72, isSittingChair ? 0.06 : 0);
    this.torsoGroup.rotation.set(0, 0, 0);
    this.neckPivot.rotation.set(0, 0, 0);
    this.leftHipPivot.rotation.set(0, 0, 0);
    this.rightHipPivot.rotation.set(0, 0, 0);

    // V6 6-Category Expressive Arm System (ZERO monotonous bent-arm repetition across beats!):
    let leftArmVar: ArmCurveVariantV51 = 'relaxed_hang';
    let rightArmVar: ArmCurveVariantV51 = 'relaxed_hang';
    this.leftShoulderPivot.rotation.set(0, 0, 0);
    this.leftElbowPivot.rotation.set(0, 0, 0);
    this.rightShoulderPivot.rotation.set(0, 0, 0);
    this.rightElbowPivot.rotation.set(0, 0, 0);

    const beatParity = (beatIndex + Math.floor(this.charPhaseHash * 7)) % 3;
    const altHand = (beatIndex + Math.floor(this.charPhaseHash * 5)) % 2 === 0;

    if (pose === 'smug' || pose === 'proud') {
      if (altHand) {
        leftArmVar = 'crossed_chest';
        rightArmVar = 'crossed_chest';
      } else {
        leftArmVar = 'akimbo_hip';
        rightArmVar = 'akimbo_hip';
      }
    } else if (pose === 'thinking') {
      // One curved hand resting thoughtfully on chin, other relaxed/tucked!
      leftArmVar = hasCloseNeighbor ? 'behind_back' : 'pockets_tuck';
      rightArmVar = 'chin_rest';
    } else if (pose === 'worried') {
      leftArmVar = 'crossed_chest';
      rightArmVar = hasCloseNeighbor ? 'crossed_chest' : 'chin_rest';
    } else if (pose === 'explaining' || pose === 'pointing') {
      // Open expressive storytelling palm alternating left/right hands across beats!
      if (altHand || Boolean(activeHeldSvg)) {
        leftArmVar = hasCloseNeighbor ? 'pockets_tuck' : 'relaxed_hang';
        rightArmVar = pose === 'pointing' ? 'gesture_point' : 'open_palm';
        this.rightShoulderPivot.rotation.z = Math.sin(globalSec * 3.6 + this.charPhaseHash * 6.0) * 0.06;
      } else {
        leftArmVar = 'open_palm';
        rightArmVar = hasCloseNeighbor ? 'pockets_tuck' : 'relaxed_hang';
        this.leftShoulderPivot.rotation.z = -Math.sin(globalSec * 3.6 + this.charPhaseHash * 6.0) * 0.06;
      }
    } else if (pose === 'shocked_sweat' || pose === 'terrified_pale') {
      // Expressive hands framing head/temples OR startled shoulder recoil!
      leftArmVar = altHand && !hasCloseNeighbor ? 'hands_on_head' : 'startled_tuck';
      rightArmVar = altHand && !hasCloseNeighbor ? 'hands_on_head' : 'startled_tuck';
    } else if (pose === 'happy' || pose === 'celebrating') {
      const cheer = Math.sin(globalSec * 5.2 + this.charPhaseHash * 5.0) * 0.08;
      leftArmVar = hasCloseNeighbor ? 'akimbo_hip' : 'open_palm';
      rightArmVar = 'open_palm';
      this.leftShoulderPivot.rotation.z = cheer;
      this.rightShoulderPivot.rotation.z = -cheer;
    } else {
      // `idle`: rotates naturally between relaxed hang, pockets_tuck, and behind_back across beats!
      if (hasCloseNeighbor) {
        leftArmVar = beatParity === 0 ? 'behind_back' : 'pockets_tuck';
        rightArmVar = beatParity === 0 ? 'behind_back' : 'pockets_tuck';
      } else if (beatParity === 0) {
        leftArmVar = 'relaxed_hang';
        rightArmVar = 'relaxed_hang';
      } else if (beatParity === 1) {
        leftArmVar = 'pockets_tuck';
        rightArmVar = 'pockets_tuck';
      } else {
        leftArmVar = 'behind_back';
        rightArmVar = 'behind_back';
      }
    }

    // V4.5 Natural Organic Breathing (±1.5% vertical chest bob) + Expressive Subtle Head Nod/Tilt!
    const breathPhase = globalSec * (2.05 + this.charPhaseHash * 0.45) + this.charPhaseHash * Math.PI * 2;
    const breath = Math.sin(breathPhase) * 0.011;
    this.torsoGroup.position.y = breath;
    const breathScaleY = 1.0 + Math.sin(breathPhase) * 0.015;
    const isSpeakingHere = lipSync.mode === 'dialogue' && lipSync.activeLipSyncTargetId === this.dna.id;
    const emphasisNod = isSpeakingHere
      ? Math.sin(globalSec * 6.4) * (0.045 * Math.max(0.25, lipSync.mouthOpenness))
      : Math.sin(beatProgress * Math.PI * 2 + this.charPhaseHash * 4.0) * 0.025;
    this.neckPivot.rotation.z = emphasisNod;
    this.neckPivot.position.y = 0.615 + Math.abs(emphasisNod) * 0.08;

    // Articulated limb kinematics per `action` (smooth curved Bezier arms + tight shoulder swing!)
    if (action === 'walk') {
      const stride = Math.sin(globalSec * 7.2);
      this.leftHipPivot.rotation.z = stride * 0.26;
      this.rightHipPivot.rotation.z = -stride * 0.26;
      this.pelvisGroup.position.y += Math.abs(Math.cos(globalSec * 7.2)) * 0.035;
      leftArmVar = 'relaxed_hang';
      rightArmVar = 'relaxed_hang';
      this.leftShoulderPivot.rotation.z = -stride * 0.24;
      this.rightShoulderPivot.rotation.z = stride * 0.24;
    } else if (action === 'drive' || isSeatedAttached) {
      const steerTurn = Math.sin(globalSec * 2.6) * 0.07;
      leftArmVar = 'drive_steer';
      rightArmVar = 'drive_steer';
      this.leftShoulderPivot.rotation.set(-0.52, 0.14, steerTurn);
      this.rightShoulderPivot.rotation.set(-0.52, -0.14, steerTurn);
      this.torsoGroup.rotation.z = steerTurn * 0.18;
    } else if (isSittingChair) {
      this.leftHipPivot.rotation.set(-0.42, 0, 0.08);
      this.rightHipPivot.rotation.set(-0.42, 0, -0.08);
      leftArmVar = 'crossed_chest';
      rightArmVar = 'crossed_chest';
    } else if (action === 'point') {
      leftArmVar = hasCloseNeighbor ? 'crossed_chest' : 'akimbo_hip';
      rightArmVar = 'gesture_point';
      this.rightShoulderPivot.rotation.z = 0.16;
    } else if (action === 'whisper') {
      this.torsoGroup.rotation.z = -0.07;
      this.neckPivot.rotation.z = -0.05;
      leftArmVar = 'crossed_chest';
      rightArmVar = hasCloseNeighbor ? 'crossed_chest' : 'startled_tuck';
    } else if (action === 'startled') {
      const jolt = Math.sin(Math.min(1, beatProgress * 3.2) * Math.PI) * 0.06;
      this.torsoGroup.rotation.z = 0.05 + jolt;
      leftArmVar = hasCloseNeighbor ? 'crossed_chest' : 'startled_tuck';
      rightArmVar = 'startled_tuck';
    } else if (action === 'clutch_lantern') {
      leftArmVar = 'work_reach';
      rightArmVar = hasCloseNeighbor ? 'crossed_chest' : 'relaxed_hang';
    } else if (action === 'work_tool') {
      const workWave = Math.sin(globalSec * 6.5) * 0.16;
      leftArmVar = 'crossed_chest';
      rightArmVar = 'work_reach';
      this.rightShoulderPivot.rotation.z = clamp(workWave, -0.28, 0.28);
    } else if (action === 'look_around') {
      this.neckPivot.rotation.z = Math.sin(globalSec * 1.9) * 0.07;
      leftArmVar = 'crossed_chest';
      rightArmVar = hasCloseNeighbor ? 'crossed_chest' : 'akimbo_hip';
    }

    // V5.1 Anti-Hand-Holding Hard Guard: when a neighbor stands within `< 1.1m` horizontally during
    // calm/worried/whispering beats, lock BOTH arms neatly tucked across chest/akimbo (ZERO lateral overlap!)
    if (
      hasCloseNeighbor &&
      (action === 'idle' || action === 'whisper' || action === 'look_around') &&
      pose !== 'pointing' &&
      pose !== 'explaining'
    ) {
      leftArmVar = 'crossed_chest';
      rightArmVar = 'crossed_chest';
      this.leftShoulderPivot.rotation.z = clamp(this.leftShoulderPivot.rotation.z, -0.10, 0.10);
      this.rightShoulderPivot.rotation.z = clamp(this.rightShoulderPivot.rotation.z, -0.10, 0.10);
    }

    // Redraw Bezier arm canvas ONLY when pose variant changes (cached crisp canvas texture!)
    const activeSleeveTint = appearance?.outfitTint || this.sleeveCol;
    if (leftArmVar !== this.lastLeftArmVariant) {
      const resL = drawCurvedArmCanvasV51('left', leftArmVar, activeSleeveTint, this.dna.skinTone, this.leftArmCanvas);
      this.leftArmTexture.needsUpdate = true;
      this.leftElbowPivot.position.set(resL.handAnchor.localX, resL.handAnchor.localY, 0.014);
      this.lastLeftArmVariant = leftArmVar;
    }
    if (rightArmVar !== this.lastRightArmVariant) {
      const resR = drawCurvedArmCanvasV51('right', rightArmVar, activeSleeveTint, this.dna.skinTone, this.rightArmCanvas);
      this.rightArmTexture.needsUpdate = true;
      this.rightElbowPivot.position.set(resR.handAnchor.localX, resR.handAnchor.localY, 0.014);
      this.lastRightArmVariant = rightArmVar;
    }

    // Strict bounded arm swing so curved sleeves NEVER pierce adjacent characters!
    this.leftShoulderPivot.rotation.z = clamp(this.leftShoulderPivot.rotation.z, -0.34, 0.34);
    this.rightShoulderPivot.rotation.z = clamp(this.rightShoulderPivot.rotation.z, -0.34, 0.34);

    // Counter-rotate hanging lantern so it ALWAYS hangs straight down with gravity (NEVER sticking sideways!)
    if (this.hangingPropPivot) {
      const sway = Math.sin(globalSec * 2.8) * 0.04;
      this.hangingPropPivot.rotation.z =
        -(this.leftShoulderPivot.rotation.z + this.leftElbowPivot.rotation.z + this.torsoGroup.rotation.z) + sway;
    }

    // Subtle snappy 2-frame pop at beat start combined with natural ±1.5% breathing scale
    const popEnv = beatProgress < 0.08 ? Math.sin((beatProgress / 0.08) * Math.PI) * 0.045 : 0;
    this.torsoGroup.scale.set(1 + popEnv, breathScaleY - popEnv * 0.4, 1);

    // V4.5 Deterministic Natural Phase-Offset Eye Blink (2.6s–4.2s per character, 120ms close)
    const blinkPeriod = 2.6 + this.charPhaseHash * 1.6;
    const blinkCycle = (globalSec + this.charPhaseHash * 3.1) % blinkPeriod;
    const blinkClosed = blinkCycle > blinkPeriod - 0.125;

    // HARD RENDER-LEVEL LIP-SYNC GATE:
    // ONLY this character (`lipSync.activeLipSyncTargetId === this.dna.id` AND `mode === 'dialogue'`)
    // is allowed to animate its mouth! Everyone else (and 100% of narrator beats) stays CLOSED!
    const isThisCharSpeaking =
      lipSync.mode === 'dialogue' && lipSync.activeLipSyncTargetId === this.dna.id;
    const mouthShape: MouthShapeV2 = isThisCharSpeaking ? lipSync.mouthShape : 'closed';
    const mouthOpenness = isThisCharSpeaking ? lipSync.mouthOpenness : 0;

    this.redrawHead(pose, lookAtTarget, blinkClosed, mouthShape, mouthOpenness, appearance, globalSec);
  }

  private redrawHead(
    pose: CharacterPoseV2,
    lookAt: LookAtTarget,
    blinkClosed: boolean,
    mouthShape: MouthShapeV2,
    mouthOpenness: number,
    appearance?: StickyCharacterAppearance,
    globalSec = 0
  ): void {
    const effHair = appearance?.hairStyle || this.dna.hairStyle;
    const effHeadgear = appearance?.headgear || this.dna.headgear;
    const effFaceFx: FaceEffectV3 = appearance?.faceEffect || 'none';
    const customHairKey = appearance?.customHairSvg ? `${appearance.customHairSvg.length}:${appearance.customHairSvg.slice(0, 32)}` : '';
    const customAccKey = appearance?.customAccessorySvg ? `${appearance.customAccessorySvg.length}:${appearance.customAccessorySvg.slice(0, 32)}` : '';
    const openBucket = Math.round(mouthOpenness * 5);
    const dizzyTick = effFaceFx === 'dizzy_stars' ? Math.floor(globalSec * 10) : 0;
    const sig = `${pose}|${lookAt}|${blinkClosed ? 1 : 0}|${mouthShape}|${openBucket}|${effHair}|${effHeadgear}|${effFaceFx}|${customHairKey}|${customAccKey}|${dizzyTick}`;
    if (sig === this.lastHeadSignature) return;
    this.lastHeadSignature = sig;

    const ctx = this.headCtx;
    ctx.clearRect(0, 0, 512, 512);
    ctx.save();
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    const cx = 256;
    const cy = 278;
    const rx = this.dna.bodyBuild === 'stocky' ? 136 : 124;
    const ry = 144;
    const isPale = pose === 'terrified_pale' || effFaceFx === 'pale_shock';
    const isSweat =
      pose === 'shocked_sweat' ||
      pose === 'terrified_pale' ||
      pose === 'worried' ||
      effFaceFx === 'sweat_drop';
    const skinCol = isPale ? '#D6DFE8' : this.dna.skinTone;
    const rimCol = this.dna.rimLightColor || '#FFD08A';

    const customHairImg = appearance?.customHairSvg ? getCachedSvgImageSync(appearance.customHairSvg) : null;
    const customAccImg = appearance?.customAccessorySvg ? getCachedSvgImageSync(appearance.customAccessorySvg) : null;

    // Back hair / bun (skipped if customHairSvg completely overrides hair silhouette!)
    if (!customHairImg) {
      if (effHair === 'bun') {
        ctx.fillStyle = this.dna.hairColor;
        ctx.strokeStyle = INK;
        ctx.lineWidth = 11;
        ctx.beginPath();
        ctx.arc(cx, cy - ry - 14, 48, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      } else if (effHair === 'long' || effHair === 'braid') {
        ctx.fillStyle = this.dna.hairColor;
        ctx.strokeStyle = INK;
        ctx.lineWidth = 11;
        ctx.beginPath();
        ctx.roundRect(cx - rx - 20, cy - 90, (rx + 20) * 2, 265, 58);
        ctx.fill();
        ctx.stroke();
      }
    }

    // Ears
    ctx.fillStyle = skinCol;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 10;
    for (const sx of [-1, 1]) {
      ctx.beginPath();
      ctx.ellipse(cx + sx * (rx - 4), cy + 12, 24, 30, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // Head shape with soft radial painterly form shading + warm rim-light
    const headGrad = ctx.createRadialGradient(cx - 46, cy - 34, 18, cx, cy, rx * 1.55);
    headGrad.addColorStop(0.0, shade(skinCol, 1.08));
    headGrad.addColorStop(0.65, skinCol);
    headGrad.addColorStop(1.0, shade(skinCol, 0.80));
    ctx.fillStyle = headGrad;
    ctx.beginPath();
    ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();

    // Rim-light kiss on left cheek
    ctx.save();
    ctx.clip();
    ctx.strokeStyle = rimCol;
    ctx.globalAlpha = 0.55;
    ctx.lineWidth = 14;
    ctx.beginPath();
    ctx.ellipse(cx + 8, cy, rx, ry, 0, Math.PI * 0.7, Math.PI * 1.32);
    ctx.stroke();

    // Subtle stubble shadow on jaw if facialHair === 'stubble'
    if (this.dna.facialHair === 'stubble') {
      ctx.fillStyle = 'rgba(42, 34, 38, 0.16)';
      ctx.fillRect(cx - rx, cy + 56, rx * 2, 100);
    }
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 11;
    ctx.beginPath();
    ctx.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();

    // Front hair crown (OR dynamic V3 `customHairSvg` for infinite progressive haircuts / transformations!)
    if (customHairImg) {
      ctx.drawImage(customHairImg, cx - rx - 38, cy - ry - 54, (rx + 38) * 2, (ry + 18) * 1.45);
    } else if (effHair !== 'bald' && effHair !== 'custom_svg') {
      ctx.fillStyle = this.dna.hairColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.arc(cx, cy - 18, rx + 4, Math.PI * 1.04, Math.PI * 1.96);
      if (effHair === 'messy') {
        ctx.quadraticCurveTo(cx + 62, cy - 54, cx + 26, cy - 86);
        ctx.quadraticCurveTo(cx - 8, cy - 52, cx - 38, cy - 88);
        ctx.quadraticCurveTo(cx - 72, cy - 56, cx - rx - 2, cy - 30);
      } else {
        ctx.quadraticCurveTo(cx + 42, cy - 68, cx, cy - 92);
        ctx.quadraticCurveTo(cx - 46, cy - 68, cx - rx - 2, cy - 30);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // V4 High-Contrast Headgear (incl. 4 authentic Vietnamese historical hats clearly readable on ANY backdrop!)
    if (effHeadgear === 'conical_soldier_hat') {
      // Nón chóp lính phong kiến: dark lacquered cone + gold trim rim + bright red top tassel!
      ctx.save();
      ctx.strokeStyle = '#FFF5D6';
      ctx.lineWidth = 14;
      ctx.beginPath();
      ctx.moveTo(cx, cy - 208);
      ctx.lineTo(cx + rx * 1.18, cy - 72);
      ctx.quadraticCurveTo(cx, cy - 48, cx - rx * 1.18, cy - 72);
      ctx.closePath();
      ctx.stroke();

      ctx.fillStyle = '#3B2C24';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 9;
      ctx.fill();
      ctx.stroke();

      // Gold rim band + red finial spire
      ctx.strokeStyle = '#F2C14E';
      ctx.lineWidth = 11;
      ctx.beginPath();
      ctx.moveTo(cx - rx * 1.1, cy - 75);
      ctx.quadraticCurveTo(cx, cy - 52, cx + rx * 1.1, cy - 75);
      ctx.stroke();

      ctx.fillStyle = '#D93829';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(cx, cy - 234);
      ctx.lineTo(cx + 18, cy - 196);
      ctx.lineTo(cx - 18, cy - 196);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    } else if (effHeadgear === 'mandarin_hat') {
      // Mũ cánh chuồn quan triều đình: black gauze dome + horizontal wing-fins + bright gold crest & rim!
      ctx.save();
      // Subtle light contrast halo behind dark hat so it NEVER melts into dark halls
      ctx.strokeStyle = 'rgba(255, 240, 200, 0.72)';
      ctx.lineWidth = 12;
      ctx.beginPath();
      ctx.ellipse(cx - rx * 1.18, cy - 118, 52, 16, -0.14, 0, Math.PI * 2);
      ctx.ellipse(cx + rx * 1.18, cy - 118, 52, 16, 0.14, 0, Math.PI * 2);
      ctx.stroke();

      ctx.fillStyle = '#24232E';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 8;
      // Wing fins (cánh chuồn)
      for (const sgn of [-1, 1]) {
        ctx.beginPath();
        ctx.ellipse(cx + sgn * rx * 1.18, cy - 118, 52, 16, sgn * 0.14, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
      // Crown dome
      ctx.beginPath();
      ctx.roundRect(cx - rx * 0.86, cy - 188, rx * 1.72, 114, 34);
      ctx.fill();
      ctx.stroke();
      // Gold imperial brow band + jade emblem
      ctx.fillStyle = '#F2C14E';
      ctx.fillRect(cx - rx * 0.86, cy - 94, rx * 1.72, 22);
      ctx.strokeRect(cx - rx * 0.86, cy - 94, rx * 1.72, 22);
      ctx.fillStyle = '#34D399';
      ctx.beginPath();
      ctx.arc(cx, cy - 128, 16, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    } else if (effHeadgear === 'conical_leaf_hat') {
      // Nón lá dân gian: woven cream-straw conical leaf hat with radial ribs & chin strap!
      ctx.save();
      ctx.fillStyle = '#F4DFA8';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(cx, cy - 216);
      ctx.lineTo(cx + rx * 1.32, cy - 66);
      ctx.quadraticCurveTo(cx, cy - 36, cx - rx * 1.32, cy - 66);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Delicate woven leaf ribs
      ctx.strokeStyle = 'rgba(138, 102, 48, 0.55)';
      ctx.lineWidth = 4;
      for (const f of [-0.65, -0.32, 0, 0.32, 0.65]) {
        ctx.beginPath();
        ctx.moveTo(cx, cy - 208);
        ctx.lineTo(cx + rx * 1.2 * f, cy - 58);
        ctx.stroke();
      }
      // Soft pink/brown silk chin ribbon
      ctx.strokeStyle = '#9E4B46';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(cx - rx * 0.72, cy - 58);
      ctx.quadraticCurveTo(cx, cy + 165, cx + rx * 0.72, cy - 58);
      ctx.stroke();
      ctx.restore();
    } else if (effHeadgear === 'royal_crown') {
      // Mũ miện chúa/vua: radiant golden crown with crimson velvet cap & gems
      ctx.save();
      ctx.fillStyle = '#B82626';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.arc(cx, cy - 92, rx * 0.82, Math.PI, 0);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#F7C948';
      ctx.beginPath();
      ctx.moveTo(cx - rx * 0.92, cy - 72);
      ctx.lineTo(cx - rx * 0.96, cy - 164);
      ctx.lineTo(cx - rx * 0.44, cy - 122);
      ctx.lineTo(cx, cy - 196);
      ctx.lineTo(cx + rx * 0.44, cy - 122);
      ctx.lineTo(cx + rx * 0.96, cy - 164);
      ctx.lineTo(cx + rx * 0.92, cy - 72);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#EF4444';
      ctx.beginPath();
      ctx.arc(cx, cy - 108, 14, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    } else if (effHeadgear === 'bowler_hat') {
      // V4.1 TRUE CLASSIC BOWLER HAT (Mũ quả dưa cổ điển — charcoal/black dome, narrow curled upturned side brims, thin satin ribbon!)
      ctx.save();
      // Subtle rim contrast halo so classic dark bowler hat pops even against dark interiors
      ctx.strokeStyle = 'rgba(255, 244, 214, 0.48)';
      ctx.lineWidth = 12;
      ctx.beginPath();
      ctx.ellipse(cx, cy - 118, rx * 0.84, 72, 0, Math.PI, 0);
      ctx.stroke();

      // Rounded classic charcoal/black bowler dome
      const domeGrad = ctx.createLinearGradient(cx - rx * 0.8, cy - 190, cx + rx * 0.8, cy - 72);
      domeGrad.addColorStop(0.0, '#3C404C');
      domeGrad.addColorStop(0.45, '#22242C');
      domeGrad.addColorStop(1.0, '#14151B');
      ctx.fillStyle = domeGrad;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(cx - rx * 0.86, cy - 78);
      ctx.bezierCurveTo(cx - rx * 0.90, cy - 196, cx + rx * 0.90, cy - 196, cx + rx * 0.86, cy - 78);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Subtle glossy top-left highlight curve on bowler crown
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.24)';
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.arc(cx - 18, cy - 122, rx * 0.56, Math.PI * 1.15, Math.PI * 1.58);
      ctx.stroke();

      // Sleek thin ribbon band at base of crown
      ctx.fillStyle = '#525866';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.roundRect(cx - rx * 0.85, cy - 96, rx * 1.70, 20, 6);
      ctx.fill();
      ctx.stroke();

      // Classic narrow bowler brim curling softly upward at both left & right sides
      ctx.fillStyle = '#1D1F26';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(cx - rx * 1.16, cy - 88);
      ctx.quadraticCurveTo(cx - rx * 1.02, cy - 58, cx, cy - 60);
      ctx.quadraticCurveTo(cx + rx * 1.02, cy - 58, cx + rx * 1.16, cy - 88);
      ctx.quadraticCurveTo(cx + rx * 0.92, cy - 72, cx, cy - 74);
      ctx.quadraticCurveTo(cx - rx * 0.92, cy - 72, cx - rx * 1.16, cy - 88);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    } else if (effHeadgear === 'cap' || effHeadgear === 'pith_helmet') {
      // V6 Cap Color Sync: ALWAYS matches character's `primaryColor` / `outfitTint` (e.g. dark navy police cap)
      // with a darker shaded visor brim + small centered badge emblem in `accentColor` (NEVER hardcoded yellow!)
      const capMainColor =
        effHeadgear === 'pith_helmet' ? '#D9C89E' : appearance?.outfitTint || this.dna.primaryColor || '#24344D';
      const capVisorColor = effHeadgear === 'pith_helmet' ? '#C7B484' : shade(capMainColor, 0.72);
      ctx.fillStyle = capMainColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, cy - 72, rx * 0.94, Math.PI, 0);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Visor / brim
      ctx.fillStyle = capVisorColor;
      ctx.beginPath();
      ctx.ellipse(cx + (effHeadgear === 'cap' ? 28 : 0), cy - 68, rx * 1.08, 19, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Small crisp forehead badge/emblem in `accentColor` on `cap`
      if (effHeadgear === 'cap') {
        ctx.fillStyle = this.dna.accentColor || '#F2C14E';
        ctx.strokeStyle = INK;
        ctx.lineWidth = 4.5;
        ctx.beginPath();
        ctx.arc(cx + 4, cy - 112, 16, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    } else if (effHeadgear === 'crown_turban') {
      ctx.fillStyle = this.dna.accentColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.roundRect(cx - rx * 0.92, cy - 148, rx * 1.84, 72, 26);
      ctx.fill();
      ctx.stroke();
    }

    // V4 EXPRESSIVE 8-PRESET CARTOON EYES (ZERO lifeless concentric circles!)
    const eyeY = cy - 6;
    const eyeOffX = 46;
    const gazeX = lookAt === 'left' ? -8 : lookAt === 'right' || lookAt === 'speaker' ? 8 : lookAt === 'prop' ? 5 : 0;
    const gazeY = lookAt === 'down' || lookAt === 'prop' ? 5 : lookAt === 'up' ? -5 : 0;
    const isHappyPose = pose === 'happy' || pose === 'proud' || pose === 'celebrating';
    const isShockPose = pose === 'shocked_sweat' || pose === 'terrified_pale';
    const isAngryPose = pose === 'angry' || pose === 'furious_purple_steam' || effFaceFx === 'angry_vein';
    const isSmugPose = pose === 'smug';
    const isWorriedPose = pose === 'worried';

    for (const sgn of [-1, 1]) {
      const ex = cx + sgn * eyeOffX;

      if (blinkClosed) {
        ctx.strokeStyle = INK;
        ctx.lineWidth = 8.5;
        ctx.beginPath();
        ctx.moveTo(ex - 22, eyeY + 2);
        ctx.quadraticCurveTo(ex, eyeY + 12, ex + 22, eyeY + 2);
        ctx.stroke();
      } else if (isHappyPose) {
        // Joyful curved arch eyes `^ ^`!
        ctx.strokeStyle = INK;
        ctx.lineWidth = 9.5;
        ctx.beginPath();
        ctx.moveTo(ex - 24, eyeY + 10);
        ctx.quadraticCurveTo(ex, eyeY - 22, ex + 24, eyeY + 10);
        ctx.stroke();
      } else if (isShockPose) {
        // Wide cartoon white sclera + tiny trembling pinpoint pupil!
        const jitterX = Math.sin(globalSec * 42 + sgn) * 2.2;
        const jitterY = Math.cos(globalSec * 38 + sgn) * 1.8;
        ctx.fillStyle = '#FFFDF8';
        ctx.strokeStyle = INK;
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.ellipse(ex, eyeY, 26, 31, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = INK;
        ctx.beginPath();
        ctx.arc(ex + gazeX * 0.5 + jitterX, eyeY + gazeY * 0.5 + jitterY, 7.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(ex + gazeX * 0.5 + jitterX - 2.5, eyeY + gazeY * 0.5 + jitterY - 2.5, 2.5, 0, Math.PI * 2);
        ctx.fill();
      } else if (isSmugPose) {
        // Half-lidded cocky eyes with slanted lid cut!
        ctx.fillStyle = '#FFFDF8';
        ctx.strokeStyle = INK;
        ctx.lineWidth = 7.5;
        ctx.beginPath();
        ctx.ellipse(ex, eyeY + 4, 23, 18, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.save();
        ctx.clip();
        ctx.fillStyle = INK;
        ctx.beginPath();
        ctx.arc(ex + gazeX + 3, eyeY + 5, 11, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(ex + gazeX, eyeY + 1, 3.6, 0, Math.PI * 2);
        ctx.fill();
        // Slanted heavy upper eyelid mask
        ctx.fillStyle = skinCol;
        ctx.fillRect(ex - 28, eyeY - 24, 56, 22);
        ctx.restore();
        ctx.beginPath();
        ctx.ellipse(ex, eyeY + 4, 23, 18, 0, 0, Math.PI * 2);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(ex - 25, eyeY - 2);
        ctx.lineTo(ex + 25, eyeY + 1);
        ctx.stroke();
      } else if (isAngryPose) {
        // Fierce narrowed eyes under sharp V-angle lids!
        ctx.fillStyle = '#FFFDF8';
        ctx.strokeStyle = INK;
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.ellipse(ex, eyeY + 2, 22, 20, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.save();
        ctx.clip();
        ctx.fillStyle = INK;
        ctx.beginPath();
        ctx.arc(ex + gazeX, eyeY + 4, 10.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(ex + gazeX - 3, eyeY + 1, 3.4, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
        ctx.stroke();
      } else {
        // `neutral` / `explaining` / `worried` / `thinking` / `pointing`:
        // Charming clean cartoon oval-dot eyes (expressive & friendly — NEVER staring concentric bullseyes!)
        const dotRx = isWorriedPose ? 12.5 : 13.5;
        const dotRy = isWorriedPose ? 16.5 : 18.5;
        ctx.fillStyle = '#1E181B';
        ctx.beginPath();
        ctx.ellipse(ex + gazeX * 0.75, eyeY + gazeY * 0.75, dotRx, dotRy, 0, 0, Math.PI * 2);
        ctx.fill();
        // Crisp tiny cartoon sparkle catchlight
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(ex + gazeX * 0.75 - 4.2, eyeY + gazeY * 0.75 - 6.2, 4.6, 0, Math.PI * 2);
        ctx.fill();
      }

      // Expressive Eyebrows matched to all 8 emotional presets
      ctx.strokeStyle = this.dna.hairColor === '#C8CCD4' ? '#8E93A0' : INK;
      ctx.lineWidth = 9.5;
      ctx.beginPath();
      if (isAngryPose) {
        // Sharp furious V-brows pointing down toward center
        ctx.moveTo(ex - sgn * 26, eyeY - 22);
        ctx.lineTo(ex + sgn * 26, eyeY - 46);
      } else if (isWorriedPose || pose === 'terrified_pale') {
        // Droopy inverted-V `八` brows
        ctx.moveTo(ex - sgn * 24, eyeY - 46);
        ctx.quadraticCurveTo(ex, eyeY - 44, ex + sgn * 26, eyeY - 28);
      } else if (isSmugPose || pose === 'thinking') {
        const tilt = sgn < 0 ? -34 : -50;
        ctx.moveTo(ex - 24, eyeY + tilt);
        ctx.quadraticCurveTo(ex, eyeY + tilt - 8, ex + 24, eyeY + tilt + 3);
      } else if (isHappyPose) {
        ctx.moveTo(ex - 22, eyeY - 34);
        ctx.quadraticCurveTo(ex, eyeY - 48, ex + 22, eyeY - 34);
      } else {
        ctx.moveTo(ex - 22, eyeY - 34);
        ctx.quadraticCurveTo(ex, eyeY - 42, ex + 22, eyeY - 34);
      }
      ctx.stroke();
    }

    // Optional Glasses
    if (effHeadgear === 'glasses') {
      ctx.strokeStyle = INK;
      ctx.lineWidth = 7;
      for (const sgn of [-1, 1]) {
        ctx.beginPath();
        ctx.arc(cx + sgn * eyeOffX, eyeY, 35, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.beginPath();
      ctx.moveTo(cx - eyeOffX + 35, eyeY);
      ctx.lineTo(cx + eyeOffX - 35, eyeY);
      ctx.stroke();
    }

    // Stylized Rick Clips Nose
    ctx.strokeStyle = INK;
    ctx.lineWidth = 7.5;
    ctx.beginPath();
    ctx.moveTo(cx + 2, eyeY + 12);
    ctx.quadraticCurveTo(cx + 16, eyeY + 42, cx - 4, eyeY + 48);
    ctx.stroke();

    // Mustache / Beard
    if (this.dna.facialHair === 'mustache') {
      ctx.fillStyle = this.dna.hairColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.ellipse(cx - 24, eyeY + 66, 30, 13, -0.15, 0, Math.PI * 2);
      ctx.ellipse(cx + 24, eyeY + 66, 30, 13, 0.15, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // MOUTH RENDERING (STRICTLY CLOSED/STATIC when `mouthShape === 'closed'` -> 100% locked during Narrator VO!)
    const mouthY = cy + 76;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 8.5;
    if (mouthShape === 'closed') {
      if (isShockPose) {
        // Static expressive shock O / trembling wavy mouth (still frozen when not dialogue!)
        if (pose === 'terrified_pale') {
          ctx.beginPath();
          ctx.moveTo(cx - 28, mouthY + 8);
          ctx.quadraticCurveTo(cx - 12, mouthY - 8, cx, mouthY + 4);
          ctx.quadraticCurveTo(cx + 12, mouthY - 8, cx + 28, mouthY + 8);
          ctx.stroke();
        } else {
          ctx.fillStyle = '#3B1822';
          ctx.beginPath();
          ctx.ellipse(cx, mouthY + 4, 17, 21, 0, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        }
      } else if (isHappyPose) {
        // Bright friendly cartoon smile
        ctx.fillStyle = '#FFFDF8';
        ctx.beginPath();
        ctx.moveTo(cx - 32, mouthY - 4);
        ctx.quadraticCurveTo(cx, mouthY + 34, cx + 32, mouthY - 4);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else if (isWorriedPose) {
        ctx.beginPath();
        ctx.moveTo(cx - 26, mouthY + 12);
        ctx.quadraticCurveTo(cx, mouthY - 6, cx + 26, mouthY + 12);
        ctx.stroke();
      } else if (isAngryPose) {
        ctx.beginPath();
        ctx.moveTo(cx - 26, mouthY + 10);
        ctx.quadraticCurveTo(cx, mouthY - 4, cx + 26, mouthY + 10);
        ctx.stroke();
      } else if (isSmugPose) {
        ctx.beginPath();
        ctx.moveTo(cx - 22, mouthY + 4);
        ctx.quadraticCurveTo(cx + 8, mouthY + 12, cx + 30, mouthY - 8);
        ctx.stroke();
      } else {
        // Warm subtle friendly smile for `neutral` / `explaining`
        ctx.beginPath();
        ctx.moveTo(cx - 22, mouthY);
        ctx.quadraticCurveTo(cx, mouthY + 12, cx + 22, mouthY);
        ctx.stroke();
      }
    } else if (mouthShape === 'tense_m') {
      ctx.beginPath();
      ctx.moveTo(cx - 30, mouthY);
      ctx.lineTo(cx + 30, mouthY);
      ctx.stroke();
    } else if (mouthShape === 'small_o') {
      const r = 15 + mouthOpenness * 10;
      ctx.fillStyle = '#3B1822';
      ctx.beginPath();
      ctx.ellipse(cx, mouthY + 2, r * 0.85, r, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (mouthShape === 'teeth_e') {
      const h = 14 + mouthOpenness * 14;
      ctx.fillStyle = '#FFFDF8';
      ctx.beginPath();
      ctx.roundRect(cx - 34, mouthY - h * 0.5, 68, h, 10);
      ctx.fill();
      ctx.stroke();
    } else {
      // wide_a (expressive open speaking mouth with tongue highlight!)
      const h = 20 + mouthOpenness * 22;
      ctx.fillStyle = '#3B1822';
      ctx.beginPath();
      ctx.ellipse(cx, mouthY + 4, 32, h, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.save();
      ctx.clip();
      ctx.fillStyle = '#D9646A';
      ctx.beginPath();
      ctx.ellipse(cx, mouthY + h * 0.72, 24, 14, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
      ctx.stroke();
    }

    // Engine V3 Face Effects (`sweat_drop`, `tear_drop`, `pale_shock`, `angry_vein`, `blush`, `dizzy_stars`, `smudge_dirt`)
    if (isSweat) {
      ctx.fillStyle = '#8FE0FF';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 6.5;
      ctx.beginPath();
      ctx.moveTo(cx + rx - 14, cy - 58);
      ctx.quadraticCurveTo(cx + rx + 12, cy - 12, cx + rx - 14, cy - 6);
      ctx.quadraticCurveTo(cx + rx - 34, cy - 12, cx + rx - 14, cy - 58);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
    if (effFaceFx === 'tear_drop') {
      ctx.fillStyle = '#7FD8FF';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5;
      for (const sgn of [-1, 1]) {
        const tx = cx + sgn * 56;
        ctx.beginPath();
        ctx.moveTo(tx, eyeY + 26);
        ctx.quadraticCurveTo(tx + 14, eyeY + 52, tx, eyeY + 58);
        ctx.quadraticCurveTo(tx - 14, eyeY + 52, tx, eyeY + 26);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    } else if (effFaceFx === 'pale_shock') {
      ctx.strokeStyle = 'rgba(42, 62, 118, 0.55)';
      ctx.lineWidth = 6;
      for (let lx = cx - 72; lx <= cx + 72; lx += 24) {
        ctx.beginPath();
        ctx.moveTo(lx, cy - 124);
        ctx.lineTo(lx, cy - 68);
        ctx.stroke();
      }
    } else if (effFaceFx === 'angry_vein' || isAngryPose) {
      const vx = cx + 78;
      const vy = cy - 72;
      ctx.strokeStyle = '#E63946';
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.moveTo(vx - 16, vy - 8);
      ctx.quadraticCurveTo(vx - 4, vy - 4, vx - 8, vy - 18);
      ctx.moveTo(vx + 16, vy - 8);
      ctx.quadraticCurveTo(vx + 4, vy - 4, vx + 8, vy - 18);
      ctx.moveTo(vx - 16, vy + 8);
      ctx.quadraticCurveTo(vx - 4, vy + 4, vx - 8, vy + 18);
      ctx.moveTo(vx + 16, vy + 8);
      ctx.quadraticCurveTo(vx + 4, vy + 4, vx + 8, vy + 18);
      ctx.stroke();
    } else if (effFaceFx === 'blush') {
      ctx.fillStyle = 'rgba(244, 114, 134, 0.45)';
      for (const sgn of [-1, 1]) {
        ctx.beginPath();
        ctx.ellipse(cx + sgn * 66, eyeY + 42, 28, 14, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (effFaceFx === 'smudge_dirt') {
      ctx.fillStyle = 'rgba(54, 44, 38, 0.55)';
      ctx.beginPath();
      ctx.ellipse(cx - 58, eyeY + 46, 26, 12, -0.25, 0, Math.PI * 2);
      ctx.ellipse(cx + 42, eyeY - 48, 22, 9, 0.2, 0, Math.PI * 2);
      ctx.fill();
    } else if (effFaceFx === 'dizzy_stars') {
      for (let s = 0; s < 3; s++) {
        const ang = globalSec * 3.6 + (s * Math.PI * 2) / 3;
        const sx = cx + Math.cos(ang) * 95;
        const sy = cy - ry - 18 + Math.sin(ang) * 16;
        ctx.fillStyle = '#FFD166';
        ctx.strokeStyle = INK;
        ctx.lineWidth = 5;
        ctx.beginPath();
        for (let k = 0; k < 10; k++) {
          const rr = k % 2 === 0 ? 18 : 8;
          const aa = (k * Math.PI) / 5 - Math.PI / 2;
          const px = sx + Math.cos(aa) * rr;
          const py = sy + Math.sin(aa) * rr;
          if (k === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    }

    // Optional V3 Custom Accessory SVG (`customAccessorySvg` — crown, bandage, pot, mask, headphones...)
    if (customAccImg) {
      ctx.drawImage(customAccImg, cx - 120, cy - ry - 60, 240, 220);
    }

    ctx.restore();
    this.headTexture.needsUpdate = true;
  }

  public dispose(): void {
    for (const g of this.geometries) g.dispose();
    for (const m of this.materials) m.dispose();
    for (const t of this.textures) t.dispose();
    this.rootGroup.parent?.remove(this.rootGroup);
  }
}
