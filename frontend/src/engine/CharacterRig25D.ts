import * as THREE from 'three';
import type {
  CastMemberV2,
  CharacterActionV2,
  CharacterPoseV2,
  LookAtTarget,
} from '../schema/storyboardV2';
import type { FrameLipSyncState, MouthShapeV2 } from './AudioSyncManager';
import { rasterizeSvgToCanvasTexture } from '../engine25d/propBuilder';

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
  // behind car dashboards, altar tables, judge benches, and balcony railings!
  const mat = new THREE.MeshLambertMaterial({
    map: tex,
    alphaTest: 0.45,
    transparent: false,
    depthTest: true,
    depthWrite: true,
    side: THREE.DoubleSide,
    emissive: new THREE.Color(0xffffff),
    emissiveMap: tex,
    emissiveIntensity: 0.36,
    fog: true,
  });
  materials.push(mat);
  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  return { mesh, texture: tex };
}

function drawTorsoCanvas(dna: CastMemberV2): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = 384;
  c.height = 448;
  const ctx = c.getContext('2d')!;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const cx = 192;
  const wScale = dna.bodyBuild === 'stocky' ? 1.18 : dna.bodyBuild === 'slim' ? 0.88 : 1.0;
  const tw = Math.round(92 * wScale);
  const topY = 48;
  const botY = 396;
  const baseCol = dna.outfitStyle === 'lab_coat' ? '#ECF2F8' : dna.primaryColor;
  const rimCol = dna.rimLightColor || '#FFD08A';

  // Neck stub so neck pivot connects cleanly without seam!
  ctx.fillStyle = dna.skinTone;
  ctx.strokeStyle = INK;
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.roundRect(cx - 28, 6, 56, 62, 16);
  ctx.fill();
  ctx.stroke();

  // Sloped organic Rick Clips torso contour
  const traceTorso = () => {
    ctx.beginPath();
    ctx.moveTo(cx - 42, topY);
    ctx.quadraticCurveTo(cx - tw * 0.94, topY + 12, cx - tw, topY + 54);
    ctx.quadraticCurveTo(cx - tw * 1.04, 230, cx - tw * 0.88, botY - 14);
    ctx.quadraticCurveTo(cx, botY + 16, cx + tw * 0.88, botY - 14);
    ctx.quadraticCurveTo(cx + tw * 1.04, 230, cx + tw, topY + 54);
    ctx.quadraticCurveTo(cx + tw * 0.94, topY + 12, cx + 42, topY);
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

  // Crisp outer ink outline
  ctx.strokeStyle = INK;
  ctx.lineWidth = 10;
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
  const w = isLeg ? 34 : 26;
  const topY = 38;
  const botY = isLeg ? 218 : 196;

  // Rounded overlapping joint cap at pivot (topY) so shoulder/hip/elbow NEVER splits during rotation!
  const g = ctx.createLinearGradient(cx - w, topY, cx + w, topY);
  g.addColorStop(0.0, shade(fillColor, 1.12));
  g.addColorStop(0.6, fillColor);
  g.addColorStop(1.0, shade(fillColor, 0.72));

  ctx.fillStyle = g;
  ctx.strokeStyle = INK;
  ctx.lineWidth = 10;
  ctx.beginPath();
  ctx.roundRect(cx - w, topY - w * 0.65, w * 2, botY - topY + w * 0.85, w);
  ctx.fill();
  ctx.stroke();

  if (isLeg) {
    // Rounded leather shoe/boot grounded cleanly at bottom
    ctx.fillStyle = tipColor;
    ctx.beginPath();
    ctx.ellipse(cx + 8, botY + 26, w * 1.15, 24, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (isForearmWithHand) {
    // Cuff + expressive cartoon hand
    ctx.fillStyle = tipColor;
    ctx.beginPath();
    ctx.roundRect(cx - w + 2, botY - 12, (w - 2) * 2, 22, 8);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = skinTone;
    ctx.beginPath();
    ctx.ellipse(cx, botY + 28, 25, 24, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  return c;
}

function drawPelvisBlockCanvas(trouserCol: string): HTMLCanvasElement {
  const c = document.createElement('canvas');
  c.width = 256;
  c.height = 160;
  const ctx = c.getContext('2d')!;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const g = ctx.createLinearGradient(34, 20, 222, 130);
  g.addColorStop(0, shade(trouserCol, 1.08));
  g.addColorStop(0.6, trouserCol);
  g.addColorStop(1, shade(trouserCol, 0.8));
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.roundRect(36, 16, 184, 122, 34);
  ctx.fill();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 10;
  ctx.stroke();
  // Subtle belt line
  ctx.fillStyle = '#241D20';
  ctx.fillRect(42, 24, 172, 20);
  return c;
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
  private pelvisMesh: THREE.Mesh | null = null;
  private hangingPropPivot: THREE.Group | null = null;
  private customPropMat: THREE.MeshStandardMaterial | null = null;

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

    // Scale height subtly by bodyBuild
    const hScale = dna.bodyBuild === 'tall' ? 1.07 : dna.bodyBuild === 'slim' ? 0.96 : 1.0;
    this.rootGroup.scale.setScalar(hScale);

    this.pelvisGroup.position.set(0, 0.72, 0);
    this.rootGroup.add(this.pelvisGroup);

    // 1. Overlapping Pelvis/Hip Block + Articulated Legs (ZERO detached floating leg gap in ANY pose!)
    const trouserCol =
      dna.outfitStyle === 'traditional_ao_ba_ba'
        ? '#26232C'
        : dna.outfitStyle === 'modern_suit' || dna.outfitStyle === 'sailor_uniform'
          ? shade(dna.primaryColor, 0.76)
          : dna.outfitStyle === 'historical_tunic'
            ? shade(dna.secondaryColor, 0.72)
            : '#3D4250';

    const pelvisCanvas = drawPelvisBlockCanvas(trouserCol);
    const pelvisBuilt = createBodyPartMesh(pelvisCanvas, 0.48, 0.28, 0, -0.02, -0.008, this.geometries, this.materials, this.textures);
    this.pelvisMesh = pelvisBuilt.mesh;
    this.pelvisGroup.add(this.pelvisMesh);

    const leftLegCanvas = drawLimbSegmentCanvas(trouserCol, '#2E2324', true, false, dna.skinTone);
    const rightLegCanvas = drawLimbSegmentCanvas(shade(trouserCol, 0.92), '#2E2324', true, false, dna.skinTone);

    this.leftHipPivot.position.set(-0.125, -0.02, -0.015);
    this.rightHipPivot.position.set(0.125, -0.02, -0.015);
    this.pelvisGroup.add(this.leftHipPivot, this.rightHipPivot);

    // Leg top overlaps cleanly INTO the pelvis block (+0.07 above hip pivot!) so 0px gap ever opens!
    const lLeg = createBodyPartMesh(leftLegCanvas, 0.34, 0.76, 0, -0.27, 0, this.geometries, this.materials, this.textures);
    const rLeg = createBodyPartMesh(rightLegCanvas, 0.34, 0.76, 0, -0.27, 0, this.geometries, this.materials, this.textures);
    this.leftHipPivot.add(lLeg.mesh);
    this.rightHipPivot.add(rLeg.mesh);

    // 2. Organic Torso (pivoted at waist y = 0, cleanly overlapping the top of the pelvis block!)
    this.torsoGroup.position.set(0, 0.0, 0);
    this.pelvisGroup.add(this.torsoGroup);
    const torsoCanvas = drawTorsoCanvas(dna);
    const torsoMesh = createBodyPartMesh(torsoCanvas, 0.68, 0.76, 0, 0.32, 0, this.geometries, this.materials, this.textures);
    this.torsoGroup.add(torsoMesh.mesh);

    // 3. Articulated 2-Joint Arms (Shoulder Pivot -> Upper Arm -> Elbow Pivot -> Forearm & Hand!)
    const sleeveCol = dna.outfitStyle === 'lab_coat' ? '#ECF2F8' : dna.outfitStyle === 'worker_vest' ? dna.secondaryColor : dna.primaryColor;
    const upperArmCanvas = drawLimbSegmentCanvas(sleeveCol, dna.secondaryColor, false, false, dna.skinTone);
    const forearmCanvas = drawLimbSegmentCanvas(sleeveCol, dna.secondaryColor, false, true, dna.skinTone);

    const shoulderX = dna.bodyBuild === 'stocky' ? 0.195 : 0.165;
    this.leftShoulderPivot.position.set(-shoulderX, 0.535, 0.014);
    this.rightShoulderPivot.position.set(shoulderX, 0.535, 0.014);
    this.torsoGroup.add(this.leftShoulderPivot, this.rightShoulderPivot);

    const lUpper = createBodyPartMesh(upperArmCanvas, 0.23, 0.34, 0, -0.105, 0, this.geometries, this.materials, this.textures);
    this.leftShoulderPivot.add(lUpper.mesh);
    this.leftElbowPivot.position.set(0, -0.19, 0.006);
    this.leftShoulderPivot.add(this.leftElbowPivot);
    const lFore = createBodyPartMesh(forearmCanvas, 0.23, 0.36, 0, -0.115, 0, this.geometries, this.materials, this.textures);
    this.leftElbowPivot.add(lFore.mesh);

    const rUpper = createBodyPartMesh(upperArmCanvas, 0.23, 0.34, 0, -0.105, 0, this.geometries, this.materials, this.textures);
    this.rightShoulderPivot.add(rUpper.mesh);
    this.rightElbowPivot.position.set(0, -0.19, 0.006);
    this.rightShoulderPivot.add(this.rightElbowPivot);
    const rFore = createBodyPartMesh(forearmCanvas, 0.23, 0.36, 0, -0.115, 0, this.geometries, this.materials, this.textures);
    this.rightElbowPivot.add(rFore.mesh);

    // Gravity-aligned handheld lantern (ALWAYS hangs vertically straight down, NEVER sideways!)
    if (dna.heldProp === 'lantern') {
      const hangPivot = new THREE.Group();
      hangPivot.position.set(0, -0.25, 0.055);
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
      flGroup.position.set(0, -0.25, 0.06);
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

    // Optional custom SVG prop attached cleanly to character hand/chest (`customPropSvg`)
    if (dna.customPropSvg) {
      const pGeo = new THREE.PlaneGeometry(0.38, 0.38);
      const pMat = new THREE.MeshStandardMaterial({
        transparent: true,
        alphaTest: 0.15,
        roughness: 0.55,
        side: THREE.DoubleSide,
      });
      this.geometries.push(pGeo);
      this.materials.push(pMat);
      const pMesh = new THREE.Mesh(pGeo, pMat);
      if (dna.customPropAnchor === 'head') {
        pMesh.position.set(0, 0.55, 0.04);
        this.neckPivot.add(pMesh);
      } else {
        // Stethoscope drapes cleanly across upper chest/collar; other hand props mount on right hand
        if (dna.heldProp === 'stethoscope') {
          pMesh.position.set(0, 0.42, 0.032);
          this.torsoGroup.add(pMesh);
        } else {
          pMesh.position.set(0, -0.26, 0.04);
          this.rightElbowPivot.add(pMesh);
        }
      }
      this.customPropMat = pMat;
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

    // Initial neutral closed-mouth draw
    this.redrawHead('neutral', 'camera', false, 'closed', 0);
  }

  public async prepareCustomProp(): Promise<void> {
    if (!this.dna.customPropSvg || !this.customPropMat) return;
    const tex = await rasterizeSvgToCanvasTexture(this.dna.customPropSvg, { painterlyPass: false });
    if (tex) {
      this.textures.push(tex);
      this.customPropMat.map = tex;
      this.customPropMat.needsUpdate = true;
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
  }): void {
    const { action, pose, lookAtTarget, lipSync, globalSec, beatProgress, worldPos, facingYaw, cameraWorldPos, isSeatedAttached } = params;

    this.rootGroup.position.copy(worldPos);
    // Face softly toward camera on Y-axis so 2D face stays readable while respecting 3D depth!
    const dx = cameraWorldPos.x - worldPos.x;
    const dz = cameraWorldPos.z - worldPos.z;
    const camYaw = Math.atan2(dx, dz);
    this.rootGroup.rotation.y = isSeatedAttached ? facingYaw : camYaw + facingYaw * 0.25;

    // Hide legs cleanly below hip when physically seated inside a vehicle cabin (ZERO legs clipping through doors/windshield!)
    const hideLegs = Boolean(isSeatedAttached);
    this.leftHipPivot.visible = !hideLegs;
    this.rightHipPivot.visible = !hideLegs;
    if (this.pelvisMesh) this.pelvisMesh.visible = !hideLegs;

    // Reset all joint pivots deterministically (ZERO Math.random(), ZERO robotic whole-body sine wobble!)
    this.pelvisGroup.position.set(0, isSeatedAttached ? 0.36 : 0.72, 0);
    this.torsoGroup.rotation.set(0, 0, 0);
    this.neckPivot.rotation.set(0, 0, 0);
    this.leftHipPivot.rotation.set(0, 0, 0);
    this.rightHipPivot.rotation.set(0, 0, 0);
    this.leftShoulderPivot.rotation.set(0, 0, 0.12);
    this.leftElbowPivot.rotation.set(0, 0, -0.14);
    this.rightShoulderPivot.rotation.set(0, 0, -0.12);
    this.rightElbowPivot.rotation.set(0, 0, 0.14);

    // Subtle organic breathing chest lift
    const breath = Math.sin(globalSec * 2.1) * 0.008;
    this.torsoGroup.position.y = breath;

    // Articulated limb kinematics per `action`!
    if (action === 'walk') {
      const stride = Math.sin(globalSec * 7.2);
      this.leftHipPivot.rotation.z = stride * 0.26;
      this.rightHipPivot.rotation.z = -stride * 0.26;
      this.pelvisGroup.position.y += Math.abs(Math.cos(globalSec * 7.2)) * 0.035;
      this.leftShoulderPivot.rotation.z = 0.15 - stride * 0.32;
      this.rightShoulderPivot.rotation.z = -0.15 + stride * 0.32;
      this.leftElbowPivot.rotation.z = -0.32;
      this.rightElbowPivot.rotation.z = 0.32;
    } else if (action === 'drive' || isSeatedAttached) {
      // Natural 10-and-2 driving posture: BOTH arms reach forward onto the steering wheel rim (NEVER sticking sideways!)
      const steerTurn = Math.sin(globalSec * 2.6) * 0.07;
      this.leftShoulderPivot.rotation.set(-0.92, 0.16, 0.26 + steerTurn);
      this.leftElbowPivot.rotation.set(-0.42, 0, 0.18);
      this.rightShoulderPivot.rotation.set(-0.92, -0.16, -0.26 + steerTurn);
      this.rightElbowPivot.rotation.set(-0.42, 0, -0.18);
      this.torsoGroup.rotation.z = steerTurn * 0.18;
    } else if (action === 'point') {
      // Right arm points decisively outward; left arm rests naturally
      this.rightShoulderPivot.rotation.z = 1.25;
      this.rightElbowPivot.rotation.z = 0.12;
      this.leftShoulderPivot.rotation.z = 0.22;
      this.leftElbowPivot.rotation.z = -0.58;
    } else if (action === 'whisper') {
      // Leans gently sideways/forward whispering cautiously, hand raised near collar/mouth
      this.torsoGroup.rotation.z = -0.10;
      this.neckPivot.rotation.z = -0.06;
      this.rightShoulderPivot.rotation.z = 0.85;
      this.rightElbowPivot.rotation.z = 1.15;
      this.leftShoulderPivot.rotation.z = 0.24;
      this.leftElbowPivot.rotation.z = -0.68;
    } else if (action === 'startled') {
      // Quick dramatic horror recoil — left hand clutching chest/collar, right arm braced defensively!
      const jolt = Math.sin(Math.min(1, beatProgress * 3.2) * Math.PI) * 0.08;
      this.torsoGroup.rotation.z = 0.07 + jolt;
      this.leftShoulderPivot.rotation.z = -0.42;
      this.leftElbowPivot.rotation.z = -1.35;
      this.rightShoulderPivot.rotation.z = 0.55;
      this.rightElbowPivot.rotation.z = 0.82;
    } else if (action === 'clutch_lantern') {
      // Left arm holds warm lantern steady forward; right arm tense
      this.leftShoulderPivot.rotation.z = -0.32;
      this.leftElbowPivot.rotation.z = -0.78;
      this.rightShoulderPivot.rotation.z = -0.16;
      this.rightElbowPivot.rotation.z = 0.28;
    } else if (action === 'work_tool') {
      const workWave = Math.sin(globalSec * 6.5) * 0.28;
      this.rightShoulderPivot.rotation.z = 0.72 + workWave;
      this.rightElbowPivot.rotation.z = 0.65 - workWave * 0.5;
      this.leftShoulderPivot.rotation.z = -0.25;
      this.leftElbowPivot.rotation.z = -0.55;
    } else if (action === 'look_around') {
      this.neckPivot.rotation.z = Math.sin(globalSec * 1.9) * 0.08;
      this.rightShoulderPivot.rotation.z = 0.58;
      this.rightElbowPivot.rotation.z = 1.28; // Hand thoughtfully on chin
    }

    // Counter-rotate hanging lantern so it ALWAYS hangs straight down with gravity (NEVER sticking sideways!)
    if (this.hangingPropPivot) {
      const sway = Math.sin(globalSec * 2.8) * 0.04;
      this.hangingPropPivot.rotation.z =
        -(this.leftShoulderPivot.rotation.z + this.leftElbowPivot.rotation.z + this.torsoGroup.rotation.z) + sway;
    }

    // Subtle snappy 2-frame pop at beat start
    const popEnv = beatProgress < 0.08 ? Math.sin((beatProgress / 0.08) * Math.PI) * 0.045 : 0;
    this.torsoGroup.scale.set(1 + popEnv, 1 - popEnv * 0.6, 1);

    // Deterministic natural eye blink every ~3.4 seconds (120ms duration)
    const blinkCycle = (globalSec + this.dna.id.length * 0.73) % 3.4;
    const blinkClosed = blinkCycle > 3.26;

    // HARD RENDER-LEVEL LIP-SYNC GATE:
    // ONLY this character (`lipSync.activeLipSyncTargetId === this.dna.id` AND `mode === 'dialogue'`)
    // is allowed to animate its mouth! Everyone else (and 100% of narrator beats) stays CLOSED!
    const isThisCharSpeaking =
      lipSync.mode === 'dialogue' && lipSync.activeLipSyncTargetId === this.dna.id;
    const mouthShape: MouthShapeV2 = isThisCharSpeaking ? lipSync.mouthShape : 'closed';
    const mouthOpenness = isThisCharSpeaking ? lipSync.mouthOpenness : 0;

    this.redrawHead(pose, lookAtTarget, blinkClosed, mouthShape, mouthOpenness);
  }

  private redrawHead(
    pose: CharacterPoseV2,
    lookAt: LookAtTarget,
    blinkClosed: boolean,
    mouthShape: MouthShapeV2,
    mouthOpenness: number
  ): void {
    const openBucket = Math.round(mouthOpenness * 5);
    const sig = `${pose}|${lookAt}|${blinkClosed ? 1 : 0}|${mouthShape}|${openBucket}`;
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
    const isPale = pose === 'terrified_pale';
    const isSweat = pose === 'shocked_sweat' || pose === 'terrified_pale' || pose === 'worried';
    const skinCol = isPale ? '#DCE2E8' : this.dna.skinTone;
    const rimCol = this.dna.rimLightColor || '#FFD08A';

    // Back hair / bun
    if (this.dna.hairStyle === 'bun') {
      ctx.fillStyle = this.dna.hairColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 11;
      ctx.beginPath();
      ctx.arc(cx, cy - ry - 14, 48, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (this.dna.hairStyle === 'long' || this.dna.hairStyle === 'braid') {
      ctx.fillStyle = this.dna.hairColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 11;
      ctx.beginPath();
      ctx.roundRect(cx - rx - 20, cy - 90, (rx + 20) * 2, 265, 58);
      ctx.fill();
      ctx.stroke();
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

    // Front hair crown
    if (this.dna.hairStyle !== 'bald') {
      ctx.fillStyle = this.dna.hairColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.arc(cx, cy - 18, rx + 4, Math.PI * 1.04, Math.PI * 1.96);
      ctx.quadraticCurveTo(cx + 42, cy - 68, cx, cy - 92);
      ctx.quadraticCurveTo(cx - 46, cy - 68, cx - rx - 2, cy - 30);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // Headgear (cap, bowler_hat, pith_helmet, crown_turban, glasses)
    if (this.dna.headgear === 'cap' || this.dna.headgear === 'pith_helmet' || this.dna.headgear === 'bowler_hat') {
      ctx.fillStyle = this.dna.accentColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.arc(cx, cy - 72, rx * 0.94, Math.PI, 0);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Visor / brim
      ctx.beginPath();
      ctx.ellipse(cx + (this.dna.headgear === 'cap' ? 24 : 0), cy - 68, rx * 1.06, 20, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (this.dna.headgear === 'crown_turban') {
      ctx.fillStyle = this.dna.accentColor;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.roundRect(cx - rx * 0.92, cy - 148, rx * 1.84, 72, 26);
      ctx.fill();
      ctx.stroke();
    }

    // Expressive Oval Eyes with pupil tracking `lookAtTarget` + blinks!
    const eyeY = cy - 6;
    const eyeOffX = 46;
    const gazeX = lookAt === 'left' ? -9 : lookAt === 'right' || lookAt === 'speaker' ? 9 : lookAt === 'prop' ? 6 : 0;
    const gazeY = lookAt === 'down' || lookAt === 'prop' ? 6 : lookAt === 'up' ? -6 : 0;

    for (const sgn of [-1, 1]) {
      const ex = cx + sgn * eyeOffX;
      // Dark under-eye stress rings in worried / terrified_pale
      if (isSweat) {
        ctx.strokeStyle = 'rgba(72, 68, 96, 0.55)';
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.arc(ex, eyeY + 12, 26, 0.25 * Math.PI, 0.75 * Math.PI);
        ctx.stroke();
      }
      if (blinkClosed) {
        ctx.strokeStyle = INK;
        ctx.lineWidth = 9;
        ctx.beginPath();
        ctx.moveTo(ex - 26, eyeY);
        ctx.quadraticCurveTo(ex, eyeY + 12, ex + 26, eyeY);
        ctx.stroke();
      } else {
        const eyeRy = pose === 'terrified_pale' || pose === 'shocked_sweat' ? 32 : 27;
        ctx.fillStyle = '#FFFDF8';
        ctx.strokeStyle = INK;
        ctx.lineWidth = 8.5;
        ctx.beginPath();
        ctx.ellipse(ex, eyeY, 26, eyeRy, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        // Iris + pupil + bright specular dot
        const pr = pose === 'terrified_pale' ? 9.5 : 14;
        ctx.fillStyle = '#3B2820';
        ctx.beginPath();
        ctx.arc(ex + gazeX, eyeY + gazeY, pr, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = INK;
        ctx.beginPath();
        ctx.arc(ex + gazeX, eyeY + gazeY, pr * 0.56, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(ex + gazeX - 4, eyeY + gazeY - 5, 4.5, 0, Math.PI * 2);
        ctx.fill();
      }

      // Expressive Eyebrows
      ctx.strokeStyle = this.dna.hairColor === '#C8CCD4' ? '#9BA0AC' : INK;
      ctx.lineWidth = 10;
      ctx.beginPath();
      if (pose === 'worried' || pose === 'terrified_pale') {
        ctx.moveTo(ex - sgn * 28, eyeY - 40);
        ctx.quadraticCurveTo(ex, eyeY - 52, ex + sgn * 26, eyeY - 30);
      } else if (pose === 'thinking' || pose === 'smug') {
        const tilt = sgn < 0 ? -42 : -56;
        ctx.moveTo(ex - 26, eyeY + tilt);
        ctx.quadraticCurveTo(ex, eyeY + tilt - 8, ex + 26, eyeY + tilt + 4);
      } else {
        ctx.moveTo(ex - 26, eyeY - 44);
        ctx.quadraticCurveTo(ex, eyeY - 52, ex + 26, eyeY - 44);
      }
      ctx.stroke();
    }

    // Optional Glasses
    if (this.dna.headgear === 'glasses') {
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

    // MOUTH RENDERING (STRICTLY CLOSED when `mouthShape === 'closed'` -> 100% locked during Narrator VO!)
    const mouthY = cy + 78;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 8.5;
    if (mouthShape === 'closed') {
      ctx.beginPath();
      if (pose === 'terrified_pale' || pose === 'worried' || pose === 'shocked_sweat') {
        // Tense closed downturned / wavy mouth
        ctx.moveTo(cx - 28, mouthY + 6);
        ctx.quadraticCurveTo(cx - 10, mouthY - 6, cx, mouthY + 2);
        ctx.quadraticCurveTo(cx + 12, mouthY - 6, cx + 28, mouthY + 6);
      } else if (pose === 'smug' || pose === 'explaining') {
        ctx.moveTo(cx - 26, mouthY + 2);
        ctx.quadraticCurveTo(cx + 4, mouthY + 12, cx + 28, mouthY - 4);
      } else {
        ctx.moveTo(cx - 24, mouthY);
        ctx.quadraticCurveTo(cx, mouthY + 4, cx + 24, mouthY);
      }
      ctx.stroke();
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

    // Crisp cold sweat drop when worried / shocked / terrified
    if (isSweat) {
      ctx.fillStyle = '#A8E2FF';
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
